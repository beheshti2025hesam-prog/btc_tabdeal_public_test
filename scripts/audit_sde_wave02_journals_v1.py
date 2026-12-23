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
    if not events:
        raise ValueError("empty journal")
    previous = ZERO
    market_events = []
    terminal = []
    for index, event in enumerate(events, 1):
        claimed = event.get("event_sha256")
        if event.get("previous_event_sha256") != previous:
            raise ValueError(f"previous hash mismatch at line {index}")
        material = dict(event)
        material.pop("event_sha256", None)
        actual = hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        if actual != claimed:
            raise ValueError(f"event hash mismatch at line {index}")
        previous = claimed
        if event.get("event_type") == "RUN_COMPLETED":
            terminal.append((index, event))
        else:
            market_events.append(event)
    if len(terminal) != 1 or terminal[0][0] != len(events):
        raise ValueError("RUN_COMPLETED must occur exactly once as the final record")
    completion = terminal[0][1]
    if completion.get("run_status") != "COMPLETED":
        raise ValueError("RUN_COMPLETED has invalid run_status")
    if completion.get("completed_market_event_count") != len(market_events):
        raise ValueError("RUN_COMPLETED market event count mismatch")
    if completion.get("completed_market_event_sha256") != (market_events[-1].get("event_sha256") if market_events else ZERO):
        raise ValueError("RUN_COMPLETED does not bind to final market event hash")
    actual_counts = {}
    for event in market_events:
        actual_counts[event["event_type"]] = actual_counts.get(event["event_type"], 0) + 1
    if completion.get("market_event_type_counts") != actual_counts:
        raise ValueError("RUN_COMPLETED event-type counts mismatch")
    times = [event_time(event) for event in market_events]
    if times != sorted(times):
        raise ValueError("market event chronology is not monotonic")
    if any(event.get("rows_2025_read") is True for event in events):
        raise ValueError("2025 holdout access marker detected")
    return {"events": len(events), "market_events": len(market_events),
            "final_event_sha256": previous, "run_completed": True,
            "chronology_verified": True}

def audit_directory(directory: Path):
    actual = {p.name for p in directory.glob("*__journal_v2.jsonl")}
    missing = sorted(EXPECTED - actual)
    unexpected = sorted(actual - EXPECTED)
    if missing or unexpected:
        raise ValueError(f"journal set mismatch; missing={missing}; unexpected={unexpected}")
    reports = {name: audit_ledger(directory / name) for name in sorted(EXPECTED)}
    return {"schema": "hes.sde_wave02_independent_audit.v1",
            "journals_audited": len(reports), "all_passed": True, "journals": reports}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit_directory(args.directory), indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
