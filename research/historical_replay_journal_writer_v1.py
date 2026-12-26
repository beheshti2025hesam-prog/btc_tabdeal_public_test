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


def _fsync_directory(path: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_jsonl_record(
    fd: int, row: Mapping[str, Any], error_code: str, *, sync: bool = True,
) -> None:
    data = (json.dumps(row, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError(error_code)
        view = view[written:]
    if sync:
        os.fsync(fd)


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
            _fsync_directory(self.path.parent)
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
        _write_jsonl_record(self._fd, row, "JOURNAL_WRITER_SHORT_WRITE")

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


# Journal v2 extends this existing append-only writer foundation.  The v1 API
# remains stable for its existing callers; v2 records are reconciled from source
# events and validated by the independent v2 validator before RUN_COMPLETED.
from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256 as JOURNAL_V2_GENESIS_SHA256,
    SCHEMA_VERSION as JOURNAL_V2_SCHEMA_VERSION,
    VALIDATOR_ID as JOURNAL_V2_VALIDATOR_ID,
    canonical_sha256 as journal_v2_canonical_sha256,
    occurrence_key_v2,
    validate_journal_v2,
)


def build_journal_v2_run_manifest(
    *, run_id: str, adapter_gate_manifest: Mapping[str, Any],
    selection_manifest_sha256: str, selected_decision_candle_ids: Sequence[str],
) -> dict[str, Any]:
    """Freeze the v2 occurrence selection and source gate manifest for one split."""
    source = _object(adapter_gate_manifest, "JOURNAL_V2_SOURCE_MANIFEST_INVALID")
    ids = list(selected_decision_candle_ids)
    if (not isinstance(run_id, str) or not run_id or not ids
            or any(not isinstance(value, str) or not value for value in ids)
            or len(ids) != len(set(ids))):
        raise JournalWriterError("JOURNAL_V2_SELECTION_ROWS_INVALID")
    if (not isinstance(selection_manifest_sha256, str)
            or len(selection_manifest_sha256) != 64
            or any(char not in "0123456789abcdef" for char in selection_manifest_sha256)):
        raise JournalWriterError("JOURNAL_V2_SELECTION_HASH_INVALID")
    selected = [{
        "decision_candle_id": candle_id,
        "evaluation_ordinal": ordinal,
        "occurrence_key": occurrence_key_v2(
            run_id=run_id, adapter_id=source["adapter_id"],
            adapter_version=source["adapter_version"],
            decision_candle_id=candle_id, evaluation_ordinal=ordinal,
        ),
    } for ordinal, candle_id in enumerate(ids)]
    gates = []
    for entry in source["entries"]:
        gate = {
            "check_id": entry["check_id"],
            "check_version": entry["check_version"],
            "ordinal": entry["ordinal"],
            "provenance_namespace": entry["provenance_namespace"],
            "conditional": entry["conditional"],
            "cardinality": entry["cardinality"],
        }
        if entry["cardinality"] == "MANY":
            gate["loop_id"] = entry["loop_id"]
            gate["loop_index_order"] = entry["loop_index_order"]
        gates.append(gate)
    body = {
        "run_id": run_id,
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "validator_id": JOURNAL_V2_VALIDATOR_ID,
        "adapter_id": source["adapter_id"],
        "adapter_version": source["adapter_version"],
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": selection_manifest_sha256,
        "selected_occurrences": selected,
        "gate_manifest": gates,
    }
    return {**body, "manifest_sha256": journal_v2_canonical_sha256(body)}


class _JsonlRecordSequence(Sequence[Mapping[str, Any]]):
    """Disk-backed immutable JSONL sequence with compact byte-offset indexing.

    The validator needs repeatable iteration and first/last/slice access. This
    sequence keeps only integer offsets in memory and decodes one record at a
    time, so read-back does not retain a second full copy of a large Journal.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)
        self._offsets: list[int] = []
        offset = 0
        with self._path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    raise JournalWriterError("JOURNAL_V2_WRITER_TRAILING_PARTIAL_RECORD")
                self._offsets.append(offset)
                offset += len(line)
        if not self._offsets:
            raise JournalWriterError("JOURNAL_V2_RECORDS_EMPTY_OR_INVALID")

    def __len__(self) -> int:
        return len(self._offsets)

    def _read_at(self, index: int) -> Mapping[str, Any]:
        with self._path.open("rb") as stream:
            stream.seek(self._offsets[index])
            line = stream.readline()
        try:
            value = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise JournalWriterError("JOURNAL_V2_WRITER_READBACK_INVALID_JSON") from exc
        if not isinstance(value, Mapping):
            raise JournalWriterError("JOURNAL_V2_RECORD_NOT_OBJECT")
        return value

    def __getitem__(self, index: int | slice) -> Any:
        if isinstance(index, slice):
            indices = range(*index.indices(len(self)))
            return (self._read_at(i) for i in indices)
        if index < 0:
            index += len(self)
        if index < 0 or index >= len(self):
            raise IndexError(index)
        return self._read_at(index)

    def __iter__(self):
        with self._path.open("rb") as stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise JournalWriterError("JOURNAL_V2_WRITER_READBACK_INVALID_JSON") from exc
                if not isinstance(value, Mapping):
                    raise JournalWriterError("JOURNAL_V2_RECORD_NOT_OBJECT")
                yield value


class ReplayJournalWriterV2(ReplayJournalWriterV1):
    """Append-only durable writer for Reconciler-backed Journal v2 occurrences.

    It re-runs source-event reconciliation before persisting gate rows. Every
    occurrence in the frozen run selection must be observed and finalized once.
    An interrupted run is deliberately left incomplete and is never auto-sealed.
    """

    def __init__(
        self, *, path: str | os.PathLike[str], run_manifest: Mapping[str, Any],
        started_at_event_time_s: int,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        manifest = _object(run_manifest, "JOURNAL_V2_WRITER_MANIFEST_INVALID")
        if manifest.get("journal_schema_version") != JOURNAL_V2_SCHEMA_VERSION:
            raise JournalWriterError("JOURNAL_V2_WRITER_SCHEMA_INVALID")
        if manifest.get("validator_id") != JOURNAL_V2_VALIDATOR_ID:
            raise JournalWriterError("JOURNAL_V2_WRITER_VALIDATOR_ID_INVALID")
        if manifest.get("manifest_sha256") != journal_v2_canonical_sha256({
            k: v for k, v in manifest.items() if k != "manifest_sha256"
        }):
            raise JournalWriterError("JOURNAL_V2_WRITER_MANIFEST_HASH_INVALID")
        if type(started_at_event_time_s) is not int or started_at_event_time_s < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_START_TIME_INVALID")
        selected = manifest.get("selected_occurrences")
        gates = manifest.get("gate_manifest")
        if not isinstance(selected, list) or not selected:
            raise JournalWriterError("JOURNAL_V2_WRITER_SELECTION_REQUIRED")
        if not isinstance(gates, list) or not gates:
            raise JournalWriterError("JOURNAL_V2_WRITER_GATE_MANIFEST_REQUIRED")
        self.path = Path(path)
        self.run_manifest = manifest
        self.run_id = manifest["run_id"]
        self.records: list[dict[str, Any]] = []
        self._clock_ms = clock_ms or (lambda: __import__("time").time_ns() // 1_000_000)
        self._last_recorded_at = -1
        self._completed = False
        self._observed: set[str] = set()
        self._candidate_count = 0
        self._gate_record_count = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        self._fd = os.open(self.path, flags, 0o600)
        try:
            _fsync_directory(self.path.parent)
            self._append_v2_record(
                "RUN_STARTED", event_time_s=started_at_event_time_s,
                payload={"run_manifest_sha256": journal_v2_canonical_sha256(manifest)},
            )
        except Exception:
            os.close(self._fd)
            self._fd = -1
            raise

    def _append_v2_record(
        self, record_type: str, *, event_time_s: int,
        payload: Mapping[str, Any], candidate_event_id: str | None = None,
        identity_refs: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._completed or self._fd < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_CLOSED")
        if type(event_time_s) is not int or event_time_s < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_EVENT_TIME_INVALID")
        recorded_at = self._clock_ms()
        if type(recorded_at) is not int or recorded_at < self._last_recorded_at:
            raise JournalWriterError("JOURNAL_V2_WRITER_CLOCK_INVALID")
        previous = (
            self.records[-1]["integrity"]["record_sha256"]
            if self.records else JOURNAL_V2_GENESIS_SHA256
        )
        row = {
            "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
            "record_id": f"{self.run_id}:{len(self.records):012d}",
            "run_id": self.run_id,
            "candidate_event_id": candidate_event_id,
            "record_type": record_type,
            "event_time_ms": event_time_s * 1000,
            "recorded_at_ms": recorded_at,
            "sequence_no": len(self.records),
            "identity_refs": dict(identity_refs or {
                "identity_status": "UNRESOLVED",
                "market_structure_id": None,
                "structural_opportunity_id": None,
            }),
            "provenance": dict(provenance or {}),
            "payload": dict(payload),
            "integrity": {
                "canonical_payload_sha256": journal_v2_canonical_sha256(dict(payload)),
                "previous_record_sha256": previous,
            },
        }
        row["integrity"]["record_sha256"] = journal_v2_canonical_sha256(row)
        _write_jsonl_record(
            self._fd, row, "JOURNAL_V2_WRITER_SHORT_WRITE", sync=False,
        )
        self.records.append(row)
        self._last_recorded_at = recorded_at
        return row

    def record_occurrence(
        self, *, event: Mapping[str, Any], source_events: Sequence[Mapping[str, Any]],
        adapter_gate_manifest: Mapping[str, Any],
        identity_refs: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | None = None,
        lifecycle_events: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        """Reconcile source trace events and persist one occurrence plus its outcome lifecycle."""
        if self._completed or self._fd < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_CLOSED")
        event = _object(event, "JOURNAL_V2_WRITER_EVENT_INVALID")
        source = [dict(x) for x in source_events]
        source_manifest = _object(adapter_gate_manifest, "JOURNAL_V2_WRITER_SOURCE_MANIFEST_INVALID")
        if not source:
            raise JournalWriterError("JOURNAL_V2_WRITER_SOURCE_EVENTS_REQUIRED")
        adapter_id = self.run_manifest["adapter_id"]
        adapter_version = self.run_manifest["adapter_version"]
        if (source_manifest.get("adapter_id") != adapter_id
                or source_manifest.get("adapter_version") != adapter_version):
            raise JournalWriterError("JOURNAL_V2_WRITER_ADAPTER_IDENTITY_MISMATCH")
        candle_id = event.get("decision_candle_id")
        ordinal = event.get("evaluation_ordinal")
        occurrence_key = event.get("candidate_occurrence_key")
        if not isinstance(candle_id, str) or type(ordinal) is not int or ordinal < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_OCCURRENCE_IDENTITY_INVALID")
        expected_key = occurrence_key_v2(
            run_id=self.run_id, adapter_id=adapter_id, adapter_version=adapter_version,
            decision_candle_id=candle_id, evaluation_ordinal=ordinal,
        )
        if occurrence_key != expected_key:
            raise JournalWriterError("JOURNAL_V2_WRITER_OCCURRENCE_KEY_MISMATCH")
        selected = {
            row["occurrence_key"]: row for row in self.run_manifest["selected_occurrences"]
        }
        if occurrence_key not in selected or occurrence_key in self._observed:
            raise JournalWriterError("JOURNAL_V2_WRITER_OCCURRENCE_UNDECLARED_OR_DUPLICATE")
        selected_row = selected[occurrence_key]
        if (selected_row.get("decision_candle_id") != candle_id
                or selected_row.get("evaluation_ordinal") != ordinal):
            raise JournalWriterError("JOURNAL_V2_WRITER_SELECTION_BINDING_MISMATCH")
        selection_hash = event.get("evaluation_selection_manifest_sha256")
        if selection_hash != self.run_manifest["selection_manifest_sha256"]:
            raise JournalWriterError("JOURNAL_V2_WRITER_SELECTION_HASH_MISMATCH")
        event_type = event.get("event_type")
        disposition_map = {
            "NO_TRADE": "NO_TRADE",
            "REJECTED": "REJECTED",
            "DATA_EXCLUDED": "DATA_EXCLUDED",
            "CANDIDATE": "CANDIDATE_EMITTED",
            "CENSORED": "CENSORED",
        }
        if event_type not in disposition_map:
            raise JournalWriterError("JOURNAL_V2_WRITER_SOURCE_DISPOSITION_UNSUPPORTED")
        disposition = disposition_map[event_type]
        final_time = event.get("event_time")
        if type(final_time) is not int or final_time < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_FINAL_TIME_INVALID")
        if disposition == "CANDIDATE_EMITTED":
            candidate_id = event.get("candidate_event_id")
            if not isinstance(candidate_id, str) or not candidate_id:
                raise JournalWriterError("JOURNAL_V2_WRITER_CANDIDATE_ID_REQUIRED")
        if disposition == "CENSORED" and (
            event.get("canonical_censor_class") not in
            {"SPLIT_BOUNDARY", "DATA_END", "INVALID_FUTURE_DATA", "OTHER"}
            or not event.get("reason_code")
        ):
            raise JournalWriterError("JOURNAL_V2_WRITER_CENSOR_PROVENANCE_REQUIRED")
        lifecycle = [dict(row) for row in lifecycle_events]
        if disposition == "CANDIDATE_EMITTED":
            types = [row.get("event_type") for row in lifecycle]
            if (types.count("ENTRY") != 1
                    or sum(kind in {"RESOLVED", "CENSORED"} for kind in types) != 1
                    or any(kind not in {"ENTRY", "RESOLVED", "CENSORED"} for kind in types)):
                raise JournalWriterError("JOURNAL_V2_WRITER_CANDIDATE_LIFECYCLE_INCOMPLETE")
            if any(row.get("candidate_event_id") != candidate_id for row in lifecycle):
                raise JournalWriterError("JOURNAL_V2_WRITER_CANDIDATE_LIFECYCLE_ID_MISMATCH")
            lifecycle_times = [row.get("event_time") for row in lifecycle]
            if (any(type(stamp) is not int or stamp < final_time for stamp in lifecycle_times)
                    or lifecycle_times != sorted(lifecycle_times)):
                raise JournalWriterError("JOURNAL_V2_WRITER_CANDIDATE_LIFECYCLE_TIME_INVALID")
            if any(
                row.get("event_type") == "CENSORED"
                and (
                    not row.get("reason_code")
                    or row.get("canonical_censor_class") not in
                    {"SPLIT_BOUNDARY", "DATA_END", "INVALID_FUTURE_DATA", "OTHER"}
                )
                for row in lifecycle
            ):
                raise JournalWriterError("JOURNAL_V2_WRITER_CENSOR_PROVENANCE_REQUIRED")
        elif lifecycle:
            raise JournalWriterError("JOURNAL_V2_WRITER_LIFECYCLE_WITHOUT_CANDIDATE")

        from research.sde_replay_gate_reconciler_v1 import reconcile_source_events
        source_time = source[0].get("source_event_time_s")
        if type(source_time) is not int or source_time < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_SOURCE_TIME_INVALID")
        envelope = {
            "reconciliation_contract": "hes.replay_gate_reconciliation.v1",
            "adapter_id": adapter_id,
            "adapter_version": adapter_version,
            "manifest_version": source_manifest.get("manifest_version"),
            "manifest_sha256": journal_v2_canonical_sha256(source_manifest),
            "occurrence_key": occurrence_key,
            "decision_candle_id": candle_id,
            "evaluation_ordinal": ordinal,
            "source_event_time_s": source_time,
        }
        reconciled = reconcile_source_events(
            source, manifest=source_manifest, envelope=envelope,
        )
        if reconciled.get("valid") is not True:
            raise JournalWriterError("JOURNAL_V2_WRITER_RECONCILIATION_NOT_VALID")
        gate_rows = reconciled.get("journal_gate_rows")
        if not isinstance(gate_rows, list) or not gate_rows:
            raise JournalWriterError("JOURNAL_V2_WRITER_RECONCILED_GATES_REQUIRED")
        expected_gates = self.run_manifest["gate_manifest"]
        if len(expected_gates) != len(source_manifest.get("entries", [])):
            raise JournalWriterError("JOURNAL_V2_WRITER_GATE_MANIFEST_CARDINALITY_MISMATCH")
        for spec, source_spec in zip(expected_gates, source_manifest["entries"]):
            if (spec.get("check_id") != source_spec.get("check_id")
                    or spec.get("check_version") != source_spec.get("check_version")
                    or spec.get("ordinal") != source_spec.get("ordinal")
                    or spec.get("provenance_namespace") != source_spec.get("provenance_namespace")
                    or spec.get("conditional") != source_spec.get("conditional")
                    or spec.get("cardinality", "ONE") != source_spec.get("cardinality", "ONE")
                    or spec.get("loop_id") != source_spec.get("loop_id")
                    or spec.get("loop_index_order") != source_spec.get("loop_index_order")):
                raise JournalWriterError("JOURNAL_V2_WRITER_GATE_MANIFEST_MISMATCH")

        ref = dict(identity_refs or {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None,
            "structural_opportunity_id": None,
        })
        proof_by_id = {row["event_id"]: row for row in source}
        self._append_v2_record(
            "OCCURRENCE_OBSERVED", event_time_s=source_time,
            payload={
                "occurrence_key": occurrence_key,
                "evaluation_ordinal": ordinal,
                "decision_candle_id": candle_id,
                "selection_manifest_sha256": selection_hash,
                "candidate_event_id": None,
                "source_event_time_s": source_time,
            }, identity_refs=ref, provenance=provenance,
        )
        for gate in gate_rows:
            payload = {
                "occurrence_key": occurrence_key,
                "check_id": gate["check_id"],
                "check_version": gate["check_version"],
                "ordinal": gate["ordinal"],
                "provenance_namespace": gate["provenance_namespace"],
                "status": gate["status"],
                "source_trace_ref": gate["source_trace_ref"],
                "source_evaluation_ordinal": gate["source_evaluation_ordinal"],
                "input_evidence_sha256": gate["input_evidence_sha256"],
                "source_event_time_s": gate["source_event_time_s"],
            }
            if "source_loop_index" in gate:
                payload["source_loop_index"] = gate["source_loop_index"]
            if gate["status"] == "NOT_EVALUATED":
                proof = proof_by_id.get(gate["source_trace_ref"])
                if proof is None:
                    raise JournalWriterError("JOURNAL_V2_WRITER_ABSENCE_PROOF_MISSING")
                if proof.get("event_type") == "BRANCH_DECIDED":
                    payload["not_evaluated_reason"] = "BRANCH_NOT_ENTERED:" + str(proof.get("branch_id", "UNKNOWN"))
                elif proof.get("event_type") == "LOOP_BOUNDARY":
                    payload["not_evaluated_reason"] = "SHORT_CIRCUITED_BY:" + str(proof.get("loop_id", "SOURCE_LOOP"))
                else:
                    raise JournalWriterError("JOURNAL_V2_WRITER_ABSENCE_PROOF_TYPE_UNSUPPORTED")
            if gate["status"] == "NOT_APPLICABLE":
                payload["not_applicable_reason"] = gate["not_applicable_reason"]
            self._append_v2_record(
                "GATE_EVALUATED", event_time_s=gate["source_event_time_s"],
                payload=payload, identity_refs=ref, provenance=provenance,
            )
            self._gate_record_count += 1

        candidate_id = event.get("candidate_event_id") if disposition == "CANDIDATE_EMITTED" else None
        if disposition == "CANDIDATE_EMITTED":
            self._append_v2_record(
                "CANDIDATE_OBSERVED", event_time_s=event["event_time"],
                payload={"occurrence_key": occurrence_key, "source_event_time_s": event["event_time"]},
                candidate_event_id=candidate_id, identity_refs=ref, provenance=provenance,
            )
            self._candidate_count += 1
        final_payload = {
            "occurrence_key": occurrence_key,
            "disposition": disposition,
            "decision_authority": "ADAPTER_REPLAY_SIMULATION",
            "mother_decision": "NOT_PRESENT",
            "candidate_event_id": candidate_id,
            "source_event_type": event_type,
            "source_reason_code": event.get("reason_code") or "NONE",
            "source_event_time_s": event["event_time"],
        }
        if disposition == "CENSORED":
            final_payload["canonical_censor_class"] = event["canonical_censor_class"]
            final_payload["source_censor_reason"] = event["reason_code"]
        if final_time < source_time:
            raise JournalWriterError("JOURNAL_V2_WRITER_FINAL_TIME_INVALID")
        self._append_v2_record(
            "OCCURRENCE_FINALIZED", event_time_s=final_time,
            payload=final_payload, identity_refs=ref, provenance=provenance,
        )
        for lifecycle_event in lifecycle:
            lifecycle_type = lifecycle_event["event_type"]
            record_type = {
                "ENTRY": "ENTRY_SIMULATED",
                "RESOLVED": "EXIT_RESOLVED",
                "CENSORED": "CENSORED",
            }[lifecycle_type]
            lifecycle_time = lifecycle_event["event_time"]
            lifecycle_payload = {
                "occurrence_key": occurrence_key,
                "source_event_type": lifecycle_type,
                "source_event_time_s": lifecycle_time,
                "source_facts": lifecycle_event,
            }
            if lifecycle_type == "CENSORED":
                lifecycle_payload["canonical_censor_class"] = lifecycle_event["canonical_censor_class"]
                lifecycle_payload["source_censor_reason"] = lifecycle_event["reason_code"]
            self._append_v2_record(
                record_type, event_time_s=lifecycle_time,
                payload=lifecycle_payload,
                candidate_event_id=candidate_id, identity_refs=ref,
                provenance=provenance,
            )
        # One durable checkpoint per complete occurrence keeps the append-only
        # journal crash-detectable without forcing a filesystem journal commit
        # for every individual gate row. A crash mid-occurrence remains unsealed
        # and is rejected by read-back; completed occurrences are fsynced here.
        os.fsync(self._fd)
        self._observed.add(occurrence_key)
        return {
            "valid": True, "occurrence_key": occurrence_key,
            "gate_record_count": len(gate_rows), "disposition": disposition,
            "source_event_count": len(source),
            "reconciliation_contract": reconciled["contract"],
        }

    def complete(self, *, event_time_s: int) -> dict[str, Any]:
        if self._completed or self._fd < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_CLOSED")
        expected = {row["occurrence_key"] for row in self.run_manifest["selected_occurrences"]}
        if self._observed != expected:
            raise JournalWriterError("JOURNAL_V2_WRITER_OCCURRENCE_COVERAGE_INCOMPLETE")
        if type(event_time_s) is not int or event_time_s < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_COMPLETION_TIME_INVALID")
        root = self.records[-1]["integrity"]["record_sha256"]
        final = self._seal_v2_record(
            "RUN_COMPLETED", event_time_s=event_time_s,
            payload={
                "occurrence_count": len(self._observed),
                "candidate_count": self._candidate_count,
                "gate_record_count": self._gate_record_count,
                "integrity_root_sha256": root,
            },
        )
        result = validate_journal_v2([*self.records, final], run_manifest=self.run_manifest)
        self._write_v2_line(final)
        self.records.append(final)
        self._last_recorded_at = final["recorded_at_ms"]
        self._completed = True
        os.close(self._fd)
        self._fd = -1
        return result

    def _seal_v2_record(self, record_type: str, *, event_time_s: int,
                        payload: Mapping[str, Any]) -> dict[str, Any]:
        if type(event_time_s) is not int or event_time_s < 0:
            raise JournalWriterError("JOURNAL_V2_WRITER_EVENT_TIME_INVALID")
        recorded_at = self._clock_ms()
        if type(recorded_at) is not int or recorded_at < self._last_recorded_at:
            raise JournalWriterError("JOURNAL_V2_WRITER_CLOCK_INVALID")
        previous = self.records[-1]["integrity"]["record_sha256"]
        row = {
            "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
            "record_id": f"{self.run_id}:{len(self.records):012d}",
            "run_id": self.run_id, "candidate_event_id": None,
            "record_type": record_type, "event_time_ms": event_time_s * 1000,
            "recorded_at_ms": recorded_at, "sequence_no": len(self.records),
            "identity_refs": {
                "identity_status": "UNRESOLVED",
                "market_structure_id": None, "structural_opportunity_id": None,
            },
            "provenance": {}, "payload": dict(payload),
            "integrity": {
                "canonical_payload_sha256": journal_v2_canonical_sha256(dict(payload)),
                "previous_record_sha256": previous,
            },
        }
        row["integrity"]["record_sha256"] = journal_v2_canonical_sha256(row)
        return row

    def _write_v2_line(self, row: Mapping[str, Any]) -> None:
        _write_jsonl_record(self._fd, row, "JOURNAL_V2_WRITER_SHORT_WRITE")

    @staticmethod
    def read_back_validate(path: str | os.PathLike[str], *,
                           run_manifest: Mapping[str, Any]) -> dict[str, Any]:
        records = _JsonlRecordSequence(path)
        return validate_journal_v2(records, run_manifest=run_manifest)

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> "ReplayJournalWriterV2":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
