from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path

import pytest

from scripts.ops.hes_dashboard_release_guard_v1 import (
    AUTHORIZATION_SCHEMA,
    BASELINE_SCHEMA,
    RELEASE_MANIFEST_SCHEMA,
    DashboardReleaseGuardError,
    verify_dashboard_pointer,
)


def _write_release(root: Path, release_id: str, *, parent_release: str | None, files: dict[str, str]) -> tuple[Path, str, list[dict]]:
    target = root / "releases" / release_id
    target.mkdir(parents=True)
    entries = []
    for rel, content in files.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        raw = path.read_bytes()
        entries.append({"path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)})
    manifest = {
        "schema": RELEASE_MANIFEST_SCHEMA,
        "release_id": release_id,
        "release_type": "forward_only_dashboard_test",
        "parent_release": parent_release,
        "source_commit_sha": "a" * 40,
        "created_at_utc": "2026-12-14T00:00:00+00:00",
        "file_count": len(entries),
        "files": entries,
        "deployment_note": "isolated test fixture",
    }
    manifest_path = target / "HES_RELEASE_MANIFEST_v1.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return target, hashlib.sha256(manifest_path.read_bytes()).hexdigest(), entries


def _fixture(tmp_path: Path):
    root = tmp_path / "hes"
    (root / "releases").mkdir(parents=True)
    checkpoints = root / "docs" / "checkpoints"
    checkpoints.mkdir(parents=True)
    fallback, fallback_manifest_sha, fallback_entries = _write_release(
        root, "dashboard-fallback", parent_release="dashboard-older",
        files={"web/dashboard.py": "fallback\n", "web/static/dashboard.js": "fallback-js\n"},
    )
    baseline, baseline_manifest_sha, baseline_entries = _write_release(
        root, "dashboard-current", parent_release="dashboard-fallback",
        files={"web/dashboard.py": "current\n", "web/static/dashboard.js": "current-js\n"},
    )
    baseline_record = {
        "schema": BASELINE_SCHEMA,
        "baseline_release": baseline.name,
        "baseline_path": str(baseline),
        "active_pointer": str(root / "dashboard-current"),
        "release_manifest_sha256": baseline_manifest_sha,
        "files": baseline_entries,
        "source_commit_sha": "b" * 40,
    }
    baseline_path = checkpoints / "HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json"
    baseline_path.write_text(json.dumps(baseline_record, sort_keys=True, indent=2) + "\n")
    baseline_path.chmod(0o444)
    pointer = root / "dashboard-current"
    pointer.symlink_to(baseline)
    auth_path = checkpoints / "HES_DASHBOARD_FALLBACK_AUTHORIZATION_v1.json"
    return root, baseline, fallback, baseline_manifest_sha, fallback_manifest_sha, baseline_path, auth_path, pointer


def _write_auth(
    auth_path: Path,
    *,
    baseline: Path,
    baseline_manifest_sha: str,
    fallback: Path,
    fallback_manifest_sha: str,
    now: datetime,
    **overrides,
):
    evidence_path = auth_path.parent / "owner-approval-evidence.txt"
    evidence = (
        "Owner-approved emergency dashboard fallback.\\n"
        "Approval is explicit, scoped to this target, and time limited.\\n"
    )
    evidence_path.write_text(evidence, encoding="utf-8")
    evidence_path.chmod(0o444)
    evidence_sha = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
    auth = {
        "schema": AUTHORIZATION_SCHEMA,
        "status": "APPROVED",
        "authorization_id": "HES-DASH-FALLBACK-TEST-001",
        "reason": "Controlled rollback rehearsal after a documented dashboard health failure.",
        "target_release": fallback.name,
        "target_manifest_sha256": fallback_manifest_sha,
        "source_baseline_release": baseline.name,
        "source_baseline_manifest_sha256": baseline_manifest_sha,
        "created_at_utc": now.isoformat(),
        "expires_at_utc": (now + timedelta(hours=4)).isoformat(),
        "approved_by": "project_owner",
        "approval_ref": "github:issue/608#owner-approval",
        "approval_evidence_path": "docs/checkpoints/owner-approval-evidence.txt",
        "approval_evidence_sha256": evidence_sha,
    }
    auth.update(overrides)
    auth_path.write_text(json.dumps(auth, sort_keys=True, indent=2) + "\n")
    auth_path.chmod(0o444)


def _verify(root, baseline_path, auth_path, now):
    return verify_dashboard_pointer(
        root,
        baseline_record_path=baseline_path,
        authorization_record_path=auth_path,
        expected_owner_uid=os.getuid(),
        now=now,
    )


def test_current_protected_dashboard_baseline_passes_without_fallback_authorization(tmp_path):
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    result = _verify(root, baseline_path, auth_path, datetime(2026, 12, 14, tzinfo=timezone.utc))
    assert result == {
        "status": "OK",
        "mode": "PROTECTED_BASELINE",
        "release_id": baseline.name,
        "manifest_sha256": baseline_sha,
    }
    assert pointer.resolve() == baseline


def test_unapproved_fallback_fails_closed(tmp_path):
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_UNTRUSTED_OR_MISSING"):
        _verify(root, baseline_path, auth_path, datetime(2026, 12, 14, tzinfo=timezone.utc))


def test_exact_immediate_parent_fallback_passes_with_protected_authorization(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    pointer.unlink()
    pointer.symlink_to(fallback)
    result = _verify(root, baseline_path, auth_path, now)
    assert result["status"] == "OK"
    assert result["mode"] == "APPROVED_FALLBACK"
    assert result["release_id"] == fallback.name
    assert result["authorization"]["authorization_id"] == "HES-DASH-FALLBACK-TEST-001"
    assert result["authorization"]["approval_ref"] == "github:issue/608#owner-approval"


def test_expired_fallback_authorization_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now - timedelta(hours=5))
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_EXPIRED_OR_INVALID"):
        _verify(root, baseline_path, auth_path, now)


def test_wrong_source_baseline_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now,
                source_baseline_manifest_sha256="d" * 64)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_SOURCE_MISMATCH"):
        _verify(root, baseline_path, auth_path, now)


def test_wrong_target_manifest_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now,
                target_manifest_sha256="d" * 64)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_TARGET_MISMATCH"):
        _verify(root, baseline_path, auth_path, now)


def test_missing_owner_approval_evidence_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now,
                approval_ref="", approval_evidence_sha256="")
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_FIELDS_MISSING"):
        _verify(root, baseline_path, auth_path, now)


def test_modified_fallback_file_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    (fallback / "web/dashboard.py").write_text("tampered\n")
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="RELEASE_FILE_SIZE_OR_TYPE_MISMATCH|RELEASE_FILE_HASH_MISMATCH"):
        _verify(root, baseline_path, auth_path, now)


def test_group_or_world_writable_authorization_is_untrusted(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    auth_path.chmod(0o664)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_AUTHORIZATION_UNTRUSTED_OR_MISSING"):
        _verify(root, baseline_path, auth_path, now)


def test_fallback_must_be_immediate_parent_of_protected_baseline(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    unrelated, unrelated_sha, _ = _write_release(
        root, "dashboard-unrelated", parent_release="dashboard-older",
        files={"web/dashboard.py": "unrelated\\n"},
    )
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=unrelated, fallback_manifest_sha=unrelated_sha, now=now)
    pointer.unlink()
    pointer.symlink_to(unrelated)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_NOT_IMMEDIATE_PARENT"):
        _verify(root, baseline_path, auth_path, now)


def test_modified_approval_evidence_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    evidence = root / "docs/checkpoints/owner-approval-evidence.txt"
    evidence.chmod(0o644)
    evidence.write_text("changed approval evidence\\n", encoding="utf-8")
    evidence.chmod(0o444)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="FALLBACK_APPROVAL_EVIDENCE_HASH_MISMATCH"):
        _verify(root, baseline_path, auth_path, now)


def test_group_writable_fallback_file_fails_closed(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    protected_file = fallback / "web/dashboard.py"
    protected_file.chmod(0o664)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="RELEASE_FILE_NOT_PROTECTED"):
        _verify(root, baseline_path, auth_path, now)


def test_manifest_rejects_path_traversal(tmp_path):
    now = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
    root, baseline, fallback, baseline_sha, fallback_sha, baseline_path, auth_path, pointer = _fixture(tmp_path)
    manifest_path = fallback / "HES_RELEASE_MANIFEST_v1.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"][0]["path"] = "../outside.txt"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    fallback_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    _write_auth(auth_path, baseline=baseline, baseline_manifest_sha=baseline_sha,
                fallback=fallback, fallback_manifest_sha=fallback_sha, now=now)
    pointer.unlink()
    pointer.symlink_to(fallback)
    with pytest.raises(DashboardReleaseGuardError, match="RELEASE_FILE_PATH_INVALID"):
        _verify(root, baseline_path, auth_path, now)
