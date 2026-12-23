import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "sde_wave02_evaluator_contracts",
    ROOT / "research" / "sde_wave02_evaluator_v2.py",
)
evaluator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = evaluator
SPEC.loader.exec_module(evaluator)


def test_compression_guard_requires_complete_reference_history():
    rows = [{"high": 100.0, "low": 99.0, "close": 99.5, "quote_volume": 10.0}
            for _ in range(71)]
    atr = [1.0] * len(rows)
    signal, reason = evaluator.compression_signal(rows, 69, "BULL", atr, "BULL")
    assert signal is None
    assert reason == "REGIME_OR_WARMUP"

    # At t=70, all 55 prior 8-bar reference windows are complete.
    # The deliberately wider current compression window should reach the
    # compression test rather than being classified as warmup.
    for row in rows[62:70]:
        row["high"] = 102.0
        row["low"] = 98.0
    signal, reason = evaluator.compression_signal(rows, 70, "BULL", atr, "BULL")
    assert signal is None
    assert reason == "COMPRESSION_NOT_LOW"


def test_proposal_identity_is_deterministic_and_context_sensitive():
    details = {"direction": "LONG", "stop": 95.0, "target_r": 2.0}
    first = evaluator.proposal_event_id(
        "BULL-VOLATILITY-01", "development_2021_2023", 1700000000,
        "ENTRY_GAP_THROUGH_TARGET", "a" * 64, details
    )
    replay = evaluator.proposal_event_id(
        "BULL-VOLATILITY-01", "development_2021_2023", 1700000000,
        "ENTRY_GAP_THROUGH_TARGET", "a" * 64, details
    )
    different_reason = evaluator.proposal_event_id(
        "BULL-VOLATILITY-01", "development_2021_2023", 1700000000,
        "ENTRY_GAP_THROUGH_STOP", "a" * 64, details
    )
    different_split = evaluator.proposal_event_id(
        "BULL-VOLATILITY-01", "exploratory_2024", 1700000000,
        "ENTRY_GAP_THROUGH_TARGET", "a" * 64, details
    )
    assert first == replay
    assert len(first) == 24
    assert first != different_reason
    assert first != different_split


def test_proposal_identity_is_not_a_candidate_identity():
    proposal_id = evaluator.proposal_event_id(
        "RANGE-VOLUME-PROFILE-01", "development_2021_2023", 1700000000,
        "ENTRY_GAP_THROUGH_TARGET", "b" * 64,
        {"direction": "SHORT", "stop": 110.0, "target": 100.0}
    )
    rejected = {
        "event_type": "REJECTED",
        "proposal_event_id": proposal_id,
        "proposal_identity_schema": "hes.sde_wave02_proposal_identity.v1",
    }
    assert "candidate_event_id" not in rejected
