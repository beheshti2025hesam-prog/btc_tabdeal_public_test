"""Deterministic, fail-closed replay of a witnessed Mother decision journal event."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any, Mapping


SCHEMA = "hes_mother_decision_journal_event_v1"
CONTRACT = "hes-mother-authority-contract-v1"


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _unverifiable(reason: str) -> dict[str, Any]:
    return {
        "schema": "hes_mother_decision_replay_v1",
        "status": "UNVERIFIABLE",
        "reason_codes": [reason],
        "execution_enabled": False,
        "orders_placed": False,
    }


def replay_mother_decision_event_v1(
    event: Mapping[str, Any], *, source_artifact_root: Any = None
) -> dict[str, Any]:
    """Recompute the v1 authority adjudication from one immutable journal event.

    This verifies the complete stored evidence envelope and the Mother
    Candidate/Proposal conflict rule. It deliberately does not infer candle
    values or re-run market indicators from hashes alone.
    """
    if not isinstance(event, Mapping):
        return _unverifiable("JOURNAL_EVENT_NOT_A_MAPPING")
    try:
        row = deepcopy(dict(event))
        if row.get("schema") != SCHEMA:
            return _unverifiable("JOURNAL_SCHEMA_UNSUPPORTED")
        event_sha = row.pop("event_sha256", None)
        if not isinstance(event_sha, str) or len(event_sha) != 64 or _sha(row) != event_sha:
            return _unverifiable("JOURNAL_EVENT_HASH_MISMATCH")
        evidence = row.get("gate_evidence")
        if not isinstance(evidence, Mapping):
            return _unverifiable("MOTHER_GATE_EVIDENCE_MISSING")
        evidence_sha = row.get("gate_evidence_sha256")
        if not isinstance(evidence_sha, str) or _sha(evidence) != evidence_sha:
            return _unverifiable("MOTHER_GATE_EVIDENCE_HASH_MISMATCH")
        raw_source_result = None
        raw_source_evidence = evidence.get("raw_source_artifacts")
        if raw_source_evidence is not None:
            if source_artifact_root is None:
                return _unverifiable("MOTHER_RAW_SOURCE_ROOT_REQUIRED")
            from forward.mother_raw_source_capture_v1 import verify_mother_raw_sources_v1
            raw_source_result = verify_mother_raw_sources_v1(
                raw_source_evidence, artifact_root=source_artifact_root,
                observed_at=row.get("observed_at"),
                evaluation_stages=evidence.get("stages"),
                journal_event=row,
            )
            if raw_source_result.get("status") != "VERIFIED":
                return _unverifiable(
                    "MOTHER_RAW_SOURCE_" + str(raw_source_result.get("reason_code", "UNVERIFIABLE"))
                )
            if row.get("source_artifacts_sha256") != _sha(raw_source_evidence):
                return _unverifiable("MOTHER_RAW_SOURCE_ENVELOPE_HASH_MISMATCH")
            if row.get("source_hashes", {}).get("raw_source_artifacts_sha256") != row.get("source_artifacts_sha256"):
                return _unverifiable("MOTHER_RAW_SOURCE_EVENT_HASH_MISMATCH")
        stages = evidence.get("stages")
        if not isinstance(stages, list):
            return _unverifiable("MOTHER_STAGES_MISSING")
        decisions = [stage for stage in stages if isinstance(stage, Mapping) and stage.get("agent") == "decision"]
        if len(decisions) != 1:
            return _unverifiable("MOTHER_DECISION_STAGE_INVALID")
        decision_stage = decisions[0]
        authority = decision_stage.get("mother_authority")
        if not isinstance(authority, Mapping) or authority.get("contract_version") != CONTRACT:
            return _unverifiable("MOTHER_AUTHORITY_CONTRACT_MISSING")
        if authority.get("final_arbiter") != "MOTHER":
            return _unverifiable("MOTHER_FINAL_ARBITER_INVALID")

        lane = evidence.get("strategy_family_paper_lane")
        lane = lane if isinstance(lane, Mapping) else {}
        candidate_raw = lane.get("selected_candidate")
        if candidate_raw is not None and not isinstance(candidate_raw, Mapping):
            return _unverifiable("MOTHER_CANDIDATE_MALFORMED")
        candidate = candidate_raw if isinstance(candidate_raw, Mapping) else {}
        proposal_raw = evidence.get("strategy_proposal")
        if proposal_raw is not None and not isinstance(proposal_raw, Mapping):
            return _unverifiable("MOTHER_PROPOSAL_MALFORMED")
        proposal = proposal_raw if isinstance(proposal_raw, Mapping) else {}
        candidate_direction = candidate.get("direction")
        proposal_direction = proposal.get("direction")
        if candidate_raw is not None and candidate_direction not in ("LONG", "SHORT"):
            return _unverifiable("MOTHER_CANDIDATE_DIRECTION_INVALID")
        if proposal_direction not in (None, "NONE", "LONG", "SHORT"):
            return _unverifiable("MOTHER_PROPOSAL_DIRECTION_INVALID")
        candidate_direction = candidate_direction if candidate_direction in ("LONG", "SHORT") else "NONE"
        proposal_direction = proposal_direction if proposal_direction in ("LONG", "SHORT") else "NONE"
        conflict = candidate_direction in ("LONG", "SHORT") and proposal_direction in ("LONG", "SHORT") and candidate_direction != proposal_direction

        if authority.get("candidate_present") is not (candidate_raw is not None):
            return _unverifiable("MOTHER_CANDIDATE_PRESENCE_MISMATCH")
        if authority.get("candidate_direction") != candidate_direction:
            return _unverifiable("MOTHER_CANDIDATE_DIRECTION_MISMATCH")
        if authority.get("proposal_direction") != proposal_direction:
            return _unverifiable("MOTHER_PROPOSAL_DIRECTION_MISMATCH")
        if authority.get("candidate_proposal_conflict") is not conflict:
            return _unverifiable("MOTHER_CONFLICT_CLASSIFICATION_MISMATCH")
        if authority.get("conflict_policy") != "NO_TRADE_FAIL_CLOSED":
            return _unverifiable("MOTHER_CONFLICT_POLICY_UNSUPPORTED")
        if authority.get("candidate_can_override_proposal") is not False:
            return _unverifiable("MOTHER_CANDIDATE_OVERRIDE_FORBIDDEN")
        if authority.get("candidate_can_bypass_confirmation_or_risk") is not False:
            return _unverifiable("MOTHER_GATE_BYPASS_FORBIDDEN")

        reasons = decision_stage.get("reason_codes")
        reasons = reasons if isinstance(reasons, list) and all(isinstance(x, str) for x in reasons) else None
        if reasons is None:
            return _unverifiable("MOTHER_DECISION_REASONS_INVALID")
        has_conflict_reason = "MOTHER_CANDIDATE_PROPOSAL_CONFLICT" in reasons
        if has_conflict_reason is not conflict:
            return _unverifiable("MOTHER_CONFLICT_REASON_MISMATCH")
        authority_decision = authority.get("final_decision")
        if authority_decision not in ("LONG", "SHORT", "NO_TRADE"):
            return _unverifiable("MOTHER_AUTHORITY_FINAL_DECISION_INVALID")
        if conflict and authority_decision != "NO_TRADE":
            return _unverifiable("MOTHER_CONFLICT_NOT_FAIL_CLOSED")
        if decision_stage.get("decision") != authority_decision:
            return _unverifiable("MOTHER_DECISION_STAGE_OUTPUT_MISMATCH")

        # The Decision specialist records its own gated output. The Mother
        # orchestrator may still veto that direction downstream (for example,
        # a family Risk/Confirmation failure). The journal's top-level decision
        # is the final Mother outcome and may be NO_TRADE, but never a direction
        # that the Decision specialist did not authorize.
        final_decision = row.get("decision")
        if final_decision not in ("LONG", "SHORT", "NO_TRADE"):
            return _unverifiable("MOTHER_JOURNAL_FINAL_DECISION_INVALID")
        if conflict and final_decision != "NO_TRADE":
            return _unverifiable("MOTHER_CONFLICT_NOT_FAIL_CLOSED")
        # A family Candidate can never promote or reverse the legacy Proposal.
        # A directional final result requires agreement at every authority layer.
        if final_decision in ("LONG", "SHORT"):
            if authority_decision != final_decision or proposal_direction != final_decision:
                return _unverifiable("MOTHER_FINAL_DECISION_NOT_PROPOSAL_AUTHORIZED")
            consensus = evidence.get("consensus")
            if (
                not isinstance(consensus, Mapping)
                or consensus.get("decision") != final_decision
                or consensus.get("direction") != final_decision
                or consensus.get("conflict_class") == "DIRECTION_CONFLICT"
            ):
                return _unverifiable("MOTHER_DIRECTIONAL_CONSENSUS_NOT_VERIFIED")
            stage_states = {
                stage.get("agent"): stage.get("state")
                for stage in stages if isinstance(stage, Mapping)
            }
            required_states = {
                "data_quality": "PASS",
                "market_structure": "PASS",
                "signal": "PASS",
                "confirmation": "CONFIRMED",
                "risk": "APPROVED",
                "decision": "DECIDED",
                "evaluation": "OBSERVED",
            }
            if any(stage_states.get(name) != state for name, state in required_states.items()):
                return _unverifiable("MOTHER_DIRECTIONAL_GATE_EVIDENCE_INCOMPLETE")
        expected_final_direction = final_decision if final_decision in ("LONG", "SHORT") else "NONE"
        if row.get("final_direction") != expected_final_direction:
            return _unverifiable("MOTHER_FINAL_DIRECTION_NOT_REPRODUCIBLE")
        journal_reasons = row.get("reason_codes")
        # Rebuild the writer's canonical, first-seen reason union from the
        # complete evidence envelope. Comparing only the conflict flag would
        # allow missing or injected non-conflict reasons to pass replay.
        expected_reasons: list[str] = []
        reason_sources = (
            evidence.get("mother_reason_codes"),
            evidence.get("consensus", {}).get("reason_codes")
            if isinstance(evidence.get("consensus"), Mapping) else [],
            proposal.get("reason_codes"),
            lane.get("reason_codes"),
        )
        for values in reason_sources:
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, str) and value and value not in expected_reasons:
                        expected_reasons.append(value)
        for stage in stages:
            if isinstance(stage, Mapping) and isinstance(stage.get("reason_codes"), list):
                for value in stage["reason_codes"]:
                    if isinstance(value, str) and value and value not in expected_reasons:
                        expected_reasons.append(value)
        journal_reasons = row.get("reason_codes")
        if not isinstance(journal_reasons, list) or journal_reasons != expected_reasons:
            return _unverifiable("MOTHER_JOURNAL_REASON_SET_MISMATCH")
        if row.get("gate_reasons") != expected_reasons:
            return _unverifiable("MOTHER_JOURNAL_GATE_REASONS_MISMATCH")
        if row.get("no_trade_reason") != ("|".join(expected_reasons) if row.get("decision") == "NO_TRADE" else None):
            return _unverifiable("MOTHER_JOURNAL_NO_TRADE_REASON_MISMATCH")
        if row.get("candidate_direction") != candidate_direction:
            return _unverifiable("JOURNAL_CANDIDATE_DIRECTION_MISMATCH")
        if row.get("proposal_direction") != proposal_direction:
            return _unverifiable("JOURNAL_PROPOSAL_DIRECTION_MISMATCH")
        if row.get("execution_enabled") is not False or row.get("orders_placed") is not False:
            return _unverifiable("MOTHER_EXECUTION_BOUNDARY_VIOLATION")
        if not isinstance(row.get("event_id"), str) or not row["event_id"].startswith("hes-mother-"):
            return _unverifiable("MOTHER_EVENT_ID_INVALID")

        return {
            "schema": "hes_mother_decision_replay_v1",
            "status": "VERIFIED",
            "event_id": row["event_id"],
            "decision": final_decision,
            "direction": expected_final_direction,
            "candidate_direction": candidate_direction,
            "proposal_direction": proposal_direction,
            "candidate_proposal_conflict": conflict,
            "reason_codes": sorted(set(reasons)),
            "gate_evidence_sha256": evidence_sha,
            "event_sha256": event_sha,
            "raw_source_status": raw_source_result.get("status") if raw_source_result else "NOT_PRESENT_LEGACY_EVENT",
            "raw_source_artifact_sha256": row.get("source_artifacts_sha256"),
            "evaluation_replay_status": raw_source_result.get("evaluation_replay_status")
            if raw_source_result else "NOT_PRESENT_LEGACY_EVENT",
            "full_mother_replay_status": raw_source_result.get("full_mother_replay_status")
            if raw_source_result else "NOT_PRESENT_LEGACY_EVENT",
            "recomputed_stage_agents": raw_source_result.get("recomputed_stage_agents", [])
            if raw_source_result else [],
            "recomputed_trace_id": raw_source_result.get("recomputed_trace_id")
            if raw_source_result else None,
            "recomputed_audit_sha256": raw_source_result.get("recomputed_audit_sha256")
            if raw_source_result else None,
            "recovery_evidence_status": raw_source_result.get("recovery_evidence_status")
            if raw_source_result else "NOT_PRESENT_LEGACY_EVENT",
            "recovery_dependency_closure_status": raw_source_result.get("recovery_dependency_closure_status")
            if raw_source_result else "NOT_PRESENT_LEGACY_EVENT",
            "recovery_dependency_closure": raw_source_result.get("recovery_dependency_closure")
            if raw_source_result else {"status": "NOT_PRESENT_LEGACY_EVENT"},
            "execution_enabled": False,
            "orders_placed": False,
        }
    except (TypeError, ValueError, KeyError, OverflowError):
        return _unverifiable("MOTHER_REPLAY_INPUT_INVALID")
