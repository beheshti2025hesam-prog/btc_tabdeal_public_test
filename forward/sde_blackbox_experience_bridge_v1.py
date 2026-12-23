"""Research-only adapter from frozen SDE Wave 02 journals into Blackbox experience memory.

The adapter produces FAMILY_RESEARCH references only. It never writes a ledger,
creates strategy candidates, assigns TRAIN/OOS, or grants performance eligibility.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .blackbox_experience_memory_v1 import append_and_seal_experience_events, build_experience_event

REPORT_SCHEMA = "hes.sde_wave02_evaluation.v2"
EVENT_SCHEMA = "hes.sde_wave02_event.v2"
ALLOWED_EVENT_TYPES = {
    "SIGNAL", "NO_TRADE", "REJECTED", "ENTRY", "OVERLAP_EXCLUDED",
    "RESOLVED", "CENSORED",
}
REGIME_MAP = {
    "BULL": "BULLISH",
    "BEAR": "BEARISH",
    "RANGE": "RANGE",
    "TRANSITION": "NO_TRADE",
    "INSUFFICIENT_DATA": "NO_TRADE",
}


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_repo_file(root: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or not relative or ".." in candidate.parts:
        raise ValueError("SDE_SOURCE_PATH_UNSAFE")
    unresolved = root / candidate
    current = root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("SDE_SOURCE_SYMLINK_FORBIDDEN")
    resolved = unresolved.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError("SDE_SOURCE_ESCAPES_REPOSITORY") from None
    if not resolved.is_file():
        raise ValueError("SDE_SOURCE_NOT_REGULAR_FILE")
    return resolved


def _validate_report(report: dict[str, Any]) -> None:
    if report.get("schema") != REPORT_SCHEMA:
        raise ValueError("SDE_REPORT_SCHEMA_INVALID")
    authority = report.get("authority")
    if not isinstance(authority, dict) or any(
        authority.get(key) is not False
        for key in (
            "candidate_generation_authorized", "decision_authority",
            "execution_enabled", "orders_placed", "paper_activation",
            "risk_gate_bypass",
        )
    ) or authority.get("research_only") is not True:
        raise ValueError("SDE_REPORT_AUTHORITY_INVALID")
    if report.get("costs_unverified") is not True:
        raise ValueError("SDE_COSTS_MUST_REMAIN_UNVERIFIED")
    if report.get("rows_2025_read") is not False or report.get("final_2025_authorized") is not False:
        raise ValueError("SDE_2025_HOLDOUT_BOUNDARY_INVALID")
    for key in ("data_manifest_sha256", "historical_evaluator_sha256", "policy_sha256", "registry_sha256"):
        value = report.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError(f"SDE_REPORT_HASH_INVALID:{key}")
    if report.get("rows_2021_2024") != 8766:
        raise ValueError("SDE_REPORT_ROW_COUNT_INVALID")


def _event_regime(row: dict[str, Any]) -> str | None:
    value = row.get("market_regime")
    if value is None and isinstance(row.get("candidate_record"), dict):
        value = row["candidate_record"].get("market_regime")
    return value


def _event_direction(row: dict[str, Any]) -> str | None:
    value = row.get("direction")
    if value is None and isinstance(row.get("candidate_record"), dict):
        value = row["candidate_record"].get("direction")
    return value


def _event_time(row: dict[str, Any]) -> str:
    candidates = [row]
    nested = row.get("candidate_record")
    if isinstance(nested, dict):
        candidates.append(nested)
    outcome = row.get("outcome")
    if isinstance(outcome, dict):
        candidates.append(outcome)
    for source in candidates:
        for key in ("signal_time", "regime_decision_time", "entry_timestamp",
                    "candidate_time", "exit_timestamp", "resolved_at", "exit_time"):
            value = source.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return datetime.fromtimestamp(value, timezone.utc).isoformat()
    raise ValueError("SDE_EVENT_TIMESTAMP_MISSING")


def _event_order_timestamp(row: dict[str, Any]) -> int:
    event_type = row.get("event_type")
    nested = row.get("candidate_record")
    outcome = row.get("outcome")
    sources = [row]
    if isinstance(nested, dict):
        sources.append(nested)
    if isinstance(outcome, dict):
        sources.append(outcome)
    keys = {
        "SIGNAL": ("signal_time", "regime_decision_time"),
        "NO_TRADE": ("signal_time", "regime_decision_time"),
        "REJECTED": ("signal_time", "regime_decision_time"),
        "ENTRY": ("entry_timestamp",),
        "OVERLAP_EXCLUDED": ("entry_timestamp",),
        "RESOLVED": ("exit_timestamp", "exit_time"),
        "CENSORED": ("exit_timestamp", "exit_time"),
    }.get(event_type, ())
    for source in sources:
        for key in keys:
            value = source.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return int(value)
    raise ValueError(f"SDE_LEDGER_EVENT_TIMESTAMP_INVALID:{event_type}")


def _verify_ledger(path: Path, expected_file_sha: str, expected: dict[str, str]) -> list[dict[str, Any]]:
    if _file_sha256(path) != expected_file_sha:
        raise ValueError("SDE_LEDGER_FILE_HASH_MISMATCH")
    rows: list[dict[str, Any]] = []
    market_rows: list[dict[str, Any]] = []
    previous = "0" * 64
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                raise ValueError(f"SDE_LEDGER_BLANK_LINE:{line_no}")
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("schema") != EVENT_SCHEMA:
                raise ValueError(f"SDE_LEDGER_EVENT_SCHEMA_INVALID:{line_no}")
            event_hash = row.get("event_sha256")
            material = {key: value for key, value in row.items() if key != "event_sha256"}
            if row.get("previous_event_sha256") != previous or _canonical_sha256(material) != event_hash:
                raise ValueError(f"SDE_LEDGER_CHAIN_INVALID:{line_no}")
            event_type = row.get("event_type")
            if event_type != "RUN_COMPLETED":
                if event_type not in ALLOWED_EVENT_TYPES:
                    raise ValueError(f"SDE_LEDGER_EVENT_TYPE_INVALID:{line_no}")
                for key, value in expected.items():
                    if row.get(key) != value:
                        raise ValueError(f"SDE_LEDGER_PROVENANCE_MISMATCH:{line_no}:{key}")
                if _event_regime(row) not in REGIME_MAP:
                    raise ValueError(f"SDE_LEDGER_REGIME_INVALID:{line_no}")
                market_rows.append(row)
            else:
                if any(row.get(key) is not False for key in (
                    "candidate_generation_authorized", "decision_authority",
                    "execution_enabled", "orders_placed", "paper_activation",
                    "risk_gate_bypass",
                )) or row.get("research_only") is not True:
                    raise ValueError(f"SDE_LEDGER_AUTHORITY_INVALID:{line_no}")
                if row.get("hypothesis_id") != expected["hypothesis_id"] or row.get("split") != expected["split"]:
                    raise ValueError(f"SDE_LEDGER_COMPLETION_IDENTITY_INVALID:{line_no}")
            if not isinstance(event_hash, str) or len(event_hash) != 64:
                raise ValueError(f"SDE_LEDGER_EVENT_HASH_INVALID:{line_no}")
            previous = event_hash
            rows.append(row)
    if not rows:
        raise ValueError("SDE_LEDGER_EMPTY")
    terminal = [index for index, row in enumerate(rows) if row.get("event_type") == "RUN_COMPLETED"]
    if len(terminal) != 1 or terminal[0] != len(rows) - 1:
        raise ValueError("SDE_LEDGER_COMPLETION_MARKER_INVALID")
    completion = rows[-1]
    if completion.get("run_status") != "COMPLETED" or completion.get("rows_2025_read") is not False:
        raise ValueError("SDE_LEDGER_COMPLETION_METADATA_INVALID")
    if not isinstance(completion.get("completed_at_utc"), str) or not completion["completed_at_utc"]:
        raise ValueError("SDE_LEDGER_COMPLETION_METADATA_INVALID")
    if completion.get("completed_market_event_count") != len(market_rows):
        raise ValueError("SDE_LEDGER_COMPLETION_METADATA_INVALID")
    if completion.get("completed_market_event_sha256") != market_rows[-1].get("event_sha256"):
        raise ValueError("SDE_LEDGER_COMPLETION_HASH_ANCHOR_INVALID")
    expected_counts = dict(Counter(row["event_type"] for row in market_rows))
    if completion.get("market_event_type_counts") != expected_counts:
        raise ValueError("SDE_LEDGER_COMPLETION_EVENT_COUNTS_INVALID")
    timestamps = [_event_order_timestamp(row) for row in market_rows]
    if any(right < left for left, right in zip(timestamps, timestamps[1:])):
        raise ValueError("SDE_LEDGER_CHRONOLOGY_INVALID")
    if completion.get("final_market_event_time") != timestamps[-1]:
        raise ValueError("SDE_LEDGER_COMPLETION_TIME_ANCHOR_INVALID")

    regime_order = [
        "BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"
    ]
    split_order = ["development_2021_2023", "exploratory_2024"]
    regime_rank = regime_order.index(expected["hypothesis_id"]) + 1
    split_rank = split_order.index(expected["split"]) + 1
    if (
        completion.get("regime_execution_order") != regime_order
        or completion.get("split_execution_order") != split_order
        or completion.get("regime_execution_rank") != regime_rank
        or completion.get("split_execution_rank") != split_rank
        or completion.get("global_run_sequence") != (regime_rank - 1) * len(split_order) + split_rank
    ):
        raise ValueError("SDE_LEDGER_COMPLETION_SEQUENCE_INVALID")
    return rows

def preview_sde_wave02_experiences(
    repository_root: str | Path,
    report_relative_path: str = "evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify all six frozen SDE journals and return non-eligible Blackbox memory references.

    This is a read-only preview. The caller must explicitly decide whether to append
    the returned FAMILY_RESEARCH events to Blackbox experience memory.
    """
    root = Path(repository_root).resolve(strict=True)
    report_path = _safe_repo_file(root, report_relative_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    _validate_report(report)
    events: list[dict[str, Any]] = []
    ledger_summaries: list[dict[str, Any]] = []
    splits = report.get("splits")
    if not isinstance(splits, dict) or set(splits) != {"development_2021_2023", "exploratory_2024"}:
        raise ValueError("SDE_REPORT_SPLITS_INVALID")
    for split_name in sorted(splits):
        hypotheses = splits[split_name]
        if not isinstance(hypotheses, dict) or not hypotheses:
            raise ValueError("SDE_REPORT_HYPOTHESES_MISSING")
        for hypothesis_id in sorted(hypotheses):
            item = hypotheses[hypothesis_id]
            ledger = item.get("ledger")
            if item.get("ledger_verified") is not True or not isinstance(ledger, dict):
                raise ValueError("SDE_LEDGER_NOT_VERIFIED")
            relative = ledger.get("path")
            path = _safe_repo_file(root, relative)
            file_sha = ledger.get("ledger_file_sha256")
            if not isinstance(file_sha, str) or len(file_sha) != 64:
                raise ValueError("SDE_LEDGER_FILE_HASH_INVALID")
            expected = {
                "hypothesis_id": hypothesis_id,
                "split": split_name,
                "data_manifest_sha256": report["data_manifest_sha256"],
                "evaluator_sha256": report["historical_evaluator_sha256"],
                "regime_policy_sha256": report["policy_sha256"],
                "preregistration_sha256": item.get("preregistration_sha256"),
            }
            if any(not isinstance(value, str) or not value for value in expected.values()):
                raise ValueError("SDE_LEDGER_EXPECTED_PROVENANCE_MISSING")
            rows = _verify_ledger(path, file_sha, expected)
            if len(rows) != ledger.get("events") or rows[-1]["event_sha256"] != ledger.get("final_event_sha256"):
                raise ValueError("SDE_LEDGER_SUMMARY_MISMATCH")
            completion = rows[-1]
            for row in rows[:-1]:
                event_type = row["event_type"]
                event = build_experience_event(
                    source_ref=relative,
                    source_sha256=file_sha,
                    source_event_id=row["event_sha256"],
                    experience_type="FAMILY_RESEARCH",
                    observed_at=_event_time(row),
                    venue="gateio",
                    market="spot",
                    symbol="BTC_USDT",
                    timeframe="4h",
                    regime=REGIME_MAP[_event_regime(row)],
                    family_id=hypothesis_id,
                    direction=_event_direction(row),
                    gate_decision="NO_TRADE" if event_type in ("NO_TRADE", "REJECTED") else None,
                    matured=False,
                    provenance_complete=False,
                    costs_verified=False,
                    net_r=None,
                    counterfactual=False,
                )
                event.update({
                    "research_origin": "SDE_WAVE_02",
                    "research_split": split_name,
                    "research_hypothesis_id": hypothesis_id,
                    "research_event_type": event_type,
                    "research_event_sha256": row["event_sha256"],
                    "research_preregistration_sha256": row["preregistration_sha256"],
                    "research_data_manifest_sha256": row["data_manifest_sha256"],
                    "research_evaluator_sha256": row["evaluator_sha256"],
                    "research_regime_policy_sha256": row["regime_policy_sha256"],
                    "research_eligible": False,
                    "training_eligible": False,
                    "eligibility_reason": "SDE_HISTORICAL_RESEARCH_NOT_PAPER_OR_OOS",
                })
                events.append(event)
            ledger_summaries.append({
                "path": relative, "sha256": file_sha, "events": len(rows),
                "market_events": len(rows) - 1,
                "global_run_sequence": completion["global_run_sequence"],
                "hypothesis_id": hypothesis_id, "split": split_name,
            })
    sequences = sorted(row["global_run_sequence"] for row in ledger_summaries)
    if sequences != [1, 2, 3, 4, 5, 6]:
        raise ValueError("SDE_GLOBAL_RUN_SEQUENCE_INVALID")
    summary = {
        "schema": "hes.sde_blackbox_experience_bridge_preview_v1",
        "source_report": report_relative_path,
        "source_report_sha256": _file_sha256(report_path),
        "ledger_count": len(ledger_summaries),
        "event_count": len(events),
        "market_event_count": sum(row["market_events"] for row in ledger_summaries),
        "completion_count": len(ledger_summaries),
        "training_eligible_count": sum(row.get("training_eligible") is True for row in events),
        "research_eligible_count": sum(row.get("research_eligible") is True for row in events),
        "ledger_summaries": ledger_summaries,
        "append_performed": False,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    return events, summary



def summarize_persisted_sde_research_memory(data_root: str | Path) -> dict[str, Any]:
    """Read the persisted SDE slice for observability only; never feed training/tournament.

    Canonical HES experience collection remains sourced from its seven allowlisted
    source journals. This separate view proves whether SDE research references are
    present in Blackbox's append-only memory without promoting them into that stream.
    """
    from .sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records

    root = Path(data_root).resolve()
    memory_path = root / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    if not memory_path.exists() and not has_sealed_segments(memory_path):
        rows: list[dict[str, Any]] = []
    else:
        rows = read_jsonl_records(memory_path)

    sde_rows = [row for row in rows if row.get("research_origin") == "SDE_WAVE_02"]
    split_counts: dict[str, int] = {}
    hypothesis_counts: dict[str, int] = {}
    for index, row in enumerate(sde_rows, 1):
        if row.get("schema") != "hes_blackbox_experience_event_v1":
            raise ValueError(f"SDE_MEMORY_SCHEMA_INVALID:{index}")
        if row.get("experience_type") != "FAMILY_RESEARCH":
            raise ValueError(f"SDE_MEMORY_EXPERIENCE_TYPE_INVALID:{index}")
        required_false = (
            "research_eligible", "training_eligible", "matured",
            "provenance_complete", "costs_verified", "counterfactual",
        )
        if any(row.get(key) is not False for key in required_false):
            raise ValueError(f"SDE_MEMORY_ELIGIBILITY_ESCALATION:{index}")
        if row.get("net_r") is not None or row.get("outcome_class") is not None:
            raise ValueError(f"SDE_MEMORY_OUTCOME_LABEL_FORBIDDEN:{index}")
        if row.get("research_split") not in ("development_2021_2023", "exploratory_2024"):
            raise ValueError(f"SDE_MEMORY_SPLIT_INVALID:{index}")
        hypothesis = row.get("research_hypothesis_id")
        if hypothesis not in ("BULL-VOLATILITY-01", "BEAR-VOLATILITY-01", "RANGE-VOLUME-PROFILE-01"):
            raise ValueError(f"SDE_MEMORY_HYPOTHESIS_INVALID:{index}")
        for key in (
            "research_event_sha256", "research_preregistration_sha256",
            "research_data_manifest_sha256", "research_evaluator_sha256",
            "research_regime_policy_sha256", "source_sha256",
        ):
            value = row.get(key)
            if not isinstance(value, str) or len(value) != 64 or any(
                char not in "0123456789abcdef" for char in value
            ):
                raise ValueError(f"SDE_MEMORY_PROVENANCE_INVALID:{index}:{key}")
        split_counts[row["research_split"]] = split_counts.get(row["research_split"], 0) + 1
        hypothesis_counts[hypothesis] = hypothesis_counts.get(hypothesis, 0) + 1

    return {
        "schema": "hes.sde_blackbox_persisted_memory_audit_v1",
        "status": "VERIFIED_RESEARCH_ONLY" if sde_rows else "NO_SDE_RESEARCH_EXPERIENCES",
        "events": len(sde_rows),
        "split_counts": split_counts,
        "hypothesis_counts": hypothesis_counts,
        "training_eligible": 0,
        "research_eligible": 0,
        "decision_authority": False,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
        "consumed_by_canonical_training_stream": False,
    }

def append_sde_wave02_experiences(
    repository_root: str | Path,
    memory_path: str | Path,
    *,
    confirm_research_only: bool = False,
    report_relative_path: str = "evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json",
) -> dict[str, Any]:
    """Explicitly append verified research references; never promotes their eligibility."""
    if confirm_research_only is not True:
        raise ValueError("EXPLICIT_RESEARCH_ONLY_CONFIRMATION_REQUIRED")
    root = Path(repository_root).resolve(strict=True)
    events, summary = preview_sde_wave02_experiences(
        root, report_relative_path=report_relative_path
    )
    target = Path(memory_path)
    if not target.is_absolute():
        target = root / target
    unresolved = target
    current = root
    try:
        relative_target = unresolved.relative_to(root) if unresolved.is_absolute() else unresolved
    except ValueError:
        raise ValueError("BLACKBOX_MEMORY_PATH_OUTSIDE_REPOSITORY") from None
    if relative_target.is_absolute() or ".." in relative_target.parts:
        raise ValueError("BLACKBOX_MEMORY_PATH_OUTSIDE_REPOSITORY")
    for part in relative_target.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("BLACKBOX_MEMORY_PATH_SYMLINK_FORBIDDEN")
    resolved_target = target.resolve(strict=False)
    try:
        resolved_target.relative_to(root)
    except ValueError:
        raise ValueError("BLACKBOX_MEMORY_PATH_OUTSIDE_REPOSITORY") from None
    source_paths = [root / report_relative_path] + [root / row["path"] for row in summary["ledger_summaries"]]
    if resolved_target in {path.resolve(strict=True) for path in source_paths}:
        raise ValueError("BLACKBOX_MEMORY_PATH_OVERLAPS_SDE_SOURCE")
    resolved_target.parent.mkdir(parents=True, exist_ok=True)
    storage_result = append_and_seal_experience_events(resolved_target, events)
    return {
        **summary,
        "append_performed": True,
        "append_result": storage_result["append"],
        "seal_result": storage_result["seal"],
        "memory_path": str(memory_path),
        "training_eligible_count": 0,
        "research_eligible_count": 0,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
