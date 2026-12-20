from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "build_historical_candidate_dataset_v1.py"
spec = importlib.util.spec_from_file_location("historical_dataset_builder_v1", MODULE)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def row(ts, price):
    return {
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "open_time": ts, "close_time": ts + 900,
        "open": price, "high": price + 2, "low": price - 2, "close": price + 1,
        "volume": 3.0, "quote_volume": 300.0, "closed": True,
    }


def test_early_archive_window_has_exact_27_months():
    assert len(mod.EARLY_MONTHS) == 27
    assert mod.EARLY_MONTHS[0] == "202101"
    assert mod.EARLY_MONTHS[-1] == "202303"


def test_five_year_15m_expected_count_is_exact():
    assert mod.EXPECTED_15M == 175296


def test_normalize_preserves_official_spot_scope_and_closed_semantics():
    normalized = mod.normalize_15m(row(0, 100.0), source_segment="test")
    assert normalized["source"] == "gateio_public_spot"
    assert normalized["timeframe"] == "15m"
    assert normalized["closed"] is True
    assert normalized["close_time"] == 900


def test_1h_aggregation_uses_ohlcv_and_utc_boundaries():
    rows = [row(i * 900, 100.0 + i) for i in range(4)]
    result = mod.aggregate_timeframe(rows, "1h")
    assert len(result) == 1
    candle = result[0]
    assert candle["open_time"] == 0
    assert candle["close_time"] == 3600
    assert candle["open"] == 100.0
    assert candle["close"] == 104.0
    assert candle["high"] == 105.0
    assert candle["low"] == 98.0
    assert candle["volume"] == 12.0
    assert candle["quote_volume"] == 1200.0


def test_4h_aggregation_requires_all_sixteen_closed_15m_bars():
    rows = [row(i * 900, 100.0 + i) for i in range(16)]
    result = mod.aggregate_timeframe(rows, "4h")
    assert len(result) == 1
    assert result[0]["close_time"] == 14400
    assert result[0]["source_15m_rows"] == 16


def test_aggregation_fails_closed_on_missing_bar():
    rows = [row(i * 900, 100.0 + i) for i in range(4)]
    rows.pop(2)
    try:
        mod.aggregate_timeframe(rows, "1h")
    except ValueError as exc:
        assert str(exc).startswith("INCOMPLETE_1H_BUCKET")
    else:
        raise AssertionError("incomplete 1h group must fail closed")
