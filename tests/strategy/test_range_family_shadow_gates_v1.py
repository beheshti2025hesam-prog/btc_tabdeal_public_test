from datetime import datetime, timezone
from unittest.mock import patch

import forward.range_family_shadow_gates_v1 as gates


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _structure(regime="RANGE", *, observed_at=NOW):
    labels = {
        "RANGE": ["LH", "LL", "LH", "HL"],
        "UPTREND": ["HL", "HH", "LH", "HH", "HL"],
        "DOWNTREND": ["LH", "HL", "LH", "LL"],
        "UNKNOWN": ["HH", "LL", "LH", "HH"],
    }[regime]
    assessment = gates.assess_structure_regime_v2(labels, [])
    assert assessment["regime"] == regime
    return {
        "observed_at": observed_at.isoformat(),
        "status": "OBSERVED",
        "regime": regime,
        "regime_policy_version": gates.STRUCTURE_POLICY_VERSION,
        "labels": labels,
        "events": [],
        "regime_evidence": assessment,
    }


def _observation(state="RESEARCH_CANDIDATE", cost_verified=False):
    features = {
        "range_width_atr": 6.0, "range_persistence": 0.9,
        "choppiness_14": 62.0, "efficiency_ratio_20": 0.12,
        "adx_14_15m": 18.0, "adx_14_1h": 20.0, "adx_14_4h": 21.0,
        "ema50_slope_atr_1h": 0.2, "ema50_slope_atr_4h": 0.2,
        "lower_boundary_touches": 3, "upper_boundary_touches": 3,
        "range_lower": 95.0, "range_upper": 110.0, "atr_14": 2.0,
        "signal_open": 96.0, "signal_high": 97.0, "signal_low": 93.0,
        "signal_close": 96.5, "rsi_14": 40.0, "rsi_14_previous": 44.0,
        "mfi_14": 45.0, "mfi_14_previous": 42.0,
    }
    return {
        "observer_status": "VERIFIED", "state": state, "direction": "LONG",
        "entry_reference": 96.5, "stop_loss": 92.7, "take_profit": 102.5,
        "net_rr_estimate": 1.45, "cost_model_verified": cost_verified,
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "reason_codes": ["PERSISTENT_TWO_SIDED_RANGE", "BOUNDARY_SWEEP_AND_RECLAIM"],
        "feature_snapshot": features,
    }


def test_range_confirmation_is_independent_and_cost_unverified_fails_closed():
    observed = _observation()
    captured = {}
    def fake_risk(**kwargs):
        captured["confirmation"] = kwargs["confirmation"]
        return {"risk": type("Risk", (), {
            "state": "RISK_REJECTED", "reason_codes": ("CONFIRMATION_NOT_VALID",),
            "checks": (),
        })()}
    with patch.object(gates, "evaluate_risk_evidence", side_effect=fake_risk):
        result = gates.evaluate_range_family_shadow_gates(
            observation=observed, structure=_structure(), observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert "RANGE_COST_MODEL_UNVERIFIED" in result["reason_codes"]
    assert captured["confirmation"].state == "UNCONFIRMED"
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_range_no_candidate_does_not_run_confirmation_or_risk():
    with patch.object(gates, "evaluate_risk_evidence") as risk:
        result = gates.evaluate_range_family_shadow_gates(
            observation=_observation(state="NO_CANDIDATE"), structure=_structure("DOWNTREND"), observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    assert result["status"] == "NO_CANDIDATE"
    risk.assert_not_called()


def test_range_news_veto_blocks_independent_confirmation():
    observed = _observation(cost_verified=True)
    with patch.object(gates, "evaluate_risk_evidence", return_value={
        "risk": type("Risk", (), {"state": "RISK_REJECTED",
          "reason_codes": ("CONFIRMATION_NOT_VALID",), "checks": ()})()
    }):
        result = gates.evaluate_range_family_shadow_gates(
            observation=observed, structure=_structure(), observed_at=NOW,
            news_status="READY", news_veto_flags=["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
        )
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in result["reason_codes"]
    assert result["execution_enabled"] is False


def test_unverified_observer_never_reaches_risk_gate():
    with patch.object(gates, "evaluate_risk_evidence") as risk:
        result = gates.evaluate_range_family_shadow_gates(
            observation={"observer_status": "BLOCKED"}, observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    assert result["status"] == "BLOCKED_OBSERVER"
    risk.assert_not_called()



def test_mother_structural_range_is_required_for_range_confirmation():
    observed = _observation(cost_verified=True)
    with patch.object(gates, "evaluate_risk_evidence", return_value={
        "risk": type("Risk", (), {"state": "RISK_REJECTED",
          "reason_codes": ("CONFIRMATION_NOT_VALID",), "checks": ()})()
    }):
        result = gates.evaluate_range_family_shadow_gates(
            observation=observed, structure=_structure("UPTREND"), observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    checks = {item["name"]: item["state"] for item in result["checks"]}
    assert checks["mother_structure_regime_valid"] == "FAIL"
    assert result["mother_structure_alignment"]["reason_codes"] == ["MOTHER_STRUCTURE_NOT_RANGE"]
    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert result["execution_enabled"] is False


def test_unknown_mother_structure_is_unknown_not_implicitly_range():
    observed = _observation(cost_verified=True)
    with patch.object(gates, "evaluate_risk_evidence", return_value={
        "risk": type("Risk", (), {"state": "RISK_REJECTED",
          "reason_codes": ("CONFIRMATION_NOT_VALID",), "checks": ()})()
    }):
        result = gates.evaluate_range_family_shadow_gates(
            observation=observed, structure=_structure("UNKNOWN"), observed_at=NOW,
            news_status="READY", news_veto_flags=[],
        )
    checks = {item["name"]: item["state"] for item in result["checks"]}
    assert checks["mother_structure_regime_valid"] == "UNKNOWN"
    assert result["confirmation"]["state"] == "UNCONFIRMED"


def test_stale_or_internally_inconsistent_mother_structure_is_unknown():
    observed = _observation(cost_verified=True)
    stale = _structure()
    stale["observed_at"] = datetime(2026, 12, 5, 11, 45, tzinfo=timezone.utc).isoformat()
    result = gates.evaluate_range_family_shadow_gates(
        observation=observed, structure=stale, observed_at=NOW,
        news_status="READY", news_veto_flags=[],
    )
    assert result["mother_structure_alignment"]["state"] == "UNKNOWN"
    assert result["mother_structure_alignment"]["reason_codes"] == [
        "MOTHER_STRUCTURE_EVIDENCE_INVALID_OR_STALE"
    ]


def test_missing_mother_structure_never_confirms_range():
    observed = _observation(cost_verified=True)
    result = gates.evaluate_range_family_shadow_gates(
        observation=observed, structure=None, observed_at=NOW,
        news_status="READY", news_veto_flags=[],
    )
    checks = {item["name"]: item["state"] for item in result["checks"]}
    assert checks["mother_structure_regime_valid"] == "UNKNOWN"
    assert result["confirmation"]["state"] == "UNCONFIRMED"



def test_mother_structure_payload_must_replay_its_own_policy_evidence():
    observed = _observation(cost_verified=True)
    forged = _structure("UPTREND")
    forged["regime"] = "RANGE"
    forged["regime_evidence"]["regime"] = "RANGE"
    result = gates.evaluate_range_family_shadow_gates(
        observation=observed, structure=forged, observed_at=NOW,
        news_status="READY", news_veto_flags=[],
    )
    assert result["mother_structure_alignment"]["state"] == "UNKNOWN"
    assert result["mother_structure_alignment"]["reason_codes"] == [
        "MOTHER_STRUCTURE_EVIDENCE_POLICY_REPLAY_MISMATCH"
    ]
