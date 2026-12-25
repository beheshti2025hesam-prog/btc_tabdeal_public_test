"""Independent, non-authoritative multi-failure diagnostics for Range v2."""
from __future__ import annotations

import math
import hashlib
import json
from datetime import datetime, timezone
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
VERSION = "hes-range-multi-failure-diagnostics-v1.1.0"
TRACE_SCHEMA = "hes_range_diagnostic_predicate_trace_v1"
TRACE_VERSION = "RANGE-DIAGNOSTIC-PREDICATE-TRACE-v1"

_DIAGNOSTIC_CHECK_ORDER = (
    "DIAG_CANDIDATE_TYPE_VALID",
    "DIAG_FEATURES_AND_WINDOW_AVAILABLE",
    "DIAG_CLOSED_15M_WINDOW_VALID",
    "DIAG_ATR_VALID",
    "DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW",
    "DIAG_RANGE_WIDTH",
    "DIAG_RANGE_PERSISTENCE",
    "DIAG_TWO_SIDED_BOUNDARY_INTERACTION",
    "DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO",
    "DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION",
    "DIAG_UPPER_TOUCH_COUNT_AT_LEAST_TWO",
    "DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION",
    "DIAG_BOUNDARY_TOUCH_PERSISTENCE",
    "DIAG_RANGE_CLASSIFIER",
    "DIAG_TREND_STRENGTH",
    "DIAG_HIGHER_TIMEFRAME_DIRECTIONAL_PRESSURE",
    "DIAG_BOUNDARY_SWEEP_RECLAIM_REVERSAL",
    "DIAG_LONG_SETUP_SELECTED",
    "DIAG_SHORT_SETUP_SELECTED",
    "DIAG_LONG_ENTRY_STOP_TARGET_GEOMETRY",
    "DIAG_SHORT_ENTRY_STOP_TARGET_GEOMETRY",
    "DIAG_NET_RR_AVAILABLE",
    "DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY",
    "DIAG_ENGINE_FIRST_FAILURE_PARITY",
)


def _trace_early_exit_applicability(control_trace_out, *, controller_check_id,
                                    evaluated_at, evidence):
    if control_trace_out is None:
        return
    controller_identity = {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "diagnose_range_candidate",
        "check_id": controller_check_id,
        "check_version": "v1",
    }
    controller_order = _DIAGNOSTIC_CHECK_ORDER.index(controller_check_id)
    for target_check_id in _DIAGNOSTIC_CHECK_ORDER[controller_order + 1:]:
        payload = {
            "target_check_id": target_check_id,
            "controller_identity": controller_identity,
            "controller_result": "FAIL",
            "applicable": False,
            "evidence": dict(evidence),
        }
        evidence_sha = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False, default=str,
        ).encode("utf-8")).hexdigest()
        control_trace_out.append({
            "schema": "hes_range_diagnostic_control_flow_v1",
            "event_type": "APPLICABILITY_DECIDED",
            "event_ordinal": len(control_trace_out),
            "event_id": hashlib.sha256(json.dumps({
                "evaluated_at": int(evaluated_at), **payload,
            }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
               allow_nan=False, default=str).encode("utf-8")).hexdigest()[:24],
            "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
            "check_id": target_check_id,
            "check_version": "v1",
            "source_function": "diagnose_range_candidate",
            "source_version": VERSION,
            "trace_contract_version": TRACE_VERSION,
            "evaluated_at": int(evaluated_at),
            "applicable": False,
            "controller_identity": controller_identity,
            "controller_result": "FAIL",
            "input_evidence_sha256": evidence_sha,
        })


def _trace_time(candidate, bars_15m, evaluated_at):
    if type(evaluated_at) is int and evaluated_at >= 0:
        return evaluated_at
    if isinstance(candidate, RangeCandidate) and isinstance(candidate.observed_at, str):
        try:
            stamp = datetime.fromisoformat(candidate.observed_at)
            if stamp.tzinfo is not None and stamp.utcoffset() is not None:
                return int(stamp.astimezone(timezone.utc).timestamp())
        except ValueError:
            pass
    if isinstance(bars_15m, Sequence) and bars_15m and isinstance(bars_15m[-1], OHLCVBar):
        return int(bars_15m[-1].timestamp + 900)
    return 0


def _trace(trace_out, *, check_id, result, reason_code, evidence, evaluated_at, branch_id="ALWAYS"):
    if trace_out is None:
        return
    digest = hashlib.sha256(json.dumps(
        evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False, default=str,
    ).encode("utf-8")).hexdigest()
    trace_out.append({
        "schema": TRACE_SCHEMA, "trace_version": TRACE_VERSION,
        "provenance": "ADAPTER_EXECUTION_CHECK", "check_id": check_id,
        "check_version": "v1", "evaluation_order": len(trace_out),
        "result": result, "reason_code": reason_code,
        "evaluated_at": evaluated_at, "input_evidence_sha256": digest,
        "source_function": "diagnose_range_candidate", "source_version": VERSION,
        "branch_id": branch_id,
    })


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
    *, trace_out: list[dict] | None = None, control_trace_out: list[dict] | None = None,
    evaluated_at: int | None = None,
) -> dict[str, Any]:
    """Report every independently failed Range predicate without changing authority.

    The engine's first-failure reason remains canonical. This sidecar recomputes
    only deterministic checks from the engine's own feature snapshot and exact
    closed 15m input window. It never changes candidate state or gate decisions.
    """
    if trace_out is not None and not isinstance(trace_out, list):
        raise TypeError("RANGE_DIAGNOSTIC_TRACE_SINK_MUST_BE_LIST")
    if control_trace_out is not None and not isinstance(control_trace_out, list):
        raise TypeError("RANGE_DIAGNOSTIC_CONTROL_TRACE_SINK_MUST_BE_LIST")
    if control_trace_out is not None and trace_out is None:
        raise ValueError("RANGE_DIAGNOSTIC_CONTROL_TRACE_REQUIRES_PREDICATE_TRACE")
    trace_time = _trace_time(candidate, bars_15m, evaluated_at)
    if not isinstance(candidate, RangeCandidate):
        _trace(trace_out, check_id="DIAG_CANDIDATE_TYPE_VALID", result="FAIL",
            reason_code="RANGE_CANDIDATE_TYPE_INVALID", evidence={"candidate_type": type(candidate).__name__},
            evaluated_at=trace_time)
        _trace_early_exit_applicability(
            control_trace_out, controller_check_id="DIAG_CANDIDATE_TYPE_VALID",
            evaluated_at=trace_time, evidence={"candidate_type": type(candidate).__name__},
        )
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_CANDIDATE_TYPE_INVALID"],
            "failed_reason_codes": [],
            "checks": {},
        }

    _trace(trace_out, check_id="DIAG_CANDIDATE_TYPE_VALID", result="PASS",
        reason_code=None, evidence={"candidate_type": type(candidate).__name__}, evaluated_at=trace_time)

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
        _trace(trace_out, check_id="DIAG_FEATURES_AND_WINDOW_AVAILABLE", result="FAIL",
            reason_code="RANGE_FEATURE_SNAPSHOT_OR_WINDOW_INCOMPLETE",
            evidence={"missing_features": missing, "window_length": len(bars_15m) if isinstance(bars_15m, Sequence) else None},
            evaluated_at=trace_time)
        _trace_early_exit_applicability(
            control_trace_out, controller_check_id="DIAG_FEATURES_AND_WINDOW_AVAILABLE",
            evaluated_at=trace_time,
            evidence={"missing_features": missing, "window_length": len(bars_15m) if isinstance(bars_15m, Sequence) else None},
        )
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_FEATURE_SNAPSHOT_OR_WINDOW_INCOMPLETE"],
            "missing_features": missing,
            "failed_reason_codes": [],
            "checks": {},
        }
    _trace(trace_out, check_id="DIAG_FEATURES_AND_WINDOW_AVAILABLE", result="PASS",
        reason_code=None, evidence={"missing_features": [], "window_length": len(bars_15m)}, evaluated_at=trace_time)
    if any(not isinstance(bar, OHLCVBar) or bar.closed is not True
           for bar in bars_15m[-(BOUNDARY_LOOKBACK + 1):]):
        _trace(trace_out, check_id="DIAG_CLOSED_15M_WINDOW_VALID", result="FAIL",
            reason_code="RANGE_DIAGNOSTIC_CLOSED_CANDLES_REQUIRED",
            evidence={"window_length": len(bars_15m), "closed_flags": [getattr(x, "closed", None) for x in bars_15m[-(BOUNDARY_LOOKBACK + 1):]]},
            evaluated_at=trace_time)
        _trace_early_exit_applicability(
            control_trace_out, controller_check_id="DIAG_CLOSED_15M_WINDOW_VALID",
            evaluated_at=trace_time,
            evidence={"window_length": len(bars_15m), "closed_flags": [getattr(x, "closed", None) for x in bars_15m[-(BOUNDARY_LOOKBACK + 1):]]},
        )
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_DIAGNOSTIC_CLOSED_CANDLES_REQUIRED"],
            "failed_reason_codes": [],
            "checks": {},
        }

    _trace(trace_out, check_id="DIAG_CLOSED_15M_WINDOW_VALID", result="PASS",
        reason_code=None, evidence={"window_length": BOUNDARY_LOOKBACK + 1, "all_closed": True}, evaluated_at=trace_time)
    prior = bars_15m[-(BOUNDARY_LOOKBACK + 1):-1]
    current = bars_15m[-1]
    atr = values["atr_14"]
    if atr is None or atr <= 0:
        _trace(trace_out, check_id="DIAG_ATR_VALID", result="FAIL",
            reason_code="RANGE_DIAGNOSTIC_ATR_INVALID", evidence={"atr_14": atr}, evaluated_at=trace_time)
        _trace_early_exit_applicability(
            control_trace_out, controller_check_id="DIAG_ATR_VALID",
            evaluated_at=trace_time, evidence={"atr_14": atr},
        )
        return {
            "schema": SCHEMA,
            "status": "INCOMPLETE",
            "reason_codes": ["RANGE_DIAGNOSTIC_ATR_INVALID"],
            "failed_reason_codes": [],
            "checks": {},
        }

    _trace(trace_out, check_id="DIAG_ATR_VALID", result="PASS",
        reason_code=None, evidence={"atr_14": atr}, evaluated_at=trace_time)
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
    _trace(trace_out, check_id="DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW",
        result="PASS" if snapshot_consistent else "FAIL",
        reason_code=None if snapshot_consistent else "FEATURE_SNAPSHOT_DOES_NOT_MATCH_CLOSED_15M_WINDOW",
        evidence={"snapshot_consistent": snapshot_consistent, "range_lower": lower, "range_upper": upper,
                  "range_width": width, "range_width_atr": width_atr, "range_persistence": persistence},
        evaluated_at=trace_time)
    if not snapshot_consistent:
        _trace_early_exit_applicability(
            control_trace_out, controller_check_id="DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW",
            evaluated_at=trace_time,
            evidence={"snapshot_consistent": snapshot_consistent, "range_lower": lower,
                      "range_upper": upper, "range_width": width,
                      "range_width_atr": width_atr, "range_persistence": persistence},
        )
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

    def applicability_event(target_check_id: str, controller_check_id: str,
                            controller_result: str, evidence: Mapping[str, Any]) -> None:
        if control_trace_out is None:
            return
        if controller_result != "FAIL":
            raise ValueError("RANGE_DIAGNOSTIC_APPLICABILITY_REQUIRES_FAILED_CONTROLLER")
        controller_identity = {
            "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
            "source_function": "diagnose_range_candidate",
            "check_id": controller_check_id,
            "check_version": "v1",
        }
        payload = {
            "target_check_id": target_check_id,
            "controller_identity": controller_identity,
            "controller_result": controller_result,
            "applicable": False,
            "evidence": dict(evidence),
        }
        evidence_sha = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False, default=str,
        ).encode("utf-8")).hexdigest()
        control_trace_out.append({
            "schema": "hes_range_diagnostic_control_flow_v1",
            "event_type": "APPLICABILITY_DECIDED",
            "event_ordinal": len(control_trace_out),
            "event_id": hashlib.sha256(json.dumps({
                "evaluated_at": int(trace_time), **payload,
            }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
               allow_nan=False, default=str).encode("utf-8")).hexdigest()[:24],
            "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
            "check_id": target_check_id,
            "check_version": "v1",
            "source_function": "diagnose_range_candidate",
            "source_version": VERSION,
            "trace_contract_version": TRACE_VERSION,
            "evaluated_at": int(trace_time),
            "applicable": False,
            "controller_identity": controller_identity,
            "controller_result": controller_result,
            "input_evidence_sha256": evidence_sha,
        })

    def branch_event(branch_id: str, controller_check_id: str, selected: bool) -> None:
        if control_trace_out is None:
            return
        controller_identity = {
            "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
            "source_function": "diagnose_range_candidate",
            "check_id": controller_check_id,
            "check_version": "v1",
        }
        controller_result = "PASS" if selected else "FAIL"
        payload = {
            "branch_id": branch_id,
            "selected": bool(selected),
            "controller_identity": controller_identity,
            "controller_result": controller_result,
        }
        control_trace_out.append({
            "schema": "hes_range_diagnostic_control_flow_v1",
            "event_type": "BRANCH_DECIDED",
            "event_ordinal": len(control_trace_out),
            "event_id": hashlib.sha256(json.dumps({
                "evaluated_at": int(trace_time), **payload,
            }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
               allow_nan=False, default=str).encode("utf-8")).hexdigest()[:24],
            "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
            "source_function": "diagnose_range_candidate",
            "source_version": VERSION,
            "trace_contract_version": TRACE_VERSION,
            "evaluated_at": int(trace_time),
            "input_evidence_sha256": hashlib.sha256(json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                allow_nan=False, default=str,
            ).encode("utf-8")).hexdigest(),
            **payload,
        })

    def add(name: str, passed: bool, observed: Any, threshold: Any, reason: str, branch_id: str = "ALWAYS") -> None:
        _trace(trace_out, check_id="DIAG_" + name.upper(), result="PASS" if passed else "FAIL",
            reason_code=None if passed else reason, evidence={"observed": observed, "threshold": threshold},
            evaluated_at=trace_time, branch_id=branch_id)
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

    lower_count_applicable = len(lower_positions) >= MIN_TOUCHES_PER_SIDE
    lower_controller_id = "DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO"
    _trace(trace_out, check_id=lower_controller_id,
        result="PASS" if lower_count_applicable else "FAIL",
        reason_code=None if lower_count_applicable else "LOWER_TOUCH_COUNT_BELOW_TWO",
        evidence={"lower_touch_count": len(lower_positions), "minimum": MIN_TOUCHES_PER_SIDE},
        evaluated_at=trace_time)
    lower_separation_pass = lower_count_applicable and lower_span is not None and lower_span >= MIN_TOUCH_SEPARATION_BARS
    if lower_count_applicable:
        _trace(trace_out, check_id="DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION",
            result="PASS" if lower_separation_pass else "FAIL",
            reason_code=None if lower_separation_pass else "LOWER_BOUNDARY_TOUCH_SEPARATION_FAILED",
            evidence={"lower_touch_count": len(lower_positions), "lower_span_bars": lower_span},
            evaluated_at=trace_time)
    else:
        applicability_event("DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION", lower_controller_id, "FAIL",
            {"lower_touch_count": len(lower_positions), "lower_span_bars": None})
    checks["lower_boundary_touch_separation"] = {
        "status": "PASS" if lower_separation_pass else ("FAIL" if lower_count_applicable else "NOT_EVALUATED"),
        "observed_bars": lower_span,
        "minimum_bars": MIN_TOUCH_SEPARATION_BARS,
    }

    upper_count_applicable = len(upper_positions) >= MIN_TOUCHES_PER_SIDE
    upper_controller_id = "DIAG_UPPER_TOUCH_COUNT_AT_LEAST_TWO"
    _trace(trace_out, check_id=upper_controller_id,
        result="PASS" if upper_count_applicable else "FAIL",
        reason_code=None if upper_count_applicable else "UPPER_TOUCH_COUNT_BELOW_TWO",
        evidence={"upper_touch_count": len(upper_positions), "minimum": MIN_TOUCHES_PER_SIDE},
        evaluated_at=trace_time)
    upper_separation_pass = upper_count_applicable and upper_span is not None and upper_span >= MIN_TOUCH_SEPARATION_BARS
    if upper_count_applicable:
        _trace(trace_out, check_id="DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION",
            result="PASS" if upper_separation_pass else "FAIL",
            reason_code=None if upper_separation_pass else "UPPER_BOUNDARY_TOUCH_SEPARATION_FAILED",
            evidence={"upper_touch_count": len(upper_positions), "upper_span_bars": upper_span},
            evaluated_at=trace_time)
    else:
        applicability_event("DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION", upper_controller_id, "FAIL",
            {"upper_touch_count": len(upper_positions), "upper_span_bars": None})
    checks["upper_boundary_touch_separation"] = {
        "status": "PASS" if upper_separation_pass else ("FAIL" if upper_count_applicable else "NOT_EVALUATED"),
        "observed_bars": upper_span,
        "minimum_bars": MIN_TOUCH_SEPARATION_BARS,
    }
    boundary_separation_failed = (
        (lower_count_applicable and not lower_separation_pass)
        or (upper_count_applicable and not upper_separation_pass)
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

    _trace(trace_out, check_id="DIAG_LONG_SETUP_SELECTED",
        result="PASS" if long_setup else "FAIL",
        reason_code=None if long_setup else "LONG_SETUP_NOT_SELECTED",
        evidence={"long_setup": long_setup, "short_setup": short_setup},
        evaluated_at=trace_time)
    _trace(trace_out, check_id="DIAG_SHORT_SETUP_SELECTED",
        result="PASS" if short_setup else "FAIL",
        reason_code=None if short_setup else "SHORT_SETUP_NOT_SELECTED",
        evidence={"long_setup": long_setup, "short_setup": short_setup},
        evaluated_at=trace_time)
    # Emit the LONG branch witness at the actual if/elif decision point, after
    # both direction predicates have been observed and before either geometry
    # branch executes. This preserves the frozen source-flow order.
    branch_event("LONG_SETUP_SELECTED", "DIAG_LONG_SETUP_SELECTED", long_setup)

    if long_setup:
        entry, stop, target = current.close, current.low - STOP_BUFFER_ATR * atr, range_midpoint
        geometry_pass = stop < entry < target
        add(
            "long_entry_stop_target_geometry",
            geometry_pass,
            {"entry": entry, "stop": stop, "target": target},
            {"required_order": "stop < entry < target"},
            "INVALID_LONG_RANGE_GEOMETRY",
            branch_id="LONG_SETUP_SELECTED",
        )
    branch_event("SHORT_SETUP_SELECTED", "DIAG_SHORT_SETUP_SELECTED", short_setup)
    if short_setup:
        entry, stop, target = current.close, current.high + STOP_BUFFER_ATR * atr, range_midpoint
        geometry_pass = target < entry < stop
        add(
            "short_entry_stop_target_geometry",
            geometry_pass,
            {"entry": entry, "stop": stop, "target": target},
            {"required_order": "target < entry < stop"},
            "INVALID_SHORT_RANGE_GEOMETRY",
            branch_id="SHORT_SETUP_SELECTED",
        )

    net_rr = _number(features, "net_rr_estimate")
    net_rr_available = net_rr is not None
    _trace(trace_out, check_id="DIAG_NET_RR_AVAILABLE",
        result="PASS" if net_rr_available else "FAIL",
        reason_code=None if net_rr_available else "NET_RR_UNAVAILABLE",
        evidence={"net_rr_available": net_rr_available},
        evaluated_at=trace_time)
    if net_rr_available:
        add(
            "cost_adjusted_research_geometry",
            net_rr >= MIN_NET_RR_RESEARCH,
            net_rr,
            {"minimum_inclusive": MIN_NET_RR_RESEARCH},
            "COST_ADJUSTED_NET_RR_BELOW_RESEARCH_FLOOR",
        )
    else:
        applicability_event("DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY", "DIAG_NET_RR_AVAILABLE", "FAIL",
            {"net_rr_estimate": None})
    engine_reason = candidate.reason_codes[0] if candidate.reason_codes else None
    first_failure = failures[0] if failures else None
    parity = (
        (candidate.state == "RESEARCH_CANDIDATE" and first_failure is None)
        or (candidate.state == "NO_CANDIDATE" and engine_reason == first_failure)
    )
    _trace(trace_out, check_id="DIAG_ENGINE_FIRST_FAILURE_PARITY", result="PASS" if parity else "FAIL",
        reason_code=None if parity else "ENGINE_DIAGNOSTIC_PARITY_MISMATCH",
        evidence={"candidate_state": candidate.state, "engine_first_failure": engine_reason,
                  "diagnostic_first_failure": first_failure}, evaluated_at=trace_time)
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
