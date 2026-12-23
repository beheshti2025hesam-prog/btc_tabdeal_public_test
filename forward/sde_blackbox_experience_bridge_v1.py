"""Research-only adapter from frozen SDE Wave 02 journals into Blackbox experience memory.

The adapter produces FAMILY_RESEARCH references only. It never writes a ledger,
creates strategy candidates, assigns TRAIN/OOS, or grants performance eligibility.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .blackbox_experience_memory_v1 import append_experience_events, build_experience_event
from research.historical_hypothesis_replay_v1 import canonical_sha256, verify_event_chain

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


def _verify_ledger(path: Path, expected_file_sha: str, expected: dict[str, str]) -> list[dict[str, Any]]:
    if _file_sha256(path) != expected_file_sha:
        raise ValueError("SDE_LEDGER_FILE_HASH_MISMATCH")
    rows: list[dict[str, Any]] = []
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
            if row.get("event_type") not in ALLOWED_EVENT_TYPES:
                raise ValueError(f"SDE_LEDGER_EVENT_TYPE_INVALID:{line_no}")
            if any(row.get(key) is not False for key in (
                "candidate_generation_authorized", "decision_authority",
                "execution_enabled", "orders_placed", "paper_activation",
                "risk_gate_bypass",
            )) or row.get("research_only") is not True:
                raise ValueError(f"SDE_LEDGER_AUTHORITY_INVALID:{line_no}")
            for key, value in expected.items():
                if row.get(key) != value:
                    raise ValueError(f"SDE_LEDGER_PROVENANCE_MISMATCH:{line_no}:{key}")
            if _event_regime(row) not in REGIME_MAP:
                raise ValueError(f"SDE_LEDGER_REGIME_INVALID:{line_no}")
            if not isinstance(event_hash, str) or len(event_hash) != 64:
                raise ValueError(f"SDE_LEDGER_EVENT_HASH_INVALID:{line_no}")
            previous = event_hash
            rows.append(row)
    if not rows:
        raise ValueError("SDE_LEDGER_EMPTY")
    return rows


def preview_sde_wave02_experiences(
    repository_root: str | Path,
    report_relative_path: str = "evidence/sde_wave02_v2_final_20261221c/SDE_WAVE_02_RESULTS_2021_2024_V2.json",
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
            for row in rows:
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
                "hypothesis_id": hypothesis_id, "split": split_name,
            })
    summary = {
        "schema": "hes.sde_blackbox_experience_bridge_preview_v1",
        "source_report": report_relative_path,
        "source_report_sha256": _file_sha256(report_path),
        "ledger_count": len(ledger_summaries),
        "event_count": len(events),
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
    shared_rows = [row for row in rows if row.get("research_origin") == "SDE_SHARED_REPLAY"]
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

    shared_run_ids: set[str] = set()
    for index, row in enumerate(shared_rows, 1):
        if row.get("schema") != "hes_blackbox_experience_event_v1" or row.get("experience_type") != "FAMILY_RESEARCH":
            raise ValueError(f"SDE_SHARED_MEMORY_SCHEMA_INVALID:{index}")
        required_false = (
            "research_eligible", "training_eligible", "matured",
            "provenance_complete", "costs_verified", "counterfactual",
            "candidate_generation_authorized", "decision_authority",
            "mother_decision_authority", "confirmation_approved", "risk_approved",
            "risk_gate_bypass", "execution_enabled", "orders_placed", "paper_activation",
        )
        if any(row.get(key) is not False for key in required_false) or row.get("research_only") is not True:
            raise ValueError(f"SDE_SHARED_MEMORY_AUTHORITY_OR_ELIGIBILITY_ESCALATION:{index}")
        if row.get("net_r") is not None or row.get("outcome_class") is not None:
            raise ValueError(f"SDE_SHARED_MEMORY_OUTCOME_LABEL_FORBIDDEN:{index}")
        if row.get("research_origin") != "SDE_SHARED_REPLAY":
            raise ValueError(f"SDE_SHARED_MEMORY_ORIGIN_INVALID:{index}")
        if row.get("research_adapter_id") not in REPLAY_ADAPTERS:
            raise ValueError(f"SDE_SHARED_MEMORY_ADAPTER_INVALID:{index}")
        if row.get("research_split") not in ("DEVELOPMENT", "EXPLORATORY"):
            raise ValueError(f"SDE_SHARED_MEMORY_SPLIT_INVALID:{index}")
        if not isinstance(row.get("research_split_id"), str) or not row["research_split_id"]:
            raise ValueError(f"SDE_SHARED_MEMORY_SPLIT_ID_INVALID:{index}")
        if row.get("research_event_type") not in (
            "WINDOW_EVALUATED", "NO_TRADE", "REJECTED", "CANDIDATE",
            "ENTRY", "RESOLVED", "CENSORED", "DATA_EXCLUDED",
        ):
            raise ValueError(f"SDE_SHARED_MEMORY_EVENT_TYPE_INVALID:{index}")
        identity = row.get("research_dataset_identity")
        if (
            not isinstance(identity, dict)
            or identity.get("venue") != "gateio"
            or identity.get("market") != "SPOT"
            or identity.get("symbol") != "BTC_USDT"
            or identity.get("timeframe") not in REPLAY_TIMEFRAMES
            or identity.get("timeframe_seconds") != REPLAY_TIMEFRAMES.get(identity.get("timeframe"))
        ):
            raise ValueError(f"SDE_SHARED_MEMORY_DATASET_IDENTITY_INVALID:{index}")
        if row.get("research_adapter_id") == "sde_wave02_v2" and identity.get("timeframe") != "4h":
            raise ValueError(f"SDE_SHARED_MEMORY_WAVE02_TIMEFRAME_INVALID:{index}")
        for key in (
            "research_event_sha256", "research_data_manifest_sha256",
            "research_report_sha256", "research_hypothesis_sha256", "source_sha256",
        ):
            value = row.get(key)
            if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError(f"SDE_SHARED_MEMORY_PROVENANCE_INVALID:{index}:{key}")
        if (
            not isinstance(row.get("research_run_id"), str) or not row["research_run_id"]
            or not isinstance(row.get("research_hypothesis_id"), str) or not row["research_hypothesis_id"]
            or not isinstance(row.get("source_ref"), str) or not row["source_ref"]
        ):
            raise ValueError(f"SDE_SHARED_MEMORY_IDENTITY_INVALID:{index}")
        if row.get("gate_decision") is not None and row.get("gate_decision") != "NO_TRADE":
            raise ValueError(f"SDE_SHARED_MEMORY_GATE_DECISION_INVALID:{index}")
        shared_run_ids.add(row["research_run_id"])


    return {
        "schema": "hes.sde_blackbox_persisted_memory_audit_v1",
        "status": "VERIFIED_RESEARCH_ONLY",
        "events": len(sde_rows) + len(shared_rows),
        "wave02_events": len(sde_rows),
        "shared_replay_events": len(shared_rows),
        "shared_replay_runs": len(shared_run_ids),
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
    report_relative_path: str = "evidence/sde_wave02_v2_final_20261221c/SDE_WAVE_02_RESULTS_2021_2024_V2.json",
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
    append_result = append_experience_events(resolved_target, events)
    return {
        **summary,
        "append_performed": True,
        "append_result": append_result,
        "memory_path": str(memory_path),
        "training_eligible_count": 0,
        "research_eligible_count": 0,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


REPLAY_REGIME_MAP = {
    "BULL": "BULLISH", "BULLISH": "BULLISH",
    "BEAR": "BEARISH", "BEARISH": "BEARISH",
    "RANGE": "RANGE",
}

REPLAY_ADAPTERS = frozenset({"sde_wave02_v2", "blackbox_range_v2"})
REPLAY_TIMEFRAMES = {"15m": 900, "1h": 3600, "4h": 14_400}
REPLAY_START_2021 = 1_609_459_200
REPLAY_END_2025 = 1_735_689_600
REPLAY_AUTHORITY_FALSE = (
    "candidate_generation_authorized", "decision_authority",
    "mother_decision_authority", "confirmation_approved", "risk_approved",
    "risk_gate_bypass", "training_eligible", "execution_enabled",
    "orders_placed", "paper_activation",
)


def preview_sde_replay_experiences(
    repository_root: str | Path,
    report_relative_path: str,
    ledger_relative_path: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify one immutable SDE replay and build compact Blackbox references only."""
    root = Path(repository_root).resolve(strict=True)
    report_path = _safe_repo_file(root, report_relative_path)
    ledger_path = _safe_repo_file(root, ledger_relative_path)
    report_raw = report_path.read_bytes()
    ledger_raw = ledger_path.read_bytes()
    report = json.loads(report_raw)
    if not isinstance(report, dict) or report.get("evidence_class") != "HISTORICAL_RESEARCH_SIMULATION":
        raise ValueError("SDE_REPLAY_REPORT_NOT_RESEARCH_SIMULATION")
    adapter_id = report.get("adapter_id")
    if adapter_id not in REPLAY_ADAPTERS:
        raise ValueError("SDE_REPLAY_ADAPTER_NOT_ALLOWLISTED")
    if report.get("costs_verified") is not False or report.get("performance_eligible") is not False:
        raise ValueError("SDE_REPLAY_PERFORMANCE_AUTHORITY_INVALID")
    if report.get("rows_2025_read", False) is not False:
        raise ValueError("SDE_REPLAY_2025_BOUNDARY_INVALID")
    if any(report.get(key) is not value for key, value in {
        "research_only": True, **{key: False for key in REPLAY_AUTHORITY_FALSE},
    }.items()):
        raise ValueError("SDE_REPLAY_AUTHORITY_FLAGS_INVALID")

    identity = report.get("dataset_identity")
    if not isinstance(identity, dict):
        raise ValueError("SDE_REPLAY_DATASET_IDENTITY_MISSING")
    timeframe = identity.get("timeframe")
    timeframe_seconds = REPLAY_TIMEFRAMES.get(timeframe)
    if (
        identity.get("venue") not in ("gateio", "gateio_public_spot")
        or str(identity.get("market", "")).upper() != "SPOT"
        or identity.get("symbol") != "BTC_USDT"
        or timeframe_seconds is None
        or identity.get("timeframe_seconds") != timeframe_seconds
        or (adapter_id == "sde_wave02_v2" and timeframe != "4h")
    ):
        raise ValueError("SDE_REPLAY_DATASET_IDENTITY_INVALID")
    manifest_sha = report.get("dataset_manifest_sha256")
    hypothesis_sha = report.get("hypothesis_sha256")
    for key, value in (("dataset_manifest_sha256", manifest_sha), ("hypothesis_sha256", hypothesis_sha)):
        if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError(f"SDE_REPLAY_PROVENANCE_HASH_INVALID:{key}")
    if not report.get("run_id") or not report.get("hypothesis_id"):
        raise ValueError("SDE_REPLAY_RUN_IDENTITY_MISSING")
    digest = report.get("report_sha256")
    body = {key: value for key, value in report.items() if key != "report_sha256"}
    if digest != canonical_sha256(body):
        raise ValueError("SDE_REPLAY_REPORT_HASH_MISMATCH")
    splits = report.get("splits")
    if not isinstance(splits, list) or not splits:
        raise ValueError("SDE_REPLAY_SPLITS_INVALID")
    split_by_id: dict[str, dict[str, Any]] = {}
    for split in splits:
        if not isinstance(split, dict):
            raise ValueError("SDE_REPLAY_SPLIT_INVALID")
        split_id = split.get("split_id")
        start_time = split.get("start_open_time")
        end_time = split.get("end_open_time_exclusive")
        if (
            not isinstance(split_id, str) or not split_id or split_id in split_by_id
            or split.get("role") not in ("DEVELOPMENT", "EXPLORATORY")
            or isinstance(start_time, bool) or not isinstance(start_time, int)
            or isinstance(end_time, bool) or not isinstance(end_time, int)
            or start_time < REPLAY_START_2021 or end_time > REPLAY_END_2025
            or start_time >= end_time
        ):
            raise ValueError("SDE_REPLAY_SPLIT_OUTSIDE_AUTHORIZED_2021_2024")
        split_by_id[split_id] = split

    run_material_keys = (
        "schema", "hypothesis_sha256", "dataset_manifest_sha256", "dataset_identity",
        "splits", "adapter_id", "split_exit_close_policy", "evaluation_selection_policy",
    )
    if any(key not in report for key in run_material_keys):
        raise ValueError("SDE_REPLAY_RUN_MATERIAL_INCOMPLETE")
    run_material = {key: report[key] for key in run_material_keys}
    expected_run_id = "HES-REPLAY-" + canonical_sha256(run_material)[:24]
    if report.get("run_id") != expected_run_id:
        raise ValueError("SDE_REPLAY_RUN_ID_DATASET_BINDING_MISMATCH")

    events = [json.loads(line) for line in ledger_raw.decode("utf-8").splitlines() if line.strip()]
    count, chain_sha = verify_event_chain(events)
    if count != report.get("event_count") or chain_sha != report.get("events_sha256"):
        raise ValueError("SDE_REPLAY_LEDGER_REPORT_MISMATCH")
    if any(event.get("run_id") != report.get("run_id") for event in events):
        raise ValueError("SDE_REPLAY_LEDGER_RUN_ID_MISMATCH")

    source_sha = hashlib.sha256(ledger_raw).hexdigest()
    source_ref = ledger_path.relative_to(root).as_posix()
    normalized_identity = {
        "venue": "gateio", "market": "SPOT", "symbol": identity["symbol"],
        "timeframe": timeframe, "timeframe_seconds": timeframe_seconds,
    }
    experiences = []
    counts: dict[str, int] = {}
    for event in events:
        event_type = event.get("event_type")
        split_id = event.get("split_id")
        split = split_by_id.get(split_id)
        if split is None:
            raise ValueError("SDE_REPLAY_EVENT_SPLIT_NOT_AUTHORIZED")
        stamp = event.get("event_time")
        if (
            isinstance(stamp, bool) or not isinstance(stamp, int)
            or stamp < REPLAY_START_2021 or stamp >= REPLAY_END_2025
            or stamp < split["start_open_time"] or stamp >= split["end_open_time_exclusive"]
        ):
            raise ValueError("SDE_REPLAY_EVENT_TIME_OUTSIDE_AUTHORIZED_2021_2024")
        regime = REPLAY_REGIME_MAP.get(event.get("market_regime"), "NO_TRADE")
        gate_decision = "NO_TRADE" if event_type in ("NO_TRADE", "REJECTED", "DATA_EXCLUDED") else None
        item = build_experience_event(
            source_ref=source_ref,
            source_sha256=source_sha,
            source_event_id=event["event_id"],
            experience_type="FAMILY_RESEARCH",
            observed_at=datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
            venue=normalized_identity["venue"],
            market=normalized_identity["market"],
            symbol=normalized_identity["symbol"],
            timeframe=normalized_identity["timeframe"],
            regime=regime,
            family_id=report["hypothesis_id"],
            direction=event.get("direction") if event.get("direction") in ("LONG", "SHORT") else None,
            gate_decision=gate_decision,
            outcome_class=None,
            matured=False,
            provenance_complete=False,
            costs_verified=False,
            net_r=None,
            counterfactual=False,
        )
        item.update({
            "research_origin": "SDE_SHARED_REPLAY",
            "research_adapter_id": adapter_id,
            "research_dataset_identity": normalized_identity,
            "research_run_id": report["run_id"],
            "research_hypothesis_id": report["hypothesis_id"],
            "research_hypothesis_sha256": hypothesis_sha,
            "research_split": split["role"],
            "research_split_id": split_id,
            "research_event_type": event_type,
            "research_event_sha256": event["event_sha256"],
            "research_data_manifest_sha256": manifest_sha,
            "research_report_sha256": digest,
            "research_eligible": False,
            "training_eligible": False,
            "matured": False,
            "provenance_complete": False,
            "costs_verified": False,
            "net_r": None,
            "candidate_generation_authorized": False,
            "decision_authority": False,
            "mother_decision_authority": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "risk_gate_bypass": False,
            "execution_enabled": False,
            "orders_placed": False,
            "paper_activation": False,
            "research_only": True,
            "eligibility_reason": "SDE_HISTORICAL_RESEARCH_NOT_PAPER_OR_OOS",
        })
        experiences.append(item)
        counts[event_type] = counts.get(event_type, 0) + 1
    return experiences, {
        "schema": "hes.sde_blackbox_replay_preview_v1",
        "status": "VERIFIED_RESEARCH_ONLY",
        "run_id": report["run_id"],
        "hypothesis_id": report["hypothesis_id"],
        "adapter_id": adapter_id,
        "dataset_identity": normalized_identity,
        "hypothesis_sha256": hypothesis_sha,
        "report_sha256": digest,
        "ledger_sha256": source_sha,
        "event_count": count,
        "event_type_counts": dict(sorted(counts.items())),
        "experience_count": len(experiences),
        "training_eligible_count": 0,
        "research_eligible_count": 0,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def append_sde_replay_experiences(
    repository_root: str | Path,
    report_relative_path: str,
    ledger_relative_path: str,
    memory_relative_path: str,
    *,
    confirm_research_only: bool = False,
) -> dict[str, Any]:
    """Explicit, idempotent Blackbox memory write; only FAMILY_RESEARCH references."""
    if confirm_research_only is not True:
        raise ValueError("EXPLICIT_RESEARCH_ONLY_CONFIRMATION_REQUIRED")
    root = Path(repository_root).resolve(strict=True)
    experiences, summary = preview_sde_replay_experiences(
        root, report_relative_path, ledger_relative_path
    )
    target = Path(memory_relative_path)
    if target.is_absolute() or not memory_relative_path or ".." in target.parts:
        raise ValueError("BLACKBOX_MEMORY_PATH_UNSAFE")
    current = root
    for part in target.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("BLACKBOX_MEMORY_PATH_SYMLINK_FORBIDDEN")
    resolved = (root / target).resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError("BLACKBOX_MEMORY_PATH_OUTSIDE_REPOSITORY") from None
    if resolved in { (root / value).resolve(strict=True) for value in (report_relative_path, ledger_relative_path) }:
        raise ValueError("BLACKBOX_MEMORY_PATH_OVERLAPS_SDE_SOURCE")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    appended = append_experience_events(resolved, experiences)
    return {
        **summary,
        "append_performed": True,
        "append_result": appended,
        "memory_path": memory_relative_path,
        "training_eligible_count": 0,
        "research_eligible_count": 0,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
