"""Mother-owned final arbitration over the complete family-result roster.

This layer consumes existing family outputs and Mother specialist gate evidence.
It does not evaluate markets, alter family thresholds, or authorize execution.
"""
from __future__ import annotations

from typing import Any, Mapping

from .mother_family_arbitration_input_v1 import (
    build_mother_arbitration_input,
    validate_mother_arbitration_decision,
    validate_mother_arbitration_input,
)

VERSION = "hes-mother-family-arbitration-decision-v1.0.0"


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def arbitrate_mother_family_results_v1(
    batch: Mapping[str, Any],
    *,
    news_context: Mapping[str, Any] | None,
    confirmation: Mapping[str, Any] | None,
    risk: Mapping[str, Any] | None,
    precision: Mapping[str, Any] | None,
    paper_execution_gate: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a validated Mother decision while preserving every family result.

    A family result is selectable only when it is a CANDIDATE, explicitly
    authorized for candidate generation, and not marked research_only.
    Mother-level News, Confirmation, Risk, and 1m precision gates are mandatory.
    """
    packet = build_mother_arbitration_input(batch)
    valid, reason = validate_mother_arbitration_input(packet)
    if not valid:
        raise ValueError("MOTHER_ARBITRATION_INPUT_INVALID:" + str(reason))

    news = _mapping(news_context)
    confirm = _mapping(confirmation)
    risk_data = _mapping(risk)
    precision_data = _mapping(precision)
    paper_gate_data = _mapping(paper_execution_gate)

    news_status = news.get("status") if news.get("status") == "READY" else "BLOCKED"
    news_vetoes = news.get("veto_flags", [])
    if not isinstance(news_vetoes, (list, tuple)):
        news_vetoes = ["NEWS_VETO_FLAGS_INVALID"]
    news_vetoes = sorted({item for item in news_vetoes if isinstance(item, str) and item})
    if news_status != "READY" and not news_vetoes:
        news_vetoes = ["NEWS_CONTEXT_NOT_READY"]

    confirmation_state = confirm.get("upstream_state")
    if confirmation_state not in ("CONFIRMED_LONG", "CONFIRMED_SHORT"):
        confirmation_state = "UNCONFIRMED"
    risk_state = risk_data.get("upstream_state")
    if risk_state != "RISK_APPROVED":
        risk_state = "RISK_REJECTED"
    precision_status = "READY" if precision_data.get("status") == "READY" else "BLOCKED"

    gates = {
        "news": {"status": news_status, "veto_flags": news_vetoes,
                 "context_sha256": news.get("context_sha256")},
        "confirmation": {"status": confirmation_state,
                         "reason_codes": list(confirm.get("reason_codes", []))
                         if isinstance(confirm.get("reason_codes", []), (list, tuple)) else ["CONFIRMATION_EVIDENCE_INVALID"],
                         "candidate_result_sha256": confirm.get("candidate_result_sha256"),
                         "input_manifest_sha256": confirm.get("input_manifest_sha256")},
        "risk": {"status": risk_state,
                 "reason_codes": list(risk_data.get("reason_codes", []))
                 if isinstance(risk_data.get("reason_codes", []), (list, tuple)) else ["RISK_EVIDENCE_INVALID"],
                 "candidate_result_sha256": risk_data.get("candidate_result_sha256"),
                 "input_manifest_sha256": risk_data.get("input_manifest_sha256")},
        "precision": {"status": precision_status,
                      "reason": precision_data.get("reason")},
        "paper_execution": {
            "ready": (
                paper_gate_data.get("ready") is True
                and paper_gate_data.get("status") == "READY"
                and paper_gate_data.get("execution_enabled") is False
                and paper_gate_data.get("orders_placed") is False
            ),
            "status": paper_gate_data.get("status", "BLOCKED"),
            "execution_enabled": paper_gate_data.get("execution_enabled"),
            "orders_placed": paper_gate_data.get("orders_placed"),
            "reason_codes": list(paper_gate_data.get("reason_codes", []))
            if isinstance(paper_gate_data.get("reason_codes", []), (list, tuple)) else ["PAPER_GATE_EVIDENCE_INVALID"],
        },
    }

    authorized = [
        item for item in packet["family_results"]
        if item.get("state") == "CANDIDATE"
        and item.get("evidence", {}).get("candidate_generation_authorized") is True
        and item.get("evidence", {}).get("research_only") is not True
    ]
    consumed = [item["result_sha256"] for item in packet["family_results"]]
    selected = None
    reasons: list[str] = []

    if len(authorized) == 0:
        decision_class = "NO_TRADE"
        if packet["candidate_result_sha256s"]:
            reasons.append("NO_FAMILY_CANDIDATE_HAS_MOTHER_PAPER_AUTHORITY")
        else:
            reasons.append("NO_FAMILY_CANDIDATE_EMITTED")
    elif len(authorized) > 1:
        decision_class = "REVIEW_REQUIRED"
        reasons.append("MULTIPLE_AUTHORIZED_FAMILY_CANDIDATES_REQUIRE_REVIEW")
    else:
        candidate = authorized[0]
        selected = candidate["result_sha256"]
        direction = candidate["direction"]
        gate_failures = []
        if news_status != "READY" or news_vetoes:
            gate_failures.append("MOTHER_NEWS_VETO")
        if confirmation_state != f"CONFIRMED_{direction}":
            gate_failures.append("MOTHER_CONFIRMATION_VETO")
        if (confirm.get("candidate_result_sha256") != candidate["result_sha256"]
                or confirm.get("input_manifest_sha256") != packet["input_manifest_sha256"]):
            gate_failures.append("MOTHER_CONFIRMATION_EVIDENCE_NOT_CANDIDATE_BOUND")
        if risk_state != "RISK_APPROVED":
            gate_failures.append("MOTHER_RISK_VETO")
        if (risk_data.get("candidate_result_sha256") != candidate["result_sha256"]
                or risk_data.get("input_manifest_sha256") != packet["input_manifest_sha256"]):
            gate_failures.append("MOTHER_RISK_EVIDENCE_NOT_CANDIDATE_BOUND")
        if precision_status != "READY":
            gate_failures.append("MOTHER_PRECISION_GATE_NOT_READY")
        if not (
            paper_gate_data.get("ready") is True
            and paper_gate_data.get("status") == "READY"
            and paper_gate_data.get("execution_enabled") is False
            and paper_gate_data.get("orders_placed") is False
        ):
            gate_failures.append("MOTHER_PAPER_EXECUTION_GATE_BLOCKED")
        if gate_failures:
            decision_class = "BLOCKED"
            reasons.extend(gate_failures)
            selected = None
        else:
            decision_class = "PAPER_CANDIDATE"
            reasons.append("UNIQUE_AUTHORIZED_CANDIDATE_PASSED_ALL_MOTHER_GATES")

    decision = {
        "schema": "hes_mother_family_arbitration_decision_v1",
        "decision_version": VERSION,
        "decision_class": decision_class,
        "reason_codes": reasons,
        "consumed_family_result_sha256s": consumed,
        "selected_family_result_sha256": selected,
        "gate_evidence": gates,
        "mother_decision_authority": True,
        "confirmation_approval": decision_class == "PAPER_CANDIDATE",
        "risk_approval": decision_class == "PAPER_CANDIDATE",
        "execution_enabled": False,
        "orders_placed": False,
        "risk_gate_bypass": False,
        "capital_mutated": False,
    }
    valid, reason = validate_mother_arbitration_decision(packet, decision)
    if not valid:
        raise ValueError("MOTHER_ARBITRATION_DECISION_REJECTED:" + str(reason))
    return {
        "schema": "hes_mother_family_arbitration_result_v1",
        "version": VERSION,
        "arbitration_input": packet,
        "decision": decision,
        "validation": {"status": "VALID", "reason": None},
        "execution_enabled": False,
        "orders_placed": False,
    }
