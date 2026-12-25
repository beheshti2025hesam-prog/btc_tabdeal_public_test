from __future__ import annotations

import hashlib
import pytest

from research.sde_source_event_order_v1 import (
    SourceEventOrder,
    SourceEventOrderList,
    normalize_source_trace_events,
)


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def test_shared_order_interleaves_predicate_and_control_sinks_at_append_time():
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)

    predicates.append({
        "provenance": "STRATEGY_LOCAL_CHECK", "check_id": "P1",
        "check_version": "v1", "result": "PASS", "reason_code": None,
        "evaluated_at": 100, "input_evidence_sha256": _sha("p1"),
        "source_function": "source", "source_version": "v1",
        "trace_version": "trace-v1",
    })
    controls.append({
        "event_type": "BRANCH_DECIDED", "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "source", "check_id": "P1", "check_version": "v1",
        "source_version": "v1", "trace_contract_version": "trace-v1",
        "evaluated_at": 100, "branch_id": "P1_PASSED",
        "controller_identity": {
            "provenance_namespace": "STRATEGY_LOCAL_CHECK", "source_function": "source",
            "check_id": "P1", "check_version": "v1",
        },
        "controller_result": "PASS", "selected": True,
        "input_evidence_sha256": _sha("branch"),
    })
    predicates.append({
        "provenance": "STRATEGY_LOCAL_CHECK", "check_id": "P2",
        "check_version": "v1", "result": "FAIL", "reason_code": "NO",
        "evaluated_at": 101, "input_evidence_sha256": _sha("p2"),
        "source_function": "source", "source_version": "v1",
        "trace_version": "trace-v1",
    })

    assert [row["source_event_ordinal"] for row in predicates] == [0, 2]
    assert [row["source_event_ordinal"] for row in controls] == [1]
    events = normalize_source_trace_events(
        predicates, controls, occurrence_key="occ-1",
        decision_candle_id="1700000000", evaluation_ordinal=4,
    )
    assert [row["source_event_ordinal"] for row in events] == [0, 1, 2]
    assert [row["event_type"] for row in events] == [
        "PREDICATE_EVALUATED", "BRANCH_DECIDED", "PREDICATE_EVALUATED",
    ]
    assert all(row["occurrence_key"] == "occ-1" for row in events)
    assert all(row["decision_candle_id"] == "1700000000" for row in events)
    assert all(row["evaluation_ordinal"] == 4 for row in events)
    assert [row["source_event_time_s"] for row in events] == [100, 100, 101]
    assert len({row["event_id"] for row in events}) == 3


def test_per_decision_order_maps_do_not_interleave_distinct_occurrences():
    counters = {}
    left = SourceEventOrderList(order_by_key=counters, key_field="decision_index")
    right = SourceEventOrderList(order_by_key=counters, key_field="decision_index")
    left.append({"decision_index": 3, "evaluated_at": 100})
    right.append({"decision_index": 8, "evaluated_at": 200})
    right.append({"decision_index": 3, "evaluated_at": 100})
    assert [row["source_event_ordinal"] for row in left] == [0]
    assert [row["source_event_ordinal"] for row in right] == [0, 1]


def test_order_allocator_rejects_missing_time_and_preassigned_order():
    order = SourceEventOrder()
    sink = SourceEventOrderList(order=order)
    with pytest.raises(ValueError, match="SOURCE_EVENT_TIME_REQUIRED"):
        sink.append({"check_id": "MISSING_TIME"})
    with pytest.raises(ValueError, match="SOURCE_EVENT_ORDER_ALREADY_ASSIGNED"):
        sink.append({"evaluated_at": 100, "source_event_ordinal": 0})


def test_normalizer_fails_closed_on_non_monotonic_time_and_duplicate_ordinal():
    base = {
        "provenance": "STRATEGY_LOCAL_CHECK", "check_id": "P",
        "check_version": "v1", "result": "PASS", "reason_code": None,
        "input_evidence_sha256": _sha("x"), "source_function": "source",
        "source_version": "v1", "trace_version": "trace-v1",
    }
    out_of_time = [
        {**base, "evaluated_at": 101, "source_event_time_s": 101, "source_event_ordinal": 0},
        {**base, "evaluated_at": 100, "source_event_time_s": 100, "source_event_ordinal": 1},
    ]
    with pytest.raises(ValueError, match="SOURCE_EVENT_TIME_NOT_MONOTONIC"):
        normalize_source_trace_events(
            out_of_time, [], occurrence_key="occ", decision_candle_id="c", evaluation_ordinal=0,
        )
    duplicate = [
        {**base, "evaluated_at": 100, "source_event_time_s": 100, "source_event_ordinal": 0},
        {**base, "evaluated_at": 100, "source_event_time_s": 100, "source_event_ordinal": 0},
    ]
    with pytest.raises(ValueError, match="SOURCE_EVENT_ORDINAL_NOT_STRICTLY_INCREASING"):
        normalize_source_trace_events(
            duplicate, [], occurrence_key="occ", decision_candle_id="c", evaluation_ordinal=0,
        )


def test_loop_boundary_normalization_preserves_declared_and_actual_indexes():
    rows = [
        {
            "event_type": "LOOP_BOUNDARY", "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "check_id": "LOOP", "check_version": "v1", "loop_id": "L", "marker": "START",
            "source_function": "source", "source_version": "v1",
            "trace_contract_version": "trace-v1", "evaluated_at": 100,
            "source_event_ordinal": 0, "source_event_time_s": 100,
            "input_evidence_sha256": _sha("start"),
        },
        {
            "event_type": "LOOP_BOUNDARY", "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "check_id": "LOOP", "check_version": "v1", "loop_id": "L", "marker": "END",
            "declared_iteration_count": 2, "iteration_indexes": [4, 3],
            "source_function": "source", "source_version": "v1",
            "trace_contract_version": "trace-v1", "evaluated_at": 100,
            "source_event_ordinal": 1, "source_event_time_s": 100,
            "input_evidence_sha256": _sha("end"),
        },
    ]
    events = normalize_source_trace_events(
        [], rows, occurrence_key="occ", decision_candle_id="c", evaluation_ordinal=0,
    )
    assert events[0]["marker"] == "START"
    assert events[1]["declared_iteration_count"] == 2
    assert events[1]["iteration_indexes"] == [4, 3]



def test_applicability_decision_is_normalized_as_its_own_event_type():
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)
    controller = {
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "source",
        "check_id": "TOUCH_COUNT",
        "check_version": "v1",
    }
    predicates.append({
        "provenance": "ADAPTER_EXECUTION_CHECK", "check_id": "LOWER_SEPARATION",
        "check_version": "v1", "result": "NOT_APPLICABLE",
        "reason_code": "BRANCH_NOT_ENTERED:LOWER_TOUCH_COUNT_BELOW_TWO",
        "evaluated_at": 100, "input_evidence_sha256": _sha("applicability"),
        "source_function": "source", "source_version": "v1",
        "trace_version": "trace-v1", "event_type": "APPLICABILITY_DECIDED",
        "applicable": False, "controller_identity": controller,
        "controller_result": "FAIL",
    })
    events = normalize_source_trace_events(
        predicates, controls, occurrence_key="occ-1",
        decision_candle_id="candle-1", evaluation_ordinal=0,
    )
    assert len(events) == 1
    assert events[0]["event_type"] == "APPLICABILITY_DECIDED"
    assert events[0]["applicable"] is False
    assert events[0]["controller_identity"] == controller
    assert events[0]["controller_result"] == "FAIL"
    assert "result" not in events[0]


@pytest.mark.parametrize("changes,code", [
    ({"applicable": True}, "SOURCE_EVENT_APPLICABILITY_DECISION_INVALID"),
    ({"controller_result": "NOT_EVALUATED"}, "SOURCE_EVENT_APPLICABILITY_RESULT_INVALID"),
    ({"controller_identity": {"check_id": "FORGED"}}, "SOURCE_EVENT_APPLICABILITY_CONTROLLER_INVALID"),
])
def test_applicability_normalization_rejects_incomplete_or_positive_witness(changes, code):
    order = SourceEventOrder()
    sink = SourceEventOrderList(order=order)
    row = {
        "event_type": "APPLICABILITY_DECIDED",
        "provenance": "ADAPTER_EXECUTION_CHECK", "check_id": "GATE",
        "check_version": "v1", "applicable": False,
        "controller_identity": {
            "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "source_function": "source", "check_id": "CONTROL", "check_version": "v1",
        },
        "controller_result": "FAIL", "evaluated_at": 100,
        "input_evidence_sha256": _sha("applicability"),
        "source_function": "source", "source_version": "v1", "trace_version": "trace-v1",
    }
    row.update(changes)
    sink.append(row)
    with pytest.raises(ValueError, match=code):
        normalize_source_trace_events(
            sink, [], occurrence_key="occ", decision_candle_id="c", evaluation_ordinal=0,
        )


def test_normalizer_preserves_ordered_multi_controller_branch_witnesses_and_rejects_bad_rows():
    order = SourceEventOrder()
    controls = SourceEventOrderList(order=order)
    identities = [
        {"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"label",
         "check_id":"BULL","check_version":"v1"},
        {"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"label",
         "check_id":"BEAR","check_version":"v1"},
    ]
    controls.append({
        "event_type":"BRANCH_DECIDED","provenance_namespace":"STRATEGY_LOCAL_CHECK",
        "source_function":"label","check_id":"BULL","check_version":"v1",
        "source_version":"v1","trace_contract_version":"trace-v1","evaluated_at":100,
        "branch_id":"BULL_AND_BEAR_FAILED","selected":True,
        "controller_witnesses":[
            {"identity":identities[0],"result":"FAIL"},
            {"identity":identities[1],"result":"FAIL"},
        ],
        "input_evidence_sha256":_sha("combined-branch"),
    })
    events=normalize_source_trace_events(
        [],controls,occurrence_key="occ",decision_candle_id="c",evaluation_ordinal=0,
    )
    assert events[0]["controller_witnesses"] == [
        {"identity":identities[0],"result":"FAIL"},
        {"identity":identities[1],"result":"FAIL"},
    ]
    assert "controller_identity" not in events[0]
    assert "controller_result" not in events[0]

    bad = SourceEventOrderList(order=SourceEventOrder())
    row = dict(controls[0])
    row.pop("source_event_ordinal",None)
    row.pop("source_event_time_s",None)
    row["controller_witnesses"] = [{"identity":identities[0],"result":"MAYBE"}]
    bad.append(row)
    with pytest.raises(ValueError,match="SOURCE_EVENT_BRANCH_WITNESS_INVALID"):
        normalize_source_trace_events(
            [],bad,occurrence_key="occ",decision_candle_id="c",evaluation_ordinal=0,
        )
