"""SDE Wave02 adapter for the shared research-only replay orchestrator.

Reuses the exact frozen Wave02 signal functions and causal regime labeler. The
caller supplies only the authorized 2021-2024 prefix; this adapter hard-stops at
the 2025 boundary and never opens or discovers the archive itself.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence
import hashlib
import json
import math

from research import sde_wave02_evaluator_v2 as sde
from research.sde_source_event_order_v1 import SourceEventOrder, SourceEventOrderList, normalize_source_trace_events
from research.sde_causal_regime_labeler_v2 import CausalRegimeLabelerV2
from research.sde_replay_gate_manifests_v1 import WAVE02_V2_GATE_MANIFEST
from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
    evaluation_ordinal_map_v1,
    validate_split_decision_rows_v1,
)

TF_SECONDS = 14_400
SEALED_2025_START = 1_735_689_600
ADAPTER_VERSION = "sde_wave02_v2"
_WAVE_CANDIDATE = "candidate_for"


def _adapter_controller_identity(check_id: str) -> dict[str, str]:
    return {
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "sde_wave02_adapter",
        "check_id": check_id,
        "check_version": "v1",
    }


def _trace_adapter_branch(control_trace, *, branch_id: str,
                          controller_witnesses: list[dict[str, Any]],
                          selected: bool, evaluated_at: int,
                          decision_index: int) -> None:
    if control_trace is None:
        return
    if not isinstance(control_trace, list):
        raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
    witnesses = [
        {"identity": dict(row["identity"]), "result": row["result"]}
        for row in controller_witnesses
    ]
    evidence = {
        "branch_id": branch_id,
        "controller_witnesses": witnesses,
        "selected": bool(selected),
        "decision_index": int(decision_index),
    }
    evidence_sha = hashlib.sha256(json.dumps(
        evidence, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    control_trace.append({
        "schema": "hes_sde_wave02_control_flow_v1",
        "event_type": "BRANCH_DECIDED",
        "event_ordinal": len(control_trace),
        "event_id": hashlib.sha256(json.dumps({
            "source_version": "SDE-WAVE02-v2",
            "evaluated_at": int(evaluated_at),
            **evidence,
        }, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()[:24],
        "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
        "source_function": "sde_wave02_adapter",
        "source_version": "SDE-WAVE02-v2",
        "trace_contract_version": sde.TRACE_VERSION,
        "evaluated_at": int(evaluated_at),
        "decision_index": int(decision_index),
        "branch_id": branch_id,
        "controller_witnesses": witnesses,
        "selected": bool(selected),
        "input_evidence_sha256": evidence_sha,
    })



def _trace_adapter_applicability(control_trace, *, check_id: str,
                                 controller_identity: Mapping[str, str],
                                 controller_result: str, evaluated_at: int,
                                 decision_index: int) -> None:
    if control_trace is None:
        return
    if not isinstance(control_trace, list):
        raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
    if controller_result not in {"PASS", "FAIL"}:
        raise ValueError("SDE_APPLICABILITY_CONTROLLER_RESULT_INVALID")
    evidence = {"check_id":check_id,"controller_identity":dict(controller_identity),
                "controller_result":controller_result,"applicable":False,
                "decision_index":int(decision_index)}
    evidence_sha = hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()
    control_trace.append({
        "schema":"hes_sde_wave02_control_flow_v1","event_type":"APPLICABILITY_DECIDED",
        "event_ordinal":len(control_trace),
        "event_id":hashlib.sha256(json.dumps({"source_version":"SDE-WAVE02-v2","evaluated_at":int(evaluated_at),**evidence},
            sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()[:24],
        "provenance_namespace":"ADAPTER_EXECUTION_CHECK","source_function":"sde_wave02_adapter",
        "source_version":"SDE-WAVE02-v2","trace_contract_version":sde.TRACE_VERSION,
        "evaluated_at":int(evaluated_at),"decision_index":int(decision_index),
        "check_id":check_id,"check_version":"v1","applicable":False,
        "controller_identity":dict(controller_identity),"controller_result":controller_result,
        "input_evidence_sha256":evidence_sha,
    })



def _trace_signal_family_applicability(control_trace, *, source_function: str,
                                        controller_check_id: str,
                                        controller_result: str,
                                        evaluated_at: int,
                                        decision_index: int,
                                        controller_identity: Mapping[str, Any] | None = None) -> None:
    if control_trace is None:
        return
    controller = (
        dict(controller_identity)
        if isinstance(controller_identity, Mapping)
        else _adapter_controller_identity(controller_check_id)
    )
    for entry in WAVE02_V2_GATE_MANIFEST["entries"]:
        controller_spec = entry.get("applicability_controller")
        if entry["source_function"] != source_function or not isinstance(controller_spec, Mapping):
            continue
        if "provenance_namespace" in controller_spec:
            declared_controllers = [{
                key: controller_spec[key]
                for key in ("provenance_namespace", "source_function", "check_id", "check_version")
            }]
        elif (controller_spec.get("version") == "v2"
              and controller_spec.get("mode") == "ANY"
              and isinstance(controller_spec.get("controllers"), list)):
            declared_controllers = [
                dict(item.get("identity", {}))
                for item in controller_spec["controllers"]
                if isinstance(item, Mapping)
            ]
        else:
            continue
        if not any(declared_controller == controller for declared_controller in declared_controllers):
            continue
        sde.trace_applicability_decision(
            control_trace, check_id=entry["check_id"],
            source_function=source_function,
            controller_identity=controller,
            controller_result=controller_result,
            evaluated_at=evaluated_at, decision_index=decision_index,
        )


def build_sde_wave02_adapter(
    *, authorized_context_rows: Sequence[Mapping[str, Any]],
    cost_scenarios_bps: Sequence[float] = (20.0, 30.0, 32.0, 40.0, 50.0),
    trace_enabled: bool = False,
):
    """Return the SDE adapter callback; context must be the authorized prefix only."""
    if not isinstance(trace_enabled, bool):
        raise ValueError("SDE_TRACE_ENABLED_MUST_BE_BOOLEAN")
    context = [dict(row) for row in authorized_context_rows]
    if not context:
        raise ValueError("SDE_REPLAY_CONTEXT_EMPTY")
    if len(context) > 8766:
        raise ValueError("SDE_REPLAY_CONTEXT_EXCEEDS_FROZEN_2021_2024_ROWS")
    for i, row in enumerate(context):
        stamp = sde.ts(row)
        if stamp < 1_609_459_200 or stamp >= SEALED_2025_START:
            raise ValueError("SDE_REPLAY_2025_OR_OUT_OF_SCOPE_ROW_FORBIDDEN")
        if row.get("closed") is not True:
            raise ValueError("SDE_REPLAY_CLOSED_CANDLES_REQUIRED")
        if i and stamp - sde.ts(context[i - 1]) != TF_SECONDS:
            raise ValueError("SDE_REPLAY_GAP_OR_ORDER")
    if any(
        isinstance(x, bool) or not isinstance(x, (int, float))
        or not math.isfinite(float(x)) or x < 0
        for x in cost_scenarios_bps
    ):
        raise ValueError("SDE_REPLAY_COST_SCENARIO_INVALID")

    labeler = CausalRegimeLabelerV2(window_bars=55, interval_seconds=TF_SECONDS)
    regime_order_by_decision: dict[int, SourceEventOrder] = {}
    regime_trace = SourceEventOrderList(order_by_key=regime_order_by_decision, key_field="decision_index")
    regime_control_trace = SourceEventOrderList(order_by_key=regime_order_by_decision, key_field="decision_index")
    if trace_enabled:
        labels = labeler.label(
            context, trace_out=regime_trace, control_trace_out=regime_control_trace
        )
    else:
        labels = labeler.label(context)
    regime_trace_by_index: dict[int, list[dict[str, Any]]] = {}
    regime_control_trace_by_index: dict[int, list[dict[str, Any]]] = {}
    for trace_row in regime_trace:
        regime_trace_by_index.setdefault(trace_row["decision_index"], []).append(trace_row)
    for trace_row in regime_control_trace:
        regime_control_trace_by_index.setdefault(trace_row["decision_index"], []).append(trace_row)
    for trace_rows in regime_trace_by_index.values():
        for ordinal, trace_row in enumerate(trace_rows):
            trace_row["evaluation_order"] = ordinal
    atr = sde.wilder_atr(context)
    context_times = [sde.ts(row) for row in context]
    context_index_by_time = {stamp: index for index, stamp in enumerate(context_times)}

    def adapter(rows: Sequence[Mapping[str, Any]], hypothesis: Mapping[str, Any], split):
        definition = hypothesis.get("definition", {})
        hid = definition.get("sde_hypothesis_id")
        if hid not in sde.HYP:
            raise ValueError("SDE_REPLAY_HYPOTHESIS_NOT_IN_FROZEN_WAVE02_REGISTRY")
        if hypothesis.get("adapter_id") != "sde_wave02_v2":
            raise ValueError("SDE_REPLAY_ADAPTER_ID_MISMATCH")
        expected_regime, _, horizon, _ = sde.HYP[hid]
        split_end_index = next(
            (i for i, stamp in enumerate(context_times) if stamp >= split.end_open_time_exclusive),
            len(context),
        )
        selected_indices = []
        for row in rows:
            stamp = sde.ts(row)
            if stamp >= SEALED_2025_START:
                raise ValueError("SDE_REPLAY_2025_ROW_FORBIDDEN")
            index = context_index_by_time.get(stamp)
            if index is None:
                raise ValueError("SDE_REPLAY_SPLIT_ROW_NOT_IN_AUTHORIZED_CONTEXT")
            if context[index] != dict(row):
                raise ValueError("SDE_REPLAY_SPLIT_ROW_CONTEXT_MISMATCH")
            selected_indices.append(index)

        # Freeze the exact decision-row sequence before any regime/signal/candidate
        # branch can discard an observation. Decisions whose candle close equals
        # the exclusive split end are intentionally not part of this selection.
        selected_indices = [
            t for t in selected_indices
            if sde.ts(context[t]) + TF_SECONDS < split.end_open_time_exclusive
        ]
        decision_open_times = [sde.ts(context[t]) for t in selected_indices]
        if not selected_indices:
            return []
        split_start = getattr(split, "start_open_time", decision_open_times[0])
        validate_split_decision_rows_v1(
            selected_decision_open_times=decision_open_times,
            split_start_open_time_inclusive=split_start,
            split_end_open_time_exclusive=split.end_open_time_exclusive,
            timeframe_seconds=TF_SECONDS,
        )
        decision_candle_ids = [str(stamp) for stamp in decision_open_times]
        replay_context = hypothesis.get("_replay_context")
        ordinals: dict[str, int] = {}
        selection_sha: str | None = None
        run_id = None
        if replay_context is not None:
            if not isinstance(replay_context, Mapping):
                raise ValueError("SDE_REPLAY_CONTEXT_INVALID")
            run_id = replay_context.get("run_id")
            dataset_digest = replay_context.get("dataset_manifest_sha256")
            selection_policy = replay_context.get("selection_policy")
            if not isinstance(run_id, str) or not run_id or not isinstance(dataset_digest, str):
                raise ValueError("SDE_REPLAY_RUN_CONTEXT_REQUIRED")
            if not isinstance(selection_policy, Mapping) or not selection_policy:
                raise ValueError("SDE_REPLAY_SELECTION_POLICY_REQUIRED")
            selection_manifest = build_evaluation_selection_manifest_v1(
                dataset_manifest_sha256=dataset_digest,
                split_id=getattr(split, "split_id", "standalone_fixture"),
                split_start_open_time_inclusive=split_start,
                split_end_open_time_exclusive=split.end_open_time_exclusive,
                timeframe="4h",
                timeframe_seconds=TF_SECONDS,
                selection_policy=selection_policy,
                selected_decision_candle_ids=decision_candle_ids,
            )
            ordinals = evaluation_ordinal_map_v1(decision_candle_ids)
            selection_sha = selection_manifest["manifest_sha256"]
        events: list[dict[str, Any]] = []
        busy_until = -1
        for t in selected_indices:
            signal_time = sde.ts(context[t]) + TF_SECONDS
            decision_candle_id = str(sde.ts(context[t]))
            occurrence: dict[str, Any] = {}
            if selection_sha is not None:
                ordinal = ordinals[decision_candle_id]
                occurrence = {
                    "decision_candle_id": decision_candle_id,
                    "evaluation_ordinal": ordinal,
                    "candidate_occurrence_key": candidate_occurrence_key_v1(
                        run_id=run_id, adapter_id="sde_wave02_v2",
                        adapter_version=ADAPTER_VERSION,
                        decision_candle_id=decision_candle_id,
                        evaluation_ordinal=ordinal,
                    ),
                    "evaluation_selection_manifest_sha256": selection_sha,
                }
            regime = labels[t].label
            is_range_hypothesis = hid == "RANGE-VOLUME-PROFILE-01"
            is_bull_bear_hypothesis = hid in {"BULL-VOLATILITY-01", "BEAR-VOLATILITY-01"}
            regime_label_available = regime != "INSUFFICIENT_DATA"
            prior_predicate_trace = regime_trace_by_index.get(t, [])
            prior_control_trace = regime_control_trace_by_index.get(t, [])
            prior_ordinals = [row.get("source_event_ordinal") for row in (*prior_predicate_trace, *prior_control_trace)]
            next_source_ordinal = max(prior_ordinals, default=-1) + 1
            source_event_order = SourceEventOrder(start=next_source_ordinal)
            predicate_trace = (SourceEventOrderList(prior_predicate_trace, order=source_event_order)
                               if trace_enabled else None)
            control_flow_trace = (SourceEventOrderList(prior_control_trace, order=source_event_order)
                                  if trace_enabled else None)
            decision_window_sha = hashlib.sha256(json.dumps(
                context[max(0, t - 63):t + 1], sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")).hexdigest()
            sde.trace_predicate(predicate_trace, check_id="HYPOTHESIS_IS_RANGE",
                passed=is_range_hypothesis, reason_code="HYPOTHESIS_NOT_RANGE",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"hypothesis_id":hid}, provenance="ADAPTER_EXECUTION_CHECK",
                decision_index=t)
            sde.trace_predicate(predicate_trace, check_id="HYPOTHESIS_IS_BULL_OR_BEAR",
                passed=is_bull_bear_hypothesis, reason_code="HYPOTHESIS_NOT_BULL_OR_BEAR",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"hypothesis_id":hid}, provenance="ADAPTER_EXECUTION_CHECK",
                decision_index=t)
            sde.trace_predicate(predicate_trace, check_id="REGIME_LABEL_AVAILABLE",
                passed=regime_label_available,
                reason_code="REGIME_WARMUP_INSUFFICIENT_55_BARS",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"regime":regime,"decision_index":t},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t)
            range_family_applicable = (
                is_range_hypothesis and regime_label_available and regime == "RANGE"
            )
            bull_bear_family_applicable = (
                is_bull_bear_hypothesis and regime_label_available and regime == expected_regime
            )
            range_signal_applicable = (
                range_family_applicable and t >= 58 and atr[t] is not None
            )
            bull_bear_signal_applicable = (
                bull_bear_family_applicable and t >= 63 and atr[t] is not None
            )
            sde.trace_predicate(predicate_trace, check_id="RANGE_SIGNAL_WARMUP_APPLICABLE",
                passed=range_family_applicable, reason_code="RANGE_SIGNAL_BRANCH_NOT_ENTERED",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"hypothesis_id":hid,"regime":regime,"regime_label_available":regime_label_available},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t)
            sde.trace_predicate(predicate_trace, check_id="SIGNAL_WARMUP_APPLICABLE",
                passed=bull_bear_family_applicable, reason_code="SIGNAL_BRANCH_NOT_ENTERED",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"hypothesis_id":hid,"regime":regime,"expected_regime":expected_regime,
                          "regime_label_available":regime_label_available},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t)
            sde.trace_predicate(predicate_trace, check_id="RANGE_ENGINE_APPLICABLE",
                passed=range_signal_applicable, reason_code="RANGE_ENGINE_WARMUP_OR_FAMILY_NOT_APPLICABLE",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"family_applicable":range_family_applicable,"index":t,
                          "atr_available":atr[t] is not None},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t)
            sde.trace_predicate(predicate_trace, check_id="COMPRESSION_ENGINE_APPLICABLE",
                passed=bull_bear_signal_applicable, reason_code="COMPRESSION_ENGINE_WARMUP_OR_FAMILY_NOT_APPLICABLE",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"family_applicable":bull_bear_family_applicable,"index":t,
                          "atr_available":atr[t] is not None},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t)
            range_witnesses = [
                {"identity":_adapter_controller_identity("HYPOTHESIS_IS_RANGE"),
                 "result":"PASS" if is_range_hypothesis else "FAIL"},
                {"identity":_adapter_controller_identity("REGIME_LABEL_AVAILABLE"),
                 "result":"PASS" if regime_label_available else "FAIL"},
            ]
            bull_bear_witnesses = [
                {"identity":_adapter_controller_identity("HYPOTHESIS_IS_BULL_OR_BEAR"),
                 "result":"PASS" if is_bull_bear_hypothesis else "FAIL"},
                {"identity":_adapter_controller_identity("REGIME_LABEL_AVAILABLE"),
                 "result":"PASS" if regime_label_available else "FAIL"},
            ]
            _trace_adapter_branch(control_flow_trace, branch_id="RANGE_HYPOTHESIS",
                controller_witnesses=range_witnesses,
                selected=is_range_hypothesis and regime_label_available,
                evaluated_at=signal_time, decision_index=t)
            _trace_adapter_branch(control_flow_trace, branch_id="BULL_OR_BEAR_HYPOTHESIS",
                controller_witnesses=bull_bear_witnesses,
                selected=is_bull_bear_hypothesis and regime_label_available,
                evaluated_at=signal_time, decision_index=t)
            def source_event_payload():
                if not trace_enabled or not occurrence:
                    return {}
                return {"source_events": normalize_source_trace_events(
                    predicate_trace or [], control_flow_trace or [],
                    occurrence_key=occurrence["candidate_occurrence_key"],
                    decision_candle_id=occurrence["decision_candle_id"],
                    evaluation_ordinal=occurrence["evaluation_ordinal"],
                )}
            if regime == "INSUFFICIENT_DATA":
                if hid == "RANGE-VOLUME-PROFILE-01":
                    _trace_adapter_applicability(
                        control_flow_trace, check_id="RANGE_SIGNAL_WARMUP",
                        controller_identity=_adapter_controller_identity("RANGE_SIGNAL_WARMUP_APPLICABLE"),
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                elif is_bull_bear_hypothesis:
                    _trace_adapter_applicability(
                        control_flow_trace, check_id="SIGNAL_WARMUP",
                        controller_identity=_adapter_controller_identity("SIGNAL_WARMUP_APPLICABLE"),
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                if not bull_bear_signal_applicable:
                    _trace_signal_family_applicability(
                        control_flow_trace, source_function="compression_signal",
                        controller_check_id="COMPRESSION_ENGINE_APPLICABLE",
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                signal, reason = None, "REGIME_WARMUP_INSUFFICIENT_55_BARS"
            elif hid == "RANGE-VOLUME-PROFILE-01":
                range_regime_match = sde.trace_predicate(
                    predicate_trace, check_id="RANGE_REGIME_MATCH", passed=regime == "RANGE",
                    reason_code=f"REGIME_NOT_MATCHED:{regime}", source_function="sde_wave02_adapter",
                    evaluated_at=signal_time, evidence={"regime":regime,"expected_regime":"RANGE"},
                    provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
                )
                if not range_regime_match:
                    _trace_adapter_applicability(
                        control_flow_trace, check_id="RANGE_SIGNAL_WARMUP",
                        controller_identity=_adapter_controller_identity("RANGE_SIGNAL_WARMUP_APPLICABLE"),
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                    _trace_signal_family_applicability(
                        control_flow_trace, source_function="compression_signal",
                        controller_check_id="COMPRESSION_ENGINE_APPLICABLE",
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                    signal, reason = None, f"REGIME_NOT_MATCHED:{regime}"
                else:
                    range_warmup_passed = sde.trace_predicate(
                        predicate_trace, check_id="RANGE_SIGNAL_WARMUP",
                        passed=t >= 58 and atr[t] is not None,
                        reason_code="SIGNAL_WARMUP_OR_ATR_UNAVAILABLE",
                        source_function="sde_wave02_adapter", evaluated_at=signal_time,
                        evidence={"index":t,"atr_available":atr[t] is not None},
                        provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
                    )
                    _trace_signal_family_applicability(
                        control_flow_trace, source_function="compression_signal",
                        controller_check_id="COMPRESSION_ENGINE_APPLICABLE",
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                    if not range_warmup_passed:
                        signal, reason = None, "SIGNAL_WARMUP_OR_ATR_UNAVAILABLE"
                    elif trace_enabled:
                        signal, reason = sde.range_signal(
                            context, t, regime, atr,
                            trace_out=predicate_trace, control_trace_out=control_flow_trace,
                        )
                    else:
                        signal, reason = sde.range_signal(context, t, regime, atr)
            else:
                expected_regime_match = sde.trace_predicate(
                    predicate_trace, check_id="EXPECTED_REGIME_MATCH",
                    passed=regime == expected_regime,
                    reason_code=f"REGIME_NOT_MATCHED:{regime}", source_function="sde_wave02_adapter",
                    evaluated_at=signal_time,
                    evidence={"regime":regime,"expected_regime":expected_regime},
                    provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
                )
                if not expected_regime_match:
                    _trace_adapter_applicability(
                        control_flow_trace, check_id="SIGNAL_WARMUP",
                        controller_identity=_adapter_controller_identity("SIGNAL_WARMUP_APPLICABLE"),
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                    _trace_signal_family_applicability(
                        control_flow_trace, source_function="compression_signal",
                        controller_check_id="COMPRESSION_ENGINE_APPLICABLE",
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                    signal, reason = None, f"REGIME_NOT_MATCHED:{regime}"
                else:
                    signal_warmup_passed = sde.trace_predicate(
                        predicate_trace, check_id="SIGNAL_WARMUP",
                        passed=t >= 63 and atr[t] is not None,
                        reason_code="SIGNAL_WARMUP_OR_ATR_UNAVAILABLE",
                        source_function="sde_wave02_adapter", evaluated_at=signal_time,
                        evidence={"index":t,"atr_available":atr[t] is not None},
                        provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
                    )
                    if not signal_warmup_passed:
                        _trace_signal_family_applicability(
                            control_flow_trace, source_function="compression_signal",
                            controller_check_id="COMPRESSION_ENGINE_APPLICABLE",
                            controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                        )
                        signal, reason = None, "SIGNAL_WARMUP_OR_ATR_UNAVAILABLE"
                    elif trace_enabled:
                        signal, reason = sde.compression_signal(
                            context, t, regime, atr, expected_regime,
                            trace_out=predicate_trace, control_trace_out=control_flow_trace,
                        )
                    else:
                        signal, reason = sde.compression_signal(context, t, regime, atr, expected_regime)
                    reference_windows_incomplete = any(
                        row.get("check_id") == "REFERENCE_WINDOWS_COMPLETE"
                        and row.get("result") == "FAIL"
                        for row in (predicate_trace or [])
                    )
                    if reference_windows_incomplete:
                        _trace_signal_family_applicability(
                            control_flow_trace, source_function="compression_signal",
                            controller_check_id="REFERENCE_WINDOWS_COMPLETE",
                            controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                            controller_identity={
                                "provenance_namespace": "STRATEGY_LOCAL_CHECK",
                                "source_function": "compression_signal",
                                "check_id": "REFERENCE_WINDOWS_COMPLETE",
                                "check_version": "v1",
                            },
                        )
            if not range_signal_applicable:
                _trace_signal_family_applicability(
                    control_flow_trace, source_function="range_signal",
                    controller_check_id="RANGE_ENGINE_APPLICABLE",
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
            signal_available = signal is not None
            sde.trace_predicate(
                predicate_trace, check_id="SIGNAL_AVAILABLE",
                passed=signal_available,
                reason_code=None if signal_available else "SDE_SIGNAL_UNAVAILABLE",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"signal_available":signal_available,"reason":str(reason or "")},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
            )
            _trace_adapter_branch(
                control_flow_trace, branch_id="SIGNAL_AVAILABLE",
                controller_witnesses=[{
                    "identity": _adapter_controller_identity("SIGNAL_AVAILABLE"),
                    "result": "PASS" if signal_available else "FAIL",
                }],
                selected=signal_available, evaluated_at=signal_time, decision_index=t,
            )
            if not signal_available:
                _trace_signal_family_applicability(
                    control_flow_trace, source_function=_WAVE_CANDIDATE,
                    controller_check_id="SIGNAL_AVAILABLE",
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
                for downstream_check in (
                    "ADAPTER_OVERLAP_LOCK_CLEAR",
                    "ADAPTER_NEXT_OPEN_RISK_POSITIVE",
                    "ADAPTER_OUTCOME_EVALUATION_STARTED",
                ):
                    _trace_adapter_applicability(
                        control_flow_trace, check_id=downstream_check,
                        controller_identity=_adapter_controller_identity("SIGNAL_AVAILABLE"),
                        controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                    )
                events.append({
                    "event_type": "NO_TRADE", "event_time": signal_time,
                    "reason_code": str(reason or "SDE_NO_SIGNAL"),
                    "market_regime": regime, "hypothesis_id": hid,
                    "decision_window_sha256": decision_window_sha,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **occurrence,
                    **source_event_payload(),
                })
                continue
            if trace_enabled:
                candidate, reject_reason = sde.candidate_for(hid, signal, t, context, split_end_index, trace_out=predicate_trace, control_trace_out=control_flow_trace)
            else:
                candidate, reject_reason = sde.candidate_for(hid, signal, t, context, split_end_index)
            candidate_constructed = candidate is not None
            sde.trace_predicate(
                predicate_trace, check_id="CANDIDATE_CONSTRUCTION_ATTEMPTED",
                passed=candidate_constructed,
                reason_code="CANDIDATE_CONSTRUCTION_REJECTED",
                source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"decision_index":t,"hypothesis_id":hid,
                          "candidate_constructed":candidate_constructed,
                          "reject_reason":str(reject_reason or "")},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
            )
            _trace_adapter_branch(
                control_flow_trace, branch_id="CANDIDATE_CONSTRUCTED",
                controller_witnesses=[{
                    "identity": _adapter_controller_identity("CANDIDATE_CONSTRUCTION_ATTEMPTED"),
                    "result": "PASS" if candidate_constructed else "FAIL",
                }],
                selected=candidate_constructed, evaluated_at=signal_time, decision_index=t,
            )
            if candidate is None:
                _trace_adapter_applicability(
                    control_flow_trace, check_id="ADAPTER_NEXT_OPEN_RISK_POSITIVE",
                    controller_identity=_adapter_controller_identity("CANDIDATE_CONSTRUCTION_ATTEMPTED"),
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
                _trace_adapter_applicability(
                    control_flow_trace, check_id="ADAPTER_OUTCOME_EVALUATION_STARTED",
                    controller_identity=_adapter_controller_identity("CANDIDATE_CONSTRUCTION_ATTEMPTED"),
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": str(reject_reason or "SDE_CANDIDATE_REJECTED"),
                    "market_regime": regime, "hypothesis_id": hid,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **occurrence,
                    **source_event_payload(),
                })
                continue
            overlap_clear = sde.trace_predicate(
                predicate_trace, check_id="ADAPTER_OVERLAP_LOCK_CLEAR", passed=t>=busy_until,
                reason_code="OVERLAP_EXCLUDED", source_function="sde_wave02_adapter", evaluated_at=signal_time,
                evidence={"decision_index":t,"busy_until":busy_until},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
            )
            _trace_adapter_branch(
                control_flow_trace, branch_id="OVERLAP_LOCK_CLEAR",
                controller_witnesses=[{
                    "identity": _adapter_controller_identity("ADAPTER_OVERLAP_LOCK_CLEAR"),
                    "result": "PASS" if overlap_clear else "FAIL",
                }],
                selected=overlap_clear, evaluated_at=signal_time, decision_index=t,
            )
            if not overlap_clear:
                _trace_adapter_applicability(
                    control_flow_trace, check_id="ADAPTER_OUTCOME_EVALUATION_STARTED",
                    controller_identity=_adapter_controller_identity("ADAPTER_OVERLAP_LOCK_CLEAR"),
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": "OVERLAP_EXCLUDED",
                    "market_regime": regime, "hypothesis_id": hid,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **occurrence,
                    **source_event_payload(),
                })
                continue

            entry_index = t + 1
            direction = candidate["direction"]
            entry = float(candidate["entry"])
            stop = float(candidate["stop_loss"])
            target = float(candidate["take_profit"])
            risk = entry - stop if direction == "LONG" else stop - entry
            next_open_risk_positive = sde.trace_predicate(
                predicate_trace, check_id="ADAPTER_NEXT_OPEN_RISK_POSITIVE", passed=not (risk<=0),
                reason_code="NEXT_OPEN_INVALIDATES_RISK_GEOMETRY", source_function="sde_wave02_adapter",
                evaluated_at=signal_time, evidence={"direction":direction,"entry":entry,"stop":stop,"risk":risk},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
            )
            _trace_adapter_branch(
                control_flow_trace, branch_id="NEXT_OPEN_RISK_POSITIVE",
                controller_witnesses=[{
                    "identity": _adapter_controller_identity("ADAPTER_NEXT_OPEN_RISK_POSITIVE"),
                    "result": "PASS" if next_open_risk_positive else "FAIL",
                }],
                selected=next_open_risk_positive, evaluated_at=signal_time, decision_index=t,
            )
            if not next_open_risk_positive:
                _trace_adapter_applicability(
                    control_flow_trace, check_id="ADAPTER_OUTCOME_EVALUATION_STARTED",
                    controller_identity=_adapter_controller_identity("ADAPTER_NEXT_OPEN_RISK_POSITIVE"),
                    controller_result="FAIL", evaluated_at=signal_time, decision_index=t,
                )
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": "NEXT_OPEN_INVALIDATES_RISK_GEOMETRY",
                    "market_regime": regime, "hypothesis_id": hid,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **occurrence,
                    **source_event_payload(),
                })
                continue

            sde.trace_predicate(
                predicate_trace, check_id="ADAPTER_OUTCOME_EVALUATION_STARTED", passed=True,
                reason_code="OUTCOME_EVALUATION_NOT_REACHED", source_function="sde_wave02_adapter",
                evaluated_at=signal_time,
                evidence={"decision_index":t,"entry_index":entry_index,"horizon_bars":horizon,
                          "split_end_index":split_end_index},
                provenance="ADAPTER_EXECUTION_CHECK", decision_index=t,
            )
            future = context[entry_index:min(split_end_index, entry_index + horizon)]
            resolved = None
            for offset, bar in enumerate(future):
                op, hi, lo, cl = map(float, (bar["open"], bar["high"], bar["low"], bar["close"]))
                if direction == "LONG":
                    if lo <= stop:
                        resolved = (entry_index + offset, "STOP", min(op, stop))
                        break
                    if hi >= target:
                        resolved = (entry_index + offset, "TARGET", target)
                        break
                else:
                    if hi >= stop:
                        resolved = (entry_index + offset, "STOP", max(op, stop))
                        break
                    if lo <= target:
                        resolved = (entry_index + offset, "TARGET", target)
                        break
            if resolved is None and len(future) >= horizon:
                resolved = (entry_index + horizon - 1, "TIME", float(future[horizon - 1]["close"]))

            events.append({
                "event_type": "CANDIDATE", "event_time": signal_time,
                "candidate_event_id": candidate["candidate_event_id"],
                "direction": direction, "market_regime": regime,
                "entry_reference": entry, "stop_loss": stop, "take_profit": target,
                "max_holding_bars": horizon, "hypothesis_id": hid,
                "decision_window_sha256": decision_window_sha,
                **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                **occurrence,
                **source_event_payload(),
            })
            events.append({
                "event_type": "ENTRY", "event_time": candidate["entry_timestamp"],
                "candidate_event_id": candidate["candidate_event_id"],
                "direction": direction, "entry_price": entry,
                "stop_loss": stop, "take_profit": target,
                "hypothesis_id": hid,
                "decision_window_sha256": decision_window_sha,
                **occurrence,
            })
            if resolved is None:
                last = future[-1] if future else context[entry_index]
                events.append({
                    "event_type": "CENSORED", "event_time": sde.ts(last),
                    "candidate_event_id": candidate["candidate_event_id"],
                    "reason_code": "SPLIT_OR_DATA_END_BEFORE_RESOLUTION",
                    "canonical_censor_class": (
                        "SPLIT_BOUNDARY" if split_end_index < len(context) else "DATA_END"
                    ),
                    "hypothesis_id": hid,
                    "decision_window_sha256": decision_window_sha,
                    "outcome_window_sha256": hashlib.sha256(json.dumps(
                        future, sort_keys=True, separators=(",", ":"), allow_nan=False,
                    ).encode("utf-8")).hexdigest(),
                    **occurrence,
                })
                busy_until = split_end_index
                continue

            exit_index, exit_reason, exit_price = resolved
            signed = 1.0 if direction == "LONG" else -1.0
            gross_r = signed * (exit_price - entry) / risk
            sensitivity = {}
            for bps in cost_scenarios_bps:
                cost = entry * (float(bps) / 10000.0)
                net_r = (signed * (exit_price - entry) - cost) / (risk + cost)
                sensitivity[f"{float(bps):g}bps_assumed"] = {
                    "gross_r": gross_r, "net_r": net_r, "costs_verified": False,
                }
            events.append({
                "event_type": "RESOLVED", "event_time": sde.ts(context[exit_index]),
                "candidate_event_id": candidate["candidate_event_id"],
                "exit_time": sde.ts(context[exit_index]) + TF_SECONDS,
                "exit_reason": exit_reason, "exit_price": exit_price,
                "gross_r": gross_r, "cost_sensitivity": sensitivity,
                "costs_verified": False, "hypothesis_id": hid,
                "decision_window_sha256": decision_window_sha,
                "outcome_window_sha256": hashlib.sha256(json.dumps(
                    context[entry_index:exit_index + 1], sort_keys=True,
                    separators=(",", ":"), allow_nan=False,
                ).encode("utf-8")).hexdigest(),
                **occurrence,
            })
            busy_until = exit_index

        events.sort(key=lambda event: event["event_time"])
        return events

    return adapter
