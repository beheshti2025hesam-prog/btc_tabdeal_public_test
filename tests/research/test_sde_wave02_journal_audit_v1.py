import importlib.util
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("sde_wave02_audit", ROOT / "scripts/audit_sde_wave02_journals_v1.py")
audit = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = audit
spec.loader.exec_module(audit)

def test_independent_audit_accepts_valid_completed_hash_chain(tmp_path):
    path = tmp_path / "one.jsonl"
    events = [
        {"event_type": "NO_TRADE", "signal_time": 100, "reason": "NO_SIGNAL"},
        {"event_type": "RUN_COMPLETED", "run_status": "COMPLETED", "completed_market_event_count": 1, "market_event_type_counts": {"NO_TRADE": 1}},
    ]
    import research.sde_wave02_evaluator_v2 as runner
    runner.chain_write(path, events)
    result = audit.audit_ledger(path)
    assert result["checks"]["run_completed"] is True
    assert result["checks"]["chronology_verified"] is True
    assert result["market_events"] == 1

def test_independent_audit_rejects_missing_run_completed(tmp_path):
    path = tmp_path / "missing.jsonl"
    import research.sde_wave02_evaluator_v2 as runner
    runner.chain_write(path, [{"event_type": "NO_TRADE", "signal_time": 100}])
    result = audit.audit_ledger(path)
    assert result["passed"] is False
    assert any("RUN_COMPLETED" in error for error in result["errors"])

def test_independent_audit_rejects_chronology_inversion_even_with_valid_hashes(tmp_path):
    path = tmp_path / "out_of_order.jsonl"
    import research.sde_wave02_evaluator_v2 as runner
    runner.chain_write(path, [
        {"event_type": "NO_TRADE", "signal_time": 200},
        {"event_type": "NO_TRADE", "signal_time": 100},
        {"event_type": "RUN_COMPLETED", "run_status": "COMPLETED", "completed_market_event_count": 2, "market_event_type_counts": {"NO_TRADE": 2}},
    ])
    result = audit.audit_ledger(path)
    assert result["checks"]["hash_chain_valid"] is True
    assert result["checks"]["chronology_verified"] is False
    assert any("chronology" in error for error in result["errors"])

def test_runner_orders_events_and_requires_terminal_completion():
    import research.sde_wave02_evaluator_v2 as runner
    events = [
        {"event_type": "NO_TRADE", "signal_time": 200},
        {"event_type": "NO_TRADE", "signal_time": 100},
    ]
    ordered = runner.order_events(events)
    assert [event["signal_time"] for event in ordered] == [100, 200]
    assert runner.verify_event_order(ordered + [{
        "event_type": "RUN_COMPLETED",
        "completed_market_event_count": 2,
    }])
    assert not runner.verify_event_order(ordered)


def test_directory_audit_reports_all_six_journals_without_stopping_early(tmp_path):
    import research.sde_wave02_evaluator_v2 as runner
    for split in ("development_2021_2023", "exploratory_2024"):
        for hyp in ("BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"):
            path = tmp_path / f"{split}__{hyp}__journal_v2.jsonl"
            runner.chain_write(path, [{"event_type": "NO_TRADE", "signal_time": 100}])
    result = audit.audit_directory(tmp_path)
    assert result["journals_audited"] == 6
    assert result["all_passed"] is False
    assert len(result["failed_journals"]) == 6


def _write_six_completed_journals(directory, bad_sequence=False):
    import research.sde_wave02_evaluator_v2 as runner
    regimes = ["BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"]
    splits = ["development_2021_2023", "exploratory_2024"]
    for regime_rank, hyp in enumerate(regimes, 1):
        for split_rank, split in enumerate(splits, 1):
            sequence = (regime_rank - 1) * len(splits) + split_rank
            if bad_sequence and hyp == "BULL-VOLATILITY-01" and split == "development_2021_2023":
                sequence += 1
            completion = {
                "event_type": "RUN_COMPLETED",
                "run_status": "COMPLETED",
                "completed_market_event_count": 1,
                "market_event_type_counts": {"NO_TRADE": 1},
                "hypothesis_id": hyp,
                "split": split,
                "regime_execution_order": regimes,
                "regime_execution_rank": regime_rank,
                "split_execution_order": splits,
                "split_execution_rank": split_rank,
                "global_run_sequence": sequence,
            }
            name = f"{split}__{hyp}__journal_v2.jsonl"
            runner.chain_write(directory / name, [
                {"event_type": "NO_TRADE", "signal_time": 100},
                completion,
            ])

def test_directory_audit_accepts_six_completed_cycles_in_required_order(tmp_path):
    _write_six_completed_journals(tmp_path)
    result = audit.audit_directory(tmp_path)
    assert result["all_passed"] is True
    assert result["journals_audited"] == 6
    assert all(report["checks"]["regime_sequence_verified"] for report in result["journals"].values())

def test_directory_audit_rejects_wrong_bull_bear_range_sequence(tmp_path):
    _write_six_completed_journals(tmp_path, bad_sequence=True)
    result = audit.audit_directory(tmp_path)
    assert result["all_passed"] is False
    assert any("global run sequence" in error for errors in result["failed_journals"].values() for error in errors)
