"""Versioned, family-specific gate evidence contracts for HES.

The evaluator checks evidence completeness and binding only. A passing result is
not candidate authority, confirmation approval, risk approval, or permission to
generate paper candidates. Quantitative thresholds stay in separately reviewed
family policies; this module does not tune or relax them.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Mapping


@dataclass(frozen=True)
class FamilyGateContract:
    family_id: str
    family_version: str
    contract_version: str
    required_gates: tuple[str, ...]
    # Promotion gates are evaluated only after a candidate cohort exists.
    # They must never block the observation needed to produce that cohort.
    promotion_gates: tuple[str, ...] = ()
    supported_directions: tuple[str, ...] = ("LONG", "SHORT")


@dataclass(frozen=True)
class FamilyGateAssessment:
    family_id: str
    family_version: str
    contract_version: str
    direction: str
    status: str
    missing_gates: tuple[str, ...]
    failed_gates: tuple[str, ...]
    invalid_gates: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    confirmation_approved: bool = False
    risk_approved: bool = False
    paper_candidate_generation_authorized: bool = False
    execution_enabled: bool = False
    orders_placed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "family_id": self.family_id,
            "family_version": self.family_version,
            "contract_version": self.contract_version,
            "direction": self.direction,
            "status": self.status,
            "missing_gates": list(self.missing_gates),
            "failed_gates": list(self.failed_gates),
            "invalid_gates": list(self.invalid_gates),
            "evidence_ids": list(self.evidence_ids),
            "confirmation_approved": self.confirmation_approved,
            "risk_approved": self.risk_approved,
            "paper_candidate_generation_authorized": self.paper_candidate_generation_authorized,
            "execution_enabled": self.execution_enabled,
            "orders_placed": self.orders_placed,
        }


TREND_BREAKOUT_CONTRACT_V1 = FamilyGateContract(
    family_id="trend_breakout",
    family_version="hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
    contract_version="hes-trend-breakout-gate-contract-v1.0.0",
    required_gates=(
        "HTF_1H_4H_ALIGNMENT",
        "CLOSED_15M_20_BAR_BREAKOUT",
        "EMA50_VWAP20_LOCATION",
        "RSI_MFI_FLOW_CONFIRMATION",
        "STRUCTURE_CONFIRMATION",
        "INDEPENDENT_CONFIRMATION_GATE",
        "INDEPENDENT_RISK_GATE",
        "PRECISION_1M_ENTRY",
        "FEE_SCHEDULE_PROVENANCE",
        "SLIPPAGE_MODEL_PROVENANCE",
    ),
    promotion_gates=("INDEPENDENT_OUT_OF_SAMPLE_ACCEPTANCE",),
)

RANGE_MEAN_REVERSION_CONTRACT_V1 = FamilyGateContract(
    family_id="range_mean_reversion",
    family_version="hes-range-mean-reversion-v2.0.0-research",
    contract_version="hes-range-mean-reversion-gate-contract-v1.0.0",
    required_gates=(
        "RANGE_PERSISTENCE_AND_BOUNDARY_LOCATION",
        "REVERSAL_STRUCTURE_CONFIRMATION",
        "COST_ADJUSTED_ENTRY_GEOMETRY",
        "INDEPENDENT_CONFIRMATION_GATE",
        "INDEPENDENT_RISK_GATE",
        "PRECISION_1M_ENTRY",
        "FEE_SCHEDULE_PROVENANCE",
        "SLIPPAGE_MODEL_PROVENANCE",
    ),
    promotion_gates=("INDEPENDENT_OUT_OF_SAMPLE_ACCEPTANCE",),
)

CONTRACTS = {
    TREND_BREAKOUT_CONTRACT_V1.family_id: TREND_BREAKOUT_CONTRACT_V1,
    RANGE_MEAN_REVERSION_CONTRACT_V1.family_id: RANGE_MEAN_REVERSION_CONTRACT_V1,
}


def _is_content_addressed_evidence_ref(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None


def _parse_aware_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def assess_family_gate_contract(
    *,
    family_id: str,
    family_version: str,
    direction: str,
    decision_at: datetime,
    gate_evidence: Mapping[str, Mapping[str, Any]],
) -> FamilyGateAssessment:
    """Check exact family-bound evidence; caller must resolve and verify its SHA-256 artifact.

    This assessment is non-authorizing and never approves confirmation, risk,
    paper candidate generation, or execution.
    """
    contract = CONTRACTS.get(family_id)
    if contract is None:
        raise ValueError("UNKNOWN_STRATEGY_FAMILY")
    if family_version != contract.family_version:
        raise ValueError("STRATEGY_FAMILY_VERSION_MISMATCH")
    if direction not in contract.supported_directions:
        raise ValueError("STRATEGY_FAMILY_DIRECTION_UNSUPPORTED")
    decision_time = _parse_aware_timestamp(decision_at)
    if decision_time is None:
        raise ValueError("DECISION_TIMESTAMP_INVALID")
    if not isinstance(gate_evidence, Mapping):
        raise ValueError("GATE_EVIDENCE_MUST_BE_A_MAPPING")

    required = set(contract.required_gates)
    missing: list[str] = []
    failed: list[str] = []
    invalid: list[str] = []
    evidence_ids: list[str] = []

    for gate_id in contract.required_gates:
        item = gate_evidence.get(gate_id)
        if not isinstance(item, Mapping):
            missing.append(gate_id)
            continue

        evidence_id = item.get("evidence_id")
        observed_at = _parse_aware_timestamp(item.get("observed_at"))
        valid_binding = (
            item.get("family_id") == contract.family_id
            and item.get("family_version") == contract.family_version
            and item.get("contract_version") == contract.contract_version
            and item.get("gate_id") == gate_id
            and item.get("direction") == direction
            and _is_content_addressed_evidence_ref(evidence_id)
            and observed_at is not None
            and observed_at <= decision_time
        )
        if not valid_binding:
            invalid.append(gate_id)
            continue
        if item.get("status") != "PASS":
            failed.append(gate_id)
            continue
        evidence_ids.append(evidence_id.strip())

    # Unknown gates are rejected: evidence from another family cannot be
    # silently counted as satisfying this family's required contract.
    for gate_id in gate_evidence:
        if gate_id not in required:
            invalid.append(str(gate_id))

    status = "CONTRACT_EVIDENCE_COMPLETE_NOT_AUTHORIZED" if not (missing or failed or invalid) else "BLOCKED"
    return FamilyGateAssessment(
        family_id=contract.family_id,
        family_version=contract.family_version,
        contract_version=contract.contract_version,
        direction=direction,
        status=status,
        missing_gates=tuple(missing),
        failed_gates=tuple(failed),
        invalid_gates=tuple(invalid),
        evidence_ids=tuple(evidence_ids),
    )
