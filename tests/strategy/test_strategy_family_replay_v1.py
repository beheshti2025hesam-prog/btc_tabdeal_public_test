from __future__ import annotations
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("strategy_family_replay_v1", ROOT / "scripts/strategy_family_replay_v1.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def candle(ts: int, tf: str = "15m", *, close: float = 100.0) -> dict:
    step = {"15m": 900, "1h": 3600, "4h": 14400}[tf]
    return {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": tf,
            "closed": True, "open_time": ts, "close_time": ts + step,
            "open": str(close), "high": str(close + 1), "low": str(close - 1),
            "close": str(close), "volume": "10"}


def test_mfi_handles_zero_positive_flow_without_division_error():
    rows = [candle(i * 900, close=100 - i) for i in range(20)]
    values = MODULE.mfi_series(rows)
    assert values[-1] == 0.0


def test_causal_rsi_series_leaves_warmup_unavailable():
    values = MODULE.rsi_series([float(100 + i) for i in range(20)])
    assert values[:14] == [None] * 14
    assert values[-1] == 100.0


def test_feed_validator_rejects_timestamp_gap():
    rows = [candle(0), candle(1800)]
    try:
        MODULE.validate_rows(rows, "15m")
    except ValueError as exc:
        assert "DATA_GAP_OR_DUPLICATE" in str(exc)
    else:
        raise AssertionError("gap was accepted")


def test_same_candle_stop_and_target_resolves_adversely():
    rows = [candle(0, close=100)]
    rows[0].update({"high": "112", "low": "88"})
    result = MODULE.simulate(rows, 0, "LONG", 100, 90, 110)
    assert result["outcome"] == "STOP_LOSS"
    assert result["ambiguous"] is True
    assert result["exit_price"] == 90


def test_cost_sensitivity_is_applied_in_basis_points():
    trades = [{"direction": "LONG", "entry": 100.0, "exit_price": 102.0, "hold_bars": 2, "outcome": "TAKE_PROFIT"}]
    ten = MODULE.metrics(trades, 10)
    fifty = MODULE.metrics(trades, 50)
    assert ten["expectancy_pct"] == 1.9
    assert fifty["expectancy_pct"] == 1.5


def test_no_pullback_predicate_is_claimed_as_tested():
    assert "trend_pullback" in MODULE.FAMILIES
    # This family is deliberately marked NOT_TESTABLE in the report until its
    # exact 15m predicate is frozen; the runner must not synthesize one.

def test_incomplete_max_holding_horizon_remains_pending_not_timeout():
    rows = [candle(i * 900, close=100.0) for i in range(8)]
    result = MODULE.simulate(rows, 0, "LONG", 100.0, 90.0, 110.0)
    assert result["outcome"] == "PENDING"
    assert result["exit_price"] is None


def test_pending_observation_is_not_included_in_resolved_metrics():
    pending = [{"direction": "LONG", "entry": 100.0, "exit_price": None,
                "hold_bars": 8, "outcome": "PENDING"}]
    result = MODULE.metrics(pending, 20)
    assert result["trade_count"] == 0
    assert result["pending_count"] == 1
    assert result["expectancy_pct"] is None


def test_causal_structure_replay_matches_existing_gate_pipeline():
    from datetime import datetime, timezone
    from forward.strategy_gate_pipeline_v1 import inspect_structure

    rows = []
    base = 1_794_000_000
    values = [100 + ((i % 8) - 4) * 1.7 + i * 0.015 for i in range(80)]
    for i, close in enumerate(values):
        rows.append({
            "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
            "closed": True, "open_time": base + i * 900, "close_time": base + (i + 1) * 900,
            "open": str(close - 0.2), "high": str(close + 1.0 + (i % 3) * 0.1),
            "low": str(close - 1.0 - (i % 2) * 0.1), "close": str(close), "volume": "10"
        })
    actual = MODULE.causal_structure_series(rows)
    for i in (20, 35, 50, 65, 79):
        observed = datetime.fromtimestamp(rows[i]["close_time"], timezone.utc)
        reference = inspect_structure(rows[:i + 1], observed)
        got = actual[i]
        assert got["regime"] == reference["regime"]
        assert got["labels"] == reference["labels"]
        assert got["events"] == reference["events"]


def test_causal_structure_prefix_is_unchanged_when_future_rows_are_appended():
    rows = [candle(i * 900, close=100 + (i % 5)) for i in range(20)]
    prefix = MODULE.causal_structure_series(rows[:10])
    extended = MODULE.causal_structure_series(rows)
    assert prefix[-1] == extended[9]
