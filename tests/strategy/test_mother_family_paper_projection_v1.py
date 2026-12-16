import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from forward.strategy_family_oos_preregistration_v1 import (
    NO_TRADE_BASELINE_POLICY_ID,
    build_family_oos_preregistration,
    validate_matched_baseline_event,
)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_strategy_policy_v2_forward_eval.py"
spec = importlib.util.spec_from_file_location("strategy_policy_v2_forward_eval_projection", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def _hashes():
    return {
        "mother_snapshot_sha256": "a" * 64,
        "mother_audit_sha256": "b" * 64,
        "mother_trace_id": "c" * 64,
        "news_snapshot_sha256": "d" * 64,
        "news_brief_sha256": "e" * 64,
    }


def _mother_event():
    candidate = {
        "event_id": "family-paper:test-001", "candidate_observed_at": 1_700_000_000,
        "family_id": "indicator_strategy", "family_version": "hes-indicator-strategy-family-v1.0.0",
        "variant_id": "trend_confirmation",
        "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY", "direction": "SHORT",
        "reference_price": 100.0, "stop_loss": 110.0, "take_profit": 70.0, "rr": 3.0,
        "entry_semantics": "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL",
        "parent_family_id": "trend_breakout", "paper_candidate_generation_authorized": True,
        "decision_authority": False, "risk_gate_bypass": False,
        "execution_enabled": False, "orders_placed": False, "precision_entry_1m_ready": True,
        "regime_consensus": {"status": "ALIGNED", "direction": "SHORT", "structure_regime": "DOWNTREND"},
        "confirmation": {"state": "CONFIRMED_SHORT", "reason_codes": []},
        "risk": {"state": "RISK_APPROVED", "reason_codes": []},
        "strategy_family_route": {
            "family_id": "trend_breakout", "family_version": "trend-breakout-v2",
            "activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
            "paper_candidate_generation_authorized": True,
            "candidate_generation_authorized": False,
            "execution_enabled": False, "orders_placed": False,
        },
    }
    return {
        "schema": "hes_mother_decision_journal_event_v1", "event_id": "hes-mother:test-001",
        "observed_at": "2023-11-14T22:13:20+00:00", "source": "gateio_public_spot",
        "symbol": "BTC_USDT", "timeframe": "15m", "decision": "NO_TRADE",
        "reason_codes": ["FINAL_POLICY_APPROVAL_REQUIRED"], "witness_verified": True,
        "execution_enabled": False, "orders_placed": False, "outcomes_inferred": False,
        "source_hashes": _hashes(),
        "gate_evidence": {"strategy_family_paper_lane": {
            "paper_candidate_generation_authorized": True, "selected_candidate": candidate,
        }},
    }


def test_mother_candidate_projects_once_into_existing_preapproval_paper_ledger(tmp_path, monkeypatch):
    journal = tmp_path / "trade_journal_v2.jsonl"
    candidates = tmp_path / "strategy_policy_v2_eval_candidates.jsonl"
    code_hashes = {"strategy_source_sha256": "1" * 64, "evaluator_source_sha256": "2" * 64}
    monkeypatch.setattr(mod, "load_oos_preregistrations", lambda: {})
    monkeypatch.setattr(mod, "load_matched_baseline_events", lambda path: {})
    monkeypatch.setattr(mod, "provenance_fields", lambda: {
        "run_id": "run-mother-projector-001",
        "service_name": "strategy_policy_v2_forward_evaluator",
        "code_release_id": "a" * 40,
        "source_hashes": code_hashes,
        "source_manifest_sha256": "3" * 64,
        "run_manifest_sha256": "4" * 64,
    })
    journal.write_text(json.dumps(_mother_event()) + "\n")
    first = mod.project_mother_family_candidates(
        journal_path=journal, candidates_path=candidates,
        baseline_path=tmp_path / "strategy_family_matched_baseline_v1.jsonl",
        now=1_700_000_100,
    )
    second = mod.project_mother_family_candidates(
        journal_path=journal, candidates_path=candidates,
        baseline_path=tmp_path / "strategy_family_matched_baseline_v1.jsonl",
        now=1_700_000_100,
    )
    assert len(first) == 1 and second == []
    row = first[0]
    assert row["candidate_event_id"] == "family-paper:test-001"
    assert row["strategy_family_id"] == "trend_breakout"
    assert row["strategy_variant_id"] == "trend_confirmation"
    assert row["mother_event_id"] == "hes-mother:test-001"
    assert len(row["mother_event_sha256"]) == 64
    assert row["mother_source_hashes"] == _hashes()
    assert row["run_id"] == "run-mother-projector-001"
    assert row["source_hashes"] == code_hashes
    assert row["source_manifest_sha256"] == "3" * 64
    assert row["preapproval_paper_eligible"] is True
    assert row["final_gate_decision"] == "NO_TRADE"
    assert row["entry_semantics"] == "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL"
    assert row["execution_enabled"] is False and row["orders_placed"] is False
    assert len(candidates.read_text().splitlines()) == 1
    baseline_path = tmp_path / "strategy_family_matched_baseline_v1.jsonl"
    baseline_rows = [json.loads(line) for line in baseline_path.read_text().splitlines() if line]
    assert len(baseline_rows) == 1
    assert validate_matched_baseline_event(baseline_rows[0])
    assert baseline_rows[0]["baseline_policy_id"] == NO_TRADE_BASELINE_POLICY_ID
    assert baseline_rows[0]["baseline_net_R"] == 0.0
    assert row["baseline_match_id"] == baseline_rows[0]["baseline_match_id"]
    assert row["baseline_evidence_status"] == "MATCHED"


def test_mother_candidate_projection_rejects_live_authority_or_unwitnessed_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "load_oos_preregistrations", lambda: {})
    monkeypatch.setattr(mod, "load_matched_baseline_events", lambda path: {})
    journal = tmp_path / "trade_journal_v2.jsonl"
    candidates = tmp_path / "strategy_policy_v2_eval_candidates.jsonl"
    row = _mother_event()
    row["witness_verified"] = False
    journal.write_text(json.dumps(row) + "\n")
    assert mod.project_mother_family_candidates(
        journal_path=journal, candidates_path=candidates, now=1_700_000_100,
    ) == []
    row = _mother_event()
    row["witness_verified"] = True
    row["gate_evidence"]["strategy_family_paper_lane"]["selected_candidate"]["strategy_family_route"]["candidate_generation_authorized"] = True
    journal.write_text(json.dumps(row) + "\n")
    assert mod.project_mother_family_candidates(
        journal_path=journal, candidates_path=candidates, now=1_700_000_100,
    ) == []


def test_active_candidate_reconciliation_recovers_only_unresolved_candidates(tmp_path, monkeypatch):
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidates.write_text("\n".join(json.dumps({
        "candidate_event_id": cid, "candidate_time": 1_700_000_000, "direction": "SHORT",
        "entry": 100, "stop_loss": 110, "take_profit": 70,
        "execution_enabled": False, "orders_placed": False,
    }) for cid in ("cand-a", "cand-b")) + "\n")
    outcomes.write_text(json.dumps({"candidate_event_id": "cand-a", "outcome": "wins"}) + "\n")
    monkeypatch.setattr(mod, "CAND", candidates)
    monkeypatch.setattr(mod, "OUT", outcomes)
    state = {"active": []}
    assert mod.reconcile_active_candidates(state) == 1
    assert [x["candidate_event_id"] for x in state["active"]] == ["cand-b"]
    assert mod.reconcile_active_candidates(state) == 0


def test_outcome_event_ids_are_unique_for_multiple_family_candidates_on_same_candle():
    a = mod._outcome_event_id("family-paper:a", "outcome")
    b = mod._outcome_event_id("family-paper:b", "outcome")
    assert a != b
    assert a == mod._outcome_event_id("family-paper:a", "outcome")
    assert mod._outcome_event_id("family-paper:a", "timeout") != a


def test_mother_candidate_gets_frozen_variant_oos_assignment(tmp_path, monkeypatch):
    mother = _mother_event()
    candidate = mother["gate_evidence"]["strategy_family_paper_lane"]["selected_candidate"]
    candidate_time = datetime.now(timezone.utc) + timedelta(days=2)
    mother["observed_at"] = candidate_time.isoformat()
    candidate["candidate_observed_at"] = int(candidate_time.timestamp())
    candidate["variant_id"] = "momentum_breakout"
    candidate["strategy_family_route"]["family_version"] = "trend-breakout-v2"

    train_start = candidate_time - timedelta(minutes=5)
    train_end = candidate_time + timedelta(days=1)
    oos_start = train_end + timedelta(days=1)
    oos_end = oos_start + timedelta(days=20)
    protocol = build_family_oos_preregistration(
        preregistration_id="mother-trend-momentum-prereg-001",
        family_id="trend_breakout",
        family_version="trend-breakout-v2",
        strategy_variant_id="momentum_breakout",
        train_start_at=train_start.isoformat(),
        train_end_at=train_end.isoformat(),
        oos_start_at=oos_start.isoformat(),
        oos_end_at=oos_end.isoformat(),
        purge_seconds=86400,
        source_manifest_sha256="3" * 64,
        baseline_source_sha256="4" * 64,
        hypothesis_id="HES-MOTHER-TREND-MOMENTUM-001",
        multiple_testing_family="trend-breakout-mother-variants-v1",
    )
    monkeypatch.setattr(mod, "provenance_fields", lambda: {
        "run_id": "run-mother-projector-002",
        "service_name": "strategy_policy_v2_forward_evaluator",
        "code_release_id": "a" * 40,
        "source_hashes": {"strategy_source_sha256": "1" * 64},
        "source_manifest_sha256": "3" * 64,
        "run_manifest_sha256": "5" * 64,
    })
    monkeypatch.setattr(mod, "load_oos_preregistrations", lambda: {
        protocol["preregistration_id"]: protocol,
    })
    monkeypatch.setattr(mod, "load_matched_baseline_events", lambda path: {})

    journal = tmp_path / "trade_journal_v2.jsonl"
    candidates = tmp_path / "strategy_policy_v2_eval_candidates.jsonl"
    journal.write_text(json.dumps(mother) + "\n")
    projected = mod.project_mother_family_candidates(
        journal_path=journal,
        candidates_path=candidates,
        baseline_path=tmp_path / "strategy_family_matched_baseline_v1.jsonl",
        now=int(candidate_time.timestamp()) + 1,
    )

    assert len(projected) == 1
    row = projected[0]
    assert row["strategy_variant_id"] == "momentum_breakout"
    assert row["preregistration_id"] == protocol["preregistration_id"]
    assert row["oos_assignment_status"] == "ASSIGNED"
    assert row["sample_role"] == "TRAIN"
    assert row["chronological_purged"] is True
