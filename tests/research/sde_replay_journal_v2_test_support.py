"""Shared in-memory Journal v2 fixture builder for adapter reconciliation tests."""
from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256, SCHEMA_VERSION as JOURNAL_V2_SCHEMA_VERSION,
    VALIDATOR_ID as JOURNAL_V2_VALIDATOR_ID, canonical_sha256,
    occurrence_key_v2, validate_journal_v2,
)

def _journal_v2_row(run_id, record_type, sequence_no, payload, event_time_s, candidate_event_id=None):
    return {
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "record_id": f"record-{sequence_no}",
        "run_id": run_id,
        "candidate_event_id": candidate_event_id,
        "record_type": record_type,
        "event_time_ms": event_time_s * 1000,
        "recorded_at_ms": 1_800_000_000_000 + sequence_no * 1000,
        "sequence_no": sequence_no,
        "identity_refs": {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None,
            "structural_opportunity_id": None,
        },
        "provenance": {},
        "payload": payload,
        "integrity": {},
    }


def _seal_journal_v2(records):
    previous = GENESIS_SHA256
    for sequence_no, row in enumerate(records):
        row["sequence_no"] = sequence_no
        row["record_id"] = f"record-{sequence_no}"
        row["recorded_at_ms"] = 1_800_000_000_000 + sequence_no * 1000
        if row["record_type"] == "RUN_COMPLETED":
            row["payload"]["integrity_root_sha256"] = previous
        row["integrity"] = {
            "canonical_payload_sha256": canonical_sha256(row["payload"]),
            "previous_record_sha256": previous,
        }
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    return records


def validate_reconciled_gate_rows_with_journal_v2(event, manifest, gate_rows, source_events, *, run_id="HES-TEST-RUN"):
    decision_candle_id = event["decision_candle_id"]
    evaluation_ordinal = event["evaluation_ordinal"]
    occurrence_key = occurrence_key_v2(
        run_id=run_id, adapter_id=manifest["adapter_id"],
        adapter_version=manifest["adapter_version"],
        decision_candle_id=decision_candle_id,
        evaluation_ordinal=evaluation_ordinal,
    )
    assert occurrence_key == event["candidate_occurrence_key"]
    selection_hash = event["evaluation_selection_manifest_sha256"]
    gate_manifest = []
    for entry in manifest["entries"]:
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
        gate_manifest.append(gate)
    body = {
        "run_id": run_id,
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "validator_id": JOURNAL_V2_VALIDATOR_ID,
        "adapter_id": manifest["adapter_id"],
        "adapter_version": manifest["adapter_version"],
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": selection_hash,
        "selected_occurrences": [{
            "decision_candle_id": decision_candle_id,
            "evaluation_ordinal": evaluation_ordinal,
            "occurrence_key": occurrence_key,
        }],
        "gate_manifest": gate_manifest,
    }
    run_manifest = {**body, "manifest_sha256": canonical_sha256(body)}
    source_time = source_events[0]["source_event_time_s"]
    records = [_journal_v2_row(run_id, "RUN_STARTED", 0, {
        "run_manifest_sha256": canonical_sha256(run_manifest),
    }, source_time)]
    records.append(_journal_v2_row(run_id, "OCCURRENCE_OBSERVED", len(records), {
        "occurrence_key": occurrence_key,
        "evaluation_ordinal": evaluation_ordinal,
        "decision_candle_id": decision_candle_id,
        "selection_manifest_sha256": selection_hash,
        "candidate_event_id": None,
        "source_event_time_s": source_time,
    }, source_time))
    source_by_id = {row["event_id"]: row for row in source_events}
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
            proof = source_by_id[gate["source_trace_ref"]]
            if proof["event_type"] == "BRANCH_DECIDED":
                payload["not_evaluated_reason"] = "BRANCH_NOT_ENTERED:" + proof["branch_id"]
            else:
                payload["not_evaluated_reason"] = "SHORT_CIRCUITED_BY:" + proof.get("loop_id", "SOURCE_LOOP")
        if gate["status"] == "NOT_APPLICABLE":
            payload["not_applicable_reason"] = gate["not_applicable_reason"]
        records.append(_journal_v2_row(
            run_id, "GATE_EVALUATED", len(records), payload, gate["source_event_time_s"],
        ))
    disposition = {
        "NO_TRADE": "NO_TRADE",
        "REJECTED": "REJECTED",
        "DATA_EXCLUDED": "DATA_EXCLUDED",
        "CANDIDATE": "CANDIDATE_EMITTED",
    }[event["event_type"]]
    candidate_event_id = None
    if event["event_type"] == "CANDIDATE":
        candidate_event_id = event.get("candidate_event_id")
        assert isinstance(candidate_event_id, str) and candidate_event_id
        records.append(_journal_v2_row(
            run_id, "CANDIDATE_OBSERVED", len(records), {
                "occurrence_key": occurrence_key,
                "source_event_time_s": event["event_time"],
            }, event["event_time"], candidate_event_id=candidate_event_id,
        ))
    records.append(_journal_v2_row(run_id, "OCCURRENCE_FINALIZED", len(records), {
        "occurrence_key": occurrence_key,
        "disposition": disposition,
        "decision_authority": "ADAPTER_REPLAY_SIMULATION",
        "mother_decision": "NOT_PRESENT",
        "candidate_event_id": candidate_event_id,
        "source_event_type": event["event_type"],
        "source_reason_code": event.get("reason_code") or "SOURCE_EVENT_NO_REASON",
        "source_event_time_s": event["event_time"],
    }, event["event_time"]))
    completion_time = event["event_time"]
    if candidate_event_id is not None:
        entry_time = event["event_time"] + 1
        entry_facts = {
            "event_type": "ENTRY", "event_time": entry_time,
            "candidate_event_id": candidate_event_id, "entry_price": 100.0,
        }
        records.append(_journal_v2_row(run_id, "ENTRY_SIMULATED", len(records), {
            "occurrence_key": occurrence_key, "source_event_type": "ENTRY",
            "source_event_time_s": entry_time, "source_facts": entry_facts,
        }, entry_time, candidate_event_id=candidate_event_id))
        terminal_time = entry_time + 1
        terminal_facts = {
            "event_type": "RESOLVED", "event_time": terminal_time,
            "candidate_event_id": candidate_event_id, "exit_time": terminal_time,
            "exit_price": 100.0, "gross_r": 0.0, "costs_verified": False,
        }
        records.append(_journal_v2_row(run_id, "EXIT_RESOLVED", len(records), {
            "occurrence_key": occurrence_key, "source_event_type": "RESOLVED",
            "source_event_time_s": terminal_time, "source_facts": terminal_facts,
        }, terminal_time, candidate_event_id=candidate_event_id))
        completion_time = terminal_time
    records.append(_journal_v2_row(run_id, "RUN_COMPLETED", len(records), {
        "occurrence_count": 1,
        "candidate_count": 1 if event["event_type"] == "CANDIDATE" else 0,
        "gate_record_count": len(gate_rows),
        "integrity_root_sha256": "",
    }, completion_time))
    return validate_journal_v2(_seal_journal_v2(records), run_manifest=run_manifest)



def validate_reconciled_occurrences_with_journal_v2(
    occurrences, manifest, *, run_id="HES-TEST-RUN",
):
    """Build one structural Journal v2 run for multiple ordered occurrences."""
    assert occurrences
    selection_hashes = {
        item["event"]["evaluation_selection_manifest_sha256"] for item in occurrences
    }
    assert len(selection_hashes) == 1
    selection_hash = next(iter(selection_hashes))
    selected_occurrences = []
    normalized = []
    for item in occurrences:
        event = item["event"]
        occurrence_key = occurrence_key_v2(
            run_id=run_id, adapter_id=manifest["adapter_id"],
            adapter_version=manifest["adapter_version"],
            decision_candle_id=event["decision_candle_id"],
            evaluation_ordinal=event["evaluation_ordinal"],
        )
        assert occurrence_key == event["candidate_occurrence_key"]
        selected_occurrences.append({
            "decision_candle_id": event["decision_candle_id"],
            "evaluation_ordinal": event["evaluation_ordinal"],
            "occurrence_key": occurrence_key,
        })
        normalized.append((item, occurrence_key))
    assert [row["evaluation_ordinal"] for row in selected_occurrences] == sorted(
        row["evaluation_ordinal"] for row in selected_occurrences
    )
    gate_manifest = []
    for entry in manifest["entries"]:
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
        gate_manifest.append(gate)
    body = {
        "run_id": run_id,
        "journal_schema_version": JOURNAL_V2_SCHEMA_VERSION,
        "validator_id": JOURNAL_V2_VALIDATOR_ID,
        "adapter_id": manifest["adapter_id"],
        "adapter_version": manifest["adapter_version"],
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": selection_hash,
        "selected_occurrences": selected_occurrences,
        "gate_manifest": gate_manifest,
    }
    run_manifest = {**body, "manifest_sha256": canonical_sha256(body)}
    first_source_time = occurrences[0]["source_events"][0]["source_event_time_s"]
    records = [_journal_v2_row(run_id, "RUN_STARTED", 0, {
        "run_manifest_sha256": canonical_sha256(run_manifest),
    }, first_source_time)]
    candidate_count = 0
    gate_record_count = 0
    last_event_time = first_source_time
    for item, occurrence_key in normalized:
        event = item["event"]
        source_events = item["source_events"]
        gate_rows = item["gate_rows"]
        source_time = source_events[0]["source_event_time_s"]
        records.append(_journal_v2_row(run_id, "OCCURRENCE_OBSERVED", len(records), {
            "occurrence_key": occurrence_key,
            "evaluation_ordinal": event["evaluation_ordinal"],
            "decision_candle_id": event["decision_candle_id"],
            "selection_manifest_sha256": selection_hash,
            "candidate_event_id": None,
            "source_event_time_s": source_time,
        }, source_time))
        source_by_id = {row["event_id"]: row for row in source_events}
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
                proof = source_by_id[gate["source_trace_ref"]]
                if proof["event_type"] == "BRANCH_DECIDED":
                    payload["not_evaluated_reason"] = "BRANCH_NOT_ENTERED:" + proof["branch_id"]
                else:
                    payload["not_evaluated_reason"] = "SHORT_CIRCUITED_BY:" + proof.get("loop_id", "SOURCE_LOOP")
            if gate["status"] == "NOT_APPLICABLE":
                payload["not_applicable_reason"] = gate["not_applicable_reason"]
            records.append(_journal_v2_row(
                run_id, "GATE_EVALUATED", len(records), payload, gate["source_event_time_s"],
            ))
            gate_record_count += 1
        disposition = {
            "NO_TRADE": "NO_TRADE",
            "REJECTED": "REJECTED",
            "DATA_EXCLUDED": "DATA_EXCLUDED",
            "CANDIDATE": "CANDIDATE_EMITTED",
        }[event["event_type"]]
        candidate_event_id = None
        if event["event_type"] == "CANDIDATE":
            candidate_event_id = event.get("candidate_event_id")
            assert isinstance(candidate_event_id, str) and candidate_event_id
            candidate_count += 1
            records.append(_journal_v2_row(run_id, "CANDIDATE_OBSERVED", len(records), {
                "occurrence_key": occurrence_key,
                "source_event_time_s": event["event_time"],
            }, event["event_time"], candidate_event_id=candidate_event_id))
        records.append(_journal_v2_row(run_id, "OCCURRENCE_FINALIZED", len(records), {
            "occurrence_key": occurrence_key,
            "disposition": disposition,
            "decision_authority": "ADAPTER_REPLAY_SIMULATION",
            "mother_decision": "NOT_PRESENT",
            "candidate_event_id": candidate_event_id,
            "source_event_type": event["event_type"],
            "source_reason_code": event.get("reason_code") or "SOURCE_EVENT_NO_REASON",
            "source_event_time_s": event["event_time"],
        }, event["event_time"]))
        last_event_time = event["event_time"]
        if candidate_event_id is not None:
            entry_time = event["event_time"] + 1
            entry_facts = {
                "event_type": "ENTRY", "event_time": entry_time,
                "candidate_event_id": candidate_event_id, "entry_price": 100.0,
            }
            records.append(_journal_v2_row(run_id, "ENTRY_SIMULATED", len(records), {
                "occurrence_key": occurrence_key, "source_event_type": "ENTRY",
                "source_event_time_s": entry_time, "source_facts": entry_facts,
            }, entry_time, candidate_event_id=candidate_event_id))
            terminal_time = entry_time + 1
            terminal_facts = {
                "event_type": "RESOLVED", "event_time": terminal_time,
                "candidate_event_id": candidate_event_id, "exit_time": terminal_time,
                "exit_price": 100.0, "gross_r": 0.0, "costs_verified": False,
            }
            records.append(_journal_v2_row(run_id, "EXIT_RESOLVED", len(records), {
                "occurrence_key": occurrence_key, "source_event_type": "RESOLVED",
                "source_event_time_s": terminal_time, "source_facts": terminal_facts,
            }, terminal_time, candidate_event_id=candidate_event_id))
            last_event_time = terminal_time
    records.append(_journal_v2_row(run_id, "RUN_COMPLETED", len(records), {
        "occurrence_count": len(occurrences),
        "candidate_count": candidate_count,
        "gate_record_count": gate_record_count,
        "integrity_root_sha256": "",
    }, last_event_time))
    return validate_journal_v2(_seal_journal_v2(records), run_manifest=run_manifest)
