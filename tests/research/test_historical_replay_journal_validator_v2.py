import copy

import pytest

from research.historical_replay_journal_validator_v2 import (
    GENESIS_SHA256,
    SCHEMA_VERSION,
    VALIDATOR_ID,
    JournalV2ValidationError,
    canonical_sha256,
    occurrence_key_v2,
    validate_journal_v2,
)


def _manifest(count=2):
    run_id = "run-v2-hostile"
    adapter_id, adapter_version = "range", "2.0"
    rows = []
    for ordinal in range(count):
        candle = f"BTC_USDT:15m:{1735689600 + ordinal * 900}"
        rows.append({
            "decision_candle_id": candle,
            "evaluation_ordinal": ordinal,
            "occurrence_key": occurrence_key_v2(
                run_id=run_id, adapter_id=adapter_id, adapter_version=adapter_version,
                decision_candle_id=candle, evaluation_ordinal=ordinal,
            ),
        })
    body = {
        "run_id": run_id,
        "journal_schema_version": SCHEMA_VERSION,
        "validator_id": VALIDATOR_ID,
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "adapter_config_sha256": "b" * 64,
        "source_timestamp_unit": "UNIX_EPOCH_SECONDS_INTEGER",
        "selection_manifest_sha256": "a" * 64,
        "selected_occurrences": rows,
        "gate_manifest": [
            {"check_id": "SOURCE_CHECK", "check_version": "1", "ordinal": 0,
             "provenance_namespace": "STRATEGY_LOCAL_CHECK", "conditional": False},
            {"check_id": "ADAPTER_CHECK", "check_version": "1", "ordinal": 1,
             "provenance_namespace": "ADAPTER_EXECUTION_CHECK", "conditional": True},
        ],
    }
    return {**body, "manifest_sha256": canonical_sha256(body)}


def _row(run_id, record_type, seq, payload, *, candidate_id=None, event_s=1735689600):
    return {
        "journal_schema_version": SCHEMA_VERSION,
        "record_id": f"record-{seq}",
        "run_id": run_id,
        "candidate_event_id": candidate_id,
        "record_type": record_type,
        "event_time_ms": event_s * 1000,
        "recorded_at_ms": 1_800_000_000_000 + seq * 1000,
        "sequence_no": seq,
        "identity_refs": {
            "identity_status": "UNRESOLVED",
            "market_structure_id": None,
            "structural_opportunity_id": None,
        },
        "provenance": {},
        "payload": payload,
        "integrity": {},
    }


def _seal(records):
    previous = GENESIS_SHA256
    for i, row in enumerate(records[:-1]):
        row["sequence_no"] = i
        row["record_id"] = f"record-{i}"
        row["recorded_at_ms"] = 1_800_000_000_000 + i * 1000
        row["integrity"] = {
            "canonical_payload_sha256": canonical_sha256(row["payload"]),
            "previous_record_sha256": previous,
        }
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    last = records[-1]
    last["sequence_no"] = len(records) - 1
    last["record_id"] = f"record-{len(records)-1}"
    # The terminal record must remain monotonic after MANY fixtures insert rows.
    last["recorded_at_ms"] = 1_800_000_000_000 + (len(records) - 1) * 1000
    last["payload"]["integrity_root_sha256"] = previous
    last["integrity"] = {
        "canonical_payload_sha256": canonical_sha256(last["payload"]),
        "previous_record_sha256": previous,
    }
    last["integrity"]["record_sha256"] = canonical_sha256(last)
    return records


def _fixture(count=2):
    manifest = _manifest(count)
    run_id = manifest["run_id"]
    rows = [_row(run_id, "RUN_STARTED", 0, {
        "run_manifest_sha256": canonical_sha256(manifest),
    })]
    for ordinal, item in enumerate(manifest["selected_occurrences"]):
        key = item["occurrence_key"]
        event_s = 1735689600 + ordinal * 900
        rows.append(_row(run_id, "OCCURRENCE_OBSERVED", len(rows), {
            "occurrence_key": key, "evaluation_ordinal": ordinal,
            "decision_candle_id": item["decision_candle_id"],
            "selection_manifest_sha256": manifest["selection_manifest_sha256"],
            "candidate_event_id": None, "source_event_time_s": event_s,
        }, event_s=event_s))
        for gate in manifest["gate_manifest"]:
            status = "PASS" if ordinal == 1 or gate["ordinal"] == 0 else "NOT_EVALUATED"
            payload = {
                "occurrence_key": key, "check_id": gate["check_id"],
                "check_version": gate["check_version"], "ordinal": gate["ordinal"],
                "provenance_namespace": gate["provenance_namespace"],
                "status": status, "source_trace_ref": f"trace:{key}:{gate['check_id']}",
                "source_evaluation_ordinal": gate["ordinal"] + 1,
                "input_evidence_sha256": "c" * 64,
                "source_event_time_s": event_s,
            }
            if status == "NOT_EVALUATED":
                payload["not_evaluated_reason"] = "SHORT_CIRCUITED_BY:SOURCE_CHECK"
            rows.append(_row(run_id, "GATE_EVALUATED", len(rows), payload, event_s=event_s))
        if ordinal == 1:
            rows.append(_row(run_id, "CANDIDATE_OBSERVED", len(rows), {
                "occurrence_key": key, "source_event_time_s": event_s,
            }, candidate_id="candidate-real", event_s=event_s))
            disposition, candidate_id = "CANDIDATE_EMITTED", "candidate-real"
        else:
            disposition, candidate_id = "NO_TRADE", None
        rows.append(_row(run_id, "OCCURRENCE_FINALIZED", len(rows), {
            "occurrence_key": key, "disposition": disposition,
            "decision_authority": "ADAPTER_REPLAY_SIMULATION",
            "mother_decision": "NOT_PRESENT",
            "candidate_event_id": candidate_id,
            "source_event_type": "NO_TRADE" if ordinal == 0 else "CANDIDATE",
            "source_reason_code": "NO_SIGNAL" if ordinal == 0 else "CANDIDATE_CREATED",
            "source_event_time_s": event_s,
        }, event_s=event_s))
        if candidate_id is not None:
            entry_time = event_s + 900
            entry_facts = {
                "event_type": "ENTRY", "event_time": entry_time,
                "candidate_event_id": candidate_id, "entry_price": 100.0,
            }
            rows.append(_row(run_id, "ENTRY_SIMULATED", len(rows), {
                "occurrence_key": key, "source_event_type": "ENTRY",
                "source_event_time_s": entry_time, "source_facts": entry_facts,
            }, candidate_id=candidate_id, event_s=entry_time))
            terminal_time = entry_time + 900
            terminal_facts = {
                "event_type": "RESOLVED", "event_time": terminal_time,
                "candidate_event_id": candidate_id, "exit_time": terminal_time,
                "exit_price": 100.0, "gross_r": 0.0, "costs_verified": False,
            }
            rows.append(_row(run_id, "EXIT_RESOLVED", len(rows), {
                "occurrence_key": key, "source_event_type": "RESOLVED",
                "source_event_time_s": terminal_time, "source_facts": terminal_facts,
            }, candidate_id=candidate_id, event_s=terminal_time))
    rows.append(_row(run_id, "RUN_COMPLETED", len(rows), {
        "occurrence_count": count, "candidate_count": 1,
        "gate_record_count": count * len(manifest["gate_manifest"]),
        "integrity_root_sha256": "",
    }, event_s=1735689600 + (count - 1) * 900 + 2700))
    return _seal(rows), manifest


def _assert_rejected(records, manifest, code):
    with pytest.raises(JournalV2ValidationError, match=code):
        validate_journal_v2(_seal(records), run_manifest=manifest)



def test_v2_validator_handles_large_occurrence_journal_with_indexed_grouping():
    records, manifest = _fixture(count=1200)
    result = validate_journal_v2(records, run_manifest=manifest)
    assert result["valid"] is True
    assert result["occurrence_count"] == 1200
    assert result["candidate_count"] == 1
    assert result["gate_record_count"] == 2400


def test_v2_validates_full_pre_candidate_and_candidate_occurrence_coverage():
    records, manifest = _fixture()
    result = validate_journal_v2(records, run_manifest=manifest)
    assert result["valid"] is True
    assert result["occurrence_count"] == 2
    assert result["candidate_count"] == 1
    assert result["gate_record_count"] == 4
    assert result["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"


def test_missing_pre_candidate_occurrence_is_rejected():
    records, manifest = _fixture()
    records = [r for r in records if not (
        r["record_type"] == "OCCURRENCE_OBSERVED"
        and r["payload"]["evaluation_ordinal"] == 0
    )]
    _assert_rejected(records, manifest, "OCCURRENCE_COVERAGE_INCOMPLETE")


def test_duplicate_occurrence_is_rejected_after_valid_resealing():
    records, manifest = _fixture()
    duplicate = copy.deepcopy(next(r for r in records if r["record_type"] == "OCCURRENCE_OBSERVED"))
    records.insert(-1, duplicate)
    _assert_rejected(records, manifest, "DUPLICATE_OCCURRENCE")


def test_gate_row_missing_from_one_occurrence_is_rejected():
    records, manifest = _fixture()
    key = manifest["selected_occurrences"][0]["occurrence_key"]
    records = [r for r in records if not (
        r["record_type"] == "GATE_EVALUATED"
        and r["payload"]["occurrence_key"] == key
        and r["payload"]["ordinal"] == 1
    )]
    _assert_rejected(records, manifest, "GATE_COVERAGE_INCOMPLETE")


def test_gate_order_and_version_are_frozen_per_adapter():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "GATE_EVALUATED")
    row["payload"]["check_version"] = "999"
    _assert_rejected(records, manifest, "GATE_VERSION_MISMATCH")


def test_pre_candidate_no_trade_cannot_mint_candidate_id():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_FINALIZED"
               and r["payload"]["disposition"] == "NO_TRADE")
    row["payload"]["candidate_event_id"] = "fake-candidate"
    _assert_rejected(records, manifest, "FALSE_CANDIDATE_LINK")


def test_not_evaluated_requires_source_backed_short_circuit_reason():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "GATE_EVALUATED"
               and r["payload"]["status"] == "NOT_EVALUATED")
    row["payload"]["not_evaluated_reason"] = "UNKNOWN"
    _assert_rejected(records, manifest, "NOT_EVALUATED_REASON_INVALID")


def test_unconditional_gate_cannot_be_marked_not_applicable():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "GATE_EVALUATED"
               and r["payload"]["ordinal"] == 0)
    row["payload"]["status"] = "NOT_APPLICABLE"
    row["payload"]["not_applicable_reason"] = "not really"
    _assert_rejected(records, manifest, "UNCONDITIONAL_GATE_NOT_APPLICABLE")


def test_gate_pass_without_source_trace_reference_is_rejected():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "GATE_EVALUATED")
    row["payload"]["source_trace_ref"] = ""
    _assert_rejected(records, manifest, "GATE_TRACE_REF_REQUIRED")


def test_adapter_simulation_cannot_be_promoted_to_mother_authority():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_FINALIZED")
    row["payload"]["decision_authority"] = "MOTHER"
    _assert_rejected(records, manifest, "DECISION_AUTHORITY_ESCALATION")


def test_mother_decision_cannot_be_fabricated():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_FINALIZED")
    row["payload"]["mother_decision"] = "NO_TRADE"
    _assert_rejected(records, manifest, "MOTHER_DECISION_FABRICATION")


def test_combined_censor_reason_must_be_preserved_losslessly():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_FINALIZED")
    row["payload"].update({
        "disposition": "CENSORED", "candidate_event_id": None,
        "canonical_censor_class": "SPLIT_BOUNDARY",
        "source_reason_code": "SPLIT_OR_DATA_END_BEFORE_RESOLUTION",
        "source_censor_reason": "SPLIT_BOUNDARY",
    })
    _assert_rejected(records, manifest, "CENSOR_REASON_NOT_LOSSLESS")


@pytest.mark.parametrize("event_time_ms", [1735689600001, 1735689600000000, -1000])
def test_timestamp_precision_and_unit_mismatch_are_rejected(event_time_ms):
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_OBSERVED")
    row["event_time_ms"] = event_time_ms
    _assert_rejected(records, manifest, "EVENT_TIME_(INVALID|PRECISION_MISMATCH)|SOURCE_TIMESTAMP_CONVERSION_INVALID")


def test_occurrence_key_cannot_be_promoted_to_structural_opportunity_identity():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "OCCURRENCE_OBSERVED")
    row["identity_refs"]["structural_opportunity_id"] = row["payload"]["occurrence_key"]
    _assert_rejected(records, manifest, "IDENTITY_PROMOTION")


def test_trace_source_time_must_match_exact_seconds_to_milliseconds_conversion():
    records, manifest = _fixture()
    row = next(r for r in records if r["record_type"] == "GATE_EVALUATED")
    row["event_time_ms"] += 1
    _assert_rejected(records, manifest, "EVENT_TIME_PRECISION_MISMATCH")


def test_hash_chain_tampering_is_rejected():
    records, manifest = _fixture()
    records[1]["payload"]["unvalidated_tamper_marker"] = "tampered"
    with pytest.raises(JournalV2ValidationError, match="PAYLOAD_HASH_MISMATCH"):
        validate_journal_v2(records, run_manifest=manifest)


def test_run_manifest_hash_tampering_is_rejected():
    records, manifest = _fixture()
    manifest["adapter_version"] = "other"
    with pytest.raises(JournalV2ValidationError, match="RUN_MANIFEST_HASH_MISMATCH"):
        validate_journal_v2(records, run_manifest=manifest)


def test_gate_rows_must_follow_occurrence_and_precede_finalization():
    records, manifest = _fixture()
    key = manifest["selected_occurrences"][0]["occurrence_key"]
    gate = next(r for r in records if r["record_type"] == "GATE_EVALUATED"
                and r["payload"]["occurrence_key"] == key)
    records.remove(gate)
    final_index = next(i for i, r in enumerate(records)
                       if r["record_type"] == "OCCURRENCE_FINALIZED"
                       and r["payload"]["occurrence_key"] == key)
    records.insert(final_index + 1, gate)
    _assert_rejected(records, manifest, "OCCURRENCE_GATE_CHRONOLOGY_INVALID")



def _many_fixture():
    records, manifest = _fixture()
    gate = manifest["gate_manifest"][1]
    gate.update({
        "cardinality": "MANY",
        "loop_id": "HOSTILE_TEST_LOOP",
        "loop_index_order": "DESCENDING",
    })
    manifest["manifest_sha256"] = canonical_sha256({
        k: v for k, v in manifest.items() if k != "manifest_sha256"
    })
    records[0]["payload"]["run_manifest_sha256"] = canonical_sha256(manifest)
    for key in [item["occurrence_key"] for item in manifest["selected_occurrences"]]:
        row = next(r for r in records if r["record_type"] == "GATE_EVALUATED"
                   and r["payload"]["occurrence_key"] == key
                   and r["payload"]["ordinal"] == 1)
        # A MANY occurrence records actual loop evaluations, not a singleton
        # branch-absence proof. Keep the fixture's source status consistent.
        row["payload"]["status"] = "PASS"
        row["payload"].pop("not_evaluated_reason", None)
        row["payload"]["source_loop_index"] = 1
        row["payload"]["source_evaluation_ordinal"] = 2
        duplicate = copy.deepcopy(row)
        duplicate["payload"]["source_loop_index"] = 0
        duplicate["payload"]["source_evaluation_ordinal"] = 3
        insert_at = records.index(row) + 1
        records.insert(insert_at, duplicate)
    records[-1]["payload"]["gate_record_count"] = 6
    return _seal(records), manifest


def test_v2_preserves_many_source_gate_evaluations_in_declared_order():
    records, manifest = _many_fixture()
    result = validate_journal_v2(records, run_manifest=manifest)
    assert result["valid"] is True
    assert result["gate_record_count"] == 6


def test_v2_rejects_duplicate_many_source_evaluation_index():
    records, manifest = _many_fixture()
    key = manifest["selected_occurrences"][0]["occurrence_key"]
    rows = [r for r in records if r["record_type"] == "GATE_EVALUATED"
            and r["payload"]["occurrence_key"] == key
            and r["payload"]["ordinal"] == 1]
    rows[1]["payload"]["source_loop_index"] = 1
    _assert_rejected(records, manifest, "GATE_LOOP_INDEX_NOT_UNIQUE")


def test_v2_rejects_many_source_evaluations_out_of_declared_order():
    records, manifest = _many_fixture()
    key = manifest["selected_occurrences"][0]["occurrence_key"]
    rows = [r for r in records if r["record_type"] == "GATE_EVALUATED"
            and r["payload"]["occurrence_key"] == key
            and r["payload"]["ordinal"] == 1]
    rows[0]["payload"]["source_loop_index"] = 0
    rows[1]["payload"]["source_loop_index"] = 1
    _assert_rejected(records, manifest, "GATE_LOOP_INDEX_ORDER_MISMATCH")
