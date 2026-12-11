"""Read-only V2 projection for HES Blackbox Experience Memory.

V2 keeps Mother-trace provenance separate from paper-outcome provenance,
preserves raw family identity without unsafe alias merging, and never rewrites V1.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .blackbox_experience_memory_v1 import (
    canonical_sha256,
    collect_canonical_experiences,
)
from .sealed_jsonl_segments_v1 import has_sealed_segments, logical_sha256, read_jsonl_records

SCHEMA = "hes_blackbox_experience_memory_v2_projection_v1"
PROJECTION_VERSION = 2
SOURCE_LEDGER_NAMES = (
    "trade_journal_v2.jsonl",
    "neutral_decision_outcomes_v1.jsonl",
    "strategy_policy_v2_eval_outcomes.jsonl",
    "indicator_strategy_shadow_outcomes_v1.jsonl",
    "indicator_strategy_forward_paper_journal_v1.jsonl",
    "strategy_family_trend_breakout_results_v1.jsonl",
    "strategy_family_range_mean_reversion_results_v1.jsonl",
)
FAMILY_LEDGER_NAMES = {
    "strategy_family_trend_breakout_results_v1.jsonl",
    "strategy_family_range_mean_reversion_results_v1.jsonl",
}
OUTCOME_LEDGER = "strategy_policy_v2_eval_outcomes.jsonl"
OUTCOME_SOURCE_HASH_KEYS = {
    "acceptance_evaluator_source_sha256",
    "entry_context_source_sha256",
    "evaluator_source_sha256",
    "gate_pipeline_source_sha256",
    "learning_loop_source_sha256",
    "market_data_reader_source_sha256",
    "precision_engine_source_sha256",
    "precision_journal_source_sha256",
    "provenance_module_sha256",
    "strategy_source_sha256",
}
MOTHER_TRACE_HASH_KEYS = {
    "mother_audit_sha256",
    "mother_snapshot_sha256",
    "mother_trace_id",
}
NEWS_HASH_KEYS = {"news_brief_sha256", "news_snapshot_sha256"}
VALID_OUTCOMES = {"WIN", "LOSS", "FLAT"}
OUTCOME_ALIASES = {
    "win": "WIN", "wins": "WIN",
    "loss": "LOSS", "losses": "LOSS",
    "flat": "FLAT", "flats": "FLAT",
    "timeout": "TIMEOUT", "timeouts": "TIMEOUT",
}


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.lower())
    )


def _aware_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _finite_number(value: Any) -> bool:
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def normalize_family_identity(value: Any) -> str | None:
    """Normalize spelling only; never merge aliases or infer family from policy version."""
    if not isinstance(value, str) or not value.strip():
        return None
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_") or None


def _canonical_source_path(root: Path, filename: str) -> Path:
    """Resolve only allowlisted canonical ledgers; reject symlink path escapes."""
    if filename not in SOURCE_LEDGER_NAMES:
        raise ValueError(f"V2_SOURCE_LEDGER_NOT_ALLOWLISTED:{filename}")
    data_dir = root / "data"
    forward_dir = data_dir / "forward"
    if data_dir.is_symlink() or forward_dir.is_symlink():
        raise ValueError("V2_SOURCE_DIRECTORY_SYMLINK_FORBIDDEN")
    path = forward_dir / filename
    if path.is_symlink():
        raise ValueError(f"V2_SOURCE_FILE_SYMLINK_FORBIDDEN:{filename}")
    if path.resolve(strict=False).parent != forward_dir.resolve(strict=False):
        raise ValueError(f"V2_SOURCE_PATH_ESCAPE:{filename}")
    return path


def _source_rows(root: Path, filename: str) -> list[dict[str, Any]]:
    path = _canonical_source_path(root, filename)
    if not path.exists() and not has_sealed_segments(path):
        return []
    rows = read_jsonl_records(path)
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"SOURCE_ROW_NOT_OBJECT:{filename}")
    return rows


def _source_ledger_fingerprints(root: Path) -> dict[str, str | None]:
    """Capture logical hashes so a projection cannot mix moving ledger versions."""
    result: dict[str, str | None] = {}
    for filename in SOURCE_LEDGER_NAMES:
        path = root / "data" / "forward" / filename
        result[filename] = (
            logical_sha256(path)
            if path.exists() or has_sealed_segments(path)
            else None
        )
    return result


def _source_row_for_event(
    root: Path,
    event: dict[str, Any],
    cache: dict[str, dict[str, dict[str, Any]]],
) -> tuple[str, dict[str, Any]]:
    source_ref = str(event.get("source_ref") or "")
    relative = Path(source_ref)
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) != 3
        or relative.parts[:2] != ("data", "forward")
    ):
        raise ValueError("V2_SOURCE_REF_INVALID")
    filename = relative.name
    _canonical_source_path(root, filename)
    if filename not in cache:
        index: dict[str, dict[str, Any]] = {}
        for row in _source_rows(root, filename):
            digest = canonical_sha256(row)
            if filename == "neutral_decision_outcomes_v1.jsonl":
                keys = ("outcome_id",) if row.get("outcome_id") else ("decision_event_id",)
            elif filename == OUTCOME_LEDGER and not row.get("event_id"):
                keys = ("candidate_event_id",)
            else:
                keys = ("event_id",)
            for key in keys:
                value = row.get(key)
                if value is None or str(value) == "":
                    continue
                identity = str(value)
                prior = index.get(identity)
                if prior is not None and canonical_sha256(prior) != digest:
                    raise ValueError(f"SOURCE_EVENT_ID_COLLISION:{filename}:{identity}")
                index[identity] = row
        cache[filename] = index
    source_event_id = str(event.get("source_event_id") or "")
    row = cache[filename].get(source_event_id)
    if row is None:
        raise ValueError(f"V2_SOURCE_EVENT_NOT_FOUND:{filename}:{source_event_id}")
    actual = canonical_sha256(row)
    if actual != event.get("source_sha256"):
        raise ValueError(f"V2_SOURCE_PAYLOAD_HASH_MISMATCH:{filename}:{source_event_id}")
    return filename, row


def _mother_trace_provenance(row: dict[str, Any]) -> tuple[bool, list[str]]:
    hashes = row.get("source_hashes")
    hashes = hashes if isinstance(hashes, dict) else {}
    missing = sorted(key for key in MOTHER_TRACE_HASH_KEYS if not _is_sha256(hashes.get(key)))
    gate = row.get("gate_evidence")
    gate = gate if isinstance(gate, dict) else {}
    news = gate.get("news_context")
    if isinstance(news, dict) and news.get("status") == "READY":
        missing.extend(sorted(key for key in NEWS_HASH_KEYS if not _is_sha256(hashes.get(key))))
    return not missing, [f"MOTHER_TRACE_HASH_MISSING:{key}" for key in missing]


def _paper_outcome_provenance(filename: str, row: dict[str, Any]) -> tuple[bool, list[str]]:
    if filename != OUTCOME_LEDGER:
        return False, ["NOT_CANONICAL_STRATEGY_V2_OUTCOME_SOURCE"]
    blockers: list[str] = []
    hashes = row.get("source_hashes")
    hashes = hashes if isinstance(hashes, dict) else {}
    for key in sorted(OUTCOME_SOURCE_HASH_KEYS):
        if not _is_sha256(hashes.get(key)):
            blockers.append(f"OUTCOME_SOURCE_HASH_MISSING:{key}")
    if not _is_sha256(row.get("run_manifest_sha256")):
        blockers.append("RUN_MANIFEST_SHA256_MISSING")
    for key in ("run_id", "candidate_event_id", "code_release_id"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            blockers.append(f"OUTCOME_IDENTITY_MISSING:{key}")
    if not _aware_timestamp(row.get("resolved_at")):
        blockers.append("OUTCOME_RESOLVED_AT_NOT_TIMEZONE_AWARE")
    for key in ("entry", "stop_loss", "take_profit", "exit_price", "net_R"):
        if not _finite_number(row.get(key)):
            blockers.append(f"OUTCOME_NUMERIC_EVIDENCE_INVALID:{key}")
    if row.get("execution_enabled") is not False or row.get("orders_placed") is not False:
        blockers.append("PAPER_ONLY_EXECUTION_FLAGS_NOT_CLOSED")
    return not blockers, blockers


def _projection_event(v1_event: dict[str, Any], row: dict[str, Any], filename: str) -> dict[str, Any]:
    mother_ok, mother_blockers = _mother_trace_provenance(row)
    outcome_ok, outcome_blockers = _paper_outcome_provenance(filename, row)
    explicit_family = row.get("strategy_family_id") or row.get("family_id")
    family_id_raw = str(explicit_family).strip() if isinstance(explicit_family, str) and explicit_family.strip() else None
    family_normalized = normalize_family_identity(family_id_raw)
    if family_id_raw:
        family_identity_status = "EXPLICIT_FAMILY_ID"
    elif row.get("policy_version"):
        family_identity_status = "POLICY_VERSION_ONLY_NOT_FAMILY_ID"
    else:
        family_identity_status = "FAMILY_ID_MISSING"
    if filename in FAMILY_LEDGER_NAMES:
        family_attribution_status = "EXTERNAL_ATTRIBUTION_MANIFEST_GATE_REQUIRED"
    elif family_normalized:
        family_attribution_status = "NOT_A_FAMILY_JOURNAL_ROW"
    else:
        family_attribution_status = "NOT_ATTRIBUTABLE"

    outcome = str(v1_event.get("outcome_class") or "").upper()
    costs_verified = row.get("costs_verified") is True
    counterfactual = bool(v1_event.get("counterfactual"))
    blockers: list[str] = []
    if v1_event.get("experience_type") != "TRADE_OUTCOME":
        blockers.append("NOT_A_TRADE_OUTCOME")
    if counterfactual:
        blockers.append("COUNTERFACTUAL_NEVER_TRAINING_ELIGIBLE")
    if outcome not in VALID_OUTCOMES:
        blockers.append("OUTCOME_CLASS_NOT_RESOLVED_WIN_LOSS_FLAT")
    if not bool(v1_event.get("matured")):
        blockers.append("OUTCOME_NOT_MATURED")
    if not outcome_ok:
        blockers.extend(outcome_blockers)
    if not costs_verified:
        blockers.append("EXECUTION_COSTS_NOT_VERIFIED")
    if row.get("performance_eligible") is not True:
        blockers.append("SOURCE_PERFORMANCE_GATE_NOT_PASSED")
    if not family_normalized:
        blockers.append("EXPLICIT_FAMILY_ID_REQUIRED")
    if filename in FAMILY_LEDGER_NAMES:
        blockers.append("FAMILY_ATTRIBUTION_MANIFEST_NOT_CONSUMED_BY_V2")
    if not bool(v1_event.get("training_eligible")):
        blockers.append("V1_EVENT_LEVEL_ELIGIBILITY_NOT_PASSED")

    training_eligible = not blockers
    source_hashes = row.get("source_hashes")
    source_hashes = source_hashes if isinstance(source_hashes, dict) else {}
    identity = {
        "source_ref": v1_event["source_ref"],
        "source_event_id": v1_event["source_event_id"],
        "source_payload_sha256": v1_event["source_sha256"],
        "experience_type": v1_event["experience_type"],
        "projection_version": PROJECTION_VERSION,
    }
    return {
        "schema": SCHEMA,
        "projection_event_id": "HES-EXP-V2-" + canonical_sha256(identity)[:24],
        **identity,
        "observed_at": v1_event.get("observed_at"),
        "venue": v1_event.get("venue"),
        "market": v1_event.get("market"),
        "symbol": v1_event.get("symbol"),
        "timeframe": v1_event.get("timeframe"),
        "regime": v1_event.get("regime"),
        "family_id_raw": family_id_raw,
        "family_id_normalized": family_normalized,
        "family_identity_status": family_identity_status,
        "family_attribution_status": family_attribution_status,
        "direction": v1_event.get("direction"),
        "gate_decision": v1_event.get("gate_decision"),
        "outcome_class": outcome or None,
        "matured": bool(v1_event.get("matured")),
        "counterfactual": counterfactual,
        "mother_trace_provenance_complete": mother_ok,
        "mother_trace_provenance_blockers": mother_blockers,
        "paper_outcome_provenance_complete": outcome_ok,
        "paper_outcome_provenance_blockers": outcome_blockers,
        "costs_verified": costs_verified,
        "performance_eligible": row.get("performance_eligible") is True,
        "v1_provenance_complete": bool(v1_event.get("provenance_complete")),
        "v1_training_eligible": bool(v1_event.get("training_eligible")),
        "training_eligible": training_eligible,
        "eligibility_blockers": sorted(set(blockers)),
        "net_r": v1_event.get("net_r"),
        "source_hash_lineage": {
            "source_payload_sha256": v1_event.get("source_sha256"),
            "source_hashes": {str(k): v for k, v in sorted(source_hashes.items())},
            "run_manifest_sha256": row.get("run_manifest_sha256"),
        },
        "execution_enabled": row.get("execution_enabled"),
        "orders_placed": row.get("orders_placed"),
    }


def build_memory_v2_projection(data_root: str | Path) -> dict[str, Any]:
    """Build a deterministic, read-only projection; no ledger or policy is modified."""
    root = Path(data_root).resolve()
    source_hashes_before = _source_ledger_fingerprints(root)
    v1_events, source_counts = collect_canonical_experiences(root)
    cache: dict[str, dict[str, dict[str, Any]]] = {}
    events = []
    for event in v1_events:
        filename, row = _source_row_for_event(root, event, cache)
        events.append(_projection_event(event, row, filename))
    source_hashes_after = _source_ledger_fingerprints(root)
    changed_ledgers = sorted(
        name for name in SOURCE_LEDGER_NAMES
        if source_hashes_before.get(name) != source_hashes_after.get(name)
    )
    if changed_ledgers:
        raise ValueError("SOURCE_LEDGER_CHANGED_DURING_PROJECTION:" + ",".join(changed_ledgers))
    type_counts: dict[str, int] = {}
    family_counts: dict[str, int] = {}
    identity_counts: dict[str, int] = {}
    for event in events:
        kind = str(event["experience_type"])
        type_counts[kind] = type_counts.get(kind, 0) + 1
        identity = str(event["family_identity_status"])
        identity_counts[identity] = identity_counts.get(identity, 0) + 1
        family = event.get("family_id_normalized")
        if family:
            family_counts[family] = family_counts.get(family, 0) + 1
    summary = {
        "schema": "hes_blackbox_experience_memory_v2_projection_report_v1",
        "projection_version": PROJECTION_VERSION,
        "mode": "READ_ONLY_PROJECTION",
        "source_counts": source_counts,
        "source_ledger_sha256": source_hashes_after,
        "snapshot_consistency_status": "PASS_STABLE_SOURCE_LEDGER_HASHES",
        "event_count": len(events),
        "training_eligible_count": sum(bool(e["training_eligible"]) for e in events),
        "mother_trace_provenance_complete_count": sum(bool(e["mother_trace_provenance_complete"]) for e in events),
        "paper_outcome_provenance_complete_count": sum(bool(e["paper_outcome_provenance_complete"]) for e in events),
        "costs_verified_count": sum(bool(e["costs_verified"]) for e in events),
        "experience_type_counts": dict(sorted(type_counts.items())),
        "family_identity_status_counts": dict(sorted(identity_counts.items())),
        "family_counts": dict(sorted(family_counts.items())),
        "safety": {
            "source_ledgers_modified": False,
            "v1_history_rewritten": False,
            "memory_v2_appended": False,
            "training_performed": False,
            "policy_mutation_enabled": False,
            "execution_enabled": False,
            "orders_placed": False,
            "risk_gate_bypass": False,
        },
    }
    return {**summary, "events": events}


def write_projection(path: str | Path, projection: dict[str, Any]) -> dict[str, Any]:
    """Atomically write a private derived JSON report, never a canonical ledger."""
    target = Path(path)
    if target.suffix.lower() != ".json":
        raise ValueError("DERIVED_PROJECTION_OUTPUT_MUST_BE_JSON")
    if "data" in target.parts and "forward" in target.parts:
        raise ValueError("DERIVED_PROJECTION_CANNOT_WRITE_CANONICAL_DATA_DIRECTORY")
    if target.is_symlink():
        raise ValueError("DERIVED_PROJECTION_OUTPUT_SYMLINK_FORBIDDEN")
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(projection, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(target)
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "kind": "DERIVED_PROJECTION_REPORT_NOT_CANONICAL_MEMORY_LEDGER",
    }
