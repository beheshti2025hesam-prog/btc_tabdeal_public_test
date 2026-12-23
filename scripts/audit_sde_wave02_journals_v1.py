#!/usr/bin/env python3
"""Independent verifier for SDE Wave 02 JSONL journals."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

EXPECTED = {
    f"{split}__{hyp}__journal_v2.jsonl"
    for split in ("development_2021_2023", "exploratory_2024")
    for hyp in ("BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01")
}
ZERO = "0" * 64

def event_time(event):
    kind = event.get("event_type")
    if kind in ("SIGNAL", "NO_TRADE", "REJECTED"):
        return int(event["signal_time"])
    if kind == "ENTRY":
        return int(event["candidate_record"]["entry_timestamp"])
    if kind in ("RESOLVED", "CENSORED"):
        return int(event["outcome"]["exit_timestamp"])
    if kind == "OVERLAP_EXCLUDED":
        return int(event["candidate_record"]["entry_timestamp"])
    raise ValueError(f"unsupported event type in market sequence: {kind}")

def audit_ledger(path: Path):
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    errors = []
    previous = ZERO
    market_events = []
    terminal = []
    hash_chain_valid = True
    for index, event in enumerate(events, 1):
        claimed = event.get("event_sha256")
        if event.get("previous_event_sha256") != previous:
            hash_chain_valid = False
            errors.append(f"previous hash mismatch at line {index}")
        material = dict(event)
        material.pop("event_sha256", None)
        try:
            actual = hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        except (TypeError, ValueError) as exc:
            actual = None
            errors.append(f"event serialization invalid at line {index}: {exc}")
        if actual != claimed:
            hash_chain_valid = False
            errors.append(f"event hash mismatch at line {index}")
        previous = claimed or ZERO
        if event.get("event_type") == "RUN_COMPLETED":
            terminal.append((index, event))
        else:
            market_events.append(event)

    run_completed = len(terminal) == 1 and terminal[0][0] == len(events)
    completion = terminal[0][1] if len(terminal) == 1 else {}
    if not run_completed:
        errors.append("RUN_COMPLETED must occur exactly once as the final record")
    count_match = run_completed and completion.get("completed_market_event_count") == len(market_events)
    if run_completed and not count_match:
        errors.append("RUN_COMPLETED market event count mismatch")
    anchor_match = run_completed and completion.get("completed_market_event_sha256") == (market_events[-1].get("event_sha256") if market_events else ZERO)
    if run_completed and not anchor_match:
        errors.append("RUN_COMPLETED does not bind to final market event hash")
    actual_counts = {}
    for event in market_events:
        kind = event.get("event_type")
        actual_counts[kind] = actual_counts.get(kind, 0) + 1
    counts_match = run_completed and completion.get("market_event_type_counts") == actual_counts
    if run_completed and not counts_match:
        errors.append("RUN_COMPLETED event-type counts mismatch")

    chronology_verified = True
    times = []
    for index, event in enumerate(market_events, 1):
        try:
            times.append(event_time(event))
        except (KeyError, TypeError, ValueError) as exc:
            chronology_verified = False
            errors.append(f"event time invalid at market record {index}: {exc}")
    if chronology_verified and times != sorted(times):
        chronology_verified = False
        errors.append("market event chronology is not monotonic")
    holdout_sealed = not any(event.get("rows_2025_read") is True for event in events)
    if not holdout_sealed:
        errors.append("2025 holdout access marker detected")
    passed = hash_chain_valid and run_completed and count_match and anchor_match and counts_match and chronology_verified and holdout_sealed
    completion_metadata = {key: completion.get(key) for key in (
        "hypothesis_id", "split", "regime_execution_order", "regime_execution_rank",
        "split_execution_order", "split_execution_rank", "global_run_sequence")}
    return {"passed": passed, "events": len(events), "market_events": len(market_events),
            "final_event_sha256": previous, "completion_metadata": completion_metadata, "checks": {
                "hash_chain_valid": hash_chain_valid, "run_completed": run_completed,
                "completed_event_count_matches": count_match, "completion_hash_anchor_matches": anchor_match,
                "event_type_counts_match": counts_match, "chronology_verified": chronology_verified,
                "holdout_2025_sealed": holdout_sealed}, "errors": errors}

def audit_directory(directory: Path):
    actual = {p.name for p in directory.glob("*__journal_v2.jsonl")}
    missing = sorted(EXPECTED - actual)
    unexpected = sorted(actual - EXPECTED)
    reports = {}
    for name in sorted(EXPECTED & actual):
        reports[name] = audit_ledger(directory / name)
    expected_regimes = ["BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"]
    expected_splits = ["development_2021_2023", "exploratory_2024"]
    sequence_errors = {}
    for regime_rank, hypothesis in enumerate(expected_regimes, 1):
        for split_rank, split in enumerate(expected_splits, 1):
            name = f"{split}__{hypothesis}__journal_v2.jsonl"
            report = reports.get(name)
            if report is None:
                continue
            meta = report["completion_metadata"]
            expected_sequence = (regime_rank - 1) * len(expected_splits) + split_rank
            valid = (meta.get("hypothesis_id") == hypothesis and meta.get("split") == split
                and meta.get("regime_execution_order") == expected_regimes
                and meta.get("regime_execution_rank") == regime_rank
                and meta.get("split_execution_order") == expected_splits
                and meta.get("split_execution_rank") == split_rank
                and meta.get("global_run_sequence") == expected_sequence)
            report["checks"]["regime_sequence_verified"] = valid
            if not valid:
                report["passed"] = False
                report["errors"].append("BULL then BEAR then RANGE global run sequence mismatch")
                sequence_errors[name] = "BULL then BEAR then RANGE global run sequence mismatch"
    all_passed = not missing and not unexpected and len(reports) == len(EXPECTED) and all(x["passed"] for x in reports.values())
    return {"schema": "hes.sde_wave02_independent_audit.v1",
            "journals_audited": len(reports), "all_passed": all_passed,
            "missing_journals": missing, "unexpected_journals": unexpected,
            "failed_journals": {name: report["errors"] for name, report in reports.items() if not report["passed"]},
            "journals": reports}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = audit_directory(args.directory)
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["all_passed"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
