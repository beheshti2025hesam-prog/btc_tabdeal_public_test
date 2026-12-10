from types import SimpleNamespace
import pytest
from forward.indicator_strategy_family_v1 import candidate_record, evaluate_indicator_family, geometry, IndicatorCandidate

def snap(tf, regime, values):
    return SimpleNamespace(timeframe=tf, data_status="CLOSED_BARS_ONLY", candle_count=240,
        as_of=1700000000, regime=SimpleNamespace(label=regime),
        indicators={k:SimpleNamespace(value=v) for k,v in values.items()})

def test_trend_confirmation_requires_all_timeframes_and_conjunctive_evidence():
    vals={"atr_14":10,"ema_20":110,"ema_50":105,"ema_200":100,"adx_14":25,
          "plus_di_14":30,"minus_di_14":10,"rsi_14":60,"macd_histogram":2,"supertrend_direction":1,
          "donchian_upper_prior":120,"donchian_lower_prior":90,"roc_10_pct":1,
          "bollinger_percent_b":.5}
    c=evaluate_indicator_family(snap("15m","BULLISH",vals),snap("1h","BULLISH",vals),snap("4h","BULLISH",vals),close=115)
    assert [x.variant_id for x in c] == ["trend_confirmation"]

def test_no_signal_when_htf_disagrees_or_regime_transition():
    vals={"atr_14":10,"ema_20":110,"ema_50":105,"ema_200":100,"adx_14":25,
          "plus_di_14":30,"minus_di_14":10,"rsi_14":60,"macd_histogram":2,"supertrend_direction":1,
          "donchian_upper_prior":120,"donchian_lower_prior":90,"roc_10_pct":1}
    assert evaluate_indicator_family(snap("15m","BULLISH",vals),snap("1h","BEARISH",vals),snap("4h","BULLISH",vals),close=115)==[]
    assert evaluate_indicator_family(snap("15m","TRANSITION",vals),snap("1h","BULLISH",vals),snap("4h","BULLISH",vals),close=115)==[]

def test_range_mean_reversion_requires_range_and_extreme_confluence():
    vals={"atr_14":10,"bollinger_percent_b":.02,"rsi_14":25}
    c=evaluate_indicator_family(snap("15m","RANGE",vals),snap("1h","RANGE",vals),snap("4h","RANGE",vals),close=100)
    assert len(c)==1 and c[0].variant_id=="range_mean_reversion" and c[0].direction=="LONG"

def test_pullback_continuation_is_research_only_and_can_use_transition_context():
    vals={"atr_14":10,"ema_20":110,"ema_50":100,"ema_200":90,"adx_14":25,
          "plus_di_14":30,"minus_di_14":10,"rsi_14":52,"macd_histogram":1,
          "supertrend_direction":1,"donchian_upper_prior":120,"donchian_lower_prior":90,
          "roc_10_pct":1,"bollinger_percent_b":.5}
    candidates=evaluate_indicator_family(
        snap("15m","TRANSITION",vals),snap("1h","BULLISH",vals),
        snap("4h","TRANSITION",vals),close=105
    )
    assert [c.variant_id for c in candidates] == ["pullback_continuation"]
    c=candidates[0]
    assert c.direction=="LONG"
    assert c.regime=="TRANSITION"
    assert c.family_version=="hes-indicator-strategy-family-v1.1.0"
    record=candidate_record(c,event_id="pullback-test",symbol="BTC_USDT",timeframe="15m",entry=105)
    assert record["research_only"] is True
    assert record["performance_eligible"] is False
    assert record["training_label_eligible"] is False
    assert record["candidate_generation_authorized"] is False
    assert record["mother_selection_eligible"] is False
    assert record["decision_authority"] is False
    assert record["risk_gate_bypass"] is False
    assert record["execution_enabled"] is False
    assert record["orders_placed"] is False
    assert geometry(c,105)["rr"] == pytest.approx(3.0)


def test_pullback_continuation_supports_short_and_rejects_opposing_context():
    vals={"atr_14":10,"ema_20":100,"ema_50":110,"ema_200":120,"adx_14":25,
          "plus_di_14":10,"minus_di_14":30,"rsi_14":47,"macd_histogram":-1,
          "supertrend_direction":-1}
    candidates=evaluate_indicator_family(
        snap("15m","TRANSITION",vals),snap("1h","BEARISH",vals),
        snap("4h","TRANSITION",vals),close=105
    )
    assert [c.variant_id for c in candidates] == ["pullback_continuation"]
    assert candidates[0].direction=="SHORT"
    assert evaluate_indicator_family(
        snap("15m","TRANSITION",vals),snap("1h","BEARISH",vals),
        snap("4h","BULLISH",vals),close=105
    ) == []
    assert evaluate_indicator_family(
        snap("15m","BULLISH",vals),snap("1h","BEARISH",vals),
        snap("4h","BEARISH",vals),close=105
    ) == []


def test_geometry_enforces_direction_and_three_r():
    c=IndicatorCandidate("indicator_strategy","v1","x","LONG","BULLISH",1,15,45,(),{})
    g=geometry(c,100)
    assert g and g["rr"]==pytest.approx(3.0) and g["stop_loss"]==85 and g["take_profit"]==145
    assert geometry(c,10) is None

def test_short_geometry_and_safety_are_research_only():
    c=IndicatorCandidate("indicator_strategy","v1","x","SHORT","BEARISH",1,15,45,(),{})
    g=geometry(c,100)
    assert g and g["stop_loss"]==115 and g["take_profit"]==55
    assert c.execution_enabled is False and c.orders_placed is False


def test_range_mean_reversion_fails_closed_on_unknown_or_transition_higher_timeframe():
    vals={"atr_14":10,"bollinger_percent_b":.02,"rsi_14":25}
    assert evaluate_indicator_family(
        snap("15m","RANGE",vals),snap("1h","UNKNOWN",vals),snap("4h","RANGE",vals),close=100
    ) == []
    assert evaluate_indicator_family(
        snap("15m","RANGE",vals),snap("1h","RANGE",vals),snap("4h","TRANSITION",vals),close=100
    ) == []


@pytest.mark.parametrize("field", [
    "ema_20", "ema_50", "adx_14", "plus_di_14", "minus_di_14", "rsi_14", "macd_histogram",
])
@pytest.mark.parametrize("bad_value", [float("inf"), float("-inf"), float("nan")])
def test_pullback_continuation_rejects_non_finite_required_inputs(field, bad_value):
    vals = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 100.0, "adx_14": 25.0,
        "plus_di_14": 30.0, "minus_di_14": 10.0, "rsi_14": 52.0,
        "macd_histogram": 1.0, "ema_200": 90.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 80.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    vals[field] = bad_value
    candidates = evaluate_indicator_family(
        snap("15m", "TRANSITION", vals),
        snap("1h", "BULLISH", vals),
        snap("4h", "TRANSITION", vals),
        close=105.0,
    )
    assert not any(candidate.variant_id == "pullback_continuation" for candidate in candidates)


@pytest.mark.parametrize("bad_value", [float("inf"), float("-inf"), float("nan"), 0.0, -1.0])
def test_family_fails_closed_on_invalid_atr(bad_value):
    vals = {
        "atr_14": bad_value, "ema_20": 110.0, "ema_50": 100.0, "adx_14": 25.0,
        "plus_di_14": 30.0, "minus_di_14": 10.0, "rsi_14": 52.0,
        "macd_histogram": 1.0, "ema_200": 90.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 80.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    assert evaluate_indicator_family(
        snap("15m", "TRANSITION", vals), snap("1h", "BULLISH", vals),
        snap("4h", "TRANSITION", vals), close=105.0,
    ) == []


@pytest.mark.parametrize("bad_close", [float("inf"), float("-inf"), float("nan"), 0.0, -1.0])
def test_family_fails_closed_on_invalid_close(bad_close):
    vals = {
        "atr_14": 10.0, "ema_20": 110.0, "ema_50": 100.0, "adx_14": 25.0,
        "plus_di_14": 30.0, "minus_di_14": 10.0, "rsi_14": 52.0,
        "macd_histogram": 1.0, "ema_200": 90.0, "supertrend_direction": 1.0,
        "donchian_upper_prior": 120.0, "donchian_lower_prior": 80.0,
        "roc_10_pct": 1.0, "bollinger_percent_b": 0.5,
    }
    assert evaluate_indicator_family(
        snap("15m", "TRANSITION", vals), snap("1h", "BULLISH", vals),
        snap("4h", "TRANSITION", vals), close=bad_close,
    ) == []
