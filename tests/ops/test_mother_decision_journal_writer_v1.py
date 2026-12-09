from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json

import pytest

from forward.forward_journal_v1 import ForwardJournalV1
from forward.trade_journal_view_v1 import read_decision_journal
from scripts.ops.mother_decision_journal_writer_v1 import (
    build_mother_journal_record,
    run_once,
)


def _mother():
    now = datetime.now(timezone.utc)
    return {
        "schema": "hes.mother_runtime_dashboard.v1",
        "runtime_mode": "LIVE_DATA_RUNTIME_SPECIALISTS",
        "status": "BLOCKED_RISK_VETO",
        "decision": "NO_TRADE",
        "reason_codes": ["AGENT_VETO:confirmation", "AGENT_VETO:risk"],
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "observed_at": now.isoformat(),
        "trace_id": "a" * 64,
        "audit_sha256": "b" * 64,
        "snapshot_sha256": "c" * 64,
        "market_regime": "DOWNTREND",
        "market_data_provenance": {
            "source": "gateio_public_spot",
            "timeframes": {"15m": {"input_batch_sha256": "d" * 64}},
        },
        "strategy_proposal": {
            "decision": "NO_TRADE", "direction": "NONE",
            "policy_version": "test-policy-v1", "quality_score": 75,
            "reason_codes": ["NO_CONFIRMED_BREAKOUT"],
        },
        "strategy_family_paper_lane": {
            "status": "NO_CANDIDATE", "reason_codes": ["NO_FAMILY_CANDIDATE"],
            "selected_candidate": None,
        },
        "consensus": {
            "decision": "NO_TRADE", "direction": "UNKNOWN",
            "conflict_class": "MANDATORY_VETO",
            "reason_codes": ["AGENT_VETO:risk"],
        },
        "stages": [
            {"agent": "data_quality", "agent_version": "dq-v1", "state": "PASS", "reason_codes": [], "evidence_refs": ["market_batch:15m:sha256:" + "d" * 64]},
            {"agent": "market_structure", "agent_version": "ms-v1", "state": "PASS", "reason_codes": [], "evidence_refs": ["market_batch:15m:sha256:" + "d" * 64]},
            {"agent": "signal", "agent_version": "signal-v1", "state": "PASS", "reason_codes": ["NO_CONFIRMED_BREAKOUT"], "evidence_refs": ["market_batch:15m:sha256:" + "d" * 64]},
            {"agent": "confirmation", "agent_version": "confirmation-v1", "state": "UNCONFIRMED", "reason_codes": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"], "evidence_refs": ["news_snapshot_sha256:" + "e" * 64, "news_brief_sha256:" + "f" * 64, "news_context_sha256:" + "1" * 64]},
            {"agent": "risk", "agent_version": "risk-v1", "state": "REJECTED", "reason_codes": ["CONFIRMATION_NOT_VALID"], "evidence_refs": ["risk_sha256:" + "2" * 64]},
            {"agent": "decision", "agent_version": "decision-v1", "state": "DECIDED", "reason_codes": [], "evidence_refs": ["market_batch:15m:sha256:" + "d" * 64]},
            {"agent": "evaluation", "agent_version": "evaluation-v1", "state": "OBSERVED", "reason_codes": [], "evidence_refs": ["market_batch:15m:sha256:" + "d" * 64]},
        ],
        "news_context": {
            "snapshot_sha256": "e" * 64,
            "brief_sha256": "f" * 64,
            "context_sha256": "1" * 64,
            "status": "READY",
        },
        "witness": {
            "verified": True,
            "execution_authorized": False,
            "audit_sha256": "b" * 64,
            "trace_id": "a" * 64,
        },
        "execution_authorized": False,
        "execution_enabled": False,
        "orders_placed": False,
        "outcomes_inferred": False,
        "external_llm_used": False,
        "journal_write": False,
    }


def test_mother_no_trade_maps_to_canonical_append_only_event():
    row = build_mother_journal_record(_mother())
    assert row["schema"] == "hes_mother_decision_journal_event_v1"
    assert row["decision"] == "NO_TRADE"
    assert row["direction"] == "NONE"
    assert row["decision_gate"] == "CONFIRMATION"
    assert row["execution_enabled"] is False
    assert row["orders_placed"] is False
    assert row["outcome"] is None
    assert row["closed_at"] is None
    assert row["event_id"].startswith("hes-mother-")


def test_same_market_news_and_gate_evidence_is_idempotent(tmp_path):
    first = _mother()
    second = deepcopy(first)
    second["observed_at"] = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    second["trace_id"] = "9" * 64
    second["audit_sha256"] = "8" * 64
    second["witness"]["trace_id"] = second["trace_id"]
    second["witness"]["audit_sha256"] = second["audit_sha256"]
    second["stages"][3]["evidence_refs"][-1] = "news_context_sha256:" + "7" * 64
    a = build_mother_journal_record(first)
    b = build_mother_journal_record(second)
    assert a["event_id"] == b["event_id"]
    path = tmp_path / "journal.jsonl"
    assert ForwardJournalV1(path).append_event(a) is True
    assert ForwardJournalV1(path).append_event(b) is False
    assert len(path.read_text().splitlines()) == 1


def test_candidate_geometry_is_preserved_only_when_complete():
    mother = _mother()
    mother["strategy_family_paper_lane"]["selected_candidate"] = {
        "direction": "SHORT", "entry": 100, "stop_loss": 105, "take_profit": 90,
        "strategy_family_id": "range-family-v1",
        "strategy_family_version": "1.0.0",
    }
    row = build_mother_journal_record(mother)
    assert row["direction"] == "SHORT"  # legacy display field remains backward-compatible
    assert row["candidate_direction"] == "SHORT"
    assert row["proposal_direction"] == "NONE"
    assert row["final_direction"] == "NONE"
    assert row["entry"] == 100.0
    assert row["stop_loss"] == 105.0
    assert row["take_profit"] == 90.0
    assert row["strategy_family_id"] == "range-family-v1"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"witness": {"verified": False, "execution_authorized": False}}, "MOTHER_WITNESS_NOT_VERIFIED"),
        ({"execution_enabled": True}, "MOTHER_SAFETY_BOUNDARY_VIOLATION:execution_enabled"),
        ({"orders_placed": True}, "MOTHER_SAFETY_BOUNDARY_VIOLATION:orders_placed"),
        ({"outcomes_inferred": True}, "MOTHER_SAFETY_BOUNDARY_VIOLATION:outcomes_inferred"),
        ({"journal_write": True}, "MOTHER_READ_API_MUST_REMAIN_READ_ONLY"),
        ({"source": "unknown"}, "MOTHER_MARKET_SCOPE_INVALID"),
        ({"decision": "BUY"}, "MOTHER_DECISION_INVALID"),
    ],
)
def test_invalid_or_unsafe_mother_payload_fails_closed(change, message):
    payload = _mother()
    payload.update(change)
    with pytest.raises(ValueError, match=message.replace(":", r"\:")):
        build_mother_journal_record(payload)


def test_run_once_appends_to_existing_journal_and_never_creates_orders(tmp_path):
    path = tmp_path / "trade_journal_v2.jsonl"
    result = run_once(journal_path=path, mother_payload=_mother(), capture_raw_sources=False)
    assert result["status"] == "RECORDED"
    row = json.loads(path.read_text())
    assert row["service_name"] == "mother_runtime_decision_journal_writer"
    assert row["execution_enabled"] is False
    assert row["orders_placed"] is False
    assert row["outcome"] is None



def test_mother_event_is_visible_in_existing_decision_journal_projection(tmp_path):
    path = tmp_path / "trade_journal_v2.jsonl"
    result = run_once(journal_path=path, mother_payload=_mother(), capture_raw_sources=False)
    projection = read_decision_journal(
        path, limit=20, matured_verification_path=tmp_path / "matured.jsonl"
    )
    assert result["status"] == "RECORDED"
    assert projection["status"] == "VERIFIED"
    assert projection["decision_count"] == 1
    assert projection["events"][0]["event_id"] == result["event_id"]
    assert projection["events"][0]["source"] == "gateio_public_spot"
    assert projection["events"][0]["decision"] == "NO_TRADE"
    assert projection["events"][0]["decision_origin"] == "MOTHER"
    assert projection["events"][0]["service_name"] == "mother_runtime_decision_journal_writer"


def test_writer_does_not_require_directory_creation_when_parent_already_exists(tmp_path, monkeypatch):
    path = tmp_path / "journal.jsonl"
    row = build_mother_journal_record(_mother())

    def deny_mkdir(*args, **kwargs):
        raise PermissionError("directory is intentionally read-only")

    monkeypatch.setattr(type(tmp_path), "mkdir", deny_mkdir)
    assert ForwardJournalV1(path).append_event(row) is True
    assert path.is_file()

def test_mother_writer_uses_parent_family_route_and_reference_entry():
    mother = _mother()
    mother["strategy_family_paper_lane"] = {
        "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY",
        "paper_candidate_generation_authorized": True,
        "selected_candidate": {
            "event_id": "family-paper:test-001", "direction": "SHORT",
            "reference_price": 100, "stop_loss": 110, "take_profit": 70, "rr": 3.0,
            "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
            "family_id": "indicator_strategy", "family_version": "indicator-v1",
            "parent_family_id": "trend_breakout",
            "strategy_family_route": {
                "family_id": "trend_breakout", "family_version": "trend-breakout-v2",
                "activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
                "paper_candidate_generation_authorized": True,
                "candidate_generation_authorized": False,
                "execution_enabled": False, "orders_placed": False,
            },
        },
    }
    row = build_mother_journal_record(mother)
    assert row["entry"] == 100.0 and row["rr"] == 3.0
    assert row["strategy_family_id"] == "trend_breakout"
    assert row["strategy_family_version"] == "trend-breakout-v2"
    assert row["strategy_family_activation_state"] == "CANDIDATE_LOCKED_NOT_ACTIVE"
    assert row["candidate_event_id"] == "family-paper:test-001"
    assert row["candidate_entry_semantics"] == "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL"
    assert row["witness_verified"] is True


def test_range_research_observation_is_attached_to_existing_mother_journal_evidence(tmp_path):
    mother = _mother()
    mother["strategy_family_paper_lane"]["research_families"] = {
        "range_mean_reversion": {
            "status": "NO_SETUP_ON_LATEST_WINDOW",
            "observation": {
                "schema": "hes_range_research_observation_v1",
                "observer_status": "VERIFIED",
                "observation_id": "hes-range-observation-" + "a" * 64,
                "family_id": "range_mean_reversion",
                "family_version": "hes-range-mean-reversion-v2.0.0-research",
                "policy_version": "2.0.0-research",
                "source": "gateio_public_spot",
                "symbol": "BTC_USDT",
                "timeframe": "15m",
                "observed_at": mother["observed_at"],
                "state": "NO_CANDIDATE",
                "direction": "NONE",
                "reason_codes": ["TREND_STRENGTH_TOO_HIGH"],
                "input_window_sha256": {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64},
                "research_only": True,
                "cost_model_verified": False,
                "candidate_generation_authorized": False,
                "confirmation_approved": False,
                "risk_approved": False,
                "execution_enabled": False,
                "orders_placed": False,
            },
            "candidate_generation_authorized": False,
            "paper_candidate_generation_authorized": False,
            "decision_authority": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
    }
    row = build_mother_journal_record(mother)
    stored = row["gate_evidence"]["strategy_family_paper_lane"]["research_families"]["range_mean_reversion"]
    assert stored["observation"]["observation_id"] == "hes-range-observation-" + "a" * 64
    assert stored["candidate_generation_authorized"] is False
    assert stored["execution_enabled"] is False
    assert row["execution_enabled"] is False
    assert row["orders_placed"] is False

    path = tmp_path / "journal.jsonl"
    assert ForwardJournalV1(path).append_event(row) is True
    projection = read_decision_journal(
        path, limit=20, matured_verification_path=tmp_path / "matured.jsonl"
    )
    projected = projection["events"][0]["range_research_observation"]
    assert projected["observer_status"] == "VERIFIED"
    assert projected["observation_id"] == "hes-range-observation-" + "a" * 64
    assert projected["state"] == "NO_CANDIDATE"
    assert projected["candidate_generation_authorized"] is False
    assert projected["execution_enabled"] is False

def test_same_range_observation_is_idempotent_in_existing_mother_journal_identity():
    def payload_with_observation(observation_id):
        mother = _mother()
        lane = mother["strategy_family_paper_lane"]
        lane["research_families"] = {
            "range_mean_reversion": {
                "status": "NO_SETUP_ON_LATEST_WINDOW",
                "observation": {
                    "schema": "hes_range_research_observation_v1",
                    "observer_status": "VERIFIED",
                    "observation_id": observation_id,
                    "candidate_generation_authorized": False,
                    "confirmation_approved": False,
                    "risk_approved": False,
                    "execution_enabled": False,
                    "orders_placed": False,
                },
                "candidate_generation_authorized": False,
                "paper_candidate_generation_authorized": False,
                "decision_authority": False,
                "execution_enabled": False,
                "orders_placed": False,
            }
        }
        stable_lane_hash = sha256(json.dumps(
            lane, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode()).hexdigest()
        mother["stages"][2]["evidence_refs"].append(
            "strategy_family_paper_lane_sha256:" + stable_lane_hash
        )
        return mother

    first = build_mother_journal_record(
        payload_with_observation("hes-range-observation-" + "a" * 64)
    )
    repeated = build_mother_journal_record(
        payload_with_observation("hes-range-observation-" + "a" * 64)
    )
    next_window = build_mother_journal_record(
        payload_with_observation("hes-range-observation-" + "b" * 64)
    )
    assert first["event_id"] == repeated["event_id"]
    assert first["event_id"] != next_window["event_id"]



def test_direct_range_engine_evidence_and_independent_gates_survive_journal_projection(tmp_path):
    mother = _mother()
    hashes = {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64}
    candidate = {
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "state": "NO_CANDIDATE",
        "direction": "NONE",
        "reason_codes": ["RANGE_CLASSIFIER_NOT_CONFIRMED"],
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    observation = {
        **candidate,
        "schema": "hes_range_direct_engine_evaluation_v1",
        "observer_status": "DIRECT_ENGINE",
        "policy_version": "2.0.0-research",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "observed_at": mother["observed_at"],
        "input_window_sha256": hashes,
        "input_window_candles": {"15m": 240, "1h": 240, "4h": 240},
        "snapshot_sha256": "d" * 64,
        "feature_snapshot": {"adx_14_15m": 28.0},
        "cost_model_verified": False,
    }
    shadow_gates = {
        "status": "NO_CANDIDATE",
        "confirmation": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
        "risk": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
        "candidate_generation_authorized": False,
        "paper_candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
        "capital_mutated": False,
        "venue_adapter_called": False,
    }
    mother["strategy_family_paper_lane"]["research_families"] = {
        "range_mean_reversion": {
            "status": "NO_CANDIDATE_ON_SHARED_SNAPSHOT",
            "reason_codes": ["RANGE_CLASSIFIER_NOT_CONFIRMED"],
            "candidate": candidate,
            "observation": observation,
            "snapshot_sha256": "d" * 64,
            "input_window_sha256": hashes,
            "shadow_gates": shadow_gates,
            "candidate_generation_authorized": False,
            "paper_candidate_generation_authorized": False,
            "decision_authority": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
    }

    row = build_mother_journal_record(mother)
    path = tmp_path / "journal.jsonl"
    assert ForwardJournalV1(path).append_event(row) is True
    projection = read_decision_journal(
        path, limit=20, matured_verification_path=tmp_path / "matured.jsonl"
    )
    projected = projection["events"][0]["range_research_observation"]
    assert projected["schema"] == "hes_range_direct_engine_evaluation_v1"
    assert projected["observer_status"] == "DIRECT_ENGINE"
    assert projected["snapshot_sha256"] == "d" * 64
    assert projected["input_window_sha256"] == hashes
    assert projected["candidate"]["state"] == "NO_CANDIDATE"
    assert projected["shadow_gates"]["confirmation"]["state"] == "NOT_APPLICABLE"
    assert projected["shadow_gates"]["risk"]["state"] == "NOT_APPLICABLE"
    assert projected["candidate_generation_authorized"] is False
    assert projected["execution_enabled"] is False
    assert projected["orders_placed"] is False


def test_family_matrix_and_both_snapshot_evaluations_survive_mother_journal_append(tmp_path):
    mother = _mother()
    shared = "9" * 64
    mother["strategy_family_paper_lane"]["family_evaluation_matrix"] = {
        "schema": "hes_family_evaluation_matrix_v1",
        "shared_snapshot_sha256": shared,
        "families": {
            "trend_breakout": {
                "candidate_count": 1,
                "candidates": [{
                    "candidate_event_id": "trend-event-001",
                    "shared_snapshot_sha256": shared,
                    "confirmation": {"state": "UNCONFIRMED"},
                    "risk": {"state": "RISK_REJECTED"},
                }],
            },
            "range_mean_reversion": {
                "candidate_state": "NO_CANDIDATE",
                "candidate": {"state": "NO_CANDIDATE", "reason_codes": ["RANGE_CLASSIFIER_NOT_CONFIRMED"]},
                "snapshot_sha256": shared,
                "input_window_sha256": {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64},
                "confirmation": {"state": "NOT_APPLICABLE"},
                "risk": {"state": "NOT_APPLICABLE"},
                "mother_selection_eligible": False,
            },
        },
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }

    expected = deepcopy(mother["strategy_family_paper_lane"]["family_evaluation_matrix"])
    row = build_mother_journal_record(mother)
    stored = row["gate_evidence"]["strategy_family_paper_lane"]["family_evaluation_matrix"]
    assert stored == expected
    assert stored["families"]["trend_breakout"]["candidates"][0]["shared_snapshot_sha256"] == shared
    assert stored["families"]["range_mean_reversion"]["snapshot_sha256"] == shared
    assert stored["execution_enabled"] is False
    assert stored["orders_placed"] is False

    path = tmp_path / "journal.jsonl"
    assert ForwardJournalV1(path).append_event(row) is True
    persisted = json.loads(path.read_text().splitlines()[0])
    assert persisted["gate_evidence"]["strategy_family_paper_lane"]["family_evaluation_matrix"] == expected

from copy import deepcopy

from core.orchestration.mother_decision_replay_v1 import replay_mother_decision_event_v1


def test_mother_journal_event_replays_exact_authority_and_conflict_decision(tmp_path):
    mother = _mother()
    mother["strategy_proposal"] = {
        "decision": "SHORT", "direction": "SHORT", "policy_version": "test-policy-v1",
        "reason_codes": ["LEGACY_SHORT_PROPOSAL"],
    }
    mother["strategy_family_paper_lane"]["selected_candidate"] = {
        "direction": "LONG", "event_id": "candidate-conflict-1",
        "entry": 100, "stop_loss": 98, "take_profit": 106,
    }
    mother["stages"][5]["decision"] = "NO_TRADE"
    mother["stages"][5]["mother_authority"] = {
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
    mother["stages"][5]["reason_codes"] = ["MOTHER_CANDIDATE_PROPOSAL_CONFLICT"]
    row = build_mother_journal_record(mother)
    journal_path = tmp_path / "mother-decisions.jsonl"
    assert ForwardJournalV1(journal_path).append_event(row) is True
    persisted = json.loads(journal_path.read_text(encoding="utf-8").splitlines()[0])
    replay = replay_mother_decision_event_v1(persisted)

    assert replay["status"] == "VERIFIED"
    assert replay["decision"] == "NO_TRADE"
    assert replay["candidate_direction"] == "LONG"
    assert replay["proposal_direction"] == "SHORT"
    assert replay["candidate_proposal_conflict"] is True
    assert replay["reason_codes"] == ["MOTHER_CANDIDATE_PROPOSAL_CONFLICT"]


def test_mother_journal_replay_rejects_tampered_or_missing_evidence():
    mother = _mother()
    mother["stages"][5]["decision"] = "NO_TRADE"
    mother["stages"][5]["mother_authority"] = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": "NONE",
        "proposal_direction": "NONE",
        "candidate_present": False,
        "candidate_proposal_conflict": False,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": "NO_TRADE",
    }
    row = build_mother_journal_record(mother)
    tampered = deepcopy(row)
    tampered["gate_evidence"]["news_context"]["status"] = "ALTERED"
    assert replay_mother_decision_event_v1(tampered)["status"] == "UNVERIFIABLE"

    missing = deepcopy(row)
    del missing["gate_evidence"]["stages"][5]["mother_authority"]
    from scripts.ops.mother_decision_journal_writer_v1 import _sha
    missing["gate_evidence_sha256"] = _sha(missing["gate_evidence"])
    missing.pop("event_sha256")
    missing["event_sha256"] = _sha(missing)
    assert replay_mother_decision_event_v1(missing)["status"] == "UNVERIFIABLE"


def test_mother_journal_replay_rejects_injected_or_missing_reason_codes():
    from scripts.ops.mother_decision_journal_writer_v1 import _sha

    mother = _mother()
    mother["stages"][5]["decision"] = "NO_TRADE"
    mother["stages"][5]["mother_authority"] = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": "NONE",
        "proposal_direction": "NONE",
        "candidate_present": False,
        "candidate_proposal_conflict": False,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": "NO_TRADE",
    }
    row = build_mother_journal_record(mother)
    injected = deepcopy(row)
    injected["reason_codes"].append("UNWITNESSED_INJECTED_REASON")
    injected["gate_reasons"] = list(injected["reason_codes"])
    injected["no_trade_reason"] = "|".join(injected["reason_codes"])
    injected.pop("event_sha256")
    injected["event_sha256"] = _sha(injected)
    assert replay_mother_decision_event_v1(injected)["reason_codes"] == ["MOTHER_JOURNAL_REASON_SET_MISMATCH"]

    missing = deepcopy(row)
    missing["reason_codes"].pop()
    missing["gate_reasons"] = list(missing["reason_codes"])
    missing["no_trade_reason"] = "|".join(missing["reason_codes"])
    missing.pop("event_sha256")
    missing["event_sha256"] = _sha(missing)
    assert replay_mother_decision_event_v1(missing)["reason_codes"] == ["MOTHER_JOURNAL_REASON_SET_MISMATCH"]


def test_mother_journal_replay_rejects_malformed_selected_candidate():
    from scripts.ops.mother_decision_journal_writer_v1 import _sha

    mother = _mother()
    mother["strategy_family_paper_lane"]["selected_candidate"] = {"direction": "SIDEWAYS"}
    mother["stages"][5]["decision"] = "NO_TRADE"
    mother["stages"][5]["mother_authority"] = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": "NONE",
        "proposal_direction": "NONE",
        "candidate_present": True,
        "candidate_proposal_conflict": False,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": "NO_TRADE",
    }
    row = build_mother_journal_record(mother)
    row["gate_evidence_sha256"] = _sha(row["gate_evidence"])
    row.pop("event_sha256")
    row["event_sha256"] = _sha(row)
    assert replay_mother_decision_event_v1(row)["reason_codes"] == ["MOTHER_CANDIDATE_DIRECTION_INVALID"]


def _directional_mother_fixture(candidate_direction="LONG", proposal_direction="LONG"):
    mother = _mother()
    final_decision = proposal_direction if proposal_direction in ("LONG", "SHORT") else "NO_TRADE"
    mother["decision"] = final_decision
    mother["reason_codes"] = []
    mother["strategy_proposal"] = {
        "decision": proposal_direction, "direction": proposal_direction,
        "policy_version": "test-policy-v1", "reason_codes": [],
    }
    mother["strategy_family_paper_lane"]["selected_candidate"] = {
        "direction": candidate_direction, "event_id": "candidate-directional-1",
        "entry": 100, "stop_loss": 98, "take_profit": 106,
    }
    mother["consensus"] = {
        "decision": proposal_direction, "direction": proposal_direction,
        "conflict_class": "CONSENSUS", "reason_codes": [],
    }
    mother["stages"][3]["state"] = "CONFIRMED"
    mother["stages"][3]["reason_codes"] = []
    mother["stages"][4]["state"] = "APPROVED"
    mother["stages"][4]["reason_codes"] = []
    mother["stages"][5]["decision"] = final_decision
    mother["stages"][5]["reason_codes"] = []
    mother["stages"][5]["mother_authority"] = {
        "contract_version": "hes-mother-authority-contract-v1",
        "final_arbiter": "MOTHER",
        "candidate_direction": candidate_direction,
        "proposal_direction": proposal_direction,
        "candidate_present": True,
        "candidate_proposal_conflict": False,
        "conflict_policy": "NO_TRADE_FAIL_CLOSED",
        "candidate_can_override_proposal": False,
        "candidate_can_bypass_confirmation_or_risk": False,
        "final_decision": final_decision,
    }
    return mother


def test_mother_journal_replay_verifies_direction_only_when_proposal_and_all_gates_agree():
    mother = _directional_mother_fixture()
    row = build_mother_journal_record(mother)
    replay = replay_mother_decision_event_v1(row)

    assert replay["status"] == "VERIFIED"
    assert replay["decision"] == "LONG"
    assert replay["direction"] == "LONG"
    assert replay["candidate_direction"] == "LONG"
    assert replay["proposal_direction"] == "LONG"
    assert replay["execution_enabled"] is False
    assert replay["orders_placed"] is False


def test_mother_journal_replay_rejects_candidate_promotion_without_proposal():
    from scripts.ops.mother_decision_journal_writer_v1 import _sha

    mother = _directional_mother_fixture(candidate_direction="LONG", proposal_direction="NONE")
    row = build_mother_journal_record(mother)
    # Simulate a forged directional final decision while retaining a candidate
    # and a non-directional legacy Proposal. Re-signing the event must not
    # turn an unauthorized Candidate into a Mother-approved direction.
    row["decision"] = "LONG"
    row["direction"] = "LONG"
    row["final_direction"] = "LONG"
    row["gate_evidence"]["stages"][5]["decision"] = "LONG"
    row["gate_evidence"]["stages"][5]["mother_authority"]["final_decision"] = "LONG"
    row["gate_evidence_sha256"] = _sha(row["gate_evidence"])
    row.pop("event_sha256")
    row["event_sha256"] = _sha(row)
    replay = replay_mother_decision_event_v1(row)
    assert replay["status"] == "UNVERIFIABLE"
    assert replay["reason_codes"] == ["MOTHER_FINAL_DECISION_NOT_PROPOSAL_AUTHORIZED"]


def test_mother_replay_preserves_downstream_orchestrator_risk_veto():
    mother = _directional_mother_fixture()
    mother["decision"] = "NO_TRADE"
    mother["reason_codes"] = ["AGENT_GATE_NOT_PASSED:risk"]
    mother["stages"][4]["state"] = "REJECTED"
    mother["stages"][4]["reason_codes"] = ["RISK_GATE_NOT_APPROVED"]
    # The Decision specialist still records its own LONG result, but the
    # final Mother orchestrator vetoes it after evaluating the Risk stage.
    row = build_mother_journal_record(mother)
    replay = replay_mother_decision_event_v1(row)

    assert row["gate_evidence"]["stages"][5]["decision"] == "LONG"
    assert row["gate_evidence"]["stages"][5]["mother_authority"]["final_decision"] == "LONG"
    assert replay["status"] == "VERIFIED"
    assert replay["decision"] == "NO_TRADE"
    assert replay["direction"] == "NONE"
    assert replay["execution_enabled"] is False
    assert replay["orders_placed"] is False


def test_mother_root_reason_change_changes_journal_idempotency_identity():
    first = build_mother_journal_record(_mother())
    changed_mother = _mother()
    changed_mother["reason_codes"].append("MOTHER_ROOT_REASON_CHANGED")
    second = build_mother_journal_record(changed_mother)

    assert first["event_id"] != second["event_id"]
    assert first["gate_evidence_sha256"] != second["gate_evidence_sha256"]
    assert first["event_sha256"] != second["event_sha256"]
