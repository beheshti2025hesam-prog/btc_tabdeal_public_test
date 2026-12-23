#!/usr/bin/env python3
"""Read-only opportunity-funnel and candidate-lifecycle audit for SDE Wave 02."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ZERO_HASH = "0" * 64
EXPECTED_MANIFEST_SHA256 = "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
EXPECTED_REGIMES = {
    "BULL-VOLATILITY-01": "BULL",
    "BEAR-VOLATILITY-01": "BEAR",
    "RANGE-VOLUME-PROFILE-01": "RANGE",
}
EXPECTED_SPLITS = ("development_2021_2023", "exploratory_2024")
EXPECTED_ORDER = [
    (hypothesis, split)
    for hypothesis in EXPECTED_REGIMES
    for split in EXPECTED_SPLITS
]
EXPECTED_FILES = {
    f"{split}__{hypothesis}__journal_v2.jsonl": (hypothesis, split)
    for hypothesis, split in EXPECTED_ORDER
}
BOUNDARY_2025_UTC = 1735689600
AUTHORITY_FIELDS = (
    "candidate_generation_authorized",
    "decision_authority",
    "execution_enabled",
    "orders_placed",
    "paper_activation",
    "risk_gate_bypass",
)


def _event_hash(event: dict[str, Any]) -> str:
    material = dict(event)
    material.pop("event_sha256", None)
    payload = json.dumps(
        material, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _event_time(event: dict[str, Any]) -> int:
    kind = event.get("event_type")
    if kind in ("SIGNAL", "NO_TRADE", "REJECTED"):
        return int(event["signal_time"])
    if kind == "ENTRY":
        return int(event["candidate_record"]["entry_timestamp"])
    if kind in ("RESOLVED", "CENSORED"):
        return int(event["outcome"]["exit_timestamp"])
    if kind == "OVERLAP_EXCLUDED":
        return int(event["candidate_record"]["entry_timestamp"])
    raise ValueError(f"unsupported market event type: {kind}")


def _candidate_id(event: dict[str, Any]) -> str | None:
    candidate_id = event.get("candidate_event_id")
    if candidate_id:
        return str(candidate_id)
    candidate = event.get("candidate_record")
    if isinstance(candidate, dict) and candidate.get("candidate_event_id"):
        return str(candidate["candidate_event_id"])
    outcome = event.get("outcome")
    if isinstance(outcome, dict) and outcome.get("candidate_event_id"):
        return str(outcome["candidate_event_id"])
    return None


def _counter(counter: Counter) -> dict[str, int]:
    return {str(key): int(value) for key, value in sorted(counter.items(), key=lambda x: str(x[0]))}


def _valid_proposal_id(value: Any) -> bool:
    return (
        isinstance(value, str) and len(value) == 24
        and all(character in "0123456789abcdef" for character in value)
    )


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            event = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}: invalid JSON at line {line_number}: {exc}") from exc
        if not isinstance(event, dict):
            raise ValueError(f"{path.name}: non-object JSON at line {line_number}")
        events.append(event)
    return events


def _lifecycle_report(market_events: list[dict[str, Any]]) -> dict[str, Any]:
    kinds = ("SIGNAL", "ENTRY", "RESOLVED", "OVERLAP_EXCLUDED", "REJECTED")
    ids: dict[str, list[str]] = {kind: [] for kind in kinds if kind != "REJECTED"}
    missing_candidate: Counter = Counter()
    proposal_ids: list[str] = []
    missing_proposal = 0
    malformed_proposal = 0
    invalid_proposal_schema = 0
    for event in market_events:
        kind = event.get("event_type")
        if kind not in kinds:
            continue
        if kind == "REJECTED":
            proposal_id = event.get("proposal_event_id")
            if proposal_id is None:
                missing_proposal += 1  # legacy Wave 02 journals remain readable
            elif not _valid_proposal_id(proposal_id):
                malformed_proposal += 1
            else:
                if event.get("proposal_identity_schema") != "hes.sde_wave02_proposal_identity.v1":
                    invalid_proposal_schema += 1
                proposal_ids.append(proposal_id)
            # REJECTED is a pre-candidate proposal disposition, never a candidate ID.
            if _candidate_id(event) is not None:
                missing_candidate["REJECTED_HAS_CANDIDATE_ID"] += 1
            continue
        candidate_id = _candidate_id(event)
        if candidate_id is None:
            missing_candidate[kind] += 1
        else:
            ids[kind].append(candidate_id)

    sets = {kind: set(values) for kind, values in ids.items()}
    signal_ids = sets["SIGNAL"]
    entry_ids = sets["ENTRY"]
    resolved_ids = sets["RESOLVED"]
    overlap_ids = sets["OVERLAP_EXCLUDED"]
    dispositions = entry_ids | overlap_ids
    return {
        "event_counts": _counter(Counter(
            event.get("event_type") for event in market_events
            if event.get("event_type") in kinds
        )),
        "unique_candidate_ids": {kind: len(sets[kind]) for kind in ids},
        "missing_candidate_id_counts": _counter(missing_candidate),
        "duplicate_candidate_id_counts": {
            kind: len(ids[kind]) - len(sets[kind]) for kind in ids
        },
        "proposal_identity": {
            "unique_proposal_ids": len(set(proposal_ids)),
            "missing_proposal_id_count_legacy": missing_proposal,
            "duplicate_proposal_id_count": len(proposal_ids) - len(set(proposal_ids)),
            "malformed_proposal_id_count": malformed_proposal,
            "invalid_proposal_identity_schema_count": invalid_proposal_schema,
        },
        "entry_without_signal": sorted(entry_ids - signal_ids),
        "resolved_without_entry": sorted(resolved_ids - entry_ids),
        "overlap_without_signal": sorted(overlap_ids - signal_ids),
        "signal_without_disposition": sorted(signal_ids - dispositions),
        "entry_without_resolution": sorted(entry_ids - resolved_ids),
    }


def analyze_journal(path: Path, expected_hypothesis: str, expected_split: str) -> dict[str, Any]:
    events = _load_jsonl(path)
    errors: list[str] = []
    if not events:
        return {"passed": False, "errors": ["empty journal"], "file": path.name}

    terminal_indexes = [
        index for index, event in enumerate(events)
        if event.get("event_type") == "RUN_COMPLETED"
    ]
    terminal_valid = len(terminal_indexes) == 1 and terminal_indexes[0] == len(events) - 1
    if not terminal_valid:
        errors.append("RUN_COMPLETED must occur exactly once as the final record")
    completion = events[terminal_indexes[0]] if len(terminal_indexes) == 1 else {}
    market_events = [event for event in events if event.get("event_type") != "RUN_COMPLETED"]

    previous_hash = ZERO_HASH
    hash_chain_valid = True
    for line_number, event in enumerate(events, 1):
        if event.get("previous_event_sha256") != previous_hash:
            hash_chain_valid = False
            errors.append(f"previous hash mismatch at line {line_number}")
        try:
            actual_hash = _event_hash(event)
        except (TypeError, ValueError) as exc:
            actual_hash = None
            errors.append(f"event serialization invalid at line {line_number}: {exc}")
        if actual_hash != event.get("event_sha256"):
            hash_chain_valid = False
            errors.append(f"event hash mismatch at line {line_number}")
        previous_hash = event.get("event_sha256") or ZERO_HASH

    event_counts = Counter(event.get("event_type") for event in market_events)
    count_match = terminal_valid and completion.get("completed_market_event_count") == len(market_events)
    if terminal_valid and not count_match:
        errors.append("RUN_COMPLETED market event count mismatch")
    type_counts_match = terminal_valid and completion.get("market_event_type_counts") == _counter(event_counts)
    if terminal_valid and not type_counts_match:
        errors.append("RUN_COMPLETED event-type counts mismatch")
    final_hash = market_events[-1].get("event_sha256") if market_events else ZERO_HASH
    anchor_match = terminal_valid and completion.get("completed_market_event_sha256") == final_hash
    if terminal_valid and not anchor_match:
        errors.append("RUN_COMPLETED final-market-event hash anchor mismatch")

    chronology: list[int] = []
    chronology_valid = True
    for index, event in enumerate(market_events, 1):
        try:
            chronology.append(_event_time(event))
        except (KeyError, TypeError, ValueError) as exc:
            chronology_valid = False
            errors.append(f"invalid event time at market event {index}: {exc}")
    if chronology_valid and chronology != sorted(chronology):
        chronology_valid = False
        errors.append("market event chronology is not monotonic")

    if completion.get("hypothesis_id") != expected_hypothesis:
        errors.append("terminal hypothesis_id does not match expected journal")
    if completion.get("split") != expected_split:
        errors.append("terminal split does not match expected journal")
    if completion.get("rows_2025_read") is not False:
        errors.append("2025 holdout seal is missing or false")
    for event_index, event in enumerate(events, 1):
        if event.get("rows_2025_read") is True:
            errors.append(f"2025 rows-read marker found at line {event_index}")
        for field in AUTHORITY_FIELDS:
            if event.get(field) is True:
                errors.append(f"authority guard {field}=true at line {event_index}")

    manifests = {event.get("data_manifest_sha256") for event in market_events if event.get("data_manifest_sha256")}
    if manifests != {EXPECTED_MANIFEST_SHA256}:
        errors.append("source data manifest hash missing, mixed, or unexpected")

    target_regime = EXPECTED_REGIMES[expected_hypothesis]
    reason_counts = Counter(event.get("reason") for event in market_events if event.get("reason"))
    regime_counts = Counter(event.get("market_regime") for event in market_events if event.get("market_regime"))
    regime_reason = Counter(
        event.get("market_regime") or "MISSING_REGIME"
        for event in market_events
        if event.get("reason") == "REGIME_OR_WARMUP"
    )
    decomposition = Counter()
    for regime, count in regime_reason.items():
        if regime == target_regime:
            decomposition["target_regime_flagged"] += count
        elif regime == "TRANSITION":
            decomposition["transition"] += count
        elif regime == "INSUFFICIENT_DATA":
            decomposition["insufficient_data"] += count
        elif regime == "MISSING_REGIME":
            decomposition["missing_regime"] += count
        else:
            decomposition["other_regime"] += count

    target_events = [event for event in market_events if event.get("market_regime") == target_regime]
    target_reason_counts = Counter(event.get("reason") or "NO_REASON" for event in target_events)
    target_event_counts = Counter(event.get("event_type") for event in target_events)

    boundary_events = [
        event for event in market_events
        if event.get("event_type") == "NO_TRADE" and event.get("signal_time") == BOUNDARY_2025_UTC
    ]
    post_boundary_events = [
        event for event in market_events
        if event.get("event_type") in ("SIGNAL", "NO_TRADE", "REJECTED")
        and int(event.get("signal_time", 0)) > BOUNDARY_2025_UTC
    ]
    if expected_split == "exploratory_2024" and post_boundary_events:
        errors.append("event decision time exceeds the documented 2025 boundary")

    lifecycle = _lifecycle_report(market_events)
    proposal_identity = lifecycle["proposal_identity"]
    if proposal_identity["duplicate_proposal_id_count"]:
        errors.append("duplicate proposal_event_id detected")
    if proposal_identity["malformed_proposal_id_count"]:
        errors.append("malformed proposal_event_id detected")
    if proposal_identity["invalid_proposal_identity_schema_count"]:
        errors.append("proposal identity schema version missing or unsupported")
    if lifecycle["missing_candidate_id_counts"].get("REJECTED_HAS_CANDIDATE_ID"):
        errors.append("REJECTED event must not carry candidate_event_id")
    passed = (
        not errors and hash_chain_valid and terminal_valid and count_match
        and type_counts_match and anchor_match and chronology_valid
    )
    return {
        "file": path.name,
        "hypothesis_id": expected_hypothesis,
        "split": expected_split,
        "target_regime": target_regime,
        "passed": passed,
        "market_event_count": len(market_events),
        "event_type_counts": _counter(event_counts),
        "reason_counts": _counter(reason_counts),
        "market_regime_counts": _counter(regime_counts),
        "regime_or_warmup_by_regime": _counter(regime_reason),
        "regime_or_warmup_decomposition": _counter(decomposition),
        "target_regime_event_count": len(target_events),
        "target_regime_reason_counts": _counter(target_reason_counts),
        "target_regime_event_type_counts": _counter(target_event_counts),
        "lifecycle": lifecycle,
        "boundary_2025_no_trade_count": len(boundary_events),
        "events_after_2025_boundary": len(post_boundary_events),
        "checks": {
            "hash_chain_valid": hash_chain_valid,
            "run_completed_terminal": terminal_valid,
            "completed_event_count_matches": count_match,
            "event_type_counts_match": type_counts_match,
            "completion_hash_anchor_matches": anchor_match,
            "chronology_verified": chronology_valid,
            "source_manifest_verified": manifests == {EXPECTED_MANIFEST_SHA256},
            "2025_holdout_sealed": completion.get("rows_2025_read") is False and not post_boundary_events,
            "execution_authority_disabled": not any(
                event.get(field) is True for event in events for field in AUTHORITY_FIELDS
            ),
        },
        "errors": errors,
    }


def analyze_directory(directory: Path) -> dict[str, Any]:
    actual = {path.name for path in directory.glob("*__journal_v2.jsonl")}
    expected = set(EXPECTED_FILES)
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    reports: dict[str, Any] = {}
    for filename in sorted(expected & actual):
        hypothesis, split = EXPECTED_FILES[filename]
        reports[filename] = analyze_journal(directory / filename, hypothesis, split)

    all_event_types: Counter = Counter()
    all_reasons: Counter = Counter()
    all_regime_reasons: Counter = Counter()
    for report in reports.values():
        all_event_types.update(report["event_type_counts"])
        all_reasons.update(report["reason_counts"])
        all_regime_reasons.update(report["regime_or_warmup_decomposition"])

    all_passed = (
        not missing and not unexpected and len(reports) == len(EXPECTED_FILES)
        and all(report["passed"] for report in reports.values())
    )
    return {
        "schema": "hes.sde_wave02_opportunity_funnel_audit_v1",
        "status": "PASS" if all_passed else "FAIL",
        "all_passed": all_passed,
        "journals_audited": len(reports),
        "missing_journals": missing,
        "unexpected_journals": unexpected,
        "aggregate_event_type_counts": _counter(all_event_types),
        "aggregate_reason_counts": _counter(all_reasons),
        "aggregate_regime_or_warmup_decomposition": _counter(all_regime_reasons),
        "identity_warnings": {
            filename: {
                "missing_candidate_id_counts": report["lifecycle"]["missing_candidate_id_counts"],
                "proposal_identity": report["lifecycle"]["proposal_identity"],
            }
            for filename, report in reports.items()
            if report["lifecycle"]["missing_candidate_id_counts"]
            or report["lifecycle"]["proposal_identity"]["missing_proposal_id_count_legacy"]
            or report["lifecycle"]["proposal_identity"]["duplicate_proposal_id_count"]
            or report["lifecycle"]["proposal_identity"]["malformed_proposal_id_count"]
            or report["lifecycle"]["proposal_identity"]["invalid_proposal_identity_schema_count"]
        },
        "failed_journals": {
            filename: report["errors"]
            for filename, report in reports.items()
            if not report["passed"]
        },
        "journals": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing the six immutable Wave 02 journals")
    args = parser.parse_args()
    result = analyze_directory(args.directory)
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
