from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
MODULE = ROOT / "scripts" / "run_strategy_policy_v2_forward_eval.py"
spec = importlib.util.spec_from_file_location("strategy_policy_v2_forward_eval_classes", MODULE)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def test_decision_classes_keep_blocked_and_no_trade_separate():
    assert mod.classify_decision_class("LONG", "NO_TRADE") == "BLOCKED"
    assert mod.classify_decision_class("NO_TRADE", "NO_TRADE") == "NO_TRADE"
    assert mod.classify_decision_class("LONG", "LONG") == "APPROVED"


def test_only_final_gate_approved_outcomes_are_trade_success_or_failure():
    assert mod.classify_outcome_class("wins", "LONG", True) == "TRADE_SUCCESS"
    assert mod.classify_outcome_class("losses", "SHORT", True) == "TRADE_FAILURE"
    assert mod.classify_outcome_class("timeouts", "LONG", True) == "TRADE_NEUTRAL"
    assert mod.classify_outcome_class("losses", "NO_TRADE", False) == "BLOCKED"
    assert mod.classify_outcome_class("wins", "LONG", False) == "COUNTERFACTUAL_RESEARCH_ONLY"


def test_block_reason_preserves_final_approval_hold_vs_gate_rejection():
    assert mod.classify_block_reason("NO_TRADE", True) == "FINAL_POLICY_APPROVAL_REQUIRED"
    assert mod.classify_block_reason("NO_TRADE", False) == "GATE_REJECTED"
    assert mod.classify_block_reason("LONG", True) is None


def test_sync_persists_blocked_candidate_and_hypothetical_outcome_classes(tmp_path, monkeypatch):
    import json
    candidates = tmp_path / "candidates.jsonl"
    outcomes = tmp_path / "outcomes.jsonl"
    candidates.write_text(json.dumps({
        "event_id": "candidate-1",
        "candidate_event_id": "candidate-1",
        "observed_at": "2026-12-15T10:00:00+00:00",
        "direction": "LONG",
        "final_gate_decision": "NO_TRADE",
        "preapproval_paper_eligible": False,
    }) + "\n", encoding="utf-8")
    outcomes.write_text(json.dumps({
        "event_id": "outcome-1",
        "candidate_event_id": "candidate-1",
        "resolved_at": "2026-12-15T11:00:00+00:00",
        "candidate_time": 1797338400,
        "direction": "LONG",
        "entry": 100.0,
        "stop_loss": 99.0,
        "take_profit": 103.0,
        "outcome": "losses",
        "final_gate_decision": "NO_TRADE",
        "preapproval_paper_eligible": False,
    }) + "\n", encoding="utf-8")
    monkeypatch.setattr(mod, "BASE", tmp_path)
    monkeypatch.setattr(mod, "CAND", candidates)
    monkeypatch.setattr(mod, "OUT", outcomes)
    mod.sync_outcomes_to_journal()
    journal_rows = mod._read_jsonl(tmp_path / "trade_journal_v2.jsonl")
    candidate_row = next(row for row in journal_rows if row["decision"] == "SHADOW_CANDIDATE")
    outcome_row = next(row for row in journal_rows if row["decision"] == "SHADOW_OUTCOME")
    assert candidate_row["candidate_class"] == "BLOCKED"
    assert candidate_row["block_reason_class"] == "GATE_REJECTED"
    assert outcome_row["outcome_class"] == "BLOCKED"
    assert outcome_row["outcome_semantics"] == "COUNTERFACTUAL_RESEARCH_ONLY"
    assert outcome_row["paper_fill_confirmed"] is False
