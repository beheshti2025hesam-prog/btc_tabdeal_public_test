from types import SimpleNamespace

from scripts.run_range_strategy_v3_research import settle_trade, wilson_interval
from forward.universal_indicator_engine_v1 import OHLCVBar


def _bars(gap_open=None, high=106.0, low=94.0):
    out = []
    for i in range(66):
        op = 100.0
        if i == 2 and gap_open is not None:
            op = gap_open
        hi, lo = (high, low) if i == 1 else (101.0, 99.0)
        if i == 2 and gap_open is not None:
            hi, lo = max(op, 101.0), min(op, 99.0)
        out.append(OHLCVBar(1_800_000_000+i*900, op, hi, lo, 100.0, 10.0, 1000.0, True))
    return out


def _evaluation(direction="LONG"):
    return SimpleNamespace(direction=direction, stop_loss=95.0 if direction == "LONG" else 105.0,
                           take_profit=105.0 if direction == "LONG" else 95.0,
                           event_id="H3FA-EVENT-TEST")


def test_ambiguous_same_15m_bar_resolves_stop_first():
    trade, reason = settle_trade(_bars(), 0, _evaluation("LONG"), 15, 66)
    assert reason is None
    assert trade["outcome"] == "STOP"
    assert trade["exit_price"] == 95.0


def test_stop_gap_fills_at_open_not_stop_price():
    rows = _bars(high=101.0, low=99.0)
    rows[2] = OHLCVBar(rows[2].timestamp, 94.0, 96.0, 93.0, 94.5, 10.0, 945.0, True)
    trade, reason = settle_trade(rows, 0, _evaluation("LONG"), 15, 66)
    assert reason is None
    assert trade["outcome"] == "STOP_GAP"
    assert trade["exit_price"] == 94.0


def test_target_gap_is_filled_at_target_not_favorable_open():
    rows = _bars(high=101.0, low=99.0)
    rows[2] = OHLCVBar(rows[2].timestamp, 106.0, 107.0, 105.5, 106.5, 10.0, 1065.0, True)
    trade, reason = settle_trade(rows, 0, _evaluation("LONG"), 15, 66)
    assert reason is None
    assert trade["outcome"] == "TARGET_GAP"
    assert trade["exit_price"] == 105.0


def test_censored_trade_is_not_counted_as_resolved():
    trade, reason = settle_trade(_bars(), 0, _evaluation("LONG"), 15, 40)
    assert trade is None
    assert reason == "CENSORED_NO_FULL_HORIZON"


def test_invalid_next_open_geometry_is_rejected():
    rows = _bars(high=101.0, low=99.0)
    rows[1] = OHLCVBar(rows[1].timestamp, 106.0, 107.0, 105.5, 106.5, 10.0, 1065.0, True)
    trade, reason = settle_trade(rows, 0, _evaluation("LONG"), 15, 66)
    assert trade is None
    assert reason == "INVALID_NEXT_OPEN_GEOMETRY"


def test_wilson_interval_is_reported_for_small_samples():
    interval = wilson_interval(9, 10)
    assert interval is not None
    assert interval[0] < 90 < interval[1]
    assert wilson_interval(0, 0) is None
