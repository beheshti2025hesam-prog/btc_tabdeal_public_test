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


def verify_release_manifest(release_root: Path, *, dashboard_baseline: bool = False) -> dict[str, Any]:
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
            if dashboard_identity.is_file():
                identity = json.loads(dashboard_identity.read_text(encoding="utf-8"))
            else:
                # The 2026-12-13 dashboard release embeds its identity in the
                # sidecar-verified generic release manifest.
                identity = manifest
                if identity.get("schema") != "hes_dashboard_release_manifest_v1":
                    raise ValueError(f"named release lacks a recognized dashboard identity manifest: {release_root}")
            if identity.get("release_id") != release_root.name:
                raise ValueError(f"dashboard release identity mismatch: {release_root}")
            if not isinstance(expected_commit, str) or not re.fullmatch(r"[0-9a-f]{7,40}", expected_commit):
                raise ValueError(f"named dashboard release has invalid source commit: {release_root}")
            if len(expected_commit) < 40:
                git_dir = release_root.parents[1] / ".git"
                try:
                    resolved = subprocess.run(
                        ["git", "--git-dir", str(git_dir), "rev-parse", "--verify", expected_commit + "^{commit}"],
                        check=True, capture_output=True, text=True,
                    ).stdout.strip()
                except subprocess.CalledProcessError as exc:
                    raise ValueError(f"named dashboard source commit prefix is absent or ambiguous: {release_root}") from exc
                if not re.fullmatch(r"[0-9a-f]{40}", resolved) or not resolved.startswith(expected_commit):
                    raise ValueError(f"named dashboard source commit prefix is not uniquely verified: {release_root}")
                expected_commit = resolved
    # Dashboard releases may be pinned by a commit-shaped directory while
    # their protected dashboard tree is an independently sealed overlay.
    # Select that baseline by the exact restored release path, not by naming
    # convention; this keeps the other immutable code releases on Git manifests.
    named_dashboard_alias = dashboard_baseline or not bool(re.fullmatch(r"[0-9a-f]{40}", release_root.name))
    if named_dashboard_alias:
        # The dashboard alias has an independently sealed full-tree baseline.
        # Its generic release manifest is older (852 entries); the protected
        # baseline contains the current 863-file tree and is the authoritative
        # inventory for this named, immutable dashboard release.
        baseline_path = release_root.parents[1] / "docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json"
        if not baseline_path.is_file():
            raise ValueError(f"protected dashboard baseline missing: {baseline_path}")
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        if baseline.get("schema") != "hes_dashboard_protected_baseline_v1":
            raise ValueError(f"protected dashboard baseline schema mismatch: {release_root}")
        baseline_source = Path(str(baseline.get("baseline_path", "")))
        try:
            baseline_relative = baseline_source.relative_to(Path("/opt/hes-trade-agent/releases"))
        except ValueError as exc:
            raise ValueError(f"protected dashboard baseline source path invalid: {release_root}") from exc
        if baseline_relative.parts != (release_root.name,):
            raise ValueError(f"protected dashboard baseline path mismatch: {release_root}")
        identity_path = release_root / "HES_DASHBOARD_RELEASE_MANIFEST_v1.json"
        if identity_path.is_file():
            identity = json.loads(identity_path.read_text(encoding="utf-8"))
        else:
            identity = manifest
            if identity.get("schema") != "hes_dashboard_release_manifest_v1":
                raise ValueError(f"dashboard identity schema missing or invalid: {release_root}")
        if not identity.get("release_id") or baseline.get("baseline_release") != identity.get("release_id"):
            raise ValueError(f"dashboard release/baseline identity mismatch: {release_root}")
        if baseline.get("release_manifest_sha256") != digest:
            raise ValueError(f"dashboard baseline does not bind the exact release manifest: {release_root}")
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
            and item.name not in {manifest_path.name, sidecar.name}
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
        "dashboard_release_id": (identity.get("release_id") if named_dashboard_alias else None),
        "protected_baseline_files": (len(baseline_entries) if named_dashboard_alias else None),
        "generic_manifest_files": (manifest_file_count if named_dashboard_alias else len(entries)),
    }


EMPTY_JSONL_STATE_CONTRACTS = {
    Path("var/lib/hes-tabdeal-readonly/passive_cost_observations_v1.jsonl"): {
        "state_path": Path("var/lib/hes-tabdeal-readonly/passive_cost_observer_state_v1.json"),
        "status_field": "last_trade_poll_status",
        "status_value": "OK",
        "count_field": "retained_fill_rows_after_prune",
        "count_value": 0,
        "evidence_field": "last_trade_poll_evidence",
    },
}


def verify_restored_jsonl(restored: Path, restore_root: Path) -> str:
    """Parse a restored JSONL journal; allow only a state-proven empty optional journal."""
    count = 0
    for line in restored.read_text(encoding="utf-8", errors="strict").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"restored JSONL row is not an object: {restored}")
        count += 1
    if count:
        return f"jsonl_parse:{count}"

    relative_path = restored.relative_to(restore_root)
    contract = EMPTY_JSONL_STATE_CONTRACTS.get(relative_path)
    if contract is None:
        raise ValueError(f"restored JSONL is empty: {restored}")
    state_path = restore_root / contract["state_path"]
    if not state_path.is_file() or state_path.is_symlink():
        raise ValueError(f"empty JSONL state evidence missing/unsafe: {state_path}")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    retained_count = state.get(contract["count_field"]) if isinstance(state, dict) else None
    poll_ms = state.get("last_trade_poll_ms") if isinstance(state, dict) else None
    evidence = state.get(contract["evidence_field"]) if isinstance(state, dict) else None
    returned_rows = evidence.get("returned_rows") if isinstance(evidence, dict) else None
    evidence_poll_ms = evidence.get("trade_poll_at_ms") if isinstance(evidence, dict) else None
    if (
        not isinstance(state, dict)
        or state.get(contract["status_field"]) != contract["status_value"]
        or type(retained_count) is not int
        or retained_count != contract["count_value"]
        or not isinstance(evidence, dict)
        or evidence.get("kind") != "poll_marker"
        or type(returned_rows) is not int
        or returned_rows < 0
        or type(poll_ms) is not int
        or poll_ms <= 0
        or type(evidence_poll_ms) is not int
        or evidence_poll_ms != poll_ms
    ):
        raise ValueError(f"empty JSONL lacks matching zero-row observer state evidence: {state_path}")
    return "jsonl_empty_allowed:zero_retained_fill_rows"


def verify_recovery_helpers(restore_root: Path) -> list[dict[str, str]]:
    """Validate files restored from this historical snapshot, never compare mutable state to today's live files."""
    roots = [
        Path("/usr/local/lib/hes-storage-v1"),
        Path("/usr/local/sbin/hes-dropbox-smart-retention-apply"),
        Path("/usr/local/sbin/hes-smart-storage-maintenance-v1.py"),
        Path("/usr/local/sbin/hes-dashboard-release-guard.py"),
        Path("/usr/local/sbin/hes-encrypted-local-backup"),
        Path("/etc/passwd"), Path("/etc/group"), Path("/etc/shadow"), Path("/etc/gshadow"),
        Path("/etc/subuid"), Path("/etc/subgid"),
        Path("/var/lib/hes-gateio-1m-integrity"),
        Path("/var/lib/hes-mother-decision-journal-writer"),
        Path("/var/lib/hes-news-monitor"),
        Path("/var/lib/hes-pulse-observation-v1"),
        Path("/var/lib/hes-tabdeal-readonly"),
    ]
    cache_parts = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache"}
    results: list[dict[str, str]] = []
    for source_root in roots:
        relative_root = source_root.relative_to(Path("/"))
        restored_root = restore_root / relative_root
        if not restored_root.exists() or restored_root.is_symlink():
            raise ValueError(f"recovery helper missing/unsafe in restored snapshot: {restored_root}")
        if restored_root.is_dir():
            nested_symlinks = [p for p in restored_root.rglob("*") if p.is_symlink()]
            if nested_symlinks:
                raise ValueError(f"symlink found inside restored helper/state root: {nested_symlinks[0]}")
            restored_files = [p for p in sorted(restored_root.rglob("*")) if p.is_file()
                              and not any(part in cache_parts for part in p.relative_to(restored_root).parts)
                              and p.suffix.lower() not in {".pyc", ".pyo"}]
            if not restored_files:
                raise ValueError(f"recovery helper/state directory empty in snapshot: {restored_root}")
        else:
            restored_files = [restored_root]
        for restored in restored_files:
            suffix = restored.suffix.lower()
            validation = "sha256_only"
            if suffix == ".py":
                compile(restored.read_text(encoding="utf-8"), str(restored), "exec")
                validation = "python_syntax"
            elif suffix in {".sh", ""} and (suffix == ".sh" or restored.name.startswith("hes-")):
                if restored.read_bytes().startswith(b"#!") and b"sh" in restored.read_bytes()[:64]:
                    checked = subprocess.run(["bash", "-n", str(restored)], capture_output=True, text=True)
                    if checked.returncode:
                        raise ValueError(f"restored shell syntax invalid: {restored}: {checked.stderr[-500:]}")
                    validation = "shell_syntax"
            elif suffix == ".json":
                json.loads(restored.read_text(encoding="utf-8"))
                validation = "json_parse"
            elif suffix == ".jsonl":
                validation = verify_restored_jsonl(restored, restore_root)
            elif restored.name == "passwd":
                for line in restored.read_text().splitlines():
                    fields = line.split(":")
                    if len(fields) != 7 or not fields[2].isdigit() or not fields[3].isdigit():
                        raise ValueError("restored /etc/passwd structure invalid")
                validation = "passwd_structure"
            elif restored.name == "group":
                for line in restored.read_text().splitlines():
                    fields = line.split(":")
                    if len(fields) != 4 or not fields[2].isdigit():
                        raise ValueError("restored /etc/group structure invalid")
                validation = "group_structure"
            elif restored.name == "shadow":
                for line in restored.read_text().splitlines():
                    if len(line.split(":")) != 9:
                        raise ValueError("restored /etc/shadow structure invalid")
                validation = "shadow_structure"
            elif restored.name == "gshadow":
                for line in restored.read_text().splitlines():
                    if len(line.split(":")) != 4:
                        raise ValueError("restored /etc/gshadow structure invalid")
                validation = "gshadow_structure"
            elif restored.name in {"subuid", "subgid"}:
                for line in restored.read_text().splitlines():
                    fields = line.split(":")
                    if len(fields) != 3 or not fields[1].isdigit() or not fields[2].isdigit():
                        raise ValueError(f"restored /etc/{restored.name} structure invalid")
                validation = "subid_structure"
            results.append({"path": str(restored.relative_to(restore_root)), "sha256": sha256_file(restored),
                            "size_bytes": str(restored.stat().st_size), "validation": validation})
    return results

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
        release_results.append(verify_release_manifest(
            release_root, dashboard_baseline=(raw == dashboard_release)
        ))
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
    return {
        "recovery_helper_files": recovery_helpers,
        "recovery_helper_files_verified": len(recovery_helpers),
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
            "/opt/hes-trade-agent/docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json",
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