from datetime import datetime, timezone
from math import sin

import pytest

from forward.sde_causal_regime_labeler_v1 import (
    VERSION,
    label_causal_regime,
)


DECISION = datetime.fromtimestamp(1_999_987_200, tz=timezone.utc)


def _bars(timeframe, label, count=260):
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}[timeframe]
    first = int(DECISION.timestamp()) - count * seconds
    rows = []
    previous = 100.0
    for index in range(count):
        if label == "BULLISH":
            close = 100.0 + index * 1.0
        elif label == "BEARISH":
            close = 400.0 - index * 1.0
        elif label == "TRANSITION":
            close = 100.0 + index * 0.01 + 0.1 * sin(index * 0.4)
        else:
            close = 100.0 + 2.0 * sin(index * 0.9)
        opened = first + index * seconds
        op = previous
        rows.append({
            "source": "gateio_public_spot", "symbol": "BTC_USDT",
            "timeframe": timeframe, "open_time": opened,
            "close_time": opened + seconds,
            "open": op, "high": max(op, close) + 0.8,
            "low": min(op, close) - 0.8, "close": close,
            "volume": 10.0, "quote_volume": close * 10.0,
            "trades_count": 10, "closed": True,
        })
        previous = close
    return rows


def _data(labels):
    return {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframes": {tf: _bars(tf, labels[tf]) for tf in ("15m", "1h", "4h")},
    }


@pytest.mark.parametrize("regime,expected", [
    ("BULLISH", "BULL"),
    ("BEARISH", "BEAR"),
    ("RANGE", "RANGE"),
])
def test_three_timeframe_consensus_produces_causal_regime(regime, expected):
    data = _data({tf: regime for tf in ("15m", "1h", "4h")})
    result = label_causal_regime(data=data, decision_time=DECISION)
    assert result["label"] == expected
    assert result["labeler_version"] == VERSION
    assert result["consensus_policy"]["lookback_bars_per_timeframe"] == 240
    assert result["consensus_policy"]["minimum_closed_bars_per_timeframe"] == 220
    assert result["causality"]["closed_candles_only"] is True
    assert result["causality"]["uses_strategy_outcomes"] is False
    assert result["research_only"] is True
    assert result["production_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_timeframe_disagreement_is_unknown_not_forced_into_a_regime():
    data = _data({"15m": "BEARISH", "1h": "BEARISH", "4h": "RANGE"})
    result = label_causal_regime(data=data, decision_time=DECISION)
    assert result["label"] == "UNKNOWN"
    assert result["reason_codes"] == ["LOWER_TIMEFRAME_DIRECTIONAL_CONFLICT_WITH_4H_RANGE"]


def test_future_candles_cannot_change_a_past_decision_label():
    data = _data({tf: "BULLISH" for tf in ("15m", "1h", "4h")})
    before = label_causal_regime(data=data, decision_time=DECISION)
    future = {tf: list(rows) for tf, rows in data["timeframes"].items()}
    for tf, seconds in (("15m", 900), ("1h", 3600), ("4h", 14400)):
        last = future[tf][-1]
        opened = last["close_time"]
        future[tf].append({
            **last, "open_time": opened, "close_time": opened + seconds,
            "open": 1000.0, "high": 2000.0, "low": 900.0,
            "close": 1500.0, "closed": True,
        })
    after = label_causal_regime(
        data={**data, "timeframes": future}, decision_time=DECISION,
    )
    assert after["label"] == before["label"]
    assert after["input_sha256"] == before["input_sha256"]


@pytest.mark.parametrize("labels,expected", [
    ({"15m": "TRANSITION", "1h": "RANGE", "4h": "BULLISH"}, "BULL"),
    ({"15m": "RANGE", "1h": "BEARISH", "4h": "BEARISH"}, "BEAR"),
    ({"15m": "TRANSITION", "1h": "TRANSITION", "4h": "RANGE"}, "RANGE"),
    ({"15m": "RANGE", "1h": "TRANSITION", "4h": "TRANSITION"}, "UNKNOWN"),
])
def test_higher_timeframe_anchor_allows_nonopposing_lower_timeframe_context(labels, expected):
    result = label_causal_regime(data=_data(labels), decision_time=DECISION)
    assert result["label"] == expected
    if labels["4h"] == "TRANSITION":
        assert result["timeframe_evidence"]["4h"]["label"] == "TRANSITION"


def test_higher_timeframe_anchor_is_vetoed_by_opposing_lower_timeframe():
    data = _data({"15m": "BULLISH", "1h": "BEARISH", "4h": "BULLISH"})
    result = label_causal_regime(data=data, decision_time=DECISION)
    assert result["label"] == "UNKNOWN"
    assert result["reason_codes"] == ["LOWER_TIMEFRAME_BEARISH_VETO"]


def test_numeric_string_ohlcv_is_normalized_without_changing_label_or_digest():
    data = _data({tf: "BULLISH" for tf in ("15m", "1h", "4h")})
    numeric = label_causal_regime(data=data, decision_time=DECISION)
    string_data = {**data, "timeframes": {}}
    for timeframe, rows in data["timeframes"].items():
        string_data["timeframes"][timeframe] = [
            {**row, **{key: str(row[key]) for key in
                       ("open", "high", "low", "close", "volume", "quote_volume")}}
            for row in rows
        ]
    normalized = label_causal_regime(data=string_data, decision_time=DECISION)
    assert normalized["label"] == numeric["label"]
    assert normalized["input_sha256"] == numeric["input_sha256"]


def test_gap_in_closed_history_fails_closed():
    data = _data({tf: "BULLISH" for tf in ("15m", "1h", "4h")})
    del data["timeframes"]["1h"][100]
    with pytest.raises(ValueError, match="CANDLE_GAP_OR_DUPLICATE"):
        label_causal_regime(data=data, decision_time=DECISION)


def test_unclosed_candle_at_decision_fails_closed():
    data = _data({tf: "BULLISH" for tf in ("15m", "1h", "4h")})
    data["timeframes"]["15m"][-1]["closed"] = False
    with pytest.raises(ValueError, match="UNCLOSED_CANDLE_AT_DECISION"):
        label_causal_regime(data=data, decision_time=DECISION)


def test_not_enough_history_fails_closed():
    data = _data({tf: "BULLISH" for tf in ("15m", "1h", "4h")})
    data["timeframes"]["4h"] = data["timeframes"]["4h"][-100:]
    with pytest.raises(ValueError, match="INSUFFICIENT_CLOSED_CANDLES"):
        label_causal_regime(data=data, decision_time=DECISION)


@pytest.mark.parametrize("lower_labels", [
    ("TRANSITION", "TRANSITION"),
    ("RANGE", "RANGE"),
    ("RANGE", "TRANSITION"),
    ("TRANSITION", "RANGE"),
])
def test_transition_anchor_fails_closed_for_every_non_directional_lower_context(lower_labels):
    data = _data({"15m": lower_labels[0], "1h": lower_labels[1], "4h": "TRANSITION"})
    result = label_causal_regime(data=data, decision_time=DECISION)
    assert result["timeframe_evidence"]["4h"]["label"] == "TRANSITION"
    assert result["label"] == "UNKNOWN"
    assert result["reason_codes"] == ["4H_REGIME_TRANSITION"]
    assert result["consensus_policy"]["unknown_when_anchor_is_transition_or_unknown"] is True
