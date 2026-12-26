"""Pure structural validator for the HES replay Journal v2 occurrence/gate contract.

This module validates immutable occurrence coverage, per-adapter gate reconciliation,
provenance envelopes and hash-chain integrity. It is not a Journal writer and does
not certify semantic gate evidence, Mother authority, costs, or score eligibility.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = "hes.replay_journal.v2"
VALIDATOR_ID = "hes.replay_journal_validator.v2"
GENESIS_SHA256 = "0" * 64
OCCURRENCE_DISPOSITIONS = frozenset({
    "NO_TRADE", "REJECTED", "DATA_EXCLUDED", "CANDIDATE_EMITTED", "CENSORED", "ERROR",
})
GATE_STATUSES = frozenset({"PASS", "FAIL", "NOT_EVALUATED", "NOT_APPLICABLE", "ERROR"})
GATE_NAMESPACES = frozenset({"STRATEGY_LOCAL_CHECK", "ADAPTER_EXECUTION_CHECK"})
CENSOR_CLASSES = frozenset({"SPLIT_BOUNDARY", "DATA_END", "INVALID_FUTURE_DATA", "OTHER"})


class JournalV2ValidationError(ValueError):
    """Raised when a v2 Journal violates a frozen structural invariant."""


def canonical_json_bytes(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise JournalV2ValidationError("JOURNAL_V2_CANONICAL_JSON_INVALID") from exc


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _fail(condition: bool, code: str) -> None:
    if not condition:
        raise JournalV2ValidationError(code)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _valid_sha(value: Any) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def occurrence_key_v2(*, run_id: str, adapter_id: str, adapter_version: str,
                       decision_candle_id: str, evaluation_ordinal: int) -> str:
    fields = (run_id, adapter_id, adapter_version, decision_candle_id)
    _fail(all(isinstance(x, str) and x and x.strip() == x for x in fields),
          "JOURNAL_V2_OCCURRENCE_IDENTITY_INVALID")
    _fail(_is_int(evaluation_ordinal) and evaluation_ordinal >= 0,
          "JOURNAL_V2_OCCURRENCE_ORDINAL_INVALID")
    return canonical_sha256({
        "run_id": run_id, "adapter_id": adapter_id,
        "adapter_version": adapter_version, "decision_candle_id": decision_candle_id,
        "evaluation_ordinal": evaluation_ordinal,
    })


def _validate_envelope(record: Mapping[str, Any], index: int, run_id: str) -> None:
    _fail(isinstance(record, Mapping), "JOURNAL_V2_RECORD_NOT_OBJECT")
    _fail(record.get("journal_schema_version") == SCHEMA_VERSION,
          "JOURNAL_V2_SCHEMA_VERSION_INVALID")
    _fail(record.get("run_id") == run_id, "JOURNAL_V2_RUN_ID_MISMATCH")
    _fail(_is_int(record.get("sequence_no")) and record["sequence_no"] == index,
          "JOURNAL_V2_SEQUENCE_NOT_CONTIGUOUS")
    _fail(isinstance(record.get("record_id"), str) and bool(record["record_id"]),
          "JOURNAL_V2_RECORD_ID_REQUIRED")
    _fail(_is_int(record.get("event_time_ms")) and record["event_time_ms"] >= 0,
          "JOURNAL_V2_EVENT_TIME_INVALID")
    _fail(record["event_time_ms"] % 1000 == 0,
          "JOURNAL_V2_EVENT_TIME_PRECISION_MISMATCH")
    _fail(_is_int(record.get("recorded_at_ms")) and record["recorded_at_ms"] >= 0,
          "JOURNAL_V2_RECORDED_AT_INVALID")
    for field in ("payload", "provenance", "integrity", "identity_refs"):
        _fail(isinstance(record.get(field), Mapping),
              f"JOURNAL_V2_{field.upper()}_OBJECT_REQUIRED")
    _fail(isinstance(record.get("record_type"), str),
          "JOURNAL_V2_RECORD_TYPE_REQUIRED")
    refs = record["identity_refs"]
    if refs.get("identity_status") == "UNRESOLVED":
        _fail(refs.get("market_structure_id") is None
              and refs.get("structural_opportunity_id") is None,
              "JOURNAL_V2_IDENTITY_PROMOTION")


def _validate_hash_chain(records: Sequence[Mapping[str, Any]]) -> str:
    previous = GENESIS_SHA256
    for row in records:
        integrity = row["integrity"]
        _fail(integrity.get("previous_record_sha256") == previous,
              "JOURNAL_V2_PREVIOUS_HASH_MISMATCH")
        _fail(integrity.get("canonical_payload_sha256") == canonical_sha256(row["payload"]),
              "JOURNAL_V2_PAYLOAD_HASH_MISMATCH")
        supplied = integrity.get("record_sha256")
        _fail(_valid_sha(supplied), "JOURNAL_V2_RECORD_HASH_INVALID")
        material = dict(row)
        clean_integrity = dict(integrity)
        clean_integrity.pop("record_sha256", None)
        material["integrity"] = clean_integrity
        _fail(supplied == canonical_sha256(material), "JOURNAL_V2_RECORD_HASH_MISMATCH")
        previous = supplied
    return previous


def validate_journal_v2(records: Sequence[Mapping[str, Any]], *,
                        run_manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Validate occurrence/gate coverage against the immutable v2 run manifest."""
    _fail(isinstance(records, Sequence) and not isinstance(records, (str, bytes)) and bool(records),
          "JOURNAL_V2_RECORDS_EMPTY_OR_INVALID")
    _fail(isinstance(run_manifest, Mapping), "JOURNAL_V2_RUN_MANIFEST_INVALID")
    run_id = run_manifest.get("run_id")
    _fail(isinstance(run_id, str) and run_id, "JOURNAL_V2_RUN_ID_REQUIRED")
    _fail(run_manifest.get("journal_schema_version") == SCHEMA_VERSION,
          "JOURNAL_V2_MANIFEST_SCHEMA_INVALID")
    _fail(run_manifest.get("validator_id") == VALIDATOR_ID,
          "JOURNAL_V2_VALIDATOR_ID_INVALID")
    _fail(isinstance(run_manifest.get("adapter_id"), str) and run_manifest.get("adapter_id"),
          "JOURNAL_V2_ADAPTER_ID_REQUIRED")
    _fail(isinstance(run_manifest.get("adapter_version"), str) and run_manifest.get("adapter_version"),
          "JOURNAL_V2_ADAPTER_VERSION_REQUIRED")
    _fail(run_manifest.get("source_timestamp_unit") == "UNIX_EPOCH_SECONDS_INTEGER",
          "JOURNAL_V2_SOURCE_TIMESTAMP_CONTRACT_INVALID")
    selected = run_manifest.get("selected_occurrences")
    gates = run_manifest.get("gate_manifest")
    _fail(isinstance(selected, list) and bool(selected), "JOURNAL_V2_SELECTION_MANIFEST_REQUIRED")
    _fail(isinstance(gates, list) and bool(gates), "JOURNAL_V2_GATE_MANIFEST_REQUIRED")

    selection_hash = run_manifest.get("selection_manifest_sha256")
    _fail(_valid_sha(selection_hash), "JOURNAL_V2_SELECTION_HASH_INVALID")
    _fail(run_manifest.get("manifest_sha256") == canonical_sha256({
        k: v for k, v in run_manifest.items() if k != "manifest_sha256"
    }), "JOURNAL_V2_RUN_MANIFEST_HASH_MISMATCH")

    expected: dict[str, Mapping[str, Any]] = {}
    for ordinal, item in enumerate(selected):
        _fail(isinstance(item, Mapping), "JOURNAL_V2_SELECTION_ROW_INVALID")
        _fail(item.get("evaluation_ordinal") == ordinal,
              "JOURNAL_V2_SELECTION_ORDINAL_INVALID")
        key = occurrence_key_v2(
            run_id=run_id, adapter_id=run_manifest["adapter_id"],
            adapter_version=run_manifest["adapter_version"],
            decision_candle_id=item.get("decision_candle_id"),
            evaluation_ordinal=ordinal,
        )
        _fail(item.get("occurrence_key") == key, "JOURNAL_V2_SELECTION_OCCURRENCE_KEY_MISMATCH")
        _fail(key not in expected, "JOURNAL_V2_DUPLICATE_SELECTION_OCCURRENCE")
        expected[key] = item

    gate_ids: list[str] = []
    for ordinal, gate in enumerate(gates):
        _fail(isinstance(gate, Mapping), "JOURNAL_V2_GATE_MANIFEST_ROW_INVALID")
        gid = gate.get("check_id")
        _fail(isinstance(gid, str) and gid and gid not in gate_ids,
              "JOURNAL_V2_GATE_ID_INVALID")
        _fail(gate.get("ordinal") == ordinal, "JOURNAL_V2_GATE_MANIFEST_ORDER_INVALID")
        _fail(isinstance(gate.get("check_version"), str) and gate.get("check_version"),
              "JOURNAL_V2_GATE_VERSION_REQUIRED")
        _fail(gate.get("provenance_namespace") in GATE_NAMESPACES,
              "JOURNAL_V2_GATE_NAMESPACE_INVALID")
        _fail(type(gate.get("conditional")) is bool,
              "JOURNAL_V2_GATE_CONDITIONAL_FLAG_INVALID")
        cardinality = gate.get("cardinality", "ONE")
        _fail(cardinality in {"ONE", "MANY"},
              "JOURNAL_V2_GATE_CARDINALITY_INVALID")
        if cardinality == "MANY":
            _fail(gate.get("loop_index_order") in {"ASCENDING", "DESCENDING"},
                  "JOURNAL_V2_GATE_LOOP_ORDER_INVALID")
            _fail(isinstance(gate.get("loop_id"), str) and gate.get("loop_id"),
                  "JOURNAL_V2_GATE_LOOP_ID_REQUIRED")
        gate_ids.append(gid)

    seen_ids: set[str] = set()
    last_recorded = -1
    for i, row in enumerate(records):
        _validate_envelope(row, i, run_id)
        rid = row["record_id"]
        _fail(rid not in seen_ids, "JOURNAL_V2_DUPLICATE_RECORD_ID")
        seen_ids.add(rid)
        _fail(row["recorded_at_ms"] >= last_recorded,
              "JOURNAL_V2_RECORDED_AT_NOT_MONOTONIC")
        last_recorded = row["recorded_at_ms"]

    _fail(records[0]["record_type"] == "RUN_STARTED",
          "JOURNAL_V2_RUN_STARTED_NOT_FIRST")
    _fail(records[-1]["record_type"] == "RUN_COMPLETED",
          "JOURNAL_V2_RUN_COMPLETED_NOT_LAST")
    _fail(sum(r["record_type"] == "RUN_STARTED" for r in records) == 1,
          "JOURNAL_V2_RUN_STARTED_CARDINALITY")
    _fail(sum(r["record_type"] == "RUN_COMPLETED" for r in records) == 1,
          "JOURNAL_V2_RUN_COMPLETED_CARDINALITY")

    manifest_digest = canonical_sha256(run_manifest)
    _fail(records[0]["payload"].get("run_manifest_sha256") == manifest_digest,
          "JOURNAL_V2_STARTED_MANIFEST_BINDING_MISMATCH")

    observed: dict[str, Mapping[str, Any]] = {}
    finalized: dict[str, Mapping[str, Any]] = {}
    gate_rows: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    candidates: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    candidate_lifecycle: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in records[1:-1]:
        typ, payload = row["record_type"], row["payload"]
        if typ == "OCCURRENCE_OBSERVED":
            key = payload.get("occurrence_key")
            _fail(key in expected, "JOURNAL_V2_UNDECLARED_OCCURRENCE")
            _fail(key not in observed, "JOURNAL_V2_DUPLICATE_OCCURRENCE")
            item = expected[key]
            _fail(payload.get("evaluation_ordinal") == item["evaluation_ordinal"],
                  "JOURNAL_V2_OCCURRENCE_ORDINAL_MISMATCH")
            _fail(payload.get("decision_candle_id") == item["decision_candle_id"],
                  "JOURNAL_V2_OCCURRENCE_CANDLE_MISMATCH")
            _fail(payload.get("selection_manifest_sha256") == selection_hash,
                  "JOURNAL_V2_OCCURRENCE_SELECTION_HASH_MISMATCH")
            _fail(payload.get("candidate_event_id") is None,
                  "JOURNAL_V2_CANDIDATE_MUST_NOT_PREEXIST_OCCURRENCE")
            _fail(_is_int(payload.get("source_event_time_s"))
                  and row["event_time_ms"] == payload["source_event_time_s"] * 1000,
                  "JOURNAL_V2_SOURCE_TIMESTAMP_CONVERSION_INVALID")
            observed[key] = row
        elif typ == "GATE_EVALUATED":
            key = payload.get("occurrence_key")
            _fail(key in expected, "JOURNAL_V2_GATE_WITHOUT_OCCURRENCE")
            _fail(_is_int(payload.get("source_event_time_s"))
                  and row["event_time_ms"] == payload["source_event_time_s"] * 1000,
                  "JOURNAL_V2_GATE_TIMESTAMP_CONVERSION_INVALID")
            _fail(payload.get("provenance_namespace") in GATE_NAMESPACES,
                  "JOURNAL_V2_GATE_ROW_NAMESPACE_INVALID")
            _fail(isinstance(payload.get("source_trace_ref"), str)
                  and payload["source_trace_ref"], "JOURNAL_V2_GATE_TRACE_REF_REQUIRED")
            _fail(_is_int(payload.get("source_evaluation_ordinal"))
                  and payload["source_evaluation_ordinal"] >= 0,
                  "JOURNAL_V2_GATE_SOURCE_ORDINAL_REQUIRED")
            _fail(_valid_sha(payload.get("input_evidence_sha256")),
                  "JOURNAL_V2_GATE_EVIDENCE_DIGEST_INVALID")
            _fail(payload.get("status") in GATE_STATUSES,
                  "JOURNAL_V2_GATE_STATUS_INVALID")
            status = payload["status"]
            if status == "NOT_EVALUATED":
                _fail(isinstance(payload.get("not_evaluated_reason"), str)
                      and payload["not_evaluated_reason"].startswith(
                          ("SHORT_CIRCUITED_BY:", "BRANCH_NOT_ENTERED:")
                      ), "JOURNAL_V2_NOT_EVALUATED_REASON_INVALID")
            if status == "NOT_APPLICABLE":
                _fail(bool(payload.get("not_applicable_reason")),
                      "JOURNAL_V2_NOT_APPLICABLE_REASON_REQUIRED")
            gate_rows[key].append(payload)
        elif typ == "OCCURRENCE_FINALIZED":
            key = payload.get("occurrence_key")
            _fail(key in expected, "JOURNAL_V2_FINALIZATION_WITHOUT_OCCURRENCE")
            _fail(key not in finalized, "JOURNAL_V2_DUPLICATE_OCCURRENCE_FINALIZATION")
            _fail(payload.get("disposition") in OCCURRENCE_DISPOSITIONS,
                  "JOURNAL_V2_OCCURRENCE_DISPOSITION_INVALID")
            _fail(payload.get("decision_authority") == "ADAPTER_REPLAY_SIMULATION",
                  "JOURNAL_V2_DECISION_AUTHORITY_ESCALATION")
            _fail(payload.get("mother_decision") == "NOT_PRESENT",
                  "JOURNAL_V2_MOTHER_DECISION_FABRICATION")
            _fail(payload.get("source_event_type") and payload.get("source_reason_code") is not None,
                  "JOURNAL_V2_SOURCE_DISPOSITION_PROVENANCE_REQUIRED")
            _fail(_is_int(payload.get("source_event_time_s"))
                  and row["event_time_ms"] == payload["source_event_time_s"] * 1000,
                  "JOURNAL_V2_FINALIZATION_TIMESTAMP_CONVERSION_INVALID")
            disposition = payload["disposition"]
            candidate_id = payload.get("candidate_event_id")
            if disposition == "CANDIDATE_EMITTED":
                _fail(isinstance(candidate_id, str) and candidate_id,
                      "JOURNAL_V2_CANDIDATE_LINK_REQUIRED")
            else:
                _fail(candidate_id is None, "JOURNAL_V2_FALSE_CANDIDATE_LINK")
            if disposition == "CENSORED":
                _fail(payload.get("canonical_censor_class") in CENSOR_CLASSES,
                      "JOURNAL_V2_CENSOR_CLASS_INVALID")
                _fail(payload.get("source_censor_reason") == payload.get("source_reason_code"),
                      "JOURNAL_V2_CENSOR_REASON_NOT_LOSSLESS")
            finalized[key] = row
        elif typ == "CANDIDATE_OBSERVED":
            key = payload.get("occurrence_key")
            _fail(key in expected, "JOURNAL_V2_CANDIDATE_WITHOUT_OCCURRENCE")
            cid = row.get("candidate_event_id")
            _fail(isinstance(cid, str) and cid, "JOURNAL_V2_CANDIDATE_ID_REQUIRED")
            candidates[cid].append(row)
        elif typ in {"ENTRY_SIMULATED", "EXIT_RESOLVED", "CENSORED"}:
            key = payload.get("occurrence_key")
            _fail(key in expected, "JOURNAL_V2_LIFECYCLE_WITHOUT_OCCURRENCE")
            cid = row.get("candidate_event_id")
            _fail(isinstance(cid, str) and cid,
                  "JOURNAL_V2_LIFECYCLE_CANDIDATE_ID_REQUIRED")
            _fail(_is_int(payload.get("source_event_time_s"))
                  and row["event_time_ms"] == payload["source_event_time_s"] * 1000,
                  "JOURNAL_V2_LIFECYCLE_TIMESTAMP_CONVERSION_INVALID")
            expected_source_type = {
                "ENTRY_SIMULATED": "ENTRY",
                "EXIT_RESOLVED": "RESOLVED",
                "CENSORED": "CENSORED",
            }[typ]
            _fail(payload.get("source_event_type") == expected_source_type,
                  "JOURNAL_V2_LIFECYCLE_SOURCE_TYPE_MISMATCH")
            facts = payload.get("source_facts")
            _fail(isinstance(facts, Mapping)
                  and facts.get("event_type") == expected_source_type
                  and facts.get("candidate_event_id") == cid
                  and facts.get("event_time") == payload["source_event_time_s"],
                  "JOURNAL_V2_LIFECYCLE_SOURCE_FACTS_INVALID")
            if typ == "CENSORED":
                _fail(payload.get("canonical_censor_class") in CENSOR_CLASSES,
                      "JOURNAL_V2_LIFECYCLE_CENSOR_CLASS_INVALID")
                _fail(isinstance(payload.get("source_censor_reason"), str)
                      and payload["source_censor_reason"]
                      and payload["source_censor_reason"] == facts.get("reason_code"),
                      "JOURNAL_V2_LIFECYCLE_CENSOR_REASON_INVALID")
            candidate_lifecycle[key].append(row)
        else:
            _fail(False, "JOURNAL_V2_RECORD_TYPE_UNSUPPORTED")

    _fail(all(len(rows) == 1 for rows in candidates.values()),
          "JOURNAL_V2_DUPLICATE_CANDIDATE_ID")
    _fail(set(observed) == set(expected), "JOURNAL_V2_OCCURRENCE_COVERAGE_INCOMPLETE")
    _fail(set(finalized) == set(expected), "JOURNAL_V2_OCCURRENCE_FINALIZATION_INCOMPLETE")
    for key in expected:
        rows = gate_rows.get(key, [])
        by_ordinal: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
        for payload in rows:
            ordinal = payload.get("ordinal")
            _fail(_is_int(ordinal) and 0 <= ordinal < len(gates),
                  "JOURNAL_V2_GATE_ORDINAL_MISMATCH")
            by_ordinal[ordinal].append(payload)
        observed_index = next(i for i, row in enumerate(records) if row is observed[key])
        finalized_index = next(i for i, row in enumerate(records) if row is finalized[key])
        gate_indices = [i for i, row in enumerate(records)
                        if row["record_type"] == "GATE_EVALUATED"
                        and row["payload"].get("occurrence_key") == key]
        _fail(bool(gate_indices) and observed_index < min(gate_indices)
              and max(gate_indices) < finalized_index,
              "JOURNAL_V2_OCCURRENCE_GATE_CHRONOLOGY_INVALID")
        expected_ordinals = [spec["ordinal"] for spec in gates]
        actual_ordinals = [row["payload"]["ordinal"] for row in records
                           if row["record_type"] == "GATE_EVALUATED"
                           and row["payload"].get("occurrence_key") == key]
        _fail(actual_ordinals == sorted(actual_ordinals),
              "JOURNAL_V2_GATE_ORDER_OR_ID_MISMATCH")
        for spec in gates:
            ordinal = spec["ordinal"]
            occurrences = by_ordinal.get(ordinal, [])
            cardinality = spec.get("cardinality", "ONE")
            _fail(bool(occurrences), "JOURNAL_V2_GATE_COVERAGE_INCOMPLETE")
            if cardinality == "ONE":
                _fail(len(occurrences) == 1,
                      "JOURNAL_V2_GATE_SINGLETON_CARDINALITY_MISMATCH")
            else:
                _fail(cardinality == "MANY",
                      "JOURNAL_V2_GATE_CARDINALITY_INVALID")
                proof_rows = [p for p in occurrences
                              if p["status"] in {"NOT_EVALUATED", "NOT_APPLICABLE"}]
                if proof_rows:
                    _fail(len(occurrences) == 1 and len(proof_rows) == 1
                          and "source_loop_index" not in proof_rows[0],
                          "JOURNAL_V2_GATE_LOOP_PROOF_CARDINALITY_INVALID")
                else:
                    indices = [p.get("source_loop_index") for p in occurrences]
                    _fail(all(_is_int(ix) and ix >= 0 for ix in indices),
                          "JOURNAL_V2_GATE_LOOP_INDEX_REQUIRED")
                    _fail(len(indices) == len(set(indices)),
                          "JOURNAL_V2_GATE_LOOP_INDEX_NOT_UNIQUE")
                    ordered = sorted(indices, reverse=spec["loop_index_order"] == "DESCENDING")
                    _fail(indices == ordered,
                          "JOURNAL_V2_GATE_LOOP_INDEX_ORDER_MISMATCH")
                    source_ordinals = [p["source_evaluation_ordinal"] for p in occurrences]
                    _fail(source_ordinals == sorted(source_ordinals)
                          and len(source_ordinals) == len(set(source_ordinals)),
                          "JOURNAL_V2_GATE_LOOP_SOURCE_ORDER_INVALID")
            for payload in occurrences:
                _fail(payload.get("check_id") == spec["check_id"],
                      "JOURNAL_V2_GATE_ORDER_OR_ID_MISMATCH")
                _fail(payload.get("check_version") == spec["check_version"],
                      "JOURNAL_V2_GATE_VERSION_MISMATCH")
                _fail(payload.get("ordinal") == spec["ordinal"],
                      "JOURNAL_V2_GATE_ORDINAL_MISMATCH")
                _fail(payload.get("provenance_namespace") == spec["provenance_namespace"],
                      "JOURNAL_V2_GATE_NAMESPACE_MISMATCH")
                if payload["status"] == "NOT_APPLICABLE":
                    _fail(spec["conditional"], "JOURNAL_V2_UNCONDITIONAL_GATE_NOT_APPLICABLE")
        final = finalized[key]["payload"]
        candidate_id = final.get("candidate_event_id")
        candidate_records = [r for r in records if r["record_type"] == "CANDIDATE_OBSERVED"
                             and r["payload"].get("occurrence_key") == key]
        if final["disposition"] == "CANDIDATE_EMITTED":
            _fail(len(candidate_records) == 1
                  and candidate_records[0].get("candidate_event_id") == candidate_id,
                  "JOURNAL_V2_CANDIDATE_OCCURRENCE_LINK_MISMATCH")
            candidate_index = next(i for i, row in enumerate(records)
                                   if row is candidate_records[0])
            _fail(observed_index < candidate_index < finalized_index,
                  "JOURNAL_V2_CANDIDATE_CHRONOLOGY_INVALID")
        else:
            _fail(not candidate_records, "JOURNAL_V2_CANDIDATE_FOR_NONCANDIDATE_OCCURRENCE")

        lifecycle_rows = candidate_lifecycle.get(key, [])
        if final["disposition"] == "CANDIDATE_EMITTED":
            _fail(len(lifecycle_rows) == 2,
                  "JOURNAL_V2_LIFECYCLE_CARDINALITY_INVALID")
        else:
            _fail(not lifecycle_rows,
                  "JOURNAL_V2_LIFECYCLE_FOR_NONCANDIDATE_OCCURRENCE")
        if lifecycle_rows:
            _fail(final["disposition"] == "CANDIDATE_EMITTED",
                  "JOURNAL_V2_LIFECYCLE_FOR_NONCANDIDATE_OCCURRENCE")
            _fail(all(row.get("candidate_event_id") == candidate_id for row in lifecycle_rows),
                  "JOURNAL_V2_LIFECYCLE_CANDIDATE_LINK_MISMATCH")
            lifecycle_types = [row["record_type"] for row in lifecycle_rows]
            _fail(lifecycle_types.count("ENTRY_SIMULATED") == 1
                  and sum(kind in {"EXIT_RESOLVED", "CENSORED"}
                          for kind in lifecycle_types) == 1,
                  "JOURNAL_V2_LIFECYCLE_CARDINALITY_INVALID")
            lifecycle_indices = [
                i for i, row in enumerate(records)
                if row in lifecycle_rows
            ]
            _fail(len(lifecycle_indices) == 2
                  and finalized_index < lifecycle_indices[0] < lifecycle_indices[1],
                  "JOURNAL_V2_LIFECYCLE_CHRONOLOGY_INVALID")
            entry_row, terminal_row = (records[i] for i in lifecycle_indices)
            _fail(entry_row["record_type"] == "ENTRY_SIMULATED"
                  and terminal_row["record_type"] in {"EXIT_RESOLVED", "CENSORED"},
                  "JOURNAL_V2_LIFECYCLE_ORDER_INVALID")
            _fail(entry_row["event_time_ms"] <= terminal_row["event_time_ms"],
                  "JOURNAL_V2_LIFECYCLE_EVENT_TIME_ORDER_INVALID")

    tip = _validate_hash_chain(records)
    completed = records[-1]["payload"]
    root = records[-1]["integrity"].get("previous_record_sha256")
    _fail(completed.get("integrity_root_sha256") == root,
          "JOURNAL_V2_COMPLETION_ROOT_MISMATCH")
    _fail(completed.get("occurrence_count") == len(observed),
          "JOURNAL_V2_COMPLETED_OCCURRENCE_COUNT_MISMATCH")
    _fail(completed.get("gate_record_count") == sum(len(v) for v in gate_rows.values()),
          "JOURNAL_V2_COMPLETED_GATE_COUNT_MISMATCH")
    _fail(completed.get("candidate_count") == sum(
        1 for p in finalized.values() if p["payload"]["disposition"] == "CANDIDATE_EMITTED"
    ), "JOURNAL_V2_COMPLETED_CANDIDATE_COUNT_MISMATCH")
    return {
        "valid": True, "run_id": run_id, "schema": SCHEMA_VERSION,
        "record_count": len(records), "occurrence_count": len(observed),
        "candidate_count": completed["candidate_count"],
        "gate_record_count": completed["gate_record_count"],
        "integrity_root_sha256": root, "chain_tip_sha256": tip,
        "validator": VALIDATOR_ID, "scope": "STRUCTURAL_JOURNAL_V2_ONLY",
        "not_certified": [
            "source-specific gate evidence semantics", "structural opportunity anchor equivalence",
            "Mother/Confirmation/News/Risk authority", "verified target-market costs",
            "resolved outcome economic validity", "statistical eligibility or performance",
        ],
    }
