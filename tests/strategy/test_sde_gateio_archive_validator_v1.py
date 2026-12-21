import pytest

from scripts.validate_sde_gateio_archive_v1 import (
    _aggregate_add,
    _aggregate_matches,
    validate_candle_row,
)


def _row(open_time=900):
    return {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframe": "15m", "open_time": open_time, "close_time": open_time + 900,
        "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0,
        "volume": 2.0, "quote_volume": 202.0, "trades_count": 10,
        "closed": True,
    }


def test_canonical_closed_candle_is_accepted():
    validate_candle_row(_row(), timeframe="15m", expected_open_time=900)


@pytest.mark.parametrize("mutate,reason", [
    (lambda row: row.update(source="other"), "IDENTITY_MISMATCH"),
    (lambda row: row.update(closed=False), "CLOSED_FLAG_INVALID"),
    (lambda row: row.update(close_time=row["close_time"] + 1), "TIME_BOUNDARY_INVALID"),
    (lambda row: row.update(open_time=1800), "GAP_OR_DUPLICATE"),
    (lambda row: row.update(high=98.0), "OHLC_RANGE_INVALID"),
    (lambda row: row.update(volume=-1.0), "NONPOSITIVE_OR_NEGATIVE"),
    (lambda row: row.update(trades_count=-1), "TRADES_COUNT_INVALID"),
])
def test_bad_candle_fails_closed(mutate, reason):
    row = _row()
    mutate(row)
    with pytest.raises(ValueError, match=reason):
        validate_candle_row(row, timeframe="15m", expected_open_time=900)


def test_derived_timeframe_aggregate_matches_its_15m_source_rows():
    rows = []
    for index in range(4):
        row = _row(900 + index * 900)
        row.update(open=100.0 + index, high=103.0 + index,
                   low=98.0 - index, close=101.0 + index,
                   volume=2.0 + index, quote_volume=202.0 + index,
                   trades_count=10 + index)
        rows.append(row)
    aggregate = {}
    for row in rows:
        _aggregate_add(aggregate, 0, row)
    hourly = {
        "open": 100.0, "high": 106.0, "low": 95.0, "close": 104.0,
        "volume": 14.0, "quote_volume": 814.0, "trades_count": 46,
    }
    assert _aggregate_matches(aggregate[0], hourly)
    hourly["close"] = 103.0
    assert not _aggregate_matches(aggregate[0], hourly)
