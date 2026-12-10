"""Read-only, gate-by-gate diagnostics for the indicator strategy family.

This module explains why each existing candidate predicate did or did not qualify.
It does not change thresholds, candidate authority, Risk Gate, or execution state.
"""
from __future__ import annotations

from math import isfinite
from typing import Any

from .indicator_strategy_family_v1 import _aligned, _v

SCHEMA = "hes_indicator_strategy_diagnostics_v1"
MOTHER_VARIANTS = ("trend_confirmation", "momentum_breakout")
RESEARCH_ONLY_VARIANTS = ("range_mean_reversion", "pullback_continuation")


def _number(snapshot: Any, key: str) -> float | None:
    value = _v(snapshot, key)
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _row(
    variant_id: str,
    direction: str,
    checks: dict[str, bool | None],
    reasons: list[str],
    features: dict[str, float | None],
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "direction": direction,
        "eligible": not reasons,
        "checks": checks,
        "reason_codes": reasons,
        "features": features,
    }


def _blocked(reason: str, as_of: Any = None) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "status": "BLOCKED",
        "as_of": as_of,
        "reason_codes": [reason],
        "candidate_count": 0,
        "variant_diagnostics": [],
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def diagnose_indicator_family(
    snapshot_15m: Any,
    snapshot_1h: Any,
    snapshot_4h: Any,
    *,
    close: float,
) -> dict[str, Any]:
    """Explain every current variant/direction predicate without changing eligibility."""
    if (
        snapshot_15m.timeframe != "15m"
        or snapshot_1h.timeframe != "1h"
        or snapshot_4h.timeframe != "4h"
    ):
        raise ValueError("INVALID_TIMEFRAME_ROLES")

    snapshots = (snapshot_15m, snapshot_1h, snapshot_4h)
    if any(s.data_status != "CLOSED_BARS_ONLY" for s in snapshots):
        return _blocked("NON_CLOSED_CANDLE_DATA", getattr(snapshot_15m, "as_of", None))
    if any(s.candle_count < 220 for s in snapshots):
        return _blocked("INSUFFICIENT_CLOSED_CANDLES", getattr(snapshot_15m, "as_of", None))

    regime = getattr(snapshot_15m.regime, "label", "UNKNOWN")
    if regime == "UNKNOWN":
        return _blocked("15M_REGIME_UNKNOWN", getattr(snapshot_15m, "as_of", None))

    atr = _number(snapshot_15m, "atr_14")
    try:
        close_value = float(close)
    except (TypeError, ValueError, OverflowError):
        close_value = 0.0
    if atr is None or atr <= 0 or not isfinite(close_value) or close_value <= 0:
        return _blocked("INVALID_ATR_OR_CLOSE", getattr(snapshot_15m, "as_of", None))

    diagnostics: list[dict[str, Any]] = []
    for direction in ("LONG", "SHORT"):
        htf_ok = _aligned(snapshot_1h, direction) and _aligned(snapshot_4h, direction)
        regime_ok = _aligned(snapshot_15m, direction)
        trend_checks: dict[str, bool | None] = {
            "htf_alignment": htf_ok,
            "15m_regime_alignment": regime_ok,
        }
        trend_reasons: list[str] = []
        trend_features = {
            key: _number(snapshot_15m, key)
            for key in (
                "ema_20", "ema_50", "ema_200", "adx_14", "plus_di_14",
                "minus_di_14", "rsi_14", "macd_histogram", "supertrend_direction",
            )
        }
        if not htf_ok:
            trend_reasons.append("HTF_ALIGNMENT_NOT_CONFIRMED")
        if not regime_ok:
            trend_reasons.append("15M_REGIME_NOT_ALIGNED")
        if htf_ok and regime_ok:
            missing = [key for key, value in trend_features.items() if value is None]
            if missing:
                trend_reasons.append("REQUIRED_INDICATORS_MISSING:" + ",".join(missing))
            else:
                ema20, ema50, ema200 = (
                    trend_features["ema_20"], trend_features["ema_50"], trend_features["ema_200"]
                )
                adx = trend_features["adx_14"]
                pdi, mdi = trend_features["plus_di_14"], trend_features["minus_di_14"]
                rsi, macd, supertrend = (
                    trend_features["rsi_14"], trend_features["macd_histogram"],
                    trend_features["supertrend_direction"],
                )
                if direction == "LONG":
                    trend_checks.update({
                        "ema_stack": ema20 > ema50 > ema200,
                        "adx_minimum": adx >= 20,
                        "dmi_direction": pdi > mdi,
                        "rsi_band": 50 <= rsi <= 72,
                        "macd_direction": macd > 0,
                        "supertrend_direction": supertrend > 0,
                    })
                else:
                    trend_checks.update({
                        "ema_stack": ema20 < ema50 < ema200,
                        "adx_minimum": adx >= 20,
                        "dmi_direction": mdi > pdi,
                        "rsi_band": 28 <= rsi <= 50,
                        "macd_direction": macd < 0,
                        "supertrend_direction": supertrend < 0,
                    })
                reason_by_check = (
                    ("ema_stack", "EMA_STACK_NOT_ALIGNED"),
                    ("adx_minimum", "ADX_BELOW_MINIMUM"),
                    ("dmi_direction", "DMI_DIRECTION_NOT_ALIGNED"),
                    ("rsi_band", "RSI_OUT_OF_RANGE"),
                    ("macd_direction", "MACD_DIRECTION_NOT_ALIGNED"),
                    ("supertrend_direction", "SUPERTREND_DIRECTION_NOT_ALIGNED"),
                )
                trend_reasons.extend(
                    reason for key, reason in reason_by_check if trend_checks[key] is False
                )
        diagnostics.append(_row(
            "trend_confirmation", direction, trend_checks, trend_reasons, trend_features
        ))

        upper = _number(snapshot_15m, "donchian_upper_prior")
        lower = _number(snapshot_15m, "donchian_lower_prior")
        adx = _number(snapshot_15m, "adx_14")
        roc = _number(snapshot_15m, "roc_10_pct")
        macd = _number(snapshot_15m, "macd_histogram")
        boundary = upper if direction == "LONG" else lower
        broke = (
            close_value > boundary if direction == "LONG" and boundary is not None
            else close_value < boundary if direction == "SHORT" and boundary is not None
            else None
        )
        momentum_checks: dict[str, bool | None] = {
            "htf_alignment": htf_ok,
            "15m_regime_not_transition": regime != "TRANSITION",
            "prior_donchian_break": broke,
            "adx_minimum": adx >= 20 if adx is not None else None,
            "roc_direction": (roc > 0 if direction == "LONG" else roc < 0) if roc is not None else None,
            "macd_direction": (macd > 0 if direction == "LONG" else macd < 0) if macd is not None else None,
        }
        momentum_reasons: list[str] = []
        if not htf_ok:
            momentum_reasons.append("HTF_ALIGNMENT_NOT_CONFIRMED")
        if regime == "TRANSITION":
            momentum_reasons.append("15M_TRANSITION_BLOCKS_MOMENTUM_BREAKOUT")
        if boundary is None:
            momentum_reasons.append("DONCHIAN_BOUNDARY_UNAVAILABLE")
        elif broke is False:
            momentum_reasons.append("PRIOR_DONCHIAN_BREAK_NOT_CONFIRMED")
        if adx is None:
            momentum_reasons.append("ADX_UNAVAILABLE")
        elif adx < 20:
            momentum_reasons.append("ADX_BELOW_MINIMUM")
        if roc is None:
            momentum_reasons.append("ROC_UNAVAILABLE")
        elif momentum_checks["roc_direction"] is False:
            momentum_reasons.append("ROC_DIRECTION_NOT_ALIGNED")
        if macd is None:
            momentum_reasons.append("MACD_UNAVAILABLE")
        elif momentum_checks["macd_direction"] is False:
            momentum_reasons.append("MACD_DIRECTION_NOT_ALIGNED")
        diagnostics.append(_row(
            "momentum_breakout", direction, momentum_checks, momentum_reasons,
            {"donchian_reference": boundary, "adx_14": adx, "roc_10_pct": roc, "macd_histogram": macd},
        ))

        regimes = tuple(getattr(s.regime, "label", "UNKNOWN") for s in snapshots)
        all_range = all(value == "RANGE" for value in regimes)
        pctb = _number(snapshot_15m, "bollinger_percent_b")
        rsi = _number(snapshot_15m, "rsi_14")
        range_checks: dict[str, bool | None] = {
            "15m_1h_4h_range": all_range,
            "bollinger_percent_b": None,
            "rsi_extreme": None,
        }
        range_reasons: list[str] = []
        if not all_range:
            range_reasons.append("MULTI_TIMEFRAME_RANGE_NOT_CONFIRMED")
        else:
            if pctb is None:
                range_reasons.append("BOLLINGER_PERCENT_B_UNAVAILABLE")
            if rsi is None:
                range_reasons.append("RSI_UNAVAILABLE")
            if pctb is not None and rsi is not None:
                if direction == "LONG":
                    range_checks["bollinger_percent_b"] = pctb <= 0.05
                    range_checks["rsi_extreme"] = rsi <= 32
                    if pctb > 0.05:
                        range_reasons.append("LOWER_BAND_EXTREME_NOT_REACHED")
                    if rsi > 32:
                        range_reasons.append("RSI_OVERSOLD_NOT_CONFIRMED")
                else:
                    range_checks["bollinger_percent_b"] = pctb >= 0.95
                    range_checks["rsi_extreme"] = rsi >= 68
                    if pctb < 0.95:
                        range_reasons.append("UPPER_BAND_EXTREME_NOT_REACHED")
                    if rsi < 68:
                        range_reasons.append("RSI_OVERBOUGHT_NOT_CONFIRMED")
        diagnostics.append(_row(
            "range_mean_reversion", direction, range_checks, range_reasons,
            {"bollinger_percent_b": pctb, "rsi_14": rsi},
        ))

        # Pullback continuation is a separate research hypothesis. It may inspect
        # 15m TRANSITION only when 1h is directional and 4h is aligned or TRANSITION.
        expected = "BULLISH" if direction == "LONG" else "BEARISH"
        regime_1h = getattr(snapshot_1h.regime, "label", "UNKNOWN")
        regime_4h = getattr(snapshot_4h.regime, "label", "UNKNOWN")
        ema20 = _number(snapshot_15m, "ema_20")
        ema50 = _number(snapshot_15m, "ema_50")
        adx_pb = _number(snapshot_15m, "adx_14")
        pdi = _number(snapshot_15m, "plus_di_14")
        mdi = _number(snapshot_15m, "minus_di_14")
        rsi_pb = _number(snapshot_15m, "rsi_14")
        macd_pb = _number(snapshot_15m, "macd_histogram")
        htf_1h_ok = regime_1h == expected
        htf_4h_ok = regime_4h in (expected, "TRANSITION")
        regime_15m_ok = regime in (expected, "TRANSITION")
        ema_stack = (ema20 > ema50 if direction == "LONG" else ema20 < ema50) if ema20 is not None and ema50 is not None else None
        pullback_zone = (
            (ema50 <= close_value <= ema20 if direction == "LONG" else ema20 <= close_value <= ema50)
            if ema20 is not None and ema50 is not None else None
        )
        adx_ok = adx_pb >= 20 if adx_pb is not None else None
        dmi_ok = (pdi > mdi if direction == "LONG" else mdi > pdi) if pdi is not None and mdi is not None else None
        macd_ok = (macd_pb > 0 if direction == "LONG" else macd_pb < 0) if macd_pb is not None else None
        rsi_ok = (45 <= rsi_pb <= 60 if direction == "LONG" else 40 <= rsi_pb <= 55) if rsi_pb is not None else None
        pullback_checks: dict[str, bool | None] = {
            "htf_1h_directional": htf_1h_ok,
            "htf_4h_not_opposed": htf_4h_ok,
            "15m_regime_not_opposed": regime_15m_ok,
            "ema20_50_stack": ema_stack,
            "pullback_zone": pullback_zone,
            "adx_minimum": adx_ok,
            "dmi_direction": dmi_ok,
            "macd_direction": macd_ok,
            "rsi_pullback_band": rsi_ok,
        }
        pullback_reasons: list[str] = []
        if not htf_1h_ok:
            pullback_reasons.append("HTF_1H_DIRECTION_NOT_CONFIRMED")
        if not htf_4h_ok:
            pullback_reasons.append("HTF_4H_OPPOSED_OR_UNKNOWN")
        if not regime_15m_ok:
            pullback_reasons.append("15M_REGIME_OPPOSED_OR_UNKNOWN")
        if ema20 is None or ema50 is None:
            pullback_reasons.append("EMA20_50_UNAVAILABLE")
        elif ema_stack is False:
            pullback_reasons.append("EMA20_50_STACK_NOT_ALIGNED")
        if ema20 is None or ema50 is None:
            pass
        elif pullback_zone is False:
            pullback_reasons.append("PRICE_OUTSIDE_EMA20_50_PULLBACK_ZONE")
        if adx_pb is None:
            pullback_reasons.append("ADX_UNAVAILABLE")
        elif adx_ok is False:
            pullback_reasons.append("ADX_BELOW_MINIMUM")
        if pdi is None or mdi is None:
            pullback_reasons.append("DMI_UNAVAILABLE")
        elif dmi_ok is False:
            pullback_reasons.append("DMI_DIRECTION_NOT_ALIGNED")
        if macd_pb is None:
            pullback_reasons.append("MACD_UNAVAILABLE")
        elif macd_ok is False:
            pullback_reasons.append("MACD_DIRECTION_NOT_ALIGNED")
        if rsi_pb is None:
            pullback_reasons.append("RSI_UNAVAILABLE")
        elif rsi_ok is False:
            pullback_reasons.append("RSI_OUT_OF_PULLBACK_BAND")
        diagnostics.append(_row(
            "pullback_continuation", direction, pullback_checks, pullback_reasons,
            {"close": close_value, "ema_20": ema20, "ema_50": ema50, "adx_14": adx_pb,
             "plus_di_14": pdi, "minus_di_14": mdi, "rsi_14": rsi_pb,
             "macd_histogram": macd_pb, "15m_regime": regime,
             "1h_regime": regime_1h, "4h_regime": regime_4h},
        ))

    return {
        "schema": SCHEMA,
        "status": "READY",
        "as_of": getattr(snapshot_15m, "as_of", None),
        "reason_codes": [],
        "candidate_count": sum(1 for item in diagnostics if item["eligible"]),
        "variant_diagnostics": diagnostics,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
