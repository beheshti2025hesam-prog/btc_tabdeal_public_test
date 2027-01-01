import copy
import hashlib
import json

import pytest

from research.sde_causal_regime_labeler_v2 import CausalRegimeLabelerV2
from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST, gate_manifest_digest
from research.sde_replay_gate_reconciler_v1 import CONTRACT_ID, ReplayGateReconciliationError, reconcile_source_events
from research.sde_wave02_evaluator_v2 import (
    TF, candidate_for, compression_signal, evaluate_hypothesis_candidate,
    evaluate_hypothesis_signal, normalize_wave02_decision_trace, range_signal,
    wave02_occurrence_key,
)
from research.sde_source_event_order_v1 import (
    SourceEventOrder, SourceEventOrderList, normalize_source_trace_events,
)


def _rows(n=100):
    rows = []
    for i in range(n):
        price = 100.0 + (i % 7) * 0.03
        rows.append({"open_time": 1_609_459_200 + i * TF, "closed": True,
            "open": price, "high": price + 2.0, "low": price - 2.0,
            "close": price + 0.01, "quote_volume": 100.0, "volume": 10.0})
    return rows


def test_regime_label_trace_is_observational_and_preserves_short_circuit_order():
    rows = _rows(70)
    labeler = CausalRegimeLabelerV2(window_bars=55, interval_seconds=TF)
    plain = labeler.label(rows)
    trace = []
    traced = labeler.label(rows, trace_out=trace)
    assert traced == plain
    assert trace and all(row["schema"] == "hes_sde_wave02_predicate_trace_v1" for row in trace)
    assert all(row["provenance"] == "STRATEGY_LOCAL_CHECK" for row in trace)
    assert [row["evaluation_order"] for row in trace] == list(range(len(trace)))
    assert [row["check_id"] for row in trace if row["decision_index"] == 0] == [
        "REGIME_WINDOW_WARMUP", "REGIME_RANGE_BRANCH_SELECTED",
        "REGIME_TRANSITION_BRANCH_SELECTED",
    ]
    warmed = [row for row in trace if row["decision_index"] == 54]
    assert warmed[0]["check_id"] == "REGIME_WINDOW_WARMUP" and warmed[0]["result"] == "PASS"
    assert all(row["input_evidence_sha256"] for row in trace)
    control = []
    controlled = labeler.label(rows, control_trace_out=control)
    assert controlled == plain
    warmup_control = [row for row in control if row["decision_index"] == 0]
    assert [row["branch_id"] for row in warmup_control
            if row["event_type"] == "BRANCH_DECIDED"] == [
        "WARMUP_PASSED", "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED",
    ]
    applicability = [row for row in warmup_control
                     if row["event_type"] == "APPLICABILITY_DECIDED"]
    assert len(applicability) == 1
    assert applicability[0]["check_id"] == "REGIME_BEAR_CLASSIFIER"
    assert applicability[0]["controller_identity"]["check_id"] == "REGIME_WINDOW_WARMUP"
    assert applicability[0]["controller_result"] == "FAIL"
    assert applicability[0]["applicable"] is False
    warmed_control = [row for row in control if row["decision_index"] == 54]
    assert [row["branch_id"] for row in warmed_control] == [
        "WARMUP_PASSED", "BULL_CLASSIFIER_FAILED",
        "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED",
    ]
    assert [row["selected"] for row in warmed_control] == [True, True, True, False]
    assert [row["controller_result"] for row in warmed_control] == ["PASS", "FAIL", "PASS", "FAIL"]
    assert all(row["event_type"] in {"BRANCH_DECIDED", "APPLICABILITY_DECIDED"} for row in control)
    assert sum(row["event_type"] == "APPLICABILITY_DECIDED" for row in control) == 54
    assert all(row["input_evidence_sha256"] for row in control)



def test_regime_warmup_short_circuit_has_explicit_bear_classifier_absence_proof():
    rows = _rows(1)
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    control = SourceEventOrderList(order=order)
    labels = CausalRegimeLabelerV2(window_bars=55, interval_seconds=TF).label(
        rows, trace_out=predicates, control_trace_out=control,
    )
    assert labels[0].label == "INSUFFICIENT_DATA"
    result = _assert_source_function_reconciles(
        "CausalRegimeLabelerV2.label", predicates, control,
        "regime-warmup", str(rows[0]["open_time"]),
    )
    gates = {row["check_id"]: row for row in result["journal_gate_rows"]}
    assert gates["REGIME_BULL_CLASSIFIER"]["status"] == "NOT_EVALUATED"
    assert gates["REGIME_BEAR_CLASSIFIER"]["status"] == "NOT_APPLICABLE"
    assert gates["REGIME_RANGE_CLASSIFIER"]["status"] == "NOT_EVALUATED"
    assert gates["REGIME_TRANSITION_FALLBACK"]["status"] == "NOT_EVALUATED"


def test_regime_branch_witnesses_cover_bull_bear_range_and_transition_paths():
    scenarios = [
        ("BULL", [100.0, 103.0, 106.0], ["WARMUP_PASSED", "BULL_CLASSIFIER_FAILED", "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED"], [True, False, False, False]),
        ("BEAR", [106.0, 103.0, 100.0], ["WARMUP_PASSED", "BULL_CLASSIFIER_FAILED", "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED"], [True, True, False, False]),
        ("RANGE", [100.0, 100.1, 100.0], ["WARMUP_PASSED", "BULL_CLASSIFIER_FAILED", "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED"], [True, True, True, False]),
        ("TRANSITION", [100.0, 104.0, 104.1], ["WARMUP_PASSED", "BULL_CLASSIFIER_FAILED", "RANGE_CLASSIFIER_BRANCH_SELECTED", "TRANSITION_FALLBACK_SELECTED"], [True, True, True, True]),
    ]
    for expected, closes, branch_ids, selected in scenarios:
        rows = []
        for index, close in enumerate(closes):
            previous = closes[index - 1] if index else close
            rows.append({
                "open_time": 1_609_459_200 + index * TF, "closed": True,
                "open": previous, "high": max(previous, close) + 0.1,
                "low": min(previous, close) - 0.1, "close": close,
            })
        predicates, control = [], []
        labels = CausalRegimeLabelerV2(window_bars=3, interval_seconds=TF).label(
            rows, trace_out=predicates, control_trace_out=control
        )
        assert labels[-1].label == expected
        final = [row for row in control if row["decision_index"] == 2]
        assert [row["branch_id"] for row in final] == branch_ids
        assert [row["selected"] for row in final] == selected
        assert all(row["event_type"] == "BRANCH_DECIDED" for row in final)
        assert all(row["controller_identity"]["check_id"] for row in final)
        assert all(row["input_evidence_sha256"] for row in final)
        by_id = {row["check_id"]: row for row in predicates if row["decision_index"] == 2}
        assert by_id["REGIME_RANGE_BRANCH_SELECTED"]["result"] == (
            "PASS" if expected in {"RANGE", "TRANSITION"} else "FAIL"
        )
        assert by_id["REGIME_TRANSITION_BRANCH_SELECTED"]["result"] == (
            "PASS" if expected == "TRANSITION" else "FAIL"
        )


def test_compression_signal_trace_is_observational_for_success_and_early_exit():
    rows = _rows(100)
    t = 80
    for i in range(t - 8, t):
        rows[i].update({"high": 100.2, "low": 99.8, "close": 100.0, "open": 100.0})
    rows[t]["close"] = 101.0
    rows[t]["quote_volume"] = 200.0
    atr = [1.0] * len(rows)
    plain = compression_signal(rows, t, "BULL", atr, "BULL")
    trace = []
    traced = compression_signal(rows, t, "BULL", atr, "BULL", trace_out=trace)
    assert traced == plain and traced[0] is not None
    assert trace[-1]["check_id"] == "BULL_BREAKOUT" and trace[-1]["result"] == "PASS"
    early = []
    plain_early = compression_signal(rows, t, "BEAR", atr, "BULL")
    traced_early = compression_signal(rows, t, "BEAR", atr, "BULL", trace_out=early)
    assert traced_early == plain_early
    assert [row["check_id"] for row in early] == ["EXPECTED_REGIME"]


def test_range_signal_trace_is_observational_on_regime_early_exit():
    rows = _rows(100)
    atr = [1.0] * len(rows)
    plain = range_signal(rows, 80, "BEAR", atr)
    trace = []
    traced = range_signal(rows, 80, "BEAR", atr, trace_out=trace)
    assert traced == plain == (None, "REGIME_OR_WARMUP")
    assert [row["check_id"] for row in trace] == ["EXPECTED_RANGE_REGIME"]


def test_candidate_builder_trace_is_observational_for_candidate_and_rejection():
    rows = _rows(10)
    with pytest.raises(ValueError, match="SDE_CONTROL_TRACE_REQUIRES_PREDICATE_TRACE"):
        candidate_for("BULL-VOLATILITY-01", {"direction":"LONG","stop":95.0,"target":110.0}, 3, rows, 9, control_trace_out=[])
    signal = {"direction": "LONG", "stop": 95.0, "target": 110.0}
    plain = candidate_for("BULL-VOLATILITY-01", signal, 3, rows, 9)
    trace = []
    control = []
    traced = candidate_for("BULL-VOLATILITY-01", signal, 3, rows, 9, trace_out=trace, control_trace_out=control)
    assert traced == plain and traced[0] is not None
    assert len(control) == 3
    assert [row["event_type"] for row in control] == ["BRANCH_DECIDED"] * 3
    assert [row["branch_id"] for row in control] == ["LONG_SIGNAL", "SHORT_SIGNAL", "GEOMETRY_PASSED"]
    assert [row["controller_witnesses"][0]["identity"]["check_id"] for row in control[:2]] == [
        "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT"
    ]
    assert all(row["controller_witnesses"][1]["identity"]["check_id"] == "NEXT_OPEN_CONTIGUOUS" for row in control[:2])
    assert [row["selected"] for row in control] == [True, False, True]
    assert all(row["source_function"] == "candidate_for" for row in control)
    assert all(row["controller_witnesses"] for row in control[:2])
    assert all(len(row["input_evidence_sha256"]) == 64 for row in control)
    direction_rows = [row for row in trace if row["check_id"].startswith("SIGNAL_DIRECTION_")]
    assert [row["check_id"] for row in direction_rows] == ["SIGNAL_DIRECTION_VALID", "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT"]
    assert [row["result"] for row in direction_rows] == ["PASS", "PASS", "FAIL"]

    split_trace, split_control = [], []
    split_rejected = candidate_for(
        "BULL-VOLATILITY-01", signal, 3, rows, 4,
        trace_out=split_trace, control_trace_out=split_control,
    )
    assert split_rejected == (None, "NEXT_OPEN_OUTSIDE_SPLIT")
    assert [row["branch_id"] for row in split_control] == ["LONG_SIGNAL", "SHORT_SIGNAL", "GEOMETRY_PASSED"]
    assert [row["selected"] for row in split_control] == [False, False, False]
    assert [row["check_id"] for row in split_trace] == [
        "SIGNAL_DIRECTION_VALID", "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT",
        "NEXT_OPEN_WITHIN_SPLIT", "NEXT_OPEN_CONTIGUOUS", "CANDIDATE_GEOMETRY_PASSED"
    ]
    assert [row["result"] for row in split_trace] == ["PASS", "PASS", "FAIL", "FAIL", "FAIL", "FAIL"]
    assert split_trace[-1]["check_id"] == "CANDIDATE_GEOMETRY_PASSED"
    assert split_trace[-1]["result"] == "FAIL"
    assert split_control[-1]["branch_id"] == "GEOMETRY_PASSED"
    assert split_control[-1]["selected"] is False

    gap_rows = [dict(row) for row in rows]
    gap_rows[4]["open_time"] += TF
    gap_trace, gap_control = [], []
    gap_rejected = candidate_for(
        "BULL-VOLATILITY-01", signal, 3, gap_rows, 9,
        trace_out=gap_trace, control_trace_out=gap_control,
    )
    assert gap_rejected == (None, "NEXT_OPEN_NOT_CONTIGUOUS")
    assert [row["branch_id"] for row in gap_control] == ["LONG_SIGNAL", "SHORT_SIGNAL", "GEOMETRY_PASSED"]
    assert [row["selected"] for row in gap_control] == [False, False, False]
    assert gap_trace[-1]["check_id"] == "CANDIDATE_GEOMETRY_PASSED"
    assert gap_trace[-1]["result"] == "FAIL"
    assert gap_control[-1]["selected"] is False
    assert [row["selected"] for row in gap_control] == [False, False, False]
    assert [row["check_id"] for row in gap_trace] == [
        "SIGNAL_DIRECTION_VALID", "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT",
        "NEXT_OPEN_WITHIN_SPLIT", "NEXT_OPEN_CONTIGUOUS", "CANDIDATE_GEOMETRY_PASSED"
    ]
    assert [row["result"] for row in gap_trace] == ["PASS", "PASS", "FAIL", "PASS", "FAIL", "FAIL"]

    short_signal = {"direction": "SHORT", "stop": 105.0, "target": 90.0}
    short_plain = candidate_for("BEAR-VOLATILITY-01", short_signal, 3, rows, 9)
    short_trace, short_control = [], []
    short_traced = candidate_for("BEAR-VOLATILITY-01", short_signal, 3, rows, 9,
                                 trace_out=short_trace, control_trace_out=short_control)
    assert short_traced == short_plain and short_traced[0] is not None
    assert len(short_control) == 3
    assert [row["branch_id"] for row in short_control] == ["LONG_SIGNAL", "SHORT_SIGNAL", "GEOMETRY_PASSED"]
    assert [row["selected"] for row in short_control] == [False, True, True]
    short_direction_rows = [row for row in short_trace if row["check_id"].startswith("SIGNAL_DIRECTION_")]
    assert [row["result"] for row in short_direction_rows] == ["PASS", "FAIL", "PASS"]
    assert short_trace[-2]["check_id"] == "CANDIDATE_GEOMETRY_PASSED" and short_trace[-2]["result"] == "PASS"
    assert trace[-1]["check_id"] == "CANDIDATE_RECORD_CONSTRUCTED"
    rejected = []
    bad_signal = {"direction": "LONG", "stop": 105.0, "target": 110.0}
    plain_bad = candidate_for("BULL-VOLATILITY-01", bad_signal, 3, rows, 9)
    bad_control = []
    traced_bad = candidate_for("BULL-VOLATILITY-01", bad_signal, 3, rows, 9, trace_out=rejected, control_trace_out=bad_control)
    assert traced_bad == plain_bad
    assert [row["check_id"] for row in rejected[-2:]] == ["LONG_RISK_POSITIVE", "CANDIDATE_GEOMETRY_PASSED"]
    assert [row["result"] for row in rejected[-2:]] == ["FAIL", "FAIL"]
    assert bad_control[-1]["branch_id"] == "GEOMETRY_PASSED" and bad_control[-1]["selected"] is False
    applicability = [row for row in bad_control if row.get("event_type") == "APPLICABILITY_DECIDED"]
    assert len(applicability) == 1
    assert applicability[0]["check_id"] == "LONG_TARGET_ABOVE_ENTRY"
    assert applicability[0]["controller_identity"]["check_id"] == "LONG_RISK_POSITIVE"
    assert applicability[0]["applicable"] is False
    bad_target_trace, bad_target_control = [], []
    bad_target = candidate_for("BULL-VOLATILITY-01", {"direction":"LONG","stop":95.0,"target":90.0}, 3, rows, 9,
                               trace_out=bad_target_trace, control_trace_out=bad_target_control)
    assert bad_target == (None, "ENTRY_GAP_THROUGH_TARGET")
    assert [row["check_id"] for row in bad_target_trace[-2:]] == ["LONG_TARGET_ABOVE_ENTRY", "CANDIDATE_GEOMETRY_PASSED"]
    assert [row["result"] for row in bad_target_trace[-2:]] == ["FAIL", "FAIL"]
    assert bad_target_control[-1]["selected"] is False
    invalid_trace = []
    invalid = candidate_for("BULL-VOLATILITY-01", {"direction":"SIDEWAYS","stop":105.0,"target":90.0}, 3, rows, 9, trace_out=invalid_trace)
    assert invalid == (None, "SIGNAL_DIRECTION_INVALID")
    assert [row["check_id"] for row in invalid_trace] == [
        "SIGNAL_DIRECTION_VALID", "SIGNAL_DIRECTION_IS_LONG", "SIGNAL_DIRECTION_IS_SHORT",
        "NEXT_OPEN_WITHIN_SPLIT", "NEXT_OPEN_CONTIGUOUS", "CANDIDATE_GEOMETRY_PASSED",
    ]
    assert [row["result"] for row in invalid_trace] == [
        "FAIL", "FAIL", "FAIL", "PASS", "PASS", "FAIL",
    ]
    assert [row["result"] for row in invalid_trace[-2:]] == ["PASS", "FAIL"]


def test_evaluator_dispatch_threads_one_optional_trace_sink_without_changing_results():
    rows = _rows(100)
    t = 80
    atr = [1.0] * len(rows)
    # Exercise the actual dispatch helpers used by main(), not just leaf functions.
    plain = evaluate_hypothesis_signal("BULL-VOLATILITY-01", rows, t, "BEAR", atr)
    trace = []
    traced = evaluate_hypothesis_signal(
        "BULL-VOLATILITY-01", rows, t, "BEAR", atr, trace_out=trace
    )
    assert traced == plain
    assert [row["check_id"] for row in trace] == ["EXPECTED_REGIME"]

    range_plain = evaluate_hypothesis_signal("RANGE-VOLUME-PROFILE-01", rows, t, "BEAR", atr)
    range_trace = []
    range_traced = evaluate_hypothesis_signal(
        "RANGE-VOLUME-PROFILE-01", rows, t, "BEAR", atr, trace_out=range_trace
    )
    assert range_traced == range_plain
    assert [row["check_id"] for row in range_trace] == ["EXPECTED_RANGE_REGIME"]

    signal = {"direction": "LONG", "stop": 95.0, "target": 110.0}
    candidate_plain = evaluate_hypothesis_candidate(
        "BULL-VOLATILITY-01", signal, 3, rows, 99
    )
    candidate_trace = []
    candidate_traced = evaluate_hypothesis_candidate(
        "BULL-VOLATILITY-01", signal, 3, rows, 99, trace_out=candidate_trace
    )
    assert candidate_traced == candidate_plain
    assert candidate_trace[-1]["check_id"] == "CANDIDATE_RECORD_CONSTRUCTED"
    assert [row["evaluation_order"] for row in candidate_trace] == list(range(len(candidate_trace)))


def test_compression_loop_emits_exact_source_iteration_boundaries_without_behavior_change():
    rows = _rows(100)
    t = 80
    for i in range(t - 8, t):
        rows[i].update({"high": 100.2, "low": 99.8, "close": 100.0, "open": 100.0})
    rows[t]["close"] = 101.0
    rows[t]["quote_volume"] = 200.0
    atr = [1.0] * len(rows)
    plain = compression_signal(rows, t, "BULL", atr, "BULL")
    order = SourceEventOrder()
    predicates, control = SourceEventOrderList(order=order), SourceEventOrderList(order=order)
    traced = compression_signal(
        rows, t, "BULL", atr, "BULL", trace_out=predicates, control_trace_out=control
    )
    assert traced == plain
    boundaries = [row for row in control if row["event_type"] == "LOOP_BOUNDARY"]
    assert [row["marker"] for row in boundaries] == ["START", "END"]
    assert all(row["check_id"] == "REFERENCE_WINDOW_COMPLETE" for row in boundaries)
    assert all(row["trace_contract_version"] == "SDE-WAVE02-PREDICATE-TRACE-v1" for row in boundaries)
    expected = list(range(t - 9, t - 64, -1))
    assert boundaries[1]["declared_iteration_count"] == len(expected) == 55
    assert boundaries[1]["iteration_indexes"] == expected
    branches = {row["branch_id"]: row for row in control if row["event_type"] == "BRANCH_DECIDED"}
    assert branches["COMPRESSION_REGIME_MATCH"]["selected"] is True
    assert branches["COMPRESSION_REFERENCE_LOOP"]["selected"] is True
    assert branches["REFERENCE_LOOP_COMPLETE"]["selected"] is True
    assert branches["COMPRESSION_RANGE_PASSED"]["selected"] is True
    assert branches["BULL_HYPOTHESIS"]["selected"] is True
    assert branches["BEAR_HYPOTHESIS"]["selected"] is False
    assert all(row["input_evidence_sha256"] for row in control)
    _assert_source_function_reconciles("compression_signal", predicates, control, "compression", str(rows[t]["open_time"]) )


def test_compression_short_circuit_emits_applicability_for_unentered_breakouts():
    rows = _rows(100)
    t = 80
    for i in range(t - 8, t):
        rows[i].update({"high": 110.0, "low": 90.0, "close": 100.0, "open": 100.0})
    atr = [1.0] * len(rows)
    order = SourceEventOrder()
    predicates, control = SourceEventOrderList(order=order), SourceEventOrderList(order=order)
    signal, reason = compression_signal(
        rows, t, "BULL", atr, "BULL",
        trace_out=predicates, control_trace_out=control,
    )
    assert signal is None and reason == "COMPRESSION_NOT_LOW"
    applicability = [
        row for row in control
        if row.get("event_type") == "APPLICABILITY_DECIDED"
    ]
    assert [row["check_id"] for row in applicability] == ["BULL_BREAKOUT", "BEAR_BREAKDOWN"]
    assert all(row["controller_identity"]["check_id"] == "COMPRESSION_RANGE_AT_OR_BELOW_Q20"
               and row["controller_result"] == "FAIL" for row in applicability)
    result = _assert_source_function_reconciles(
        "compression_signal", predicates, control, "compression-short-circuit",
        str(rows[t]["open_time"]),
    )
    rows_by_check = {row["check_id"]: row for row in result["journal_gate_rows"]}
    assert rows_by_check["BULL_BREAKOUT"]["status"] == "NOT_APPLICABLE"
    assert rows_by_check["BEAR_BREAKDOWN"]["status"] == "NOT_APPLICABLE"
    assert rows_by_check["QUOTE_VOLUME_SPIKE"]["status"] == "NOT_EVALUATED"



def test_missing_quote_volume_fails_closed_for_compression_and_range():
    rows = _rows(100)
    t = 80
    for row in rows[t - 20:t + 1]:
        row.pop("quote_volume")
    atr = [1.0] * len(rows)
    order = SourceEventOrder()
    predicates, control = SourceEventOrderList(order=order), SourceEventOrderList(order=order)
    signal, reason = compression_signal(
        rows, t, "BULL", atr, "BULL",
        trace_out=predicates, control_trace_out=control,
    )
    assert signal is None
    assert reason == "QUOTE_VOLUME_DATA_UNAVAILABLE"
    quote_gate = next(row for row in predicates if row["check_id"] == "QUOTE_VOLUME_SPIKE")
    assert quote_gate["result"] == "FAIL"
    assert quote_gate["reason_code"] == "QUOTE_VOLUME_DATA_UNAVAILABLE"
    reconciled = _assert_source_function_reconciles(
        "compression_signal", predicates, control, "compression-missing-quote-volume",
        str(rows[t]["open_time"]),
    )
    gates = {row["check_id"]: row for row in reconciled["journal_gate_rows"]}
    assert gates["QUOTE_VOLUME_SPIKE"]["status"] == "FAIL"
    assert gates["BULL_BREAKOUT"]["status"] == "NOT_EVALUATED"
    assert gates["BEAR_BREAKDOWN"]["status"] == "NOT_EVALUATED"

    range_rows = _rows(100)
    for row in range_rows[t - 58:t - 3]:
        row.pop("quote_volume")
    order = SourceEventOrder()
    predicates, control = SourceEventOrderList(order=order), SourceEventOrderList(order=order)
    signal, reason = range_signal(
        range_rows, t, "RANGE", atr,
        trace_out=predicates, control_trace_out=control,
    )
    assert signal is None and reason == "PROFILE_INVALID"
    value_area_gate = next(row for row in predicates if row["check_id"] == "VALUE_AREA_AVAILABLE")
    assert value_area_gate["result"] == "FAIL"
    with pytest.raises(
        ReplayGateReconciliationError,
        match="RECONCILIATION_ONE_ABSENCE_UNPROVEN:VALUE_AREA_CROSS_SCAN_COMPLETE",
    ):
        _assert_source_function_reconciles(
            "range_signal", predicates, control, "range-missing-quote-volume",
            str(range_rows[t]["open_time"]),
        )


def test_range_cross_scan_emits_exact_executed_indexes_without_behavior_change():
    rows = _rows(100)
    atr = [1.0] * len(rows)
    plain = range_signal(rows, 80, "RANGE", atr)
    order = SourceEventOrder()
    predicates, control = SourceEventOrderList(order=order), SourceEventOrderList(order=order)
    traced = range_signal(
        rows, 80, "RANGE", atr, trace_out=predicates, control_trace_out=control
    )
    assert traced == plain
    boundaries = [row for row in control if row["event_type"] == "LOOP_BOUNDARY"]
    assert [row["marker"] for row in boundaries] == ["START", "START", "END", "END"]
    assert [row["check_id"] for row in boundaries] == [
        "VALUE_AREA_UPPER_CROSS", "VALUE_AREA_LOWER_CROSS",
        "VALUE_AREA_UPPER_CROSS", "VALUE_AREA_LOWER_CROSS",
    ]
    assert boundaries[2]["declared_iteration_count"] == 3
    assert boundaries[3]["declared_iteration_count"] == 3
    assert boundaries[2]["iteration_indexes"] == boundaries[3]["iteration_indexes"] == [77, 78, 79]
    assert boundaries[1]["event_id"] != boundaries[0]["event_id"]
    assert boundaries[1]["check_id"] == "VALUE_AREA_LOWER_CROSS"
    assert boundaries[0]["check_id"] == "VALUE_AREA_UPPER_CROSS"
    branches = {row["branch_id"]: row for row in control if row.get("event_type") == "BRANCH_DECIDED"}
    assert branches["RANGE_REGIME_MATCH"]["selected"] is True
    assert branches["RANGE_WARMUP_PASSED"]["selected"] is True
    assert branches["VALUE_AREA_CROSS_SCAN"]["selected"] is True
    assert branches["SHORT_CROSS_SCAN_COMPLETE"]["selected"] is True
    assert branches["LONG_REENTRY_PATH_SELECTED"]["selected"] in {True, False}
    _assert_source_function_reconciles("range_signal", predicates, control, "range", str(rows[80]["open_time"]))


def _assert_source_function_reconciles(source_function, predicates, control, suffix, decision_candle_id):
    entries = [
        copy.deepcopy(row) for row in WAVE02_V2_GATE_MANIFEST["entries"]
        if row["source_function"] == source_function
    ]
    assert entries
    for ordinal, entry in enumerate(entries):
        # This helper isolates the signal function; upstream adapter-family
        # applicability is deliberately outside this scoped source-only contract.
        controller = entry.get("applicability_controller")
        if controller and controller.get("source_function") == "sde_wave02_adapter":
            entry.pop("applicability_controller")
        elif (controller and controller.get("version") == "v2"
              and controller.get("mode") == "ANY"):
            # Isolate the source-local path while retaining its own short-circuit
            # controller; the adapter-level alternative is outside this test.
            local = [
                row for row in controller["controllers"]
                if row["identity"]["source_function"] != "sde_wave02_adapter"
            ]
            observed = [
                row.get("controller_identity")
                for row in control
                if row.get("event_type") == "APPLICABILITY_DECIDED"
                and row.get("check_id") == entry["check_id"]
            ]
            selected = (
                [row for row in local if row["identity"] == observed[0]]
                if len(observed) == 1 else local if len(local) == 1 else []
            )
            if len(selected) == 1:
                entry["applicability_controller"] = {
                    **selected[0]["identity"],
                    "result_to_applicable": selected[0]["result_to_applicable"],
                }
            else:
                entry.pop("applicability_controller")
        entry["conditional"] = (
            entry["branch_id"] != "ALWAYS"
            or entry.get("applicability_controller") is not None
        )
        entry["ordinal"] = ordinal
    manifest = {
        "schema": WAVE02_V2_GATE_MANIFEST["schema"],
        "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"] + "::SOURCE::" + suffix,
        "entries": entries,
    }
    occurrence = suffix + "-source-occurrence"
    events = normalize_source_trace_events(
        predicates, control, occurrence_key=occurrence,
        decision_candle_id=decision_candle_id, evaluation_ordinal=0,
    )
    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": manifest["adapter_id"],
        "adapter_version": manifest["adapter_version"],
        "manifest_version": manifest["manifest_version"],
        "manifest_sha256": gate_manifest_digest(manifest),
        "occurrence_key": occurrence,
        "decision_candle_id": decision_candle_id,
        "evaluation_ordinal": 0,
        "source_event_time_s": events[0]["source_event_time_s"],
    }
    result = reconcile_source_events(events, manifest=manifest, envelope=envelope)
    assert result["valid"] is True
    assert result["source_event_count"] == len(events)
    assert result["journal_gate_rows"]
    return result


def test_control_flow_trace_is_absent_when_opt_in_sink_is_not_supplied():
    rows = _rows(100)
    atr = [1.0] * len(rows)
    predicates = []
    plain = compression_signal(rows, 80, "BEAR", atr, "BULL")
    traced = compression_signal(rows, 80, "BEAR", atr, "BULL", trace_out=predicates)
    assert traced == plain
    assert [row["check_id"] for row in predicates] == ["EXPECTED_REGIME"]


def test_wave02_regime_cascade_manifest_binds_each_conditional_to_real_controller():
    entries = {row["check_id"]: row for row in WAVE02_V2_GATE_MANIFEST["entries"]}
    expected = {
        "REGIME_BULL_CLASSIFIER": ("REGIME_WINDOW_WARMUP", {"PASS": True, "FAIL": False}),
        "REGIME_BEAR_CLASSIFIER": ("REGIME_BULL_CLASSIFIER", {"PASS": False, "FAIL": True}),
        "REGIME_RANGE_CLASSIFIER": ("REGIME_RANGE_BRANCH_SELECTED", {"PASS": True, "FAIL": False}),
        "REGIME_TRANSITION_FALLBACK": ("REGIME_TRANSITION_BRANCH_SELECTED", {"PASS": True, "FAIL": False}),
    }
    for check_id, (controller_id, mapping) in expected.items():
        controller = entries[check_id]["branch_controller"]
        assert controller["check_id"] == controller_id
        assert controller["source_function"] == "CausalRegimeLabelerV2.label"
        assert controller["result_to_selected"] == mapping
        assert (controller["provenance_namespace"], controller["check_version"]) == (
            "STRATEGY_LOCAL_CHECK", "v1"
        )
    bear_applicability = entries["REGIME_BEAR_CLASSIFIER"]["applicability_controller"]
    assert bear_applicability == {
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "CausalRegimeLabelerV2.label",
        "check_id": "REGIME_WINDOW_WARMUP",
        "check_version": "v1",
        "result_to_applicable": {"PASS": True, "FAIL": False},
    }



def test_wave02_regime_signal_candidate_share_one_occurrence_order_and_envelope():
    rows = _rows(100)
    labeler = CausalRegimeLabelerV2(window_bars=55, interval_seconds=TF)
    orders = {}
    regime_predicates = SourceEventOrderList(order_by_key=orders)
    regime_controls = SourceEventOrderList(order_by_key=orders)
    labels = labeler.label(rows, trace_out=regime_predicates, control_trace_out=regime_controls)
    t = 80
    predicates = SourceEventOrderList(order=orders[t])
    controls = SourceEventOrderList(order=orders[t])
    # The signal exits on its first source predicate; candidate builder still exercises
    # a real later source path in this same decision-scoped order stream.
    signal, reason = evaluate_hypothesis_signal(
        "BULL-VOLATILITY-01", rows, t, labels[t].label, [1.0] * len(rows),
        trace_out=predicates, control_trace_out=controls,
    )
    candidate, candidate_reason = evaluate_hypothesis_candidate(
        "BULL-VOLATILITY-01",
        {"direction": "LONG", "stop": 95.0, "target": 110.0},
        t, rows, len(rows), trace_out=predicates, control_trace_out=controls,
    )
    assert candidate is not None and candidate_reason is None
    candle_id = str(rows[t]["open_time"])
    occurrence = wave02_occurrence_key(
        hypothesis_id="BULL-VOLATILITY-01", split_id="development_2021_2023",
        decision_candle_id=candle_id, evaluation_ordinal=0,
        preregistration_sha256="a" * 64, data_manifest_sha256="b" * 64,
    )
    events = normalize_wave02_decision_trace(
        regime_predicates, regime_controls, predicates, controls,
        decision_index=t, occurrence_key=occurrence,
        decision_candle_id=candle_id, evaluation_ordinal=0,
    )
    assert events
    assert [row["source_event_ordinal"] for row in events] == list(range(len(events)))
    assert all(row["occurrence_key"] == occurrence for row in events)
    assert all(row["decision_candle_id"] == candle_id for row in events)
    assert all(row["evaluation_ordinal"] == 0 for row in events)
    assert any(row["source_function"] == "CausalRegimeLabelerV2.label" for row in events)
    assert any(row["source_function"] in {"compression_signal", "range_signal"} for row in events)
    assert any(row["source_function"] == "candidate_for" for row in events)
    assert [row["source_event_time_s"] for row in events] == sorted(
        row["source_event_time_s"] for row in events
    )
    assert labels[t].decision_time == rows[t]["open_time"] + TF


def test_wave02_next_open_continuity_branch_is_bound_to_exact_candidate_predicate():
    entries = {row["check_id"]: row for row in WAVE02_V2_GATE_MANIFEST["entries"]}
    assert WAVE02_V2_GATE_MANIFEST["manifest_version"] == "SDE-WAVE02-GATE-MANIFEST-v23"
    entry = entries["NEXT_OPEN_CONTIGUOUS"]
    assert entry["branch_id"] == "ALWAYS"
    assert entry.get("branch_controller") is None


def test_candidate_for_actual_source_events_reconcile_for_success_and_short_circuits():
    source_function = "candidate_for"
    entries = [
        copy.deepcopy(row) for row in WAVE02_V2_GATE_MANIFEST["entries"]
        if row["source_function"] == source_function
    ]
    assert entries
    for ordinal, entry in enumerate(entries):
        controller = entry.get("applicability_controller")
        if (isinstance(controller, dict) and controller.get("version") == "v2"
                and controller.get("mode") == "ANY"):
            local = [
                item for item in controller["controllers"]
                if item["identity"]["source_function"] != "sde_wave02_adapter"
            ]
            if len(local) == 1:
                entry["applicability_controller"] = {
                    **local[0]["identity"],
                    "result_to_applicable": local[0]["result_to_applicable"],
                }
            else:
                entry.pop("applicability_controller")
        elif (isinstance(controller, dict)
              and controller.get("source_function") == "sde_wave02_adapter"):
            entry.pop("applicability_controller")
        entry["conditional"] = (
            entry["branch_id"] != "ALWAYS"
            or entry.get("applicability_controller") is not None
        )
        entry["ordinal"] = ordinal
    scoped_manifest = {
        "schema": WAVE02_V2_GATE_MANIFEST["schema"],
        "adapter_id": WAVE02_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": WAVE02_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": WAVE02_V2_GATE_MANIFEST["manifest_version"] + "::SOURCE::candidate_for",
        "entries": entries,
    }
    rows = _rows(10)
    scenarios = [
        ("success", {"direction":"LONG","stop":95.0,"target":110.0}, 9, "CANDIDATE"),
        ("split-boundary", {"direction":"LONG","stop":95.0,"target":110.0}, 4, "NEXT_OPEN_OUTSIDE_SPLIT"),
        ("non-contiguous", {"direction":"LONG","stop":95.0,"target":110.0}, 9, "NEXT_OPEN_NOT_CONTIGUOUS"),
        ("invalid-direction", {"direction":"SIDEWAYS","stop":105.0,"target":90.0}, 9, "SIGNAL_DIRECTION_INVALID"),
        ("risk-failure", {"direction":"LONG","stop":105.0,"target":110.0}, 9, "ENTRY_GAP_THROUGH_STOP"),
        ("target-failure", {"direction":"LONG","stop":95.0,"target":90.0}, 9, "ENTRY_GAP_THROUGH_TARGET"),
    ]
    for name, signal, split_end, expected in scenarios:
        scenario_rows = [dict(row) for row in rows]
        if name == "non-contiguous":
            scenario_rows[4]["open_time"] += TF
        order = SourceEventOrder()
        predicate_trace = SourceEventOrderList(order=order)
        control_trace = SourceEventOrderList(order=order)
        candidate, reason = candidate_for(
            "BULL-VOLATILITY-01", signal, 3, scenario_rows, split_end,
            trace_out=predicate_trace, control_trace_out=control_trace,
        )
        if expected == "CANDIDATE":
            assert candidate is not None and reason is None
        else:
            assert candidate is None and reason == expected
        source_events = normalize_source_trace_events(
            predicate_trace, control_trace,
            occurrence_key=f"candidate-for-{name}",
            decision_candle_id=str(scenario_rows[3]["open_time"]),
            evaluation_ordinal=0,
        )
        envelope = {
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": scoped_manifest["adapter_id"],
            "adapter_version": scoped_manifest["adapter_version"],
            "manifest_version": scoped_manifest["manifest_version"],
            "manifest_sha256": gate_manifest_digest(scoped_manifest),
            "occurrence_key": f"candidate-for-{name}",
            "decision_candle_id": str(scenario_rows[3]["open_time"]),
            "evaluation_ordinal": 0,
            "source_event_time_s": source_events[0]["source_event_time_s"],
        }
        try:
            reconciled = reconcile_source_events(
                source_events, manifest=scoped_manifest, envelope=envelope,
            )
        except Exception as exc:
            raise AssertionError(f"{name}: {exc}") from exc
        assert reconciled["valid"] is True, name
        assert reconciled["source_event_count"] == len(source_events)
        gate_rows = {row["check_id"]: row for row in reconciled["journal_gate_rows"]}
        assert gate_rows["CANDIDATE_GEOMETRY_PASSED"]["status"] == (
            "PASS" if candidate is not None else "FAIL"
        )
        if candidate is not None:
            assert gate_rows["CANDIDATE_RECORD_CONSTRUCTED"]["status"] == "PASS"
        else:
            assert gate_rows["CANDIDATE_RECORD_CONSTRUCTED"]["status"] == "NOT_EVALUATED"


