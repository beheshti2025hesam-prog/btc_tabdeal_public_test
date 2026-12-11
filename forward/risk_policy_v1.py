"""Fail-closed observation-only risk policy: evidence completeness and integrity."""
from __future__ import annotations
from datetime import datetime

from .risk_gate_v1 import RiskCheck, RiskGateResult, validate_risk_checks


class RiskPolicyV1:
    REQUIRED = (
        "confirmation_valid",
        "risk_context_available",
        "entry_stop_target_geometry_valid",
        "risk_reward_gate_passed",
        "execution_disabled",
        "portfolio_exposure",
        "account_equity_and_sizing",
        "execution_cost_model",
    )
    VALID_STATES = ("PASS", "FAIL", "UNKNOWN")

    @staticmethod
    def _reject(observed_at, confirmation_state, checks, reason):
        return RiskGateResult(
            observed_at, confirmation_state, tuple(checks), "RISK_REJECTED", (reason,)
        )

    def evaluate(self, *, observed_at, confirmation, checks=()):
        confirmation_state = getattr(confirmation, "state", "UNKNOWN")
        checks, validation_error = validate_risk_checks(checks, observed_at)
        if validation_error:
            return self._reject(observed_at, confirmation_state, checks, validation_error)
        if confirmation_state not in ("CONFIRMED_LONG", "CONFIRMED_SHORT"):
            return self._reject(observed_at, confirmation_state, checks, "CONFIRMATION_NOT_VALID")

        by = {check.name: check for check in checks}
        missing = tuple(name for name in self.REQUIRED if name not in by)
        if missing:
            return RiskGateResult(
                observed_at, confirmation_state, checks, "RISK_REJECTED",
                ("MISSING_RISK_EVIDENCE",) + missing,
            )
        if any(check.state == "UNKNOWN" for check in checks):
            return self._reject(observed_at, confirmation_state, checks, "UNKNOWN_RISK_EVIDENCE")
        # Extra evidence is not allowed to contradict an otherwise passing
        # required set. Every supplied risk check must be PASS for approval.
        if any(check.state != "PASS" for check in checks):
            return self._reject(observed_at, confirmation_state, checks, "RISK_CHECK_FAILED")
        return RiskGateResult(
            observed_at, confirmation_state, checks, "RISK_APPROVED", ("ALL_RISK_GATES_PASSED",)
        )