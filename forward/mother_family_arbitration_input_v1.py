"""Complete, immutable input contract for Mother family arbitration.

This module transports every family Candidate and NO_TRADE result to Mother.
It deliberately does not choose, approve, confirm, size, journal, or execute.
Mother remains the sole decision authority; downstream decisions must account
for the complete result roster and pass all central gates.
"""
from __future__ import annotations

from hashlib import sha256
import json
from typing import Any, Mapping

from .mother_family_result_contract_v1 import validate_family_result

SCHEMA = "hes_mother_arbitration_input_v1"
VERSION = "hes-mother-arbitration-input-v1.0.0"
DECISION_CLASSES = frozenset({"NO_TRADE", "BLOCKED", "REVIEW_REQUIRED", "PAPER_CANDIDATE"})
_GATE_NAMES = ("news", "confirmation", "risk", "precision", "paper_execution")
_FALSE_AUTHORITY = ("execution_enabled", "orders_placed", "risk_gate_bypass")


def canonical_sha256(value: Mapping[str, Any]) -> str:
    try:
        raw = json.dumps(
            dict(value), sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("ARBITRATION_INPUT_NOT_CANONICAL_JSON") from exc
    return sha256(raw).hexdigest()


def build_mother_arbitration_input(batch: Mapping[str, Any]) -> dict[str, Any]:
    """Bind the entire family-result roster into one deterministic Mother input."""
    if not isinstance(batch, Mapping) or batch.get("schema") != "hes_mother_family_evaluation_batch_v1":
        raise ValueError("FAMILY_EVALUATION_BATCH_SCHEMA_REQUIRED")
    results = batch.get("family_results")
    if not isinstance(results, list) or not results:
        raise ValueError("FAMILY_RESULTS_NONEMPTY_LIST_REQUIRED")

    identity = tuple(batch.get(key) for key in ("source", "symbol", "timeframe", "observed_at", "input_manifest_sha256"))
    if any(not isinstance(value, str) or not value.strip() for value in identity):
        raise ValueError("FAMILY_BATCH_IDENTITY_INCOMPLETE")
    source, symbol, timeframe, observed_at, manifest = identity
    if len(manifest) != 64 or any(c not in "0123456789abcdef" for c in manifest):
        raise ValueError("FAMILY_BATCH_MANIFEST_INVALID")

    seen_variants: set[tuple[str, str, str]] = set()
    normalized: list[dict[str, Any]] = []
    for index, result in enumerate(results):
        valid, reason = validate_family_result(result)
        if not valid:
            raise ValueError(f"FAMILY_RESULT_INVALID:{index}:{reason}")
        if (
            result.get("source"), result.get("symbol"), result.get("timeframe"),
            result.get("observed_at"), result.get("input_manifest_sha256"),
        ) != identity:
            raise ValueError(f"FAMILY_RESULT_SNAPSHOT_MISMATCH:{index}")
        variant_key = (result["family_id"], result["family_version"], result["variant_id"])
        if variant_key in seen_variants:
            raise ValueError("DUPLICATE_FAMILY_VARIANT_RESULT")
        seen_variants.add(variant_key)
        normalized.append(dict(result))

    if batch.get("family_result_count") != len(normalized):
        raise ValueError("FAMILY_RESULT_COUNT_MISMATCH")
    candidate_ids = [item["result_sha256"] for item in normalized if item["state"] == "CANDIDATE"]
    no_trade_ids = [item["result_sha256"] for item in normalized if item["state"] == "NO_TRADE"]
    base = {
        "schema": SCHEMA,
        "contract_version": VERSION,
        "source": source,
        "symbol": symbol,
        "timeframe": timeframe,
        "observed_at": observed_at,
        "input_manifest_sha256": manifest,
        "family_result_count": len(normalized),
        "candidate_result_sha256s": candidate_ids,
        "no_trade_result_sha256s": no_trade_ids,
        "family_results": normalized,
        "mother_decision_authority": False,
        "confirmation_approval": False,
        "risk_approval": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    return {**base, "arbitration_input_sha256": canonical_sha256(base)}


def validate_mother_arbitration_input(packet: Any) -> tuple[bool, str | None]:
    if not isinstance(packet, dict):
        return False, "ARBITRATION_INPUT_MAPPING_REQUIRED"
    if packet.get("schema") != SCHEMA or packet.get("contract_version") != VERSION:
        return False, "ARBITRATION_INPUT_SCHEMA_INVALID"
    digest = packet.get("arbitration_input_sha256")
    base = {key: value for key, value in packet.items() if key != "arbitration_input_sha256"}
    try:
        if canonical_sha256(base) != digest:
            return False, "ARBITRATION_INPUT_DIGEST_MISMATCH"
        rebuilt = build_mother_arbitration_input({
            "schema": "hes_mother_family_evaluation_batch_v1",
            "source": packet["source"], "symbol": packet["symbol"],
            "timeframe": packet["timeframe"], "observed_at": packet["observed_at"],
            "input_manifest_sha256": packet["input_manifest_sha256"],
            "family_result_count": packet["family_result_count"],
            "family_results": packet["family_results"],
        })
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, "ARBITRATION_INPUT_SEMANTIC_VALIDATION_FAILED"
    if rebuilt != packet:
        return False, "ARBITRATION_INPUT_SEMANTIC_VALIDATION_FAILED"
    for field in ("mother_decision_authority", "confirmation_approval", "risk_approval",
                  "execution_enabled", "orders_placed"):
        if packet.get(field) is not False:
            return False, "ARBITRATION_INPUT_AUTHORITY_BOUNDARY_VIOLATION"
    return True, None


def validate_mother_arbitration_decision(
    packet: Mapping[str, Any], decision: Mapping[str, Any],
) -> tuple[bool, str | None]:
    """Check that Mother output accounts for the full roster and central vetoes.

    This validates a decision produced elsewhere; it never makes the decision.
    """
    valid, reason = validate_mother_arbitration_input(packet)
    if not valid:
        return False, reason
    if not isinstance(decision, Mapping):
        return False, "MOTHER_DECISION_MAPPING_REQUIRED"
    if decision.get("decision_class") not in DECISION_CLASSES:
        return False, "MOTHER_DECISION_CLASS_INVALID"

    expected = [item["result_sha256"] for item in packet["family_results"]]
    consumed = decision.get("consumed_family_result_sha256s")
    if not isinstance(consumed, list) or consumed != expected:
        return False, "MOTHER_DECISION_DROPPED_OR_REORDERED_FAMILY_EVIDENCE"

    selected = decision.get("selected_family_result_sha256")
    decision_class = decision["decision_class"]
    if decision_class == "PAPER_CANDIDATE":
        candidates = set(packet["candidate_result_sha256s"])
        if selected not in candidates:
            return False, "MOTHER_SELECTED_NON_CANDIDATE_RESULT"
        chosen = next(item for item in packet["family_results"] if item["result_sha256"] == selected)
        chosen_evidence = chosen.get("evidence", {})
        if (chosen_evidence.get("candidate_generation_authorized") is not True
                or chosen_evidence.get("research_only") is True):
            return False, "FAMILY_CANDIDATE_NOT_AUTHORIZED_FOR_PAPER_LANE"
        gates = decision.get("gate_evidence")
        if not isinstance(gates, Mapping) or any(not isinstance(gates.get(name), Mapping) for name in _GATE_NAMES):
            return False, "MOTHER_CENTRAL_GATE_EVIDENCE_REQUIRED"
        direction = chosen["direction"]
        if (gates["news"].get("status") != "READY"
                or gates["news"].get("veto_flags") not in (None, [], ())):
            return False, "MOTHER_NEWS_VETO"
        if gates["confirmation"].get("status") != f"CONFIRMED_{direction}":
            return False, "MOTHER_CONFIRMATION_VETO"
        if gates["risk"].get("status") != "RISK_APPROVED":
            return False, "MOTHER_RISK_VETO"
        for gate_name in ("confirmation", "risk"):
            gate = gates[gate_name]
            if gate.get("candidate_result_sha256") != selected:
                return False, "MOTHER_" + gate_name.upper() + "_EVIDENCE_NOT_CANDIDATE_BOUND"
            if gate.get("input_manifest_sha256") != packet.get("input_manifest_sha256"):
                return False, "MOTHER_" + gate_name.upper() + "_EVIDENCE_SNAPSHOT_MISMATCH"
        if gates["precision"].get("status") != "READY":
            return False, "MOTHER_PRECISION_GATE_NOT_READY"
        if not (
            gates["paper_execution"].get("ready") is True
            and gates["paper_execution"].get("status") == "READY"
            and gates["paper_execution"].get("execution_enabled") is False
            and gates["paper_execution"].get("orders_placed") is False
        ):
            return False, "MOTHER_PAPER_EXECUTION_GATE_BLOCKED"
    elif selected is not None:
        return False, "NON_CANDIDATE_DECISION_MUST_NOT_SELECT_FAMILY_RESULT"

    if decision.get("mother_decision_authority") is not True:
        return False, "MOTHER_DECISION_AUTHORITY_REQUIRED"
    if decision.get("confirmation_approval") is not (decision_class == "PAPER_CANDIDATE"):
        return False, "MOTHER_CONFIRMATION_AUTHORITY_INCONSISTENT"
    if decision.get("risk_approval") is not (decision_class == "PAPER_CANDIDATE"):
        return False, "MOTHER_RISK_AUTHORITY_INCONSISTENT"
    if any(decision.get(field) is not False for field in _FALSE_AUTHORITY):
        return False, "MOTHER_EXECUTION_OR_RISK_BYPASS_FORBIDDEN"
    return True, None
