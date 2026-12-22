"""Independent, pure validator for the HES Historical Replay Journal v1.

This module validates journal structure and declared run-manifest invariants only.
It deliberately does not import adapters, strategies, market-data clients, or
execution code. Source-specific semantics still marked unresolved in the
Source-to-Contract Mapping are NOT certified by this validator.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = "hes.replay_journal.v1"
GENESIS_SHA256 = "0" * 64

RECORD_TYPES = frozenset({
    "RUN_STARTED", "CANDIDATE_OBSERVED", "GATE_EVALUATED",
    "DECISION_FINALIZED", "ENTRY_SCHEDULED", "ENTRY_RECORDED",
    "COOLDOWN_STARTED", "COOLDOWN_BLOCKED", "COOLDOWN_RELEASED",
    "EXIT_RESOLVED", "CENSORED", "IDENTITY_UNRESOLVED",
    "CLOSED_NO_ENTRY", "RUN_COMPLETED", "ERROR",
})
GATE_STATUSES = frozenset({
    "PASS", "FAIL", "VETO", "NOT_APPLICABLE", "NOT_EVALUATED", "ERROR",
})
DISPOSITIONS = frozenset({
    "REJECTED", "NO_TRADE", "ENTRY_AUTHORIZED", "ENTRY_NOT_ELIGIBLE", "ERROR",
})
TERMINAL_RECORD_TYPES = frozenset({"EXIT_RESOLVED", "CENSORED", "CLOSED_NO_ENTRY", "ERROR"})
CENSOR_REASONS = frozenset({
    "SPLIT_BOUNDARY", "DATA_END", "INVALID_FUTURE_DATA", "OTHER",
})


class JournalValidationError(ValueError):
    """Raised when a journal violates a frozen structural invariant."""


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical JSON used only for journal integrity (not strategy identity)."""
    try:
        text = json.dumps(
            value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise JournalValidationError("JOURNAL_CANONICAL_JSON_INVALID") from exc
    return text.encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def candidate_occurrence_key_v1(
    *,
    run_id: str,
    adapter_id: str,
    adapter_version: str,
    decision_candle_id: str,
    evaluation_ordinal: int,
) -> str:
    """Return a run-scoped occurrence key, never a structural opportunity ID.

    The caller must assign the zero-based ordinal from the selected chronological
    split rows before strategy, diagnostic, or outcome branches can discard an
    observation. No hypothesis, signal, outcome, PnL, or future-candle data is
    accepted by this API.
    """
    fields = {
        "run_id": run_id,
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "decision_candle_id": decision_candle_id,
    }
    for name, value in fields.items():
        _require(
            isinstance(value, str) and bool(value) and value.strip() == value,
            f"JOURNAL_OCCURRENCE_KEY_{name.upper()}_INVALID",
        )
    _require(
        _is_int(evaluation_ordinal) and evaluation_ordinal >= 0,
        "JOURNAL_OCCURRENCE_KEY_EVALUATION_ORDINAL_INVALID",
    )
    material = {
        "run_id": run_id,
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "decision_candle_id": decision_candle_id,
        "evaluation_ordinal": evaluation_ordinal,
    }
    return canonical_sha256(material)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise JournalValidationError(code)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _valid_sha(value: Any) -> bool:
    return (
        isinstance(value, str) and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _validate_decimal_string(value: Any, code: str) -> None:
    # No float conversion or tick-size rounding is performed. Lexical
    # canonicalization remains a separately unresolved contract decision.
    _require(isinstance(value, str) and value.strip() == value and value != "", code)
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        raise JournalValidationError(code) from None
    _require(number.is_finite(), code)


def _validate_record_envelope(record: Mapping[str, Any], index: int, run_id: str) -> None:
    _require(isinstance(record, Mapping), "JOURNAL_RECORD_NOT_OBJECT")
    _require(record.get("journal_schema_version") == SCHEMA_VERSION, "JOURNAL_SCHEMA_VERSION_INVALID")
    _require(record.get("run_id") == run_id, "JOURNAL_RUN_ID_MISMATCH")
    _require(_is_int(record.get("sequence_no")) and record["sequence_no"] == index,
             "JOURNAL_SEQUENCE_NOT_CONTIGUOUS")
    _require(isinstance(record.get("record_id"), str) and record["record_id"], "JOURNAL_RECORD_ID_REQUIRED")
    _require(record.get("record_type") in RECORD_TYPES, "JOURNAL_RECORD_TYPE_INVALID")
    _require(_is_int(record.get("event_time_ms")) and record["event_time_ms"] >= 0,
             "JOURNAL_EVENT_TIME_MS_INVALID")
    _require(_is_int(record.get("recorded_at_ms")) and record["recorded_at_ms"] >= 0,
             "JOURNAL_RECORDED_AT_MS_INVALID")
    for key in ("market_ref", "identity_refs", "source_ref", "decision_ref", "payload", "provenance", "integrity"):
        _require(isinstance(record.get(key), Mapping), f"JOURNAL_{key.upper()}_OBJECT_REQUIRED")
    candidate_id = record.get("candidate_event_id")
    _require(candidate_id is None or (isinstance(candidate_id, str) and candidate_id),
             "JOURNAL_CANDIDATE_EVENT_ID_INVALID")


def _validate_integrity(records: Sequence[Mapping[str, Any]]) -> str:
    previous = GENESIS_SHA256
    for record in records:
        integrity = record["integrity"]
        _require(integrity.get("previous_record_sha256") == previous,
                 "JOURNAL_PREVIOUS_HASH_MISMATCH")
        payload_hash = canonical_sha256(record["payload"])
        _require(integrity.get("canonical_payload_sha256") == payload_hash,
                 "JOURNAL_PAYLOAD_HASH_MISMATCH")
        supplied_hash = integrity.get("record_sha256")
        _require(_valid_sha(supplied_hash), "JOURNAL_RECORD_HASH_INVALID")
        material = dict(record)
        material_integrity = dict(integrity)
        material_integrity.pop("record_sha256", None)
        material["integrity"] = material_integrity
        expected = canonical_sha256(material)
        _require(supplied_hash == expected, "JOURNAL_RECORD_HASH_MISMATCH")
        previous = supplied_hash
    return previous


SPLIT_EXIT_CLOSE_POLICY_V1 = "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1"


def _validate_split_exit_close_policy(
    records: Sequence[Mapping[str, Any]],
    run_manifest: Mapping[str, Any],
) -> None:
    """Validate Option A exit-candle ownership when a split manifest is supplied.

    event_time_ms is the exit candle OPEN; payload.exit_close_time_ms is its
    close instant. The final in-split candle may close exactly at split end.
    """
    policy = run_manifest.get("split_exit_close_policy")
    if policy is None:
        return  # Backward-compatible validation for journals predating this contract.

    _require(isinstance(policy, Mapping), "JOURNAL_SPLIT_EXIT_POLICY_INVALID")
    _require(
        policy.get("policy_id") == SPLIT_EXIT_CLOSE_POLICY_V1,
        "JOURNAL_SPLIT_EXIT_POLICY_ID_INVALID",
    )
    timeframe_seconds = policy.get("timeframe_seconds")
    _require(
        _is_int(timeframe_seconds) and timeframe_seconds > 0,
        "JOURNAL_SPLIT_EXIT_TIMEFRAME_INVALID",
    )
    splits = policy.get("splits")
    _require(isinstance(splits, list) and bool(splits),
             "JOURNAL_SPLIT_EXIT_SPLITS_REQUIRED")
    by_id: dict[str, Mapping[str, Any]] = {}
    for split in splits:
        _require(isinstance(split, Mapping), "JOURNAL_SPLIT_EXIT_SPLIT_INVALID")
        split_id = split.get("split_id")
        start = split.get("start_open_time_inclusive_ms")
        end = split.get("end_open_time_exclusive_ms")
        _require(
            isinstance(split_id, str) and bool(split_id) and split_id not in by_id,
            "JOURNAL_SPLIT_EXIT_SPLIT_ID_INVALID",
        )
        _require(
            _is_int(start) and _is_int(end) and end > start,
            "JOURNAL_SPLIT_EXIT_SPLIT_BOUNDS_INVALID",
        )
        by_id[split_id] = split

    for record in records:
        if record.get("record_type") != "EXIT_RESOLVED":
            continue
        payload = record["payload"]
        split_id = payload.get("split_id")
        split = by_id.get(split_id) if isinstance(split_id, str) else None
        _require(split is not None, "JOURNAL_EXIT_SPLIT_ID_UNKNOWN")
        event_open = record.get("event_time_ms")
        exit_close = payload.get("exit_close_time_ms")
        start = split["start_open_time_inclusive_ms"]
        end = split["end_open_time_exclusive_ms"]
        _require(
            _is_int(event_open) and start <= event_open < end,
            "JOURNAL_EXIT_CANDLE_OPEN_OUTSIDE_SPLIT",
        )
        _require(
            (event_open - start) % (timeframe_seconds * 1000) == 0,
            "JOURNAL_EXIT_CANDLE_OPEN_CADENCE_INVALID",
        )
        _require(
            _is_int(exit_close) and exit_close == event_open + timeframe_seconds * 1000,
            "JOURNAL_EXIT_CLOSE_TIME_MISMATCH",
        )
        _require(
            exit_close <= end,
            "JOURNAL_EXIT_CLOSE_AFTER_SPLIT_END",
        )


def _validate_run_started_manifest(
    records: Sequence[Mapping[str, Any]],
    run_manifest: Mapping[str, Any],
) -> None:
    """Bind the journal's first record to the exact externally supplied manifest."""
    started_payload = records[0]["payload"]
    declared = started_payload.get("gate_manifest")
    expected = run_manifest.get("gate_manifest")
    _require(isinstance(declared, list), "JOURNAL_RUN_STARTED_GATE_MANIFEST_REQUIRED")
    _require(
        canonical_json_bytes(declared) == canonical_json_bytes(expected),
        "JOURNAL_RUN_STARTED_GATE_MANIFEST_MISMATCH",
    )
    _require(started_payload.get("run_id") == run_manifest.get("run_id"),
             "JOURNAL_RUN_STARTED_RUN_ID_MISMATCH")
    if "split_exit_close_policy" in run_manifest:
        _require(
            canonical_json_bytes(started_payload.get("split_exit_close_policy"))
            == canonical_json_bytes(run_manifest["split_exit_close_policy"]),
            "JOURNAL_RUN_STARTED_SPLIT_EXIT_POLICY_MISMATCH",
        )


def _validate_gate_rows(
    records: Sequence[Mapping[str, Any]],
    gate_manifest: Sequence[Mapping[str, Any]],
    candidate_ids: set[str],
) -> int:
    _require(isinstance(gate_manifest, Sequence) and not isinstance(gate_manifest, (str, bytes)),
             "JOURNAL_GATE_MANIFEST_INVALID")
    manifest_ids: list[str] = []
    for ordinal, gate in enumerate(gate_manifest):
        _require(isinstance(gate, Mapping), "JOURNAL_GATE_MANIFEST_ENTRY_INVALID")
        gate_id = gate.get("gate_id")
        _require(isinstance(gate_id, str) and gate_id and gate_id not in manifest_ids,
                 "JOURNAL_GATE_MANIFEST_ID_INVALID")
        _require(_is_int(gate.get("ordinal")) and gate["ordinal"] == ordinal,
                 "JOURNAL_GATE_MANIFEST_ORDER_INVALID")
        _require(isinstance(gate.get("gate_version"), str) and gate["gate_version"],
                 "JOURNAL_GATE_VERSION_REQUIRED")
        manifest_ids.append(gate_id)

    observed: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        if record.get("record_type") != "GATE_EVALUATED":
            continue
        cid = record.get("candidate_event_id")
        _require(cid in candidate_ids, "JOURNAL_GATE_WITHOUT_CANDIDATE")
        payload = record["payload"]
        _require(isinstance(payload.get("gate_id"), str), "JOURNAL_GATE_ID_REQUIRED")
        _require(payload.get("status") in GATE_STATUSES, "JOURNAL_GATE_STATUS_INVALID")
        _require(isinstance(payload.get("reason_codes"), list), "JOURNAL_GATE_REASON_CODES_REQUIRED")
        _require(isinstance(payload.get("evidence_refs"), list), "JOURNAL_GATE_EVIDENCE_REFS_REQUIRED")
        if payload.get("status") == "NOT_EVALUATED":
            _require(isinstance(payload.get("not_evaluated_reason"), str)
                     and payload["not_evaluated_reason"], "JOURNAL_NOT_EVALUATED_REASON_REQUIRED")
        if payload.get("status") == "NOT_APPLICABLE":
            _require(bool(payload.get("reason_codes")), "JOURNAL_NOT_APPLICABLE_REASON_REQUIRED")
        observed[cid].append(payload)

    for cid in candidate_ids:
        rows = observed.get(cid, [])
        ids = [row.get("gate_id") for row in rows]
        _require(ids == manifest_ids, "JOURNAL_GATE_MANIFEST_COVERAGE_OR_ORDER_MISMATCH")
        for row, manifest in zip(rows, gate_manifest):
            _require(row.get("gate_version") == manifest.get("gate_version"),
                     "JOURNAL_GATE_VERSION_MISMATCH")
            _require(_is_int(row.get("ordinal")) and row["ordinal"] == manifest["ordinal"],
                     "JOURNAL_GATE_ORDINAL_MISMATCH")
    return sum(len(rows) for rows in observed.values())


def _validate_candidate_lifecycles(records: Sequence[Mapping[str, Any]]) -> tuple[int, int, dict[str, int]]:
    by_candidate: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        cid = record.get("candidate_event_id")
        if cid is not None:
            by_candidate[cid].append(record)

    entered = 0
    finalized = 0
    terminal_counts = {
        "EXIT_RESOLVED": 0,
        "CENSORED_PRE_ENTRY": 0,
        "CENSORED_POST_ENTRY": 0,
        "CLOSED_NO_ENTRY": 0,
        "ERROR_PRE_ENTRY": 0,
        "ERROR_POST_ENTRY": 0,
    }
    for cid, rows in by_candidate.items():
        observed = [r for r in rows if r["record_type"] == "CANDIDATE_OBSERVED"]
        decisions = [r for r in rows if r["record_type"] == "DECISION_FINALIZED"]
        scheduled = [r for r in rows if r["record_type"] == "ENTRY_SCHEDULED"]
        entries = [r for r in rows if r["record_type"] == "ENTRY_RECORDED"]
        terminals = [r for r in rows if r["record_type"] in TERMINAL_RECORD_TYPES]
        unresolved = [r for r in rows if r["record_type"] == "IDENTITY_UNRESOLVED"]
        _require(len(observed) == 1, "JOURNAL_CANDIDATE_OBSERVATION_CARDINALITY")
        _require(len(decisions) == 1, "JOURNAL_DECISION_FINALIZATION_CARDINALITY")
        finalized += 1
        disposition = decisions[0]["payload"].get("disposition")
        _require(disposition in DISPOSITIONS, "JOURNAL_DECISION_DISPOSITION_INVALID")
        _require(len(terminals) == 1, "JOURNAL_LIFECYCLE_TERMINAL_CARDINALITY")

        identity_status = observed[0]["identity_refs"].get("identity_status")
        if identity_status == "UNRESOLVED":
            _require(len(unresolved) == 1, "JOURNAL_IDENTITY_UNRESOLVED_RECORD_REQUIRED")
        else:
            _require(len(unresolved) == 0, "JOURNAL_IDENTITY_UNRESOLVED_RECORD_CONFLICT")

        positions = {id(r): i for i, r in enumerate(rows)}
        _require(positions[id(observed[0])] < positions[id(decisions[0])],
                 "JOURNAL_DECISION_BEFORE_OBSERVATION")
        gate_positions = [i for i, r in enumerate(rows) if r["record_type"] == "GATE_EVALUATED"]
        if gate_positions:
            _require(min(gate_positions) > positions[id(observed[0])]
                     and max(gate_positions) < positions[id(decisions[0])],
                     "JOURNAL_GATE_OUTSIDE_DECISION_WINDOW")

        if disposition == "ENTRY_AUTHORIZED":
            _require(len(scheduled) == 1, "JOURNAL_ENTRY_SCHEDULE_CARDINALITY")
            _require(len(entries) == 1, "JOURNAL_ENTRY_RECORD_CARDINALITY")
            entered += 1
            _require(positions[id(decisions[0])] < positions[id(scheduled[0])] < positions[id(entries[0])] < positions[id(terminals[0])],
                     "JOURNAL_ENTRY_LIFECYCLE_ORDER_INVALID")
            terminal_type = terminals[0]["record_type"]
            _require(terminal_type in {"EXIT_RESOLVED", "CENSORED", "ERROR"},
                     "JOURNAL_ENTERED_TERMINAL_STATE_INVALID")
            if terminal_type == "CENSORED":
                terminal_counts["CENSORED_POST_ENTRY"] += 1
            elif terminal_type == "ERROR":
                terminal_counts["ERROR_POST_ENTRY"] += 1
            else:
                terminal_counts["EXIT_RESOLVED"] += 1
        else:
            _require(len(entries) == 0 and len(scheduled) == 0,
                     "JOURNAL_ENTRY_WITHOUT_AUTHORIZATION")
            _require(positions[id(decisions[0])] < positions[id(terminals[0])],
                     "JOURNAL_TERMINAL_BEFORE_DECISION")
            terminal_type = terminals[0]["record_type"]
            if terminal_type == "CENSORED":
                _require(disposition == "ENTRY_NOT_ELIGIBLE",
                         "JOURNAL_PRE_ENTRY_CENSOR_DISPOSITION_INVALID")
            elif terminal_type == "CLOSED_NO_ENTRY":
                _require(disposition in {"REJECTED", "NO_TRADE", "ENTRY_NOT_ELIGIBLE"},
                         "JOURNAL_CLOSED_NO_ENTRY_DISPOSITION_INVALID")
            elif terminal_type == "ERROR":
                terminal_counts["ERROR_PRE_ENTRY"] += 1
            else:
                _require(False, "JOURNAL_NON_ENTRY_TERMINAL_STATE_INVALID")
                # _require raises; this line is unreachable.
            if terminal_type == "CLOSED_NO_ENTRY":
                terminal_counts["CLOSED_NO_ENTRY"] += 1
            elif terminal_type == "CENSORED":
                terminal_counts["CENSORED_PRE_ENTRY"] += 1

        for record in rows:
            if record["record_type"] == "CENSORED":
                _require(record["payload"].get("reason_code") in CENSOR_REASONS,
                         "JOURNAL_CENSOR_REASON_INVALID")
    return finalized, entered, terminal_counts


def validate_journal_v1(
    records: Sequence[Mapping[str, Any]],
    *,
    run_manifest: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate a single append-only run journal against its frozen gate manifest.

    This is a pure in-memory validator. It does not load files, inspect market
    data, execute adapters, recompute strategy decisions, or authorize trading.
    """
    _require(isinstance(records, Sequence) and not isinstance(records, (str, bytes)) and records,
             "JOURNAL_RECORDS_EMPTY_OR_INVALID")
    _require(isinstance(run_manifest, Mapping), "JOURNAL_RUN_MANIFEST_INVALID")
    run_id = run_manifest.get("run_id")
    _require(isinstance(run_id, str) and run_id, "JOURNAL_RUN_ID_REQUIRED")
    _require(run_manifest.get("journal_schema_version") == SCHEMA_VERSION,
             "JOURNAL_MANIFEST_SCHEMA_VERSION_INVALID")
    _require(isinstance(run_manifest.get("gate_manifest"), list), "JOURNAL_GATE_MANIFEST_REQUIRED")

    seen_ids: set[str] = set()
    last_recorded_at = -1
    for index, record in enumerate(records):
        _validate_record_envelope(record, index, run_id)
        record_id = record["record_id"]
        _require(record_id not in seen_ids, "JOURNAL_DUPLICATE_RECORD_ID")
        seen_ids.add(record_id)
        recorded_at = record["recorded_at_ms"]
        _require(recorded_at >= last_recorded_at, "JOURNAL_RECORDED_AT_NOT_MONOTONIC")
        last_recorded_at = recorded_at

    _require(records[0]["record_type"] == "RUN_STARTED", "JOURNAL_RUN_STARTED_NOT_FIRST")
    _require(records[-1]["record_type"] == "RUN_COMPLETED", "JOURNAL_RUN_COMPLETED_NOT_LAST")
    _require(sum(r["record_type"] == "RUN_STARTED" for r in records) == 1,
             "JOURNAL_RUN_STARTED_CARDINALITY")
    _require(sum(r["record_type"] == "RUN_COMPLETED" for r in records) == 1,
             "JOURNAL_RUN_COMPLETED_CARDINALITY")
    _validate_run_started_manifest(records, run_manifest)
    _validate_split_exit_close_policy(records, run_manifest)

    candidate_ids = {
        r.get("candidate_event_id") for r in records
        if r["record_type"] == "CANDIDATE_OBSERVED"
    }
    _require(None not in candidate_ids, "JOURNAL_CANDIDATE_ID_REQUIRED")
    _require(len(candidate_ids) == sum(r["record_type"] == "CANDIDATE_OBSERVED" for r in records),
             "JOURNAL_DUPLICATE_CANDIDATE_OBSERVATION")

    gate_count = _validate_gate_rows(records, run_manifest["gate_manifest"], candidate_ids)
    candidate_count, entered_count, terminal_counts = _validate_candidate_lifecycles(records)

    for record in records:
        if record.get("candidate_event_id") is None:
            continue
        refs = record["identity_refs"]
        status = refs.get("identity_status")
        _require(status in {"RESOLVED", "UNRESOLVED"}, "JOURNAL_IDENTITY_STATUS_INVALID")
        if status == "UNRESOLVED":
            _require(refs.get("market_structure_id") is None
                     and refs.get("structural_opportunity_id") is None,
                     "JOURNAL_PARTIAL_ID_MUST_NOT_BE_MINTED")

    root = records[-1]["integrity"].get("previous_record_sha256")
    _require(_valid_sha(root), "JOURNAL_COMPLETION_ROOT_INVALID")
    chain_tip = _validate_integrity(records)
    completed = records[-1]["payload"]
    _require(completed.get("candidate_count") == candidate_count,
             "JOURNAL_COMPLETED_CANDIDATE_COUNT_MISMATCH")
    _require(completed.get("entered_count") == entered_count,
             "JOURNAL_COMPLETED_ENTERED_COUNT_MISMATCH")
    _require(completed.get("gate_record_count") == gate_count,
             "JOURNAL_COMPLETED_GATE_COUNT_MISMATCH")
    _require(completed.get("terminal_counts") == terminal_counts,
             "JOURNAL_COMPLETED_TERMINAL_COUNTS_MISMATCH")
    _require(sum(terminal_counts.values()) == candidate_count,
             "JOURNAL_TERMINAL_COUNT_RECONCILIATION_FAILED")
    _require(completed.get("integrity_root_sha256") == root,
             "JOURNAL_COMPLETED_INTEGRITY_ROOT_MISMATCH")

    return {
        "valid": True,
        "run_id": run_id,
        "record_count": len(records),
        "candidate_count": candidate_count,
        "entered_count": entered_count,
        "gate_record_count": gate_count,
        "terminal_counts": terminal_counts,
        "integrity_root_sha256": root,
        "chain_tip_sha256": chain_tip,
        "validator": "hes.replay_journal_validator.v1",
        "scope": "STRUCTURAL_JOURNAL_ONLY",
        "not_certified": [
            "source-specific gate semantics and evidence sufficiency",
            "market-structure and opportunity anchor taxonomy/equivalence",
            "decimal lexical canonicalization and raw-source preservation",
            "adapter event-to-disposition mapping not yet frozen",
            "source timestamp precision/timeframe calendar compatibility",
            "artifact-specific split convention verification",
        ],
    }


def build_evaluation_selection_manifest_v1(
    *, dataset_manifest_sha256: str, split_id: str,
    split_start_open_time_inclusive: int, split_end_open_time_exclusive: int,
    timeframe: str, timeframe_seconds: int, selection_policy: Mapping[str, Any],
    selected_decision_candle_ids: Sequence[str],
) -> dict[str, Any]:
    """Freeze the exact ordered decision-row selection used to assign ordinals.

    Ordinals are zero-based positions in selected_decision_candle_ids. The
    manifest is run/adapter independent; bind it to a run through run_id in
    candidate_occurrence_key_v1. No strategy or outcome fields are accepted.
    """
    _require(_valid_sha(dataset_manifest_sha256), "JOURNAL_SELECTION_DATASET_DIGEST_INVALID")
    _require(isinstance(split_id, str) and bool(split_id) and split_id.strip() == split_id,
             "JOURNAL_SELECTION_SPLIT_ID_INVALID")
    _require(_is_int(split_start_open_time_inclusive) and split_start_open_time_inclusive >= 0,
             "JOURNAL_SELECTION_SPLIT_START_INVALID")
    _require(_is_int(split_end_open_time_exclusive)
             and split_end_open_time_exclusive > split_start_open_time_inclusive,
             "JOURNAL_SELECTION_SPLIT_END_INVALID")
    _require(isinstance(timeframe, str) and bool(timeframe) and timeframe.strip() == timeframe,
             "JOURNAL_SELECTION_TIMEFRAME_INVALID")
    _require(_is_int(timeframe_seconds) and timeframe_seconds > 0,
             "JOURNAL_SELECTION_TIMEFRAME_SECONDS_INVALID")
    _require(isinstance(selection_policy, Mapping) and bool(selection_policy),
             "JOURNAL_SELECTION_POLICY_REQUIRED")
    _require(isinstance(selected_decision_candle_ids, Sequence)
             and not isinstance(selected_decision_candle_ids, (str, bytes))
             and bool(selected_decision_candle_ids), "JOURNAL_SELECTION_ROWS_REQUIRED")
    ids = list(selected_decision_candle_ids)
    _require(all(isinstance(x, str) and bool(x) and x.strip() == x for x in ids),
             "JOURNAL_SELECTION_CANDLE_ID_INVALID")
    _require(len(set(ids)) == len(ids), "JOURNAL_SELECTION_DUPLICATE_CANDLE_ID")
    body = {
        "schema": "hes_replay_evaluation_selection_manifest_v1",
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "split_id": split_id,
        "split_start_open_time_inclusive": split_start_open_time_inclusive,
        "split_end_open_time_exclusive": split_end_open_time_exclusive,
        "timeframe": timeframe,
        "timeframe_seconds": timeframe_seconds,
        "selection_policy": dict(selection_policy),
        "selected_row_count": len(ids),
        "ordered_decision_candle_ids_sha256": canonical_sha256(ids),
    }
    return {**body, "manifest_sha256": canonical_sha256(body)}


def evaluation_ordinal_map_v1(selected_decision_candle_ids: Sequence[str]) -> dict[str, int]:
    """Return ordinals before downstream strategy/diagnostic/outcome filtering."""
    _require(isinstance(selected_decision_candle_ids, Sequence)
             and not isinstance(selected_decision_candle_ids, (str, bytes)),
             "JOURNAL_SELECTION_ROWS_INVALID")
    ids = list(selected_decision_candle_ids)
    _require(bool(ids), "JOURNAL_SELECTION_ROWS_REQUIRED")
    _require(all(isinstance(x, str) and bool(x) and x.strip() == x for x in ids),
             "JOURNAL_SELECTION_CANDLE_ID_INVALID")
    _require(len(set(ids)) == len(ids), "JOURNAL_SELECTION_DUPLICATE_CANDLE_ID")
    return {candle_id: ordinal for ordinal, candle_id in enumerate(ids)}


def validate_split_decision_rows_v1(
    *, selected_decision_open_times: Sequence[int],
    split_start_open_time_inclusive: int, split_end_open_time_exclusive: int,
    timeframe_seconds: int,
) -> tuple[int, ...]:
    """Validate exact selected decision rows before ordinal assignment.

    A decision is eligible only when its candle opens inside the split and its
    close is strictly before the exclusive split end. This matches both current
    adapters' decision-close boundary check; callers must apply stride first
    (Range) and preserve chronological split order (SDE).
    """
    _require(isinstance(selected_decision_open_times, Sequence)
             and not isinstance(selected_decision_open_times, (str, bytes))
             and bool(selected_decision_open_times), "JOURNAL_SELECTION_ROWS_REQUIRED")
    _require(_is_int(split_start_open_time_inclusive) and split_start_open_time_inclusive >= 0,
             "JOURNAL_SELECTION_SPLIT_START_INVALID")
    _require(_is_int(split_end_open_time_exclusive)
             and split_end_open_time_exclusive > split_start_open_time_inclusive,
             "JOURNAL_SELECTION_SPLIT_END_INVALID")
    _require(_is_int(timeframe_seconds) and timeframe_seconds > 0,
             "JOURNAL_SELECTION_TIMEFRAME_SECONDS_INVALID")
    stamps = tuple(selected_decision_open_times)
    _require(all(_is_int(stamp) and stamp >= 0 for stamp in stamps),
             "JOURNAL_SELECTION_CANDLE_TIME_INVALID")
    _require(all(a < b for a, b in zip(stamps, stamps[1:])),
             "JOURNAL_SELECTION_CANDLE_ORDER_INVALID")
    _require(all(
        split_start_open_time_inclusive <= stamp
        and stamp + timeframe_seconds < split_end_open_time_exclusive
        for stamp in stamps
    ), "JOURNAL_SELECTION_DECISION_CLOSE_OUTSIDE_SPLIT")
    _require(all((b - a) % timeframe_seconds == 0 for a, b in zip(stamps, stamps[1:])),
             "JOURNAL_SELECTION_CANDLE_CADENCE_INVALID")
    return tuple(range(len(stamps)))
