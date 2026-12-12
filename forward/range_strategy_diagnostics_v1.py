"""Independent, non-authoritative multi-failure diagnostics for Range v2."""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .range_strategy_engine_v2 import (
    BOUNDARY_LOOKBACK,
    BOUNDARY_LOW_QUANTILE,
    BOUNDARY_HIGH_QUANTILE,
    BOUNDARY_TOUCH_ATR,
    MAX_ADX_15M,
    MAX_ADX_HTF,
    MAX_EFFICIENCY_RATIO,
    MAX_HTF_EMA50_SLOPE_ATR,
    MAX_RANGE_WIDTH_ATR,
    MIN_CHOPPINESS,
    MIN_NET_RR_RESEARCH,
    MIN_RANGE_PERSISTENCE,
    MIN_RANGE_WIDTH_ATR,
    MIN_TOUCHES_PER_SIDE,
    MIN_TOUCH_SEPARATION_BARS,
    MIN_WICK_TO_BODY,
    STOP_BUFFER_ATR,
    RangeCandidate,
    _percentile,
)
from .universal_indicator_engine_v1 import OHLCVBar

SCHEMA = "hes_range_strategy_diagnostic_v1"
VERSION = "hes-range-multi-failure-diagnostics-v1.0.0"


def _number(features: Mapping[str, Any], key: str) -> float | None:
    value = features.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _same(left: float, right: float) -> bool:
    return math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-9)


def diagnose_range_candidate(
    candidate: RangeCandidate,
    bars_15m: Sequence[OHLCVBar],
) -> dict[str, Any]:
    """Report every independently failed Range predicate without changing authority.

    The engine's first-failure reason remains canonical. This sidecar recomputes
    only deterministic checks from the engine's own feature snapshot and exact
    closed 15m input window. It never changes candidate state or gate decisions.
    """
    if not isinstance(candidate, RangeCandidate):
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_CANDIDATE_TYPE_INVALID"],
            "failed_reason_codes": [],
            "checks": {},
        }

    features = candidate.feature_snapshot
    required = (
        "range_lower", "range_upper", "range_width", "range_width_atr",
        "range_persistence", "atr_14", "lower_boundary_touches",
        "upper_boundary_touches", "adx_14_15m", "adx_14_1h", "adx_14_4h",
        "choppiness_14", "efficiency_ratio_20", "ema50_slope_atr_1h",
        "ema50_slope_atr_4h", "rsi_14", "rsi_14_previous",
        "mfi_14", "mfi_14_previous",
    )
    if not isinstance(features, Mapping):
        features = {}
    values = {key: _number(features, key) for key in required}
    missing = [key for key, value in values.items() if value is None]
    if missing or not isinstance(bars_15m, Sequence) or len(bars_15m) < BOUNDARY_LOOKBACK + 1:
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_FEATURE_SNAPSHOT_OR_WINDOW_INCOMPLETE"],
            "missing_features": missing,
            "failed_reason_codes": [],
            "checks": {},
        }
    if any(not isinstance(bar, OHLCVBar) or bar.closed is not True
           for bar in bars_15m[-(BOUNDARY_LOOKBACK + 1):]):
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_DIAGNOSTIC_CLOSED_CANDLES_REQUIRED"],
            "failed_reason_codes": [],
            "checks": {},
        }

    prior = bars_15m[-(BOUNDARY_LOOKBACK + 1):-1]
    current = bars_15m[-1]
    atr = values["atr_14"]
    if atr is None or atr <= 0:
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_DIAGNOSTIC_ATR_INVALID"],
            "failed_reason_codes": [],
            "checks": {},
        }

    lower = _percentile([bar.low for bar in prior], BOUNDARY_LOW_QUANTILE)
    upper = _percentile([bar.high for bar in prior], BOUNDARY_HIGH_QUANTILE)
    width = upper - lower
    width_atr = width / atr
    persistence = sum(
        lower - 0.25 * atr <= bar.close <= upper + 0.25 * atr
        for bar in prior
    ) / len(prior)
    lower_positions = [
        index for index, bar in enumerate(prior)
        if bar.low <= lower + BOUNDARY_TOUCH_ATR * atr
    ]
    upper_positions = [
        index for index, bar in enumerate(prior)
        if bar.high >= upper - BOUNDARY_TOUCH_ATR * atr
    ]

    snapshot_consistent = (
        _same(values["range_lower"], lower)
        and _same(values["range_upper"], upper)
        and _same(values["range_width"], width)
        and _same(values["range_width_atr"], width_atr)
        and _same(values["range_persistence"], persistence)
        and values["lower_boundary_touches"] == len(lower_positions)
        and values["upper_boundary_touches"] == len(upper_positions)
    )
    if not snapshot_consistent:
        return {
            "schema": SCHEMA,
            "status": "INCONSISTENT",
            "reason_codes": ["FEATURE_SNAPSHOT_DOES_NOT_MATCH_CLOSED_15M_WINDOW"],
            "failed_reason_codes": [],
            "checks": {},
        }

    lower_span = max(lower_positions) - min(lower_positions) if len(lower_positions) >= 2 else None
    upper_span = max(upper_positions) - min(upper_positions) if len(upper_positions) >= 2 else None
    checks: dict[str, dict[str, Any]] = {}
    failures: list[str] = []

    def add(name: str, passed: bool, observed: Any, threshold: Any, reason: str) -> None:
        checks[name] = {
            "status": "PASS" if passed else "FAIL",
            "observed": observed,
            "threshold": threshold,
            "reason_code": None if passed else reason,
        }
        if not passed:
            failures.append(reason)

    add(
        "range_width",
        MIN_RANGE_WIDTH_ATR <= width_atr <= MAX_RANGE_WIDTH_ATR,
        round(width_atr, 8),
        {"minimum_inclusive": MIN_RANGE_WIDTH_ATR, "maximum_inclusive": MAX_RANGE_WIDTH_ATR},
        "RANGE_WIDTH_OUT_OF_BOUNDS",
    )
    add(
        "range_persistence",
        persistence >= MIN_RANGE_PERSISTENCE,
        round(persistence, 8),
        {"minimum_inclusive": MIN_RANGE_PERSISTENCE},
        "RANGE_PERSISTENCE_TOO_LOW",
    )
    add(
        "two_sided_boundary_interaction",
        len(lower_positions) >= MIN_TOUCHES_PER_SIDE
        and len(upper_positions) >= MIN_TOUCHES_PER_SIDE,
        {"lower_touches": len(lower_positions), "upper_touches": len(upper_positions)},
        {"minimum_each_side": MIN_TOUCHES_PER_SIDE},
        "INSUFFICIENT_TWO_SIDED_BOUNDARY_INTERACTION",
    )

    lower_separation_pass = lower_span is None or lower_span >= MIN_TOUCH_SEPARATION_BARS
    upper_separation_pass = upper_span is None or upper_span >= MIN_TOUCH_SEPARATION_BARS
    checks["lower_boundary_touch_separation"] = {
        "status": "NOT_EVALUATED" if lower_span is None else ("PASS" if lower_separation_pass else "FAIL"),
        "observed_bars": lower_span,
        "minimum_bars": MIN_TOUCH_SEPARATION_BARS,
    }
    checks["upper_boundary_touch_separation"] = {
        "status": "NOT_EVALUATED" if upper_span is None else ("PASS" if upper_separation_pass else "FAIL"),
        "observed_bars": upper_span,
        "minimum_bars": MIN_TOUCH_SEPARATION_BARS,
    }
    boundary_separation_failed = (
        (lower_span is not None and not lower_separation_pass)
        or (upper_span is not None and not upper_separation_pass)
    )
    add(
        "boundary_touch_persistence",
        not boundary_separation_failed,
        {"lower_span_bars": lower_span, "upper_span_bars": upper_span},
        {"minimum_separation_bars": MIN_TOUCH_SEPARATION_BARS},
        "BOUNDARY_TOUCHES_NOT_PERSISTENT",
    )

    chop = values["choppiness_14"]
    efficiency = values["efficiency_ratio_20"]
    add(
        "range_classifier",
        chop >= MIN_CHOPPINESS and efficiency <= MAX_EFFICIENCY_RATIO,
        {"choppiness_14": chop, "efficiency_ratio_20": efficiency},
        {"choppiness_minimum": MIN_CHOPPINESS, "efficiency_ratio_maximum": MAX_EFFICIENCY_RATIO},
        "RANGE_CLASSIFIER_NOT_CONFIRMED",
    )

    adx15, adx1h, adx4h = values["adx_14_15m"], values["adx_14_1h"], values["adx_14_4h"]
    add(
        "trend_strength",
        adx15 < MAX_ADX_15M and adx1h < MAX_ADX_HTF and adx4h < MAX_ADX_HTF,
        {"adx_14_15m": adx15, "adx_14_1h": adx1h, "adx_14_4h": adx4h},
        {"adx_15m_max_exclusive": MAX_ADX_15M, "adx_htf_max_exclusive": MAX_ADX_HTF},
        "TREND_STRENGTH_TOO_HIGH",
    )

    slope1h, slope4h = values["ema50_slope_atr_1h"], values["ema50_slope_atr_4h"]
    add(
        "higher_timeframe_directional_pressure",
        slope1h <= MAX_HTF_EMA50_SLOPE_ATR and slope4h <= MAX_HTF_EMA50_SLOPE_ATR,
        {"ema50_slope_atr_1h": slope1h, "ema50_slope_atr_4h": slope4h},
        {"maximum_inclusive": MAX_HTF_EMA50_SLOPE_ATR},
        "HTF_DIRECTIONAL_PRESSURE",
    )

    body = max(abs(current.close - current.open), atr * 0.02)
    lower_wick = min(current.open, current.close) - current.low
    upper_wick = current.high - max(current.open, current.close)
    range_midpoint = (lower + upper) / 2.0
    long_setup = (
        current.low < lower and current.close > lower
        and lower_wick >= MIN_WICK_TO_BODY * body
        and current.close <= lower + 0.30 * width
        and values["rsi_14"] < 45.0
        and values["rsi_14"] > values["rsi_14_previous"]
        and values["mfi_14"] > values["mfi_14_previous"]
        and values["mfi_14"] < 60.0
    )
    short_setup = (
        current.high > upper and current.close < upper
        and upper_wick >= MIN_WICK_TO_BODY * body
        and current.close >= upper - 0.30 * width
        and values["rsi_14"] > 55.0
        and values["rsi_14"] < values["rsi_14_previous"]
        and values["mfi_14"] < values["mfi_14_previous"]
        and values["mfi_14"] > 40.0
    )
    add(
        "boundary_sweep_reclaim_reversal",
        long_setup != short_setup,
        {"long_setup": long_setup, "short_setup": short_setup},
        {"exactly_one_direction_required": True},
        "NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL",
    )

    if long_setup:
        entry, stop, target = current.close, current.low - STOP_BUFFER_ATR * atr, range_midpoint
        geometry_pass = stop < entry < target
        add(
            "long_entry_stop_target_geometry",
            geometry_pass,
            {"entry": entry, "stop": stop, "target": target},
            {"required_order": "stop < entry < target"},
            "INVALID_LONG_RANGE_GEOMETRY",
        )
    elif short_setup:
        entry, stop, target = current.close, current.high + STOP_BUFFER_ATR * atr, range_midpoint
        geometry_pass = target < entry < stop
        add(
            "short_entry_stop_target_geometry",
            geometry_pass,
            {"entry": entry, "stop": stop, "target": target},
            {"required_order": "target < entry < stop"},
            "INVALID_SHORT_RANGE_GEOMETRY",
        )

    net_rr = _number(features, "net_rr_estimate")
    if net_rr is not None:
        add(
            "cost_adjusted_research_geometry",
            net_rr >= MIN_NET_RR_RESEARCH,
            net_rr,
            {"minimum_inclusive": MIN_NET_RR_RESEARCH},
            "COST_ADJUSTED_NET_RR_BELOW_RESEARCH_FLOOR",
        )

    engine_reason = candidate.reason_codes[0] if candidate.reason_codes else None
    first_failure = failures[0] if failures else None
    parity = (
        (candidate.state == "RESEARCH_CANDIDATE" and first_failure is None)
        or (candidate.state == "NO_CANDIDATE" and engine_reason == first_failure)
    )
    return {
        "schema": SCHEMA,
        "status": "COMPLETE" if parity else "INCONSISTENT",
        "reason_codes": [] if parity else ["ENGINE_DIAGNOSTIC_PARITY_MISMATCH"],
        "engine_first_failure": engine_reason,
        "diagnostic_first_failure": first_failure,
        "engine_first_failure_matches": parity,
        "failed_reason_codes": failures,
        "checks": checks,
        "boundary_touch_details": {
            "lower_touch_count": len(lower_positions),
            "upper_touch_count": len(upper_positions),
            "lower_touch_span_bars": lower_span,
            "upper_touch_span_bars": upper_span,
        },
        "authority": {
            "research_only": True,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        },
    }
