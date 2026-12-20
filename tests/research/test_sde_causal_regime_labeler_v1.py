from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "research" / "sde_causal_regime_labeler_v1.py"
spec = importlib.util.spec_from_file_location("sde_causal_regime_labeler_v1", MODULE)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
assert spec.loader is not None
spec.loader.exec_module(mod)


def candles(closes, *, start=0, interval=900, closed=True):
    rows = []
    for i, close in enumerate(closes):
        prior = closes[i - 1] if i else close
        rows.append({
            "open_time": start + i * interval,
            "open": prior, "high": max(prior, close) * 1.001,
            "low": min(prior, close) * 0.999, "close": close,
            "closed": closed,
        })
    return rows


def test_warmup_is_insufficient_and_then_bull_is_detected():
    rows = candles([100.0 + i * 0.1 for i in range(100)])
    labels = mod.CausalRegimeLabeler(window_bars=20).label(rows)
    assert labels[18].label == mod.INSUFFICIENT
    assert labels[19].label == mod.BULL
    assert labels[19].decision_time == rows[19]["open_time"] + 900


def test_bear_regime_is_detected_from_trailing_closed_bars():
    rows = candles([120.0 - i * 0.1 for i in range(30)])
    labels = mod.CausalRegimeLabeler(window_bars=20).label(rows)
    assert labels[-1].label == mod.BEAR


def test_flat_market_is_range():
    labels = mod.CausalRegimeLabeler(window_bars=20).label(candles([100.0] * 25))
    assert labels[-1].label == mod.RANGE
    assert labels[-1].efficiency_ratio == 0.0


def test_noisy_or_mixed_market_is_transition_not_forced_into_regime():
    values = [100, 101, 100, 101, 100, 101, 100, 101, 100, 101] * 3
    labels = mod.CausalRegimeLabeler(window_bars=20).label(candles(values))
    assert labels[-1].label in {mod.TRANSITION, mod.RANGE}
    assert labels[-1].label != mod.BULL
    assert labels[-1].label != mod.BEAR


def test_future_append_does_not_change_past_labels():
    rows = candles([100.0 + i * 0.2 for i in range(25)])
    labeler = mod.CausalRegimeLabeler(window_bars=20)
    prefix = labeler.label(rows)
    extended = labeler.label(rows + candles([110.0 + i for i in range(5)], start=25 * 900))
    assert prefix == extended[:len(prefix)]


def test_rejects_unclosed_duplicate_unsorted_and_gapped_data():
    labeler = mod.CausalRegimeLabeler(window_bars=3)
    valid = candles([100, 101, 102])
    bad_unclosed = [dict(x, closed=False) for x in valid]
    for rows, expected in [
        (bad_unclosed, "CANDLE_NOT_CLOSED"),
        ([valid[0], valid[0]], "DUPLICATE_CANDLE"),
        ([valid[1], valid[0]], "CANDLES_NOT_SORTED"),
        ([valid[0], dict(valid[1], open_time=1800)], "CANDLE_GAP"),
    ]:
        try:
            labeler.label(rows)
        except ValueError as exc:
            assert str(exc) == expected
        else:
            raise AssertionError(f"expected {expected}")


def test_rejects_invalid_ohlc_and_non_finite_prices():
    rows = candles([100, 101, 102])
    invalid = [dict(x) for x in rows]
    invalid[1]["low"] = 200
    try:
        mod.CausalRegimeLabeler(window_bars=3).label(invalid)
    except ValueError as exc:
        assert str(exc) == "INVALID_OHLC_GEOMETRY"
    else:
        raise AssertionError("invalid geometry must fail closed")
    invalid = [dict(x) for x in rows]
    invalid[1]["close"] = float("nan")
    try:
        mod.CausalRegimeLabeler(window_bars=3).label(invalid)
    except ValueError as exc:
        assert str(exc) == "INVALID_CLOSE"
    else:
        raise AssertionError("non-finite close must fail closed")


def test_labels_carry_no_execution_authority():
    labels = mod.CausalRegimeLabeler(window_bars=3).label(candles([100, 101, 102]))
    assert labels[-1].authority["research_only"] is True
    assert labels[-1].authority["decision_authority"] is False
    assert labels[-1].authority["execution_enabled"] is False
    assert labels[-1].authority["orders_placed"] is False
