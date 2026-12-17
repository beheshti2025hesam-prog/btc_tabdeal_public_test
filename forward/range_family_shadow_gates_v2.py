"""Non-authorizing Range shadow confirmation using existing engine and Mother evidence.

The Range engine remains the sole owner of Range setup thresholds. This module
only checks its verified candidate envelope, same-decision Mother structure,
verified execution-cost provenance, News vetoes, and the shared Risk Gate.
It never adds Range to the Paper candidate list or authorizes execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any, Mapping

from .confirmation_engine_v1 import ConfirmationCheck, ConfirmationEngineV1, ConfirmationResult
from .market_structure_regime_policy_v2 import (
    VERSION as STRUCTURE_POLICY_VERSION,
    assess_structure_regime_v2,
)
from .range_strategy_engine_v2 import FAMILY_ID, FAMILY_VERSION
from .strategy_gate_pipeline_v1 import evaluate_risk_evidence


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


class _RangeShadowConfirmationPolicy:
    REQUIRED = (
        "range_engine_candidate_valid",
        "candidate_geometry_valid",
        "mother_structure_regime_valid",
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
            "CONFIRMED_" + direction, ("ALL_RANGE_SHADOW_CONFIRMATIONS_PASSED",),
        )


def _check(name: str, state: str, reason: str, observed_at: datetime) -> ConfirmationCheck:
    return ConfirmationCheck(
        name=name,
        state=state,
        evidence_ref="range_shadow:" + reason,
        observed_at=observed_at,
    )


def _mother_structure_alignment(
    structure: Mapping[str, Any] | None,
    observed_at: datetime,
) -> dict[str, Any]:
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
        labels = structure.get("labels")
        events = structure.get("events")
        evidence = structure.get("regime_evidence")
        if (
            not isinstance(observed_at, datetime)
            or observed_at.tzinfo is None or observed_at.utcoffset() is None
            or stamp.tzinfo is None or stamp.utcoffset() is None
            or stamp.astimezone(timezone.utc) != observed_at.astimezone(timezone.utc)
            or structure.get("status") != "OBSERVED"
            or policy_version != STRUCTURE_POLICY_VERSION
            or regime not in ("UPTREND", "DOWNTREND", "RANGE", "UNKNOWN")
            or not isinstance(labels, list) or not all(isinstance(item, str) for item in labels)
            or not isinstance(events, list) or not all(isinstance(item, str) for item in events)
            or not isinstance(evidence, Mapping)
        ):
            return {**unknown, "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_INVALID_OR_STALE"]}
        recomputed = assess_structure_regime_v2(labels, events)
        if evidence != recomputed or regime != recomputed.get("regime"):
            return {**unknown, "reason_codes": ["MOTHER_STRUCTURE_EVIDENCE_POLICY_REPLAY_MISMATCH"]}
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
    structure: Mapping[str, Any] | None,
    observed_at: datetime,
    news_status: str,
    news_veto_flags: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """Evaluate Range shadow evidence; Paper and execution authority always remain false."""
    base = {
        "schema": "hes_range_family_shadow_gates_v2",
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
    if (
        not isinstance(observed_at, datetime)
        or observed_at.tzinfo is None or observed_at.utcoffset() is None
    ):
        return {
            **base, "status": "BLOCKED_CLOCK",
            "reason_codes": ["RANGE_SHADOW_CLOCK_INVALID"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_SHADOW_CLOCK_INVALID"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_SHADOW_CLOCK_INVALID"]},
            "checks": [],
        }
    if not isinstance(observation, Mapping) or observation.get("observer_status") != "VERIFIED":
        return {
            **base, "status": "BLOCKED_OBSERVER",
            "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_NOT_VERIFIED"]},
            "checks": [],
        }
    if observation.get("family_id") != FAMILY_ID or observation.get("family_version") != FAMILY_VERSION:
        return {
            **base, "status": "BLOCKED_FAMILY_IDENTITY",
            "reason_codes": ["RANGE_OBSERVATION_FAMILY_IDENTITY_MISMATCH"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_FAMILY_IDENTITY_MISMATCH"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_FAMILY_IDENTITY_MISMATCH"]},
            "checks": [],
        }
    if observation.get("state") == "NO_CANDIDATE":
        return {
            **base, "status": "NO_CANDIDATE",
            "reason_codes": list(observation.get("reason_codes", [])),
            "confirmation": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
            "risk": {"state": "NOT_APPLICABLE", "reason_codes": ["NO_RANGE_CANDIDATE"]},
            "checks": [],
        }
    if observation.get("state") != "RESEARCH_CANDIDATE":
        return {
            **base, "status": "BLOCKED_OBSERVATION_STATE",
            "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"],
            "confirmation": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"]},
            "risk": {"state": "NOT_EVALUATED", "reason_codes": ["RANGE_OBSERVATION_STATE_INVALID"]},
            "checks": [],
        }

    direction = observation.get("direction")
    entry, stop, target, net_rr = (
        observation.get("entry_reference"),
        observation.get("stop_loss"),
        observation.get("take_profit"),
        observation.get("net_rr_estimate"),
    )
    numeric = (entry, stop, target, net_rr)
    numeric_ok = all(
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
        for value in numeric
    )
    geometry_ok = bool(
        numeric_ok and entry > 0 and stop > 0 and target > 0 and net_rr > 0
        and (
            (direction == "LONG" and stop < entry < target)
            or (direction == "SHORT" and target < entry < stop)
        )
    )
    engine_ok = direction in ("LONG", "SHORT") and observation.get("research_only") is True
    structure_alignment = _mother_structure_alignment(structure, observed_at)
    # A caller-supplied boolean is not cost evidence. The current Tabdeal
    # collector deliberately marks each single-book snapshot unverified and
    # explicitly disclaims fee-tier and historical-slippage certification.
    # Until a separately reviewed, hash-bound cost-model verification contract
    # exists, this gate must remain closed even if an observer says True.
    cost_verified = False
    vetoes = (
        list(news_veto_flags)
        if isinstance(news_veto_flags, (list, tuple))
        and all(isinstance(item, str) and item for item in news_veto_flags)
        else ["NEWS_VETO_EVIDENCE_INVALID"]
    )
    news_ok = news_status == "READY" and not vetoes

    checks = (
        _check("range_engine_candidate_valid", "PASS" if engine_ok else "FAIL", "verified_range_engine_candidate", observed_at),
        _check("candidate_geometry_valid", "PASS" if geometry_ok else "FAIL", "directional_candidate_geometry", observed_at),
        _check("mother_structure_regime_valid", structure_alignment["state"], ",".join(structure_alignment["reason_codes"]), observed_at),
        _check("cost_model_verified", "PASS" if cost_verified else "FAIL", "cost_model_verification_contract_unavailable", observed_at),
        _check("news_context_ready", "PASS" if news_ok else "FAIL", "news_context_and_veto_flags", observed_at),
    )
    candidate_state = "CANDIDATE_LONG" if direction == "LONG" else "CANDIDATE_SHORT" if direction == "SHORT" else "INVALID"
    confirmation = ConfirmationEngineV1(_RangeShadowConfirmationPolicy()).evaluate(
        observed_at=observed_at,
        candidate=_RangeCandidate(candidate_state),
        checks=checks,
    )
    proposal = _RangeProposal(
        policy_version=FAMILY_VERSION,
        decision=direction if direction in ("LONG", "SHORT") else "NO_TRADE",
        direction=direction if direction in ("LONG", "SHORT") else "NONE",
        quality_score=None,
        entry=float(entry) if numeric_ok else 0.0,
        stop_loss=float(stop) if numeric_ok else 0.0,
        take_profit=float(target) if numeric_ok else 0.0,
        rr=float(net_rr) if numeric_ok else 0.0,
        reasons=tuple(str(item) for item in observation.get("reason_codes", []) if isinstance(item, str)),
        checks={item.name: item.state for item in checks},
    )
    risk_bundle = evaluate_risk_evidence(
        proposal=proposal, confirmation=confirmation, observed_at=observed_at,
    )
    risk = risk_bundle["risk"]
    reasons = list(confirmation.reason_codes)
    if not cost_verified:
        reasons.append("RANGE_COST_MODEL_VERIFICATION_NOT_AVAILABLE")
    if not news_ok:
        reasons.extend(vetoes or ["NEWS_CONTEXT_NOT_READY"])
    if not geometry_ok:
        reasons.append("RANGE_CANDIDATE_GEOMETRY_INVALID")
    if structure_alignment["state"] != "PASS":
        reasons.extend(structure_alignment["reason_codes"])
    if risk.state != "RISK_APPROVED":
        reasons.extend(list(risk.reason_codes))
    passed = (
        confirmation.state in ("CONFIRMED_LONG", "CONFIRMED_SHORT")
        and risk.state == "RISK_APPROVED"
    )
    return {
        **base,
        "status": "RANGE_SHADOW_GATES_PASSED_RESEARCH_ONLY" if passed else "BLOCKED_CONFIRMATION_OR_RISK",
        "direction": direction,
        "reason_codes": list(dict.fromkeys(reasons)),
        "mother_structure_alignment": structure_alignment,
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
        "cost_model_verification_status": "NOT_AVAILABLE",
        "news_context_status": news_status,
        "news_veto_flags": vetoes,
        "paper_candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
