from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from core.orchestration.mother_v1 import AgentResult, MotherOrchestratorV1, precomputed_specialists_v1
from core.orchestration.witness_v1 import MotherAuditWitnessV1

ORDER = ("data_quality", "market_structure", "signal", "confirmation", "risk", "decision", "evaluation")
NOW = datetime.now(timezone.utc)
CONTEXT = {
    "scope": {"venue": "binance", "product": "spot", "symbol": "BTCUSDT", "timeframe": "15m"},
    "observed_at": NOW.isoformat(),
    "snapshot_sha256": "a" * 64,
    "evidence_sha256": "b" * 64,
    "request_id": "test-run-1",
}
STATES = {
    "data_quality": "PASS", "market_structure": "PASS", "signal": "PASS",
    "confirmation": "CONFIRMED", "risk": "APPROVED", "decision": "DECIDED",
    "evaluation": "OBSERVED",
}


class Stub:
    def __init__(self, name, state=None, payload=None, raises=False, mutate=False, reasons=(), refs=("a" * 64,), result_agent=None):
        self.name = name
        self.state = STATES.get(name, "PASS") if state is None else state
        defaults = {
            "market_structure": {"regime": "UPTREND"},
            "signal": {"decision": "LONG", "direction": "NONE"},
            "confirmation": {"upstream_state": "CONFIRMED_LONG"},
            "decision": {"decision": "LONG"},
        }
        self.payload = defaults.get(name, {}) if payload is None else payload
        self.raises = raises
        self.mutate = mutate
        self.reasons = reasons
        self.refs = refs
        self.result_agent = result_agent
        self.seen = []

    def evaluate(self, context):
        self.seen.append(context)
        if self.mutate:
            context["scope"]["symbol"] = "INJECTED"
        if self.raises:
            raise RuntimeError("simulated")
        return AgentResult(self.result_agent or self.name, self.state, tuple(self.reasons), tuple(self.refs), self.payload, "test-stub-v1")


def agents(**overrides):
    return {name: overrides.get(name, Stub(name)) for name in ORDER}


def test_missing_specialist_fails_closed():
    a = agents()
    a.pop("risk")
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.decision == "NO_TRADE" and not r.execution_authorized
    assert r.status == "BLOCKED_CONFIGURATION"


def test_extra_specialist_fails_closed_to_prevent_shadow_agents():
    a = agents()
    a["execution"] = Stub("execution")
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_CONFIGURATION"
    assert "UNREGISTERED_SPECIALISTS:execution" in r.reason_codes


def test_risk_veto_does_not_suppress_decision_or_evaluation():
    a = agents(risk=Stub("risk", "REJECTED", reasons=("RISK_BUDGET_UNKNOWN",)))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.decision == "NO_TRADE" and r.status == "BLOCKED_RISK_VETO"
    assert tuple(stage.agent for stage in r.stages) == ORDER
    assert a["decision"].seen and a["evaluation"].seen


def test_agent_exception_fails_closed():
    a = agents(signal=Stub("signal", raises=True))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_AGENT_ERROR" and r.decision == "NO_TRADE"


def test_unknown_state_fails_closed_after_all_independent_specialists_run():
    a = agents(confirmation=Stub("confirmation", "UNKNOWN"))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_GATE" and r.decision == "NO_TRADE"
    assert tuple(stage.agent for stage in r.stages) == ORDER
    assert a["risk"].seen and a["decision"].seen and a["evaluation"].seen


def test_success_is_observation_only_and_auditable():
    r = MotherOrchestratorV1(agents()).run(CONTEXT)
    assert r.status == "OBSERVATION_ONLY" and r.decision == "LONG"
    assert r.execution_authorized is False
    assert tuple(x.agent for x in r.stages) == ORDER
    assert len(r.trace_id) == len(r.audit_sha256) == 64
    assert r.as_dict()["execution_authorized"] is False


def test_same_snapshot_consensus_is_exposed_and_independently_witnessed():
    result = MotherOrchestratorV1(agents()).run(CONTEXT)
    consensus = result.as_dict()["consensus"]
    assert consensus["resolver_version"] == "hes-agent-disagreement-resolver-v1"
    assert consensus["decision"] == "LONG"
    assert consensus["direction"] == "LONG"
    assert consensus["conflict_class"] == "CONSENSUS"
    assert {row["agent_id"] for row in consensus["assessments"]} == {
        "data_quality", "market_structure", "strategy", "confirmation", "risk"
    }
    assert {row["snapshot_sha256"] for row in consensus["assessments"]} == {CONTEXT["snapshot_sha256"]}
    assert {row["as_of"] for row in consensus["assessments"]} == {CONTEXT["observed_at"]}
    witness = MotherAuditWitnessV1().verify(result.as_dict())
    assert witness.verified is True


def test_no_directional_signal_does_not_become_a_consensus_trade():
    a = agents(
        signal=Stub("signal", payload={"decision": "NO_TRADE", "direction": "NONE"}),
        decision=Stub("decision", payload={"decision": "NO_TRADE"}),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "OBSERVATION_ONLY"
    assert result.decision == "NO_TRADE"
    assert result.consensus["decision"] == "NO_TRADE"
    assert result.consensus["conflict_class"] == "INSUFFICIENT_DIRECTIONAL_QUORUM"


def test_short_decision_mapping_is_preserved():
    a = agents(
        market_structure=Stub("market_structure", payload={"regime":"DOWNTREND"}),
        signal=Stub("signal", payload={"decision":"SHORT", "direction":"NONE"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_SHORT"}),
        decision=Stub("decision", payload={"decision": "SHORT"}),
    )
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "OBSERVATION_ONLY" and r.decision == "SHORT"


def test_object_backed_decision_payload_is_serialized_consistently():
    class DecisionPayload:
        decision = "SHORT"

    a = agents(
        market_structure=Stub("market_structure", payload={"regime":"DOWNTREND"}),
        signal=Stub("signal", payload={"decision":"SHORT", "direction":"NONE"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_SHORT"}),
        decision=Stub("decision", payload=DecisionPayload()),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "OBSERVATION_ONLY"
    assert result.decision == "SHORT"
    assert result.as_dict()["stages"][-2]["decision"] == "SHORT"


def test_no_trade_is_a_valid_decision_not_a_successful_trade():
    a = agents(decision=Stub("decision", payload={"decision": "NO_TRADE"}))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "OBSERVATION_ONLY" and r.decision == "NO_TRADE"


def test_invalid_decision_payload_fails_closed():
    a = agents(decision=Stub("decision", payload={"decision": "BUY_MORE"}))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_INVALID_DECISION" and r.decision == "NO_TRADE"


def test_wrong_result_identity_blocks():
    a = agents(signal=Stub("signal", result_agent="other"))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_INVALID_RESULT" and r.decision == "NO_TRADE"


def test_result_contract_rejects_unexpected_state_for_stage():
    a = agents(confirmation=Stub("confirmation", "PASS"))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.status == "BLOCKED_GATE" and r.decision == "NO_TRADE"


def test_context_scope_and_provenance_are_mandatory():
    for key in ("scope", "observed_at", "snapshot_sha256", "evidence_sha256"):
        bad = deepcopy(CONTEXT)
        bad.pop(key)
        r = MotherOrchestratorV1(agents()).run(bad)
        assert r.status == "BLOCKED_CONTEXT" and r.decision == "NO_TRADE"


def test_future_and_naive_timestamps_fail_closed():
    future = dict(CONTEXT, observed_at=(datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat())
    assert MotherOrchestratorV1(agents()).run(future).status == "BLOCKED_CONTEXT"
    naive = dict(CONTEXT, observed_at="2026-10-25T12:00:00")
    assert MotherOrchestratorV1(agents()).run(naive).status == "BLOCKED_CONTEXT"


def test_mutating_specialist_cannot_poison_following_context():
    a = agents(data_quality=Stub("data_quality", mutate=True))
    r = MotherOrchestratorV1(a).run(CONTEXT)
    assert r.decision == "LONG"
    assert a["market_structure"].seen[0]["scope"]["symbol"] == "BTCUSDT"


def test_duplicate_and_malformed_evidence_refs_fail_closed():
    a = agents(signal=Stub("signal", refs=("a" * 64, "a" * 64)))
    assert MotherOrchestratorV1(a).run(CONTEXT).status == "BLOCKED_INVALID_RESULT"
    a = agents(signal=Stub("signal", refs=("x" * 513,)))
    assert MotherOrchestratorV1(a).run(CONTEXT).status == "BLOCKED_INVALID_RESULT"
    a = agents(signal=Stub("signal", refs=()))
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "BLOCKED_INVALID_RESULT"
    assert "MISSING_EVIDENCE_REFS:signal" in result.reason_codes


def test_precomputed_adapter_reuses_versioned_existing_specialist_reports():
    reports = {}
    for name in ORDER:
        reports[name] = {
            "agent_version": "existing-" + name + "-v1",
            "state": STATES[name],
            "reason_codes": [],
            "evidence_refs": ["a" * 64],
            "payload": ({"decision":"LONG"} if name == "decision" else
                        {"regime":"UPTREND"} if name == "market_structure" else
                        {"decision":"LONG", "direction":"NONE"} if name == "signal" else
                        {"upstream_state":"CONFIRMED_LONG"} if name == "confirmation" else {}),
        }
    report_hash = sha256(json.dumps(reports, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()).hexdigest()
    context = dict(CONTEXT, evidence_sha256=report_hash, specialist_reports=reports)
    result = MotherOrchestratorV1(precomputed_specialists_v1()).run(context)
    assert result.status == "OBSERVATION_ONLY"
    assert result.decision == "LONG"
    assert [row["agent_version"] for row in result.as_dict()["stages"]] == [
        "existing-" + name + "-v1" for name in ORDER
    ]
    assert result.execution_authorized is False


def test_precomputed_report_digest_mismatch_fails_closed():
    reports = {
        name: {
            "agent_version": "existing-" + name + "-v1",
            "state": STATES[name],
            "reason_codes": [],
            "evidence_refs": ["a" * 64],
            "payload": {"decision": "LONG"} if name == "decision" else {},
        }
        for name in ORDER
    }
    context = dict(CONTEXT, specialist_reports=reports)
    result = MotherOrchestratorV1(precomputed_specialists_v1()).run(context)
    assert result.status == "BLOCKED_CONTEXT"
    assert result.decision == "NO_TRADE"
    assert "SPECIALIST_REPORT_DIGEST_MISMATCH" in result.reason_codes


def test_versioned_json_contract_matches_implementation_order():
    contract = json.loads((Path(__file__).parents[1] / "core/orchestration/mother_contract_v1.json").read_text())
    assert contract["schema_version"] == "hes.mother_orchestration.v1"
    assert tuple(contract["required_stage_order"]) == MotherOrchestratorV1.REQUIRED
    assert contract["execution_authorized"] is False
    assert contract["allowed_states"]["risk"] == ["APPROVED"]


def test_trace_is_stable_for_identical_context_and_stage_outputs():
    first = MotherOrchestratorV1(agents()).run(CONTEXT)
    second = MotherOrchestratorV1(agents()).run(CONTEXT)
    assert first.trace_id == second.trace_id
    assert first.audit_sha256 == second.audit_sha256


def test_signal_confirmation_direction_conflict_blocks_at_mother_boundary():
    a = agents(
        signal=Stub("signal", payload={"decision":"LONG", "direction":"NONE"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_SHORT"}),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "BLOCKED_DIRECTION_CONFLICT"
    assert result.decision == "NO_TRADE"
    assert "SIGNAL_CONFIRMATION_DIRECTION_CONFLICT" in result.reason_codes


def test_market_structure_opposite_to_signal_blocks_at_mother_boundary():
    a = agents(
        market_structure=Stub("market_structure", payload={"regime":"UPTREND"}),
        signal=Stub("signal", payload={"decision":"SHORT", "direction":"NONE"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_SHORT"}),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "BLOCKED_DIRECTION_CONFLICT"
    assert result.decision == "NO_TRADE"
    assert "MARKET_STRUCTURE_SIGNAL_DIRECTION_CONFLICT" in result.reason_codes


def test_range_regime_cannot_emit_directional_mother_signal():
    a = agents(
        market_structure=Stub("market_structure", payload={"regime":"RANGE"}),
        signal=Stub("signal", payload={"decision":"LONG", "direction":"NONE"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_LONG"}),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "BLOCKED_DIRECTION_CONFLICT"
    assert "DIRECTIONAL_SIGNAL_IN_RANGE_REGIME" in result.reason_codes


def test_final_direction_must_match_signal_and_confirmation():
    a = agents(
        signal=Stub("signal", payload={"decision":"LONG", "direction":"LONG"}),
        confirmation=Stub("confirmation", payload={"upstream_state":"CONFIRMED_LONG"}),
        decision=Stub("decision", payload={"decision":"SHORT"}),
    )
    result = MotherOrchestratorV1(a).run(CONTEXT)
    assert result.status == "BLOCKED_DIRECTION_CONFLICT"
    assert "FINAL_DECISION_DIRECTION_CONFLICT" in result.reason_codes



def test_family_arbitration_evidence_survives_mother_serialization_and_witness():
    family_arbitration = {
        "schema": "hes_mother_family_arbitration_result_v1",
        "arbitration_input": {
            "arbitration_input_sha256": "c" * 64,
            "family_results": [{"result_sha256": "d" * 64, "state": "NO_TRADE"}],
        },
        "decision": {
            "decision_class": "NO_TRADE",
            "consumed_family_result_sha256s": ["d" * 64],
        },
        "execution_enabled": False,
        "orders_placed": False,
    }
    family_digest = sha256(json.dumps(
        family_arbitration, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")).hexdigest()
    result = MotherOrchestratorV1(agents(
        decision=Stub("decision", payload={
            "decision": "NO_TRADE",
            "mother_family_arbitration": family_arbitration,
        }, refs=("a" * 64, "mother_family_arbitration_result_sha256:" + family_digest))
    )).run(CONTEXT)
    envelope = result.as_dict()
    decision_stage = next(row for row in envelope["stages"] if row["agent"] == "decision")
    assert decision_stage["mother_family_arbitration"] == family_arbitration
    assert MotherAuditWitnessV1().verify(envelope).verified is True
    decision_stage["mother_family_arbitration"]["decision"]["decision_class"] = "PAPER_CANDIDATE"
    assert MotherAuditWitnessV1().verify(envelope).verified is False
