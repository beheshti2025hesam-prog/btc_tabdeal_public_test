from types import SimpleNamespace

from scripts.run_strategy_policy_v2_forward_eval import preapproval_paper_eligibility


def gate_evidence():
    return {
        "strategy_family_route": {
            "family_id": "trend_breakout",
            "family_version": "test-family-v1",
            "activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
            "paper_candidate_generation_authorized": True,
            "candidate_generation_authorized": False,
            "execution_enabled": False,
            "orders_placed": False,
        },
        "structure": {"status": "OBSERVED", "regime": "DOWNTREND"},
        "confirmation": {"state": "CONFIRMED_SHORT"},
        "risk": {"state": "RISK_APPROVED"},
        "execution_enabled": False,
        "orders_placed": False,
    }


def proposal(target):
    return SimpleNamespace(
        decision="SHORT",
        direction="SHORT",
        entry=47636.1,
        stop_loss=48110.234052802734,
        take_profit=target,
        # Deliberately carries the same binary-float boundary representation.
        rr=2.999999999999958,
    )


def test_preapproval_accepts_exact_float_three_r_without_weakening_policy():
    result = preapproval_paper_eligibility(
        proposal(46213.6978415918), gate_evidence()
    )
    assert result["eligible"] is True
    assert result["reasons"] == []
    assert result["final_gate_approval_required"] is True
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_preapproval_rejects_materially_sub_three_r_float_geometry():
    result = preapproval_paper_eligibility(
        proposal(46213.6988415918), gate_evidence()
    )
    assert result["eligible"] is False
    assert "RISK_GEOMETRY_INVALID" in result["reasons"]
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
