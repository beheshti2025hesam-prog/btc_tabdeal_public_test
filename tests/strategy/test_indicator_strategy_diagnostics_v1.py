from types import SimpleNamespace

import pytest

from forward.indicator_strategy_diagnostics_v1 import diagnose_indicator_family
from forward.indicator_strategy_family_v1 import evaluate_indicator_family


def snap(tf, regime, values, *, candle_count=240, data_status="CLOSED_BARS_ONLY"):
    return SimpleNamespace(
        timeframe=tf,
        data_status=data_status,
        candle_count=candle_count,
        as_of=1_700_000_000,
        regime=SimpleNamespace(label=regime),
        indicators={key: SimpleNamespace(value=value) for key, value in values.items()},
    )


def bearish_rebound_values():
    return {
        "atr_14": 100.0,
        "ema_20": 90.0,
        "ema_50": 100.0,
        "ema_200": 110.0,
        "adx_14": 38.4,
        "plus_di_14": 15.9,
        "minus_di_14": 22.0,
        "rsi_14": 47.5,
        "macd_histogram": 194.0,
        "supertrend_direction": -1.0,
        "donchian_upper_prior": 120.0,
        "donchian_lower_prior": 80.0,
        "roc_10_pct": 1.3,
        "bollinger_percent_b": 0.5,
    }


def by_key(result):
    return {
        (item["variant_id"], item["direction"]): item
        for item in result["variant_diagnostics"]
    }


def test_bearish_countertrend_rebound_explains_zero_candidates():
    values = bearish_rebound_values()
    s15 = snap("15m", "BEARISH", values)
    s1h = snap("1h", "BEARISH", values)
    s4h = snap("4h", "BEARISH", values)

    result = diagnose_indicator_family(s15, s1h, s4h, close=100.0)
    diagnostics = by_key(result)

    assert result["status"] == "READY"
    assert result["candidate_count"] == 0
    assert diagnostics[("trend_confirmation", "SHORT")]["reason_codes"] == [
        "MACD_DIRECTION_NOT_ALIGNED"
    ]
    assert diagnostics[("momentum_breakout", "SHORT")]["reason_codes"] == [
        "PRIOR_DONCHIAN_BREAK_NOT_CONFIRMED",
        "ROC_DIRECTION_NOT_ALIGNED",
        "MACD_DIRECTION_NOT_ALIGNED",
    ]
    assert "HTF_ALIGNMENT_NOT_CONFIRMED" in diagnostics[("trend_confirmation", "LONG")]["reason_codes"]
    assert "15M_REGIME_NOT_ALIGNED" in diagnostics[("trend_confirmation", "LONG")]["reason_codes"]
    assert diagnostics[("range_mean_reversion", "LONG")]["reason_codes"] == [
        "MULTI_TIMEFRAME_RANGE_NOT_CONFIRMED"
    ]
    assert evaluate_indicator_family(s15, s1h, s4h, close=100.0) == []


def test_diagnostics_candidate_eligibility_matches_existing_evaluator():
    values = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 105.0, "ema_200": 100.0,
        "adx_14": 25.0, "plus_di_14": 30.0, "minus_di_14": 10.0,
        "rsi_14": 60.0, "macd_histogram": 2.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 90.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    s15 = snap("15m", "BULLISH", values)
    s1h = snap("1h", "BULLISH", values)
    s4h = snap("4h", "BULLISH", values)

    result = diagnose_indicator_family(s15, s1h, s4h, close=115.0)
    eligible = {
        (item["variant_id"], item["direction"])
        for item in result["variant_diagnostics"] if item["eligible"]
    }
    candidates = {
        (item.variant_id, item.direction)
        for item in evaluate_indicator_family(s15, s1h, s4h, close=115.0)
    }
    assert eligible == candidates == {("trend_confirmation", "LONG")}
    assert result["candidate_count"] == len(candidates)


def test_momentum_breakout_diagnostics_preserve_existing_regime_semantics():
    values = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 105.0, "ema_200": 100.0,
        "adx_14": 25.0, "plus_di_14": 30.0, "minus_di_14": 10.0,
        "rsi_14": 60.0, "macd_histogram": 2.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 110.0, "donchian_lower_prior": 90.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    s15 = snap("15m", "BEARISH", values)
    s1h = snap("1h", "BULLISH", values)
    s4h = snap("4h", "BULLISH", values)

    result = diagnose_indicator_family(s15, s1h, s4h, close=115.0)
    eligible = {
        (item["variant_id"], item["direction"])
        for item in result["variant_diagnostics"] if item["eligible"]
    }
    candidates = {
        (item.variant_id, item.direction)
        for item in evaluate_indicator_family(s15, s1h, s4h, close=115.0)
    }
    assert eligible == candidates == {("momentum_breakout", "LONG")}


def test_range_variant_is_reported_without_becoming_a_mother_authority():
    values = {"atr_14": 10.0, "bollinger_percent_b": 0.02, "rsi_14": 25.0}
    s15 = snap("15m", "RANGE", values)
    s1h = snap("1h", "RANGE", values)
    s4h = snap("4h", "RANGE", values)

    result = diagnose_indicator_family(s15, s1h, s4h, close=100.0)
    eligible = {
        (item["variant_id"], item["direction"])
        for item in result["variant_diagnostics"] if item["eligible"]
    }
    assert eligible == {("range_mean_reversion", "LONG")}
    assert result["candidate_generation_authorized"] is False
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_unknown_regime_and_insufficient_data_fail_closed():
    values = bearish_rebound_values()
    unknown = diagnose_indicator_family(
        snap("15m", "UNKNOWN", values),
        snap("1h", "BEARISH", values),
        snap("4h", "BEARISH", values),
        close=100.0,
    )
    assert unknown["status"] == "BLOCKED"
    assert unknown["reason_codes"] == ["15M_REGIME_UNKNOWN"]
    assert unknown["candidate_count"] == 0

    insufficient = diagnose_indicator_family(
        snap("15m", "BEARISH", values, candle_count=219),
        snap("1h", "BEARISH", values),
        snap("4h", "BEARISH", values),
        close=100.0,
    )
    assert insufficient["status"] == "BLOCKED"
    assert insufficient["reason_codes"] == ["INSUFFICIENT_CLOSED_CANDLES"]


def test_transition_pullback_is_research_only_and_matches_candidate_evaluator():
    values = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 100.0, "ema_200": 90.0,
        "adx_14": 25.0, "plus_di_14": 30.0, "minus_di_14": 10.0,
        "rsi_14": 52.0, "macd_histogram": 1.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 90.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    s15 = snap("15m", "TRANSITION", values)
    s1h = snap("1h", "BULLISH", values)
    s4h = snap("4h", "TRANSITION", values)

    result = diagnose_indicator_family(s15, s1h, s4h, close=105.0)
    diagnostics = by_key(result)
    eligible = {
        (item["variant_id"], item["direction"])
        for item in result["variant_diagnostics"] if item["eligible"]
    }
    candidates = {
        (item.variant_id, item.direction)
        for item in evaluate_indicator_family(s15, s1h, s4h, close=105.0)
    }
    assert result["status"] == "READY"
    assert eligible == candidates == {("pullback_continuation", "LONG")}
    assert result["candidate_count"] == 1
    assert diagnostics[("trend_confirmation", "LONG")]["eligible"] is False
    assert diagnostics[("momentum_breakout", "LONG")]["reason_codes"] == [
        "HTF_ALIGNMENT_NOT_CONFIRMED",
        "15M_TRANSITION_BLOCKS_MOMENTUM_BREAKOUT",
        "PRIOR_DONCHIAN_BREAK_NOT_CONFIRMED",
    ]
    assert result["candidate_generation_authorized"] is False
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_short_pullback_diagnostic_matches_candidate_evaluator():
    values = {
        "atr_14": 10.0, "ema_20": 100.0, "ema_50": 110.0, "ema_200": 120.0,
        "adx_14": 25.0, "plus_di_14": 10.0, "minus_di_14": 30.0,
        "rsi_14": 47.0, "macd_histogram": -1.0, "supertrend_direction": -1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 90.0,
        "roc_10_pct": -1.0, "bollinger_percent_b": 0.5,
    }
    s15 = snap("15m", "TRANSITION", values)
    s1h = snap("1h", "BEARISH", values)
    s4h = snap("4h", "TRANSITION", values)
    result = diagnose_indicator_family(s15, s1h, s4h, close=105.0)
    eligible = {
        (item["variant_id"], item["direction"])
        for item in result["variant_diagnostics"] if item["eligible"]
    }
    candidates = {
        (item.variant_id, item.direction)
        for item in evaluate_indicator_family(s15, s1h, s4h, close=105.0)
    }
    assert eligible == candidates == {("pullback_continuation", "SHORT")}
    assert result["candidate_count"] == 1


def test_pullback_rejects_opposing_or_unknown_higher_timeframe_context():
    values = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 100.0, "ema_200": 90.0,
        "adx_14": 25.0, "plus_di_14": 30.0, "minus_di_14": 10.0,
        "rsi_14": 52.0, "macd_histogram": 1.0, "supertrend_direction": 1.0,
    }
    s15 = snap("15m", "TRANSITION", values)
    assert evaluate_indicator_family(s15, snap("1h", "BULLISH", values),
                                     snap("4h", "BEARISH", values), close=105.0) == []
    assert evaluate_indicator_family(s15, snap("1h", "TRANSITION", values),
                                     snap("4h", "TRANSITION", values), close=105.0) == []


def test_invalid_timeframe_roles_raise():
    values = bearish_rebound_values()
    with pytest.raises(ValueError, match="INVALID_TIMEFRAME_ROLES"):
        diagnose_indicator_family(
            snap("1h", "BEARISH", values),
            snap("1h", "BEARISH", values),
            snap("4h", "BEARISH", values),
            close=100.0,
        )
