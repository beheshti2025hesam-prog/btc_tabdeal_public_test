from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "research" / "sde_causal_regime_labeler_v2.py"
spec = importlib.util.spec_from_file_location("sde_causal_regime_labeler_v2", MODULE)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
assert spec.loader is not None
spec.loader.exec_module(mod)


def candles(closes, *, start=0, interval=14400, closed=True):
    rows = []
    for i, close in enumerate(closes):
        opening = closes[i - 1] if i else close
        rows.append({
            "open_time": start + i * interval,
            "open": opening,
            "high": max(opening, close) * 1.001,
            "low": min(opening, close) * 0.999,
            "close": close,
            "closed": closed,
        })
    return rows


def test_default_policy_is_55_closed_four_hour_bars():
    labeler = mod.CausalRegimeLabelerV2()
    assert labeler.window_bars == 55
    assert labeler.interval_seconds == 14400
    assert labeler.trend_return_threshold == 0.05
    assert labeler.trend_efficiency_min == 0.20
    assert labeler.range_return_max == 0.025
    assert labeler.range_efficiency_max == 0.15


def test_warmup_and_bull_label():
    rows = candles([100.0 + i * 1.5 for i in range(60)])
    labels = mod.CausalRegimeLabelerV2().label(rows)
    assert labels[53].label == mod.INSUFFICIENT
    assert labels[54].label == mod.BULL
    assert labels[-1].decision_time == rows[-1]["open_time"] + 14400


def test_bear_label():
    rows = candles([200.0 - i * 1.5 for i in range(60)])
    assert mod.CausalRegimeLabelerV2().label(rows)[-1].label == mod.BEAR


def test_range_label():
    rows = candles([100.0] * 60)
    labels = mod.CausalRegimeLabelerV2().label(rows)
    assert labels[-1].label == mod.RANGE
    assert labels[-1].efficiency_ratio == 0.0


def test_between_range_and_trend_thresholds_is_transition():
    rows = candles([100.0 + i * 0.08 for i in range(60)])
    assert mod.CausalRegimeLabelerV2().label(rows)[-1].label == mod.TRANSITION


def test_appending_future_data_does_not_change_prefix_labels():
    rows = candles([100.0 + i * 1.2 for i in range(60)])
    labeler = mod.CausalRegimeLabelerV2()
    prefix = labeler.label(rows)
    future = candles([200.0 + i * 2 for i in range(4)], start=60 * 14400)
    extended = labeler.label(rows + future)
    assert prefix == extended[:len(prefix)]


def test_rejects_unclosed_duplicate_out_of_order_and_gap():
    labeler = mod.CausalRegimeLabelerV2()
    rows = candles([100, 101, 102])
    cases = [
        ([dict(x, closed=False) for x in rows], "CANDLE_NOT_CLOSED"),
        ([rows[0], rows[0]], "DUPLICATE_CANDLE"),
        ([rows[1], rows[0]], "CANDLES_NOT_SORTED"),
        ([rows[0], dict(rows[1], open_time=28800)], "CANDLE_GAP"),
    ]
    for sample, expected in cases:
        try:
            labeler.label(sample)
        except ValueError as exc:
            assert str(exc) == expected
        else:
            raise AssertionError(f"expected {expected}")


def test_rejects_bad_ohlc_and_non_finite_prices():
    rows = candles([100, 101, 102])
    bad = [dict(x) for x in rows]
    bad[1]["low"] = 200
    try:
        mod.CausalRegimeLabelerV2().label(bad)
    except ValueError as exc:
        assert str(exc) == "INVALID_OHLC_GEOMETRY"
    else:
        raise AssertionError("invalid OHLC must fail closed")
    bad = [dict(x) for x in rows]
    bad[1]["close"] = float("nan")
    try:
        mod.CausalRegimeLabelerV2().label(bad)
    except ValueError as exc:
        assert str(exc) == "INVALID_CLOSE"
    else:
        raise AssertionError("non-finite close must fail closed")


def test_policy_hash_changes_with_policy_and_authority_is_research_only():
    default = mod.CausalRegimeLabelerV2()
    changed = mod.CausalRegimeLabelerV2(trend_return_threshold=0.06)
    assert default.policy_sha256 != changed.policy_sha256
    label = default.label(candles([100 + i for i in range(60)]))[-1]
    assert label.policy_sha256 == default.policy_sha256
    assert label.authority["research_only"] is True
    assert label.authority["decision_authority"] is False
    assert label.authority["execution_enabled"] is False
    assert label.authority["orders_placed"] is False
