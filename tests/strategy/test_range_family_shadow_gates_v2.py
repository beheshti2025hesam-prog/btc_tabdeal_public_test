from datetime import datetime, timezone
from unittest.mock import patch

import pytest

import forward.range_family_shadow_gates_v2 as gates


NOW = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)


def _structure(regime="RANGE", *, observed_at=NOW):
    labels = {
        "RANGE": ["LH", "LL", "LH", "HL"],
        "UPTREND": ["HH", "HL", "HH", "HL"],
        "DOWNTREND": ["LH", "HL", "LH", "LL"],
        "UNKNOWN": ["HH", "LL", "LH", "HH"],
    }[regime]
    evidence = gates.assess_structure_regime_v2(labels, [])
    assert evidence["regime"] == regime
    return {
        "observed_at": observed_at.isoformat(),
        "status": "OBSERVED",
        "regime": regime,
        "regime_policy_version": gates.STRUCTURE_POLICY_VERSION,
        "labels": labels,
        "events": [],
        "regime_evidence": evidence,
    }


def _observation(*, state="RESEARCH_CANDIDATE", cost_verified=False):
    return {
        "observer_status": "VERIFIED",
        "state": state,
        "family_id": gates.FAMILY_ID,
        "family_version": gates.FAMILY_VERSION,
        "direction": "LONG",
        "entry_reference": 96.5,
        "stop_loss": 92.7,
        "take_profit": 102.5,
        "net_rr_estimate": 1.45,
        "cost_model_verified": cost_verified,
        "research_only": True,
        "reason_codes": ["PERSISTENT_TWO_SIDED_RANGE", "BOUNDARY_SWEEP_AND_RECLAIM"],
    }


def _risk(state="RISK_REJECTED"):
    reasons = ("ALL_RISK_GATES_PASSED",) if state == "RISK_APPROVED" else ("CONFIRMATION_NOT_VALID",)
    return {"risk": type("Risk", (), {
        "state": state, "reason_codes": reasons, "checks": (),
    })()}


def test_caller_boolean_cannot_forge_verified_execution_cost_model():
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk("RISK_REJECTED")):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True),
            structure=_structure("RANGE"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    checks = {item["name"]: item["state"] for item in result["checks"]}
    assert checks["cost_model_verified"] == "FAIL"
    assert result["cost_model_verified"] is False
    assert result["cost_model_verification_status"] == "NOT_AVAILABLE"
    assert result["status"] == "BLOCKED_CONFIRMATION_OR_RISK"
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert "RANGE_COST_MODEL_VERIFICATION_NOT_AVAILABLE" in result["reason_codes"]
    assert result["paper_candidate_generation_authorized"] is False
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
    assert result["venue_adapter_called"] is False


def test_unverified_cost_model_blocks_range_confirmation_and_risk():
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=False),
            structure=_structure("RANGE"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    checks = {item["name"]: item["state"] for item in result["checks"]}
    assert checks["cost_model_verified"] == "FAIL"
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert "RANGE_COST_MODEL_VERIFICATION_NOT_AVAILABLE" in result["reason_codes"]


def test_mother_directional_structure_vetoes_range_candidate():
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True),
            structure=_structure("DOWNTREND"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    assert result["mother_structure_alignment"]["state"] == "FAIL"
    assert result["mother_structure_alignment"]["reason_codes"] == ["MOTHER_STRUCTURE_NOT_RANGE"]
    assert result["confirmation"]["state"] == "UNCONFIRMED"


def test_unknown_or_missing_mother_structure_never_confirms_range():
    for structure in (None, _structure("UNKNOWN")):
        with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
            result = gates.evaluate_range_family_shadow_gates(
                observation=_observation(cost_verified=True),
                structure=structure,
                observed_at=NOW,
                news_status="READY",
                news_veto_flags=[],
            )
        assert result["mother_structure_alignment"]["state"] == "UNKNOWN"
        assert result["confirmation"]["state"] == "UNCONFIRMED"


def test_stale_mother_structure_is_rejected():
    stale = _structure("RANGE", observed_at=datetime(2026, 12, 14, 14, 45, tzinfo=timezone.utc))
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True),
            structure=stale,
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    assert result["mother_structure_alignment"]["state"] == "UNKNOWN"
    assert result["mother_structure_alignment"]["reason_codes"] == ["MOTHER_STRUCTURE_EVIDENCE_INVALID_OR_STALE"]


def test_forged_mother_structure_evidence_fails_policy_replay():
    forged = _structure("UPTREND")
    forged["regime"] = "RANGE"
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True),
            structure=forged,
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    assert result["mother_structure_alignment"]["state"] == "UNKNOWN"
    assert result["mother_structure_alignment"]["reason_codes"] == ["MOTHER_STRUCTURE_EVIDENCE_POLICY_REPLAY_MISMATCH"]


def test_news_veto_blocks_range_shadow_confirmation():
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True),
            structure=_structure("RANGE"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
        )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in result["reason_codes"]


def test_no_candidate_does_not_invoke_confirmation_risk_path():
    with patch.object(gates, "evaluate_risk_evidence") as risk:
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(state="NO_CANDIDATE"),
            structure=_structure("DOWNTREND"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    assert result["status"] == "NO_CANDIDATE"
    risk.assert_not_called()


def test_invalid_observer_or_family_identity_fails_closed_before_risk():
    with patch.object(gates, "evaluate_risk_evidence") as risk:
        result = gates.evaluate_range_family_shadow_gates(
            observation={"observer_status": "BLOCKED"},
            structure=_structure("RANGE"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
        assert result["status"] == "BLOCKED_OBSERVER"
        bad_family = _observation(cost_verified=True)
        bad_family["family_version"] = "unknown"
        result = gates.evaluate_range_family_shadow_gates(
            observation=bad_family,
            structure=_structure("RANGE"),
            observed_at=NOW,
            news_status="READY",
            news_veto_flags=[],
        )
    assert result["status"] == "BLOCKED_FAMILY_IDENTITY"
    risk.assert_not_called()


def test_invalid_geometry_and_risk_veto_remain_blocked():
    bad = _observation(cost_verified=True)
    bad["stop_loss"] = 100.0
    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk()):
        result = gates.evaluate_range_family_shadow_gates(
            observation=bad, structure=_structure("RANGE"), observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert "RANGE_CANDIDATE_GEOMETRY_INVALID" in result["reason_codes"]

    with patch.object(gates, "evaluate_risk_evidence", return_value=_risk("RISK_REJECTED")):
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(cost_verified=True), structure=_structure("RANGE"),
            observed_at=NOW, news_status="READY", news_veto_flags=[],
        )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert result["status"] == "BLOCKED_CONFIRMATION_OR_RISK"
