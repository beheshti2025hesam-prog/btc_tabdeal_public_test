"""Append-only research Journal Writer v1.

This writer serializes explicit lifecycle facts; it does not infer adapter gates,
strategy decisions, structural anchors, or trading authority. Every candidate
must be supplied with a complete gate trace and an explicit terminal outcome.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from research.historical_replay_journal_validator_v1 import (
    GENESIS_SHA256, SCHEMA_VERSION, canonical_sha256, validate_journal_v1,
)

TERMINAL_TYPES = {"EXIT_RESOLVED", "CENSORED", "CLOSED_NO_ENTRY", "ERROR"}
TERMINAL_BUCKETS = (
    "EXIT_RESOLVED", "CENSORED_PRE_ENTRY", "CENSORED_POST_ENTRY",
    "CLOSED_NO_ENTRY", "ERROR_PRE_ENTRY", "ERROR_POST_ENTRY",
)


class JournalWriterError(ValueError):
    """Raised when a writer operation violates the explicit Journal contract."""


def _object(value: Any, code: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise JournalWriterError(code)
    return dict(value)


class ReplayJournalWriterV1:
    """Write one immutable JSONL run; existing paths are never overwritten.

    The file is created exclusively and each sealed record is flushed and fsynced.
    RUN_COMPLETED is written only after the independent validator accepts the
    complete in-memory chain. No trading/execution API is imported or exposed.
    """

    def __init__(
        self, *, path: str | os.PathLike[str], run_id: str,
        gate_manifest: Sequence[Mapping[str, Any]],
        run_metadata: Mapping[str, Any] | None = None,
        split_exit_close_policy: Mapping[str, Any] | None = None,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        if not isinstance(run_id, str) or not run_id or run_id.strip() != run_id:
            raise JournalWriterError("JOURNAL_WRITER_RUN_ID_INVALID")
        if not isinstance(gate_manifest, Sequence) or isinstance(gate_manifest, (str, bytes)):
            raise JournalWriterError("JOURNAL_WRITER_GATE_MANIFEST_INVALID")
        self.path = Path(path)
        self.run_id = run_id
        self.gate_manifest = [dict(x) for x in gate_manifest]
        self.run_manifest: dict[str, Any] = {
            "run_id": run_id, "journal_schema_version": SCHEMA_VERSION,
            "gate_manifest": self.gate_manifest,
        }
        if split_exit_close_policy is not None:
            self.run_manifest["split_exit_close_policy"] = dict(split_exit_close_policy)
        self._clock_ms = clock_ms or (lambda: __import__("time").time_ns() // 1_000_000)
        self.records: list[dict[str, Any]] = []
        self._completed = False
        self._last_recorded_at = -1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        self._fd = os.open(self.path, flags, 0o600)
        try:
            payload = {"run_id": run_id, "gate_manifest": self.gate_manifest}
            if split_exit_close_policy is not None:
                payload["split_exit_close_policy"] = dict(split_exit_close_policy)
            if run_metadata is not None:
                payload["run_metadata"] = _object(run_metadata, "JOURNAL_WRITER_RUN_METADATA_INVALID")
            self._append_record("RUN_STARTED", event_time_ms=self._now(), payload=payload)
        except Exception:
            os.close(self._fd)
            self._fd = -1
            raise

    def _now(self) -> int:
        value = self._clock_ms()
        if type(value) is not int or value < 0:
            raise JournalWriterError("JOURNAL_WRITER_CLOCK_INVALID")
        return value

    def _seal_record(
        self, record_type: str, *, event_time_ms: int,
        payload: Mapping[str, Any], candidate_event_id: str | None = None,
        market_ref: Mapping[str, Any] | None = None,
        identity_refs: Mapping[str, Any] | None = None,
        source_ref: Mapping[str, Any] | None = None,
        decision_ref: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if type(event_time_ms) is not int or event_time_ms < 0:
            raise JournalWriterError("JOURNAL_WRITER_EVENT_TIME_INVALID")
        recorded_at = max(self._now(), self._last_recorded_at)
        seq = len(self.records)
        previous = self.records[-1]["integrity"]["record_sha256"] if self.records else GENESIS_SHA256
        body = {
            "journal_schema_version": SCHEMA_VERSION,
            "record_id": f"{self.run_id}:{seq:012d}",
            "run_id": self.run_id, "candidate_event_id": candidate_event_id,
            "record_type": record_type, "event_time_ms": event_time_ms,
            "recorded_at_ms": recorded_at, "sequence_no": seq,
            "market_ref": dict(market_ref or {}),
            "identity_refs": dict(identity_refs or {}),
            "source_ref": dict(source_ref or {}),
            "decision_ref": dict(decision_ref or {}),
            "payload": dict(payload), "provenance": dict(provenance or {}),
            "integrity": {
                "canonical_payload_sha256": canonical_sha256(dict(payload)),
                "previous_record_sha256": previous,
            },
        }
        body["integrity"]["record_sha256"] = canonical_sha256(body)
        return body

    def _write_line(self, row: Mapping[str, Any]) -> None:
        data = (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                           allow_nan=False) + "\n").encode("utf-8")
        view = memoryview(data)
        while view:
            written = os.write(self._fd, view)
            if written <= 0:
                raise OSError("JOURNAL_WRITER_SHORT_WRITE")
            view = view[written:]
        os.fsync(self._fd)

    def _append_record(self, record_type: str, **kwargs: Any) -> dict[str, Any]:
        if self._completed or self._fd < 0:
            raise JournalWriterError("JOURNAL_WRITER_CLOSED")
        row = self._seal_record(record_type, **kwargs)
        self._write_line(row)
        self.records.append(row)
        self._last_recorded_at = row["recorded_at_ms"]
        return row

    def record_candidate(
        self, *, candidate_event_id: str, event_time_ms: int,
        observed_facts: Mapping[str, Any], disposition: str,
        gates: Sequence[Mapping[str, Any]], terminal_type: str,
        terminal_payload: Mapping[str, Any],
        identity_refs: Mapping[str, Any] | None = None,
        market_ref: Mapping[str, Any] | None = None,
        source_ref: Mapping[str, Any] | None = None,
        decision_ref: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | None = None,
        entry: Mapping[str, Any] | None = None,
    ) -> None:
        """Append one complete lifecycle from explicit source facts.

        gates must contain exactly one row for every manifest gate in order.
        NOT_EVALUATED requires a reason. No status is inferred from disposition.
        """
        if self._completed:
            raise JournalWriterError("JOURNAL_WRITER_CLOSED")
        if not isinstance(candidate_event_id, str) or not candidate_event_id:
            raise JournalWriterError("JOURNAL_WRITER_CANDIDATE_ID_REQUIRED")
        if disposition not in {"REJECTED", "NO_TRADE", "ENTRY_AUTHORIZED",
                               "ENTRY_NOT_ELIGIBLE", "ERROR"}:
            raise JournalWriterError("JOURNAL_WRITER_DISPOSITION_INVALID")
        if terminal_type not in TERMINAL_TYPES:
            raise JournalWriterError("JOURNAL_WRITER_TERMINAL_INVALID")
        if not isinstance(gates, Sequence) or isinstance(gates, (str, bytes)):
            raise JournalWriterError("JOURNAL_WRITER_GATES_INVALID")
        if len(gates) != len(self.gate_manifest):
            raise JournalWriterError("JOURNAL_WRITER_GATE_COVERAGE_INVALID")
        refs = dict(identity_refs or {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None, "structural_opportunity_id": None,
        })
        if refs.get("identity_status") not in {"RESOLVED", "UNRESOLVED"}:
            raise JournalWriterError("JOURNAL_WRITER_IDENTITY_STATUS_INVALID")
        if refs.get("identity_status") == "UNRESOLVED" and (
            refs.get("market_structure_id") is not None
            or refs.get("structural_opportunity_id") is not None
        ):
            raise JournalWriterError("JOURNAL_WRITER_PARTIAL_ID_FORBIDDEN")
        common = {
            "candidate_event_id": candidate_event_id, "market_ref": market_ref,
            "identity_refs": refs, "source_ref": source_ref,
            "decision_ref": decision_ref, "provenance": provenance,
        }
        self._append_record(
            "CANDIDATE_OBSERVED", event_time_ms=event_time_ms,
            payload={"observed_facts": _object(observed_facts, "JOURNAL_WRITER_OBSERVED_FACTS_INVALID")},
            **common,
        )
        if refs.get("identity_status") == "UNRESOLVED":
            self._append_record(
                "IDENTITY_UNRESOLVED", event_time_ms=event_time_ms,
                payload={"reason_codes": ["STRUCTURAL_ANCHORS_NOT_FROZEN"]}, **common,
            )
        for ordinal, (gate, declared) in enumerate(zip(gates, self.gate_manifest)):
            gate = _object(gate, "JOURNAL_WRITER_GATE_INVALID")
            if gate.get("gate_id") != declared.get("gate_id"):
                raise JournalWriterError("JOURNAL_WRITER_GATE_ORDER_OR_ID_MISMATCH")
            status = gate.get("status")
            payload = {
                "gate_id": declared["gate_id"], "gate_version": declared["gate_version"],
                "ordinal": ordinal, "status": status,
                "reason_codes": list(gate.get("reason_codes", [])),
                "evidence_refs": list(gate.get("evidence_refs", [])),
            }
            if status == "NOT_EVALUATED":
                payload["not_evaluated_reason"] = gate.get("not_evaluated_reason")
            self._append_record("GATE_EVALUATED", event_time_ms=event_time_ms,
                                payload=payload, **common)
        self._append_record("DECISION_FINALIZED", event_time_ms=event_time_ms,
                            payload={"disposition": disposition}, **common)
        if disposition == "ENTRY_AUTHORIZED":
            if not isinstance(entry, Mapping):
                raise JournalWriterError("JOURNAL_WRITER_ENTRY_DETAILS_REQUIRED")
            entry = dict(entry)
            entry_time = entry.get("entry_time_ms")
            if type(entry_time) is not int or entry_time < event_time_ms:
                raise JournalWriterError("JOURNAL_WRITER_ENTRY_TIME_INVALID")
            self._append_record(
                "ENTRY_SCHEDULED", event_time_ms=event_time_ms,
                payload={"entry_time_ms": entry_time, "details": entry.get("schedule", {})},
                **common,
            )
            self._append_record(
                "ENTRY_RECORDED", event_time_ms=entry_time,
                payload=dict(entry.get("record", {})), **common,
            )
            if terminal_type not in {"EXIT_RESOLVED", "CENSORED", "ERROR"}:
                raise JournalWriterError("JOURNAL_WRITER_ENTERED_TERMINAL_INVALID")
        else:
            if entry is not None:
                raise JournalWriterError("JOURNAL_WRITER_ENTRY_WITHOUT_AUTHORIZATION")
            if terminal_type == "CLOSED_NO_ENTRY" and disposition not in {
                "REJECTED", "NO_TRADE", "ENTRY_NOT_ELIGIBLE"
            }:
                raise JournalWriterError("JOURNAL_WRITER_NO_ENTRY_DISPOSITION_INVALID")
            if terminal_type == "CENSORED" and disposition != "ENTRY_NOT_ELIGIBLE":
                raise JournalWriterError("JOURNAL_WRITER_PRE_ENTRY_CENSOR_DISPOSITION_INVALID")
        self._append_record(
            terminal_type, event_time_ms=int(terminal_payload.get("event_time_ms", event_time_ms)),
            payload={k: v for k, v in terminal_payload.items() if k != "event_time_ms"},
            **common,
        )

    def complete(self, *, event_time_ms: int,
                 summary: Mapping[str, Any] | None = None) -> dict[str, Any]:
        if self._completed or self._fd < 0:
            raise JournalWriterError("JOURNAL_WRITER_CLOSED")
        observed_ids = {
            row["candidate_event_id"] for row in self.records
            if row["record_type"] == "CANDIDATE_OBSERVED"
        }
        entered_ids = {
            row["candidate_event_id"] for row in self.records
            if row["record_type"] == "ENTRY_RECORDED"
        }
        gate_count = sum(row["record_type"] == "GATE_EVALUATED" for row in self.records)
        terminals = {key: 0 for key in TERMINAL_BUCKETS}
        for cid in observed_ids:
            rows = [r for r in self.records if r.get("candidate_event_id") == cid]
            terminal = next((r for r in rows if r["record_type"] in TERMINAL_TYPES), None)
            if terminal is None:
                raise JournalWriterError("JOURNAL_WRITER_CANDIDATE_NOT_TERMINAL")
            entered = cid in entered_ids
            kind = terminal["record_type"]
            bucket = (
                "EXIT_RESOLVED" if kind == "EXIT_RESOLVED" else
                "CLOSED_NO_ENTRY" if kind == "CLOSED_NO_ENTRY" else
                "CENSORED_POST_ENTRY" if kind == "CENSORED" and entered else
                "CENSORED_PRE_ENTRY" if kind == "CENSORED" else
                "ERROR_POST_ENTRY" if entered else "ERROR_PRE_ENTRY"
            )
            terminals[bucket] += 1
        root = self.records[-1]["integrity"]["record_sha256"]
        payload = {
            "candidate_count": len(observed_ids), "entered_count": len(entered_ids),
            "gate_record_count": gate_count, "terminal_counts": terminals,
            "integrity_root_sha256": root,
        }
        if summary is not None:
            payload["summary"] = _object(summary, "JOURNAL_WRITER_SUMMARY_INVALID")
        final = self._seal_record(
            "RUN_COMPLETED", event_time_ms=event_time_ms,
            candidate_event_id=None, payload=payload,
        )
        result = validate_journal_v1([*self.records, final], run_manifest=self.run_manifest)
        self._write_line(final)
        self.records.append(final)
        self._last_recorded_at = final["recorded_at_ms"]
        self._completed = True
        os.close(self._fd)
        self._fd = -1
        return result

    def close(self) -> None:
        """Close the descriptor; an incomplete run remains explicitly incomplete."""
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> "ReplayJournalWriterV1":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
