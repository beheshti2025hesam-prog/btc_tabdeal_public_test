from datetime import datetime, timezone
from unittest.mock import patch

import forward.range_family_shadow_gates_v1 as gates


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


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
            observation=observed, observed_at=NOW,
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
            observation=_observation(state="NO_CANDIDATE"), observed_at=NOW,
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
            observation=observed, observed_at=NOW,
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
