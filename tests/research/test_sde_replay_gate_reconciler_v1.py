import copy
import hashlib
import json

import pytest

from research.sde_replay_gate_reconciler_v1 import (
    CONTRACT_ID,
    ReplayGateReconciliationError,
    _validate_manifest,
    reconcile_source_events,
)


def _identity(check_id):
    return {
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "evaluate",
        "check_id": check_id,
        "check_version": "v1",
    }


def _manifest():
    controller = _identity("CONTROL")
    return {
        "schema": "hes.replay_adapter_gate_manifest.v1",
        "adapter_id": "test_adapter",
        "adapter_version": "v1",
        "manifest_version": "test-manifest-v1",
        "entries": [
            {
                **controller, "source_version": "source-v1",
                "trace_contract_version": "trace-v1", "cardinality": "ONE",
                "branch_id": "ALWAYS", "conditional": False, "flow_order": 0, "ordinal": 0,
                "loop_id": None, "branch_controller": None,
            },
            {
                **_identity("TARGET"), "source_version": "source-v1",
                "trace_contract_version": "trace-v1", "cardinality": "ONE",
                "branch_id": "TAKE_TARGET", "conditional": True, "flow_order": 10, "ordinal": 1,
                "loop_id": None,
                "branch_controller": {
                    **controller,
                    "result_to_selected": {"PASS": True, "FAIL": False},
                },
            },
            {
                **_identity("LOOP_CHECK"), "source_version": "source-v1",
                "trace_contract_version": "trace-v1", "cardinality": "MANY",
                "branch_id": "ALWAYS", "conditional": False, "flow_order": 20, "ordinal": 2,
                "loop_id": "loop-1", "loop_index_order": "ASCENDING",
                "branch_controller": None,
            },
        ],
    }


def _envelope(manifest):
    digest = hashlib.sha256(json.dumps(
        manifest, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")).hexdigest()
    return {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": manifest["adapter_id"],
        "adapter_version": manifest["adapter_version"],
        "manifest_version": manifest["manifest_version"],
        "manifest_sha256": digest,
        "occurrence_key": "occurrence-1",
        "decision_candle_id": "candle-1",
        "evaluation_ordinal": 0,
        "source_event_time_s": 100,
    }


def _event(kind, event_id, ordinal, **extra):
    return {
        "event_type": kind,
        "event_id": event_id,
        "occurrence_key": "occurrence-1",
        "decision_candle_id": "candle-1",
        "evaluation_ordinal": 0,
        "source_event_ordinal": ordinal,
        "source_event_time_s": 100 + ordinal,
        "source_function": "evaluate",
        "source_version": "source-v1",
        "trace_contract_version": "trace-v1",
        "input_evidence_sha256": "a" * 64,
        **extra,
    }


def _predicate(check_id, event_id, ordinal, result="PASS", loop_index=None):
    row = _event(
        "PREDICATE_EVALUATED", event_id, ordinal,
        **_identity(check_id), result=result,
        reason_code=None if result == "PASS" else "SOURCE_REJECTED",
    )
    if loop_index is not None:
        row["loop_index"] = loop_index
    return row


def _branch(manifest, selected=False, ordinal=1, controller_result=None):
    controller = manifest["entries"][0]
    target = manifest["entries"][1]
    result = controller_result or ("PASS" if selected else "FAIL")
    return _event(
        "BRANCH_DECIDED", "branch-target", ordinal,
        branch_id="TAKE_TARGET",
        controller_identity={k: controller[k] for k in (
            "provenance_namespace", "source_function", "check_id", "check_version"
        )},
        controller_result=result, selected=selected,
    )


def _loop_boundary(check_id, event_id, ordinal, marker, count=None, indexes=None):
    extra = {"loop_id": "loop-1", "marker": marker, **_identity(check_id)}
    if marker == "END":
        extra.update(declared_iteration_count=count, iteration_indexes=indexes)
    return _event("LOOP_BOUNDARY", event_id, ordinal, **extra)


def test_reconciles_one_branch_absence_and_many_zero_iteration_with_proofs():
    manifest = _manifest()
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _branch(manifest, selected=False, ordinal=1),
        _loop_boundary("LOOP_CHECK", "loop-start", 2, "START"),
        _loop_boundary("LOOP_CHECK", "loop-end", 3, "END", count=0, indexes=[]),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    rows = result["journal_gate_rows"]
    assert [row["status"] for row in rows] == ["FAIL", "NOT_EVALUATED", "NOT_EVALUATED"]
    assert rows[1]["branch_witness_ref"] == "branch-target"
    assert rows[2]["loop_boundary_ref"] == "loop-end"
    assert result["valid"] is True


def test_reconciles_many_loop_iterations_without_collapsing_rows():
    manifest = _manifest()
    events = [
        _predicate("CONTROL", "control-predicate", 0),
        _branch(manifest, selected=True, ordinal=1),
        _predicate("TARGET", "target-predicate", 2),
        _loop_boundary("LOOP_CHECK", "loop-start", 3, "START"),
        _predicate("LOOP_CHECK", "loop-row-0", 4, loop_index=0),
        _predicate("LOOP_CHECK", "loop-row-1", 5, result="FAIL", loop_index=1),
        _loop_boundary("LOOP_CHECK", "loop-end", 6, "END", count=2, indexes=[0, 1]),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    many = [row for row in result["journal_gate_rows"] if row["check_id"] == "LOOP_CHECK"]
    assert [row["source_loop_index"] for row in many] == [0, 1]
    assert [row["status"] for row in many] == ["PASS", "FAIL"]


def test_missing_branch_witness_fails_closed():
    manifest = _manifest()
    events = [_predicate("CONTROL", "control-predicate", 0)]
    with pytest.raises(ReplayGateReconciliationError, match="BRANCH_WITNESS_MISSING"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))


def test_applicability_proof_can_close_conditional_gate_without_branch_entry():
    manifest = _manifest()
    manifest["entries"] = manifest["entries"][:2]
    for ordinal, entry in enumerate(manifest["entries"]):
        entry["ordinal"] = ordinal
    manifest["manifest_version"] += "::APPLICABILITY_ONLY"
    manifest["entries"][1]["applicability_controller"] = {
        **_identity("CONTROL"),
        "result_to_applicable": {"PASS": True, "FAIL": False},
    }
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _event(
            "APPLICABILITY_DECIDED", "target-not-applicable", 1,
            **_identity("TARGET"), applicable=False,
            controller_identity=_identity("CONTROL"), controller_result="FAIL",
        ),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target = next(row for row in result["journal_gate_rows"] if row["check_id"] == "TARGET")
    assert target["status"] == "NOT_APPLICABLE"
    assert target["applicability_witness_ref"] == "target-not-applicable"


def test_branch_witness_cannot_claim_selection_opposite_controller_mapping():
    manifest = _manifest()
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _branch(manifest, selected=True, ordinal=1, controller_result="FAIL"),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="BRANCH_SELECTION_MISMATCH"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))


def test_many_loop_count_and_index_tampering_are_rejected():
    manifest = _manifest()
    events = [
        _predicate("CONTROL", "control-predicate", 0),
        _branch(manifest, selected=True, ordinal=1),
        _predicate("TARGET", "target-predicate", 2),
        _loop_boundary("LOOP_CHECK", "loop-start", 3, "START"),
        _predicate("LOOP_CHECK", "loop-row-0", 4, loop_index=0),
        _loop_boundary("LOOP_CHECK", "loop-end", 5, "END", count=2, indexes=[0, 1]),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="LOOP_COUNT_MISMATCH"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))


def test_manifest_digest_and_occurrence_binding_cannot_be_substituted():
    manifest = _manifest()
    events = [_predicate("CONTROL", "control-predicate", 0)]
    envelope = _envelope(manifest)
    envelope["manifest_sha256"] = "0" * 64
    with pytest.raises(ReplayGateReconciliationError, match="MANIFEST_DIGEST_MISMATCH"):
        reconcile_source_events(events, manifest=manifest, envelope=envelope)

    envelope = _envelope(manifest)
    hostile = copy.deepcopy(events)
    hostile[0]["occurrence_key"] = "other-occurrence"
    with pytest.raises(ReplayGateReconciliationError, match="EVENT_OCCURRENCE_MISMATCH"):
        reconcile_source_events(hostile, manifest=manifest, envelope=envelope)


def _multi_manifest():
    first = _identity("BULL_CLASSIFIER")
    second = _identity("BEAR_CLASSIFIER")
    target = _identity("RANGE_CLASSIFIER")
    controller = {
        "mode": "ALL",
        "controllers": [
            {
                "identity": first,
                "result_to_selected": {"PASS": False, "FAIL": True},
            },
            {
                "identity": second,
                "result_to_selected": {"PASS": False, "FAIL": True},
            },
        ],
    }
    entries = []
    for ordinal, identity in enumerate((first, second)):
        entries.append({
            **identity, "source_version": "source-v1",
            "trace_contract_version": "trace-v1", "cardinality": "ONE",
            "branch_id": "ALWAYS", "conditional": False,
            "flow_order": 10, "ordinal": ordinal,
            "loop_id": None, "branch_controller": None,
        })
    entries.append({
        **target, "source_version": "source-v1",
        "trace_contract_version": "trace-v1", "cardinality": "ONE",
        "branch_id": "BULL_AND_BEAR_FAILED", "conditional": True,
        "flow_order": 20, "ordinal": 2, "loop_id": None,
        "branch_controller": controller,
    })
    return {
        "schema": "hes.replay_adapter_gate_manifest.v1",
        "adapter_id": "multi_adapter", "adapter_version": "v1",
        "manifest_version": "multi-manifest-v1", "entries": entries,
    }


def _multi_branch(manifest, selected, ordinal=2):
    entries = manifest["entries"]
    identities = [entries[0], entries[1]]
    results = ["FAIL" if selected else "FAIL", "FAIL" if selected else "PASS"]
    return _event(
        "BRANCH_DECIDED", "multi-branch", ordinal,
        branch_id="BULL_AND_BEAR_FAILED",
        controller_witnesses=[
            {
                "identity": {
                    k: identity[k] for k in (
                        "provenance_namespace", "source_function", "check_id", "check_version"
                    )
                },
                "result": result,
            }
            for identity, result in zip(identities, results)
        ],
        selected=selected,
    )


def test_ordered_multi_controller_conjunction_proves_wave_style_cascade_branch():
    manifest = _multi_manifest()
    events = [
        _predicate("BULL_CLASSIFIER", "bull-classifier", 0, result="FAIL"),
        _predicate("BEAR_CLASSIFIER", "bear-classifier", 1, result="FAIL"),
        _multi_branch(manifest, selected=True, ordinal=2),
        _predicate("RANGE_CLASSIFIER", "range-classifier", 3),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target_row = next(row for row in result["journal_gate_rows"]
                      if row["check_id"] == "RANGE_CLASSIFIER")
    assert target_row["status"] == "PASS"


def test_multi_controller_branch_requires_every_frozen_controller_outcome():
    manifest = _multi_manifest()
    events = [
        _predicate("BULL_CLASSIFIER", "bull-classifier", 0, result="FAIL"),
        _predicate("BEAR_CLASSIFIER", "bear-classifier", 1, result="PASS"),
        _multi_branch(manifest, selected=False, ordinal=2),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target_row = next(row for row in result["journal_gate_rows"]
                      if row["check_id"] == "RANGE_CLASSIFIER")
    assert target_row["status"] == "NOT_EVALUATED"
    assert target_row["branch_witness_ref"] == "multi-branch"


def test_multi_controller_predicates_must_follow_frozen_controller_order():
    manifest = _multi_manifest()
    events = [
        _predicate("BEAR_CLASSIFIER", "bear-classifier", 0, result="FAIL"),
        _predicate("BULL_CLASSIFIER", "bull-classifier", 1, result="FAIL"),
        _multi_branch(manifest, selected=True, ordinal=2),
        _predicate("RANGE_CLASSIFIER", "range-classifier", 3),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="BRANCH_CONTROLLER_ORDER_INVALID"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))


def test_range_manifest_is_admissible_to_existing_reconciler():
    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST

    indexed = _validate_manifest(RANGE_V2_GATE_MANIFEST)
    assert len(indexed) == len(RANGE_V2_GATE_MANIFEST["entries"])
    assert all(
        entry["branch_id"] == "ALWAYS" or entry.get("branch_controller")
        for entry in RANGE_V2_GATE_MANIFEST["entries"]
    )

def test_wave02_manifest_v12_is_admissible_to_existing_reconciler():
    from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST

    indexed = _validate_manifest(WAVE02_V2_GATE_MANIFEST)
    entries = {entry["check_id"]: entry for entry in WAVE02_V2_GATE_MANIFEST["entries"]}
    assert len(indexed) == len(WAVE02_V2_GATE_MANIFEST["entries"])
    assert WAVE02_V2_GATE_MANIFEST["manifest_version"] == "SDE-WAVE02-GATE-MANIFEST-v21"
    assert all(
        entry["branch_id"] == "ALWAYS" or entry.get("branch_controller")
        for entry in WAVE02_V2_GATE_MANIFEST["entries"]
    )
    assert entries["CANDIDATE_RECORD_CONSTRUCTED"]["branch_controller"]["check_id"] == "CANDIDATE_GEOMETRY_PASSED"
    assert entries["ADAPTER_OVERLAP_LOCK_CLEAR"]["branch_controller"]["check_id"] == "CANDIDATE_CONSTRUCTION_ATTEMPTED"
    assert entries["CANDIDATE_GEOMETRY_PASSED"]["branch_id"] == "ALWAYS"
    assert entries["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["branch_id"] == "OVERLAP_LOCK_CLEAR"
    next_open_applicability = entries["ADAPTER_NEXT_OPEN_RISK_POSITIVE"]["applicability_controller"]
    assert next_open_applicability["version"] == "v2"
    assert next_open_applicability["mode"] == "ANY"
    assert entries["SIGNAL_AVAILABLE"]["flow_order"] == 225
    assert entries["CANDIDATE_CONSTRUCTION_ATTEMPTED"]["branch_id"] == "SIGNAL_AVAILABLE"
    assert entries["CANDIDATE_GEOMETRY_PASSED"]["applicability_controller"]["check_id"] == "SIGNAL_AVAILABLE"
    assert entries["ADAPTER_OUTCOME_EVALUATION_STARTED"]["branch_controller"]["check_id"] == "ADAPTER_NEXT_OPEN_RISK_POSITIVE"
    assert entries["ADAPTER_OUTCOME_EVALUATION_STARTED"]["applicability_controller"]["mode"] == "ANY"


def _multi_applicability_manifest(mode="ALL"):
    manifest = _manifest()
    control = copy.deepcopy(manifest["entries"][0])
    control["ordinal"] = 1
    control["flow_order"] = 1
    control.update(_identity("SECOND_CONTROL"))
    target = copy.deepcopy(manifest["entries"][1])
    target["ordinal"] = 2
    target["flow_order"] = 2
    target["applicability_controller"] = {
        "version": "v2",
        "mode": mode,
        "controllers": [
            {
                "identity": _identity("CONTROL"),
                "result_to_applicable": {"PASS": True, "FAIL": False},
            },
            {
                "identity": _identity("SECOND_CONTROL"),
                "result_to_applicable": {"PASS": True, "FAIL": False},
            },
        ],
    }
    manifest["entries"] = [manifest["entries"][0], control, target]
    manifest["manifest_version"] += "::MULTI_APPLICABILITY_V2"
    return manifest


def test_versioned_multi_path_applicability_all_requires_every_controller_witness():
    manifest = _multi_applicability_manifest("ALL")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="FAIL"),
        _event(
            "APPLICABILITY_DECIDED", "target-not-applicable", 2,
            **_identity("TARGET"), applicable=False,
            controller_witnesses=[
                {"identity": _identity("CONTROL"), "result": "FAIL"},
                {"identity": _identity("SECOND_CONTROL"), "result": "FAIL"},
            ],
        ),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target = next(row for row in result["journal_gate_rows"] if row["check_id"] == "TARGET")
    assert target["status"] == "NOT_APPLICABLE"
    assert target["applicability_witness_ref"] == "target-not-applicable"


def test_versioned_multi_path_applicability_any_rejects_false_when_one_path_applies():
    manifest = _multi_applicability_manifest("ANY")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="PASS"),
        _event(
            "APPLICABILITY_DECIDED", "forged-not-applicable", 2,
            **_identity("TARGET"), applicable=False,
            controller_witnesses=[
                {"identity": _identity("SECOND_CONTROL"), "result": "PASS"},
            ],
        ),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="APPLICABILITY_CONTROLLER_RESULT_MISMATCH"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))


def test_versioned_multi_path_applicability_requires_all_ordered_predicate_witnesses():
    manifest = _multi_applicability_manifest("ALL")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="FAIL"),
        _event(
            "APPLICABILITY_DECIDED", "missing-controller", 2,
            **_identity("TARGET"), applicable=False,
            controller_witnesses=[
                {"identity": _identity("CONTROL"), "result": "FAIL"},
            ],
        ),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="APPLICABILITY_WITNESSES_INVALID"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))



def test_v2_applicability_rejects_degenerate_constant_controller_mapping():
    manifest = _multi_applicability_manifest("ALL")
    manifest["entries"][-1]["applicability_controller"]["controllers"][1][
        "result_to_applicable"
    ] = {"PASS": False, "FAIL": False}
    with pytest.raises(
        ReplayGateReconciliationError,
        match="RECONCILIATION_APPLICABILITY_RESULT_MAPPING_INVALID",
    ):
        _validate_manifest(manifest)


def test_real_adapter_manifests_keep_non_degenerate_applicability_contracts():
    from research.sde_replay_gate_manifests_v1 import (
        RANGE_V2_GATE_MANIFEST, WAVE02_V2_GATE_MANIFEST,
    )

    for manifest in (RANGE_V2_GATE_MANIFEST, WAVE02_V2_GATE_MANIFEST):
        indexed = _validate_manifest(manifest)
        assert indexed
        for entry in manifest["entries"]:
            controller = entry.get("applicability_controller")
            if controller is None:
                continue
            if "controllers" in controller:
                mappings = [row["result_to_applicable"] for row in controller["controllers"]]
            else:
                mappings = [controller["result_to_applicable"]]
            assert all(mapping["PASS"] is not mapping["FAIL"] for mapping in mappings)



def test_versioned_multi_path_applicability_any_accepts_one_alternative_failed_controller():
    manifest = _multi_applicability_manifest("ANY")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="PASS"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="FAIL"),
        _event(
            "APPLICABILITY_DECIDED", "alternative-path-not-applicable", 2,
            **_identity("TARGET"), applicable=False,
            controller_witnesses=[
                {"identity": _identity("SECOND_CONTROL"), "result": "FAIL"},
            ],
        ),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target = next(row for row in result["journal_gate_rows"] if row["check_id"] == "TARGET")
    assert target["status"] == "NOT_APPLICABLE"
    assert target["applicability_witness_ref"] == "alternative-path-not-applicable"


def test_versioned_multi_path_applicability_any_rejects_multiple_alternative_witnesses():
    manifest = _multi_applicability_manifest("ANY")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="FAIL"),
        _event(
            "APPLICABILITY_DECIDED", "ambiguous-alternatives", 2,
            **_identity("TARGET"), applicable=False,
            controller_witnesses=[
                {"identity": _identity("CONTROL"), "result": "FAIL"},
                {"identity": _identity("SECOND_CONTROL"), "result": "FAIL"},
            ],
        ),
    ]
    with pytest.raises(ReplayGateReconciliationError, match="APPLICABILITY_WITNESSES_INVALID"):
        reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))



def test_versioned_multi_path_applicability_any_accepts_native_single_controller_event():
    manifest = _multi_applicability_manifest("ANY")
    events = [
        _predicate("CONTROL", "control-predicate", 0, result="FAIL"),
        _predicate("SECOND_CONTROL", "second-control-predicate", 1, result="PASS"),
        _event(
            "APPLICABILITY_DECIDED", "native-alternative-proof", 2,
            **_identity("TARGET"), applicable=False,
            controller_identity=_identity("CONTROL"),
            controller_result="FAIL",
        ),
    ]
    result = reconcile_source_events(events, manifest=manifest, envelope=_envelope(manifest))
    target = next(row for row in result["journal_gate_rows"] if row["check_id"] == "TARGET")
    assert target["status"] == "NOT_APPLICABLE"
