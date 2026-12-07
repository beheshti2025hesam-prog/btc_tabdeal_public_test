#!/usr/bin/env python3
"""Perform an isolated, hash-verified restore drill for a full HES Restic snapshot."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

SCHEMA = "hes_restic_restore_verification_v1"
STRATEGY_REF_DEFAULT = "refs/heads/feat/strategy-opportunity-diagnostic-v1"
DEFAULT_SAFETY_MARGIN_BYTES = 1024 * 1024 * 1024
DEFAULT_SAFETY_MARGIN_PERCENT = 10


class InsufficientRestoreSpace(RuntimeError):
    def __init__(self, report: dict[str, Any]):
        super().__init__("insufficient free disk space for isolated restore drill")
        self.report = report


def restore_space_preflight(
    snapshot_id: str,
    temp_parent: Path,
    *,
    safety_margin_bytes: int = DEFAULT_SAFETY_MARGIN_BYTES,
    safety_margin_percent: int = DEFAULT_SAFETY_MARGIN_PERCENT,
) -> dict[str, Any]:
    """Conservatively preflight a full-snapshot restore before creating temp files.

    Restic's restore-size includes the whole snapshot, while this drill restores
    selected roots only; using the full size deliberately errs on the safe side.
    """
    if not temp_parent.is_dir():
        raise ValueError(f"restore temp parent is not a directory: {temp_parent}")
    result = subprocess.run(
        ["restic", "stats", snapshot_id, "--mode", "restore-size", "--json"],
        check=True, capture_output=True, text=True,
    )
    stats = json.loads(result.stdout)
    restore_bytes = int(stats.get("total_size", 0))
    if restore_bytes <= 0:
        raise ValueError("Restic restore-size estimate missing or invalid")
    free_bytes = shutil.disk_usage(temp_parent).free
    margin = max(int(safety_margin_bytes), (restore_bytes * int(safety_margin_percent) + 99) // 100)
    required_bytes = restore_bytes + margin
    return {
        "status": "PASS" if free_bytes >= required_bytes else "DEFERRED_INSUFFICIENT_SPACE",
        "snapshot_id": snapshot_id,
        "restore_size_bytes": restore_bytes,
        "safety_margin_bytes": margin,
        "required_free_bytes": required_bytes,
        "available_free_bytes": free_bytes,
        "temp_parent": str(temp_parent),
        "estimate_scope": "FULL_SNAPSHOT_CONSERVATIVE_UPPER_BOUND",
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_release_manifest(release_root: Path) -> dict[str, Any]:
    candidates = [
        release_root / "HES_RELEASE_MANIFEST_v1.json",
        *sorted(release_root.glob("RELEASE_MANIFEST_*.json")),
    ]
    manifest_path = next((p for p in candidates if p.is_file()), None)
    if manifest_path is None:
        raise ValueError(f"release manifest missing: {release_root}")
    sidecar = manifest_path.with_suffix(".sha256")
    if not sidecar.is_file():
        raise ValueError(f"release manifest SHA sidecar missing: {sidecar}")
    digest = sha256_file(manifest_path)
    if sidecar.read_text(encoding="utf-8").split()[0] != digest:
        raise ValueError(f"release manifest SHA mismatch: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_commit = manifest.get("commit_sha") or manifest.get("source_commit")
    if expected_commit:
        if re.fullmatch(r"[0-9a-f]{40}", release_root.name):
            if expected_commit != release_root.name:
                raise ValueError(f"release commit mismatch: {release_root}")
        else:
            # Named dashboard release aliases are valid only when the
            # dashboard-specific identity manifest binds the alias to this tree.
            dashboard_identity = release_root / "HES_DASHBOARD_RELEASE_MANIFEST_v1.json"
            if not dashboard_identity.is_file():
                raise ValueError(f"named release directory lacks dashboard identity manifest: {release_root}")
            identity = json.loads(dashboard_identity.read_text(encoding="utf-8"))
            if identity.get("release_id") != release_root.name:
                raise ValueError(f"dashboard release identity mismatch: {release_root}")
            if not re.fullmatch(r"[0-9a-f]{40}", str(expected_commit)):
                raise ValueError(f"named dashboard release has invalid source commit: {release_root}")
    named_dashboard_alias = not bool(re.fullmatch(r"[0-9a-f]{40}", release_root.name))
    if named_dashboard_alias:
        # The dashboard alias has an independently sealed full-tree baseline.
        # Its generic release manifest is older (852 entries); the protected
        # baseline contains the current 863-file tree and is the authoritative
        # inventory for this named, immutable dashboard release.
        baseline_path = release_root.parents[1] / "docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-11-26.json"
        if not baseline_path.is_file():
            raise ValueError(f"protected dashboard baseline missing: {baseline_path}")
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        if baseline.get("schema") != "hes_dashboard_protected_baseline_v1" or baseline.get("baseline_release") != release_root.name:
            raise ValueError(f"protected dashboard baseline identity mismatch: {release_root}")
        if Path(str(baseline.get("baseline_path", ""))).name != release_root.name:
            raise ValueError(f"protected dashboard baseline path mismatch: {release_root}")
        identity_path = release_root / "HES_DASHBOARD_RELEASE_MANIFEST_v1.json"
        if not identity_path.is_file():
            raise ValueError(f"dashboard release identity manifest missing: {identity_path}")
        identity = json.loads(identity_path.read_text(encoding="utf-8"))
        if identity.get("release_id") != release_root.name:
            raise ValueError(f"dashboard release identity mismatch: {release_root}")
        baseline_entries = baseline.get("files")
        if not isinstance(baseline_entries, list):
            raise ValueError(f"protected dashboard baseline file inventory invalid: {baseline_path}")
        cache_parts = {".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".cache", ".npm"}
        expected_paths = set()
        files_verified = 0
        cache_skipped = []
        for item in baseline_entries:
            rel = Path(str(item.get("path", "")))
            if not rel.parts or rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"unsafe protected dashboard baseline path: {rel}")
            if any(part in cache_parts for part in rel.parts) or rel.suffix.lower() in {".pyc", ".pyo"}:
                cache_skipped.append(rel.as_posix())
                continue
            if rel.as_posix() in expected_paths:
                raise ValueError(f"duplicate protected dashboard baseline path: {rel}")
            expected_paths.add(rel.as_posix())
            target = release_root / rel
            if not target.is_file() or target.is_symlink():
                raise ValueError(f"protected dashboard file missing: {target}")
            if target.stat().st_size != int(item.get("size_bytes", -1)) or sha256_file(target) != item.get("sha256"):
                raise ValueError(f"protected dashboard file SHA/size mismatch: {target}")
            files_verified += 1
        actual_paths = {
            item.relative_to(release_root).as_posix()
            for item in release_root.rglob("*")
            if (item.is_file() or item.is_symlink())
            and not any(part in cache_parts for part in item.relative_to(release_root).parts)
            and item.suffix.lower() not in {".pyc", ".pyo"}
        }
        if actual_paths != expected_paths:
            missing = sorted(expected_paths - actual_paths)
            extra = sorted(actual_paths - expected_paths)
            raise ValueError(f"protected dashboard tree inventory mismatch: missing={missing[:5]} extra={extra[:5]}")
        entries = manifest.get("files")
        manifest_file_count = manifest.get("file_count")
        if not isinstance(entries, list):
            raise ValueError(f"dashboard generic release manifest inventory invalid: {manifest_path}")
        # Generic manifest bytes are themselves protected by the external
        # baseline above; its stale file list is not used for hash validation.
    else:
        entries = manifest.get("files")
        if not isinstance(entries, list) or manifest.get("file_count") != len(entries):
            raise ValueError(f"release manifest file inventory mismatch: {manifest_path}")
        # The offsite builder intentionally excludes reproducible runtime/test caches
        # from release trees. Keep the release manifest complete, but do not fail a
        # restore because those explicitly regenerable paths are absent from the archive.
        cache_parts = {".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".cache", ".npm"}
        files_verified = 0
        cache_skipped = []
        for item in entries:
            rel = Path(str(item.get("path", "")))
            if not rel.parts or rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"unsafe release manifest path: {rel}")
            if any(part in cache_parts for part in rel.parts) or rel.suffix.lower() in {".pyc", ".pyo"}:
                cache_skipped.append(rel.as_posix())
                continue
            target = release_root / rel
            if not target.is_file():
                raise ValueError(f"release file missing after restore: {target}")
            if sha256_file(target) != item.get("sha256"):
                raise ValueError(f"release file SHA mismatch: {target}")
            files_verified += 1
    return {
        "release": release_root.name,
        "files_verified": files_verified,
        "manifest_files": len(entries),
        "reproducible_cache_files_skipped": len(cache_skipped),
        "manifest_sha256": digest,
        "commit_sha": expected_commit,
        "dashboard_release_id": (json.loads((release_root / "HES_DASHBOARD_RELEASE_MANIFEST_v1.json").read_text(encoding="utf-8")).get("release_id")
                                 if (release_root / "HES_DASHBOARD_RELEASE_MANIFEST_v1.json").is_file() else None),
        "protected_baseline_files": (len(baseline_entries) if named_dashboard_alias else None),
        "generic_manifest_files": (manifest_file_count if named_dashboard_alias else len(entries)),
    }


# These are executable/code assets. Runtime journals and host account databases are
# deliberately excluded: an older valid snapshot is expected to differ from today's live state.
IMMUTABLE_RECOVERY_HELPER_ROOTS = (
    Path("/usr/local/lib/hes-storage-v1"),
    Path("/usr/local/sbin/hes-dropbox-smart-retention-apply"),
    Path("/usr/local/sbin/hes-smart-storage-maintenance-v1.py"),
    Path("/usr/local/sbin/hes-dashboard-release-guard.py"),
    Path("/usr/local/sbin/hes-encrypted-local-backup"),
)
MUTABLE_RUNTIME_STATE_ROOTS = (
    Path("/var/lib/hes-gateio-1m-integrity"),
    Path("/var/lib/hes-mother-decision-journal-writer"),
    Path("/var/lib/hes-news-monitor"),
    Path("/var/lib/hes-pulse-observation-v1"),
    Path("/var/lib/hes-tabdeal-readonly"),
)
HOST_ACCOUNT_STATE_FILES = (
    Path("/etc/passwd"), Path("/etc/group"), Path("/etc/shadow"),
    Path("/etc/gshadow"), Path("/etc/subuid"), Path("/etc/subgid"),
)


def verify_recovery_helpers(restore_root: Path) -> list[dict[str, Any]]:
    """Verify restored helper presence and record snapshot-local hashes.

    Do not compare an old snapshot with today's live helper files. Restic's
    repository integrity check authenticates stored pack contents; the hashes
    below identify exactly what this snapshot restored. A future signed,
    snapshot-local helper manifest may provide an independent expected digest.
    """
    cache_parts = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache"}
    results: list[dict[str, Any]] = []
    for source_root in IMMUTABLE_RECOVERY_HELPER_ROOTS:
        relative_root = source_root.relative_to(Path("/"))
        restored_root = restore_root / relative_root
        if source_root.name == "hes-storage-v1":
            if not restored_root.is_dir():
                raise ValueError(f"recovery helper directory missing after restore: {restored_root}")
            restored_files = [
                p for p in sorted(restored_root.rglob("*"))
                if p.is_file()
                and not any(part in cache_parts for part in p.relative_to(restored_root).parts)
                and p.suffix.lower() not in {".pyc", ".pyo"}
            ]
            if not restored_files:
                raise ValueError(f"recovery helper directory empty after restore: {restored_root}")
        else:
            if not restored_root.is_file():
                raise ValueError(f"recovery helper missing after restore: {restored_root}")
            restored_files = [restored_root]
        for restored in restored_files:
            results.append({
                "path": str(restored.relative_to(restore_root)),
                "sha256": sha256_file(restored),
                "size_bytes": restored.stat().st_size,
                "integrity_basis": "RESTIC_VERIFIED_SNAPSHOT_CONTENT",
            })
    return results


def verify_mutable_runtime_state(
    restore_root: Path,
    state_roots: tuple[Path, ...] = MUTABLE_RUNTIME_STATE_ROOTS,
) -> dict[str, Any]:
    """Validate restored mutable ledgers structurally, never against newer live bytes."""
    root_results: list[dict[str, Any]] = []
    jsonl_files = 0
    jsonl_rows = 0
    for source_root in state_roots:
        restored_root = restore_root / source_root.relative_to(Path("/"))
        if not restored_root.is_dir():
            raise ValueError(f"mutable runtime-state root missing after restore: {restored_root}")
        files = [p for p in restored_root.rglob("*") if p.is_file()]
        if not files:
            raise ValueError(f"mutable runtime-state root empty after restore: {restored_root}")
        root_results.append({
            "path": str(restored_root.relative_to(restore_root)),
            "files": len(files),
            "bytes": sum(p.stat().st_size for p in files),
        })
        for ledger in restored_root.rglob("*.jsonl"):
            with ledger.open("r", encoding="utf-8") as stream:
                for line_number, line in enumerate(stream, 1):
                    if not line.strip():
                        continue
                    try:
                        json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(
                            f"invalid restored JSONL at {ledger}:{line_number}: {exc.msg}"
                        ) from exc
                    jsonl_rows += 1
            jsonl_files += 1
    account_results: list[dict[str, Any]] = []
    for account_file in HOST_ACCOUNT_STATE_FILES:
        restored = restore_root / account_file.relative_to(Path("/"))
        if not restored.is_file() or restored.stat().st_size == 0:
            raise ValueError(f"restored host account state missing or empty: {restored}")
        with restored.open("r", encoding="utf-8") as stream:
            account_lines = sum(1 for line in stream if line.strip())
        account_results.append({
            "path": str(restored.relative_to(restore_root)),
            "bytes": restored.stat().st_size,
            "lines": account_lines,
        })
    return {
        "roots": root_results,
        "roots_verified": len(root_results),
        "jsonl_files_verified": jsonl_files,
        "jsonl_rows_parsed": jsonl_rows,
        "host_account_files": account_results,
        "host_account_files_verified": len(account_results),
        "comparison_to_current_live_state": "NOT_PERFORMED_BY_DESIGN",
    }

def verify_restored_tree(
    restore_root: Path,
    active_release: str,
    rollback_release: str,
    dashboard_release: str,
    precision_release: str,
    strategy_ref: str,
    strategy_commit: str,
    evidence_sample: str,
    evidence_sha256: str,
) -> dict[str, Any]:
    release_results = []
    for raw in (active_release, rollback_release, dashboard_release, precision_release):
        release_root = restore_root / raw.lstrip("/")
        release_results.append(verify_release_manifest(release_root))
    git_dir = restore_root / "opt/hes-trade-agent/.git"
    if not git_dir.is_dir():
        raise ValueError("restored Git object store missing")
    ref = subprocess.run(
        ["git", "--git-dir", str(git_dir), "show-ref", "--verify", strategy_ref],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    restored_commit = ref.split()[0]
    if restored_commit != strategy_commit:
        raise ValueError("restored strategy branch commit mismatch")
    object_type = subprocess.run(
        ["git", "--git-dir", str(git_dir), "cat-file", "-t", strategy_commit],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if object_type != "commit":
        raise ValueError("strategy ref does not resolve to a commit object")
    config_root = restore_root / "etc/hes-trade-agent"
    if not config_root.is_dir() or not any(config_root.rglob("*")):
        raise ValueError("restored HES host configuration missing or empty")
    evidence_path = restore_root / evidence_sample.lstrip("/")
    if not evidence_path.is_file() or sha256_file(evidence_path) != evidence_sha256:
        raise ValueError("restored evidence sample missing or SHA mismatch")
    audit_path = restore_root / "var/lib/sentinelx/audit.jsonl"
    if not audit_path.is_file() or audit_path.stat().st_size == 0:
        raise ValueError("restored SentinelX audit evidence missing or empty")
    recovery_helpers = verify_recovery_helpers(restore_root)
    mutable_state = verify_mutable_runtime_state(restore_root)
    return {
        "recovery_helper_files": recovery_helpers,
        "recovery_helper_files_verified": len(recovery_helpers),
        "mutable_runtime_state": mutable_state,
        "release_results": release_results,
        "release_files_verified": sum(x["files_verified"] for x in release_results),
        "strategy_ref": strategy_ref,
        "strategy_commit": restored_commit,
        "host_config": "PASS",
        "evidence_sample": evidence_sample,
        "evidence_sha256": evidence_sha256,
        "audit_log_bytes": audit_path.stat().st_size,
    }


def run_drill(args: argparse.Namespace) -> dict[str, Any]:
    space = restore_space_preflight(
        args.snapshot_id, Path(args.temp_parent),
        safety_margin_bytes=args.safety_margin_bytes,
        safety_margin_percent=args.safety_margin_percent,
    )
    if space["status"] != "PASS":
        raise InsufficientRestoreSpace(space)
    evidence_source = Path(args.evidence_sample)
    if not evidence_source.is_file():
        raise ValueError(f"evidence sample unavailable: {evidence_source}")
    evidence_sha = sha256_file(evidence_source)
    work = Path(tempfile.mkdtemp(prefix="hes-restic-restore-drill-", dir=args.temp_parent))
    try:
        target = work / "restore"
        includes = [
            args.active_release, args.rollback_release, args.dashboard_release, args.precision_release,
            "/opt/hes-trade-agent/.git",
            "/opt/hes-trade-agent/docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-11-26.json",
            "/etc/hes-trade-agent",
            "/var/lib/sentinelx/audit.jsonl", args.evidence_sample,
            "/usr/local/lib/hes-storage-v1",
            "/usr/local/sbin/hes-dropbox-smart-retention-apply",
            "/usr/local/sbin/hes-smart-storage-maintenance-v1.py",
            "/usr/local/sbin/hes-dashboard-release-guard.py",
            "/usr/local/sbin/hes-encrypted-local-backup",
            "/var/lib/hes-gateio-1m-integrity",
            "/var/lib/hes-mother-decision-journal-writer",
            "/var/lib/hes-news-monitor",
            "/var/lib/hes-pulse-observation-v1",
            "/var/lib/hes-tabdeal-readonly",
            "/etc/passwd",
            "/etc/group",
            "/etc/shadow",
            "/etc/gshadow",
            "/etc/subuid",
            "/etc/subgid",
        ]
        command = ["restic", "restore", args.snapshot_id, "--target", str(target)]
        for path in includes:
            command.extend(["--include", path])
        subprocess.run(command, check=True)
        verified = verify_restored_tree(
            target, args.active_release, args.rollback_release, args.dashboard_release, args.precision_release,
            args.strategy_ref, args.strategy_commit, args.evidence_sample, evidence_sha,
        )
        marker = {
            "schema": SCHEMA,
            "status": "PASS",
            "snapshot_id": args.snapshot_id,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "restore_space_preflight": space,
            "checks": {
                "restic_restore": "PASS",
                "release_manifest_hashes": "PASS",
                "precision_release_manifest_hashes": "PASS",
                "release_file_hashes": "PASS",
                "git_strategy_ref": "PASS",
                "host_config": "PASS",
                "evidence_sample": "PASS",
                "sentinelx_audit_log": "PASS",
                "recovery_helpers": "PASS",
                "mutable_runtime_state": "PASS",
                "mutable_state_live_byte_comparison": "NOT_PERFORMED_BY_DESIGN",
            },
            **verified,
        }
        marker_path = Path(args.marker)
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = marker_path.with_suffix(marker_path.suffix + ".tmp")
        tmp.write_text(json.dumps(marker, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(marker_path)
        return marker
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot-id", required=True)
    ap.add_argument("--active-release", required=True)
    ap.add_argument("--rollback-release", required=True)
    ap.add_argument("--dashboard-release", required=True)
    ap.add_argument("--precision-release", required=True)
    ap.add_argument("--strategy-ref", default=STRATEGY_REF_DEFAULT)
    ap.add_argument("--strategy-commit", required=True)
    ap.add_argument("--evidence-sample", required=True)
    ap.add_argument("--marker", default="/var/lib/hes-operational-health/restic-restore-verification.json")
    ap.add_argument("--temp-parent", default="/var/tmp")
    ap.add_argument("--safety-margin-bytes", type=int, default=DEFAULT_SAFETY_MARGIN_BYTES)
    ap.add_argument("--safety-margin-percent", type=int, default=DEFAULT_SAFETY_MARGIN_PERCENT)
    args = ap.parse_args()
    try:
        marker = run_drill(args)
    except InsufficientRestoreSpace as exc:
        print("RESTIC_RESTORE_DRILL_DEFERRED_INSUFFICIENT_SPACE " + json.dumps(exc.report, sort_keys=True))
        return 75
    print("RESTIC_RESTORE_DRILL_PASS snapshot=" + marker["snapshot_id"]
          + " release_files=" + str(marker["release_files_verified"])
          + " strategy_commit=" + marker["strategy_commit"]
          + " marker=" + args.marker)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())