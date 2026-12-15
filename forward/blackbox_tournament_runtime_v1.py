"""Continuous, fail-closed Blackbox evidence collection and hypothesis tournament runtime."""
from __future__ import annotations
import fcntl, hashlib, json, math
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping
from .sealed_jsonl_segments_v1 import read_jsonl_records, logical_sha256, has_sealed_segments
from .blackbox_experience_memory_v1 import (
    canonical_sha256, evaluate_hypothesis_tournament,
    build_hypothesis_transition_event, append_hypothesis_events,
)
from .strategy_family_oos_preregistration_v1 import (
    LEDGER_NAME as OOS_PREREGISTRATION_LEDGER,
    BASELINE_LEDGER_NAME as OOS_BASELINE_LEDGER,
    validate_family_oos_preregistration,
    load_matched_baseline_events,
    verify_family_oos_assignment,
)
from .strategy_v2_run_provenance_v1 import (
    validate_run_manifest,
    source_manifest_sha256,
    verify_run_manifest_sources,
)

AUDIT_SCHEMA = "hes_blackbox_family_evidence_audit_v1"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() and not has_sealed_segments(path):
        return []
    return read_jsonl_records(path)


def _sha(path: Path) -> str | None:
    return logical_sha256(path) if path.exists() or has_sealed_segments(path) else None


def _valid_sha(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value.lower())


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _append_immutable(path: Path, rows: list[dict[str, Any]]) -> dict[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"appended": 0, "exact_replays": 0}
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.seek(0)
        existing = {}
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            old = json.loads(line)
            if old.get("schema") != AUDIT_SCHEMA or not old.get("event_id"):
                raise ValueError(f"FAMILY_AUDIT_LEDGER_CORRUPT:{line_no}")
            digest = canonical_sha256(old)
            if old["event_id"] in existing and existing[old["event_id"]] != digest:
                raise ValueError("FAMILY_AUDIT_EVENT_COLLISION")
            existing[old["event_id"]] = digest
        for row in rows:
            digest = canonical_sha256(row)
            prior = existing.get(row["event_id"])
            if prior is not None:
                if prior != digest:
                    raise ValueError("FAMILY_AUDIT_EVENT_CONTENT_CONFLICT")
                counts["exact_replays"] += 1
                continue
            stream.seek(0, 2)
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
            existing[row["event_id"]] = digest
            counts["appended"] += 1
        stream.flush()
    return counts


def collect_family_evidence_audit(data_root: str | Path) -> dict[str, Any]:
    """Continuously snapshot family journals; only fully verified independent outcomes qualify."""
    root = Path(data_root).resolve()
    base = root / "data" / "forward"
    report_path = base / "strategy_family_results_report_v1.json"
    if not report_path.exists():
        return {"status": "BLOCKED_MISSING_FAMILY_REPORT", "families": {}, "eligible_outcomes": 0,
                "blockers": ["CANONICAL_FAMILY_REPORT_MISSING"]}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("schema") != "hes_strategy_family_results_report_v1":
        raise ValueError("CANONICAL_FAMILY_REPORT_SCHEMA_MISMATCH")
    report_sha = _sha(report_path)
    preregistration_path = base / OOS_PREREGISTRATION_LEDGER
    preregistration_ledger_sha = _sha(preregistration_path)
    preregistrations: dict[str, dict[str, Any]] = {}
    baseline_ledger_path = base / OOS_BASELINE_LEDGER
    baseline_ledger_sha = _sha(baseline_ledger_path)
    baseline_events = load_matched_baseline_events(baseline_ledger_path)
    run_manifest_path = base / "strategy_policy_v2_run_manifests_v2.jsonl"
    run_manifest_rows = _read_jsonl(run_manifest_path)
    run_manifests: dict[str, dict[str, Any]] = {}
    for line_no, manifest in enumerate(run_manifest_rows, 1):
        if not validate_run_manifest(manifest):
            raise ValueError(f"STRATEGY_V2_RUN_MANIFEST_LEDGER_INVALID:{line_no}")
        run_id = manifest["run_id"]
        prior = run_manifests.get(run_id)
        if prior is not None and prior.get("run_manifest_sha256") != manifest.get("run_manifest_sha256"):
            raise ValueError("STRATEGY_V2_RUN_MANIFEST_RUN_ID_COLLISION")
        run_manifests[run_id] = manifest
    for line_no, event in enumerate(_read_jsonl(preregistration_path), 1):
        if not validate_family_oos_preregistration(event):
            raise ValueError(f"OOS_PREREGISTRATION_LEDGER_INVALID:{line_no}")
        preregistration_id = event["preregistration_id"]
        prior = preregistrations.get(preregistration_id)
        if prior is not None and prior.get("preregistration_sha256") != event.get("preregistration_sha256"):
            raise ValueError("OOS_PREREGISTRATION_ID_COLLISION")
        preregistrations[preregistration_id] = event
    attribution_manifest_ok = (
        report.get("attribution_schema_version") == "hes-family-attribution-manifest-v2"
    )
    snapshots = []
    families = {}
    all_blockers = []
    total_eligible = 0
    for family_id, family in sorted(report.get("families", {}).items()):
        filename = family.get("journal_file")
        if not filename or Path(filename).name != filename:
            raise ValueError("FAMILY_JOURNAL_PATH_INVALID")
        journal = base / filename
        journal_sha = _sha(journal)
        sha_ok = bool(journal_sha and journal_sha == family.get("journal_sha256"))
        blockers = []
        if not sha_ok:
            blockers.append("FAMILY_JOURNAL_HASH_MISMATCH")
        rows = _read_jsonl(journal) if sha_ok else []
        journal_candidate_rows = [r for r in rows if r.get("event_type") == "PAPER_CANDIDATE"]
        journal_shadow_candidate_rows = [r for r in rows if r.get("event_type") == "SHADOW_CANDIDATE"]
        journal_outcome_rows = [r for r in rows if r.get("event_type") == "PAPER_OUTCOME"]
        journal_shadow_outcome_rows = [r for r in rows if r.get("event_type") == "SHADOW_OUTCOME"]
        report_count_blockers = []
        if not attribution_manifest_ok:
            report_count_blockers.append("FAMILY_ATTRIBUTION_MANIFEST_MISSING")
        raw_candidate_ids = family.get("attributed_candidate_event_ids")
        raw_outcome_ids = family.get("attributed_outcome_event_ids")
        raw_shadow_candidate_ids = family.get("attributed_shadow_candidate_event_ids", [])
        raw_shadow_outcome_ids = family.get("attributed_shadow_outcome_event_ids", [])
        manifests = (raw_candidate_ids, raw_outcome_ids, raw_shadow_candidate_ids, raw_shadow_outcome_ids)
        if (
            any(not isinstance(items, list) for items in manifests)
            or any(
                not isinstance(item, str) or not item
                for items in manifests if isinstance(items, list) for item in items
            )
            or any(len(set(items)) != len(items) for items in manifests if isinstance(items, list))
        ):
            report_count_blockers.append("FAMILY_ATTRIBUTION_EVENT_ID_MANIFEST_INVALID")
            attributed_candidate_ids = set()
            attributed_outcome_ids = set()
            attributed_shadow_candidate_ids = set()
            attributed_shadow_outcome_ids = set()
        else:
            attributed_candidate_ids = set(raw_candidate_ids)
            attributed_outcome_ids = set(raw_outcome_ids)
            attributed_shadow_candidate_ids = set(raw_shadow_candidate_ids)
            attributed_shadow_outcome_ids = set(raw_shadow_outcome_ids)
        candidate_rows = [
            row for row in journal_candidate_rows
            if row.get("event_id") in attributed_candidate_ids
        ]
        outcomes = [
            row for row in journal_outcome_rows
            if row.get("event_id") in attributed_outcome_ids
        ]
        shadow_candidates = [
            row for row in journal_shadow_candidate_rows
            if row.get("event_id") in attributed_shadow_candidate_ids
        ]
        shadow_outcomes = [
            row for row in journal_shadow_outcome_rows
            if row.get("event_id") in attributed_shadow_outcome_ids
        ]
        candidates = {}
        for candidate_row in candidate_rows:
            for candidate_key in (candidate_row.get("event_id"), candidate_row.get("candidate_event_id"),
                                  candidate_row.get("source_event_id")):
                if candidate_key:
                    key = str(candidate_key)
                    if key in candidates and canonical_sha256(candidates[key]) != canonical_sha256(candidate_row):
                        raise ValueError("FAMILY_CANDIDATE_ID_COLLISION")
                    candidates[key] = candidate_row
        shadow_candidate_index = {}
        for candidate_row in shadow_candidates:
            for candidate_key in (candidate_row.get("event_id"), candidate_row.get("candidate_event_id"),
                                  candidate_row.get("source_event_id")):
                if candidate_key:
                    key = str(candidate_key)
                    if key in shadow_candidate_index and canonical_sha256(shadow_candidate_index[key]) != canonical_sha256(candidate_row):
                        raise ValueError("FAMILY_SHADOW_CANDIDATE_ID_COLLISION")
                    shadow_candidate_index[key] = candidate_row
        if len(rows) != int(family.get("journal_event_count", len(rows)) or 0):
            report_count_blockers.append("JOURNAL_EVENT_COUNT_MISMATCH")
        if len(journal_candidate_rows) != int(family.get("journal_candidate_event_count", -1)):
            report_count_blockers.append("JOURNAL_CANDIDATE_EVENT_COUNT_MISMATCH")
        if len(journal_outcome_rows) != int(family.get("journal_outcome_event_count", -1)):
            report_count_blockers.append("JOURNAL_OUTCOME_EVENT_COUNT_MISMATCH")
        if len(journal_shadow_candidate_rows) != int(family.get("journal_shadow_candidate_event_count", 0) or 0):
            report_count_blockers.append("JOURNAL_SHADOW_CANDIDATE_EVENT_COUNT_MISMATCH")
        if len(journal_shadow_outcome_rows) != int(family.get("journal_shadow_outcome_event_count", 0) or 0):
            report_count_blockers.append("JOURNAL_SHADOW_OUTCOME_EVENT_COUNT_MISMATCH")
        if len(candidate_rows) != int(family.get("candidate_count", -1)):
            report_count_blockers.append("ATTRIBUTED_CANDIDATE_COUNT_MISMATCH")
        if len(outcomes) != int(family.get("outcome_count", -1)):
            report_count_blockers.append("ATTRIBUTED_OUTCOME_COUNT_MISMATCH")
        if len(shadow_candidates) != int(family.get("shadow_candidate_count", 0) or 0):
            report_count_blockers.append("ATTRIBUTED_SHADOW_CANDIDATE_COUNT_MISMATCH")
        if len(shadow_outcomes) != int(family.get("shadow_outcome_count", 0) or 0):
            report_count_blockers.append("ATTRIBUTED_SHADOW_OUTCOME_COUNT_MISMATCH")
        if sum(r.get("performance_eligible") is True for r in outcomes) != int(family.get("performance_eligible_resolved", 0) or 0):
            report_count_blockers.append("PERFORMANCE_ELIGIBLE_COUNT_MISMATCH")
        eligible = []
        reason_counts: dict[str, int] = {}
        for outcome in outcomes:
            reasons = []
            if outcome.get("family_id") != family_id:
                reasons.append("FAMILY_ID_MISMATCH")
            candidate_id = str(outcome.get("candidate_event_id") or "")
            candidate = candidates.get(candidate_id)
            if candidate is None:
                reasons.append("CANDIDATE_LINK_MISSING")
            elif candidate.get("preapproval_paper_eligible") is not True:
                reasons.append("CANDIDATE_NOT_PAPER_ELIGIBLE")
            elif candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                reasons.append("CANDIDATE_PAPER_SAFETY_FLAGS_INVALID")
            elif not _valid_sha(candidate.get("source_record_sha256")) or outcome.get("candidate_source_sha256") != candidate.get("source_record_sha256"):
                reasons.append("CANDIDATE_SOURCE_HASH_LINK_INVALID")
            if not _valid_sha(outcome.get("source_record_sha256")):
                reasons.append("OUTCOME_SOURCE_RECORD_HASH_INVALID")
            if outcome.get("family_version") != family.get("family_version"):
                reasons.append("FAMILY_VERSION_MISMATCH")
            if candidate is not None and outcome.get("run_id") != candidate.get("run_id"):
                reasons.append("CANDIDATE_OUTCOME_RUN_MISMATCH")
            if outcome.get("performance_eligible") is not True:
                reasons.append("PERFORMANCE_NOT_GATE_APPROVED")
            if outcome.get("paper_fill_confirmed") is not True:
                reasons.append("PAPER_FILL_NOT_CONFIRMED")
            if outcome.get("costs_verified") is not True:
                reasons.append("EXECUTION_COSTS_UNVERIFIED")
            if outcome.get("cost_model_status") != "VERIFIED":
                reasons.append("COST_MODEL_NOT_VERIFIED")
            if not _valid_sha(outcome.get("fee_schedule_sha256")):
                reasons.append("FEE_SCHEDULE_PROVENANCE_INVALID")
            if not _valid_sha(outcome.get("slippage_evidence_sha256")):
                reasons.append("SLIPPAGE_PROVENANCE_INVALID")
            if not _finite_number(outcome.get("net_R")):
                reasons.append("NET_R_MISSING_OR_INVALID")
            verification_outcome = dict(outcome)
            if candidate is not None and outcome.get("sample_role") == "OOS":
                baseline_event = baseline_events.get(str(outcome.get("candidate_event_id")))
                if isinstance(baseline_event, Mapping):
                    verification_outcome.update({
                        "baseline_match_id": baseline_event.get("baseline_match_id"),
                        "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                        "baseline_net_R": baseline_event.get("baseline_net_R"),
                        "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                        "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                    })
            assignment = (
                verify_family_oos_assignment(verification_outcome, candidate, preregistrations, baseline_events)
                if candidate is not None else
                {"valid": False, "reason": "OOS_CANDIDATE_LINK_MISSING"}
            )
            if not assignment.get("valid"):
                reasons.append(str(assignment.get("reason", "OOS_ASSIGNMENT_INVALID")))
            if outcome.get("sample_role") == "OOS" and not _finite_number(verification_outcome.get("baseline_net_R")):
                reasons.append("MATCHED_BASELINE_NET_R_MISSING")
            if outcome.get("sample_role") == "OOS" and not _valid_sha(verification_outcome.get("baseline_source_sha256")):
                reasons.append("BASELINE_SOURCE_PROVENANCE_INVALID")
            if outcome.get("sample_role") == "OOS" and outcome.get("independent_oos") is not True:
                reasons.append("OOS_NOT_INDEPENDENT")
            if not assignment.get("valid") or assignment.get("chronological_purged") is not True:
                reasons.append("PURGED_CHRONOLOGY_NOT_PROVEN")
            if outcome.get("provenance_complete") is not True:
                reasons.append("PROVENANCE_INCOMPLETE")
            if outcome.get("sample_role") not in ("TRAIN", "OOS"):
                reasons.append("TRAIN_OOS_ROLE_MISSING")
            if outcome.get("preregistered") is not True or outcome.get("hypothesis_status") not in ("PREREGISTERED", "TESTING"):
                reasons.append("HYPOTHESIS_NOT_PREREGISTERED_FOR_TESTING")
            if not _valid_sha(outcome.get("preregistration_sha256")):
                reasons.append("PREREGISTRATION_HASH_INVALID")
            if not _valid_sha(outcome.get("source_manifest_sha256")):
                reasons.append("SOURCE_MANIFEST_HASH_INVALID")
            hashes = outcome.get("source_hashes")
            if not isinstance(hashes, dict) or not hashes or not all(_valid_sha(v) for v in hashes.values()):
                reasons.append("SOURCE_HASH_SET_INVALID")
            if outcome.get("direction") == "SHORT" and outcome.get("short_economics_validated") is not True:
                reasons.append("SHORT_ECONOMICS_NOT_VALIDATED")
            for reason in reasons:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            if not reasons:
                eligible.append(verification_outcome)
        shadow_oos_eligible = []
        shadow_oos_reason_counts: dict[str, int] = {}
        if family_id == "range_mean_reversion":
            for outcome in shadow_outcomes:
                reasons = []
                candidate_id = str(outcome.get("candidate_event_id") or "")
                candidate = shadow_candidate_index.get(candidate_id)
                if candidate is None:
                    reasons.append("SHADOW_CANDIDATE_LINK_MISSING")
                elif candidate.get("preapproval_paper_eligible") is not False:
                    reasons.append("RANGE_SHADOW_CANDIDATE_NOT_RESEARCH_ONLY")
                elif candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                    reasons.append("RANGE_SHADOW_CANDIDATE_AUTHORITY_INVALID")
                elif not _valid_sha(candidate.get("source_record_sha256")) or outcome.get("candidate_source_sha256") != candidate.get("source_record_sha256"):
                    reasons.append("RANGE_SHADOW_CANDIDATE_SOURCE_HASH_INVALID")
                if not _valid_sha(outcome.get("source_record_sha256")):
                    reasons.append("RANGE_SHADOW_OUTCOME_SOURCE_HASH_INVALID")
                if outcome.get("family_id") != family_id or outcome.get("family_version") != family.get("family_version"):
                    reasons.append("RANGE_SHADOW_FAMILY_IDENTITY_MISMATCH")
                if outcome.get("paper_fill_confirmed") is not False or outcome.get("performance_eligible") is not False:
                    reasons.append("RANGE_SHADOW_OUTCOME_MUST_NOT_BE_PAPER_PERFORMANCE")
                if outcome.get("outcome_semantics") != "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL":
                    reasons.append("RANGE_SHADOW_OUTCOME_SEMANTICS_INVALID")
                if outcome.get("execution_enabled") is not False or outcome.get("orders_placed") is not False:
                    reasons.append("RANGE_SHADOW_OUTCOME_AUTHORITY_INVALID")
                if candidate is not None and outcome.get("run_id") != candidate.get("run_id"):
                    reasons.append("RANGE_SHADOW_RUN_ID_MISMATCH")
                if candidate is not None:
                    manifest = run_manifests.get(str(candidate.get("run_id")))
                    release_root = base.parent.parent / "releases" / str(candidate.get("code_release_id"))
                    if (
                        not isinstance(manifest, Mapping)
                        or not validate_run_manifest(manifest)
                        or not _valid_sha(candidate.get("run_manifest_sha256"))
                        or manifest.get("run_manifest_sha256") != candidate.get("run_manifest_sha256")
                        or outcome.get("run_manifest_sha256") != candidate.get("run_manifest_sha256")
                        or manifest.get("code_release_id") != candidate.get("code_release_id")
                        or manifest.get("service_name") != candidate.get("service_name")
                        or manifest.get("policy_version") != candidate.get("policy_version")
                        or source_manifest_sha256(manifest) != candidate.get("source_manifest_sha256")
                        or manifest.get("source_hashes") != candidate.get("source_hashes")
                        or outcome.get("service_name") != candidate.get("service_name")
                        or outcome.get("policy_version") != candidate.get("policy_version")
                        or not verify_run_manifest_sources(manifest, release_root)
                    ):
                        reasons.append("RANGE_SHADOW_RUN_MANIFEST_IDENTITY_INVALID")
                candidate_hashes = candidate.get("source_hashes") if candidate is not None else None
                if not isinstance(candidate_hashes, dict) or not candidate_hashes or not all(_valid_sha(v) for v in candidate_hashes.values()):
                    reasons.append("RANGE_SHADOW_CANDIDATE_SOURCE_HASH_SET_INVALID")
                verification_outcome = dict(outcome)
                if candidate is not None:
                    baseline_event = baseline_events.get(str(outcome.get("candidate_event_id")))
                    if isinstance(baseline_event, Mapping):
                        verification_outcome.update({
                            "baseline_match_id": baseline_event.get("baseline_match_id"),
                            "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                            "baseline_net_R": baseline_event.get("baseline_net_R"),
                            "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                            "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                        })
                assignment = (
                    verify_family_oos_assignment(verification_outcome, candidate, preregistrations, baseline_events)
                    if candidate is not None else
                    {"valid": False, "reason": "OOS_CANDIDATE_LINK_MISSING"}
                )
                if not assignment.get("valid"):
                    reasons.append(str(assignment.get("reason", "RANGE_SHADOW_OOS_ASSIGNMENT_INVALID")))
                if outcome.get("sample_role") != "OOS" or outcome.get("independent_oos") is not True:
                    reasons.append("RANGE_SHADOW_NOT_INDEPENDENT_OOS")
                if outcome.get("preregistered") is not True or outcome.get("hypothesis_status") not in ("PREREGISTERED", "TESTING"):
                    reasons.append("RANGE_SHADOW_HYPOTHESIS_NOT_PREREGISTERED")
                hashes = outcome.get("source_hashes")
                if not isinstance(hashes, dict) or not hashes or not all(_valid_sha(v) for v in hashes.values()):
                    reasons.append("RANGE_SHADOW_SOURCE_HASH_SET_INVALID")
                for reason in reasons:
                    shadow_oos_reason_counts[reason] = shadow_oos_reason_counts.get(reason, 0) + 1
                if not reasons:
                    shadow_oos_eligible.append(outcome)
        total_eligible += len(eligible)
        family_blockers = list(report_count_blockers)
        family_protocols = [
            event for event in preregistrations.values()
            if event.get("family_id") == family_id
            and event.get("family_version") == family.get("family_version")
        ]
        if not family_protocols:
            family_blockers.append("FAMILY_OOS_PREREGISTRATION_MISSING")
        if not sha_ok:
            family_blockers.append("FAMILY_JOURNAL_HASH_MISMATCH")
        if len(eligible) < 200:
            family_blockers.append("INSUFFICIENT_VERIFIED_TRAIN_AND_OOS_OUTCOMES")
        if not any(r.get("sample_role") == "TRAIN" for r in eligible):
            family_blockers.append("NO_VERIFIED_TRAIN_OUTCOMES")
        verified_oos_count = sum(r.get("sample_role") == "OOS" for r in eligible)
        if verified_oos_count < 100:
            family_blockers.append("INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES")
        if not any(r.get("sample_role") == "OOS" for r in eligible):
            family_blockers.append("NO_VERIFIED_INDEPENDENT_OOS_OUTCOMES")
        blockers.extend(family_blockers)
        snapshot = {
            "schema": AUDIT_SCHEMA,
            "event_type": "FAMILY_EVIDENCE_SNAPSHOT",
            "event_id": "HES-FAM-AUDIT-" + canonical_sha256({
                "family_id": family_id, "family_version": family.get("family_version"),
                "report_sha256": report_sha, "journal_sha256": journal_sha,
                "preregistration_ledger_sha256": preregistration_ledger_sha,
                "baseline_ledger_sha256": baseline_ledger_sha,
            })[:24],
            "family_id": family_id, "family_version": family.get("family_version"),
            "report_sha256": report_sha, "journal_sha256": journal_sha,
            "preregistration_ledger_sha256": preregistration_ledger_sha,
            "preregistration_count": len(family_protocols),
            "preregistration_ids": sorted(x["preregistration_id"] for x in family_protocols),
            "baseline_ledger_sha256": baseline_ledger_sha,
            "baseline_ledger_event_count": len(baseline_events),
            "shadow_oos_status": ("OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE" if family_id == "range_mean_reversion" else "NOT_APPLICABLE"),
            "validated_shadow_oos_observation_count": len(shadow_oos_eligible),
            "validated_shadow_oos_observation_ids": sorted(str(r.get("event_id")) for r in shadow_oos_eligible if r.get("event_id")),
            "shadow_oos_rejection_reason_counts": shadow_oos_reason_counts,
            "journal_sha256_verified": sha_ok, "candidate_count": len(candidate_rows),
            "outcome_count": len(outcomes),
            "shadow_candidate_count": len(shadow_candidates),
            "shadow_outcome_count": len(shadow_outcomes),
            "excluded_legacy_candidate_event_count": len(journal_candidate_rows) - len(candidate_rows),
            "excluded_legacy_outcome_event_count": len(journal_outcome_rows) - len(outcomes),
            "excluded_legacy_shadow_candidate_event_count": len(journal_shadow_candidate_rows) - len(shadow_candidates),
            "excluded_legacy_shadow_outcome_event_count": len(journal_shadow_outcome_rows) - len(shadow_outcomes),
            "verified_eligible_outcome_count": len(eligible),
            "verified_train_count": sum(r.get("sample_role") == "TRAIN" for r in eligible),
            "verified_oos_count": sum(r.get("sample_role") == "OOS" for r in eligible),
            "verified_eligible_outcome_ids": sorted(str(r.get("event_id")) for r in eligible if r.get("event_id")),
            "rejection_reason_counts": reason_counts, "blockers": family_blockers,
            "execution_enabled": False, "orders_placed": False,
            "policy_mutation_enabled": False,
        }
        snapshots.append(snapshot)
        families[family_id] = snapshot
        all_blockers.extend(f"{family_id}:{x}" for x in blockers)
    append_result = _append_immutable(base / "blackbox_family_evidence_audit_v1.jsonl", snapshots)
    return {
        "status": "VERIFIED_FAMILY_EVIDENCE_COLLECTING" if total_eligible else "WAITING_FOR_VERIFIED_FAMILY_EVIDENCE",
        "families": families, "family_count": len(families), "eligible_outcomes": total_eligible,
        "append_result": append_result, "blockers": all_blockers,
        "source_report_sha256": report_sha,
        "execution_enabled": False, "orders_placed": False, "policy_mutation_enabled": False,
    }


def _aggregate_hypothesis_evidence(
    data_root: Path, *, verified_outcome_keys: set[tuple[str, str]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    base = data_root / "data" / "forward"
    baseline_events = load_matched_baseline_events(base / OOS_BASELINE_LEDGER)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    counts = {"outcomes_seen": 0, "outcomes_qualified": 0, "outcomes_rejected": 0}
    family_paths = set(base.glob("strategy_family_*_results_v1.jsonl"))
    family_paths.update(Path(str(item)[:-len(".segments")]) for item in base.glob("strategy_family_*_results_v1.jsonl.segments"))
    for path in sorted(family_paths):
        for source_row in _read_jsonl(path):
            if source_row.get("event_type") != "PAPER_OUTCOME":
                continue
            row = dict(source_row)
            if row.get("sample_role") == "OOS":
                baseline_event = baseline_events.get(str(row.get("candidate_event_id")))
                if isinstance(baseline_event, Mapping):
                    row.update({
                        "baseline_match_id": baseline_event.get("baseline_match_id"),
                        "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                        "baseline_net_R": baseline_event.get("baseline_net_R"),
                        "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                        "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                    })
            counts["outcomes_seen"] += 1
            # The family audit is the single source of truth for candidate linkage,
            # journal hashes, fee/slippage evidence, run/version provenance and OOS gates.
            # Never let the tournament use a weaker parallel eligibility check.
            evidence_key = (str(row.get("family_id") or ""), str(row.get("event_id") or ""))
            if evidence_key not in verified_outcome_keys:
                counts["outcomes_rejected"] += 1
                continue
            required_true = ("performance_eligible", "costs_verified",
                             "chronological_purged", "provenance_complete", "preregistered")
            ok = all(row.get(k) is True for k in required_true)
            ok = ok and row.get("hypothesis_status") in ("PREREGISTERED", "TESTING")
            ok = ok and row.get("sample_role") in ("TRAIN", "OOS")
            if row.get("sample_role") == "OOS":
                ok = ok and row.get("independent_oos") is True
            ok = ok and _valid_sha(row.get("preregistration_sha256")) and _valid_sha(row.get("source_manifest_sha256"))
            ok = ok and _finite_number(row.get("net_R"))
            if row.get("sample_role") == "OOS":
                ok = ok and _finite_number(row.get("baseline_net_R"))
                ok = ok and _valid_sha(row.get("baseline_source_sha256"))
            ok = ok and isinstance(row.get("hypothesis_id"), str) and bool(row.get("hypothesis_id"))
            if row.get("direction") == "SHORT":
                ok = ok and row.get("short_economics_validated") is True
            if not ok:
                counts["outcomes_rejected"] += 1
                continue
            grouped[row["hypothesis_id"]].append(row)
            counts["outcomes_qualified"] += 1
    evidence_rows = []
    for hid, rows in sorted(grouped.items()):
        train = [r for r in rows if r["sample_role"] == "TRAIN"]
        oos = [r for r in rows if r["sample_role"] == "OOS"]
        if not train or not oos:
            continue
        directions = {r.get("direction") for r in rows}
        if any(r.get("regime") not in ("BULLISH", "BEARISH", "RANGE") for r in oos):
            continue
        if len({r.get("event_id") for r in rows}) != len(rows):
            continue
        families = {r.get("multiple_testing_family") for r in rows}
        prereg_hashes = {r.get("preregistration_sha256") for r in rows}
        manifest_hashes = {r.get("source_manifest_sha256") for r in rows}
        if len(directions) != 1 or len(families) != 1 or len(prereg_hashes) != 1 or len(manifest_hashes) != 1:
            continue
        train_values = [float(r["net_R"]) for r in train]
        oos_values = [float(r["net_R"]) for r in oos]
        baseline_values = [float(r["baseline_net_R"]) for r in oos]
        evidence_rows.append({
            "hypothesis_id": hid, "direction": next(iter(directions)),
            "train_n": len(train), "train_wins": sum(v > 0 for v in train_values),
            "oos_n": len(oos), "oos_wins": sum(v > 0 for v in oos_values),
            "train_mean_net_r": sum(train_values) / len(train_values),
            "oos_mean_net_r": sum(oos_values) / len(oos_values),
            "baseline_oos_mean_net_r": sum(baseline_values) / len(baseline_values),
            "train_net_r_values": train_values, "oos_net_r_values": oos_values,
            "baseline_oos_net_r_values": baseline_values,
            "oos_regime_count": len({str(r.get("regime")) for r in oos}),
            "costs_verified": all(r.get("costs_verified") is True for r in rows),
            "independent_oos": all(r.get("independent_oos") is True for r in oos),
            "chronological_purged": all(r.get("chronological_purged") is True for r in oos),
            "unmatched": sum(int(r.get("unmatched", 0) or 0) for r in rows),
            "unscorable": sum(int(r.get("unscorable", 0) or 0) for r in rows),
            "provenance_complete": all(r.get("provenance_complete") is True for r in rows),
            "preregistered": all(r.get("preregistered") is True for r in rows),
            "hypothesis_status": "TESTING",
            "preregistration_sha256": next(iter(prereg_hashes)),
            "source_manifest_sha256": next(iter(manifest_hashes)),
            "multiple_testing_family": next(iter(families)),
            "short_economics_validated": all(r.get("short_economics_validated") is True for r in rows),
            "source_event_hashes": sorted(canonical_sha256(r) for r in rows),
        })
    return evidence_rows, counts


def _latest_hypothesis_states(path: Path) -> dict[str, dict[str, Any]]:
    latest = {}
    for row in _read_jsonl(path):
        hid = row.get("hypothesis_id")
        if not hid:
            continue
        if row.get("event_type") == "DISCOVERY":
            latest[hid] = {
                "status": "DISCOVERED",
                "evidence_sha256": None,
                "preregistration_sha256": None,
                "source_manifest_sha256": None,
            }
        elif row.get("event_type") == "STATUS_TRANSITION":
            latest[hid] = {
                "status": row.get("status"),
                "evidence_sha256": row.get("evidence_sha256"),
                "preregistration_sha256": row.get("preregistration_sha256"),
                "source_manifest_sha256": row.get("source_manifest_sha256"),
            }
    return latest


def run_competition_cycle(data_root: str | Path) -> dict[str, Any]:
    """Run evidence audit and paired OOS tournament; never synthesizes or relaxes evidence."""
    root = Path(data_root).resolve()
    base = root / "data" / "forward"
    family_audit = collect_family_evidence_audit(root)
    verified_outcome_keys = {
        (family_id, event_id)
        for family_id, family in family_audit.get("families", {}).items()
        for event_id in family.get("verified_eligible_outcome_ids", [])
    }
    evidence_rows, evidence_counts = _aggregate_hypothesis_evidence(
        root, verified_outcome_keys=verified_outcome_keys
    )
    hypothesis_ledger = base / "blackbox_hypothesis_events_v1.jsonl"
    states = _latest_hypothesis_states(hypothesis_ledger)
    eligible_rows = []
    manifest_mismatch_rows = 0
    for row in evidence_rows:
        state = states.get(row["hypothesis_id"], {})
        if state.get("status") not in ("PREREGISTERED", "TESTING", "INCONCLUSIVE"):
            continue
        if (
            row.get("preregistration_sha256") != state.get("preregistration_sha256")
            or row.get("source_manifest_sha256") != state.get("source_manifest_sha256")
        ):
            manifest_mismatch_rows += 1
            continue
        eligible_rows.append(row)

    transitions = []
    for row in eligible_rows:
        state = states[row["hypothesis_id"]]
        if state["status"] == "PREREGISTERED":
            transitions.append(build_hypothesis_transition_event(
                hypothesis_id=row["hypothesis_id"],
                previous_status="PREREGISTERED",
                next_status="TESTING",
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="First verified TRAIN/OOS evidence rows match the pinned preregistration and source manifest.",
            ))
        elif state["status"] == "INCONCLUSIVE" and state.get("evidence_sha256") != canonical_sha256(row):
            transitions.append(build_hypothesis_transition_event(
                hypothesis_id=row["hypothesis_id"],
                previous_status="INCONCLUSIVE",
                next_status="TESTING",
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="New independently verified evidence snapshot under the unchanged preregistration; reopen testing.",
            ))
    if transitions:
        append_hypothesis_events(hypothesis_ledger, transitions)
        states = _latest_hypothesis_states(hypothesis_ledger)

    testing = [
        row for row in eligible_rows
        if states.get(row["hypothesis_id"], {}).get("status") == "TESTING"
        and row.get("preregistration_sha256") == states[row["hypothesis_id"]].get("preregistration_sha256")
        and row.get("source_manifest_sha256") == states[row["hypothesis_id"]].get("source_manifest_sha256")
    ]
    results = evaluate_hypothesis_tournament(testing) if testing else {
        "results": [],
        "safety": {"execution_enabled": False, "orders_placed": False, "policy_mutation_enabled": False},
    }
    final_events = []
    for result in results.get("results", []):
        if result["status"] in ("ACCEPTED", "REJECTED", "INCONCLUSIVE"):
            state = states[result["hypothesis_id"]]
            final_events.append(build_hypothesis_transition_event(
                hypothesis_id=result["hypothesis_id"],
                previous_status="TESTING",
                next_status=result["status"],
                evidence_sha256=result["evidence_sha256"],
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="Automated paired exact OOS net-R sign test with Holm correction; see immutable tournament report.",
            ))
    if final_events:
        append_hypothesis_events(hypothesis_ledger, final_events)
    status = "TOURNAMENT_EVALUATED" if testing else "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    report = {
        "schema": "hes_blackbox_continuous_tournament_v1",
        "status": status, "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "family_evidence_audit": family_audit, "evidence_collection": evidence_counts,
        "hypotheses_with_eligible_evidence": len(evidence_rows),
        "hypothesis_state_gate": {
            "registered_hash_matched_rows": len(eligible_rows),
            "manifest_mismatch_rows": manifest_mismatch_rows,
            "transitions_to_testing": sum(1 for event in transitions if event.get("previous_status") == "PREREGISTERED"),
        },
        "hypotheses_tested": len(results.get("results", [])),
        "tournament": results,
        "safety": {"execution_enabled": False, "orders_placed": False,
                   "policy_mutation_enabled": False, "production_approved": False,
                   "risk_gate_bypass": False},
    }
    out = base / "blackbox_continuous_tournament_v1_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report