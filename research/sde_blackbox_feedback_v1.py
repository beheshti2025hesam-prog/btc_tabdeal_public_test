"""Bidirectional, research-only SDE ↔ Blackbox evidence bridge.

Blackbox discoveries are frozen into the SDE queue with their source hashes.
Completed SDE Journal bundles return to Blackbox only as FAMILY_RESEARCH references.
No function in this module grants strategy, Paper, Live, risk, or execution authority.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from forward.blackbox_experience_memory_v1 import (
    HYPOTHESIS_SCHEMA,
    append_and_seal_experience_events,
    append_hypothesis_events,
    build_experience_event,
    build_hypothesis_event,
    build_hypothesis_transition_event,
)
from forward.sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records
from research.sde_strategy_research_cycle_v1 import (
    SCHEMA as SDE_HYPOTHESIS_SCHEMA,
    HashChainQueue,
    canonical_sha256,
    enqueue_hypothesis,
    freeze_intake,
)

SOURCE_ADAPTERS = {
    "range_feature_snapshots": "blackbox_range_v2",
    "indicator_shadow_journal": "blackbox_indicator_v1",
    "sde_wave02_research_reference": "sde_wave02_v2",
}
SDE_RESEARCH_ORIGIN = "SDE_STRATEGY_RESEARCH_EVOLUTION_V1"


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def _sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _hypothesis_event_digest(event: Mapping[str, Any]) -> str:
    return canonical_sha256({key: value for key, value in event.items() if key != "created_at"})


def _validate_blackbox_discovery(event: Mapping[str, Any]) -> None:
    _require(event.get("schema") == HYPOTHESIS_SCHEMA, "BLACKBOX_DISCOVERY_SCHEMA_INVALID")
    _require(event.get("event_type") == "DISCOVERY", "BLACKBOX_DISCOVERY_EVENT_TYPE_INVALID")
    _require(event.get("status") == "DISCOVERED", "BLACKBOX_DISCOVERY_STATUS_INVALID")
    _require(isinstance(event.get("hypothesis_id"), str) and bool(event["hypothesis_id"].strip()),
             "BLACKBOX_DISCOVERY_ID_INVALID")
    _require(isinstance(event.get("feature_definition"), Mapping) and bool(event["feature_definition"]),
             "BLACKBOX_DISCOVERY_DEFINITION_INVALID")
    hashes = event.get("source_hashes")
    _require(isinstance(hashes, Mapping) and bool(hashes), "BLACKBOX_DISCOVERY_SOURCE_HASHES_MISSING")
    _require(all(_sha256(value) for value in hashes.values()), "BLACKBOX_DISCOVERY_SOURCE_HASH_INVALID")
    expected_event_id = "HES-HYP-" + canonical_sha256({
        "hypothesis_id": event["hypothesis_id"],
        "statement": event.get("statement"),
        "source_hashes": dict(hashes),
        "feature_definition": dict(event["feature_definition"]),
    })[:24]
    _require(event.get("event_id") == expected_event_id, "BLACKBOX_DISCOVERY_EVENT_ID_MISMATCH")
    _require(isinstance(event.get("multiple_testing_family"), str)
             and bool(event["multiple_testing_family"].strip()),
             "BLACKBOX_DISCOVERY_MULTIPLE_TESTING_FAMILY_MISSING")


def _adapter_for_source_hashes(source_hashes: Mapping[str, str]) -> str | None:
    matches = [SOURCE_ADAPTERS[key] for key in SOURCE_ADAPTERS if key in source_hashes]
    if len(matches) != 1:
        return None
    return matches[0]


def _transition_blackbox_hypothesis(
    hypothesis_ledger_path: str | Path,
    hypothesis: Mapping[str, Any],
    *,
    previous_status: str,
    next_status: str,
    rationale: str,
    evidence_sha256: str | None = None,
) -> dict[str, int]:
    _require(hypothesis.get("intake_source") == "BLACKBOX_FEEDBACK",
             "BLACKBOX_TRANSITION_NOT_A_BLACKBOX_HYPOTHESIS")
    _require(hypothesis.get("schema") == SDE_HYPOTHESIS_SCHEMA,
             "BLACKBOX_TRANSITION_SDE_HYPOTHESIS_INVALID")
    source_manifest_sha256 = canonical_sha256(hypothesis["source_hashes"])
    event = build_hypothesis_transition_event(
        hypothesis_id=str(hypothesis["hypothesis_id"]),
        previous_status=previous_status,
        next_status=next_status,
        evidence_sha256=evidence_sha256,
        preregistration_sha256=str(hypothesis["preregistration_sha256"]),
        source_manifest_sha256=source_manifest_sha256,
        rationale=rationale,
    )
    return append_hypothesis_events(hypothesis_ledger_path, [event])


def ingest_blackbox_hypotheses(
    queue: HashChainQueue,
    hypothesis_ledger_path: str | Path,
    *,
    confirm_research_only: bool,
) -> dict[str, Any]:
    """Freeze Blackbox DISCOVERY records into the SDE queue and reconcile status.

    Only allowlisted source classes are mapped. Unsupported or malformed discoveries
    are retained as explicit queue blockers; they are never guessed into an adapter.
    """
    _require(confirm_research_only is True, "SDE_BLACKBOX_CONFIRMATION_REQUIRED")
    ledger = Path(hypothesis_ledger_path)
    _require(not ledger.is_symlink(), "BLACKBOX_HYPOTHESIS_LEDGER_SYMLINK_FORBIDDEN")
    _require(ledger.exists() and ledger.is_file(), "BLACKBOX_HYPOTHESIS_LEDGER_MISSING")
    _require(not has_sealed_segments(ledger), "BLACKBOX_HYPOTHESIS_LEDGER_SEGMENTED_UNSUPPORTED")

    rows = read_jsonl_records(ledger)
    discoveries = [row for row in rows if row.get("event_type") == "DISCOVERY"]
    queued = 0
    exact_replays = 0
    blocked = 0
    transitions = 0

    for event in discoveries:
        try:
            _validate_blackbox_discovery(event)
            adapter_id = _adapter_for_source_hashes(event["source_hashes"])
            if adapter_id is None:
                raise ValueError("BLACKBOX_SOURCE_ADAPTER_UNMAPPED")
            source_hashes = dict(event["source_hashes"])
            source_hashes["blackbox_discovery_event"] = _hypothesis_event_digest(event)
            hypothesis = freeze_intake({
                "hypothesis_id": event["hypothesis_id"],
                "hypothesis_version": "1",
                "intake_source": "BLACKBOX_FEEDBACK",
                "source_system": "BLACKBOX_HYPOTHESIS_LEDGER",
                "adapter_id": adapter_id,
                "definition": dict(event["feature_definition"]),
                "source_hashes": source_hashes,
                "parent_hypothesis_sha256": event["feature_definition"].get("parent_hypothesis_sha256"),
                "multiple_testing_family": event["multiple_testing_family"],
                "created_at_utc": event.get("created_at"),
            })
        except (KeyError, TypeError, ValueError) as exc:
            reason = str(exc).split(":", 1)[0] or "BLACKBOX_DISCOVERY_INVALID"
            source_digest = _hypothesis_event_digest(event)
            prior = any(
                row["event_type"] == "HYPOTHESIS_BLOCKED"
                and row["payload"].get("source_event_sha256") == source_digest
                and row["payload"].get("reason_code") == reason
                for row in queue.read()
            )
            queue.append("HYPOTHESIS_BLOCKED", {
                "hypothesis_id": event.get("hypothesis_id"),
                "source_event_sha256": source_digest,
                "reason_code": reason,
            })
            if not prior:
                blocked += 1
            continue

        prior = any(
            row["event_type"] == "HYPOTHESIS_ENQUEUED"
            and row["payload"].get("hypothesis_sha256") == hypothesis["hypothesis_sha256"]
            for row in queue.read()
        )
        enqueue_hypothesis(queue, hypothesis)
        if prior:
            exact_replays += 1
        else:
            queued += 1

        # If this write fails, the queue event remains durable. A retry finds the
        # exact queue event and retries this transition without duplicating intake.
        transition = _transition_blackbox_hypothesis(
            ledger, hypothesis,
            previous_status="DISCOVERED",
            next_status="PREREGISTERED",
            rationale="SDE immutable queue accepted the content-addressed Blackbox discovery.",
        )
        transitions += transition["appended"]

    return {
        "queued": queued,
        "exact_replays": exact_replays,
        "blocked": blocked,
        "status_transitions_appended": transitions,
        "discovery_events_seen": len(discoveries),
        "research_only": True,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def transition_blackbox_hypothesis_for_replay(
    hypothesis_ledger_path: str | Path,
    hypothesis: Mapping[str, Any],
    *,
    next_status: str,
    evidence_sha256: str | None = None,
    rationale: str,
) -> dict[str, int]:
    """Append an idempotent Blackbox lifecycle transition for SDE replay."""
    if next_status == "TESTING":
        previous_status = "PREREGISTERED"
    elif next_status in {"INCONCLUSIVE", "REJECTED"}:
        previous_status = "TESTING"
        _require(_sha256(evidence_sha256), "BLACKBOX_FINAL_TRANSITION_EVIDENCE_SHA_REQUIRED")
    else:
        raise ValueError("BLACKBOX_SDE_TRANSITION_NOT_ALLOWED")
    return _transition_blackbox_hypothesis(
        hypothesis_ledger_path, hypothesis,
        previous_status=previous_status,
        next_status=next_status,
        rationale=rationale,
        evidence_sha256=evidence_sha256,
    )


def append_sde_research_reference(
    memory_path: str | Path,
    report_path: str | Path,
    report: Mapping[str, Any],
    hypothesis: Mapping[str, Any],
    *,
    repository_root: str | Path,
    confirm_research_only: bool,
    max_hot_bytes: int = 8 * 1024 * 1024,
) -> dict[str, Any]:
    """Append one compact, idempotent FAMILY_RESEARCH pointer to the Blackbox memory."""
    _require(confirm_research_only is True, "SDE_BLACKBOX_CONFIRMATION_REQUIRED")
    _require(hypothesis.get("schema") == SDE_HYPOTHESIS_SCHEMA
             and hypothesis.get("status") == "PREREGISTERED",
             "SDE_BLACKBOX_HYPOTHESIS_NOT_PREREGISTERED")
    _require(report.get("schema") == "hes_sde_journal_replay_bundle_v1",
             "SDE_BLACKBOX_REPORT_SCHEMA_INVALID")
    _require(report.get("evidence_class") == "HISTORICAL_RESEARCH_SIMULATION",
             "SDE_BLACKBOX_REPORT_EVIDENCE_CLASS_INVALID")
    _require(_sha256(report.get("dataset_manifest_sha256")),
             "SDE_BLACKBOX_REPORT_DATASET_MANIFEST_SHA_INVALID")
    _require(report.get("dataset_scope") == "AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
             "SDE_BLACKBOX_REPORT_DATASET_SCOPE_INVALID")
    _require(report.get("sealed_2025_accessed") is False,
             "SDE_BLACKBOX_REPORT_SEALED_2025_ACCESS_FLAG_INVALID")
    dataset_window = report.get("dataset_window")
    _require(isinstance(dataset_window, Mapping)
             and isinstance(dataset_window.get("start"), str)
             and isinstance(dataset_window.get("end"), str),
             "SDE_BLACKBOX_REPORT_DATASET_WINDOW_INVALID")
    from datetime import datetime, timezone
    try:
        report_start = datetime.fromisoformat(dataset_window["start"].replace("Z", "+00:00"))
        report_end = datetime.fromisoformat(dataset_window["end"].replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("SDE_BLACKBOX_REPORT_DATASET_WINDOW_INVALID") from None
    _require(report_start.tzinfo is not None and report_end.tzinfo is not None
             and datetime(2021, 1, 1, tzinfo=timezone.utc) <= report_start < report_end
             and report_end <= datetime(2025, 1, 1, tzinfo=timezone.utc),
             "SDE_BLACKBOX_REPORT_DATASET_WINDOW_OUTSIDE_2021_2024")
    for field in (
        "performance_eligible", "training_eligible", "costs_verified",
        "execution_enabled", "orders_placed", "decision_authority",
        "confirmation_approved", "risk_approved", "risk_gate_bypass",
        "paper_activation", "promotion_authorized",
    ):
        _require(report.get(field) is False, f"SDE_BLACKBOX_REPORT_AUTHORITY_ESCALATION:{field}")
    split_reports = report.get("split_reports")
    _require(isinstance(split_reports, list) and bool(split_reports),
             "SDE_BLACKBOX_SPLIT_REPORTS_MISSING")
    for split_report in split_reports:
        _require(isinstance(split_report, Mapping)
                 and _sha256(split_report.get("journal_sha256"))
                 and isinstance(split_report.get("validation"), Mapping)
                 and split_report["validation"].get("valid") is True,
                 "SDE_BLACKBOX_JOURNAL_NOT_VALIDATED")
        journal_ref = split_report.get("journal_path")
        if journal_ref is not None:
            from pathlib import PurePosixPath
            relative_journal = PurePosixPath(str(journal_ref))
            _require(not relative_journal.is_absolute() and ".." not in relative_journal.parts,
                     "SDE_BLACKBOX_JOURNAL_REFERENCE_PATH_INVALID")

    target = Path(report_path)
    _require(not target.is_symlink() and target.is_file(), "SDE_BLACKBOX_REPORT_FILE_UNAVAILABLE")
    root = Path(repository_root).resolve()
    memory_target = Path(memory_path)
    if not memory_target.is_absolute():
        memory_target = root / memory_target
    _require(not memory_target.is_symlink(), "SDE_BLACKBOX_MEMORY_SYMLINK_FORBIDDEN")
    try:
        memory_target.resolve().relative_to(root)
    except ValueError:
        raise ValueError("SDE_BLACKBOX_MEMORY_PATH_OUTSIDE_ROOT") from None
    resolved = target.resolve()
    try:
        source_ref = resolved.relative_to(root).as_posix()
    except ValueError:
        raise ValueError("SDE_BLACKBOX_REPORT_PATH_OUTSIDE_ROOT") from None
    raw_report = json.loads(target.read_text(encoding="utf-8"))
    _require(raw_report == dict(report), "SDE_BLACKBOX_REPORT_FILE_CONTENT_MISMATCH")
    report_body = {key: value for key, value in report.items() if key != "report_sha256"}
    _require(report.get("report_sha256") == canonical_sha256(report_body),
             "SDE_BLACKBOX_REPORT_CANONICAL_HASH_INVALID")
    report_file_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
    completed_at = report.get("completed_at_utc")
    _require(isinstance(completed_at, str) and bool(completed_at),
             "SDE_BLACKBOX_REPORT_COMPLETION_TIME_MISSING")

    sde_hypothesis_id = hypothesis.get("definition", {}).get("sde_hypothesis_id")
    regime = {
        "RANGE-VOLUME-PROFILE-01": "RANGE",
        "BULL-VOLATILITY-01": "BULLISH",
        "BEAR-VOLATILITY-01": "BEARISH",
    }.get(sde_hypothesis_id, "NO_TRADE")
    event = build_experience_event(
        source_ref=source_ref,
        source_sha256=report_file_sha256,
        source_event_id=str(report["bundle_run_id"]),
        experience_type="FAMILY_RESEARCH",
        observed_at=completed_at,
        venue="gateio",
        market="SPOT",
        symbol="BTC_USDT",
        timeframe="4h",
        regime=regime,
        family_id="sde_wave02_v2",
        direction=None,
        gate_decision=None,
        outcome_class=None,
        matured=False,
        provenance_complete=False,
        costs_verified=False,
        net_r=None,
        counterfactual=False,
    )
    event.update({
        "research_origin": SDE_RESEARCH_ORIGIN,
        "research_evidence_class": "FAMILY_RESEARCH",
        "research_hypothesis_id": hypothesis["hypothesis_id"],
        "research_sde_hypothesis_id": hypothesis.get("definition", {}).get("sde_hypothesis_id"),
        "research_hypothesis_sha256": hypothesis["hypothesis_sha256"],
        "research_preregistration_sha256": hypothesis["preregistration_sha256"],
        "research_parent_hypothesis_sha256": hypothesis.get("parent_hypothesis_sha256"),
        "research_bundle_run_id": report["bundle_run_id"],
        "research_report_sha256": report["report_sha256"],
        "research_report_file_sha256": report_file_sha256,
        "research_journal_sha256s": [item["journal_sha256"] for item in split_reports],
        "research_split_ids": [item["split_id"] for item in split_reports],
        "research_source_hashes": dict(hypothesis["source_hashes"]),
        "research_dataset_manifest_sha256": report["dataset_manifest_sha256"],
        "research_dataset_scope": report.get("dataset_scope"),
        "research_dataset_window": dict(report.get("dataset_window", {})),
        "research_eligible": False,
        "performance_eligible": False,
        "training_eligible": False,
        "matured": False,
        "provenance_complete": False,
        "costs_verified": False,
        "counterfactual": False,
        "net_r": None,
        "outcome_class": None,
        "research_only": True,
        "decision_authority": False,
        "mother_decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "risk_gate_bypass": False,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
        "promotion_authorized": False,
    })
    return append_and_seal_experience_events(
        memory_target, [event], max_hot_bytes=max_hot_bytes,
    )


def discover_sde_retest_hypotheses(
    memory_path: str | Path,
    hypothesis_ledger_path: str | Path,
    *,
    new_dataset_manifest_sha256: str,
    new_dataset_scope: str,
    new_dataset_window: Mapping[str, str],
    confirm_research_only: bool,
) -> dict[str, int]:
    """Let Blackbox propose a preregistered retest of a frozen SDE hypothesis.

    This is a new-dataset retest, not a parameter mutation or a promotion claim.
    It deliberately ignores the older SDE_WAVE_02 legacy references and only
    consumes this bridge's FAMILY_RESEARCH bundle references.
    """
    _require(confirm_research_only is True, "SDE_BLACKBOX_CONFIRMATION_REQUIRED")
    _require(_sha256(new_dataset_manifest_sha256), "SDE_BLACKBOX_NEW_DATASET_SHA_INVALID")
    _require(new_dataset_scope == "AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
             "SDE_BLACKBOX_NEW_DATASET_SCOPE_NOT_AUTHORIZED")
    _require(isinstance(new_dataset_window, Mapping)
             and isinstance(new_dataset_window.get("start"), str)
             and isinstance(new_dataset_window.get("end"), str)
             and bool(new_dataset_window["start"])
             and bool(new_dataset_window["end"]),
             "SDE_BLACKBOX_NEW_DATASET_WINDOW_INVALID")
    from datetime import datetime, timezone
    try:
        window_start = datetime.fromisoformat(new_dataset_window["start"].replace("Z", "+00:00"))
        window_end = datetime.fromisoformat(new_dataset_window["end"].replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("SDE_BLACKBOX_NEW_DATASET_WINDOW_INVALID") from None
    _require(window_start.tzinfo is not None and window_end.tzinfo is not None
             and datetime(2021, 1, 1, tzinfo=timezone.utc) <= window_start < window_end
             and window_end <= datetime(2025, 1, 1, tzinfo=timezone.utc),
             "SDE_BLACKBOX_NEW_DATASET_WINDOW_OUTSIDE_2021_2024")
    from research.sde_wave02_evaluator_v2 import HYP as frozen_registry

    memory = Path(memory_path)
    ledger = Path(hypothesis_ledger_path)
    _require(not memory.is_symlink() and memory.is_file(), "SDE_BLACKBOX_MEMORY_UNAVAILABLE")
    _require(not ledger.is_symlink(), "BLACKBOX_HYPOTHESIS_LEDGER_SYMLINK_FORBIDDEN")
    _require(not has_sealed_segments(ledger), "BLACKBOX_HYPOTHESIS_LEDGER_SEGMENTED_UNSUPPORTED")

    events = []
    for experience in read_jsonl_records(memory):
        if experience.get("research_origin") != SDE_RESEARCH_ORIGIN:
            continue
        if experience.get("experience_type") != "FAMILY_RESEARCH":
            continue
        if experience.get("research_dataset_manifest_sha256") == new_dataset_manifest_sha256:
            continue
        if any(experience.get(key) is not False for key in (
            "research_eligible", "training_eligible", "performance_eligible",
            "matured", "provenance_complete", "costs_verified", "counterfactual",
        )):
            raise ValueError("SDE_BLACKBOX_PRIOR_RESEARCH_ELIGIBILITY_ESCALATION")
        if experience.get("net_r") is not None or experience.get("outcome_class") is not None:
            raise ValueError("SDE_BLACKBOX_PRIOR_RESEARCH_OUTCOME_LEAKAGE")
        sde_id = experience.get("research_sde_hypothesis_id")
        if sde_id not in frozen_registry:
            continue
        source_sha = experience.get("source_sha256")
        prior_report_sha = experience.get("research_report_sha256")
        prior_hypothesis_sha = experience.get("research_hypothesis_sha256")
        if not all(_sha256(value) for value in (source_sha, prior_report_sha, prior_hypothesis_sha)):
            raise ValueError("SDE_BLACKBOX_PRIOR_RESEARCH_PROVENANCE_INVALID")
        source_hashes = {
            "sde_wave02_research_reference": source_sha,
            "prior_sde_report": prior_report_sha,
            "new_dataset_manifest": new_dataset_manifest_sha256,
        }
        identity = canonical_sha256({
            "prior_memory_event_id": experience.get("event_id"),
            "prior_report_sha256": prior_report_sha,
            "new_dataset_manifest_sha256": new_dataset_manifest_sha256,
        })
        hypothesis_id = "BB-SDE-RETEST-" + identity[:24]
        feature_definition = {
            "sde_hypothesis_id": sde_id,
            "parent_hypothesis_sha256": prior_hypothesis_sha,
            "prior_hypothesis_id": experience.get("research_hypothesis_id"),
            "prior_report_sha256": prior_report_sha,
            "new_dataset_manifest_sha256": new_dataset_manifest_sha256,
            "parameter_changes": [],
            "retest_only": True,
        }
        events.append(build_hypothesis_event(
            hypothesis_id=hypothesis_id,
            family_id="sde_wave02_retest",
            statement=(f"Re-test frozen SDE hypothesis {sde_id} on a new authorized 2021–2024 dataset; "
                       "no parameter change and no promotion implied."),
            discovery_window={**dict(new_dataset_window),
                              "scope": new_dataset_scope,
                              "dataset_manifest_sha256": new_dataset_manifest_sha256},
            source_hashes=source_hashes,
            feature_definition=feature_definition,
            null_hypothesis="No stable cost-aware effect on the new chronological research dataset.",
            alternative_hypothesis="The frozen hypothesis shows a stable cost-aware effect on the new dataset.",
            primary_metric="net_expectancy_after_costs",
            falsification_rule=("Keep inconclusive or reject when chronology, provenance, sample size, "
                                "cost verification or multiple-testing controls are insufficient."),
            multiple_testing_family="sde-wave02-retest-" + sde_id,
        ))

    if not events:
        return {"appended": 0, "exact_replays": 0, "eligible_sources_seen": 0}
    result = append_hypothesis_events(ledger, events)
    return {
        "appended": result["appended"],
        "exact_replays": result["exact_replays"],
        "eligible_sources_seen": len(events),
    }