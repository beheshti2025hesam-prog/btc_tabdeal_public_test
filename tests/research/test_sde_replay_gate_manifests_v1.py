import copy

import pytest

from research.sde_replay_gate_manifests_v1 import (
    GateManifestTraceError,
    RANGE_V2_GATE_MANIFEST,
    WAVE02_V2_GATE_MANIFEST,
    validate_predicate_trace,
)


def _row(spec, *, order=0, result="PASS", evaluation_index=None):
    row = {
        "schema": (
            "hes_range_engine_predicate_trace_v1"
            if spec["trace_contract_version"] == "RANGE-ENGINE-PREDICATE-TRACE-v1"
            else "hes_range_adapter_predicate_trace_v1"
            if spec["trace_contract_version"] == "RANGE-ADAPTER-PREDICATE-TRACE-v1"
            else "hes_range_diagnostic_predicate_trace_v1"
            if spec["trace_contract_version"] == "RANGE-DIAGNOSTIC-PREDICATE-TRACE-v1"
            else "hes_sde_wave02_predicate_trace_v1"
        ),
        "trace_version": spec["trace_contract_version"],
        "provenance": spec["provenance_namespace"],
        "check_id": spec["check_id"],
        "check_version": spec["check_version"],
        "source_function": spec["source_function"],
        "source_version": spec["source_version"],
        "evaluation_order": order,
        "result": result,
        "reason_code": "HOSTILE_TEST_FAILURE" if result == "FAIL" else None,
        "evaluated_at": 1_735_689_600,
        "input_evidence_sha256": "a" * 64,
    }
    if evaluation_index is not None:
        row["evaluation_index"] = evaluation_index
    return row


def test_frozen_manifests_have_unique_source_scoped_gate_identities():
    for manifest in (RANGE_V2_GATE_MANIFEST, WAVE02_V2_GATE_MANIFEST):
        entries = manifest["entries"]
        keys = [
            (e["provenance_namespace"], e["source_function"], e["check_id"])
            for e in entries
        ]
        assert len(keys) == len(set(keys))
        assert all(e["check_version"] and e["source_version"] for e in entries)
        assert all(e["trace_contract_version"] and e["branch_id"] for e in entries)
        assert [e["ordinal"] for e in entries] == list(range(len(entries)))
        assert all(e["conditional"] is (e["branch_id"] != "ALWAYS" or e.get("applicability_controller") is not None) for e in entries)
        for entry in entries:
            if entry["check_id"] in {"LONG_SETUP_SELECTED", "SHORT_SETUP_SELECTED", "LONG_RANGE_GEOMETRY", "SHORT_RANGE_GEOMETRY"}:
                assert entry["branch_controller"]["check_id"]
        assert all(e["cardinality"] in {"ONE", "MANY"} for e in entries)


def test_range_manifest_covers_all_current_engine_and_adapter_predicates():
    ids = {e["check_id"] for e in RANGE_V2_GATE_MANIFEST["entries"]}
    assert ids == {
        "INPUT_SCOPE", "OBSERVATION_TIME_AWARE", "COST_MODEL_PRESENT",
        "SERIES_15M_VALID", "SERIES_1H_VALID", "SERIES_4H_VALID",
        "OBSERVATION_BOUND_TO_LAST_15M_CLOSE", "CORE_RANGE_FEATURES_AVAILABLE",
        "RANGE_WIDTH_BOUNDS", "RANGE_PERSISTENCE", "TWO_SIDED_BOUNDARY_TOUCHES",
        "BOUNDARY_TOUCH_PERSISTENCE", "RANGE_CLASSIFIER", "TREND_STRENGTH",
        "HTF_DIRECTIONAL_PRESSURE", "UNAMBIGUOUS_SWEEP_RECLAIM",
        "LONG_SETUP_SELECTED", "SHORT_SETUP_SELECTED", "LONG_RANGE_GEOMETRY", "SHORT_RANGE_GEOMETRY",
        "POSITIVE_PRICE_AND_NONNEGATIVE_COST", "FINITE_COST_ADJUSTED_GEOMETRY",
        "COST_ADJUSTED_NET_RR_FLOOR", "RESEARCH_CANDIDATE_FINALIZED",
        "DIAG_CANDIDATE_TYPE_VALID", "DIAG_FEATURES_AND_WINDOW_AVAILABLE",
        "DIAG_CLOSED_15M_WINDOW_VALID", "DIAG_ATR_VALID",
        "DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW", "DIAG_RANGE_WIDTH",
        "DIAG_RANGE_PERSISTENCE", "DIAG_TWO_SIDED_BOUNDARY_INTERACTION",
        "DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO", "DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION",
        "DIAG_UPPER_TOUCH_COUNT_AT_LEAST_TWO", "DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION",
        "DIAG_BOUNDARY_TOUCH_PERSISTENCE", "DIAG_RANGE_CLASSIFIER",
        "DIAG_TREND_STRENGTH", "DIAG_HIGHER_TIMEFRAME_DIRECTIONAL_PRESSURE",
        "DIAG_BOUNDARY_SWEEP_RECLAIM_REVERSAL", "DIAG_LONG_SETUP_SELECTED",
        "DIAG_SHORT_SETUP_SELECTED", "DIAG_LONG_ENTRY_STOP_TARGET_GEOMETRY",
        "DIAG_SHORT_ENTRY_STOP_TARGET_GEOMETRY", "DIAG_NET_RR_AVAILABLE",
        "DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY",
        "DIAG_ENGINE_FIRST_FAILURE_PARITY", "CAUSAL_MULTITIMEFRAME_WARMUP", "RANGE_DIAGNOSTIC_COMPLETE",
        "RANGE_REGIME_CLASSIFICATION",
        "DISCOVERED_MOTIF_MATCH", "ENGINE_RESEARCH_CANDIDATE",
        "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
        "ADAPTER_OVERLAP_LOCK_CLEAR", "NEXT_OPEN_LONG_GEOMETRY_VALID",
    }


def test_wave02_manifest_covers_regime_signal_candidate_and_adapter_predicates():
    ids = {e["check_id"] for e in WAVE02_V2_GATE_MANIFEST["entries"]}
    assert ids == {
        "REGIME_WINDOW_WARMUP", "REGIME_BULL_CLASSIFIER", "REGIME_BEAR_CLASSIFIER",
        "REGIME_RANGE_BRANCH_SELECTED", "REGIME_RANGE_CLASSIFIER",
        "REGIME_TRANSITION_BRANCH_SELECTED", "REGIME_TRANSITION_FALLBACK",
        "HYPOTHESIS_IS_RANGE", "HYPOTHESIS_IS_BULL_OR_BEAR",
        "REGIME_LABEL_AVAILABLE", "RANGE_SIGNAL_WARMUP_APPLICABLE", "SIGNAL_WARMUP_APPLICABLE",
        "RANGE_ENGINE_APPLICABLE", "COMPRESSION_ENGINE_APPLICABLE", "SIGNAL_AVAILABLE",
        "RANGE_REGIME_MATCH", "RANGE_SIGNAL_WARMUP", "EXPECTED_REGIME_MATCH", "SIGNAL_WARMUP", "EXPECTED_REGIME",
        "SIGNAL_WARMUP_AND_ATR", "REFERENCE_WINDOW_COMPLETE", "REFERENCE_WINDOWS_COMPLETE",
        "COMPRESSION_RANGE_AT_OR_BELOW_Q20", "BULL_HYPOTHESIS_SELECTED",
        "BEAR_HYPOTHESIS_SELECTED", "QUOTE_VOLUME_SPIKE",
        "BULL_BREAKOUT", "BEAR_BREAKDOWN", "EXPECTED_RANGE_REGIME",
        "RANGE_SIGNAL_WARMUP_AND_ATR", "VALUE_AREA_AVAILABLE",
        "VALUE_AREA_UPPER_CROSS", "VALUE_AREA_LOWER_CROSS", "VALUE_AREA_CROSS_SCAN_COMPLETE",
        "SHORT_VALUE_AREA_REENTRY", "SHORT_POC_TARGET_VALID",
        "LONG_REENTRY_PATH_SELECTED", "LONG_VALUE_AREA_REENTRY", "NEXT_OPEN_WITHIN_SPLIT",
        "NEXT_OPEN_CONTIGUOUS", "SIGNAL_DIRECTION_VALID", "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT", "LONG_RISK_POSITIVE", "LONG_TARGET_ABOVE_ENTRY",
        "SHORT_RISK_POSITIVE", "SHORT_TARGET_BELOW_ENTRY",
        "CANDIDATE_GEOMETRY_PASSED", "CANDIDATE_RECORD_CONSTRUCTED",
        "CANDIDATE_CONSTRUCTION_ATTEMPTED", "ADAPTER_OVERLAP_LOCK_CLEAR",
        "ADAPTER_NEXT_OPEN_RISK_POSITIVE", "ADAPTER_OUTCOME_EVALUATION_STARTED",
    }


def test_observed_trace_rows_must_match_exact_manifest_source_and_version():
    spec = RANGE_V2_GATE_MANIFEST["entries"][0]
    row = _row(spec)
    result = validate_predicate_trace([row], manifest=RANGE_V2_GATE_MANIFEST)
    assert result["valid"] is True
    assert result["scope"] == "OBSERVED_SOURCE_TRACE_TO_FROZEN_MANIFEST_ONLY"

    hostile = copy.deepcopy(row)
    hostile["source_function"] = "invented_mother_gate"
    with pytest.raises(GateManifestTraceError, match="CHECK_NOT_IN_MANIFEST"):
        validate_predicate_trace([hostile], manifest=RANGE_V2_GATE_MANIFEST)

    hostile = copy.deepcopy(row)
    hostile["source_version"] = "future-version"
    with pytest.raises(GateManifestTraceError, match="SOURCE_VERSION_MISMATCH"):
        validate_predicate_trace([hostile], manifest=RANGE_V2_GATE_MANIFEST)


def test_manifest_rejects_fabricated_pass_reason_and_missing_failure_reason():
    spec = RANGE_V2_GATE_MANIFEST["entries"][0]
    hostile = _row(spec)
    hostile["reason_code"] = "MADE_UP"
    with pytest.raises(GateManifestTraceError, match="PASS_REASON_MUST_BE_NULL"):
        validate_predicate_trace([hostile], manifest=RANGE_V2_GATE_MANIFEST)

    hostile = _row(spec, result="FAIL")
    hostile["reason_code"] = None
    with pytest.raises(GateManifestTraceError, match="FAILURE_REASON_REQUIRED"):
        validate_predicate_trace([hostile], manifest=RANGE_V2_GATE_MANIFEST)


def test_singleton_check_cannot_be_duplicated_and_trace_order_is_contiguous():
    spec = RANGE_V2_GATE_MANIFEST["entries"][0]
    first = _row(spec, order=0)
    duplicate = _row(spec, order=1)
    with pytest.raises(GateManifestTraceError, match="SINGLETON_DUPLICATED"):
        validate_predicate_trace([first, duplicate], manifest=RANGE_V2_GATE_MANIFEST)

    second_spec = RANGE_V2_GATE_MANIFEST["entries"][1]
    bad_order = _row(second_spec, order=2)
    with pytest.raises(GateManifestTraceError, match="ORDER_INVALID"):
        validate_predicate_trace([first, bad_order], manifest=RANGE_V2_GATE_MANIFEST)


def test_many_check_preserves_descending_source_loop_order_without_fabrication():
    spec = next(e for e in WAVE02_V2_GATE_MANIFEST["entries"]
                if e["check_id"] == "REFERENCE_WINDOW_COMPLETE")
    trace = [
        _row(spec, order=0, evaluation_index=54),
        _row(spec, order=1, evaluation_index=53),
        _row(spec, order=2, evaluation_index=52),
    ]
    assert validate_predicate_trace(trace, manifest=WAVE02_V2_GATE_MANIFEST)["valid"] is True
    trace[2]["evaluation_index"] = 53
    with pytest.raises(GateManifestTraceError, match="LOOP_INDEX_NOT_UNIQUE"):
        validate_predicate_trace(trace, manifest=WAVE02_V2_GATE_MANIFEST)


def test_empty_trace_and_unmapped_namespace_fail_closed():
    with pytest.raises(GateManifestTraceError, match="TRACE_EMPTY"):
        validate_predicate_trace([], manifest=RANGE_V2_GATE_MANIFEST)
    spec = WAVE02_V2_GATE_MANIFEST["entries"][0]
    row = _row(spec)
    row["provenance"] = "MOTHER_GATE"
    with pytest.raises(GateManifestTraceError, match="CHECK_NOT_IN_MANIFEST"):
        validate_predicate_trace([row], manifest=WAVE02_V2_GATE_MANIFEST)


def test_trace_manifest_does_not_infer_missing_checks_or_semantic_authority():
    spec = RANGE_V2_GATE_MANIFEST["entries"][0]
    result = validate_predicate_trace([_row(spec)], manifest=RANGE_V2_GATE_MANIFEST)
    assert "absence/short-circuit explanation for unobserved checks" in result["not_certified"]
    assert "Mother or central Risk Gate authority" in result["not_certified"]


def test_not_evaluated_trace_requires_explicit_branch_nonentry_reason():
    spec = next(e for e in RANGE_V2_GATE_MANIFEST["entries"]
                if e["check_id"] == "DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION")
    row = _row(spec, result="NOT_EVALUATED")
    row["reason_code"] = "BRANCH_NOT_ENTERED:LOWER_TOUCH_COUNT_BELOW_TWO"
    assert validate_predicate_trace([row], manifest=RANGE_V2_GATE_MANIFEST)["valid"] is True

    row["reason_code"] = "UNKNOWN"
    with pytest.raises(GateManifestTraceError, match="NOT_EVALUATED_REASON_INVALID"):
        validate_predicate_trace([row], manifest=RANGE_V2_GATE_MANIFEST)


def test_wave02_many_entries_freeze_source_loop_identity_and_index_order():
    by_id = {entry["check_id"]: entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]}
    assert by_id["REFERENCE_WINDOW_COMPLETE"]["loop_id"] == "COMPRESSION_REFERENCE_WINDOWS"
    def controller_ids(check_id):
        return [
            item["identity"]["check_id"]
            for item in by_id[check_id]["branch_controller"]["controllers"]
        ]
    assert controller_ids("LONG_RISK_POSITIVE") == ["SIGNAL_DIRECTION_IS_LONG", "NEXT_OPEN_CONTIGUOUS"]
    assert controller_ids("SHORT_RISK_POSITIVE") == ["SIGNAL_DIRECTION_IS_SHORT", "NEXT_OPEN_CONTIGUOUS"]
    for check_id in ("BULL_BREAKOUT", "BEAR_BREAKDOWN"):
        controller = by_id[check_id]["applicability_controller"]
        assert controller["version"] == "v2" and controller["mode"] == "ANY"
        controller_ids = [row["identity"]["check_id"] for row in controller["controllers"]]
        assert controller_ids == [
            "COMPRESSION_ENGINE_APPLICABLE", "COMPRESSION_RANGE_AT_OR_BELOW_Q20",
            "REFERENCE_WINDOWS_COMPLETE",
        ]
    compression_entries = [
        entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]
        if entry["source_function"] == "compression_signal"
    ]
    assert all(
        entry.get("applicability_controller") is not None
        for entry in compression_entries
    )
    assert by_id["RANGE_SIGNAL_WARMUP"]["applicability_controller"]["check_id"] == "RANGE_SIGNAL_WARMUP_APPLICABLE"
    assert by_id["SIGNAL_WARMUP"]["applicability_controller"]["check_id"] == "SIGNAL_WARMUP_APPLICABLE"
    assert by_id["RANGE_ENGINE_APPLICABLE"]["flow_order"] == 63
    assert by_id["COMPRESSION_ENGINE_APPLICABLE"]["flow_order"] == 64
    range_entries = [
        entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]
        if entry["source_function"] == "range_signal"
    ]
    assert all(
        entry["applicability_controller"]["check_id"] == "RANGE_ENGINE_APPLICABLE"
        for entry in range_entries
    )
    assert by_id["SIGNAL_DIRECTION_IS_LONG"]["branch_id"] == "ALWAYS"
    assert by_id["SIGNAL_DIRECTION_IS_SHORT"]["branch_id"] == "ALWAYS"
    assert by_id["EXPECTED_RANGE_REGIME"]["branch_id"] == "ALWAYS"
    assert by_id["EXPECTED_RANGE_REGIME"].get("branch_controller") is None
    assert by_id["BULL_HYPOTHESIS_SELECTED"]["branch_id"] == "COMPRESSION_PASSED_FOR_HYPOTHESES"
    assert by_id["BEAR_HYPOTHESIS_SELECTED"]["branch_id"] == "COMPRESSION_PASSED_FOR_HYPOTHESES"
    def controller_ids(check_id):
        return [
            item["identity"]["check_id"]
            for item in by_id[check_id]["branch_controller"]["controllers"]
        ]
    assert controller_ids("RANGE_REGIME_MATCH") == [
        "HYPOTHESIS_IS_RANGE", "REGIME_LABEL_AVAILABLE"
    ]
    assert controller_ids("RANGE_SIGNAL_WARMUP") == [
        "HYPOTHESIS_IS_RANGE", "REGIME_LABEL_AVAILABLE"
    ]
    assert controller_ids("EXPECTED_REGIME_MATCH") == [
        "HYPOTHESIS_IS_BULL_OR_BEAR", "REGIME_LABEL_AVAILABLE"
    ]
    assert controller_ids("SIGNAL_WARMUP") == [
        "HYPOTHESIS_IS_BULL_OR_BEAR", "REGIME_LABEL_AVAILABLE"
    ]
    assert by_id["REFERENCE_WINDOW_COMPLETE"]["loop_index_order"] == "DESCENDING"
    for check_id in ("VALUE_AREA_UPPER_CROSS", "VALUE_AREA_LOWER_CROSS"):
        assert by_id[check_id]["loop_id"] == "VALUE_AREA_CROSS_SCAN"
        assert by_id[check_id]["loop_index_order"] == "ASCENDING"
    assert by_id["VALUE_AREA_UPPER_CROSS"]["flow_order"] == by_id["VALUE_AREA_LOWER_CROSS"]["flow_order"]
    assert all("loop_id" not in entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]
               if entry["cardinality"] == "ONE")


def test_range_diagnostic_directional_geometry_has_source_bound_branch_controllers():
    by_id = {entry["check_id"]: entry for entry in RANGE_V2_GATE_MANIFEST["entries"]}
    for target, branch, controller in (
        ("DIAG_LONG_ENTRY_STOP_TARGET_GEOMETRY", "LONG_SETUP_SELECTED", "DIAG_LONG_SETUP_SELECTED"),
        ("DIAG_SHORT_ENTRY_STOP_TARGET_GEOMETRY", "SHORT_SETUP_SELECTED", "DIAG_SHORT_SETUP_SELECTED"),
    ):
        entry = by_id[target]
        assert entry["branch_id"] == branch
        assert entry["branch_controller"]["source_function"] == "diagnose_range_candidate"
        assert entry["branch_controller"]["check_id"] == controller
        assert by_id[controller]["source_function"] == "diagnose_range_candidate"


def test_range_manifest_binds_diagnostic_completion_to_its_adapter_controller():
    by_id = {entry["check_id"]: entry for entry in RANGE_V2_GATE_MANIFEST["entries"]}
    entry = by_id["RANGE_REGIME_CLASSIFICATION"]
    assert entry["branch_controller"] == {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "build_blackbox_range_v2_adapter",
        "check_id": "RANGE_DIAGNOSTIC_COMPLETE",
        "check_version": "v1",
        "result_to_selected": {"PASS": True, "FAIL": False},
    }

def test_wave02_adapter_manifest_binds_candidate_overlap_and_next_open_branches():
    entries = {row["check_id"]: row for row in WAVE02_V2_GATE_MANIFEST["entries"]}
    assert WAVE02_V2_GATE_MANIFEST["manifest_version"] == "SDE-WAVE02-GATE-MANIFEST-v23"
    assert entries["ADAPTER_OVERLAP_LOCK_CLEAR"]["branch_id"] == "CANDIDATE_CONSTRUCTED"
    assert entries["ADAPTER_OVERLAP_LOCK_CLEAR"]["branch_controller"] == {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "sde_wave02_adapter",
        "check_id": "CANDIDATE_CONSTRUCTION_ATTEMPTED",
        "check_version": "v1",
        "result_to_selected": {"PASS": True, "FAIL": False},
    }
    assert entries["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["branch_id"] == "OVERLAP_LOCK_CLEAR"
    next_open_applicability = entries["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["applicability_controller"]
    assert next_open_applicability["version"] == "v2"
    assert next_open_applicability["mode"] == "ANY"
    assert {
        item["identity"]["check_id"] for item in next_open_applicability["controllers"]
    } == {"SIGNAL_AVAILABLE", "CANDIDATE_CONSTRUCTION_ATTEMPTED"}
    assert entries["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["branch_controller"]["check_id"] == "ADAPTER_OVERLAP_LOCK_CLEAR"
    assert entries["SIGNAL_AVAILABLE"]["flow_order"] == 225
    assert entries["CANDIDATE_CONSTRUCTION_ATTEMPTED"]["branch_id"] == "SIGNAL_AVAILABLE"
    assert entries["SIGNAL_DIRECTION_VALID"]["applicability_controller"]["check_id"] == "SIGNAL_AVAILABLE"
    outcome_applicability = entries["ADAPTER_OUTCOME_EVALUATION_STARTED"]["applicability_controller"]
    assert outcome_applicability["version"] == "v2"
    assert outcome_applicability["mode"] == "ANY"
    assert {
        item["identity"]["check_id"] for item in outcome_applicability["controllers"]
    } == {
        "SIGNAL_AVAILABLE", "CANDIDATE_CONSTRUCTION_ATTEMPTED",
        "ADAPTER_OVERLAP_LOCK_CLEAR", "ADAPTER_NEXT_OPEN_RISK_POSITIVE",
    }
    assert entries["EXPECTED_RANGE_REGIME"]["applicability_controller"]["check_id"] == "RANGE_ENGINE_APPLICABLE"
    assert entries["EXPECTED_RANGE_REGIME"]["conditional"] is True
    assert entries["ADAPTER_OUTCOME_EVALUATION_STARTED"]["branch_id"] == "NEXT_OPEN_RISK_POSITIVE"
    assert entries["ADAPTER_OUTCOME_EVALUATION_STARTED"]["branch_controller"] == {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "sde_wave02_adapter",
        "check_id": "ADAPTER_NEXT_OPEN_RISK_POSITIVE",
        "check_version": "v1",
        "result_to_selected": {"PASS": True, "FAIL": False},
    }



def test_range_manifest_freezes_alternative_diagnostic_and_adapter_applicability_paths():
    from research.sde_replay_gate_reconciler_v1 import _validate_manifest

    assert RANGE_V2_GATE_MANIFEST["manifest_version"] == "RANGE-GATE-MANIFEST-v7"
    assert len(_validate_manifest(RANGE_V2_GATE_MANIFEST)) == len(RANGE_V2_GATE_MANIFEST["entries"])
    entries = {row["check_id"]: row for row in RANGE_V2_GATE_MANIFEST["entries"]}
    warmup_identity = {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "build_blackbox_range_v2_adapter",
        "check_id": "CAUSAL_MULTITIMEFRAME_WARMUP",
        "check_version": "v1",
    }
    for check_id, entry in entries.items():
        if check_id == "CAUSAL_MULTITIMEFRAME_WARMUP":
            continue
        controller = entry["applicability_controller"]
        if "provenance_namespace" in controller:
            identities = [{
                "provenance_namespace": controller["provenance_namespace"],
                "source_function": controller["source_function"],
                "check_id": controller["check_id"],
                "check_version": controller["check_version"],
            }]
        else:
            assert controller["version"] == "v2"
            assert controller["mode"] == "ANY"
            identities = [row["identity"] for row in controller["controllers"]]
        assert warmup_identity in identities, check_id
    from forward.range_strategy_diagnostics_v1 import _DIAGNOSTIC_CHECK_ORDER
    diagnostic_manifest_order = [
        row["check_id"] for row in RANGE_V2_GATE_MANIFEST["entries"]
        if row["source_function"] == "diagnose_range_candidate"
        and 400 <= row["flow_order"] <= 580
    ]
    assert diagnostic_manifest_order == list(_DIAGNOSTIC_CHECK_ORDER)

    diagnostic = entries["DIAG_ENGINE_FIRST_FAILURE_PARITY"]["applicability_controller"]
    assert diagnostic["version"] == "v2"
    assert diagnostic["mode"] == "ANY"
    assert [
        row["identity"]["check_id"] for row in diagnostic["controllers"]
        if row["identity"] != warmup_identity
    ] == [
        "DIAG_CANDIDATE_TYPE_VALID",
        "DIAG_FEATURES_AND_WINDOW_AVAILABLE",
        "DIAG_CLOSED_15M_WINDOW_VALID",
        "DIAG_ATR_VALID",
        "DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW",
    ]

    touch = entries["DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION"]["applicability_controller"]
    assert touch["mode"] == "ANY"
    assert any(
        row["identity"]["check_id"] == "DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO"
        for row in touch["controllers"]
    )

    adapter = entries["SPOT_LONG_DIRECTION_AUTHORIZED"]["applicability_controller"]
    assert adapter["version"] == "v2"
    assert adapter["mode"] == "ANY"
    assert [
        row["identity"]["check_id"] for row in adapter["controllers"]
        if row["identity"] != warmup_identity
    ] == ["RANGE_DIAGNOSTIC_COMPLETE", "ENGINE_RESEARCH_CANDIDATE"]

    split = entries["ADAPTER_OVERLAP_LOCK_CLEAR"]["applicability_controller"]
    assert [
        row["identity"]["check_id"] for row in split["controllers"]
        if row["identity"] != warmup_identity
    ] == [
        "RANGE_DIAGNOSTIC_COMPLETE", "ENGINE_RESEARCH_CANDIDATE",
        "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
    ]
    overlap = entries["NEXT_OPEN_LONG_GEOMETRY_VALID"]["applicability_controller"]
    assert [
        row["identity"]["check_id"] for row in overlap["controllers"]
        if row["identity"] != warmup_identity
    ] == [
        "RANGE_DIAGNOSTIC_COMPLETE", "ENGINE_RESEARCH_CANDIDATE",
        "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
        "ADAPTER_OVERLAP_LOCK_CLEAR",
    ]
