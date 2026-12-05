"""Research-only Bollinger-band range reversion candidate policy.

Separate from the stricter sweep/reclaim policy and from active Strategy V2.
Only closed 15m bars may create a setup; 1m may refine entry later.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import math

POLICY_VERSION = "hes-range-band-reversion-v1.1.0-research"
SUPPORTED_SYMBOLS = ("BTC_USDT",)

@dataclass(frozen=True)
class RangeBandSnapshot:
    symbol: str
    timeframe: str
    candle_closed: bool
    observed_at: datetime
    open: float
    high: float
    low: float
    close: float
    band_upper: float
    band_mid: float
    band_lower: float
    atr14: float
    adx14: float
    adx14_1h: float
    adx14_4h: float
    choppiness20: float
    efficiency_ratio20: float
    range_persistence: float
    ema50_slope_atr_1h: float
    ema50_slope_atr_4h: float
    rsi14_previous: float
    rsi14: float
    mfi14_previous: float
    mfi14: float
    estimated_round_trip_cost_fraction: float

@dataclass(frozen=True)
class RangeBandCandidate:
    policy_version: str
    state: str
    direction: str
    entry_reference: float | None
    stop_loss: float | None
    take_profit: float | None
    gross_rr: float | None
    net_rr_estimate: float | None
    reasons: tuple[str,...]
    execution_enabled: bool = False
    orders_placed: bool = False


def _no(*reasons):
    return RangeBandCandidate(POLICY_VERSION,"NO_CANDIDATE","NONE",None,None,None,None,None,tuple(reasons))


def evaluate_range_band_candidate(x: RangeBandSnapshot) -> RangeBandCandidate:
    if x.symbol not in SUPPORTED_SYMBOLS or x.timeframe!="15m": return _no("SCOPE_MISMATCH")
    if x.candle_closed is not True: return _no("CANDLE_NOT_CLOSED")
    if not isinstance(x.observed_at,datetime) or x.observed_at.tzinfo is None or x.observed_at.utcoffset() is None: return _no("OBSERVATION_TIME_NOT_TIMEZONE_AWARE")
    vals=(x.open,x.high,x.low,x.close,x.band_upper,x.band_mid,x.band_lower,x.atr14,x.adx14,x.adx14_1h,x.adx14_4h,x.choppiness20,x.efficiency_ratio20,x.range_persistence,x.ema50_slope_atr_1h,x.ema50_slope_atr_4h,x.rsi14_previous,x.rsi14,x.mfi14_previous,x.mfi14,x.estimated_round_trip_cost_fraction)
    if not all(type(v) in (int,float) and math.isfinite(v) for v in vals): return _no("INVALID_OR_NON_FINITE_FEATURE")
    if min(x.open,x.high,x.low,x.close,x.band_upper,x.band_mid,x.band_lower,x.atr14)<=0: return _no("NON_POSITIVE_PRICE_OR_ATR")
    if x.high<max(x.open,x.close,x.low) or x.low>min(x.open,x.close,x.high): return _no("INVALID_OHLC_GEOMETRY")
    if not x.band_lower<x.band_mid<x.band_upper: return _no("INVALID_BAND_GEOMETRY")
    if not 0<=x.range_persistence<=1 or x.estimated_round_trip_cost_fraction<0: return _no("INVALID_QUALITY_OR_COST")
    if not 0<=x.choppiness20<=100 or not 0<=x.efficiency_ratio20<=1: return _no("INVALID_RANGE_CLASSIFIER_FEATURE")
    if x.choppiness20<55 or x.efficiency_ratio20>0.20: return _no("RANGE_CLASSIFIER_NOT_CONFIRMED")
    if x.adx14>=35 or x.adx14_1h>=30 or x.adx14_4h>=30: return _no("TREND_STRENGTH_TOO_HIGH")
    if x.range_persistence<0.65: return _no("RANGE_NOT_PERSISTENT")
    if abs(x.ema50_slope_atr_1h)>0.60 or abs(x.ema50_slope_atr_4h)>0.60: return _no("HTF_DIRECTIONAL_PRESSURE")
    lower_wick=min(x.open,x.close)-x.low; upper_wick=x.high-max(x.open,x.close); body=max(abs(x.close-x.open),x.atr14*0.02)
    long_setup=(x.low<=x.band_lower and x.close>x.band_lower and lower_wick>=0.75*body and x.close<=x.band_mid
                and x.rsi14<42 and x.rsi14>x.rsi14_previous and x.mfi14>x.mfi14_previous)
    short_setup=(x.high>=x.band_upper and x.close<x.band_upper and upper_wick>=0.75*body and x.close>=x.band_mid
                 and x.rsi14>58 and x.rsi14<x.rsi14_previous and x.mfi14<x.mfi14_previous)
    if long_setup==short_setup: return _no("NO_UNAMBIGUOUS_BAND_REENTRY")
    entry=x.close; buffer=0.15*x.atr14
    if long_setup:
        stop=x.low-buffer;target=x.band_mid;direction="LONG"
        if not stop<entry<target: return _no("INVALID_LONG_GEOMETRY")
    else:
        stop=x.high+buffer;target=x.band_mid;direction="SHORT"
        if not target<entry<stop: return _no("INVALID_SHORT_GEOMETRY")
    risk=abs(entry-stop);reward=abs(target-entry);gross=reward/risk;cost=entry*x.estimated_round_trip_cost_fraction
    net=(reward-cost)/(risk+cost)
    if reward<=cost or gross<0.80: return _no("GROSS_REWARD_TO_RISK_BELOW_SETUP_FLOOR")
    return RangeBandCandidate(POLICY_VERSION,"CANDIDATE",direction,entry,stop,target,round(gross,6),round(net,6),
        ("RANGE_REGIME_CONFIRMED","LOW_TREND_STRENGTH","HTF_NEUTRAL","BAND_REENTRY","RSI_MFI_REVERSAL","NET_RR_DEFERRED_TO_1M"))
