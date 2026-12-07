"""Independent, non-authorizing Confirmation/Risk diagnostics for Range v2.

This module evaluates a verified Range observation on its own evidence path.
It does not create a Strategy Family candidate, grant router paper authority,
or authorize execution. Unverified costs and News vetoes remain hard blockers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any, Mapping

from .confirmation_engine_v1 import (
    ConfirmationCheck,
    ConfirmationEngineV1,
    ConfirmationResult,
)
from .strategy_gate_pipeline_v1 import evaluate_risk_evidence
from .market_structure_regime_policy_v2 import (
    assess_structure_regime_v2,
    VERSION as STRUCTURE_POLICY_VERSION,
)


@dataclass(frozen=True)
class _RangeProposal:
    policy_version: str
    decision: str
    direction: str
    quality_score: float | None
    entry: float
    stop_loss: float
    take_profit: float
    rr: float
    reasons: tuple[str, ...]
    checks: Mapping[str, str]


@dataclass(frozen=True)
class _RangeCandidate:
    state: str


class _RangeConfirmationPolicy:
    REQUIRED = (
        "candidate_geometry_valid",
        "range_regime_evidence_valid",
        "mother_structure_regime_valid",
        "sweep_reclaim_evidence_valid",
        "cost_model_verified",
        "news_context_ready",
    )

    def evaluate(self, *, observed_at, candidate, checks=()):
        checks = tuple(checks)
        by_name = {item.name: item for item in checks}
        state = getattr(candidate, "state", "UNKNOWN")
        missing = tuple(name for name in self.REQUIRED if name not in by_name)
        passed = sum(item.state == "PASS" for item in checks)
        if state not in ("CANDIDATE_LONG", "CANDIDATE_SHORT"):
            return ConfirmationResult(
                observed_at, state, checks, passed, len(self.REQUIRED),
                "UNCONFIRMED", ("NO_VALID_RANGE_CANDIDATE",),
            )
        if missing or any(item.state == "UNKNOWN" for item in checks):
            return ConfirmationResult(
                observed_at, state, checks, passed, len(self.REQUIRED),
                "UNCONFIRMED", ("RANGE_CONFIRMATION_EVIDENCE_INCOMPLETE",) + missing,
            )
        if any(by_name[name].state != "PASS" for name in self.REQUIRED):
            failed = tuple(name.upper() for name in self.REQUIRED if by_name[name].state != "PASS")
            return ConfirmationResult(
                observed_at, state, checks, passed, len(self.REQUIRED),
                "UNCONFIRMED", ("RANGE_CONFIRMATION_REQUIRED_CHECK_FAILED",) + failed,
            )
        direction = "LONG" if state == "CANDIDATE_LONG" else "SHORT"
        return ConfirmationResult(
            observed_at, state, checks, len(self.REQUIRED), len(self.REQUIRED),
            "CONFIRMED_" + direction, ("ALL_RANGE_CONFIRMATIONS_PASSED",),
        )


def _number(features: Mapping[str, Any], key: str) -> float | None:
    value = features.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _check(name: str, ok: bool, reason: str, observed_at: datetime) -> ConfirmationCheck:
    return ConfirmationCheck(
        name=name,
        state="PASS" if ok else "FAIL",
        evidence_ref="range_observation:" + reason,
        observed_at=observed_at,
    )


def _mother_structure_alignment(
    structure: Mapping[str, Any] | None,
    observed_at: datetime,
) -> dict[str, Any]:
    """Validate same-snapshot Mother structure evidence without granting authority."""
    unknown = {
        "state": "UNKNOWN",
        "regime": "UNKNOWN",
        "policy_version": None,
        "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_MISSING"],
    }
    if not isinstance(structure, Mapping):
        return unknown
    try:
        stamp = datetime.fromisoformat(str(structure.get("observed_at", "")).replace("Z", "+00:00"))
        regime = structure.get("regime")
        policy_version = structure.get("regime_policy_version")
        evidence = structure.get("regime_evidence")
        labels = structure.get("labels")
        events = structure.get("events")
        if (
            stamp.tzinfo is None or stamp.utcoffset() is None
            or stamp.astimezone(observed_at.tzinfo) != observed_at
            or structure.get("status") != "OBSERVED"
            or policy_version != STRUCTURE_POLICY_VERSION
            or regime not in ("UPTREND", "DOWNTREND", "RANGE", "UNKNOWN")
            or not isinstance(evidence, Mapping)
            or evidence.get("policy_version") != STRUCTURE_POLICY_VERSION
            or evidence.get("regime") != regime
            or not isinstance(evidence.get("reason_codes"), list)
            or not evidence.get("reason_codes")
            or not isinstance(evidence.get("evidence"), Mapping)
            or not isinstance(labels, list)
            or not isinstance(events, list)
            or any(not isinstance(item, str) for item in labels + events)
        ):
            return {
                **unknown,
                "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_INVALID_OR_STALE"],
            }
        detail = evidence["evidence"]
        recent_directions = [
            "BULLISH" if item.endswith("_BULLISH") else "BEARISH"
            for item in events
            if item.endswith("_BULLISH") or item.endswith("_BEARISH")
        ][-3:]
        if (
            detail.get("recent_labels") != labels[-8:]
            or detail.get("recent_directional_events") != recent_directions
        ):
            return {
                **unknown,
                "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_INTERNAL_MISMATCH"],
            }
        recomputed = assess_structure_regime_v2(labels, events)
        if (
            recomputed.get("regime") != regime
            or recomputed.get("reason_codes") != evidence.get("reason_codes")
            or recomputed.get("evidence") != detail
        ):
            return {
                **unknown,
                "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_POLICY_REPLAY_MISMATCH"],
            }
        if regime == "RANGE":
            return {
                "state": "PASS", "regime": regime,
                "policy_version": policy_version,
                "reason_codes": ["MOTHER_STRUCTURAL_RANGE_CONFIRMED"],
            }
        if regime in ("UPTREND", "DOWNTREND"):
            return {
                "state": "FAIL", "regime": regime,
                "policy_version": policy_version,
                "reason_codes": ["MOTHER_STRUCTURE_NOT_RANGE"],
            }
        return {
            "state": "UNKNOWN", "regime": regime,
            "policy_version": policy_version,
            "reason_codes": ["MOTHER_STRUCTURE_REGIME_UNKNOWN"],
        }
    except (TypeError, ValueError, OverflowError):
        return {**unknown, "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_INVALID_OR_STALE"]}


def evaluate_range_family_shadow_gates(
    *,
    observation: Mapping[str, Any] | None,
    structure: Mapping[str, Any] | None = None,
    observed_at: datetime,
    news_status: str,
    news_veto_flags: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """Run Range-specific confirmation and central risk checks without authority.

    DIRECT_ENGINE envelopes are computed from the current shared snapshot.
    """
    structure_alignment = _mother_structure_alignment(structure, observed_at)
    base = {
        "schema": "hes_range_family_shadow_gates_v1",
        "mother_structure_alignment": structure_alignment,
        "mode": "RESEARCH_DIAGNOSTIC_ONLY",
        "candidate_generation_authorized": False,
        "paper_candidate_generation_authorized": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
        "capital_mutated": False,
        "venue_adapter_called": False,
    }
    if not isinstance(observation, Mapping) or observation.get("observer_status") not in ("VERIFIED", "DIRECT_ENGINE"):
        return {
            **base,
            "status": "BLOCKED_OBSERVER",
            "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"]},
            "checks": [],
        }
    if observation.get("state") == "NO_CANDIDATE":
        return {
            **base,
            "status": "NO_CANDIDATE",
            "reason_codes": list(observation.get("reason_codes", [])),
            "confirmation": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
            "risk": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
            "checks": [],
        }
    if observation.get("state") != "RESEARCH_CANDIDATE":
        return {
            **base,
            "status": "BLOCKED_OBSERVATION_STATE",
            "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"]},
            "checks": [],
        }

    direction = observation.get("direction")
    features = observation.get("feature_snapshot")
    features = features if isinstance(features, Mapping) else {}
    entry = observation.get("entry_reference")
    stop = observation.get("stop_loss")
    target = observation.get("take_profit")
    net_rr = observation.get("net_rr_estimate")
    numeric = (entry, stop, target, net_rr)
    numeric_ok = all(
        not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(float(value))
        for value in numeric
    )
    geometry_ok = bool(numeric_ok and entry > 0 and stop > 0 and target > 0 and (
        (direction == "LONG" and stop < entry < target)
        or (direction == "SHORT" and target < entry < stop)
    ) and net_rr >= 1.20)

    width_atr = _number(features, "range_width_atr")
    persistence = _number(features, "range_persistence")
    chop = _number(features, "choppiness_14")
    efficiency = _number(features, "efficiency_ratio_20")
    adx15 = _number(features, "adx_14_15m")
    adx1h = _number(features, "adx_14_1h")
    adx4h = _number(features, "adx_14_4h")
    slope1h = _number(features, "ema50_slope_atr_1h")
    slope4h = _number(features, "ema50_slope_atr_4h")
    lower_touches = _number(features, "lower_boundary_touches")
    upper_touches = _number(features, "upper_boundary_touches")
    range_ok = all(value is not None for value in (
        width_atr, persistence, chop, efficiency, adx15, adx1h, adx4h,
        slope1h, slope4h, lower_touches, upper_touches,
    )) and (
        3.0 <= width_atr <= 14.0 and persistence >= 0.80 and chop >= 58.0
        and efficiency <= 0.25 and adx15 < 23.0 and adx1h < 28.0
        and adx4h < 28.0 and slope1h <= 0.60 and slope4h <= 0.60
        and lower_touches >= 2 and upper_touches >= 2
    )

    lower = _number(features, "range_lower")
    upper = _number(features, "range_upper")
    open_ = _number(features, "signal_open")
    high = _number(features, "signal_high")
    low = _number(features, "signal_low")
    close = _number(features, "signal_close")
    rsi = _number(features, "rsi_14")
    rsi_prev = _number(features, "rsi_14_previous")
    mfi = _number(features, "mfi_14")
    mfi_prev = _number(features, "mfi_14_previous")
    wick_ok = False
    if all(value is not None for value in (lower, upper, open_, high, low, close, rsi, rsi_prev, mfi, mfi_prev)):
        width = upper - lower
        body = max(abs(close - open_), (_number(features, "atr_14") or 0.0) * 0.02)
        if width > 0 and body > 0:
            lower_wick = min(open_, close) - low
            upper_wick = high - max(open_, close)
            if direction == "LONG":
                wick_ok = (
                    low < lower and close > lower and lower_wick >= 1.25 * body
                    and close <= lower + 0.30 * width and rsi < 45.0
                    and rsi > rsi_prev and mfi > mfi_prev and mfi < 60.0
                )
            elif direction == "SHORT":
                wick_ok = (
                    high > upper and close < upper and upper_wick >= 1.25 * body
                    and close >= upper - 0.30 * width and rsi > 55.0
                    and rsi < rsi_prev and mfi < mfi_prev and mfi > 40.0
                )

    cost_verified = observation.get("cost_model_verified") is True
    news_ok = news_status == "READY" and not news_veto_flags
    structure_check = ConfirmationCheck(
        name="mother_structure_regime_valid",
        state=structure_alignment["state"],
        evidence_ref="mother_structure:" + ",".join(structure_alignment["reason_codes"]),
        observed_at=observed_at,
    )
    checks = (
        _check("candidate_geometry_valid", geometry_ok, "geometry_and_net_rr", observed_at),
        _check("range_regime_evidence_valid", bool(range_ok), "range_features_and_two_sided_touches", observed_at),
        structure_check,
        _check("sweep_reclaim_evidence_valid", wick_ok, "closed_candle_sweep_reclaim_and_rsi_mfi", observed_at),
        _check("cost_model_verified", cost_verified, "verified_cost_model", observed_at),
        _check("news_context_ready", news_ok, "news_context_and_veto_flags", observed_at),
    )
    candidate_state = "CANDIDATE_LONG" if direction == "LONG" else "CANDIDATE_SHORT" if direction == "SHORT" else "INVALID"
    confirmation = ConfirmationEngineV1(_RangeConfirmationPolicy()).evaluate(
        observed_at=observed_at,
        candidate=_RangeCandidate(candidate_state),
        checks=checks,
    )
    proposal = _RangeProposal(
        policy_version=str(observation.get("family_version", "UNKNOWN")),
        decision=direction if direction in ("LONG", "SHORT") else "NO_TRADE",
        direction=direction if direction in ("LONG", "SHORT") else "NONE",
        quality_score=None,
        entry=float(entry) if numeric_ok else 0.0,
        stop_loss=float(stop) if numeric_ok else 0.0,
        take_profit=float(target) if numeric_ok else 0.0,
        rr=float(net_rr) if numeric_ok else 0.0,
        reasons=tuple(str(item) for item in observation.get("reason_codes", [])),
        checks={item.name: item.state for item in checks},
    )
    risk_bundle = evaluate_risk_evidence(
        proposal=proposal,
        confirmation=confirmation,
        observed_at=observed_at,
    )
    risk = risk_bundle["risk"]
    reason_codes = list(confirmation.reason_codes)
    if not cost_verified:
        reason_codes.append("RANGE_COST_MODEL_UNVERIFIED")
    if not news_ok:
        reason_codes.extend(list(news_veto_flags) or ["NEWS_CONTEXT_NOT_READY"])
    if not geometry_ok:
        reason_codes.append("RANGE_CANDIDATE_GEOMETRY_INVALID")
    if not range_ok:
        reason_codes.append("RANGE_REGIME_EVIDENCE_INVALID")
    if not wick_ok:
        reason_codes.append("RANGE_SWEEP_RECLAIM_EVIDENCE_INVALID")
    if risk.state != "RISK_APPROVED":
        reason_codes.extend(list(risk.reason_codes))
    return {
        **base,
        "status": (
            "RANGE_SHADOW_GATES_PASSED_RESEARCH_ONLY"
            if confirmation.state in ("CONFIRMED_LONG", "CONFIRMED_SHORT")
            and risk.state == "RISK_APPROVED"
            else "BLOCKED_CONFIRMATION_OR_RISK"
        ),
        "direction": direction,
        "reason_codes": list(dict.fromkeys(reason_codes)),
        "checks": [
            {"name": item.name, "state": item.state, "evidence_ref": item.evidence_ref}
            for item in checks
        ],
        "confirmation": {
            "state": confirmation.state,
            "passed_count": confirmation.passed_count,
            "required_count": confirmation.required_count,
            "reason_codes": list(confirmation.reason_codes),
        },
        "risk": {
            "state": risk.state,
            "reason_codes": list(risk.reason_codes),
            "checks": [
                {"name": item.name, "state": item.state, "evidence_ref": item.evidence_ref}
                for item in risk.checks
            ],
            "simulation_only": True,
            "minimum_rr_policy": "CENTRAL_RISK_GATE_MINIMUM_3R",
        },
        "cost_model_verified": cost_verified,
        "news_context_status": news_status,
        "news_veto_flags": list(news_veto_flags),
        "paper_candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
