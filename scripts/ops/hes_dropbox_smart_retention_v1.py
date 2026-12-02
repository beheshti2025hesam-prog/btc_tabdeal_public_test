#!/usr/bin/env python3
"""HES Dropbox bounded-backup inventory and verified-retention manager.

Default mode is read-only. Pruning is fail-closed and requires a separately
produced restore-verification marker whose archive SHA matches the live
Dropbox recovery-core object. Unknown objects are always retained.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hes_dropbox_retained_footprint_gate_v1 import evaluate_retained_footprint

MAX_TOTAL_BYTES = 400_000_000  # decimal MB; hard ceiling for all HES Dropbox folders
GLOBAL_HES_ROOTS = ("HES Trade Agent Backups", "HES Trade Agent Backup Staging")
REVISION_MANIFEST = Path("/var/lib/hes-backup-archive/dropbox-revision-inventory.partial.json")
MAX_ARCHIVE_BYTES = 360_000_000
TARGET_CORE_BYTES = 360_000_000  # preserve headroom under the 400 MB folder cap
REMOTE_ROOT = "hesdropbox:HES Trade Agent Backups"
CORE_NAME = "hes-recovery-core-latest.tar.zst.gpg"
CORE_REMOTE = f"{REMOTE_ROOT}/{CORE_NAME}"
CONFIRM_TOKEN = "DELETE_REDUNDANT_HES_DROPBOX_BACKUPS"
KEEP_EXACT = {
    CORE_NAME,
    CORE_NAME + ".sha256",
    CORE_NAME + ".manifest.json",
    CORE_NAME + ".manifest.txt",
    CORE_NAME + ".runbook.md",
    "hes-offsite-decompress.py",
    "hes-offsite-decompress.py.sha256",
}


def classify_remote_path(path: str) -> tuple[str, str]:
    """Return KEEP / PRUNE_AFTER_VERIFIED_CORE / KEEP_UNKNOWN and rationale."""
    if path in KEEP_EXACT:
        return "KEEP", "canonical recovery core or required integrity/restore sidecar"
    if path.startswith(CORE_NAME + "."):
        return "KEEP", "canonical recovery-core sidecar"
    if path.startswith("restic-production-v1/"):
        return "PRUNE_AFTER_VERIFIED_CORE", "oversized Restic mirror; full local Restic remains on the VPS"
    prefixes = (
        "hes-restic-critical-overlay-",
        "hes-recovery-capsule-",
        "hes-blackbox-",
        "hes-strategy-family-research-",
        "hes-paper-reset-",
        "hes-backup-retention-fix-",
        "hes-offsite-core-",
        "hes-offsite-latest.",
        "hes-offsite-latest.tar.",
    )
    if path.startswith(prefixes):
        return "PRUNE_AFTER_VERIFIED_CORE", "superseded or separately retained recovery/research artifact"
    return "KEEP_UNKNOWN", "unrecognized remote object; fail closed and preserve"


def build_plan(items: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    totals = {"KEEP": 0, "KEEP_UNKNOWN": 0, "PRUNE_AFTER_VERIFIED_CORE": 0}
    counts = {k: 0 for k in totals}
    for item in items:
        path = str(item.get("Path", ""))
        if not path or item.get("IsDir"):
            continue
        size = int(item.get("Size", 0))
        cls, reason = classify_remote_path(path)
        totals[cls] += size
        counts[cls] += 1
        rows.append({"path": path, "bytes": size, "classification": cls, "reason": reason})
    current = sum(totals.values())
    after = totals["KEEP"] + totals["KEEP_UNKNOWN"]
    return {
        "schema": "hes_dropbox_smart_retention_plan_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy": {
            "max_total_bytes": MAX_TOTAL_BYTES,
            "max_archive_bytes": MAX_ARCHIVE_BYTES,
            "target_core_bytes": TARGET_CORE_BYTES,
            "remote_root": REMOTE_ROOT,
            "unknown_objects": "KEEP",
            "delete_requires_verified_standalone_core": True,
            "replacement_host_restore_attestation_required_for_prune": True,
            "dropbox_core_revisions": "included in global cap gate; revision deletion is not performed by this manager",
        },
        "current_total_bytes": current,
        "current_over_cap_bytes": max(0, current - MAX_TOTAL_BYTES),
        "after_known_prune_bytes": after,
        "after_known_prune_within_cap": after <= MAX_TOTAL_BYTES,
        "class_bytes": totals,
        "class_counts": counts,
        "items": sorted(rows, key=lambda x: (-x["bytes"], x["path"])),
    }


def _run_json(args: list[str]) -> Any:
    p = subprocess.run(args, check=True, capture_output=True, text=True)
    return json.loads(p.stdout)


def inventory() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    quota = _run_json(["rclone", "about", "hesdropbox:", "--json"])
    items = _run_json(["rclone", "lsjson", REMOTE_ROOT, "--recursive", "--files-only"])
    return items, quota


def global_hes_scope_audit(*, reserve_bytes: int = 0) -> dict[str, Any]:
    """Read-only account-wide HES folder audit; canonical pruning stays separately gated."""
    roots = []
    current_files: list[dict[str, Any]] = []
    for root in GLOBAL_HES_ROOTS:
        remote = f"hesdropbox:{root}"
        items = _run_json(["rclone", "lsjson", remote, "--recursive", "--files-only"])
        files = [x for x in items if not x.get("IsDir")]
        current_files.extend({"path": f"{root}/{x.get('Path', '')}", "size_bytes": int(x.get("Size", 0))} for x in files)
        roots.append({
            "root": root,
            "file_count": len(files),
            "current_bytes": sum(int(x.get("Size", 0)) for x in files),
        })
    total = sum(x["current_bytes"] for x in roots)
    revisions: dict[str, Any] = {"status": "NOT_AVAILABLE", "payload_export_complete": False}
    try:
        manifest = json.loads(REVISION_MANIFEST.read_text(encoding="utf-8"))
        summary = manifest.get("summary", {})
        records = manifest.get("records", [])
        revisions = {
            "status": "METADATA_ONLY_PAYLOADS_NOT_EXPORTED",
            "revision_records": int(summary.get("revision_records", len(records))),
            "unique_content_objects": int(summary.get("unique_content_objects", len(manifest.get("objects", [])))),
            "duplicate_revision_records": int(summary.get("duplicate_revision_records", 0)),
            "logical_revision_bytes": int(summary.get("logical_revision_bytes", 0)),
            "unique_content_bytes": int(summary.get("unique_content_bytes", 0)),
            "duplicate_bytes_saved": int(summary.get("duplicate_bytes_saved", 0)),
            "payload_sha256_verified_count": sum(bool(x.get("sha256")) for x in records),
            "payload_export_complete": all(x.get("payload_export_status") == "EXPORTED_VERIFIED" for x in records) if records else False,
            "scope_note": "The retained-footprint gate counts every revision once, including current revisions; unversioned current files are added separately to avoid omission or double-counting.",
        }
    except Exception as exc:
        revisions = {"status": "INVENTORY_READ_FAILED", "error": type(exc).__name__, "payload_export_complete": False}
    retained = evaluate_retained_footprint(current_files, manifest if 'manifest' in locals() else None, reserve_bytes=reserve_bytes)
    return {
        "schema": "hes_dropbox_global_hes_scope_audit_v1",
        "cap_bytes": MAX_TOTAL_BYTES,
        "roots": roots,
        "global_current_file_bytes": total,
        "global_current_over_cap_bytes": max(0, total - MAX_TOTAL_BYTES),
        "global_current_cap_status": "PASS" if total <= MAX_TOTAL_BYTES else "FAIL",
        "global_scope_prune_authorized": False,
        "global_retained_cap_status": retained["status"],
        "retained_footprint": retained,
        "historical_revisions": revisions,
    }


def _stream_remote_sha256(remote_path: str) -> str:
    p = subprocess.Popen(["rclone", "cat", remote_path], stdout=subprocess.PIPE)
    assert p.stdout is not None
    h = hashlib.sha256()
    for chunk in iter(lambda: p.stdout.read(1024 * 1024), b""):
        h.update(chunk)
    rc = p.wait()
    if rc:
        raise RuntimeError(f"rclone cat failed rc={rc} path={remote_path}")
    return h.hexdigest()


def validate_restore_marker(path: Path, expected_sha: str) -> dict[str, Any]:
    marker = json.loads(path.read_text(encoding="utf-8"))
    if marker.get("schema") != "hes_dropbox_core_restore_verification_v1":
        raise ValueError("restore marker schema mismatch")
    if marker.get("archive_name") != CORE_NAME:
        raise ValueError("restore marker does not identify the canonical recovery core")
    if marker.get("archive_sha256") != expected_sha:
        raise ValueError("restore marker SHA does not match requested SHA")
    if int(marker.get("archive_bytes", MAX_ARCHIVE_BYTES + 1)) > TARGET_CORE_BYTES:
        raise ValueError("replacement core exceeds the 360 MB operating target")
    if marker.get("prune_approval") != "HES_DROPBOX_CAP_CLEANUP_V1":
        raise ValueError("restore marker lacks the approved 400 MB retention policy")
    if marker.get("research_branch_offsite_verified") is not True:
        raise ValueError("latest strategy research branch is not verified in the replacement core; refusing prune")
    if marker.get("research_branch_ref") != "refs/heads/feat/strategy-opportunity-diagnostic-v1":
        raise ValueError("replacement core did not attest the expected strategy research ref")
    commit = str(marker.get("research_branch_commit", ""))
    if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit.lower()) or commit.lower() == "0" * 40:
        raise ValueError("replacement core did not attest a nonzero valid strategy research commit")
    checks = marker.get("checks", {})
    required = ("remote_download_sha256", "gpg_decrypt", "zstd_integrity", "full_isolated_extract", "path_safety", "critical_file_hashes")
    failed = [k for k in required if checks.get(k) != "PASS"]
    if failed:
        raise ValueError("restore verification incomplete: " + ",".join(failed))
    if marker.get("unsafe_paths") != 0:
        raise ValueError("restore marker reports unsafe paths")
    return marker


def replacement_host_restore_gate() -> tuple[bool, str]:
    """Require a signed, independent-host restore of the latest full-scope Restic snapshot."""
    import sys
    storage_lib = "/usr/local/lib/hes-storage-v1"
    if storage_lib not in sys.path:
        sys.path.insert(0, storage_lib)
    try:
        from hes_restic_retention_apply_v1 import validate_replacement_host_attestation
        from hes_restic_retention_plan_v1 import EXPECTED_HOST, EXPECTED_TAG, REQUIRED_FULL_PATHS, latest_full_snapshot_id
    except Exception as exc:
        return False, "replacement_host_gate_import_failed:" + type(exc).__name__
    env = os.environ.copy()
    cache_dir = Path("/run/hes-dropbox-audit/restic-cache")
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return False, "replacement_host_gate_cache_unavailable:" + type(exc).__name__
    env.update({
        "RESTIC_REPOSITORY": "/var/backups/hes-trade-agent/restic-production-v1/repo",
        "RESTIC_PASSWORD_FILE": "/root/.config/hes-backup/passphrase",
        "RESTIC_CACHE_DIR": str(cache_dir),
    })
    try:
        proc = subprocess.run(
            ["restic", "snapshots", "--json"], env=env, check=True,
            capture_output=True, text=True, timeout=120,
        )
        snapshots = json.loads(proc.stdout)
    except Exception as exc:
        return False, "latest_full_restic_snapshot_unavailable:" + type(exc).__name__
    latest_id = latest_full_snapshot_id(
        snapshots, expected_host=EXPECTED_HOST, expected_tag=EXPECTED_TAG,
        required_paths=REQUIRED_FULL_PATHS,
    )
    if not latest_id:
        return False, "no_current_full_scope_restic_snapshot"
    latest = next((x for x in snapshots if str(x.get("id")) == latest_id), None)
    if not latest:
        return False, "latest_full_scope_snapshot_record_missing"
    ok, reason = validate_replacement_host_attestation(
        Path("/var/lib/hes-operational-health/replacement-host-restore-attestation.json"),
        Path("/var/lib/hes-operational-health/replacement-host-restore-attestation.sig"),
        Path("/etc/hes-trade-agent/recovery-attestation.pub"),
        latest_id, list(latest.get("paths") or []),
    )
    return ok, reason


def apply_prune(plan: dict[str, Any], marker_path: Path, expected_sha: str, confirm: str) -> dict[str, Any]:
    if confirm != CONFIRM_TOKEN:
        raise ValueError("explicit prune confirmation token missing")
    global_audit = global_hes_scope_audit()
    if global_audit.get("global_retained_cap_status") != "PASS":
        return {"status":"BLOCKED_RETAINED_FOOTPRINT_GATE", "reason":global_audit.get("global_retained_cap_status"),
                "deleted_count":0,"deleted_paths":[],"already_absent_count":0,
                "already_absent_paths":[],"post_prune_total_bytes":plan["current_total_bytes"],
                "post_prune_within_cap":False}
    candidates = [x for x in plan["items"] if x["classification"] == "PRUNE_AFTER_VERIFIED_CORE"]
    if not candidates:
        return {"status":"NO_PRUNE_CANDIDATES","deleted_count":0,"deleted_paths":[],
                "already_absent_count":0,"already_absent_paths":[],
                "post_prune_total_bytes":plan["current_total_bytes"],
                "post_prune_within_cap":plan["current_total_bytes"] <= MAX_TOTAL_BYTES}
    if plan["after_known_prune_bytes"] > MAX_TOTAL_BYTES:
        raise ValueError("known-object cleanup cannot bring the folder under the 400 MB cap; unknown files are preserved")
    core_rows = [x for x in plan["items"] if x["path"] == CORE_NAME]
    if len(core_rows) != 1 or core_rows[0]["bytes"] > TARGET_CORE_BYTES:
        raise ValueError("canonical recovery core missing or exceeds the 360 MB operating target")
    validate_restore_marker(marker_path, expected_sha)
    attestation_ok, attestation_reason = replacement_host_restore_gate()
    if not attestation_ok:
        return {"status":"BLOCKED_REPLACEMENT_HOST_PROOF","reason":attestation_reason,
                "deleted_count":0,"deleted_paths":[],"already_absent_count":0,
                "already_absent_paths":[],"post_prune_total_bytes":plan["current_total_bytes"],
                "post_prune_within_cap":plan["current_total_bytes"] <= MAX_TOTAL_BYTES}
    actual_sha = _stream_remote_sha256(CORE_REMOTE)
    if actual_sha != expected_sha:
        raise ValueError("live Dropbox core SHA mismatch; refusing prune")
    deleted = []
    already_absent = []
    for row in plan["items"]:
        if row["classification"] != "PRUNE_AFTER_VERIFIED_CORE":
            continue
        target = f"{REMOTE_ROOT}/{row['path']}"
        try:
            subprocess.run(["rclone", "deletefile", target], check=True, capture_output=True, text=True)
            deleted.append(row["path"])
        except subprocess.CalledProcessError as exc:
            # Idempotent recovery from a concurrent/manual removal: refresh the
            # remote inventory and continue only when the exact file is absent.
            current_items, _ = inventory()
            present = any(str(item.get("Path", "")) == row["path"] and not item.get("IsDir") for item in current_items)
            if present:
                raise RuntimeError(f"refusing to ignore Dropbox delete failure for still-present object {row['path']}: {(exc.stderr or '')[:300]}") from exc
            already_absent.append(row["path"])
    after_items, quota = inventory()
    after_plan = build_plan(after_items)
    if after_plan["current_total_bytes"] > MAX_TOTAL_BYTES:
        raise RuntimeError("post-prune folder still exceeds cap; unknown objects were not deleted")
    return {
        "deleted_count": len(deleted),
        "deleted_paths": deleted,
        "already_absent_count": len(already_absent),
        "already_absent_paths": already_absent,
        "post_prune_total_bytes": after_plan["current_total_bytes"],
        "post_prune_within_cap": True,
        "dropbox_quota": quota,
        "core_sha256_verified": actual_sha,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--apply-prune", action="store_true", help="destructive; requires verified marker and exact confirmation token")
    ap.add_argument("--verified-marker", type=Path)
    ap.add_argument("--expected-core-sha256")
    ap.add_argument("--confirm-prune")
    ap.add_argument("--assert-write-cap", action="store_true", help="read-only; fail unless current files and all retained revisions fit the cap")
    ap.add_argument("--reserve-bytes", type=int, default=0, help="reserve capacity for a staged replacement generation")
    ns = ap.parse_args()
    try:
        if ns.assert_write_cap and ns.apply_prune:
            raise ValueError("--assert-write-cap and --apply-prune are mutually exclusive")
        items, quota = inventory()
        plan = build_plan(items)
        plan["dropbox_quota"] = quota
        plan["dropbox_quota_used_percent"] = round(100 * int(quota.get("used", 0)) / max(1, int(quota.get("total", 1))), 2)
        global_audit = global_hes_scope_audit(reserve_bytes=ns.reserve_bytes)
        plan["global_hes_scope_audit"] = global_audit
        if ns.assert_write_cap:
            plan["write_capacity_preflight"] = global_audit["retained_footprint"]
            payload = json.dumps(plan, indent=2, sort_keys=True) + "\n"
            if ns.output:
                ns.output.parent.mkdir(parents=True, exist_ok=True)
                tmp = ns.output.with_suffix(ns.output.suffix + ".tmp")
                tmp.write_text(payload, encoding="utf-8")
                tmp.replace(ns.output)
            print(payload, end="")
            return 0 if global_audit.get("global_retained_cap_status") == "PASS" else 30
        if ns.apply_prune:
            if not ns.verified_marker or not ns.expected_core_sha256:
                raise ValueError("--apply-prune requires --verified-marker and --expected-core-sha256")
            plan["prune_result"] = apply_prune(plan, ns.verified_marker, ns.expected_core_sha256, ns.confirm_prune or "")
        else:
            plan["prune_result"] = "NOT_RUN_READ_ONLY"
        payload = json.dumps(plan, indent=2, sort_keys=True) + "\n"
        if ns.output:
            ns.output.parent.mkdir(parents=True, exist_ok=True)
            tmp = ns.output.with_suffix(ns.output.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(ns.output)
        print(payload, end="")
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, sort_keys=True), file=sys.stderr)
        return 20


if __name__ == "__main__":
    raise SystemExit(main())
