from types import SimpleNamespace
import pytest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from forward.strategy_gate_pipeline_v1 import evaluate_risk_evidence
from forward.indicator_strategy_family_v1 import evaluate_indicator_family, geometry, IndicatorCandidate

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


def test_geometry_accepts_exact_float_3r_and_rejects_real_shortfall():
    entry = 47636.1
    stop = 48110.234052802734
    target = 46213.6978415918
    exact = IndicatorCandidate(
        "indicator_strategy", "v1", "x", "SHORT", "BEARISH", 1,
        stop - entry, entry - target, (), {},
    )
    accepted = geometry(exact, entry)
    assert accepted is not None
    assert accepted["rr"] == pytest.approx(3.0)

    below_target = 46213.6978425918
    below = IndicatorCandidate(
        "indicator_strategy", "v1", "x", "SHORT", "BEARISH", 1,
        stop - entry, entry - below_target, (), {},
    )
    assert geometry(below, entry) is None

def test_geometry_rounds_target_outward_to_match_strict_decimal_risk_gate():
    # Reproduces the live paper candidate where float geometry passed its
    # 1e-12 tolerance but the downstream strict Decimal >= 3R check rejected it.
    for direction in ("LONG", "SHORT"):
        candidate = IndicatorCandidate(
            "indicator_strategy", "v1", "trend_confirmation", direction,
            "BULLISH" if direction == "LONG" else "BEARISH", 1,
            1155.9061336851883, 3467.7184010555575, (), {},
        )
        result = geometry(candidate, 52272.8)
        assert result is not None
        entry = Decimal(str(result["entry"]))
        stop = Decimal(str(result["stop_loss"]))
        target = Decimal(str(result["take_profit"]))
        strict_rr = abs(target - entry) / abs(entry - stop)
        assert strict_rr >= Decimal("3.0")
        assert result["rr"] == pytest.approx(float(strict_rr))

    # A genuinely sub-3R proposal must still fail closed; no policy relaxation.
    below_minimum = IndicatorCandidate(
        "indicator_strategy", "v1", "trend_confirmation", "LONG",
        "BULLISH", 1, 10.0, 29.999999, (), {},
    )
    assert geometry(below_minimum, 100.0) is None

def test_live_boundary_candidate_passes_full_paper_risk_gate_without_relaxing_3r():
    candidate = IndicatorCandidate(
        "indicator_strategy", "v1", "trend_confirmation", "SHORT",
        "BEARISH", 1, 1155.9061336851883, 3467.7184010555575, (), {},
    )
    result = geometry(candidate, 52272.8)
    assert result is not None

    risk = evaluate_risk_evidence(
        proposal=SimpleNamespace(
            direction="SHORT",
            entry=result["entry"],
            stop_loss=result["stop_loss"],
            take_profit=result["take_profit"],
        ),
        confirmation=SimpleNamespace(state="CONFIRMED_SHORT"),
        observed_at=datetime.now(timezone.utc),
    )
    assert risk["risk_context_ok"] is True
    assert risk["geometry_ok"] is True
    assert risk["rr_ok"] is True
    assert risk["risk"].state == "RISK_APPROVED"
    assert all(check.state == "PASS" for check in risk["risk"].checks)
