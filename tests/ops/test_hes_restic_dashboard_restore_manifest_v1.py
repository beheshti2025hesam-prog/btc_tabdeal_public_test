import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from scripts.ops import hes_restic_restore_drill_v1 as drill


def dashboard_fixture(tmp_path, *, bad_commit=False, bad_baseline_hash=False, bad_release_id=False):
    repo = tmp_path / "restore" / "opt" / "hes-trade-agent"
    repo.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "HES Test"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "hes-test@example.invalid"], check=True)
    (repo / "anchor.txt").write_text("immutable source commit\\n")
    subprocess.run(["git", "-C", str(repo), "add", "anchor.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "fixture"], check=True, capture_output=True)
    commit = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()

    alias = "hes-dashboard-forward-test-v1"
    release = repo / "releases" / alias
    release.mkdir(parents=True)
    content = b"dashboard fixture\\n"
    (release / "index.html").write_bytes(content)
    entry = {
        "path": "index.html",
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    manifest = {
        "schema": "hes_dashboard_release_manifest_v1",
        "release_id": "wrong-release" if bad_release_id else alias,
        "commit_sha": ("f" * 39) if bad_commit else commit[:39],
        "file_count": 1,
        "files": [{"path": entry["path"], "sha256": entry["sha256"], "size_bytes": entry["size_bytes"]}],
    }
    manifest_path = release / "HES_RELEASE_MANIFEST_v1.json"
    manifest_bytes = (json.dumps(manifest, sort_keys=True) + "\\n").encode()
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    manifest_path.with_suffix(".sha256").write_text(manifest_sha + "  HES_RELEASE_MANIFEST_v1.json\\n")

    baseline_dir = repo / "docs" / "checkpoints"
    baseline_dir.mkdir(parents=True)
    baseline = {
        "schema": "hes_dashboard_protected_baseline_v1",
        "baseline_release": alias,
        "baseline_path": f"/opt/hes-trade-agent/releases/{alias}",
        "release_manifest_sha256": ("0" * 64) if bad_baseline_hash else manifest_sha,
        "files": [entry],
    }
    (baseline_dir / "HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json").write_text(json.dumps(baseline))
    return release


def test_named_dashboard_uses_embedded_identity_and_resolves_short_git_commit(tmp_path):
    release = dashboard_fixture(tmp_path)
    result = drill.verify_release_manifest(release, dashboard_baseline=True)
    manifest = json.loads((release / "HES_RELEASE_MANIFEST_v1.json").read_text())
    assert result["files_verified"] == 1
    assert result["dashboard_release_id"] == release.name
    assert len(result["commit_sha"]) == 40
    assert result["commit_sha"].startswith(manifest["commit_sha"])


def test_named_dashboard_rejects_baseline_not_bound_to_exact_manifest(tmp_path):
    release = dashboard_fixture(tmp_path, bad_baseline_hash=True)
    with pytest.raises(ValueError, match="does not bind the exact release manifest"):
        drill.verify_release_manifest(release, dashboard_baseline=True)


def test_named_dashboard_rejects_wrong_embedded_release_identity(tmp_path):
    release = dashboard_fixture(tmp_path, bad_release_id=True)
    with pytest.raises(ValueError, match="dashboard release identity mismatch"):
        drill.verify_release_manifest(release, dashboard_baseline=True)


def test_named_dashboard_rejects_unresolvable_commit_prefix(tmp_path):
    release = dashboard_fixture(tmp_path, bad_commit=True)
    with pytest.raises(ValueError, match="source commit prefix"):
        drill.verify_release_manifest(release, dashboard_baseline=True)
