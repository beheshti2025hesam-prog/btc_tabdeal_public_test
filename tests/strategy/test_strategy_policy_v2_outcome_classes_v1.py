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
    assert mod.classify_outcome_class("wins", "LONG") == "TRADE_SUCCESS"
    assert mod.classify_outcome_class("losses", "SHORT") == "TRADE_FAILURE"
    assert mod.classify_outcome_class("timeouts", "LONG") == "TRADE_NEUTRAL"
    assert mod.classify_outcome_class("losses", "NO_TRADE") == "BLOCKED"


def test_block_reason_preserves_final_approval_hold_vs_gate_rejection():
    assert mod.classify_block_reason("NO_TRADE", True) == "FINAL_POLICY_APPROVAL_REQUIRED"
    assert mod.classify_block_reason("NO_TRADE", False) == "GATE_REJECTED"
    assert mod.classify_block_reason("LONG", True) is None
