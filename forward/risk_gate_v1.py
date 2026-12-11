"""Forward-only risk gate primitives.

The gate is intentionally policy-driven. No leverage, sizing, stop distance,
drawdown, RR, or portfolio threshold is hidden in this reference layer.
"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Sequence

RiskCheckState = Literal["PASS","FAIL","UNKNOWN"]
RiskState = Literal["RISK_APPROVED","RISK_REJECTED"]

@dataclass(frozen=True)
class RiskCheck:
    name: str
    state: RiskCheckState
    evidence_ref: str
    observed_at: object

@dataclass(frozen=True)
class RiskGateResult:
    observed_at: object
    confirmation_state: str
    checks: tuple[RiskCheck, ...]
    state: RiskState
    reason_codes: tuple[str, ...]



def validate_risk_checks(checks, observed_at):
    """Shared fail-closed integrity contract for every supplied RiskCheck."""
    try:
        checks = tuple(checks)
    except TypeError:
        return (), "RISK_CHECKS_INVALID"
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
        return checks, "RISK_OBSERVATION_TIMESTAMP_INVALID"
    names = []
    for check in checks:
        if not isinstance(check, RiskCheck):
            return checks, "RISK_CHECK_INVALID"
        if (
            not isinstance(check.name, str) or not check.name.strip()
            or check.state not in ("PASS", "FAIL", "UNKNOWN")
            or not isinstance(check.evidence_ref, str) or not check.evidence_ref.strip()
            or not isinstance(check.observed_at, datetime)
            or check.observed_at.tzinfo is None
        ):
            return checks, "RISK_CHECK_INVALID"
        if check.observed_at > observed_at:
            return checks, "FUTURE_RISK_EVIDENCE_REJECTED"
        names.append(check.name)
    if len(names) != len(set(names)):
        return checks, "DUPLICATE_RISK_CHECK_NAME"
    return checks, None


class RiskGateV1:
    """Fail-closed boundary; a versioned policy must make risk decisions."""

    def __init__(self, policy=None):
        self.policy = policy

    def evaluate(self, *, observed_at, confirmation, checks: Sequence[RiskCheck] = ()) -> RiskGateResult:
        checks, input_error = validate_risk_checks(checks, observed_at)
        if input_error:
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=getattr(confirmation, "state", "UNKNOWN"),
                checks=checks,
                state="RISK_REJECTED",
                reason_codes=(input_error,),
            )
        if self.policy is None:
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=getattr(confirmation, "state", "UNKNOWN"),
                checks=checks,
                state="RISK_REJECTED",
                reason_codes=("NO_POLICY_CONFIGURED",),
            )
        result = self.policy.evaluate(
            observed_at=observed_at,
            confirmation=confirmation,
            checks=checks,
        )
        expected_confirmation_state = getattr(confirmation, "state", "UNKNOWN")
        if not isinstance(result, RiskGateResult):
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=expected_confirmation_state,
                checks=checks,
                state="RISK_REJECTED",
                reason_codes=("RISK_POLICY_RESULT_INVALID",),
            )
        if result.observed_at != observed_at or result.confirmation_state != expected_confirmation_state:
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=expected_confirmation_state,
                checks=checks,
                state="RISK_REJECTED",
                reason_codes=("RISK_POLICY_CONTEXT_MISMATCH",),
            )
        if result.state not in ("RISK_APPROVED", "RISK_REJECTED"):
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=result.confirmation_state,
                checks=checks,
                state="RISK_REJECTED",
                reason_codes=("RISK_POLICY_STATE_INVALID",),
            )
        result_checks, result_error = validate_risk_checks(result.checks, observed_at)
        if result.state == "RISK_APPROVED" and result_error:
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=result.confirmation_state,
                checks=result_checks,
                state="RISK_REJECTED",
                reason_codes=(result_error,),
            )
        if result.state == "RISK_APPROVED" and result_checks != checks:
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=result.confirmation_state,
                checks=result_checks,
                state="RISK_REJECTED",
                reason_codes=("RISK_POLICY_CHECK_SET_MISMATCH",),
            )
        if result.state == "RISK_APPROVED" and any(check.state != "PASS" for check in checks):
            return RiskGateResult(
                observed_at=observed_at,
                confirmation_state=result.confirmation_state,
                checks=result_checks,
                state="RISK_REJECTED",
                reason_codes=("NON_PASS_RISK_CHECK_CANNOT_APPROVE",),
            )
        return result