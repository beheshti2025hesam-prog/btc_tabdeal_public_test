from datetime import datetime

import pytest

from forward.mother_family_result_contract_v1 import build_family_result
from forward.mother_family_arbitration_decision_v1 import arbitrate_mother_family_results_v1

STAMP = "2026-12-19T12:00:00+00:00"
HASH = "a" * 64


def _result(variant, *, state="NO_TRADE", authorized=False, research_only=False):
    return build_family_result(
        family_id="indicator_strategy",
        family_version="indicator-v1",
        engine_id="indicator_strategy",
        engine_version="indicator-v1",
        variant_id=variant,
        parent_family_id="trend_breakout",
        source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
        regime="UPTREND", observed_at=datetime.fromisoformat(STAMP),
        input_manifest_sha256=HASH,
        state=state,
        direction="NONE" if state == "NO_TRADE" else "LONG",
        first_failure_gate="SETUP" if state == "NO_TRADE" else "NONE",
        reason_codes=["NO_SETUP"] if state == "NO_TRADE" else ["SETUP_FOUND"],
        evidence={
            "candidate_generation_authorized": authorized,
            "research_only": research_only,
            "feature_evidence": {"atr": 1.2},
        },
        geometry=None if state == "NO_TRADE" else {
            "entry": 100, "stop_loss": 90, "take_profit": 130, "rr": 3,
        },
    )


def _batch(results):
    return {
        "schema": "hes_mother_family_evaluation_batch_v1",
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframe": "15m", "observed_at": STAMP,
        "input_manifest_sha256": HASH,
        "family_result_count": len(results), "family_results": results,
    }


def _gates():
    return (
        {"status": "READY", "veto_flags": []},
        {"upstream_state": "CONFIRMED_LONG", "reason_codes": []},
        {"upstream_state": "RISK_APPROVED", "reason_codes": []},
        {"status": "READY"},
    )


def _run(results, gates=None, *, bind_candidate_gates=True):
    news, confirmation, risk, precision = gates or _gates()
    confirmation, risk = dict(confirmation), dict(risk)
    candidate = next((item for item in results if item["state"] == "CANDIDATE"), None)
    if bind_candidate_gates and candidate is not None:
        for gate in (confirmation, risk):
            gate.setdefault("candidate_result_sha256", candidate["result_sha256"])
            gate.setdefault("input_manifest_sha256", HASH)
    return arbitrate_mother_family_results_v1(
        _batch(results), news_context=news, confirmation=confirmation,
        risk=risk, precision=precision,
    )


def test_all_family_results_are_consumed_and_unauthorized_candidates_remain_no_trade():
    output = _run([
        _result("trend_confirmation", state="CANDIDATE"),
        _result("momentum_breakout"),
    ])
    decision = output["decision"]
    assert decision["decision_class"] == "NO_TRADE"
    assert len(decision["consumed_family_result_sha256s"]) == 2
    assert decision["selected_family_result_sha256"] is None
    assert decision["reason_codes"] == ["NO_FAMILY_CANDIDATE_HAS_MOTHER_PAPER_AUTHORITY"]
    assert output["validation"]["status"] == "VALID"


@pytest.mark.parametrize("failed", ["news", "confirmation", "risk", "precision"])
def test_each_mother_gate_vetoes_a_candidate(failed):
    gates = list(_gates())
    index = {"news": 0, "confirmation": 1, "risk": 2, "precision": 3}[failed]
    gates[index] = dict(gates[index])
    gates[index]["status" if failed in ("news", "precision") else "upstream_state"] = "BLOCKED"
    output = _run([_result("trend_confirmation", state="CANDIDATE", authorized=True)], tuple(gates))
    assert output["decision"]["decision_class"] == "BLOCKED"
    assert output["decision"]["selected_family_result_sha256"] is None
    assert output["decision"]["execution_enabled"] is False


def test_unique_authorized_candidate_can_only_become_paper_candidate_after_all_gates():
    output = _run([_result("trend_confirmation", state="CANDIDATE", authorized=True)])
    decision = output["decision"]
    assert decision["decision_class"] == "PAPER_CANDIDATE"
    assert decision["selected_family_result_sha256"] == decision["consumed_family_result_sha256s"][0]
    assert decision["mother_decision_authority"] is True
    assert decision["confirmation_approval"] is True
    assert decision["risk_approval"] is True
    assert decision["execution_enabled"] is False
    assert decision["orders_placed"] is False


def test_multiple_authorized_candidates_are_not_ranked_by_order_or_unvalidated_score():
    output = _run([
        _result("trend_confirmation", state="CANDIDATE", authorized=True),
        _result("momentum_breakout", state="CANDIDATE", authorized=True),
    ])
    assert output["decision"]["decision_class"] == "REVIEW_REQUIRED"
    assert output["decision"]["selected_family_result_sha256"] is None


def test_research_only_range_candidate_cannot_be_promoted():
    output = _run([
        _result("range_research", state="CANDIDATE", authorized=False, research_only=True),
    ])
    assert output["decision"]["decision_class"] == "NO_TRADE"
    assert output["decision"]["selected_family_result_sha256"] is None


def test_missing_news_context_fails_closed_even_when_candidate_is_authorized():
    output = _run(
        [_result("trend_confirmation", state="CANDIDATE", authorized=True)],
        gates=({}, {"upstream_state": "CONFIRMED_LONG"}, {"upstream_state": "RISK_APPROVED"}, {"status": "READY"}),
    )
    assert output["decision"]["decision_class"] == "BLOCKED"
    assert "MOTHER_NEWS_VETO" in output["decision"]["reason_codes"]


def test_ready_news_context_with_explicit_veto_flag_still_blocks():
    news, confirmation, risk, precision = _gates()
    news = {"status": "READY", "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"]}
    output = _run(
        [_result("trend_confirmation", state="CANDIDATE", authorized=True)],
        (news, confirmation, risk, precision),
    )
    assert output["decision"]["decision_class"] == "BLOCKED"
    assert "MOTHER_NEWS_VETO" in output["decision"]["reason_codes"]


def test_research_only_flag_blocks_even_if_candidate_authority_bit_is_forged_true():
    output = _run([
        _result("range_research", state="CANDIDATE", authorized=True, research_only=True),
    ])
    assert output["decision"]["decision_class"] == "NO_TRADE"
    assert output["decision"]["selected_family_result_sha256"] is None



def test_candidate_cannot_be_approved_by_unbound_confirmation_or_risk_evidence():
    output = _run(
        [_result("trend_confirmation", state="CANDIDATE", authorized=True)],
        bind_candidate_gates=False,
    )
    assert output["decision"]["decision_class"] == "BLOCKED"
    assert "MOTHER_CONFIRMATION_EVIDENCE_NOT_CANDIDATE_BOUND" in output["decision"]["reason_codes"]
    assert "MOTHER_RISK_EVIDENCE_NOT_CANDIDATE_BOUND" in output["decision"]["reason_codes"]


@pytest.mark.parametrize(
    "veto_flags",
    [
        [{"malformed": True}],
        [7],
        [""],
        ["HIGH_IMPACT_NEWS", 7],
    ],
)
def test_malformed_news_veto_members_fail_closed(veto_flags):
    news, confirmation, risk, precision = _gates()
    news = {"status": "READY", "veto_flags": veto_flags}
    output = _run(
        [_result("trend_confirmation", state="CANDIDATE", authorized=True)],
        (news, confirmation, risk, precision),
    )
    decision = output["decision"]
    assert decision["decision_class"] == "BLOCKED"
    assert "MOTHER_NEWS_VETO" in decision["reason_codes"]
    assert "NEWS_VETO_FLAGS_INVALID" in decision["gate_evidence"]["news"]["veto_flags"]
    assert decision["execution_enabled"] is False
    assert decision["orders_placed"] is False
