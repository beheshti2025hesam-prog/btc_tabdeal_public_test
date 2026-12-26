"""Blackbox Range v2 adapter for the shared historical replay core.

Uses the canonical Range engine on closed 15m/1h/4h Gate.io Spot candles.
The discovered motif is a frozen, bounded feature predicate over the engine's
decision-time snapshot. Spot SHORTs are rejected rather than inventing margin
or derivatives economics. Outcomes are research-only, next-open and stop-first.
"""
from __future__ import annotations

import bisect
import hashlib
import json
from datetime import datetime, timezone
import math
from typing import Any, Callable, Mapping, Sequence

from forward.range_strategy_engine_v2 import MAX_HTF_EMA50_SLOPE_ATR, CostModel, evaluate_range_strategy
from forward.range_strategy_diagnostics_v1 import diagnose_range_candidate
from research.sde_source_event_order_v1 import SourceEventOrder, SourceEventOrderList, normalize_source_trace_events
from forward.range_research_observer_v1 import range_input_window_sha256
from forward.universal_indicator_engine_v1 import OHLCVBar
from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
    evaluation_ordinal_map_v1,
    validate_split_decision_rows_v1,
)

TF_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
ADAPTER_VERSION = "blackbox_range_v2"


def canonical_snapshot_id(observed_at: str, hashes: Mapping[str, str]) -> str:
    import hashlib
    import json
    payload = json.dumps({"observed_at": observed_at, "input_window_sha256": dict(hashes)},
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:24]
MAX_HOLD_BARS = 96
ALLOWED_OPERATORS = frozenset({"gte", "lte", "gt", "lt", "eq", "between"})


def _bars(rows: Sequence[Mapping[str, Any]], timeframe: str) -> list[OHLCVBar]:
    if timeframe not in TF_SECONDS:
        raise ValueError("RANGE_REPLAY_TIMEFRAME_INVALID")
    result = []
    previous = None
    for row in rows:
        stamp = row.get("open_time", row.get("timestamp"))
        if isinstance(stamp, bool) or not isinstance(stamp, int):
            raise ValueError("RANGE_REPLAY_TIMESTAMP_INVALID")
        if row.get("closed") is not True or row.get("source") != "gateio_public_spot":
            raise ValueError("RANGE_REPLAY_CLOSED_GATEIO_CANDLE_REQUIRED")
        if row.get("symbol") != "BTC_USDT" or row.get("timeframe") != timeframe:
            raise ValueError("RANGE_REPLAY_DATA_SCOPE_MISMATCH")
        if previous is not None and stamp - previous != TF_SECONDS[timeframe]:
            raise ValueError("RANGE_REPLAY_GAP_OR_ORDER")
        previous = stamp
        result.append(OHLCVBar(
            stamp, float(row["open"]), float(row["high"]), float(row["low"]),
            float(row["close"]), float(row["volume"]), float(row["quote_volume"]), True,
        ))
    return result


def _motif_matches(features: Mapping[str, Any], definition: Mapping[str, Any], regime: str | None = None) -> bool:
    if definition.get("regime") not in (None, regime):
        return False
    feature = definition.get("feature")
    value = features.get(feature) if isinstance(feature, str) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return False
    # Canonical Blackbox discoveries use quartile buckets frozen on the discovery window.
    bucket = definition.get("bucket")
    cutoffs = definition.get("quantile_cutoffs_frozen_on_discovery_window")
    if bucket is not None:
        if bucket not in ("Q1", "Q2", "Q3", "Q4") or not isinstance(cutoffs, list) or len(cutoffs) != 3:
            return False
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)) for x in cutoffs):
            return False
        q1, q2, q3 = map(float, cutoffs)
        assigned = "Q1" if float(value) <= q1 else "Q2" if float(value) <= q2 else "Q3" if float(value) <= q3 else "Q4"
        # Preserve legacy bucket-only Blackbox motifs. When a threshold
        # predicate is also declared, the bucket narrows its feature domain
        # rather than shadowing the operator/value variant axes.
        if assigned != bucket:
            return False
        if definition.get("operator") is None and "value" not in definition:
            return True
    operator = definition.get("operator")
    if operator not in ALLOWED_OPERATORS:
        return False
    threshold = definition.get("value")
    if operator == "between":
        if not isinstance(threshold, (list, tuple)) or len(threshold) != 2:
            return False
        low, high = threshold
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)) for x in threshold):
            return False
        return float(low) <= float(value) <= float(high)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(float(threshold)):
        return False
    return {
        "gte": lambda: float(value) >= float(threshold),
        "lte": lambda: float(value) <= float(threshold),
        "gt": lambda: float(value) > float(threshold),
        "lt": lambda: float(value) < float(threshold),
        "eq": lambda: float(value) == float(threshold),
    }[operator]()


def _resolve_long(entry: float, stop: float, target: float, future: Sequence[OHLCVBar]) -> dict[str, Any]:
    for bar in future[:MAX_HOLD_BARS]:
        if bar.low <= stop:
            return {"status": "RESOLVED", "exit_reason": "STOP", "exit_price": min(bar.open, stop),
                    "exit_event_time": bar.timestamp, "exit_time": bar.timestamp + 900}
        if bar.high >= target:
            return {"status": "RESOLVED", "exit_reason": "TARGET", "exit_price": target,
                    "exit_event_time": bar.timestamp, "exit_time": bar.timestamp + 900}
    if len(future) >= MAX_HOLD_BARS:
        last = future[MAX_HOLD_BARS - 1]
        return {"status": "RESOLVED", "exit_reason": "TIME", "exit_price": last.close,
                "exit_event_time": last.timestamp, "exit_time": last.timestamp + 900}
    return {"status": "CENSORED", "exit_reason": "INSUFFICIENT_FUTURE_BARS",
            "exit_price": None, "exit_event_time": future[-1].timestamp if future else None,
            "exit_time": future[-1].timestamp + 900 if future else None}


def build_blackbox_range_v2_adapter(
    *, bars_1h_rows: Sequence[Mapping[str, Any]],
    bars_4h_rows: Sequence[Mapping[str, Any]],
    bars_15m_context_rows: Sequence[Mapping[str, Any]] | None = None,
    cost_scenarios_bps: Sequence[float] = (20.0, 30.0, 40.0, 50.0),
    trace_enabled: bool = False,
    discovery_sink: list[dict[str, Any]] | Callable[[dict[str, Any]], None] | None = None,
    evaluation_cache: dict[tuple[int, str, str, str], tuple[Any, Mapping[str, Any], str | None]] | None = None,
    window_cache: dict[tuple[int, int], tuple[list[OHLCVBar], list[OHLCVBar], list[OHLCVBar], dict[str, str]]] | None = None,
    cache_max_entries: int = 50_000,
):
    """Return the explicit callback expected by run_historical_replay.

    The caller must independently inventory/hash each timeframe before passing
    these rows. This closure never opens files or discovers paths on its own.
    """
    if not isinstance(trace_enabled, bool):
        raise ValueError("RANGE_REPLAY_TRACE_ENABLED_MUST_BE_BOOLEAN")
    h1 = _bars(bars_1h_rows, "1h")
    h4 = _bars(bars_4h_rows, "4h")
    b15_context = _bars(bars_15m_context_rows, "15m") if bars_15m_context_rows is not None else None
    b15_context_index = (
        {bar.timestamp: index for index, bar in enumerate(b15_context)}
        if b15_context is not None else None
    )
    h1_close = [bar.timestamp + 3600 for bar in h1]
    h4_close = [bar.timestamp + 14400 for bar in h4]
    if not cost_scenarios_bps or any(
        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)) or x < 0
        for x in cost_scenarios_bps
    ):
        raise ValueError("RANGE_REPLAY_COST_SCENARIO_INVALID")
    scenarios = tuple(float(x) for x in cost_scenarios_bps)
    if isinstance(cache_max_entries, bool) or not isinstance(cache_max_entries, int) or cache_max_entries < 1:
        raise ValueError("RANGE_REPLAY_CACHE_LIMIT_INVALID")

    def adapter(rows: Sequence[Mapping[str, Any]], hypothesis: Mapping[str, Any], split):
        if hypothesis.get("adapter_id") != "blackbox_range_v2":
            raise ValueError("RANGE_REPLAY_HYPOTHESIS_ADAPTER_MISMATCH")
        definition = hypothesis.get("definition")
        if definition is None:
            definition = hypothesis.get("feature_definition", {})
        if not isinstance(definition, Mapping):
            raise ValueError("RANGE_REPLAY_HYPOTHESIS_DEFINITION_INVALID")
        stride = definition.get("evaluation_stride_bars", 1)
        if isinstance(stride, bool) or not isinstance(stride, int) or not 1 <= stride <= 4:
            raise ValueError("RANGE_REPLAY_EVALUATION_STRIDE_INVALID")
        if definition.get("family_id") not in (None, "range_mean_reversion"):
            raise ValueError("RANGE_REPLAY_FAMILY_MISMATCH")
        b15 = b15_context if b15_context is not None else _bars(rows, "15m")
        if b15_context_index is None:
            selected_indices = list(range(0, len(b15), stride))
        else:
            selected_indices = []
            for row_offset, row in enumerate(rows):
                if row_offset % stride:
                    continue
                stamp = int(row.get("open_time", row.get("timestamp")))
                index = b15_context_index.get(stamp)
                if index is None:
                    raise ValueError("RANGE_REPLAY_SPLIT_ROW_NOT_IN_15M_CONTEXT")
                selected_indices.append(index)
        b15_open_times = [bar.timestamp for bar in b15]
        split_end_index = bisect.bisect_left(b15_open_times, split.end_open_time_exclusive)
        replay_context = hypothesis.get("_replay_context")
        occurrence_by_candle: dict[str, dict[str, Any]] = {}
        if replay_context is not None:
            if not isinstance(replay_context, Mapping):
                raise ValueError("RANGE_REPLAY_CONTEXT_INVALID")
            run_id = replay_context.get("run_id")
            dataset_digest = replay_context.get("dataset_manifest_sha256")
            selection_policy = replay_context.get("selection_policy")
            if not isinstance(run_id, str) or not run_id or not isinstance(dataset_digest, str):
                raise ValueError("RANGE_REPLAY_RUN_CONTEXT_REQUIRED")
            if not isinstance(selection_policy, Mapping) or not selection_policy:
                raise ValueError("RANGE_REPLAY_SELECTION_POLICY_REQUIRED")
            if (
                selection_policy.get("decision_timeframe") != "15m"
                or selection_policy.get("stride_bars") != stride
                or selection_policy.get("decision_close_policy") != "STRICTLY_BEFORE_SPLIT_END"
            ):
                raise ValueError("RANGE_REPLAY_SELECTION_POLICY_MISMATCH")
            decision_open_times = [
                b15[i].timestamp for i in selected_indices
                if b15[i].timestamp + TF_SECONDS["15m"] < split.end_open_time_exclusive
            ]
            if not decision_open_times:
                return []
            split_start = getattr(split, "start_open_time", decision_open_times[0])
            validate_split_decision_rows_v1(
                selected_decision_open_times=decision_open_times,
                split_start_open_time_inclusive=split_start,
                split_end_open_time_exclusive=split.end_open_time_exclusive,
                timeframe_seconds=TF_SECONDS["15m"],
            )
            decision_candle_ids = [str(stamp) for stamp in decision_open_times]
            selection_manifest = build_evaluation_selection_manifest_v1(
                dataset_manifest_sha256=dataset_digest,
                split_id=getattr(split, "split_id", "standalone_fixture"),
                split_start_open_time_inclusive=split_start,
                split_end_open_time_exclusive=split.end_open_time_exclusive,
                timeframe="15m",
                timeframe_seconds=TF_SECONDS["15m"],
                selection_policy=selection_policy,
                selected_decision_candle_ids=decision_candle_ids,
            )
            ordinals = evaluation_ordinal_map_v1(decision_candle_ids)
            for candle_id, ordinal in ordinals.items():
                occurrence_by_candle[candle_id] = {
                    "decision_candle_id": candle_id,
                    "evaluation_ordinal": ordinal,
                    "candidate_occurrence_key": candidate_occurrence_key_v1(
                        run_id=run_id,
                        adapter_id="blackbox_range_v2",
                        adapter_version=ADAPTER_VERSION,
                        decision_candle_id=candle_id,
                        evaluation_ordinal=ordinal,
                    ),
                    "evaluation_selection_manifest_sha256": selection_manifest["manifest_sha256"],
                }
        events: list[dict[str, Any]] = []
        busy_until = -1
        for i in selected_indices:
            bar = b15[i]
            observed_epoch = bar.timestamp + 900
            if observed_epoch >= split.end_open_time_exclusive:
                continue
            occurrence = occurrence_by_candle.get(str(bar.timestamp), {})
            n1 = bisect.bisect_right(h1_close, observed_epoch)
            n4 = bisect.bisect_right(h4_close, observed_epoch)
            source_event_order = SourceEventOrder()
            predicate_trace = SourceEventOrderList(order=source_event_order) if trace_enabled else None
            control_flow_trace = SourceEventOrderList(order=source_event_order) if trace_enabled else None

            def trace_check(check_id: str, passed: bool, reason_code: str, evidence: Mapping[str, Any]) -> bool:
                if predicate_trace is not None:
                    evidence_sha = hashlib.sha256(json.dumps(
                        evidence, sort_keys=True, separators=(",", ":"), allow_nan=True, default=str,
                    ).encode("utf-8")).hexdigest()
                    predicate_trace.append({
                        "schema": "hes_range_adapter_predicate_trace_v1",
                        "trace_version": "RANGE-ADAPTER-PREDICATE-TRACE-v1",
                        "provenance": "ADAPTER_EXECUTION_CHECK",
                        "check_id": check_id, "check_version": "v1",
                        "evaluation_order": len(predicate_trace),
                        "result": "PASS" if passed else "FAIL",
                        "reason_code": None if passed else reason_code,
                        "evaluated_at": observed_epoch,
                        "input_evidence_sha256": evidence_sha,
                        "source_function": "build_blackbox_range_v2_adapter",
                        "source_version": ADAPTER_VERSION,
                    })
                return bool(passed)

            def trace_branch(branch_id: str, controller_check_id: str, selected: bool) -> None:
                if control_flow_trace is None:
                    return
                controller_identity = {
                    "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
                    "source_function": "build_blackbox_range_v2_adapter",
                    "check_id": controller_check_id,
                    "check_version": "v1",
                }
                controller_result = "PASS" if selected else "FAIL"
                control_flow_trace.append({
                    "schema": "hes_range_adapter_control_flow_v1",
                    "event_type": "BRANCH_DECIDED",
                    "event_ordinal": len(control_flow_trace),
                    "event_id": hashlib.sha256(json.dumps({
                        "evaluated_at": observed_epoch, "branch_id": branch_id,
                        "selected": bool(selected), "controller_identity": controller_identity,
                        "controller_result": controller_result,
                    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False, default=str).encode("utf-8")).hexdigest()[:24],
                    "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
                    "source_function": "build_blackbox_range_v2_adapter",
                    "source_version": ADAPTER_VERSION,
                    "trace_contract_version": "RANGE-ADAPTER-PREDICATE-TRACE-v1",
                    "evaluated_at": observed_epoch,
                    "input_evidence_sha256": hashlib.sha256(json.dumps({
                        "branch_id": branch_id, "selected": bool(selected),
                        "controller_identity": controller_identity,
                        "controller_result": controller_result,
                    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False, default=str).encode("utf-8")).hexdigest(),
                    "branch_id": branch_id,
                    "selected": bool(selected),
                    "controller_identity": controller_identity,
                    "controller_result": controller_result,
                })

            def trace_applicability(target_check_id: str, controller_check_id: str,
                                    controller_result: str, evidence: Mapping[str, Any],
                                    target_entry: Mapping[str, Any] | None = None) -> None:
                if control_flow_trace is None:
                    return
                controller_identity = {
                    "provenance_namespace": "ADAPTER_EXECUTION_CHECK",
                    "source_function": "build_blackbox_range_v2_adapter",
                    "check_id": controller_check_id,
                    "check_version": "v1",
                }
                target_identity = {
                    "provenance_namespace": (
                        target_entry["provenance_namespace"]
                        if target_entry is not None else "ADAPTER_EXECUTION_CHECK"
                    ),
                    "source_function": (
                        target_entry["source_function"]
                        if target_entry is not None else "build_blackbox_range_v2_adapter"
                    ),
                    "check_id": target_check_id,
                    "check_version": (
                        target_entry["check_version"] if target_entry is not None else "v1"
                    ),
                }
                evidence_row = {
                    "target_identity": target_identity,
                    "emitter_identity": controller_identity,
                    "controller_identity": controller_identity,
                    "controller_result": controller_result, "applicable": False,
                    **dict(evidence),
                }
                control_flow_trace.append({
                    "schema": "hes_range_adapter_control_flow_v1",
                    "event_type": "APPLICABILITY_DECIDED",
                    "event_ordinal": len(control_flow_trace),
                    "event_id": hashlib.sha256(json.dumps(
                        {"evaluated_at": observed_epoch, **evidence_row},
                        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                        allow_nan=False, default=str,
                    ).encode("utf-8")).hexdigest()[:24],
                    "provenance_namespace": target_identity["provenance_namespace"],
                    "source_function": target_identity["source_function"],
                    "source_version": (
                        target_entry["source_version"]
                        if target_entry is not None else ADAPTER_VERSION
                    ),
                    "trace_contract_version": (
                        target_entry["trace_contract_version"]
                        if target_entry is not None else "RANGE-ADAPTER-PREDICATE-TRACE-v1"
                    ),
                    "evaluated_at": observed_epoch,
                    "check_id": target_identity["check_id"],
                    "check_version": target_identity["check_version"],
                    "input_evidence_sha256": hashlib.sha256(json.dumps(
                        evidence_row, sort_keys=True, separators=(",", ":"),
                        ensure_ascii=False, allow_nan=False, default=str,
                    ).encode("utf-8")).hexdigest(),
                    "applicable": False,
                    "controller_identity": controller_identity,
                    "controller_result": controller_result,
                })

            def source_event_payload():
                if not trace_enabled or not occurrence:
                    return {}
                return {"source_events": normalize_source_trace_events(
                    predicate_trace or [], control_flow_trace or [],
                    occurrence_key=occurrence["candidate_occurrence_key"],
                    decision_candle_id=occurrence["decision_candle_id"],
                    evaluation_ordinal=occurrence["evaluation_ordinal"],
                )}

            warmup_ready = i + 1 >= 220 and n1 >= 220 and n4 >= 220
            if not trace_check("CAUSAL_MULTITIMEFRAME_WARMUP", warmup_ready,
                "INSUFFICIENT_CAUSAL_WARMUP", {"15m_count": i + 1, "1h_count": n1, "4h_count": n4}):
                if control_flow_trace is not None:
                    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST
                    warmup_evidence = {
                        "15m_count": i + 1, "1h_count": n1, "4h_count": n4,
                    }
                    for target_entry in RANGE_V2_GATE_MANIFEST["entries"]:
                        if target_entry["check_id"] == "CAUSAL_MULTITIMEFRAME_WARMUP":
                            continue
                        trace_applicability(
                            target_entry["check_id"], "CAUSAL_MULTITIMEFRAME_WARMUP",
                            "FAIL", warmup_evidence, target_entry=target_entry,
                        )
                events.append({**occurrence,
                    "event_type": "NO_TRADE", "event_time": observed_epoch,
                    "reason_code": "INSUFFICIENT_CAUSAL_WARMUP",
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            window_key = (i, observed_epoch)
            cached_window = window_cache.get(window_key) if window_cache is not None else None
            if cached_window is None:
                w15 = b15[max(0, i - 239):i + 1]
                w1 = h1[max(0, n1 - 240):n1]
                w4 = h4[max(0, n4 - 240):n4]
                hashes = {
                    "15m": range_input_window_sha256(w15),
                    "1h": range_input_window_sha256(w1),
                    "4h": range_input_window_sha256(w4),
                }
                if window_cache is not None:
                    window_cache[window_key] = (w15, w1, w4, hashes)
                    if len(window_cache) > cache_max_entries:
                        window_cache.pop(next(iter(window_cache)))
            else:
                w15, w1, w4, hashes = cached_window
            cache_key = (observed_epoch, hashes["15m"], hashes["1h"], hashes["4h"])
            cached = evaluation_cache.get(cache_key) if evaluation_cache is not None else None
            newly_evaluated = cached is None
            if cached is None or trace_enabled:
                engine_kwargs = dict(
                    source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
                    observed_at=datetime.fromtimestamp(observed_epoch, tz=timezone.utc),
                    bars_15m=w15, bars_1h=w1, bars_4h=w4,
                    cost_model=CostModel("ZERO_COST_SCREEN_UNVERIFIED", 0.0, False),
                )
                if trace_enabled:
                    candidate = evaluate_range_strategy(**engine_kwargs, trace_out=predicate_trace, control_trace_out=control_flow_trace)
                else:
                    candidate = evaluate_range_strategy(**engine_kwargs)
                features = dict(candidate.feature_snapshot)
                if trace_enabled:
                    diagnostic = diagnose_range_candidate(candidate, w15, trace_out=predicate_trace, control_trace_out=control_flow_trace, evaluated_at=observed_epoch)
                else:
                    diagnostic = diagnose_range_candidate(candidate, w15)
                regime = None
                if diagnostic.get("status") == "COMPLETE":
                    checks = diagnostic.get("checks", {})
                    regime = (
                        "RANGE"
                        if (
                            all(checks.get(name, {}).get("status") == "PASS" for name in (
                                "range_classifier", "trend_strength", "higher_timeframe_directional_pressure"
                            ))
                            and abs(float(features["ema50_slope_atr_1h"])) <= MAX_HTF_EMA50_SLOPE_ATR
                            and abs(float(features["ema50_slope_atr_4h"])) <= MAX_HTF_EMA50_SLOPE_ATR
                        )
                        else "NO_TRADE"
                    )
                if evaluation_cache is not None and not trace_enabled:
                    evaluation_cache[cache_key] = (candidate, diagnostic, regime)
                    if len(evaluation_cache) > cache_max_entries:
                        evaluation_cache.pop(next(iter(evaluation_cache)))
            else:
                candidate, diagnostic, regime = cached
                features = dict(candidate.feature_snapshot)
            diagnostic_complete = diagnostic.get("status") == "COMPLETE"
            trace_check("RANGE_DIAGNOSTIC_COMPLETE", diagnostic_complete,
                "RANGE_DIAGNOSTIC_INCOMPLETE", {"diagnostic_status": diagnostic.get("status"),
                "reason_codes": diagnostic.get("reason_codes") or []})
            trace_branch("DIAGNOSTIC_COMPLETE", "RANGE_DIAGNOSTIC_COMPLETE", diagnostic_complete)
            if not diagnostic_complete:
                diagnostic_failure_evidence = {
                    "diagnostic_status": diagnostic.get("status"),
                    "reason_codes": diagnostic.get("reason_codes") or [],
                }
                for target_check_id in (
                    "DISCOVERED_MOTIF_MATCH", "ENGINE_RESEARCH_CANDIDATE",
                    "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
                    "ADAPTER_OVERLAP_LOCK_CLEAR", "NEXT_OPEN_LONG_GEOMETRY_VALID",
                ):
                    trace_applicability(
                        target_check_id, "RANGE_DIAGNOSTIC_COMPLETE", "FAIL",
                        diagnostic_failure_evidence,
                    )
                events.append({**occurrence,
                    "event_type": "DATA_EXCLUDED", "event_time": observed_epoch,
                    "reason_code": (diagnostic.get("reason_codes") or ["RANGE_DIAGNOSTIC_INCOMPLETE"])[0],
                    "input_window_sha256": hashes,
                    "evaluation_stride_bars": stride,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue

            trace_check("RANGE_REGIME_CLASSIFICATION", regime == "RANGE",
                "RANGE_REGIME_NOT_CONFIRMED", {
                    "regime": regime,
                    "diagnostic_checks": {
                        key: value.get("status")
                        for key, value in diagnostic.get("checks", {}).items()
                    },
                    "ema50_slope_atr_1h": features.get("ema50_slope_atr_1h"),
                    "ema50_slope_atr_4h": features.get("ema50_slope_atr_4h"),
                })
            if discovery_sink is not None and newly_evaluated:
                observed_at = datetime.fromtimestamp(observed_epoch, tz=timezone.utc).isoformat()
                snapshot_row = {
                    "schema": "hes_blackbox_range_feature_snapshot_v1",
                    "event_id": "RANGE-SNAPSHOT-" + canonical_snapshot_id(observed_at, hashes),
                    "observed_at": observed_at,
                    "market_regime": regime,
                    "feature_snapshot": features,
                    "source": "gateio_public_spot",
                    "symbol": "BTC_USDT",
                    "timeframe": "15m",
                    "family_id": candidate.family_id,
                    "family_version": candidate.family_version,
                    "policy_version": candidate.policy_version,
                    "evaluation_stride_bars": stride,
                    "input_window_sha256": hashes,
                    "research_only": True,
                    "outcomes_used_for_discovery": False,
                    "training_eligible": False,
                    "candidate_generation_authorized": False,
                    "confirmation_approved": False,
                    "risk_approved": False,
                    "decision_authority": False,
                    "cost_model_verified": False,
                    "execution_enabled": False,
                    "orders_placed": False,
                }
                if callable(discovery_sink):
                    discovery_sink(snapshot_row)
                else:
                    discovery_sink.append(snapshot_row)
            motif_match = _motif_matches(features, definition, regime)
            if not trace_check("DISCOVERED_MOTIF_MATCH", motif_match, "DISCOVERED_MOTIF_NOT_SATISFIED",
                {"regime": regime, "feature": definition.get("feature"),
                 "feature_value": features.get(definition.get("feature")) if isinstance(definition.get("feature"), str) else None,
                 "operator": definition.get("operator"), "value": definition.get("value"),
                 "bucket": definition.get("bucket")}):
                events.append({**occurrence,
                    "event_type": "NO_TRADE", "event_time": observed_epoch,
                    "reason_code": "DISCOVERED_MOTIF_NOT_SATISFIED",
                    "market_regime": regime, "input_window_sha256": hashes,
                    "evaluation_stride_bars": stride,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            if not trace_check("ENGINE_RESEARCH_CANDIDATE", candidate.state == "RESEARCH_CANDIDATE",
                "ENGINE_NO_CANDIDATE", {"candidate_state": candidate.state,
                "reason_codes": list(candidate.reason_codes)}):
                for target_check_id in (
                    "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
                    "ADAPTER_OVERLAP_LOCK_CLEAR", "NEXT_OPEN_LONG_GEOMETRY_VALID",
                ):
                    trace_applicability(
                        target_check_id, "ENGINE_RESEARCH_CANDIDATE", "FAIL",
                        {"candidate_state": candidate.state,
                         "reason_codes": list(candidate.reason_codes)},
                    )
                events.append({**occurrence,
                    "event_type": "NO_TRADE", "event_time": observed_epoch,
                    "reason_code": candidate.reason_codes[0] if candidate.reason_codes else "ENGINE_NO_CANDIDATE",
                    "market_regime": regime, "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            if not trace_check("SPOT_LONG_DIRECTION_AUTHORIZED", candidate.direction == "LONG",
                "SPOT_SHORT_ECONOMICS_NOT_AUTHORIZED", {"candidate_direction": candidate.direction}):
                for target_check_id in (
                    "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT", "ADAPTER_OVERLAP_LOCK_CLEAR",
                    "NEXT_OPEN_LONG_GEOMETRY_VALID",
                ):
                    trace_applicability(
                        target_check_id, "SPOT_LONG_DIRECTION_AUTHORIZED", "FAIL",
                        {"candidate_direction": candidate.direction},
                    )
                events.append({**occurrence,
                    "event_type": "REJECTED", "event_time": observed_epoch,
                    "reason_code": "SPOT_SHORT_ECONOMICS_NOT_AUTHORIZED",
                    "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            next_open_valid = not (
                observed_epoch >= split.end_open_time_exclusive or i + 1 >= split_end_index
                or b15[i + 1].timestamp != observed_epoch
            )
            if not trace_check("NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT", next_open_valid,
                "NEXT_OPEN_NOT_CONTIGUOUS_OR_OUTSIDE_SPLIT", {"observed_epoch": observed_epoch,
                "next_open": b15[i + 1].timestamp if i + 1 < len(b15) else None,
                "split_end": split.end_open_time_exclusive, "split_end_index": split_end_index, "index": i}):
                split_failure_evidence = {
                    "observed_epoch": observed_epoch,
                    "next_open": b15[i + 1].timestamp if i + 1 < len(b15) else None,
                    "split_end": split.end_open_time_exclusive,
                    "split_end_index": split_end_index, "index": i,
                }
                for target_check_id in (
                    "ADAPTER_OVERLAP_LOCK_CLEAR", "NEXT_OPEN_LONG_GEOMETRY_VALID",
                ):
                    trace_applicability(
                        target_check_id, "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT", "FAIL",
                        split_failure_evidence,
                    )
                events.append({**occurrence,
                    "event_type": "REJECTED", "event_time": observed_epoch,
                    "reason_code": "NEXT_OPEN_NOT_CONTIGUOUS_OR_OUTSIDE_SPLIT",
                    "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            if not trace_check("ADAPTER_OVERLAP_LOCK_CLEAR", i >= busy_until,
                "OVERLAP_EXCLUDED", {"decision_index": i, "busy_until": busy_until}):
                trace_applicability(
                    "NEXT_OPEN_LONG_GEOMETRY_VALID", "ADAPTER_OVERLAP_LOCK_CLEAR", "FAIL",
                    {"decision_index": i, "busy_until": busy_until},
                )
                events.append({**occurrence,
                    "event_type": "REJECTED", "event_time": observed_epoch,
                    "reason_code": "OVERLAP_EXCLUDED",
                    "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            entry_bar = b15[i + 1]
            entry = entry_bar.open
            stop = float(candidate.stop_loss)
            target = float(candidate.take_profit)
            risk = entry - stop
            geometry_valid = not (risk <= 0 or target <= entry)
            if not trace_check("NEXT_OPEN_LONG_GEOMETRY_VALID", geometry_valid,
                "NEXT_OPEN_INVALIDATES_LONG_GEOMETRY", {"entry": entry, "stop": stop,
                "target": target, "risk": risk}):
                events.append({**occurrence,
                    "event_type": "REJECTED", "event_time": observed_epoch,
                    "reason_code": "NEXT_OPEN_INVALIDATES_LONG_GEOMETRY",
                    "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                })
                continue
            future = b15[i + 1:min(split_end_index, i + 1 + MAX_HOLD_BARS)]
            outcome = _resolve_long(entry, stop, target, future)
            candidate_identity = json.dumps({
                "hypothesis_id": hypothesis.get("hypothesis_id"),
                "observed_at": observed_epoch,
                "input_window_sha256": hashes,
            }, sort_keys=True, separators=(",", ":")).encode("utf-8")
            candidate_event_id = "HES-RANGE-REPLAY-" + hashlib.sha256(candidate_identity).hexdigest()[:24]
            if outcome["status"] == "CENSORED":
                # The position remains open through the split boundary; fail closed.
                busy_until = split_end_index - 1
            else:
                # Release at the actual exit candle close, not at the maximum
                # 96-bar horizon. A decision on that candle's close is eligible:
                # exit_time and the next decision timestamp are the same instant.
                exit_index = bisect.bisect_left(b15_open_times, outcome["exit_event_time"])
                if (
                    exit_index >= split_end_index
                    or b15[exit_index].timestamp != outcome["exit_event_time"]
                    or outcome["exit_time"] != outcome["exit_event_time"] + 900
                ):
                    # Invalid/unmappable exit evidence must never shorten the lock.
                    busy_until = split_end_index - 1
                else:
                    busy_until = exit_index
            gross_r = ((float(outcome["exit_price"]) - entry) / risk
                       if outcome["exit_price"] is not None else None)
            outcome_window = []
            for future_bar in future:
                outcome_window.append({
                    "open_time": future_bar.timestamp,
                    "open": future_bar.open, "high": future_bar.high,
                    "low": future_bar.low, "close": future_bar.close,
                    "volume": future_bar.volume,
                    "quote_volume": future_bar.quote_volume,
                })
                if future_bar.timestamp == outcome["exit_event_time"]:
                    break
            outcome_window_sha256 = hashlib.sha256(json.dumps(
                outcome_window, sort_keys=True, separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")).hexdigest()
            sensitivity = {}
            for bps in scenarios:
                round_trip_cost = entry * (bps / 10000.0)
                net_r = ((float(outcome["exit_price"]) - entry - round_trip_cost) / (risk + round_trip_cost)
                         if outcome["exit_price"] is not None else None)
                sensitivity[f"{bps:g}bps_assumed"] = {
                    "gross_r": gross_r, "net_r": net_r, "costs_verified": False,
                }
            events.extend([
                {
                    **occurrence,
                    "event_type": "CANDIDATE", "event_time": observed_epoch,
                    "candidate_event_id": candidate_event_id,
                    "direction": "LONG", "entry_reference": candidate.entry_reference,
                    "stop_loss": stop, "take_profit": target,
                    "input_window_sha256": hashes,
                    **({"predicate_trace": predicate_trace, "control_flow_trace": control_flow_trace} if predicate_trace is not None else {}),
                    **source_event_payload(),
                },
                {
                    **occurrence,
                    "event_type": "ENTRY", "event_time": entry_bar.timestamp,
                    "candidate_event_id": candidate_event_id,
                    "direction": "LONG", "entry_price": entry,
                    "stop_loss": stop, "take_profit": target,
                    "input_window_sha256": hashes,
                },
                {
                    **occurrence,
                    "event_type": outcome["status"], "event_time": outcome["exit_event_time"],
                    **({
                        "canonical_censor_class": (
                            "SPLIT_BOUNDARY" if split_end_index < len(b15) else "DATA_END"
                        ),
                        "reason_code": outcome["exit_reason"],
                    } if outcome["status"] == "CENSORED" else {}),
                    "candidate_event_id": candidate_event_id,
                    "exit_reason": outcome["exit_reason"], "exit_time": outcome["exit_time"],
                    "exit_price": outcome["exit_price"], "gross_r": gross_r,
                    "outcome_window_sha256": outcome_window_sha256,
                    "cost_sensitivity": sensitivity,
                    "costs_verified": False, "input_window_sha256": hashes,
                },
            ])
        for event in events:
            event.setdefault("evaluation_stride_bars", stride)
        events.sort(key=lambda event: event["event_time"])
        return events

    return adapter
