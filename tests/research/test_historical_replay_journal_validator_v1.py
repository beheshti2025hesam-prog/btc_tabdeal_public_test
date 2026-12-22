import copy

import pytest

from research.historical_replay_journal_validator_v1 import (
    JournalValidationError,
    SCHEMA_VERSION,
    canonical_sha256,
    validate_journal_v1,
)


def _record(run_id, cid, record_type, seq, payload, previous):
    row = {
        "journal_schema_version": SCHEMA_VERSION,
        "record_id": f"r-{seq}",
        "run_id": run_id,
        "candidate_event_id": cid,
        "record_type": record_type,
        "event_time_ms": 1_800_000_000_000 + seq,
        "recorded_at_ms": 1_800_000_000_000 + seq,
        "sequence_no": seq,
        "market_ref": {},
        "identity_refs": {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None,
            "structural_opportunity_id": None,
        },
        "source_ref": {},
        "decision_ref": {},
        "payload": payload,
        "provenance": {},
        "integrity": {
            "canonical_payload_sha256": canonical_sha256(payload),
            "previous_record_sha256": previous,
        },
    }
    row["integrity"]["record_sha256"] = canonical_sha256(row)
    return row


def _valid_fixture():
    run_id, cid = "run-test-001", "candidate-test-001"
    records = []
    previous = "0" * 64

    def add(record_type, candidate_id, payload):
        nonlocal previous
        row = _record(run_id, candidate_id, record_type, len(records), payload, previous)
        records.append(row)
        previous = row["integrity"]["record_sha256"]

    add("RUN_STARTED", None, {"run_id": run_id})
    add("CANDIDATE_OBSERVED", cid, {"observed_facts": {"direction": "LONG"}})
    add("GATE_EVALUATED", cid, {
        "gate_id": "DATA_READY", "gate_version": "1",
        "ordinal": 0, "status": "PASS", "reason_codes": [],
        "evidence_refs": ["sha256:fixture"],
    })
    add("DECISION_FINALIZED", cid, {"disposition": "ENTRY_AUTHORIZED"})
    add("ENTRY_RECORDED", cid, {"entry_price": "100.00"})
    add("EXIT_RESOLVED", cid, {"exit_price": "102.00", "exit_reason": "TARGET"})

    completion_payload = {
        "candidate_count": 1,
        "entered_count": 1,
        "gate_record_count": 1,
        "integrity_root_sha256": previous,
    }
    add("RUN_COMPLETED", None, completion_payload)
    manifest = {
        "run_id": run_id,
        "journal_schema_version": SCHEMA_VERSION,
        "gate_manifest": [{"gate_id": "DATA_READY", "gate_version": "1", "ordinal": 0}],
    }
    return records, manifest


def test_valid_journal_passes_structural_validation():
    records, manifest = _valid_fixture()
    result = validate_journal_v1(records, run_manifest=manifest)
    assert result["valid"] is True
    assert result["candidate_count"] == 1
    assert result["entered_count"] == 1
    assert result["gate_record_count"] == 1
    assert result["scope"] == "STRUCTURAL_JOURNAL_ONLY"


def test_missing_gate_row_fails_closed():
    records, manifest = _valid_fixture()
    records.pop(2)
    # Re-seal sequence and hashes so the expected failure is gate coverage.
    previous = "0" * 64
    for index, row in enumerate(records):
        row["sequence_no"] = index
        row["record_id"] = f"re-{index}"
        row["integrity"]["previous_record_sha256"] = previous
        row["integrity"]["canonical_payload_sha256"] = canonical_sha256(row["payload"])
        row["integrity"].pop("record_sha256", None)
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    records[-1]["payload"]["gate_record_count"] = 0
    records[-1]["payload"]["integrity_root_sha256"] = records[-2]["integrity"]["record_sha256"]
    # Re-seal final completion record after changing its payload.
    records[-1]["integrity"]["canonical_payload_sha256"] = canonical_sha256(records[-1]["payload"])
    records[-1]["integrity"].pop("record_sha256", None)
    records[-1]["integrity"]["record_sha256"] = canonical_sha256(records[-1])
    with pytest.raises(JournalValidationError, match="GATE_MANIFEST_COVERAGE"):
        validate_journal_v1(records, run_manifest=manifest)


def test_payload_tampering_is_detected():
    records, manifest = _valid_fixture()
    records[1]["payload"]["observed_facts"]["direction"] = "SHORT"
    with pytest.raises(JournalValidationError, match="PAYLOAD_HASH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_partial_structural_identity_is_rejected():
    records, manifest = _valid_fixture()
    records[1]["identity_refs"]["market_structure_id"] = "partial-id"
    with pytest.raises(JournalValidationError, match="PARTIAL_ID"):
        validate_journal_v1(records, run_manifest=manifest)


def test_entry_without_authorization_is_rejected():
    records, manifest = _valid_fixture()
    records[3]["payload"]["disposition"] = "NO_TRADE"
    records[3]["integrity"]["canonical_payload_sha256"] = canonical_sha256(records[3]["payload"])
    records[3]["integrity"].pop("record_sha256", None)
    # Recompute this and subsequent chain hashes.
    previous = records[2]["integrity"]["record_sha256"]
    for row in records[3:]:
        row["integrity"]["previous_record_sha256"] = previous
        row["integrity"]["canonical_payload_sha256"] = canonical_sha256(row["payload"])
        row["integrity"].pop("record_sha256", None)
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    with pytest.raises(JournalValidationError, match="ENTRY_WITHOUT_AUTHORIZATION"):
        validate_journal_v1(records, run_manifest=manifest)
