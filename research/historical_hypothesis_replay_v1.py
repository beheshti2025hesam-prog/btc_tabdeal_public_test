"""Shared, deterministic, research-only historical hypothesis replay.

The orchestrator owns dataset integrity, chronological split isolation, immutable
run identity and the reconstructable event ledger. Strategy logic is supplied only
through the explicit adapter allowlist; this module has no execution or Mother API.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from research.historical_replay_journal_validator_v1 import (
    build_evaluation_selection_manifest_v1,
    candidate_occurrence_key_v1,
)

SCHEMA = "hes_historical_replay_v1"
SPLIT_EXIT_CLOSE_POLICY = "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1"
EVENT_SCHEMA = "hes_historical_replay_event_v1"
MANIFEST_SCHEMA = "hes_historical_dataset_manifest_v1"
HYPOTHESIS_SCHEMA = "hes_frozen_research_hypothesis_v1"
ALLOWED_ADAPTERS = frozenset({"sde_wave02_v2", "blackbox_range_v2", "blackbox_indicator_v1"})
ALLOWED_ACCESS = frozenset({"DEVELOPMENT", "EXPLORATORY", "AUTHORIZED_VALIDATION", "MIXED_DEVELOPMENT_EXPLORATORY"})
ALLOWED_EVENT_TYPES = frozenset({
    "WINDOW_EVALUATED", "NO_TRADE", "REJECTED", "CANDIDATE",
    "ENTRY", "RESOLVED", "CENSORED", "DATA_EXCLUDED",
})
AUTHORITY = {
    "research_only": True, "candidate_generation_authorized": False,
    "decision_authority": False, "mother_decision_authority": False,
    "confirmation_approved": False, "risk_approved": False,
    "risk_gate_bypass": False, "training_eligible": False,
    "execution_enabled": False, "orders_placed": False,
    "paper_activation": False,
}

SDE_EVALUATION_SELECTION_POLICY_V1 = {
    "selection_mode": "ALL_CHRONOLOGICAL_SPLIT_ROWS_AFTER_DECISION_CLOSE_FILTER",
    "decision_timeframe": "4h",
    "stride_bars": 1,
    "ordinal_order": "CHRONOLOGICAL",
    "ordinal_scope": "BEFORE_REGIME_SIGNAL_CANDIDATE_OR_OUTCOME_FILTERING",
    "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
    "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
}


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                     allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path, *, max_rows: int | None = None) -> tuple[str, int]:
    """Hash only the authorized prefix; never read a byte/row beyond max_rows."""
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        while max_rows is None or count < max_rows:
            line = stream.readline()
            if not line:
                break
            digest.update(line)
            count += 1
    return digest.hexdigest(), count


def _safe_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or not relative or ".." in rel.parts:
        raise ValueError("DATASET_PATH_UNSAFE")
    candidate = root / rel
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("DATASET_SYMLINK_FORBIDDEN")
    resolved = candidate.resolve(strict=True)
    try:
        resolved.relative_to(root.resolve(strict=True))
    except ValueError:
        raise ValueError("DATASET_PATH_ESCAPES_ROOT") from None
    if not resolved.is_file():
        raise ValueError("DATASET_NOT_REGULAR_FILE")
    return resolved


@dataclass(frozen=True)
class DatasetManifest:
    schema: str
    dataset_id: str
    venue: str
    market: str
    symbol: str
    timeframe: str
    timeframe_seconds: int
    access_class: str
    first_open_time: int
    last_open_time: int
    row_count: int
    closed_rows: int
    duplicate_count: int
    gap_count: int
    invalid_ohlcv_count: int
    authorized_prefix_rows_only: bool
    source_prefix_sha256: str
    manifest_sha256: str


def inventory_candle_jsonl(
    repository_root: str | Path, relative_path: str, *,
    dataset_id: str, venue: str, market: str, symbol: str, timeframe: str,
    timeframe_seconds: int, access_class: str, max_rows: int,
) -> tuple[list[dict[str, Any]], DatasetManifest]:
    """Read exactly max_rows or EOF. This supports sealed-tail archives safely."""
    root = Path(repository_root).resolve(strict=True)
    path = _safe_path(root, relative_path)
    if access_class not in ALLOWED_ACCESS:
        raise ValueError("DATASET_ACCESS_CLASS_NOT_AUTHORIZED")
    if (not dataset_id or not venue or not market or not symbol or not timeframe
            or type(timeframe_seconds) is not int or timeframe_seconds <= 0
            or type(max_rows) is not int or max_rows <= 0):
        raise ValueError("DATASET_MANIFEST_IDENTITY_INVALID")

    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as stream:
        for _ in range(max_rows):
            line = stream.readline()
            if not line:
                break
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("DATASET_ROW_NOT_OBJECT")
            rows.append(row)
    if not rows:
        raise ValueError("DATASET_EMPTY")
    duplicate_count = gap_count = invalid_count = closed_count = 0
    timestamps: list[int] = []
    previous = None
    for row in rows:
        if row.get("source") not in (venue, "gateio_public_spot") or row.get("symbol") != symbol:
            raise ValueError("DATASET_SOURCE_OR_SYMBOL_MISMATCH")
        if row.get("timeframe") != timeframe:
            raise ValueError("DATASET_TIMEFRAME_MISMATCH")
        stamp = row.get("open_time", row.get("timestamp"))
        if isinstance(stamp, bool) or not isinstance(stamp, int):
            raise ValueError("DATASET_TIMESTAMP_INVALID")
        timestamps.append(stamp)
        if row.get("closed") is True:
            closed_count += 1
        else:
            raise ValueError("DATASET_UNCLOSED_CANDLE")
        values = [row.get(k) for k in ("open", "high", "low", "close", "volume")]
        try:
            op, hi, lo, cl, vol = [float(v) for v in values]
        except (TypeError, ValueError):
            invalid_count += 1
            raise ValueError("DATASET_OHLCV_INVALID") from None
        if (not all(math.isfinite(v) for v in (op, hi, lo, cl, vol))
                or min(op, hi, lo, cl) <= 0 or vol < 0
                or not (lo <= min(op, cl) <= max(op, cl) <= hi)):
            invalid_count += 1
            raise ValueError("DATASET_OHLCV_INVALID")
        if previous is not None:
            if stamp == previous:
                duplicate_count += 1
                raise ValueError("DATASET_DUPLICATE_CANDLE")
            if stamp - previous != timeframe_seconds:
                gap_count += 1
                raise ValueError("DATASET_GAP_OR_NONCHRONOLOGICAL_ORDER")
        previous = stamp

    source_hash, hashed_rows = _file_sha256(path, max_rows=max_rows)
    if hashed_rows != len(rows):
        raise ValueError("DATASET_PREFIX_HASH_ROW_COUNT_MISMATCH")
    body = {
        "schema": MANIFEST_SCHEMA, "dataset_id": dataset_id, "venue": venue,
        "market": market, "symbol": symbol, "timeframe": timeframe,
        "timeframe_seconds": timeframe_seconds, "access_class": access_class,
        "first_open_time": timestamps[0], "last_open_time": timestamps[-1],
        "row_count": len(rows), "closed_rows": closed_count,
        "duplicate_count": duplicate_count, "gap_count": gap_count,
        "invalid_ohlcv_count": invalid_count,
        "authorized_prefix_rows_only": True, "source_prefix_sha256": source_hash,
    }
    manifest = DatasetManifest(**body, manifest_sha256=canonical_sha256(body))
    return rows, manifest


def freeze_hypothesis(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and content-address a discovered hypothesis before it is replayed."""
    if record.get("schema") not in (HYPOTHESIS_SCHEMA, "hes_blackbox_hypothesis_event_v1"):
        raise ValueError("HYPOTHESIS_SCHEMA_INVALID")
    hid = record.get("hypothesis_id")
    adapter = record.get("adapter_id")
    if not isinstance(hid, str) or not hid.strip() or adapter not in ALLOWED_ADAPTERS:
        raise ValueError("HYPOTHESIS_ID_OR_ADAPTER_INVALID")
    if record.get("status") not in ("DISCOVERED", "PREREGISTERED"):
        raise ValueError("HYPOTHESIS_NOT_REPLAYABLE")
    definition = record.get("definition", record.get("feature_definition"))
    if not isinstance(definition, Mapping) or not definition:
        raise ValueError("HYPOTHESIS_DEFINITION_MISSING")
    forbidden = {"net_r", "gross_r", "outcome", "win_rate", "profit_factor", "label"}
    def contains_forbidden(value: Any) -> bool:
        if isinstance(value, Mapping):
            return bool(forbidden.intersection(str(k).lower() for k in value)) or any(
                contains_forbidden(v) for v in value.values()
            )
        if isinstance(value, (list, tuple)):
            return any(contains_forbidden(v) for v in value)
        return False
    if contains_forbidden(definition):
        raise ValueError("HYPOTHESIS_OUTCOME_LABEL_LEAKAGE")
    if record.get("status") == "PREREGISTERED":
        prereg = record.get("preregistration_sha256")
        if not isinstance(prereg, str) or len(prereg) != 64:
            raise ValueError("HYPOTHESIS_PREREGISTRATION_HASH_REQUIRED")
    source_hashes = record.get("source_hashes", {})
    if not isinstance(source_hashes, Mapping) or not source_hashes:
        raise ValueError("HYPOTHESIS_SOURCE_PROVENANCE_MISSING")
    if any(not isinstance(v, str) or len(v) != 64
           or any(c not in "0123456789abcdef" for c in v) for v in source_hashes.values()):
        raise ValueError("HYPOTHESIS_SOURCE_HASH_INVALID")
    frozen = {
        "schema": HYPOTHESIS_SCHEMA, "hypothesis_id": hid,
        "hypothesis_version": str(record.get("hypothesis_version", "1")),
        "source_system": str(record.get("source_system", "UNKNOWN")),
        "adapter_id": adapter, "definition": dict(definition),
        "source_hashes": dict(sorted(source_hashes.items())),
        "status_at_freeze": record.get("status"),
        **AUTHORITY,
    }
    frozen["hypothesis_sha256"] = canonical_sha256(frozen)
    return frozen


@dataclass(frozen=True)
class ChronologicalSplit:
    split_id: str
    start_open_time: int
    end_open_time_exclusive: int
    role: str
    purge_seconds: int


def validate_splits(splits: Sequence[ChronologicalSplit]) -> None:
    if not splits:
        raise ValueError("REPLAY_SPLITS_EMPTY")
    ordered = sorted(splits, key=lambda s: s.start_open_time)
    if list(splits) != ordered:
        raise ValueError("REPLAY_SPLITS_NOT_CHRONOLOGICAL")
    seen = set()
    previous_end = None
    previous_purge = 0
    for split in ordered:
        if (not split.split_id or split.split_id in seen
                or split.role not in ("DEVELOPMENT", "EXPLORATORY", "VALIDATION")
                or split.start_open_time >= split.end_open_time_exclusive
                or type(split.purge_seconds) is not int or split.purge_seconds < 0):
            raise ValueError("REPLAY_SPLIT_INVALID")
        if previous_end is not None and split.start_open_time < previous_end + previous_purge:
            raise ValueError("REPLAY_SPLIT_PURGE_OVERLAP")
        seen.add(split.split_id)
        previous_end = split.end_open_time_exclusive
        previous_purge = split.purge_seconds


def _event_chain(events: Iterable[Mapping[str, Any]], run_id: str) -> list[dict[str, Any]]:
    chained = []
    previous = "0" * 64
    for index, source in enumerate(events):
        event = dict(source)
        if event.get("event_type") not in ALLOWED_EVENT_TYPES:
            raise ValueError("REPLAY_EVENT_TYPE_INVALID")
        stamp = event.get("event_time")
        if isinstance(stamp, bool) or not isinstance(stamp, int):
            raise ValueError("REPLAY_EVENT_TIME_INVALID")
        if event.get("event_type") in ("NO_TRADE", "REJECTED", "DATA_EXCLUDED"):
            if not isinstance(event.get("reason_code"), str) or not event["reason_code"]:
                raise ValueError("REPLAY_REJECTION_REASON_REQUIRED")
        for key, value in AUTHORITY.items():
            if event.get(key, value) is not value:
                raise ValueError("REPLAY_AUTHORITY_ESCALATION")
            event[key] = value
        material = {
            "schema": EVENT_SCHEMA, "run_id": run_id, "sequence": index,
            "event_id": f"{run_id}-EV-{index:08d}",
            "previous_event_sha256": previous, **event,
        }
        material["event_sha256"] = canonical_sha256(material)
        previous = material["event_sha256"]
        chained.append(material)
    return chained


def verify_event_chain(events: Sequence[Mapping[str, Any]]) -> tuple[int, str]:
    previous = "0" * 64
    for index, event in enumerate(events):
        if event.get("schema") != EVENT_SCHEMA or event.get("sequence") != index:
            raise ValueError("REPLAY_LEDGER_SEQUENCE_INVALID")
        if event.get("previous_event_sha256") != previous:
            raise ValueError("REPLAY_LEDGER_CHAIN_BROKEN")
        material = dict(event)
        actual = material.pop("event_sha256", None)
        if canonical_sha256(material) != actual:
            raise ValueError("REPLAY_LEDGER_EVENT_HASH_MISMATCH")
        previous = actual
    return len(events), previous


def run_historical_replay(
    *, frozen_hypothesis: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
    manifest: DatasetManifest, splits: Sequence[ChronologicalSplit],
    adapters: Mapping[str, Callable[[Sequence[Mapping[str, Any]], Mapping[str, Any], ChronologicalSplit], Iterable[Mapping[str, Any]]]],
    output_dir: str | Path, write_journal_v2: bool = False,
) -> dict[str, Any]:
    """Run one allowlisted adapter per split and persist immutable research evidence."""
    validate_splits(splits)
    if type(write_journal_v2) is not bool:
        raise ValueError("REPLAY_JOURNAL_V2_FLAG_INVALID")
    if frozen_hypothesis.get("schema") != HYPOTHESIS_SCHEMA:
        raise ValueError("HYPOTHESIS_NOT_FROZEN")
    adapter_id = frozen_hypothesis.get("adapter_id")
    if adapter_id not in ALLOWED_ADAPTERS or adapter_id not in adapters:
        raise ValueError("REPLAY_ADAPTER_NOT_AVAILABLE")
    if write_journal_v2 and adapter_id not in {"sde_wave02_v2", "blackbox_range_v2"}:
        raise ValueError("REPLAY_JOURNAL_V2_ADAPTER_NOT_SUPPORTED")
    journal_source_manifest = None
    if write_journal_v2:
        from research.sde_replay_gate_manifests_v1 import (
            RANGE_V2_GATE_MANIFEST, WAVE02_V2_GATE_MANIFEST,
        )
        journal_source_manifest = (
            WAVE02_V2_GATE_MANIFEST if adapter_id == "sde_wave02_v2"
            else RANGE_V2_GATE_MANIFEST
        )
    if adapter_id == "sde_wave02_v2" and (
        manifest.timeframe != "4h" or manifest.timeframe_seconds != 14_400
    ):
        raise ValueError("SDE_REPLAY_DATASET_TIMEFRAME_MISMATCH")
    if adapter_id == "blackbox_range_v2" and (
        manifest.timeframe != "15m" or manifest.timeframe_seconds != 900
    ):
        raise ValueError("RANGE_REPLAY_DATASET_TIMEFRAME_MISMATCH")
    if not rows or any(int(b.get("open_time", b.get("timestamp"))) <=
                       int(a.get("open_time", a.get("timestamp"))) for a, b in zip(rows, rows[1:])):
        raise ValueError("REPLAY_DATA_NOT_STRICTLY_CHRONOLOGICAL")
    if manifest.access_class not in ALLOWED_ACCESS:
        raise ValueError("REPLAY_DATASET_NOT_AUTHORIZED")
    if manifest.row_count != len(rows):
        raise ValueError("REPLAY_MANIFEST_ROW_COUNT_MISMATCH")
    if (int(rows[0].get("open_time", rows[0].get("timestamp"))) != manifest.first_open_time
            or int(rows[-1].get("open_time", rows[-1].get("timestamp"))) != manifest.last_open_time):
        raise ValueError("REPLAY_MANIFEST_TIMESTAMP_MISMATCH")
    if manifest.access_class == "MIXED_DEVELOPMENT_EXPLORATORY":
        if any(split.role not in ("DEVELOPMENT", "EXPLORATORY") for split in splits):
            raise ValueError("REPLAY_SPLIT_ROLE_EXCEEDS_DATASET_AUTHORIZATION")
    else:
        expected_role = {
            "DEVELOPMENT": "DEVELOPMENT",
            "EXPLORATORY": "EXPLORATORY",
            "AUTHORIZED_VALIDATION": "VALIDATION",
        }[manifest.access_class]
        if any(split.role != expected_role for split in splits):
            raise ValueError("REPLAY_SPLIT_ROLE_EXCEEDS_DATASET_AUTHORIZATION")
    if adapter_id == "sde_wave02_v2":
        evaluation_selection_policy = SDE_EVALUATION_SELECTION_POLICY_V1
    elif adapter_id == "blackbox_range_v2":
        range_definition = frozen_hypothesis.get("definition")
        if range_definition is None:
            range_definition = frozen_hypothesis.get("feature_definition", {})
        if not isinstance(range_definition, Mapping):
            raise ValueError("RANGE_REPLAY_HYPOTHESIS_DEFINITION_INVALID")
        range_stride = range_definition.get("evaluation_stride_bars", 1)
        if isinstance(range_stride, bool) or not isinstance(range_stride, int) or not 1 <= range_stride <= 4:
            raise ValueError("RANGE_REPLAY_EVALUATION_STRIDE_INVALID")
        evaluation_selection_policy = {
            "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
            "decision_timeframe": "15m",
            "stride_bars": range_stride,
            "ordinal_order": "CHRONOLOGICAL",
            "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
            "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
            "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
        }
    else:
        evaluation_selection_policy = {"selection_mode": "ADAPTER_DEFINED_V1"}
    run_material = {
        "schema": SCHEMA, "hypothesis_sha256": frozen_hypothesis["hypothesis_sha256"],
        "dataset_manifest_sha256": manifest.manifest_sha256,
        "dataset_identity": {
            "venue": manifest.venue, "market": manifest.market,
            "symbol": manifest.symbol, "timeframe": manifest.timeframe,
            "timeframe_seconds": manifest.timeframe_seconds,
        },
        "splits": [asdict(s) for s in splits], "adapter_id": adapter_id,
        "split_exit_close_policy": SPLIT_EXIT_CLOSE_POLICY,
        "evaluation_selection_policy": evaluation_selection_policy,
    }
    run_id = "HES-REPLAY-" + canonical_sha256(run_material)[:24]
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    ledger_path = destination / f"{run_id}.events.jsonl"
    report_path = destination / f"{run_id}.report.json"
    if ledger_path.exists() or report_path.exists():
        if not ledger_path.exists() or not report_path.exists():
            raise ValueError("REPLAY_PARTIAL_OUTPUT_COLLISION")
        existing_report = json.loads(report_path.read_text(encoding="utf-8"))
        if any(existing_report.get(key) != value for key, value in run_material.items()):
            raise ValueError("REPLAY_IMMUTABLE_OUTPUT_CONFLICT")
        if (
            existing_report.get("hypothesis_id") != frozen_hypothesis.get("hypothesis_id")
            or existing_report.get("dataset_id") != manifest.dataset_id
            or existing_report.get("row_count") != manifest.row_count
            or existing_report.get("evidence_class") != "HISTORICAL_RESEARCH_SIMULATION"
            or existing_report.get("costs_verified") is not False
            or existing_report.get("performance_eligible") is not False
            or any(existing_report.get(key) != value for key, value in AUTHORITY.items())
        ):
            raise ValueError("REPLAY_EXISTING_REPORT_AUTHORITY_OR_IDENTITY_INVALID")
        report_digest = existing_report.get("report_sha256")
        report_body = {key: value for key, value in existing_report.items() if key != "report_sha256"}
        if report_digest != canonical_sha256(report_body):
            raise ValueError("REPLAY_EXISTING_REPORT_HASH_INVALID")
        existing_events = [
            json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if len(existing_events) != existing_report.get("event_count"):
            raise ValueError("REPLAY_EXISTING_LEDGER_COUNT_INVALID")
        if verify_event_chain(existing_events)[1] != existing_report.get("events_sha256"):
            raise ValueError("REPLAY_EXISTING_LEDGER_HASH_INVALID")
        if write_journal_v2:
            from research.historical_replay_journal_writer_v1 import (
                ReplayJournalWriterV2, build_journal_v2_run_manifest,
            )
            verified_journals = {}
            for split in splits:
                selected_rows = [
                    row for row in rows
                    if split.start_open_time <= int(row.get("open_time", row.get("timestamp")))
                    < split.end_open_time_exclusive
                ]
                if adapter_id == "sde_wave02_v2":
                    decision_ids = [
                        str(int(row.get("open_time", row.get("timestamp"))))
                        for row in selected_rows
                        if int(row.get("open_time", row.get("timestamp"))) + manifest.timeframe_seconds
                        < split.end_open_time_exclusive
                    ]
                else:
                    stride = evaluation_selection_policy["stride_bars"]
                    decision_ids = [
                        str(int(row.get("open_time", row.get("timestamp"))))
                        for offset, row in enumerate(selected_rows)
                        if offset % stride == 0
                        and int(row.get("open_time", row.get("timestamp"))) + manifest.timeframe_seconds
                        < split.end_open_time_exclusive
                    ]
                if not decision_ids:
                    continue
                selection = build_evaluation_selection_manifest_v1(
                    dataset_manifest_sha256=manifest.manifest_sha256,
                    split_id=split.split_id,
                    split_start_open_time_inclusive=split.start_open_time,
                    split_end_open_time_exclusive=split.end_open_time_exclusive,
                    timeframe=manifest.timeframe, timeframe_seconds=manifest.timeframe_seconds,
                    selection_policy=evaluation_selection_policy,
                    selected_decision_candle_ids=decision_ids,
                )
                v2_manifest = build_journal_v2_run_manifest(
                    run_id=run_id, adapter_gate_manifest=journal_source_manifest,
                    selection_manifest_sha256=selection["manifest_sha256"],
                    selected_decision_candle_ids=decision_ids,
                )
                filename = f"{run_id}.{canonical_sha256(split.split_id)[:12]}.journal-v2.jsonl"
                journal_path = destination / "journal_v2" / filename
                verified = ReplayJournalWriterV2.read_back_validate(
                    journal_path, run_manifest=v2_manifest,
                )
                verified_journals[split.split_id] = {
                    "path": journal_path.relative_to(destination).as_posix(),
                    "integrity_root_sha256": verified["integrity_root_sha256"],
                    "occurrence_count": verified["occurrence_count"],
                    "gate_record_count": verified["gate_record_count"],
                    "candidate_count": verified["candidate_count"],
                }
            if existing_report.get("journal_v2_by_split") != verified_journals:
                raise ValueError("REPLAY_EXISTING_JOURNAL_V2_REPORT_BINDING_MISMATCH")
        return {**existing_report, "idempotent_replay": True}
    raw_events = []
    selection_manifest_sha256_by_split: dict[str, str] = {}
    selection_row_count_by_split: dict[str, int] = {}
    journal_v2_by_split: dict[str, dict[str, Any]] = {}
    journal_v2_validation_inputs: dict[str, tuple[Path, Mapping[str, Any], str | None]] = {}
    for split in splits:
        selected = [row for row in rows
                    if split.start_open_time <= int(row.get("open_time", row.get("timestamp")))
                    < split.end_open_time_exclusive]
        if not selected:
            raw_events.append({
                "event_type": "DATA_EXCLUDED", "event_time": split.start_open_time,
                "reason_code": "SPLIT_HAS_NO_AUTHORIZED_ROWS", "split_id": split.split_id,
            })
            continue
        adapter_hypothesis: Mapping[str, Any] = frozen_hypothesis
        if adapter_id in ("sde_wave02_v2", "blackbox_range_v2"):
            adapter_hypothesis = {
                **frozen_hypothesis,
                "_replay_context": {
                    "run_id": run_id,
                    "dataset_manifest_sha256": manifest.manifest_sha256,
                    "selection_policy": evaluation_selection_policy,
                },
            }
        produced = list(adapters[adapter_id](selected, adapter_hypothesis, split))
        if adapter_id in ("sde_wave02_v2", "blackbox_range_v2"):
            if adapter_id == "sde_wave02_v2":
                expected_decision_ids = [
                    str(int(row.get("open_time", row.get("timestamp"))))
                    for row in selected
                    if int(row.get("open_time", row.get("timestamp"))) + manifest.timeframe_seconds
                    < split.end_open_time_exclusive
                ]
                prefix = "SDE_REPLAY"
            else:
                stride = evaluation_selection_policy["stride_bars"]
                expected_decision_ids = [
                    str(int(row.get("open_time", row.get("timestamp"))))
                    for row_offset, row in enumerate(selected)
                    if row_offset % stride == 0
                    and int(row.get("open_time", row.get("timestamp"))) + manifest.timeframe_seconds
                    < split.end_open_time_exclusive
                ]
                prefix = "RANGE_REPLAY"
            if bool(expected_decision_ids) != bool(produced):
                raise ValueError(f"{prefix}_DECISION_OBSERVATION_COVERAGE_MISMATCH")
            if not expected_decision_ids:
                continue
            if expected_decision_ids:
                selection_manifest = build_evaluation_selection_manifest_v1(
                    dataset_manifest_sha256=manifest.manifest_sha256,
                    split_id=split.split_id,
                    split_start_open_time_inclusive=split.start_open_time,
                    split_end_open_time_exclusive=split.end_open_time_exclusive,
                    timeframe=manifest.timeframe,
                    timeframe_seconds=manifest.timeframe_seconds,
                    selection_policy=evaluation_selection_policy,
                    selected_decision_candle_ids=expected_decision_ids,
                )
                expected_selection_hash = selection_manifest["manifest_sha256"]
            else:
                expected_selection_hash = None
            by_ordinal: dict[int, tuple[str, str]] = {}
            manifest_hashes = set()
            for item in produced:
                ordinal = item.get("evaluation_ordinal")
                candle_id = item.get("decision_candle_id")
                occurrence_key = item.get("candidate_occurrence_key")
                selection_hash = item.get("evaluation_selection_manifest_sha256")
                if (
                    not isinstance(ordinal, int) or isinstance(ordinal, bool) or ordinal < 0
                    or not isinstance(candle_id, str) or not candle_id
                    or not isinstance(occurrence_key, str) or len(occurrence_key) != 64
                    or not isinstance(selection_hash, str) or len(selection_hash) != 64
                ):
                    raise ValueError(f"{prefix}_OCCURRENCE_IDENTITY_INCOMPLETE")
                expected_key = candidate_occurrence_key_v1(
                    run_id=run_id, adapter_id=adapter_id, adapter_version=adapter_id,
                    decision_candle_id=candle_id, evaluation_ordinal=ordinal,
                )
                if occurrence_key != expected_key:
                    raise ValueError(f"{prefix}_OCCURRENCE_KEY_MISMATCH")
                if selection_hash != expected_selection_hash:
                    raise ValueError(f"{prefix}_SELECTION_MANIFEST_HASH_MISMATCH")
                prior = by_ordinal.get(ordinal)
                identity = (candle_id, occurrence_key)
                if prior is not None and prior != identity:
                    raise ValueError(f"{prefix}_OCCURRENCE_IDENTITY_CONFLICT")
                by_ordinal[ordinal] = identity
                manifest_hashes.add(selection_hash)
            if len(manifest_hashes) != 1:
                raise ValueError(f"{prefix}_SELECTION_MANIFEST_INCONSISTENT")
            ordinals = sorted(by_ordinal)
            if ordinals != list(range(len(ordinals))):
                raise ValueError(f"{prefix}_EVALUATION_ORDINALS_NOT_CONTIGUOUS")
            observed_decision_ids = [by_ordinal[index][0] for index in ordinals]
            if observed_decision_ids != expected_decision_ids:
                raise ValueError(f"{prefix}_DECISION_SELECTION_COVERAGE_MISMATCH")
            if len(by_ordinal) != len(expected_decision_ids):
                raise ValueError(f"{prefix}_DECISION_SELECTION_COUNT_MISMATCH")
            if len({value[1] for value in by_ordinal.values()}) != len(by_ordinal):
                raise ValueError(f"{prefix}_OCCURRENCE_KEY_COLLISION")
            selection_manifest_sha256_by_split[split.split_id] = next(iter(manifest_hashes))
            selection_row_count_by_split[split.split_id] = len(by_ordinal)
            if write_journal_v2:
                from research.historical_replay_journal_writer_v1 import (
                    ReplayJournalWriterV2, build_journal_v2_run_manifest,
                )
                occurrence_types = {"NO_TRADE", "REJECTED", "DATA_EXCLUDED", "CANDIDATE"}
                occurrence_events = [row for row in produced if row.get("event_type") in occurrence_types]
                if (len(occurrence_events) != len(expected_decision_ids)
                        or [row.get("decision_candle_id") for row in occurrence_events] != expected_decision_ids):
                    raise ValueError(f"{prefix}_JOURNAL_V2_OCCURRENCE_EVENT_COVERAGE_MISMATCH")
                selection_manifest = build_evaluation_selection_manifest_v1(
                    dataset_manifest_sha256=manifest.manifest_sha256,
                    split_id=split.split_id,
                    split_start_open_time_inclusive=split.start_open_time,
                    split_end_open_time_exclusive=split.end_open_time_exclusive,
                    timeframe=manifest.timeframe,
                    timeframe_seconds=manifest.timeframe_seconds,
                    selection_policy=evaluation_selection_policy,
                    selected_decision_candle_ids=expected_decision_ids,
                )
                v2_manifest = build_journal_v2_run_manifest(
                    run_id=run_id, adapter_gate_manifest=journal_source_manifest,
                    selection_manifest_sha256=selection_manifest["manifest_sha256"],
                    selected_decision_candle_ids=expected_decision_ids,
                )
                lifecycle_by_candidate: dict[str, list[dict[str, Any]]] = {}
                for row in produced:
                    if row.get("event_type") in {"ENTRY", "RESOLVED", "CENSORED"}:
                        candidate_id = row.get("candidate_event_id")
                        if isinstance(candidate_id, str) and candidate_id:
                            lifecycle_by_candidate.setdefault(candidate_id, []).append(row)
                filename = f"{run_id}.{canonical_sha256(split.split_id)[:12]}.journal-v2.jsonl"
                journal_path = destination / "journal_v2" / filename
                journal_path.parent.mkdir(parents=True, exist_ok=True)
                if journal_path.exists():
                    completed = None
                else:
                    with ReplayJournalWriterV2(
                        path=journal_path, run_manifest=v2_manifest,
                        started_at_event_time_s=split.start_open_time,
                    ) as journal_writer:
                        for occurrence_event in occurrence_events:
                            source_events = occurrence_event.get("source_events")
                            if not isinstance(source_events, list) or not source_events:
                                raise ValueError(f"{prefix}_JOURNAL_V2_SOURCE_TRACE_REQUIRED")
                            candidate_id = occurrence_event.get("candidate_event_id")
                            lifecycle = (
                                lifecycle_by_candidate.get(candidate_id, [])
                                if occurrence_event.get("event_type") == "CANDIDATE" else []
                            )
                            journal_writer.record_occurrence(
                                event=occurrence_event, source_events=source_events,
                                adapter_gate_manifest=journal_source_manifest,
                                lifecycle_events=lifecycle,
                                provenance={
                                    "hypothesis_sha256": frozen_hypothesis["hypothesis_sha256"],
                                    "dataset_manifest_sha256": manifest.manifest_sha256,
                                    "selection_manifest_sha256": selection_manifest["manifest_sha256"],
                                    "split_id": split.split_id,
                                    "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
                                },
                            )
                        completed = journal_writer.complete(
                            event_time_s=split.end_open_time_exclusive,
                        )
                        # The complete() call has already validated and sealed
                        # the in-memory chain; release those large row objects.
                        journal_writer.records.clear()
        last = split.start_open_time
        for event in produced:
            event = dict(event)
            if event.get("split_id", split.split_id) != split.split_id:
                raise ValueError("REPLAY_ADAPTER_SPLIT_MISMATCH")
            event["split_id"] = split.split_id
            stamp = event.get("event_time")
            if not isinstance(stamp, int) or isinstance(stamp, bool) or stamp < last or stamp >= split.end_open_time_exclusive:
                raise ValueError("REPLAY_ADAPTER_EVENT_OUTSIDE_CHRONOLOGICAL_SPLIT")
            if event.get("event_type") == "RESOLVED":
                exit_time = event.get("exit_time")
                expected_exit_time = stamp + manifest.timeframe_seconds
                if (
                    not isinstance(exit_time, int) or isinstance(exit_time, bool)
                    or exit_time != expected_exit_time
                    or exit_time > split.end_open_time_exclusive
                ):
                    raise ValueError("REPLAY_RESOLVED_EXIT_CLOSE_OUTSIDE_SPLIT")
            last = stamp
            raw_events.append(event)
        produced.clear()
        if write_journal_v2:
            occurrence_events.clear()
            lifecycle_by_candidate.clear()
            journal_v2_validation_inputs[split.split_id] = (
                journal_path, v2_manifest,
                completed["integrity_root_sha256"] if completed is not None else None,
            )
    chained = _event_chain(raw_events, run_id)
    counts = Counter(event["event_type"] for event in chained)
    event_count = len(chained)
    event_counts = dict(sorted(counts.items()))
    events_sha256 = verify_event_chain(chained)[1]
    ledger_bytes = "".join(json.dumps(e, sort_keys=True, ensure_ascii=False) + "\n" for e in chained).encode()
    # Release the event graph before parsing the much larger persisted Journal.
    raw_events.clear()
    chained.clear()
    del raw_events, chained
    import gc
    gc.collect()
    for split_id, (journal_path, v2_manifest, completed_root) in journal_v2_validation_inputs.items():
        verified = ReplayJournalWriterV2.read_back_validate(
            journal_path, run_manifest=v2_manifest,
        )
        if completed_root is not None and verified["integrity_root_sha256"] != completed_root:
            raise ValueError("REPLAY_JOURNAL_V2_READBACK_ROOT_MISMATCH")
        journal_v2_by_split[split_id] = {
            "path": journal_path.relative_to(destination).as_posix(),
            "integrity_root_sha256": verified["integrity_root_sha256"],
            "occurrence_count": verified["occurrence_count"],
            "gate_record_count": verified["gate_record_count"],
            "candidate_count": verified["candidate_count"],
        }
    report = {
        **run_material, "run_id": run_id, "hypothesis_id": frozen_hypothesis["hypothesis_id"],
        "dataset_id": manifest.dataset_id, "row_count": manifest.row_count,
        "event_count": event_count, "event_counts": event_counts,
        "evaluation_selection_manifest_sha256_by_split": dict(sorted(selection_manifest_sha256_by_split.items())),
        "evaluation_selection_row_count_by_split": dict(sorted(selection_row_count_by_split.items())),
        "journal_v2_by_split": dict(sorted(journal_v2_by_split.items())),
        "events_sha256": events_sha256,
        "costs_verified": False, "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
        "performance_eligible": False, **AUTHORITY,
    }
    report["report_sha256"] = canonical_sha256(report)
    report_bytes = (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    if ledger_path.exists() or report_path.exists():
        if not ledger_path.exists() or not report_path.exists():
            raise ValueError("REPLAY_PARTIAL_OUTPUT_COLLISION")
        if ledger_path.read_bytes() != ledger_bytes or report_path.read_bytes() != report_bytes:
            raise ValueError("REPLAY_IMMUTABLE_OUTPUT_CONFLICT")
        report["idempotent_replay"] = True
        return report
    for path, payload in ((ledger_path, ledger_bytes), (report_path, report_bytes)):
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    report["idempotent_replay"] = False
    return report
