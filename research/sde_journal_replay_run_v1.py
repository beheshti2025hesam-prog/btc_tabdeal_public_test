"""One-split SDE Wave02 -> append-only Journal v1 research orchestrator.

Requires caller-supplied authorized context and selected split rows. It never
discovers/opens datasets, accesses sealed years, activates strategies, or executes
orders. The SDE adapter remains the sole owner of signal/candidate/outcome logic.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from research.historical_hypothesis_replay_v1 import SDE_EVALUATION_SELECTION_POLICY_V1
from research.historical_replay_journal_writer_v1 import ReplayJournalWriterV1
from research.sde_blackbox_replay_adapter_v1 import (
    SDE_JOURNAL_GATE_MANIFEST_V1,
    SEALED_2025_START,
    TF_SECONDS,
    build_sde_wave02_adapter,
)
from research.sde_wave02_evaluator_v2 import ts
from research.sde_replay_journal_bridge_v1 import write_sde_wave02_events_to_journal_v1


def run_sde_wave02_journal_replay_v1(
    *,
    authorized_context_rows: Sequence[Mapping[str, Any]],
    selected_split_rows: Sequence[Mapping[str, Any]],
    frozen_hypothesis: Mapping[str, Any],
    split: Any,
    run_id: str,
    dataset_manifest_sha256: str,
    output_path: str | Path,
    market_ref: Mapping[str, Any] | None = None,
    cost_scenarios_bps: Sequence[float] = (20.0, 30.0, 32.0, 40.0, 50.0),
) -> dict[str, Any]:
    """Run one frozen SDE split and persist/validate every selected decision."""
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("SDE_JOURNAL_RUN_ID_REQUIRED")
    if not isinstance(dataset_manifest_sha256, str) or len(dataset_manifest_sha256) != 64:
        raise ValueError("SDE_JOURNAL_DATASET_MANIFEST_SHA_INVALID")
    if any(ch not in "0123456789abcdef" for ch in dataset_manifest_sha256.lower()):
        raise ValueError("SDE_JOURNAL_DATASET_MANIFEST_SHA_INVALID")
    split_id = getattr(split, "split_id", None)
    split_start = getattr(split, "start_open_time", None)
    split_end = getattr(split, "end_open_time_exclusive", None)
    if not isinstance(split_id, str) or not split_id:
        raise ValueError("SDE_JOURNAL_SPLIT_ID_REQUIRED")
    if type(split_start) is not int or type(split_end) is not int or split_end <= split_start:
        raise ValueError("SDE_JOURNAL_SPLIT_BOUNDS_INVALID")
    if not selected_split_rows:
        raise ValueError("SDE_JOURNAL_SELECTED_ROWS_EMPTY")
    if not isinstance(frozen_hypothesis, Mapping):
        raise ValueError("SDE_JOURNAL_HYPOTHESIS_INVALID")
    if frozen_hypothesis.get("adapter_id") != "sde_wave02_v2":
        raise ValueError("SDE_JOURNAL_ADAPTER_ID_MISMATCH")

    expected_selected_count = 0
    for row in selected_split_rows:
        candle_open = ts(row)
        if candle_open < SEALED_2025_START and candle_open + TF_SECONDS < split_end:
            expected_selected_count += 1
    if expected_selected_count == 0:
        raise ValueError("SDE_JOURNAL_NO_DECISIONS_INSIDE_SPLIT")

    hypothesis = dict(frozen_hypothesis)
    hypothesis["_replay_context"] = {
        "run_id": run_id,
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "selection_policy": dict(SDE_EVALUATION_SELECTION_POLICY_V1),
    }
    adapter = build_sde_wave02_adapter(
        authorized_context_rows=authorized_context_rows,
        cost_scenarios_bps=cost_scenarios_bps,
    )
    events = adapter(selected_split_rows, hypothesis, split)
    if not events:
        raise ValueError("SDE_JOURNAL_ADAPTER_EMITTED_NO_EVENTS")
    selection_hashes = {event.get("evaluation_selection_manifest_sha256") for event in events}
    if len(selection_hashes) != 1:
        raise ValueError("SDE_JOURNAL_SELECTION_MANIFEST_INCONSISTENT")
    selection_sha = next(iter(selection_hashes))
    if not isinstance(selection_sha, str) or len(selection_sha) != 64:
        raise ValueError("SDE_JOURNAL_SELECTION_MANIFEST_INVALID")

    split_policy = {
        "policy_id": "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1",
        "timeframe_seconds": TF_SECONDS,
        "splits": [{
            "split_id": split_id,
            "start_open_time_inclusive_ms": split_start * 1000,
            "end_open_time_exclusive_ms": split_end * 1000,
        }],
    }
    run_metadata = {
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "evaluation_selection_manifest_sha256": selection_sha,
        "selected_decision_count": expected_selected_count,
        "split_id": split_id,
        "adapter_id": "sde_wave02_v2",
        "adapter_version": "sde_wave02_v2",
        "hypothesis_id": frozen_hypothesis.get("hypothesis_id"),
        "sde_hypothesis_id": frozen_hypothesis.get("definition", {}).get("sde_hypothesis_id"),
        "timeframe": "4h",
        "timeframe_seconds": TF_SECONDS,
        "authority": "RESEARCH_ONLY",
    }
    writer = ReplayJournalWriterV1(
        path=output_path,
        run_id=run_id,
        gate_manifest=SDE_JOURNAL_GATE_MANIFEST_V1,
        run_metadata=run_metadata,
        split_exit_close_policy=split_policy,
    )
    try:
        summary = write_sde_wave02_events_to_journal_v1(
            events=events,
            writer=writer,
            expected_selected_count=expected_selected_count,
            expected_selection_manifest_sha256=selection_sha,
            expected_split_id=split_id,
            market_ref=market_ref,
        )
        validation = writer.complete(
            event_time_ms=split_end * 1000,
            summary=summary,
        )
    except Exception:
        writer.close()
        raise
    return {
        "run_id": run_id,
        "journal_path": str(output_path),
        "selection_manifest_sha256": selection_sha,
        "adapter_event_count": len(events),
        "summary": summary,
        "validation": validation,
    }
