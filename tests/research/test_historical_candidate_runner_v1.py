import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = ROOT / "scripts/run_historical_candidate_evaluation_v1.py"
SPEC = importlib.util.spec_from_file_location("historical_candidate_runner_v1", RUNNER_PATH)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


def indicator_row(**overrides):
    row = {
        "event_id": "indicator-event-1",
        "strategy_variant_id": "trend_confirmation",
        "strategy_family_version": "hes-indicator-strategy-family-v1.0.0",
        "direction": "LONG",
        "entry_open_time": 1_700_000_100,
        "entry": 30000.0,
        "stop_loss": 29700.0,
        "take_profit": 30600.0,
        "market_regime": "TREND",
        "reason_codes": ["TREND_CONFIRMATION"],
        "data_manifest_sha256": "a" * 64,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "research_only": True,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    row.update(overrides)
    return row


def candle(open_time, **overrides):
    row = {
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "open_time": open_time,
        "close_time": open_time + 900,
        "open": 30000.0,
        "high": 30100.0,
        "low": 29900.0,
        "close": 30050.0,
        "volume": 2.0,
        "quote_volume": 60000.0,
        "closed": True,
    }
    row.update(overrides)
    return row


def test_precomputed_indicator_uses_next_open_as_candidate_time():
    candidate = RUNNER.normalize_precomputed_indicator(
        indicator_row(), "b" * 64, "hes-indicator-strategy-family-v1.0.0",
        {"trend_confirmation", "momentum_breakout", "range_mean_reversion"},
    )
    assert candidate["candidate_time"] == 1_700_000_100
    assert candidate["entry"] == 30000.0
    assert candidate["independence_group_id"] == "indicator_strategy:trend_confirmation"
    assert candidate["evaluation_data_manifest_sha256"] == "b" * 64
    assert candidate["candidate_source_data_manifest_sha256"] == "a" * 64


def test_precomputed_indicator_is_research_only_and_cannot_gain_authority():
    candidate = RUNNER.normalize_precomputed_indicator(
        indicator_row(), "b" * 64, "hes-indicator-strategy-family-v1.0.0",
        {"trend_confirmation", "momentum_breakout", "range_mean_reversion"},
    )
    assert candidate["research_only"] is True
    assert candidate["candidate_generation_authorized"] is False
    assert candidate["decision_authority"] is False
    assert candidate["risk_gate_bypass"] is False
    assert candidate["execution_enabled"] is False
    assert candidate["orders_placed"] is False


@pytest.mark.parametrize("field,value", [
    ("candidate_generation_authorized", True),
    ("decision_authority", True),
    ("risk_gate_bypass", True),
    ("execution_enabled", True),
    ("orders_placed", True),
])
def test_precomputed_indicator_rejects_authority_flags(field, value):
    with pytest.raises(ValueError, match="AUTHORITY_FLAG_INVALID"):
        RUNNER.normalize_precomputed_indicator(
            indicator_row(**{field: value}), "b" * 64,
            "hes-indicator-strategy-family-v1.0.0",
            {"trend_confirmation", "momentum_breakout", "range_mean_reversion"},
        )


def test_validate_rows_accepts_contiguous_closed_candles():
    RUNNER.validate_rows([candle(0), candle(900)], "15m")


def test_validate_rows_rejects_gap_or_duplicate():
    with pytest.raises(ValueError, match="GAP_OR_DUPLICATE"):
        RUNNER.validate_rows([candle(0), candle(1800)], "15m")


def test_validate_rows_rejects_unaligned_timestamp():
    with pytest.raises(ValueError, match="UNALIGNED_OPEN_TIME"):
        RUNNER.validate_rows([candle(1)], "15m")


def test_validate_rows_rejects_invalid_ohlc_geometry():
    with pytest.raises(ValueError, match="INVALID_OHLC_GEOMETRY"):
        RUNNER.validate_rows([candle(0, high=29999.0)], "15m")


def test_barrier_diagnostics_counts_collisions_and_gap_fills():
    rows = [
        {"status": "RESOLVED", "exit_fill_type": "STOP_GAP",
         "same_candle_tp_sl_collision": False},
        {"status": "RESOLVED", "exit_fill_type": "STOP_TOUCH",
         "same_candle_tp_sl_collision": True},
        {"status": "RESOLVED", "exit_fill_type": "TARGET_TOUCH",
         "same_candle_tp_sl_collision": False},
        {"status": "CENSORED", "exit_fill_type": None,
         "same_candle_tp_sl_collision": False},
    ]
    summary = RUNNER.barrier_diagnostics(rows)
    assert summary["resolved_positions"] == 3
    assert summary["same_candle_tp_sl_collisions"] == 1
    assert summary["same_candle_collision_rate"] == pytest.approx(1 / 3)
    assert summary["stop_gap_fills"] == 1
    assert summary["stop_touch_fills"] == 1
    assert summary["target_touch_fills"] == 1
    assert summary["target_gap_fills"] == 0


def test_summarize_group_reports_gross_edge_and_cost_drag():
    rows = [
        {"status": "RESOLVED", "net_r": 0.5, "gross_r": 0.8,
         "direction": "LONG", "entry_timestamp": 1704067200},
        {"status": "RESOLVED", "net_r": -0.25, "gross_r": 0.1,
         "direction": "SHORT", "entry_timestamp": 1706745600},
    ]
    summary = RUNNER.summarize_group(rows)
    assert summary["mean_gross_r"] == pytest.approx(0.45)
    assert summary["mean_cost_drag_r"] == pytest.approx(0.325)
    assert summary["gross_win_rate"] == pytest.approx(1.0)
    assert summary["gross_profit_factor"] == "INF"
    assert summary["mean_net_r"] == pytest.approx(0.125)


def test_precomputed_indicator_rejects_unknown_variant():
    with pytest.raises(ValueError, match="VARIANT_NOT_ALLOWED"):
        RUNNER.normalize_precomputed_indicator(
            indicator_row(strategy_variant_id="unfrozen_variant"), "b" * 64,
            "hes-indicator-strategy-family-v1.0.0", {"trend_confirmation"},
        )


def test_precomputed_indicator_rejects_family_version_mismatch():
    with pytest.raises(ValueError, match="FAMILY_VERSION_MISMATCH"):
        RUNNER.normalize_precomputed_indicator(
            indicator_row(strategy_family_version="hes-indicator-strategy-family-v0.9.0"),
            "b" * 64, "hes-indicator-strategy-family-v1.0.0",
            {"trend_confirmation", "momentum_breakout", "range_mean_reversion"},
        )
