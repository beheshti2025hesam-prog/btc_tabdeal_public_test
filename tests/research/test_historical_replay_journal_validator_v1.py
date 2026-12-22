import pytest

from research.historical_replay_journal_validator_v1 import (
    JournalValidationError,
    SCHEMA_VERSION,
    candidate_occurrence_key_v1,
    canonical_sha256,
    validate_journal_v1,
)


def _record(run_id, cid, record_type, seq, payload):
    return {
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
        "integrity": {},
    }


def _seal(records):
    previous = "0" * 64
    for index, row in enumerate(records[:-1]):
        row["sequence_no"] = index
        row["record_id"] = f"r-{index}"
        row["integrity"] = {
            "canonical_payload_sha256": canonical_sha256(row["payload"]),
            "previous_record_sha256": previous,
        }
        row["integrity"]["record_sha256"] = canonical_sha256(row)
        previous = row["integrity"]["record_sha256"]
    final = records[-1]
    final["sequence_no"] = len(records) - 1
    final["record_id"] = f"r-{len(records) - 1}"
    final["payload"]["integrity_root_sha256"] = previous
    final["integrity"] = {
        "canonical_payload_sha256": canonical_sha256(final["payload"]),
        "previous_record_sha256": previous,
    }
    final["integrity"]["record_sha256"] = canonical_sha256(final)
    return records


def _fixture(disposition="ENTRY_AUTHORIZED", terminal="EXIT_RESOLVED", pre_entry=False):
    run_id, cid = "run-test-001", "candidate-test-001"
    gate_manifest = [{"gate_id": "DATA_READY", "gate_version": "1", "ordinal": 0}]
    rows = [
        _record(run_id, None, "RUN_STARTED", 0, {"run_id": run_id, "gate_manifest": gate_manifest}),
        _record(run_id, cid, "CANDIDATE_OBSERVED", 1, {"observed_facts": {"direction": "LONG"}}),
        _record(run_id, cid, "IDENTITY_UNRESOLVED", 2, {"reason_codes": ["ANCHORS_NOT_FROZEN"]}),
        _record(run_id, cid, "GATE_EVALUATED", 3, {
            "gate_id": "DATA_READY", "gate_version": "1", "ordinal": 0,
            "status": "PASS", "reason_codes": [], "evidence_refs": ["sha256:fixture"],
        }),
        _record(run_id, cid, "DECISION_FINALIZED", 4, {"disposition": disposition}),
    ]
    if disposition == "ENTRY_AUTHORIZED":
        rows.extend([
            _record(run_id, cid, "ENTRY_SCHEDULED", 5, {"entry_time_ms": 1_800_000_000_005}),
            _record(run_id, cid, "ENTRY_RECORDED", 6, {"entry_price": "100.00"}),
        ])
    if terminal == "CENSORED":
        payload = {"reason_code": "SPLIT_BOUNDARY"}
    elif terminal == "EXIT_RESOLVED":
        payload = {"exit_price": "102.00", "exit_reason": "TARGET"}
    else:
        payload = {"reason_codes": ["NO_ENTRY"]}
    rows.append(_record(run_id, cid, terminal, len(rows), payload))
    rows.append(_record(run_id, None, "RUN_COMPLETED", len(rows), {
        "candidate_count": 1,
        "entered_count": 1 if disposition == "ENTRY_AUTHORIZED" else 0,
        "gate_record_count": 1,
        "terminal_counts": {
            "EXIT_RESOLVED": 1 if disposition == "ENTRY_AUTHORIZED" and terminal == "EXIT_RESOLVED" else 0,
            "CENSORED_PRE_ENTRY": 1 if disposition != "ENTRY_AUTHORIZED" and terminal == "CENSORED" else 0,
            "CENSORED_POST_ENTRY": 1 if disposition == "ENTRY_AUTHORIZED" and terminal == "CENSORED" else 0,
            "CLOSED_NO_ENTRY": 1 if disposition != "ENTRY_AUTHORIZED" and terminal == "CLOSED_NO_ENTRY" else 0,
            "ERROR_PRE_ENTRY": 1 if disposition != "ENTRY_AUTHORIZED" and terminal == "ERROR" else 0,
            "ERROR_POST_ENTRY": 1 if disposition == "ENTRY_AUTHORIZED" and terminal == "ERROR" else 0,
        },
        "integrity_root_sha256": "",
    }))
    manifest = {
        "run_id": run_id,
        "journal_schema_version": SCHEMA_VERSION,
        "gate_manifest": gate_manifest,
    }
    return _seal(rows), manifest


def test_valid_journal_passes_structural_validation():
    records, manifest = _fixture()
    result = validate_journal_v1(records, run_manifest=manifest)
    assert result["valid"] is True
    assert result["candidate_count"] == 1
    assert result["entered_count"] == 1
    assert result["gate_record_count"] == 1
    assert result["terminal_counts"]["EXIT_RESOLVED"] == 1
    assert result["scope"] == "STRUCTURAL_JOURNAL_ONLY"


def test_run_started_must_declare_gate_manifest():
    records, manifest = _fixture()
    records[0]["payload"].pop("gate_manifest")
    _seal(records)
    with pytest.raises(JournalValidationError, match="RUN_STARTED_GATE_MANIFEST_REQUIRED"):
        validate_journal_v1(records, run_manifest=manifest)


def test_run_started_gate_manifest_must_match_run_manifest_exactly():
    records, manifest = _fixture()
    manifest["gate_manifest"] = [{"gate_id": "DATA_READY", "gate_version": "2", "ordinal": 0}]
    _seal(records)
    with pytest.raises(JournalValidationError, match="RUN_STARTED_GATE_MANIFEST_MISMATCH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_run_started_run_id_must_match_manifest():
    records, manifest = _fixture()
    records[0]["payload"]["run_id"] = "another-run"
    _seal(records)
    with pytest.raises(JournalValidationError, match="RUN_STARTED_RUN_ID_MISMATCH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_missing_gate_row_fails_closed():
    records, manifest = _fixture()
    records = [r for r in records if r["record_type"] != "GATE_EVALUATED"]
    _seal(records)
    with pytest.raises(JournalValidationError, match="GATE_MANIFEST_COVERAGE"):
        validate_journal_v1(records, run_manifest=manifest)


def test_payload_tampering_is_detected():
    records, manifest = _fixture()
    records[1]["payload"]["observed_facts"]["direction"] = "SHORT"
    with pytest.raises(JournalValidationError, match="PAYLOAD_HASH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_partial_structural_identity_is_rejected():
    records, manifest = _fixture()
    records[1]["identity_refs"]["market_structure_id"] = "partial-id"
    with pytest.raises(JournalValidationError, match="PARTIAL_ID"):
        validate_journal_v1(records, run_manifest=manifest)


def test_entry_without_authorization_is_rejected():
    records, manifest = _fixture()
    records[4]["payload"]["disposition"] = "NO_TRADE"
    _seal(records)
    with pytest.raises(JournalValidationError, match="ENTRY_WITHOUT_AUTHORIZATION"):
        validate_journal_v1(records, run_manifest=manifest)


def test_normal_non_entry_requires_closed_no_entry_terminal():
    records, manifest = _fixture(disposition="NO_TRADE", terminal="CLOSED_NO_ENTRY")
    result = validate_journal_v1(records, run_manifest=manifest)
    assert result["entered_count"] == 0


def test_pre_entry_censor_is_terminal_but_not_counted_as_entry():
    records, manifest = _fixture(disposition="ENTRY_NOT_ELIGIBLE", terminal="CENSORED")
    result = validate_journal_v1(records, run_manifest=manifest)
    assert result["entered_count"] == 0


def test_pre_entry_censor_cannot_claim_entry_authorized():
    records, manifest = _fixture(disposition="ENTRY_AUTHORIZED", terminal="CENSORED")
    records = [r for r in records if r["record_type"] not in {"ENTRY_SCHEDULED", "ENTRY_RECORDED"}]
    records[-1]["payload"]["entered_count"] = 0
    _seal(records)
    with pytest.raises(JournalValidationError, match="ENTRY_SCHEDULE_CARDINALITY"):
        validate_journal_v1(records, run_manifest=manifest)


def test_duplicate_terminal_is_rejected():
    records, manifest = _fixture(disposition="NO_TRADE", terminal="CLOSED_NO_ENTRY")
    terminal = next(r for r in records if r["record_type"] == "CLOSED_NO_ENTRY")
    duplicate = dict(terminal)
    duplicate["payload"] = {"reason_codes": ["DUPLICATE"]}
    records.insert(-1, duplicate)
    _seal(records)
    with pytest.raises(JournalValidationError, match="LIFECYCLE_TERMINAL_CARDINALITY"):
        validate_journal_v1(records, run_manifest=manifest)



def test_run_completed_terminal_count_mismatch_fails_closed():
    records, manifest = _fixture(disposition="NO_TRADE", terminal="CLOSED_NO_ENTRY")
    records[-1]["payload"]["terminal_counts"]["CLOSED_NO_ENTRY"] = 0
    _seal(records)
    with pytest.raises(JournalValidationError, match="COMPLETED_TERMINAL_COUNTS_MISMATCH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_pre_entry_and_post_entry_censor_counts_are_separate():
    pre_records, pre_manifest = _fixture(disposition="ENTRY_NOT_ELIGIBLE", terminal="CENSORED")
    pre_result = validate_journal_v1(pre_records, run_manifest=pre_manifest)
    assert pre_result["terminal_counts"]["CENSORED_PRE_ENTRY"] == 1
    assert pre_result["terminal_counts"]["CENSORED_POST_ENTRY"] == 0

    post_records, post_manifest = _fixture(disposition="ENTRY_AUTHORIZED", terminal="CENSORED")
    post_result = validate_journal_v1(post_records, run_manifest=post_manifest)
    assert post_result["terminal_counts"]["CENSORED_PRE_ENTRY"] == 0
    assert post_result["terminal_counts"]["CENSORED_POST_ENTRY"] == 1


def test_terminal_counts_must_reconcile_to_candidate_count():
    records, manifest = _fixture(disposition="NO_TRADE", terminal="CLOSED_NO_ENTRY")
    records[-1]["payload"]["terminal_counts"]["ERROR_PRE_ENTRY"] = 1
    _seal(records)
    with pytest.raises(JournalValidationError, match="COMPLETED_TERMINAL_COUNTS_MISMATCH"):
        validate_journal_v1(records, run_manifest=manifest)


def test_pre_entry_and_post_entry_errors_are_separately_reconciled():
    pre_records, pre_manifest = _fixture(disposition="ERROR", terminal="ERROR")
    pre_result = validate_journal_v1(pre_records, run_manifest=pre_manifest)
    assert pre_result["terminal_counts"]["ERROR_PRE_ENTRY"] == 1
    assert pre_result["terminal_counts"]["ERROR_POST_ENTRY"] == 0

    post_records, post_manifest = _fixture(disposition="ENTRY_AUTHORIZED", terminal="ERROR")
    post_result = validate_journal_v1(post_records, run_manifest=post_manifest)
    assert post_result["terminal_counts"]["ERROR_PRE_ENTRY"] == 0
    assert post_result["terminal_counts"]["ERROR_POST_ENTRY"] == 1


def test_occurrence_key_is_deterministic_for_same_inputs():
    args = {
        "run_id": "run-2024-a",
        "adapter_id": "range",
        "adapter_version": "2.1",
        "decision_candle_id": "BTC_USDT:15m:1735689600",
        "evaluation_ordinal": 42,
    }
    assert candidate_occurrence_key_v1(**args) == candidate_occurrence_key_v1(**args)


@pytest.mark.parametrize(
    ("field", "changed"),
    [
        ("run_id", "run-2024-b"),
        ("adapter_id", "sde-wave02"),
        ("adapter_version", "2.2"),
        ("decision_candle_id", "BTC_USDT:15m:1735690500"),
        ("evaluation_ordinal", 43),
    ],
)
def test_occurrence_key_changes_when_any_identity_component_changes(field, changed):
    args = {
        "run_id": "run-2024-a",
        "adapter_id": "range",
        "adapter_version": "2.1",
        "decision_candle_id": "BTC_USDT:15m:1735689600",
        "evaluation_ordinal": 42,
    }
    changed_args = dict(args)
    changed_args[field] = changed
    assert candidate_occurrence_key_v1(**args) != candidate_occurrence_key_v1(**changed_args)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("run_id", "", "OCCURRENCE_KEY_RUN_ID_INVALID"),
        ("adapter_id", " ", "OCCURRENCE_KEY_ADAPTER_ID_INVALID"),
        ("adapter_version", "", "OCCURRENCE_KEY_ADAPTER_VERSION_INVALID"),
        ("decision_candle_id", " candle-1", "OCCURRENCE_KEY_DECISION_CANDLE_ID_INVALID"),
        ("evaluation_ordinal", -1, "OCCURRENCE_KEY_EVALUATION_ORDINAL_INVALID"),
        ("evaluation_ordinal", True, "OCCURRENCE_KEY_EVALUATION_ORDINAL_INVALID"),
    ],
)
def test_occurrence_key_rejects_invalid_identity_components(field, value, error):
    args = {
        "run_id": "run-2024-a",
        "adapter_id": "range",
        "adapter_version": "2.1",
        "decision_candle_id": "BTC_USDT:15m:1735689600",
        "evaluation_ordinal": 42,
    }
    args[field] = value
    with pytest.raises(JournalValidationError, match=error):
        candidate_occurrence_key_v1(**args)


from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    evaluation_ordinal_map_v1,
)


def _selection_manifest(**overrides):
    args = {
        "dataset_manifest_sha256": "a" * 64,
        "split_id": "development-2023",
        "split_start_open_time_inclusive": 1672531200,
        "split_end_open_time_exclusive": 1704067200,
        "timeframe": "15m",
        "timeframe_seconds": 900,
        "selection_policy": {"stride": 1, "ordering": "chronological"},
        "selected_decision_candle_ids": ["BTC_USDT:15m:1672531200", "BTC_USDT:15m:1672532100"],
    }
    args.update(overrides)
    return build_evaluation_selection_manifest_v1(**args)


def test_selection_manifest_is_deterministic_and_ordinals_precede_filtering():
    ids = ["BTC_USDT:15m:1672531200", "BTC_USDT:15m:1672532100", "BTC_USDT:15m:1672533000"]
    assert evaluation_ordinal_map_v1(ids) == {ids[0]: 0, ids[1]: 1, ids[2]: 2}
    assert _selection_manifest(selected_decision_candle_ids=ids) == _selection_manifest(
        selected_decision_candle_ids=ids
    )


@pytest.mark.parametrize("change", [
    {"dataset_manifest_sha256": "b" * 64},
    {"split_end_open_time_exclusive": 1704066300},
    {"timeframe": "1h", "timeframe_seconds": 3600},
    {"selection_policy": {"stride": 2, "ordering": "chronological"}},
    {"selected_decision_candle_ids": ["BTC_USDT:15m:1672532100", "BTC_USDT:15m:1672531200"]},
    {"selected_decision_candle_ids": ["BTC_USDT:15m:1672531200"]},
])
def test_selection_manifest_digest_changes_when_source_or_selection_changes(change):
    assert _selection_manifest(**change)["manifest_sha256"] != _selection_manifest()["manifest_sha256"]


def test_selection_manifest_rejects_duplicate_decision_candle_ids():
    with pytest.raises(JournalValidationError, match="JOURNAL_SELECTION_DUPLICATE_CANDLE_ID"):
        _selection_manifest(selected_decision_candle_ids=["same", "same"])


def test_selection_manifest_fails_closed_for_missing_dataset_digest_or_rows():
    with pytest.raises(JournalValidationError, match="JOURNAL_SELECTION_DATASET_DIGEST_INVALID"):
        _selection_manifest(dataset_manifest_sha256="missing")
    with pytest.raises(JournalValidationError, match="JOURNAL_SELECTION_ROWS_REQUIRED"):
        _selection_manifest(selected_decision_candle_ids=[])


from research.historical_replay_journal_validator_v1 import validate_split_decision_rows_v1


def test_range_split_boundary_excludes_decision_close_at_exclusive_end():
    # 15m decision candle closes exactly at split end: adapter skips it.
    with pytest.raises(JournalValidationError, match="JOURNAL_SELECTION_DECISION_CLOSE_OUTSIDE_SPLIT"):
        validate_split_decision_rows_v1(
            selected_decision_open_times=[1000, 1900],
            split_start_open_time_inclusive=1000,
            split_end_open_time_exclusive=2800,
            timeframe_seconds=900,
        )
    assert validate_split_decision_rows_v1(
        selected_decision_open_times=[1000],
        split_start_open_time_inclusive=1000,
        split_end_open_time_exclusive=2800,
        timeframe_seconds=900,
    ) == (0,)


def test_sde_split_boundary_excludes_decision_close_at_exclusive_end():
    with pytest.raises(JournalValidationError, match="JOURNAL_SELECTION_DECISION_CLOSE_OUTSIDE_SPLIT"):
        validate_split_decision_rows_v1(
            selected_decision_open_times=[1000, 15400],
            split_start_open_time_inclusive=1000,
            split_end_open_time_exclusive=29800,
            timeframe_seconds=14400,
        )
    assert validate_split_decision_rows_v1(
        selected_decision_open_times=[1000],
        split_start_open_time_inclusive=1000,
        split_end_open_time_exclusive=29800,
        timeframe_seconds=14400,
    ) == (0,)


@pytest.mark.parametrize("stamps,error", [
    ([1000, 1000], "JOURNAL_SELECTION_CANDLE_ORDER_INVALID"),
    ([1900, 1000], "JOURNAL_SELECTION_CANDLE_ORDER_INVALID"),
    ([1000, 2000], "JOURNAL_SELECTION_CANDLE_CADENCE_INVALID"),
    ([True], "JOURNAL_SELECTION_CANDLE_TIME_INVALID"),
])
def test_split_decision_row_contract_rejects_ambiguous_rows(stamps, error):
    with pytest.raises(JournalValidationError, match=error):
        validate_split_decision_rows_v1(
            selected_decision_open_times=stamps,
            split_start_open_time_inclusive=1000,
            split_end_open_time_exclusive=50000,
            timeframe_seconds=900,
        )


def _option_a_exit_journal():
    records, manifest = _fixture()
    exit_record = next(row for row in records if row["record_type"] == "EXIT_RESOLVED")
    exit_open = exit_record["event_time_ms"]
    split_end = exit_open + 900_000
    policy = {
        "policy_id": "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1",
        "timeframe_seconds": 900,
        "splits": [{
            "split_id": "development-15m",
            "start_open_time_inclusive_ms": exit_open,
            "end_open_time_exclusive_ms": split_end,
        }],
    }
    manifest["split_exit_close_policy"] = policy
    records[0]["payload"]["split_exit_close_policy"] = {
        **policy, "splits": [dict(row) for row in policy["splits"]],
    }
    exit_record["payload"].update({
        "split_id": "development-15m",
        "exit_close_time_ms": split_end,
    })
    return _seal(records), manifest, exit_record, split_end


def test_journal_option_a_accepts_exit_candle_close_equal_to_split_end():
    records, manifest, _, split_end = _option_a_exit_journal()
    result = validate_journal_v1(records, run_manifest=manifest)
    resolved = next(row for row in records if row["record_type"] == "EXIT_RESOLVED")
    assert result["valid"] is True
    assert resolved["event_time_ms"] < split_end
    assert resolved["payload"]["exit_close_time_ms"] == split_end


def test_journal_option_a_rejects_exit_candle_close_after_split_end():
    records, manifest, _, split_end = _option_a_exit_journal()
    manifest["split_exit_close_policy"]["splits"][0]["end_open_time_exclusive_ms"] = split_end - 1
    records[0]["payload"]["split_exit_close_policy"] = {
        **manifest["split_exit_close_policy"],
        "splits": [dict(row) for row in manifest["split_exit_close_policy"]["splits"]],
    }
    _seal(records)
    with pytest.raises(JournalValidationError, match="JOURNAL_EXIT_CLOSE_AFTER_SPLIT_END"):
        validate_journal_v1(records, run_manifest=manifest)


def test_journal_option_a_requires_started_record_to_bind_exact_policy():
    records, manifest, _, _ = _option_a_exit_journal()
    records[0]["payload"]["split_exit_close_policy"]["timeframe_seconds"] = 3600
    _seal(records)
    with pytest.raises(
        JournalValidationError, match="JOURNAL_RUN_STARTED_SPLIT_EXIT_POLICY_MISMATCH"
    ):
        validate_journal_v1(records, run_manifest=manifest)


def test_journal_option_a_rejects_unknown_policy_id():
    records, manifest, _, _ = _option_a_exit_journal()
    manifest["split_exit_close_policy"]["policy_id"] = "ALLOW_SOMETHING_ELSE"
    records[0]["payload"]["split_exit_close_policy"] = {
        **manifest["split_exit_close_policy"],
        "splits": [dict(row) for row in manifest["split_exit_close_policy"]["splits"]],
    }
    _seal(records)
    with pytest.raises(JournalValidationError, match="JOURNAL_SPLIT_EXIT_POLICY_ID_INVALID"):
        validate_journal_v1(records, run_manifest=manifest)
