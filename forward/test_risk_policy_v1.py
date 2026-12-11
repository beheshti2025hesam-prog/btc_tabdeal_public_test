from datetime import datetime, timezone
from forward.risk_policy_v1 import RiskPolicyV1
from forward.risk_gate_v1 import RiskCheck, RiskGateResult, RiskGateV1
B=datetime(2026,10,7,tzinfo=timezone.utc)

def checks(state="PASS"):
    return tuple(RiskCheck(n,state,"forward:risk:"+n,B) for n in RiskPolicyV1.REQUIRED)

def test_approved_when_all_risk_checks_pass():
    r=RiskPolicyV1().evaluate(observed_at=B,confirmation=type("C",(),{"state":"CONFIRMED_LONG"})(),checks=checks())
    assert r.state=="RISK_APPROVED"

def test_unknown_rejected():
    r=RiskPolicyV1().evaluate(observed_at=B,confirmation=type("C",(),{"state":"CONFIRMED_LONG"})(),checks=checks("UNKNOWN"))
    assert r.state=="RISK_REJECTED"

def test_unconfirmed_rejected():
    r=RiskPolicyV1().evaluate(observed_at=B,confirmation=type("C",(),{"state":"UNCONFIRMED"})(),checks=checks())
    assert r.state=="RISK_REJECTED"


def test_duplicate_risk_check_names_fail_closed():
    valid = checks()
    duplicate = valid + (valid[0],)
    r = RiskPolicyV1().evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=duplicate
    )
    assert r.state == "RISK_REJECTED"
    assert r.reason_codes == ("DUPLICATE_RISK_CHECK_NAME",)


def test_invalid_risk_check_state_and_missing_evidence_ref_fail_closed():
    base = list(checks())
    bad_state = list(base)
    c = bad_state[0]
    bad_state[0] = RiskCheck(c.name, "MAYBE", c.evidence_ref, c.observed_at)
    empty_ref = list(base)
    c = empty_ref[0]
    empty_ref[0] = RiskCheck(c.name, c.state, " ", c.observed_at)
    for candidate, reason in ((bad_state, "RISK_CHECK_INVALID"), (empty_ref, "RISK_CHECK_INVALID")):
        r = RiskPolicyV1().evaluate(
            observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=candidate
        )
        assert r.state == "RISK_REJECTED"
        assert r.reason_codes == (reason,)


def test_naive_and_future_risk_timestamps_fail_closed():
    base = list(checks())
    c = base[0]
    base[0] = RiskCheck(c.name, c.state, c.evidence_ref, datetime(2026, 10, 7, 0, 0))
    r = RiskPolicyV1().evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=base
    )
    assert r.state == "RISK_REJECTED"
    assert r.reason_codes == ("RISK_CHECK_INVALID",)

    future = list(checks())
    c = future[0]
    future[0] = RiskCheck(c.name, c.state, c.evidence_ref, B.replace(year=2027))
    r = RiskPolicyV1().evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=future
    )
    assert r.state == "RISK_REJECTED"
    assert r.reason_codes == ("FUTURE_RISK_EVIDENCE_REJECTED",)


def test_extra_failed_risk_check_cannot_be_ignored():
    r = RiskPolicyV1().evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(),
        checks=checks() + (RiskCheck("extra_integrity_check", "FAIL", "forward:risk:extra", B),)
    )
    assert r.state == "RISK_REJECTED"
    assert r.reason_codes == ("RISK_CHECK_FAILED",)


def test_non_risk_check_values_fail_closed():
    r = RiskPolicyV1().evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(),
        checks=checks() + (object(),)
    )
    assert r.state == "RISK_REJECTED"
    assert r.reason_codes == ("RISK_CHECK_INVALID",)


def test_risk_gate_rejects_custom_policy_approval_with_failed_check():
    class UnsafePolicy:
        def evaluate(self, *, observed_at, confirmation, checks=()):
            return RiskGateResult(observed_at, confirmation.state, checks, "RISK_APPROVED", ("unsafe",))

    failed = list(checks())
    c = failed[0]
    failed[0] = RiskCheck(c.name, "FAIL", c.evidence_ref, c.observed_at)
    result = RiskGateV1(UnsafePolicy()).evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=failed
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("NON_PASS_RISK_CHECK_CANNOT_APPROVE",)


def test_risk_gate_rejects_custom_policy_approval_with_malformed_evidence():
    class UnsafePolicy:
        def evaluate(self, *, observed_at, confirmation, checks=()):
            malformed = (RiskCheck("required", "PASS", "", observed_at),)
            return RiskGateResult(observed_at, confirmation.state, malformed, "RISK_APPROVED", ("unsafe",))

    result = RiskGateV1(UnsafePolicy()).evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=checks()
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("RISK_CHECK_INVALID",)


def test_risk_gate_rejects_non_iterable_checks_without_exception():
    result = RiskGateV1(RiskPolicyV1()).evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=None
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("RISK_CHECKS_INVALID",)


def test_each_required_risk_evidence_gate_is_mandatory():
    complete = checks()
    for required in RiskPolicyV1.REQUIRED:
        partial = tuple(check for check in complete if check.name != required)
        result = RiskPolicyV1().evaluate(
            observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=partial
        )
        assert result.state == "RISK_REJECTED"
        assert "MISSING_RISK_EVIDENCE" in result.reason_codes


def test_extra_portfolio_cost_and_sizing_gates_are_required_for_approval():
    assert {"portfolio_exposure", "account_equity_and_sizing", "execution_cost_model"}.issubset(
        set(RiskPolicyV1.REQUIRED)
    )


def test_risk_gate_rejects_custom_policy_that_sanitizes_failed_input_checks():
    class UnsafePolicy:
        def evaluate(self, *, observed_at, confirmation, checks=()):
            sanitized = tuple(RiskCheck(c.name, "PASS", c.evidence_ref, c.observed_at) for c in checks)
            return RiskGateResult(observed_at, confirmation.state, sanitized, "RISK_APPROVED", ("unsafe",))

    failed = list(checks())
    c = failed[0]
    failed[0] = RiskCheck(c.name, "FAIL", c.evidence_ref, c.observed_at)
    result = RiskGateV1(UnsafePolicy()).evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=failed
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("RISK_POLICY_CHECK_SET_MISMATCH",)


def test_risk_gate_rejects_custom_policy_context_mismatch():
    class UnsafePolicy:
        def evaluate(self, *, observed_at, confirmation, checks=()):
            return RiskGateResult(
                observed_at=observed_at.replace(year=2027), confirmation_state="CONFIRMED_SHORT",
                checks=checks, state="RISK_APPROVED", reason_codes=("unsafe",)
            )

    result = RiskGateV1(UnsafePolicy()).evaluate(
        observed_at=B, confirmation=type("C", (), {"state": "CONFIRMED_LONG"})(), checks=checks()
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("RISK_POLICY_CONTEXT_MISMATCH",)