from __future__ import annotations

from datetime import datetime, timezone
import hashlib

import pytest

from forward.strategy_family_gate_contract_v1 import (
    RANGE_MEAN_REVERSION_CONTRACT_V1,
    TREND_BREAKOUT_CONTRACT_V1,
    assess_family_gate_contract,
)


DECISION_AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def _evidence(contract, direction="LONG"):
    return {
        gate_id: {
            "family_id": contract.family_id,
            "family_version": contract.family_version,
            "contract_version": contract.contract_version,
            "gate_id": gate_id,
            "direction": direction,
            "status": "PASS",
            "evidence_id": "sha256:" + hashlib.sha256(f"{contract.family_id}:{contract.family_version}:{contract.contract_version}:{gate_id}".encode()).hexdigest(),
            "observed_at": "2026-12-14T11:59:00Z",
        }
        for gate_id in contract.required_gates
    }


@pytest.mark.parametrize(
    ("contract", "family_id", "family_version"),
    [
        (
            TREND_BREAKOUT_CONTRACT_V1,
            "trend_breakout",
            TREND_BREAKOUT_CONTRACT_V1.family_version,
        ),
        (
            RANGE_MEAN_REVERSION_CONTRACT_V1,
            "range_mean_reversion",
            RANGE_MEAN_REVERSION_CONTRACT_V1.family_version,
        ),
    ],
)
def test_complete_family_bound_contract_is_only_evidence_complete(contract, family_id, family_version):
    result = assess_family_gate_contract(
        family_id=family_id,
        family_version=family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=_evidence(contract),
    )
    assert result.status == "CONTRACT_EVIDENCE_COMPLETE_NOT_AUTHORIZED"
    assert result.missing_gates == ()
    assert result.failed_gates == ()
    assert result.invalid_gates == ()
    assert result.confirmation_approved is False
    assert result.risk_approved is False
    assert result.paper_candidate_generation_authorized is False
    assert result.execution_enabled is False
    assert result.orders_placed is False


def test_trend_evidence_cannot_satisfy_range_contract():
    trend_evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    result = assess_family_gate_contract(
        family_id=RANGE_MEAN_REVERSION_CONTRACT_V1.family_id,
        family_version=RANGE_MEAN_REVERSION_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=trend_evidence,
    )
    assert result.status == "BLOCKED"
    assert result.missing_gates
    assert result.invalid_gates


def test_range_evidence_cannot_satisfy_trend_contract():
    range_evidence = _evidence(RANGE_MEAN_REVERSION_CONTRACT_V1)
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="SHORT",
        decision_at=DECISION_AT,
        gate_evidence=range_evidence,
    )
    assert result.status == "BLOCKED"
    assert result.missing_gates
    assert result.invalid_gates


def test_wrong_family_version_or_contract_version_is_rejected():
    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["HTF_1H_4H_ALIGNMENT"]["family_version"] = "another-family-version"
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "HTF_1H_4H_ALIGNMENT" in result.invalid_gates


def test_failed_gate_blocks_contract():
    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["PRECISION_1M_ENTRY"]["status"] = "FAIL"
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert result.failed_gates == ("PRECISION_1M_ENTRY",)


def test_future_or_naive_gate_timestamp_is_invalid():
    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["STRUCTURE_CONFIRMATION"]["observed_at"] = "2026-12-14T12:01:00Z"
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert "STRUCTURE_CONFIRMATION" in result.invalid_gates

    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["STRUCTURE_CONFIRMATION"]["observed_at"] = "2026-12-14T11:59:00"
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert "STRUCTURE_CONFIRMATION" in result.invalid_gates


def test_unknown_gate_cannot_be_used_as_a_substitute():
    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["RANGE_PERSISTENCE_AND_BOUNDARY_LOCATION"] = {
        "status": "PASS",
        "evidence_id": "sha256:range",
    }
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "RANGE_PERSISTENCE_AND_BOUNDARY_LOCATION" in result.invalid_gates


def test_unknown_family_and_unsupported_direction_fail_closed():
    with pytest.raises(ValueError, match="UNKNOWN_STRATEGY_FAMILY"):
        assess_family_gate_contract(
            family_id="unregistered",
            family_version="v1",
            direction="LONG",
            decision_at=DECISION_AT,
            gate_evidence={},
        )
    with pytest.raises(ValueError, match="STRATEGY_FAMILY_DIRECTION_UNSUPPORTED"):
        assess_family_gate_contract(
            family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
            family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
            direction="FLAT",
            decision_at=DECISION_AT,
            gate_evidence={},
        )


@pytest.mark.parametrize("contract", [TREND_BREAKOUT_CONTRACT_V1, RANGE_MEAN_REVERSION_CONTRACT_V1])
def test_oos_is_a_promotion_gate_not_a_candidate_observation_gate(contract):
    assert "INDEPENDENT_OUT_OF_SAMPLE_ACCEPTANCE" not in contract.required_gates
    assert contract.promotion_gates == ("INDEPENDENT_OUT_OF_SAMPLE_ACCEPTANCE",)


@pytest.mark.parametrize(
    ("contract", "missing_gate"),
    [
        (TREND_BREAKOUT_CONTRACT_V1, "FEE_SCHEDULE_PROVENANCE"),
        (TREND_BREAKOUT_CONTRACT_V1, "SLIPPAGE_MODEL_PROVENANCE"),
        (RANGE_MEAN_REVERSION_CONTRACT_V1, "FEE_SCHEDULE_PROVENANCE"),
        (RANGE_MEAN_REVERSION_CONTRACT_V1, "SLIPPAGE_MODEL_PROVENANCE"),
    ],
)
def test_verified_fee_and_slippage_provenance_are_required_for_candidate_evidence(contract, missing_gate):
    evidence = _evidence(contract)
    evidence.pop(missing_gate)
    result = assess_family_gate_contract(
        family_id=contract.family_id,
        family_version=contract.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert missing_gate in result.missing_gates


@pytest.mark.parametrize("evidence_id", ["", "sha256:range", "not-a-hash", "sha256:" + "A" * 64])
def test_non_content_addressed_evidence_reference_is_rejected(evidence_id):
    evidence = _evidence(TREND_BREAKOUT_CONTRACT_V1)
    evidence["STRUCTURE_CONFIRMATION"]["evidence_id"] = evidence_id
    result = assess_family_gate_contract(
        family_id=TREND_BREAKOUT_CONTRACT_V1.family_id,
        family_version=TREND_BREAKOUT_CONTRACT_V1.family_version,
        direction="LONG",
        decision_at=DECISION_AT,
        gate_evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "STRUCTURE_CONFIRMATION" in result.invalid_gates
