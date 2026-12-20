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
        "strategy_family_version": "indicator-v1",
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
    candidate = RUNNER.normalize_precomputed_indicator(indicator_row(), "b" * 64)
    assert candidate["candidate_time"] == 1_700_000_100
    assert candidate["entry"] == 30000.0
    assert candidate["independence_group_id"] == "indicator_strategy:trend_confirmation"
    assert candidate["evaluation_data_manifest_sha256"] == "b" * 64
    assert candidate["candidate_source_data_manifest_sha256"] == "a" * 64


def test_precomputed_indicator_is_research_only_and_cannot_gain_authority():
    candidate = RUNNER.normalize_precomputed_indicator(indicator_row(), "b" * 64)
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
        RUNNER.normalize_precomputed_indicator(indicator_row(**{field: value}), "b" * 64)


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
