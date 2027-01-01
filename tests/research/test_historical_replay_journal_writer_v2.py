import json
from pathlib import Path

import pytest

from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256, SCHEMA_VERSION, VALIDATOR_ID, JournalV2ValidationError, canonical_sha256,
    occurrence_key_v2,
)
import research.historical_replay_journal_writer_v1 as writer_module
from research.historical_replay_journal_writer_v1 import (
    JournalWriterError, ReplayJournalWriterV2, _JsonlRecordSequence,
)


def _fixture():
    run_id = "sde-v2-writer-test"
    adapter_manifest = {
        "schema": "hes.replay_adapter_gate_manifest.v1",
        "adapter_id": "test_adapter",
        "adapter_version": "v1",
        "manifest_version": "test-manifest-v1",
        "entries": [{
            "check_id": "SOURCE_CHECK",
            "check_version": "v1",
            "source_function": "evaluate",
            "source_version": "source-v1",
            "trace_contract_version": "trace-v1",
            "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "cardinality": "ONE",
            "branch_id": "ALWAYS",
            "conditional": False,
            "flow_order": 0,
            "ordinal": 0,
        }],
    }
    candle_id = "BTC_USDT:4h:1640995200"
    occurrence_key = occurrence_key_v2(
        run_id=run_id, adapter_id="test_adapter", adapter_version="v1",
        decision_candle_id=candle_id, evaluation_ordinal=0,
    )
    selection_hash = "b" * 64
    body = {
        "run_id": run_id,
        "journal_schema_version": SCHEMA_VERSION,
        "validator_id": VALIDATOR_ID,
        "adapter_id": "test_adapter",
        "adapter_version": "v1",
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": selection_hash,
        "selected_occurrences": [{
            "decision_candle_id": candle_id,
            "evaluation_ordinal": 0,
            "occurrence_key": occurrence_key,
        }],
        "gate_manifest": [{
            "check_id": "SOURCE_CHECK",
            "check_version": "v1",
            "ordinal": 0,
            "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "conditional": False,
            "cardinality": "ONE",
        }],
    }
    run_manifest = {**body, "manifest_sha256": canonical_sha256(body)}
    source_events = [{
        "event_type": "PREDICATE_EVALUATED",
        "event_id": "trace-0001",
        "occurrence_key": occurrence_key,
        "decision_candle_id": candle_id,
        "evaluation_ordinal": 0,
        "source_event_ordinal": 0,
        "source_event_time_s": 1_640_995_200,
        "source_function": "evaluate",
        "source_version": "source-v1",
        "trace_contract_version": "trace-v1",
        "input_evidence_sha256": "a" * 64,
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "check_id": "SOURCE_CHECK",
        "check_version": "v1",
        "result": "PASS",
        "reason_code": None,
    }]
    event = {
        "event_type": "NO_TRADE",
        "event_time": 1_640_995_200,
        "reason_code": "NO_SIGNAL",
        "decision_candle_id": candle_id,
        "evaluation_ordinal": 0,
        "candidate_occurrence_key": occurrence_key,
        "evaluation_selection_manifest_sha256": selection_hash,
    }
    return run_manifest, adapter_manifest, source_events, event


def test_v2_writer_reconciles_persists_and_readback_validates(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "run-v2.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        result = writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest,
        )
        assert result["valid"] is True
        assert result["disposition"] == "NO_TRADE"
        completed = writer.complete(event_time_s=1_640_995_201)

    readback = ReplayJournalWriterV2.read_back_validate(
        path, run_manifest=run_manifest,
    )
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert completed["valid"] is True
    assert readback["valid"] is True
    assert readback["occurrence_count"] == 1
    assert readback["gate_record_count"] == 1
    assert [row["record_type"] for row in rows] == [
        "RUN_STARTED", "OCCURRENCE_OBSERVED", "GATE_EVALUATED",
        "OCCURRENCE_FINALIZED", "RUN_COMPLETED",
    ]
    assert rows[2]["payload"]["source_trace_ref"] == "trace-0001"
    assert rows[3]["payload"]["decision_authority"] == "ADAPTER_REPLAY_SIMULATION"
    assert rows[3]["payload"]["mother_decision"] == "NOT_PRESENT"



def test_v2_writer_fsyncs_once_per_occurrence_and_again_on_completion(tmp_path, monkeypatch):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "fsync-boundaries.jsonl"
    writer = ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    )
    calls = []
    monkeypatch.setattr(writer_module.os, "fsync", lambda fd: calls.append(fd))
    fd = writer._fd
    writer.record_occurrence(
        event=event, source_events=source_events,
        adapter_gate_manifest=adapter_manifest,
    )
    assert calls == [fd]
    writer.complete(event_time_s=1_640_995_201)
    assert calls == [fd, fd]



def test_v2_readback_streams_jsonl_without_bulk_read_bytes(tmp_path, monkeypatch):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "stream-readback.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest,
        )
        writer.complete(event_time_s=1_640_995_201)

    def forbidden_bulk_read(_self):
        raise AssertionError("read_back_validate must stream JSONL lines")

    monkeypatch.setattr(Path, "read_bytes", forbidden_bulk_read)
    verified = ReplayJournalWriterV2.read_back_validate(path, run_manifest=run_manifest)
    assert verified["valid"] is True
    assert verified["occurrence_count"] == 1


def test_v2_readback_uses_lazy_offset_sequence_not_decoded_record_list(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "offset-readback.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest,
        )
        writer.complete(event_time_s=1_640_995_201)

    records = _JsonlRecordSequence(path)
    assert len(records) >= 4
    assert isinstance(records._offsets, list)
    assert all(type(offset) is int for offset in records._offsets)
    assert records[0]["record_type"] == "RUN_STARTED"
    assert records[-1]["record_type"] == "RUN_COMPLETED"
    middle = records[1:-1]
    assert iter(middle) is middle
    assert sum(1 for _ in middle) == len(records) - 2
    assert not hasattr(records, "decoded_records")


def test_v2_writer_leaves_crashed_run_incomplete_and_detectable(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "interrupted.jsonl"
    writer = ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    )
    writer.record_occurrence(
        event=event, source_events=source_events,
        adapter_gate_manifest=adapter_manifest,
    )
    writer.close()
    with pytest.raises(JournalV2ValidationError, match="RUN_COMPLETED_NOT_LAST"):
        ReplayJournalWriterV2.read_back_validate(path, run_manifest=run_manifest)
    assert path.exists()
    persisted = [json.loads(line) for line in path.read_text().splitlines()]
    assert persisted[0]["record_type"] == "RUN_STARTED"
    assert persisted[-1]["record_type"] != "RUN_COMPLETED"


def test_v2_writer_persists_censored_candidate_with_source_reason_and_class(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    event.update(event_type="CANDIDATE", candidate_event_id="candidate-v2-censored")
    lifecycle = [
        {
            "event_type": "ENTRY", "event_time": 1_640_996_100,
            "candidate_event_id": "candidate-v2-censored", "entry_price": 100.0,
        },
        {
            "event_type": "CENSORED", "event_time": 1_640_997_000,
            "candidate_event_id": "candidate-v2-censored",
            "reason_code": "SPLIT_END_REACHED",
            "canonical_censor_class": "SPLIT_BOUNDARY",
        },
    ]
    path = tmp_path / "candidate-censored.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest, lifecycle_events=lifecycle,
        )
        result = writer.complete(event_time_s=1_640_998_000)
    verified = ReplayJournalWriterV2.read_back_validate(
        path, run_manifest=run_manifest,
    )
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    terminal = next(row for row in rows if row["record_type"] == "CENSORED")
    assert result["candidate_count"] == verified["candidate_count"] == 1
    assert terminal["payload"]["canonical_censor_class"] == "SPLIT_BOUNDARY"
    assert terminal["payload"]["source_censor_reason"] == "SPLIT_END_REACHED"
    assert terminal["payload"]["source_facts"]["reason_code"] == "SPLIT_END_REACHED"


def test_v2_writer_rejects_censored_candidate_without_source_reason(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    event.update(event_type="CANDIDATE", candidate_event_id="candidate-v2-no-reason")
    lifecycle = [
        {
            "event_type": "ENTRY", "event_time": 1_640_996_100,
            "candidate_event_id": "candidate-v2-no-reason", "entry_price": 100.0,
        },
        {
            "event_type": "CENSORED", "event_time": 1_640_997_000,
            "candidate_event_id": "candidate-v2-no-reason",
            "canonical_censor_class": "SPLIT_BOUNDARY",
        },
    ]
    path = tmp_path / "candidate-censored-invalid.jsonl"
    writer = ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    )
    with pytest.raises(JournalWriterError, match="JOURNAL_V2_WRITER_CENSOR_PROVENANCE_REQUIRED"):
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest, lifecycle_events=lifecycle,
        )
    assert len(writer.records) == 1
    assert writer.records[0]["record_type"] == "RUN_STARTED"
    writer.close()



def _rechain_records(rows):
    previous = GENESIS_SHA256
    for sequence, row in enumerate(rows):
        row["sequence_no"] = sequence
        row["record_id"] = f'{row["run_id"]}:{sequence:012d}'
        row["integrity"]["previous_record_sha256"] = previous
        if row["record_type"] == "RUN_COMPLETED":
            row["payload"]["integrity_root_sha256"] = previous
        row["integrity"]["canonical_payload_sha256"] = canonical_sha256(row["payload"])
        material = dict(row)
        integrity = dict(row["integrity"])
        integrity.pop("record_sha256", None)
        material["integrity"] = integrity
        row["integrity"]["record_sha256"] = canonical_sha256(material)
        previous = row["integrity"]["record_sha256"]
    return rows


def test_v2_writer_rejects_tampered_persisted_record(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "tampered.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest,
        )
        writer.complete(event_time_s=1_640_995_201)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[2]["payload"]["status"] = "FAIL"
    path.write_text("".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows))
    with pytest.raises(JournalV2ValidationError):
        ReplayJournalWriterV2.read_back_validate(path, run_manifest=run_manifest)



def test_v2_readback_rejects_candidate_without_complete_lifecycle_even_with_valid_hash_chain(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    event.update(event_type="CANDIDATE", candidate_event_id="candidate-v2-missing-lifecycle")
    lifecycle = [
        {
            "event_type": "ENTRY", "event_time": 1_640_996_100,
            "candidate_event_id": "candidate-v2-missing-lifecycle", "entry_price": 100.0,
        },
        {
            "event_type": "RESOLVED", "event_time": 1_640_997_000,
            "candidate_event_id": "candidate-v2-missing-lifecycle", "exit_time": 1_640_997_900,
            "exit_price": 102.0, "gross_r": 1.0, "costs_verified": False,
        },
    ]
    path = tmp_path / "candidate-missing-lifecycle.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest, lifecycle_events=lifecycle,
        )
        writer.complete(event_time_s=1_640_998_000)

    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows = [row for row in rows if row["record_type"] not in {"ENTRY_SIMULATED", "EXIT_RESOLVED"}]
    _rechain_records(rows)
    path.write_text("".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows))
    with pytest.raises(JournalV2ValidationError, match="JOURNAL_V2_LIFECYCLE_CARDINALITY_INVALID"):
        ReplayJournalWriterV2.read_back_validate(path, run_manifest=run_manifest)


def test_v2_writer_rejects_unsupported_disposition_before_appending_occurrence(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    path = tmp_path / "rejected.jsonl"
    event["event_type"] = "WINDOW_EVALUATED"
    writer = ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    )
    with pytest.raises(JournalWriterError, match="SOURCE_DISPOSITION_UNSUPPORTED"):
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest,
        )
    assert len(writer.records) == 1
    writer.close()


def test_v2_writer_preserves_candidate_entry_and_resolved_outcome_lifecycle(tmp_path):
    run_manifest, adapter_manifest, source_events, event = _fixture()
    event.update(event_type="CANDIDATE", candidate_event_id="candidate-v2-001")
    lifecycle = [
        {
            "event_type": "ENTRY", "event_time": 1_640_996_100,
            "candidate_event_id": "candidate-v2-001", "entry_price": 100.0,
        },
        {
            "event_type": "RESOLVED", "event_time": 1_640_997_000,
            "candidate_event_id": "candidate-v2-001", "exit_time": 1_640_997_900,
            "exit_price": 102.0, "gross_r": 1.0, "costs_verified": False,
        },
    ]
    path = tmp_path / "candidate-lifecycle.jsonl"
    with ReplayJournalWriterV2(
        path=path, run_manifest=run_manifest, started_at_event_time_s=1_640_995_200,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_occurrence(
            event=event, source_events=source_events,
            adapter_gate_manifest=adapter_manifest, lifecycle_events=lifecycle,
        )
        result = writer.complete(event_time_s=1_640_998_000)
    verified = ReplayJournalWriterV2.read_back_validate(
        path, run_manifest=run_manifest,
    )
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    lifecycle_types = [row["record_type"] for row in rows]
    assert result["candidate_count"] == verified["candidate_count"] == 1
    assert "CANDIDATE_OBSERVED" in lifecycle_types
    assert "ENTRY_SIMULATED" in lifecycle_types
    assert "EXIT_RESOLVED" in lifecycle_types
    assert rows[-3]["payload"]["source_event_type"] == "ENTRY"
    assert rows[-2]["payload"]["source_event_type"] == "RESOLVED"
