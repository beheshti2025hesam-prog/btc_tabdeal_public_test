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
    max_events_per_run: int = 250_000,
) -> dict[str, Any]:
    """Run one frozen SDE split and persist/validate every selected decision.

    Journal bytes are deterministic for the same frozen inputs. A completed
    existing Journal is independently revalidated and byte-compared on retry;
    incomplete or conflicting files are never overwritten.
    """
    import hashlib
    import json
    import tempfile

    from research.historical_replay_journal_validator_v1 import (
        SCHEMA_VERSION, validate_journal_v1,
    )

    if not isinstance(run_id, str) or not run_id:
        raise ValueError("SDE_JOURNAL_RUN_ID_REQUIRED")
    if not isinstance(dataset_manifest_sha256, str) or len(dataset_manifest_sha256) != 64:
        raise ValueError("SDE_JOURNAL_DATASET_MANIFEST_SHA_INVALID")
    if any(ch not in "0123456789abcdef" for ch in dataset_manifest_sha256.lower()):
        raise ValueError("SDE_JOURNAL_DATASET_MANIFEST_SHA_INVALID")
    if type(max_events_per_run) is not int or max_events_per_run < 1:
        raise ValueError("SDE_JOURNAL_EVENT_LIMIT_INVALID")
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
    if len(events) > max_events_per_run:
        raise ValueError("SDE_REPLAY_EVENT_COUNT_LIMIT_EXCEEDED")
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
        "hypothesis_sha256": frozen_hypothesis.get("hypothesis_sha256"),
        "preregistration_sha256": frozen_hypothesis.get("preregistration_sha256"),
        "sde_intake_hypothesis_sha256": frozen_hypothesis.get("sde_intake_hypothesis_sha256"),
        "sde_parent_hypothesis_sha256": frozen_hypothesis.get("sde_parent_hypothesis_sha256"),
        "sde_preregistration_sha256": frozen_hypothesis.get("sde_preregistration_sha256"),
        "sde_source_hashes": dict(frozen_hypothesis.get("sde_source_hashes", {})),
        "source_hashes": dict(frozen_hypothesis.get("source_hashes", {})),
        "sde_hypothesis_id": frozen_hypothesis.get("definition", {}).get("sde_hypothesis_id"),
        "timeframe": "4h",
        "timeframe_seconds": TF_SECONDS,
        "authority": "RESEARCH_ONLY",
        "decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    output = Path(output_path)
    gate_manifest = [dict(row) for row in SDE_JOURNAL_GATE_MANIFEST_V1]
    run_manifest = {
        "run_id": run_id,
        "journal_schema_version": SCHEMA_VERSION,
        "gate_manifest": gate_manifest,
        "split_exit_close_policy": split_policy,
    }
    clock_ms = lambda: split_end * 1000

    def _build_expected(path: Path) -> tuple[dict[str, int], dict[str, Any], bytes]:
        writer = ReplayJournalWriterV1(
            path=path,
            run_id=run_id,
            gate_manifest=gate_manifest,
            run_metadata=run_metadata,
            split_exit_close_policy=split_policy,
            clock_ms=clock_ms,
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
        finally:
            writer.close()
        return summary, validation, path.read_bytes()

    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        raise ValueError("SDE_JOURNAL_OUTPUT_SYMLINK_FORBIDDEN")
    if output.exists():
        if not output.is_file():
            raise ValueError("SDE_JOURNAL_OUTPUT_NOT_REGULAR_FILE")
        raw = output.read_bytes()
        try:
            existing_rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        except (ValueError, UnicodeDecodeError):
            raise ValueError("SDE_JOURNAL_EXISTING_INVALID") from None
        if not existing_rows or existing_rows[-1].get("record_type") != "RUN_COMPLETED":
            raise ValueError("SDE_JOURNAL_EXISTING_INCOMPLETE")
        try:
            validation = validate_journal_v1(existing_rows, run_manifest=run_manifest)
        except Exception as exc:
            raise ValueError("SDE_JOURNAL_EXISTING_INVALID:" + str(exc)[:160]) from None
        if existing_rows[0].get("payload", {}).get("run_metadata") != run_metadata:
            raise ValueError("SDE_JOURNAL_EXISTING_MANIFEST_CONFLICT")
        with tempfile.TemporaryDirectory(prefix="hes-sde-journal-verify-") as temporary:
            expected_summary, expected_validation, expected_bytes = _build_expected(
                Path(temporary) / "expected.jsonl"
            )
        if raw != expected_bytes:
            raise ValueError("SDE_JOURNAL_EXISTING_OUTPUT_CONFLICT")
        return {
            "run_id": run_id,
            "journal_path": str(output),
            "journal_sha256": hashlib.sha256(raw).hexdigest(),
            "journal_bytes": len(raw),
            "record_count": len(existing_rows),
            "selection_manifest_sha256": selection_sha,
            "adapter_event_count": len(events),
            "summary": expected_summary,
            "validation": validation,
            "idempotent_replay": True,
        }

    summary, validation, journal_bytes = _build_expected(output)
    return {
        "run_id": run_id,
        "journal_path": str(output),
        "journal_sha256": hashlib.sha256(journal_bytes).hexdigest(),
        "journal_bytes": len(journal_bytes),
        "record_count": len(journal_bytes.splitlines()),
        "selection_manifest_sha256": selection_sha,
        "adapter_event_count": len(events),
        "summary": summary,
        "validation": validation,
        "idempotent_replay": False,
    }
