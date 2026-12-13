from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

from forward.range_research_observer_v1 import (
    build_range_input_window_provenance,
    validate_range_shadow_report,
)
import scripts.run_range_strategy_forward_shadow_v2 as runner


def _rows(timeframe, start, count, seconds):
    rows = []
    for index in range(count):
        open_time = start + index * seconds
        price = 100.0 + (index % 7) * 0.1
        rows.append({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": timeframe,
            "open_time": open_time,
            "close_time": open_time + seconds,
            "open": price,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price + 0.2,
            "volume": 10.0,
            "quote_volume": 1000.0,
            "closed": True,
        })
    return rows


def test_shadow_runner_publishes_causal_latest_observation_consumable_by_mother(tmp_path, monkeypatch):
    start = 1_700_000_000
    rows_4h = _rows("4h", start, 220, 14_400)
    rows_1h = _rows("1h", start, 220, 3_600)
    rows_15m = _rows("15m", rows_4h[-1]["close_time"], 240, 900)
    rows_1m = _rows("1m", rows_15m[0]["open_time"], 1, 60)
    paths = {}
    rows_by_timeframe = {"15m": rows_15m, "1h": rows_1h, "4h": rows_4h, "1m": rows_1m}
    for timeframe, rows in rows_by_timeframe.items():
        path = tmp_path / f"{timeframe}.jsonl"
        path.write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8",
        )
        paths[timeframe] = path

    output_dir = tmp_path / "data" / "forward"
    output_dir.mkdir(parents=True)
    monkeypatch.setattr(runner, "FILES", paths)
    monkeypatch.setattr(runner, "DATA", output_dir)
    # Sealed JSONL reader contract: provide parsed logical rows and deterministic logical hashes.
    monkeypatch.setattr(
        runner, "read_jsonl_records",
        lambda path: [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line],
    )
    monkeypatch.setattr(runner, "logical_sha256", lambda path: "e" * 64)

    def no_candidate(*, observed_at, cost_model, **kwargs):
        return SimpleNamespace(
            family_id="range_mean_reversion",
            family_version="hes-range-mean-reversion-v2.0.0-research",
            policy_id="HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
            policy_version="2.0.0-research",
            state="NO_CANDIDATE",
            direction="NONE",
            observed_at=observed_at.isoformat(),
            entry_reference=None,
            stop_loss=None,
            take_profit=None,
            gross_rr=None,
            net_rr_estimate=None,
            cost_model_id=cost_model.model_id,
            cost_model_verified=False,
            feature_snapshot={"adx_14_15m": 31.0},
            reason_codes=("TREND_STRENGTH_TOO_HIGH",),
            research_only=True,
            candidate_generation_authorized=False,
            confirmation_approved=False,
            risk_approved=False,
            execution_enabled=False,
            orders_placed=False,
        )

    monkeypatch.setattr(runner, "evaluate_range_strategy", no_candidate)
    runner.main()

    report_path = output_dir / "range_strategy_v2_forward_shadow_latest.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    expected_close = rows_15m[-1]["close_time"]
    latest = report["latest_observation"]
    assert latest["last_closed_15m_close_time"] == expected_close
    assert latest["state"] == "NO_CANDIDATE"
    assert latest["reason_codes"] == ["TREND_STRENGTH_TOO_HIGH"]
    assert set(latest["input_window_sha256"]) == {"15m", "1h", "4h"}
    assert latest["candidate_generation_authorized"] is False
    assert latest["confirmation_approved"] is False
    assert latest["risk_approved"] is False
    assert latest["execution_enabled"] is False
    assert latest["orders_placed"] is False

    expected_windows = build_range_input_window_provenance(
        rows_by_timeframe, expected_close_time=expected_close,
    )
    verified = validate_range_shadow_report(
        report,
        expected_close_time=expected_close,
        expected_input_window_sha256=expected_windows["input_window_sha256"],
        expected_input_window_candles=expected_windows["input_window_candles"],
        now=datetime.now(timezone.utc),
    )
    assert verified["observer_status"] == "VERIFIED"
    assert verified["reason_codes"] == ["TREND_STRENGTH_TOO_HIGH"]
    assert verified["precision_entry_1m"]["status"] == "NOT_EVALUATED_FOR_CAUSAL_OBSERVATION"
