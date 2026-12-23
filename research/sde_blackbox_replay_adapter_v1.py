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
from research.sde_causal_regime_labeler_v2 import CausalRegimeLabelerV2
from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
    evaluation_ordinal_map_v1,
    validate_split_decision_rows_v1,
)

TF_SECONDS = 14_400
SEALED_2025_START = 1_735_689_600
ADAPTER_VERSION = "sde_wave02_v2"

# Journal-facing source trace only. This manifest names the adapter's actual
# ordered branches; it does not add or alter a strategy predicate.
SDE_JOURNAL_GATE_MANIFEST_V1 = [
    {"gate_id": "REGIME_DATA_READY", "gate_version": "sde-wave02-trace-v1", "ordinal": 0},
    {"gate_id": "HYPOTHESIS_REGIME_MATCH", "gate_version": "sde-wave02-trace-v1", "ordinal": 1},
    {"gate_id": "SIGNAL_WARMUP_READY", "gate_version": "sde-wave02-trace-v1", "ordinal": 2},
    {"gate_id": "SIGNAL_GENERATED", "gate_version": "sde-wave02-trace-v1", "ordinal": 3},
    {"gate_id": "ENTRY_CANDIDATE_VALID", "gate_version": "sde-wave02-trace-v1", "ordinal": 4},
    {"gate_id": "OVERLAP_ELIGIBLE", "gate_version": "sde-wave02-trace-v1", "ordinal": 5},
    {"gate_id": "ENTRY_RISK_GEOMETRY", "gate_version": "sde-wave02-trace-v1", "ordinal": 6},
]


def _journal_gate_row(
    gate_id: str, ordinal: int, status: str, evidence_refs: list[str],
    *, reason_code: str | None = None, not_evaluated_reason: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "gate_id": gate_id,
        "gate_version": "sde-wave02-trace-v1",
        "ordinal": ordinal,
        "status": status,
        "reason_codes": [reason_code] if reason_code else (
            [not_evaluated_reason] if status == "NOT_EVALUATED" and not_evaluated_reason else []
        ),
        "evidence_refs": list(evidence_refs),
    }
    if status == "NOT_EVALUATED":
        row["not_evaluated_reason"] = not_evaluated_reason or "UPSTREAM_BRANCH_NOT_REACHED"
    return row


def _journal_skip_gates(start_ordinal: int, evidence_refs: list[str], failed_gate_id: str):
    return [
        _journal_gate_row(
            item["gate_id"], item["ordinal"], "NOT_EVALUATED", evidence_refs,
            not_evaluated_reason=f"UPSTREAM_GATE_FAILED:{failed_gate_id}",
        )
        for item in SDE_JOURNAL_GATE_MANIFEST_V1[start_ordinal:]
    ]


def build_sde_wave02_adapter(
    *, authorized_context_rows: Sequence[Mapping[str, Any]],
    cost_scenarios_bps: Sequence[float] = (20.0, 30.0, 32.0, 40.0, 50.0),
):
    """Return the SDE adapter callback; context must be the authorized prefix only."""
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
    labels = labeler.label(context)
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
            decision_window_sha = hashlib.sha256(json.dumps(
                context[max(0, t - 63):t + 1], sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            ).encode("utf-8")).hexdigest()
            evidence_refs = [f"sha256:{decision_window_sha}"]
            gate_trace: list[dict[str, Any]] = []

            if regime == "INSUFFICIENT_DATA":
                failed = "REGIME_DATA_READY"
                gate_trace.append(_journal_gate_row(
                    failed, 0, "FAIL", evidence_refs,
                    reason_code="REGIME_WARMUP_INSUFFICIENT_55_BARS",
                ))
                gate_trace.extend(_journal_skip_gates(1, evidence_refs, failed))
                events.append({
                    "event_type": "NO_TRADE", "event_time": signal_time,
                    "reason_code": "REGIME_WARMUP_INSUFFICIENT_55_BARS",
                    "market_regime": regime, "hypothesis_id": hid,
                    "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("REGIME_DATA_READY", 0, "PASS", evidence_refs))

            regime_matches = regime == ("RANGE" if hid == "RANGE-VOLUME-PROFILE-01" else expected_regime)
            if not regime_matches:
                failed = "HYPOTHESIS_REGIME_MATCH"
                reason = f"REGIME_NOT_MATCHED:{regime}"
                gate_trace.append(_journal_gate_row(
                    failed, 1, "FAIL", evidence_refs, reason_code=reason,
                ))
                gate_trace.extend(_journal_skip_gates(2, evidence_refs, failed))
                events.append({
                    "event_type": "NO_TRADE", "event_time": signal_time,
                    "reason_code": reason, "market_regime": regime,
                    "hypothesis_id": hid, "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("HYPOTHESIS_REGIME_MATCH", 1, "PASS", evidence_refs))

            warmup_ok = (t >= 58 and atr[t] is not None) if hid == "RANGE-VOLUME-PROFILE-01" else (t >= 63 and atr[t] is not None)
            if not warmup_ok:
                failed = "SIGNAL_WARMUP_READY"
                reason = "SIGNAL_WARMUP_OR_ATR_UNAVAILABLE"
                gate_trace.append(_journal_gate_row(
                    failed, 2, "FAIL", evidence_refs, reason_code=reason,
                ))
                gate_trace.extend(_journal_skip_gates(3, evidence_refs, failed))
                events.append({
                    "event_type": "NO_TRADE", "event_time": signal_time,
                    "reason_code": reason, "market_regime": regime,
                    "hypothesis_id": hid, "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("SIGNAL_WARMUP_READY", 2, "PASS", evidence_refs))

            if hid == "RANGE-VOLUME-PROFILE-01":
                signal, reason = sde.range_signal(context, t, regime, atr)
            else:
                signal, reason = sde.compression_signal(context, t, regime, atr, expected_regime)
            if signal is None:
                failed = "SIGNAL_GENERATED"
                reason = str(reason or "SDE_NO_SIGNAL")
                gate_trace.append(_journal_gate_row(
                    failed, 3, "FAIL", evidence_refs, reason_code=reason,
                ))
                gate_trace.extend(_journal_skip_gates(4, evidence_refs, failed))
                events.append({
                    "event_type": "NO_TRADE", "event_time": signal_time,
                    "reason_code": reason, "market_regime": regime,
                    "hypothesis_id": hid, "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("SIGNAL_GENERATED", 3, "PASS", evidence_refs))

            candidate, reject_reason = sde.candidate_for(hid, signal, t, context, split_end_index)
            if candidate is None:
                failed = "ENTRY_CANDIDATE_VALID"
                reason = str(reject_reason or "SDE_CANDIDATE_REJECTED")
                gate_trace.append(_journal_gate_row(
                    failed, 4, "FAIL", evidence_refs, reason_code=reason,
                ))
                gate_trace.extend(_journal_skip_gates(5, evidence_refs, failed))
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": reason, "market_regime": regime,
                    "hypothesis_id": hid, "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("ENTRY_CANDIDATE_VALID", 4, "PASS", evidence_refs))

            if t < busy_until:
                failed = "OVERLAP_ELIGIBLE"
                gate_trace.append(_journal_gate_row(
                    failed, 5, "FAIL", evidence_refs, reason_code="OVERLAP_EXCLUDED",
                ))
                gate_trace.extend(_journal_skip_gates(6, evidence_refs, failed))
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": "OVERLAP_EXCLUDED", "market_regime": regime,
                    "hypothesis_id": hid, "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("OVERLAP_ELIGIBLE", 5, "PASS", evidence_refs))

            entry_index = t + 1
            direction = candidate["direction"]
            entry = float(candidate["entry"])
            stop = float(candidate["stop_loss"])
            target = float(candidate["take_profit"])
            risk = entry - stop if direction == "LONG" else stop - entry
            if risk <= 0:
                failed = "ENTRY_RISK_GEOMETRY"
                gate_trace.append(_journal_gate_row(
                    failed, 6, "FAIL", evidence_refs,
                    reason_code="NEXT_OPEN_INVALIDATES_RISK_GEOMETRY",
                ))
                events.append({
                    "event_type": "REJECTED", "event_time": signal_time,
                    "reason_code": "NEXT_OPEN_INVALIDATES_RISK_GEOMETRY",
                    "market_regime": regime, "hypothesis_id": hid,
                    "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                    **occurrence,
                })
                continue
            gate_trace.append(_journal_gate_row("ENTRY_RISK_GEOMETRY", 6, "PASS", evidence_refs))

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
                "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                **occurrence,
            })
            events.append({
                "event_type": "ENTRY", "event_time": candidate["entry_timestamp"],
                "candidate_event_id": candidate["candidate_event_id"],
                "direction": direction, "entry_price": entry,
                "stop_loss": stop, "take_profit": target,
                "hypothesis_id": hid,
                "decision_window_sha256": decision_window_sha,
                "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
                **occurrence,
            })
            if resolved is None:
                last = future[-1] if future else context[entry_index]
                events.append({
                    "event_type": "CENSORED", "event_time": sde.ts(last),
                    "candidate_event_id": candidate["candidate_event_id"],
                    "reason_code": "SPLIT_OR_DATA_END_BEFORE_RESOLUTION",
                    "hypothesis_id": hid,
                    "decision_window_sha256": decision_window_sha,
                    "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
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
                "gate_trace": gate_trace, "split_id": getattr(split, "split_id", None),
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
