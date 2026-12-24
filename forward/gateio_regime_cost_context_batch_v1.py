"""Build an append-only, report-only BULL/BEAR/RANGE cost-context journal."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from forward.gateio_cost_evidence_collector_v1 import audit_journal
from forward.gateio_regime_cost_context_v1 import (
    attribute_cost_observation_to_regime,
    summarize_regime_cost_context,
)

DEFAULT_ROOT = Path("/opt/hes-trade-agent/data/research/gateio_cost_evidence_v1")
ATTRIBUTION_JOURNAL = "regime_attribution_journal.jsonl"
SUMMARY_FILE = "regime_cost_context_summary_latest.json"


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
    os.chmod(path, 0o600)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_locked(path: Path) -> tuple[list[dict[str, Any]], str]:
    if not path.exists():
        return [], _sha256(b"")
    with path.open("rb") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        try:
            raw = handle.read()
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    return rows, _sha256(raw)


def _verify_chain(rows: list[dict[str, Any]]) -> str | None:
    previous = None
    for number, row in enumerate(rows, start=1):
        body = dict(row)
        stored = body.pop("event_sha256", None)
        if row.get("previous_event_sha256") != previous:
            raise ValueError(f"ATTRIBUTION_CHAIN_PREDECESSOR_MISMATCH_LINE_{number}")
        if stored != _sha256(_canonical(body)):
            raise ValueError(f"ATTRIBUTION_EVENT_HASH_MISMATCH_LINE_{number}")
        previous = stored
    return previous


def build_regime_cost_context(root: Path = DEFAULT_ROOT) -> dict[str, Any]:
    source_path = root / "scheduled_journal.jsonl"
    attribution_path = root / ATTRIBUTION_JOURNAL
    summary_path = root / SUMMARY_FILE
    source_rows, source_hash = _read_locked(source_path)
    source_audit = audit_journal(root)
    if source_audit.get("status") != "PASS" or source_audit.get("journal_sha256") != source_hash:
        raise ValueError("SOURCE_SCHEDULED_JOURNAL_AUDIT_FAILED_OR_CHANGED")
    existing_rows, _ = _read_locked(attribution_path)
    previous = _verify_chain(existing_rows)
    seen_cost_events = {
        row.get("cost_event_sha256")
        for row in existing_rows
        if row.get("event_type") == "REPORT_ONLY_REGIME_COST_ATTRIBUTION"
    }

    valid_spot_without_snapshot = 0
    candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for source in source_rows:
        if (
            source.get("capture_mode") != "SCHEDULED_60S"
            or source.get("product") != "spot"
            or source.get("observation_status") != "OBSERVED_PUBLIC_BOOK_SNAPSHOT"
        ):
            continue
        regime_snapshot = source.get("regime_snapshot")
        if not isinstance(regime_snapshot, Mapping):
            valid_spot_without_snapshot += 1
            continue
        if source.get("event_sha256") in seen_cost_events:
            continue
        attribution = attribute_cost_observation_to_regime(source, regime_snapshot)
        candidates.append((source, attribution))

    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    attribution_path.touch(mode=0o600, exist_ok=True)
    os.chmod(attribution_path, 0o600)
    new_events = 0
    with attribution_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            locked_rows = [json.loads(line) for line in handle if line.strip()]
            previous = _verify_chain(locked_rows)
            locked_seen = {
                row.get("cost_event_sha256")
                for row in locked_rows
                if row.get("event_type") == "REPORT_ONLY_REGIME_COST_ATTRIBUTION"
            }
            for source, attribution in candidates:
                cost_hash = source.get("event_sha256")
                if cost_hash in locked_seen:
                    continue
                regime_snapshot = source.get("regime_snapshot", {})
                event: dict[str, Any] = {
                    "schema": "hes_gateio_regime_cost_attribution_event_v1",
                    "event_type": "REPORT_ONLY_REGIME_COST_ATTRIBUTION",
                    "cost_event_sha256": cost_hash,
                    "cost_raw_response_path": source.get("raw_response_path"),
                    "cost_raw_response_sha256": source.get("raw_response_sha256"),
                    "regime_report_sha256": source.get("regime_source_report_sha256"),
                    "regime_report_updated_at": regime_snapshot.get("report_updated_at_utc"),
                    "regime_evidence_sha256": regime_snapshot.get("evidence_sha256"),
                    "regime_snapshot": dict(regime_snapshot),
                    "attribution": attribution,
                    "analysis_scope_match": attribution.get("analysis_scope_match"),
                    "execution_scope_match": attribution.get("execution_scope_match"),
                    "execution_cost_eligible": False,
                    "net_performance_eligible": False,
                    "candidate_effect": "NONE",
                    "strategy_rules_modified": False,
                    "confirmation_gate_bypassed": False,
                    "risk_gate_bypassed": False,
                    "execution_enabled": False,
                    "orders_placed": False,
                    "previous_event_sha256": previous,
                }
                event["event_sha256"] = _sha256(_canonical(event))
                handle.seek(0, os.SEEK_END)
                handle.write(json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
                previous = event["event_sha256"]
                locked_seen.add(cost_hash)
                locked_rows.append(event)
                new_events += 1
            handle.seek(0)
            attribution_bytes = handle.read().encode("utf-8")
            attribution_hash = _sha256(attribution_bytes)
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    all_attributions = [
        row.get("attribution", {})
        for row in locked_rows
        if row.get("event_type") == "REPORT_ONLY_REGIME_COST_ATTRIBUTION"
    ]
    descriptive = summarize_regime_cost_context(all_attributions)
    summary: dict[str, Any] = {
        "schema": "hes_gateio_regime_cost_context_batch_summary_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "attribution_events": len(all_attributions),
        "new_events_appended": new_events,
        "attribution_journal_sha256": attribution_hash,
        "source_scheduled_journal_sha256": source_hash,
        "unattributed_cost_events_without_snapshot": valid_spot_without_snapshot,
        "regime_summaries": descriptive["regime_summaries"],
        "source": descriptive["source"],
        "expected_execution_scope": descriptive["expected_execution_scope"],
        "execution_scope_match": False,
        "net_performance_eligible": False,
        "strategy_rules_modified": False,
        "candidate_effect": "NONE",
        "execution_enabled": False,
        "orders_placed": False,
    }
    summary["summary_sha256"] = _sha256(_canonical(summary))
    _atomic_json(summary_path, summary)
    evidence_manifest_path = root / "manifest.json"
    if evidence_manifest_path.is_file():
        manifest_lock_path = root / "evidence_manifest.lock"
        with manifest_lock_path.open("a+", encoding="utf-8") as manifest_lock:
            os.chmod(manifest_lock_path, 0o600)
            fcntl.flock(manifest_lock.fileno(), fcntl.LOCK_EX)
            try:
                evidence_manifest = json.loads(evidence_manifest_path.read_text(encoding="utf-8"))
                evidence_manifest["latest_regime_cost_context_summary"] = {
                    "path": summary_path.name,
                    "sha256": _sha256(summary_path.read_bytes()),
                    "summary_sha256": summary["summary_sha256"],
                    "attribution_journal_sha256": attribution_hash,
                    "source_scheduled_journal_sha256": source_hash,
                    "attribution_events": len(all_attributions),
                    "generated_at_utc": summary["generated_at_utc"],
                }
                _atomic_json(evidence_manifest_path, evidence_manifest)
            finally:
                fcntl.flock(manifest_lock.fileno(), fcntl.LOCK_UN)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    print(json.dumps(build_regime_cost_context(args.root), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
