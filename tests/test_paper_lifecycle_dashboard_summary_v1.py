import json
from datetime import datetime, timedelta, timezone

from web.mother_runtime_dashboard_view import _read_paper_lifecycle_runtime_summary


NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def _report(*, updated_at=None, runtime=None):
    position = {
        "position_id": "paper-position-1", "symbol": "BTC_USDT",
        "timeframe": "15m", "side": "LONG", "quantity": "0.5",
        "entry_price": "100.05", "stop_price": "99", "take_profit": "105",
        "opened_at": "2026-12-11T11:45:00+00:00", "entry_fee": "0.05",
        "estimated_exit_cost": "0.05", "source_event_id": "candidate-1",
    }
    default_runtime = {
        "status": "TRACKING", "reason_codes": [],
        "processed_candidate_ids": ["candidate-1"],
        "lifecycle_results": [{"status": "PAPER_POSITION_OPENED"}],
        "portfolio_check": {
            "name": "portfolio_exposure", "state": "FAIL",
            "evidence_ref": "paper-runtime:v1;state=FAIL",
            "observed_at": NOW.isoformat(),
        },
        "snapshot": {
            "status": "VERIFIED", "equity": "10001.25",
            "realized_pnl": "1.25", "unrealized_pnl": "0.50",
            "gross_exposure": "50.025", "open_risk_to_stop": "0.525",
            "open_position_count": 1, "open_positions": [position],
            "event_count": 1, "reason_codes": [],
        },
        "entries_today": 1, "max_entries_per_utc_day": 3,
        "execution_enabled": False, "orders_placed": False,
    }
    return {
        "schema": "hes_strategy_policy_v2_forward_evaluation",
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "updated_at": (updated_at or NOW).isoformat(),
        "paper_lifecycle_runtime": runtime if runtime is not None else default_runtime,
    }


def _write_report(root, payload):
    path = root / "data" / "forward" / "strategy_policy_v2_eval_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_dashboard_exposes_verified_paper_positions_pnl_risk_and_daily_cap(tmp_path):
    _write_report(tmp_path, _report())
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "TRACKING"
    assert result["freshness_status"] == "FRESH"
    assert result["portfolio_check"]["state"] == "FAIL"
    assert result["snapshot"]["realized_pnl"] == "1.25"
    assert result["snapshot"]["unrealized_pnl"] == "0.50"
    assert result["snapshot"]["open_positions"][0]["position_id"] == "paper-position-1"
    assert result["entries_today"] == 1
    assert result["max_entries_per_utc_day"] == 3
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_stale_runtime_report_is_labeled_stale_not_current(tmp_path):
    _write_report(tmp_path, _report(updated_at=NOW - timedelta(seconds=901)))
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "STALE"
    assert result["freshness_status"] == "STALE"
    assert result["snapshot"]["open_position_count"] == 1


def test_disabled_runtime_is_visible_without_inventing_empty_ledger(tmp_path):
    runtime = {
        "status": "DISABLED", "reason_codes": [], "snapshot": None,
        "portfolio_check": None, "entries_today": None,
        "max_entries_per_utc_day": None, "execution_enabled": False,
        "orders_placed": False,
    }
    _write_report(tmp_path, _report(runtime=runtime))
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "DISABLED"
    assert result["snapshot"] is None
    assert result["portfolio_check"] is None


def test_missing_or_future_dated_report_fails_closed(tmp_path):
    missing = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert missing["status"] == "UNKNOWN"
    assert missing["reason_codes"] == ["PAPER_RUNTIME_REPORT_UNAVAILABLE"]

    _write_report(tmp_path, _report(updated_at=NOW + timedelta(seconds=31)))
    future = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert future["status"] == "UNKNOWN"
    assert future["reason_codes"] == ["PAPER_RUNTIME_REPORT_FUTURE_DATED"]


def test_unsafe_runtime_execution_flags_or_position_count_fail_closed(tmp_path):
    payload = _report()
    payload["paper_lifecycle_runtime"]["orders_placed"] = True
    _write_report(tmp_path, payload)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_SAFETY_FLAGS_INVALID"]

    payload = _report()
    payload["paper_lifecycle_runtime"]["snapshot"]["open_position_count"] = 0
    _write_report(tmp_path, payload)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_OPEN_POSITION_COUNT_MISMATCH"]


def test_symlinked_runtime_report_is_rejected(tmp_path):
    target = tmp_path / "report-target.json"
    target.write_text(json.dumps(_report()), encoding="utf-8")
    path = tmp_path / "data" / "forward" / "strategy_policy_v2_eval_report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_REPORT_PATH_UNSAFE"]



def test_blocked_snapshot_is_not_exposed_as_verified_positions(tmp_path):
    payload = _report()
    payload["paper_lifecycle_runtime"]["snapshot"]["status"] = "BLOCKED"
    payload["paper_lifecycle_runtime"]["snapshot"]["reason_codes"] = ["LEDGER_REPLAY_BLOCKED"]
    _write_report(tmp_path, payload)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_STATUS_SNAPSHOT_INCONSISTENT"]
    assert result["snapshot"] is None


def test_disabled_runtime_with_snapshot_is_inconsistent_and_unknown(tmp_path):
    runtime = {
        "status": "DISABLED", "reason_codes": [],
        "snapshot": {"status": "VERIFIED", "open_position_count": 0, "open_positions": []},
        "portfolio_check": None, "entries_today": None,
        "max_entries_per_utc_day": None, "execution_enabled": False,
        "orders_placed": False,
    }
    _write_report(tmp_path, _report(runtime=runtime))
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_DISABLED_STATE_INCONSISTENT"]



def test_invalid_report_schema_and_stale_portfolio_check_fail_closed(tmp_path):
    payload = _report()
    payload["schema"] = "unknown_schema"
    _write_report(tmp_path, payload)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_REPORT_SCHEMA_INVALID"]

    payload = _report()
    payload["paper_lifecycle_runtime"]["portfolio_check"]["observed_at"] = (
        NOW - timedelta(seconds=901)
    ).isoformat()
    _write_report(tmp_path, payload)
    result = _read_paper_lifecycle_runtime_summary(data_root=tmp_path, observed_at=NOW)
    assert result["status"] == "UNKNOWN"
    assert result["reason_codes"] == ["PAPER_RUNTIME_RISK_CHECK_STALE_OR_FUTURE"]
