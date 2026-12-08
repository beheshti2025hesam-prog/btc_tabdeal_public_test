from copy import deepcopy
from types import SimpleNamespace
from datetime import datetime, timezone
from hashlib import sha256
import json

import pytest

from core.orchestration.mother_runtime_specialists_v1 import DecisionSpecialistV1
from core.orchestration.witness_v1 import MotherAuditWitnessV1
from core.orchestration.mother_v1 import (
    AgentResult, OrchestrationResult, MotherOrchestratorV1, precomputed_specialists_v1,
)


class _Market:
    def __init__(self, candidate_direction, proposal_direction):
        self.proposal = SimpleNamespace(
            decision=proposal_direction,
            as_dict=lambda: {"decision": proposal_direction},
        )
        self.candidate_direction = candidate_direction
        self.final_gate_calls = 0

    def ensure_final_gate(self):
        self.final_gate_calls += 1
        return {
            "decision": "NO_TRADE",
            "direction": "NONE",
            "reasons": ["FINAL_POLICY_APPROVAL_REQUIRED"],
            "execution_enabled": False,
            "orders_placed": False,
        }

    def paper_execution_gate(self):
        return {"ready": False, "execution_enabled": False, "orders_placed": False}

    def ensure_family_paper_lane(self, news_context=None):
        candidate = None
        if self.candidate_direction in ("LONG", "SHORT"):
            candidate = {"direction": self.candidate_direction, "event_id": "candidate-fixture-1"}
        return {
            "status": "NO_CANDIDATE" if candidate is None else "CANDIDATE_OBSERVED",
            "selected_candidate": candidate,
            "family_evaluation_matrix": {"shared_snapshot_sha256": "a" * 64},
        }

    def ensure_proposal(self):
        return self.proposal

    def batch_refs(self):
        return ("market_batch:15m:sha256:" + "a" * 64,)


@pytest.mark.parametrize(
    ("candidate", "proposal", "conflict"),
    [
        ("LONG", "SHORT", True),
        ("SHORT", "LONG", True),
        ("LONG", "NO_TRADE", False),
        (None, "SHORT", False),
        ("SHORT", "SHORT", False),
        (None, "NO_TRADE", False),
    ],
)
def test_mother_owns_final_decision_and_never_promotes_or_mixes_directions(
    candidate, proposal, conflict
):
    market = _Market(candidate, proposal)
    result = DecisionSpecialistV1(market).evaluate({"news_context": {"status": "READY"}})
    payload = result.payload

    assert market.final_gate_calls == 1
    assert payload["decision"] == "NO_TRADE"
    assert payload["direction"] == "NONE"
    assert payload["execution_enabled"] is False
    assert payload["orders_placed"] is False

    authority = payload["mother_authority"]
    assert authority["contract_version"] == "hes-mother-authority-contract-v1"
    assert authority["final_arbiter"] == "MOTHER"
    assert authority["candidate_direction"] == (candidate or "NONE")
    assert authority["proposal_direction"] == (proposal if proposal in ("LONG", "SHORT") else "NONE")
    assert authority["candidate_proposal_conflict"] is conflict
    assert authority["conflict_policy"] == "NO_TRADE_FAIL_CLOSED"
    assert authority["candidate_can_override_proposal"] is False
    assert authority["candidate_can_bypass_confirmation_or_risk"] is False
    assert authority["final_decision"] == "NO_TRADE"

    if conflict:
        assert "MOTHER_CANDIDATE_PROPOSAL_CONFLICT" in payload["reasons"]
    else:
        assert "MOTHER_CANDIDATE_PROPOSAL_CONFLICT" not in payload["reasons"]


def test_candidate_and_proposal_are_both_preserved_when_they_conflict():
    market = _Market("LONG", "SHORT")
    payload = DecisionSpecialistV1(market).evaluate({}).payload

    assert payload["strategy_family_paper_lane"]["selected_candidate"]["direction"] == "LONG"
    assert payload["mother_authority"]["proposal_direction"] == "SHORT"
    assert payload["decision"] == "NO_TRADE"


def test_orchestration_trace_preserves_versioned_mother_authority_evidence():
    authority = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": "LONG",
        "proposal_direction": "SHORT",
        "candidate_present": True,
        "candidate_proposal_conflict": True,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": "NO_TRADE",
    }
    result = OrchestrationResult(
        status="BLOCKED",
        decision="NO_TRADE",
        stages=(AgentResult(
            agent="decision", state="DECIDED",
            reason_codes=("MOTHER_CANDIDATE_PROPOSAL_CONFLICT",),
            evidence_refs=("mother_authority_sha256:" + "a" * 64,),
            payload={"decision": "NO_TRADE", "mother_authority": authority},
            agent_version="mother-authority-test-v1",
        ),),
        reason_codes=("MOTHER_CANDIDATE_PROPOSAL_CONFLICT",),
    )
    row = result.as_dict()["stages"][0]
    assert row["mother_authority"] == authority
    assert row["decision"] == "NO_TRADE"


def test_mother_audit_digest_binds_complete_authority_contract():
    authority = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": "LONG",
        "proposal_direction": "SHORT",
        "candidate_present": True,
        "candidate_proposal_conflict": True,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": "NO_TRADE",
    }
    reports = {
        "data_quality": {"state": "PASS", "reason_codes": [], "evidence_refs": ["fixture:data"], "payload": {}, "agent_version": "test-v1"},
        "market_structure": {"state": "PASS", "reason_codes": [], "evidence_refs": ["fixture:structure"], "payload": {"regime": "UPTREND"}, "agent_version": "test-v1"},
        "signal": {"state": "PASS", "reason_codes": [], "evidence_refs": ["fixture:signal"], "payload": {"decision": "LONG"}, "agent_version": "test-v1"},
        "confirmation": {"state": "CONFIRMED", "reason_codes": [], "evidence_refs": ["fixture:confirmation"], "payload": {"upstream_state": "CONFIRMED_LONG"}, "agent_version": "test-v1"},
        "risk": {"state": "APPROVED", "reason_codes": [], "evidence_refs": ["fixture:risk"], "payload": {"upstream_state": "RISK_APPROVED"}, "agent_version": "test-v1"},
        "decision": {"state": "DECIDED", "reason_codes": ["MOTHER_CANDIDATE_PROPOSAL_CONFLICT"], "evidence_refs": ["fixture:decision"], "payload": {"decision": "NO_TRADE", "mother_authority": authority}, "agent_version": "test-v1"},
        "evaluation": {"state": "OBSERVED", "reason_codes": [], "evidence_refs": ["fixture:evaluation"], "payload": {}, "agent_version": "test-v1"},
    }
    def run(current_reports):
        evidence = sha256(json.dumps(
            current_reports, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode()).hexdigest()
        context = {
            "scope": {"venue": "gateio", "product": "spot", "symbol": "BTC_USDT", "timeframe": "15m"},
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "snapshot_sha256": "a" * 64,
            "evidence_sha256": evidence,
            "specialist_reports": current_reports,
        }
        return MotherOrchestratorV1(precomputed_specialists_v1()).run(context)

    first = run(reports)
    assert first.decision == "NO_TRADE"
    envelope = first.as_dict()
    witness = MotherAuditWitnessV1().verify(envelope)
    assert witness.verified is True
    tampered_envelope = deepcopy(envelope)
    tampered_envelope["stages"][5]["mother_authority"]["proposal_direction"] = "LONG"
    assert MotherAuditWitnessV1().verify(tampered_envelope).verified is False
    audit_rows = []
    for stage in first.stages:
        row = {
            "agent": stage.agent,
            "agent_version": stage.agent_version,
            "state": stage.state,
            "reason_codes": list(stage.reason_codes),
            "evidence_refs": list(stage.evidence_refs),
            "decision": stage.payload.get("decision") if stage.agent == "decision" else None,
        }
        if stage.agent == "decision":
            row["mother_authority"] = stage.payload["mother_authority"]
        audit_rows.append(row)
    expected_audit = {
        "version": MotherOrchestratorV1.VERSION,
        "trace_id": first.trace_id,
        "status": first.status,
        "decision": first.decision,
        "reason_codes": list(first.reason_codes),
        "stages": audit_rows,
        "consensus": first.consensus,
        "execution_authorized": False,
    }
    expected_sha = sha256(json.dumps(
        expected_audit, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode()).hexdigest()
    assert first.audit_sha256 == expected_sha

    changed_reports = deepcopy(reports)
    changed_reports["decision"]["payload"]["mother_authority"]["proposal_direction"] = "LONG"
    changed_reports["decision"]["payload"]["mother_authority"]["candidate_proposal_conflict"] = False
    second = run(changed_reports)
    assert second.audit_sha256 != first.audit_sha256
