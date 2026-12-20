from copy import deepcopy

import pytest

from forward.mother_family_result_contract_v1 import build_family_result
from forward.mother_family_arbitration_input_v1 import (
    build_mother_arbitration_input,
    validate_mother_arbitration_input,
    validate_mother_arbitration_decision,
)

HASH = "a" * 64
OBSERVED = "2026-12-19T12:00:00+00:00"


def _result(variant, state="NO_TRADE"):
    return build_family_result(
        family_id="range_mean_reversion" if variant == "range_v2" else "indicator_strategy",
        family_version="v2" if variant == "range_v2" else "v1",
        engine_id="range_strategy_engine_v2" if variant == "range_v2" else "indicator_strategy",
        engine_version="v2" if variant == "range_v2" else "v1",
        variant_id=variant,
        parent_family_id=None,
        source="gateio_public_spot",
        symbol="BTC_USDT",
        timeframe="15m",
        regime="RANGE",
        observed_at=__import__("datetime").datetime.fromisoformat(OBSERVED),
        input_manifest_sha256=HASH,
        state=state,
        direction="NONE" if state == "NO_TRADE" else "LONG",
        first_failure_gate="SETUP" if state == "NO_TRADE" else "NONE",
        reason_codes=["NO_SETUP"] if state == "NO_TRADE" else ["SETUP_FOUND"],
        evidence={"candidate_generation_authorized": False, "feature_evidence": {"atr": 1.0}},
        geometry=None if state == "NO_TRADE" else {"entry": 100, "stop_loss": 90, "take_profit": 130, "rr": 3},
    )


def _packet(results=None):
    results = results or [_result("trend", "CANDIDATE"), _result("range_v2")]
    return build_mother_arbitration_input({
        "schema": "hes_mother_family_evaluation_batch_v1",
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframe": "15m", "observed_at": OBSERVED,
        "input_manifest_sha256": HASH,
        "family_result_count": len(results), "family_results": results,
    })


def test_packet_preserves_every_candidate_and_no_trade_on_same_manifest():
    packet = _packet()
    assert packet["family_result_count"] == 2
    assert len(packet["candidate_result_sha256s"]) == 1
    assert len(packet["no_trade_result_sha256s"]) == 1
    assert validate_mother_arbitration_input(packet) == (True, None)
    assert packet["mother_decision_authority"] is False
    assert packet["execution_enabled"] is False


def test_rejects_mixed_market_snapshots():
    candidate = _result("trend", "CANDIDATE")
    other = _result("range_v2")
    other["input_manifest_sha256"] = "b" * 64
    from forward.mother_family_result_contract_v1 import canonical_sha256
    other["result_sha256"] = canonical_sha256({k: v for k, v in other.items() if k != "result_sha256"})
    with pytest.raises(ValueError, match="SNAPSHOT_MISMATCH"):
        _packet([candidate, other])


def test_rejects_duplicate_family_variant_and_dropped_result():
    duplicate = _result("trend")
    with pytest.raises(ValueError, match="DUPLICATE_FAMILY_VARIANT"):
        _packet([duplicate, deepcopy(duplicate)])
    packet = _packet()
    decision = {
        "decision_class": "NO_TRADE",
        "consumed_family_result_sha256s": [packet["family_results"][0]["result_sha256"]],
        "selected_family_result_sha256": None,
        "mother_decision_authority": True,
        "confirmation_approval": False, "risk_approval": False,
        "execution_enabled": False, "orders_placed": False, "risk_gate_bypass": False,
    }
    assert validate_mother_arbitration_decision(packet, decision) == (
        False, "MOTHER_DECISION_DROPPED_OR_REORDERED_FAMILY_EVIDENCE"
    )


@pytest.mark.parametrize("failed_gate", ["news", "confirmation", "risk", "precision", "paper_execution"])
def test_candidate_decision_fails_closed_on_each_central_gate(failed_gate):
    candidate = _result("trend", "CANDIDATE")
    candidate["evidence"]["candidate_generation_authorized"] = True
    from forward.mother_family_result_contract_v1 import canonical_sha256
    candidate["result_sha256"] = canonical_sha256({k: v for k, v in candidate.items() if k != "result_sha256"})
    packet = _packet([candidate])
    gates = {
        "news": {"status": "READY"},
        "confirmation": {"status": "CONFIRMED_LONG"},
        "risk": {"status": "RISK_APPROVED"},
        "precision": {"status": "READY"},
        "paper_execution": {"ready": True, "status": "READY", "execution_enabled": False, "orders_placed": False},
    }
    if failed_gate == "paper_execution":
        gates[failed_gate]["ready"] = False
    gates[failed_gate]["status"] = "BLOCKED"
    decision = {
        "decision_class": "PAPER_CANDIDATE",
        "consumed_family_result_sha256s": [candidate["result_sha256"]],
        "selected_family_result_sha256": candidate["result_sha256"],
        "gate_evidence": gates,
        "mother_decision_authority": True,
        "confirmation_approval": True, "risk_approval": True,
        "execution_enabled": False, "orders_placed": False, "risk_gate_bypass": False,
    }
    assert validate_mother_arbitration_decision(packet, decision)[0] is False


def test_candidate_decision_cannot_promote_range_research_candidate_without_authority():
    packet = _packet([_result("range_v2", "CANDIDATE")])
    decision = {
        "decision_class": "PAPER_CANDIDATE",
        "consumed_family_result_sha256s": [packet["family_results"][0]["result_sha256"]],
        "selected_family_result_sha256": packet["family_results"][0]["result_sha256"],
        "gate_evidence": {
            "news": {"status": "READY"}, "confirmation": {"status": "CONFIRMED_LONG"},
            "risk": {"status": "RISK_APPROVED"}, "precision": {"status": "READY"},
            "paper_execution": {"ready": True, "status": "READY"},
        },
        "mother_decision_authority": True,
        "confirmation_approval": True, "risk_approval": True,
        "execution_enabled": False, "orders_placed": False, "risk_gate_bypass": False,
    }
    assert validate_mother_arbitration_decision(packet, decision) == (
        False, "FAMILY_CANDIDATE_NOT_AUTHORIZED_FOR_PAPER_LANE"
    )
