from datetime import datetime, timezone

from forward.range_family_shadow_gates_v1 import evaluate_range_family_shadow_gates


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _observation(*, cost_verified=True, net_rr=4.0):
    entry, stop = 100.0, 99.5
    target = entry + net_rr * (entry - stop)
    return {
        "schema": "hes_range_direct_engine_evaluation_v1",
        "observer_status": "DIRECT_ENGINE",
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_version": "2.0.0-research",
        "state": "RESEARCH_CANDIDATE",
        "direction": "LONG",
        "entry_reference": entry,
        "stop_loss": stop,
        "take_profit": target,
        "net_rr_estimate": net_rr,
        "cost_model_verified": cost_verified,
        "reason_codes": ["PERSISTENT_TWO_SIDED_RANGE", "BOUNDARY_SWEEP_AND_RECLAIM"],
        "feature_snapshot": {
            "range_width_atr": 14.0,
            "range_persistence": 0.90,
            "choppiness_14": 62.0,
            "efficiency_ratio_20": 0.10,
            "adx_14_15m": 15.0,
            "adx_14_1h": 18.0,
            "adx_14_4h": 20.0,
            "ema50_slope_atr_1h": 0.10,
            "ema50_slope_atr_4h": 0.20,
            "lower_boundary_touches": 3,
            "upper_boundary_touches": 3,
            "range_lower": 98.0,
            "range_upper": 112.0,
            "signal_open": 99.9,
            "signal_high": 100.2,
            "signal_low": 99.6,
            "signal_close": 100.0,
            "atr_14": 1.0,
            "rsi_14": 40.0,
            "rsi_14_previous": 39.0,
            "mfi_14": 50.0,
            "mfi_14_previous": 49.0,
        },
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _evaluate(observation, vetoes=()):
    return evaluate_range_family_shadow_gates(
        observation=observation,
        observed_at=NOW,
        news_status="READY",
        news_veto_flags=list(vetoes),
    )


def test_direct_range_candidate_passes_its_own_confirmation_and_central_risk():
    result = _evaluate(_observation())

    assert result["status"] == "RANGE_SHADOW_GATES_PASSED_RESEARCH_ONLY"
    assert result["confirmation"]["state"] == "CONFIRMED_LONG"
    assert result["confirmation"]["passed_count"] == 5
    assert result["confirmation"]["required_count"] == 5
    assert result["risk"]["state"] == "RISK_APPROVED"
    assert result["risk"]["minimum_rr_policy"] == "CENTRAL_RISK_GATE_MINIMUM_3R"
    assert result["candidate_generation_authorized"] is False
    assert result["paper_candidate_generation_authorized"] is False
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_range_news_veto_blocks_confirmation_and_downstream_risk():
    result = _evaluate(
        _observation(),
        vetoes=("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION",),
    )

    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert any(
        item["name"] == "news_context_ready" and item["state"] == "FAIL"
        for item in result["checks"]
    )
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_range_unverified_cost_model_blocks_confirmation_and_risk():
    result = _evaluate(_observation(cost_verified=False))

    assert result["confirmation"]["state"] == "UNCONFIRMED"
    assert any(
        item["name"] == "cost_model_verified" and item["state"] == "FAIL"
        for item in result["checks"]
    )
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert "RANGE_COST_MODEL_UNVERIFIED" in result["reason_codes"]


def test_range_confirmation_can_pass_while_central_three_risk_gate_rejects():
    result = _evaluate(_observation(net_rr=2.5))

    assert result["confirmation"]["state"] == "CONFIRMED_LONG"
    assert result["risk"]["state"] == "RISK_REJECTED"
    assert any(
        item["name"] == "risk_reward_gate_passed" and item["state"] == "FAIL"
        for item in result["risk"]["checks"]
    )
    assert result["decision_authority"] is False


def test_range_no_candidate_skips_confirmation_and_risk_deterministically():
    observation = _observation()
    observation.update({
        "state": "NO_CANDIDATE",
        "direction": "NONE",
        "entry_reference": None,
        "stop_loss": None,
        "take_profit": None,
        "net_rr_estimate": None,
    })
    result = _evaluate(observation)

    assert result["status"] == "NO_CANDIDATE"
    assert result["confirmation"]["state"] == "NOT_APPLICABLE"
    assert result["risk"]["state"] == "NOT_APPLICABLE"
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
