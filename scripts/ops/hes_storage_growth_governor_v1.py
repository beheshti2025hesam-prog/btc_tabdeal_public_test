#!/usr/bin/env python3
"""Fail-closed HES storage growth governor and safe-action planner.

This module plans capacity admission and ranks reversible storage improvements.
It never deletes, moves, truncates, compresses, prunes, uploads, or changes services.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
from typing import Any
import math

SCHEMA = "hes_storage_growth_governor_v1"
DEFAULT_TARGET_GB = 40
DEFAULT_RESERVE_GB = 10
DEFAULT_EXPECTED_RUN_GROWTH_BYTES = 500_000_000
CACHE_ROOT = "/tmp"


def _nonnegative_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer byte count")
    result = int(value)
    if result < 0:
        raise ValueError(f"{name} must be non-negative")
    return result


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def growth_forecast(history: list[dict[str, Any]] | None, *, now: datetime,
                    horizon_hours: int = 24) -> dict[str, Any]:
    """Robust median pairwise growth slope; insufficient or invalid history stays unknown."""
    if horizon_hours <= 0:
        raise ValueError("horizon_hours must be positive")
    rows: list[tuple[datetime, int]] = []
    for row in history or []:
        try:
            stamp = _parse_time(str(row["timestamp"]))
            used = _nonnegative_int(row["used_bytes"], "used_bytes")
        except (KeyError, TypeError, ValueError):
            return {"status": "INVALID_HISTORY", "growth_bytes_per_hour": None,
                    "projected_growth_bytes": None, "samples": len(history or [])}
        if stamp > now.astimezone(stamp.tzinfo):
            return {"status": "FUTURE_HISTORY", "growth_bytes_per_hour": None,
                    "projected_growth_bytes": None, "samples": len(history or [])}
        rows.append((stamp, used))
    rows.sort(key=lambda x: x[0])
    if len(rows) < 2:
        return {"status": "INSUFFICIENT_HISTORY", "growth_bytes_per_hour": None,
                "projected_growth_bytes": None, "samples": len(rows)}
    slopes: list[float] = []
    for index, (stamp, used) in enumerate(rows):
        for later_stamp, later_used in rows[index + 1:]:
            seconds = (later_stamp - stamp).total_seconds()
            if seconds > 0:
                slopes.append((later_used - used) / seconds * 3600)
    if not slopes:
        return {"status": "INSUFFICIENT_HISTORY", "growth_bytes_per_hour": None,
                "projected_growth_bytes": None, "samples": len(rows)}
    rate = max(0.0, median(slopes))
    return {"status": "PASS", "growth_bytes_per_hour": round(rate, 2),
            "projected_growth_bytes": math.ceil(rate * horizon_hours),
            "samples": len(rows), "method": "median_all_pairwise_slopes",
            "horizon_hours": horizon_hours}


def _safe_cache_candidate(item: dict[str, Any]) -> tuple[bool, str]:
    path = str(item.get("path") or "")
    evidence = item.get("cleanup_evidence")
    if item.get("classification") != "REVIEW_REGENERABLE_CACHE":
        return False, "not_allowlisted_regenerable_cache"
    if not isinstance(evidence, dict):
        return False, "cleanup_evidence_missing"
    # Exact direct-child allowlist: only /tmp/pip-* directories.
    if not path.startswith(CACHE_ROOT + "/pip-") or "/" in path[len(CACHE_ROOT) + 1:]:
        return False, "path_outside_exact_pip_cache_allowlist"
    required_true = ("is_directory", "not_symlink", "older_than_24h",
                     "same_filesystem", "no_open_handles", "no_active_build_process",
                     "no_process_reference", "no_unit_or_schedule_reference",
                     "rechecked_immediately_before_action")
    if any(evidence.get(key) is not True for key in required_true):
        return False, "one_or_more_live_safety_checks_missing"
    try:
        size = _nonnegative_int(item.get("unique_allocated_bytes", 0), "unique_allocated_bytes")
    except (TypeError, ValueError):
        return False, "invalid_physical_size"
    if size == 0:
        return False, "zero_or_unknown_physical_size"
    return True, "all_existing_cache_policy_checks_passed"


def _compression_candidate(item: dict[str, Any]) -> tuple[bool, str, int]:
    if item.get("classification") != "REVIEW_TEXT_COMPRESSIBLE":
        return False, "not_text_compression_candidate", 0
    if item.get("kind") != "file":
        return False, "compression_candidate_is_not_a_regular_file", 0
    evidence = item.get("compression_evidence")
    if not isinstance(evidence, dict):
        return False, "compression_evidence_missing", 0
    required_true = ("reader_compatibility", "roundtrip_verified", "checksum_verified",
                     "no_open_handles", "no_active_consumers", "atomic_write_supported",
                     "rollback_ready", "manifest_ready")
    if any(evidence.get(key) is not True for key in required_true):
        return False, "reader_or_integrity_or_rollback_gate_missing", 0
    try:
        source = _nonnegative_int(item.get("unique_allocated_bytes", 0), "unique_allocated_bytes")
        compressed = _nonnegative_int(evidence["compressed_bytes"], "compressed_bytes")
    except (KeyError, TypeError, ValueError):
        return False, "invalid_compression_measurement", 0
    if source <= 0 or compressed <= 0 or compressed >= source:
        return False, "compression_gain_not_proven", 0
    return True, "all_compression_migration_gates_passed_canary_only", source - compressed


def plan_safe_actions(items: list[dict[str, Any]] | None) -> dict[str, Any]:
    cache, compression, protected = [], [], 0
    for item in items or []:
        if not isinstance(item, dict):
            protected += 1
            continue
        cache_ok, cache_reason = _safe_cache_candidate(item)
        if cache_ok:
            cache.append({"path": item["path"], "bytes": int(item["unique_allocated_bytes"]),
                          "recommendation": "EXISTING_CACHE_MAINTENANCE_ELIGIBLE",
                          "execution": "NOT_EXECUTED", "reason": cache_reason})
            continue
        compression_ok, compression_reason, saving = _compression_candidate(item)
        if compression_ok:
            compression.append({"path": item.get("path"), "estimated_saving_bytes": saving,
                                "recommendation": "HUMAN_REVIEWED_CANARY_ONLY",
                                "execution": "NOT_EXECUTED", "reason": compression_reason})
        elif str(item.get("classification", "")).startswith("KEEP_") or not item.get("classification"):
            protected += 1
    return {
        "cache_candidates": cache,
        "compression_candidates": compression,
        "protected_or_unknown_items": protected,
        "automatic_delete_authorized": False,
        "automatic_compression_authorized": False,
        "note": "The governor only plans. The existing bounded cache maintainer remains the sole cache executor."
    }


def build_plan(*, disk: dict[str, Any], inventory: dict[str, Any],
               items: list[dict[str, Any]] | None = None,
               history: list[dict[str, Any]] | None = None,
               expected_run_growth_bytes: int = DEFAULT_EXPECTED_RUN_GROWTH_BYTES,
               target_gb: int = DEFAULT_TARGET_GB,
               reserve_gb: int = DEFAULT_RESERVE_GB,
               recovery: dict[str, Any] | None = None,
               backup: dict[str, Any] | None = None,
               human_resize_approval: bool = False,
               now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    total = _nonnegative_int(disk.get("total_bytes"), "total_bytes")
    used = _nonnegative_int(disk.get("used_bytes"), "used_bytes")
    free = _nonnegative_int(disk.get("free_bytes"), "free_bytes")
    expected = _nonnegative_int(expected_run_growth_bytes, "expected_run_growth_bytes")
    if total <= 0 or used + free > total:
        raise ValueError("disk accounting is inconsistent")
    if target_gb <= 0 or reserve_gb <= 0:
        raise ValueError("target and reserve must be positive")
    target = target_gb * 1_000_000_000
    reserve = reserve_gb * 1_000_000_000
    scan_errors = int(inventory.get("scan_errors", -1))
    unclassified = _nonnegative_int(inventory.get("unclassified_temp_bytes", 0), "unclassified_temp_bytes")
    scope_complete = inventory.get("scope_complete") is True and scan_errors == 0 and unclassified == 0
    forecast = growth_forecast(history, now=now)
    forecast_bytes = forecast.get("projected_growth_bytes") or 0
    projected_peak = used + expected + forecast_bytes
    required_headroom = reserve + expected + forecast_bytes
    if not scope_complete:
        admission, admission_reason = "BLOCK", "inventory_scope_incomplete_or_scan_errors"
    elif free < required_headroom:
        admission, admission_reason = "BLOCK", "run_would_consume_required_restore_reserve"
    elif forecast["status"] != "PASS":
        admission, admission_reason = "THROTTLE", "growth_forecast_unavailable_limit_parallelism"
    elif free < required_headroom + max(expected, 1_000_000_000):
        admission, admission_reason = "THROTTLE", "low_headroom_limit_run_scratch_and_parallelism"
    else:
        admission, admission_reason = "ALLOW_WITH_CAP", "reserve_preserved_under_current_measurement"

    recovery = recovery or {}
    backup = backup or {}
    replacement_restore = recovery.get("replacement_host_restore") == "PASS"
    key_escrow = recovery.get("independent_key_escrow") == "PASS"
    remote_verified = backup.get("remote_readback_hash_manifest_restore") == "PASS"
    offsite_ready = replacement_restore and key_escrow and remote_verified
    shrink_ready = (used < target and scope_complete and offsite_ready
                    and human_resize_approval is True)
    resize_blockers = []
    if used >= target:
        resize_blockers.append("root_filesystem_used_bytes_not_below_target")
    if not scope_complete:
        resize_blockers.append("physical_inventory_scope_incomplete")
    if not replacement_restore:
        resize_blockers.append("replacement_host_restore_not_proven")
    if not key_escrow:
        resize_blockers.append("independent_key_escrow_not_verified")
    if not remote_verified:
        resize_blockers.append("offsite_readback_hash_manifest_restore_not_verified")
    if human_resize_approval is not True:
        resize_blockers.append("explicit_human_resize_approval_missing")

    actions = plan_safe_actions(items)
    recommendations = []
    if used >= target:
        recommendations.append("Prioritize locality-aware recovery capacity and verified archive migration; do not prune same-host Restic.")
    if actions["compression_candidates"]:
        recommendations.append("Run isolated canaries for fully reader-compatible text journals; retain originals until rollback verification.")
    if actions["cache_candidates"]:
        recommendations.append("Use only the existing bounded pip-cache maintenance path after its live rechecks.")
    if not offsite_ready:
        recommendations.append("Resolve independent replacement-host restore, key escrow, and remote readback before backup retirement.")
    if forecast["status"] != "PASS":
        recommendations.append("Collect at least two timestamped disk measurements before enabling growth-based scheduling.")

    return {
        "schema": SCHEMA, "generated_at": now.isoformat(),
        "mode": "READ_ONLY_GROWTH_AND_ADMISSION_PLAN",
        "disk": {"total_bytes": total, "used_bytes": used, "free_bytes": free,
                 "target_bytes": target, "reserve_bytes": reserve,
                 "target_gap_bytes": max(0, used - target),
                 "projected_peak_bytes": projected_peak},
        "forecast": forecast,
        "admission": {"decision": admission, "reason": admission_reason,
                      "expected_run_growth_bytes": expected,
                      "minimum_free_bytes_required": required_headroom,
                      "forecast_growth_bytes_in_reserve": forecast_bytes,
                      "parallel_heavy_runs": 0 if admission == "BLOCK" else 1 if admission == "THROTTLE" else 2},
        "resize_gate": {"status": "READY_FOR_HUMAN_REVIEW" if shrink_ready else "BLOCKED",
                        "ready": shrink_ready, "blockers": resize_blockers,
                        "offsite_recovery_ready": offsite_ready},
        "safe_actions": actions,
        "recommendations": recommendations,
        "policy": {"delete_authorized": False, "move_authorized": False,
                   "compression_authorized": False, "restic_prune_authorized": False,
                   "backup_retention_change_authorized": False,
                   "service_or_timer_change_authorized": False,
                   "filesystem_resize_authorized": False,
                   "same_host_backup_counts_as_offsite": False,
                   "human_approval_required_for_destructive_actions": True},
        "invariants": [
            "Unknown, protected, active, dirty, registered, evidence, journal and backup objects remain KEEP.",
            "Same-VPS Restic is a local recovery copy and never counts as offsite or reclaimed capacity.",
            "Compression candidates require compatible readers, hash/roundtrip, atomic replacement and rollback evidence.",
            "The governor never performs mutations; existing bounded cache maintenance remains separately gated.",
            "An under-40GB resize requires complete inventory, independent restore, key escrow, remote verification and human approval."
        ]
    }
