import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.ops import hes_restic_restore_drill_v1 as drill


def test_restore_space_preflight_uses_full_snapshot_size_and_safety_margin(tmp_path, monkeypatch):
    monkeypatch.setattr(drill.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps({"total_size": 10_000})))
    monkeypatch.setattr(drill.shutil, "disk_usage", lambda p: SimpleNamespace(total=50_000, used=20_000, free=20_000))
    result = drill.restore_space_preflight("snapshot-a", tmp_path, safety_margin_bytes=2_000, safety_margin_percent=10)
    assert result["status"] == "PASS"
    assert result["restore_size_bytes"] == 10_000
    assert result["safety_margin_bytes"] == 2_000
    assert result["required_free_bytes"] == 12_000
    assert result["available_free_bytes"] == 20_000
    assert result["estimate_scope"] == "FULL_SNAPSHOT_CONSERVATIVE_UPPER_BOUND"


def test_restore_space_preflight_defers_before_restore_when_space_is_short(tmp_path, monkeypatch):
    monkeypatch.setattr(drill.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps({"total_size": 10_000})))
    monkeypatch.setattr(drill.shutil, "disk_usage", lambda p: SimpleNamespace(total=50_000, used=20_000, free=11_999))
    result = drill.restore_space_preflight("snapshot-a", tmp_path, safety_margin_bytes=2_000, safety_margin_percent=10)
    assert result["status"] == "DEFERRED_INSUFFICIENT_SPACE"
    assert result["required_free_bytes"] == 12_000


def test_run_drill_does_not_create_temp_restore_when_preflight_defers(tmp_path, monkeypatch):
    monkeypatch.setattr(drill, "restore_space_preflight", lambda *a, **k: {
        "status": "DEFERRED_INSUFFICIENT_SPACE", "required_free_bytes": 12_000, "available_free_bytes": 11_999
    })
    monkeypatch.setattr(drill.tempfile, "mkdtemp", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not create temp dir")))
    args = SimpleNamespace(snapshot_id="snapshot-a", temp_parent=str(tmp_path), safety_margin_bytes=2000,
                           safety_margin_percent=10, evidence_sample="/missing", active_release="/opt/active",
                           rollback_release="/opt/rollback", dashboard_release="/opt/dashboard",
                           strategy_ref="refs/heads/example", strategy_commit="a"*40, marker=str(tmp_path/"marker"))
    with pytest.raises(drill.InsufficientRestoreSpace):
        drill.run_drill(args)
    assert not (tmp_path / "marker").exists()


def test_recovery_helper_verification_is_snapshot_local_not_live_byte_comparison(tmp_path, monkeypatch):
    restored = tmp_path / "restore"
    helper = Path("/usr/local/sbin/hes-helper")
    monkeypatch.setattr(drill, "IMMUTABLE_RECOVERY_HELPER_ROOTS", (helper,))
    target = restored / "usr/local/sbin/hes-helper"
    target.parent.mkdir(parents=True)
    target.write_text("# helper version from the older snapshot\n", encoding="utf-8")

    # The current/live helper may legitimately have changed after this snapshot.
    current_live_helper = "# current helper version, newer than snapshot\n"
    assert current_live_helper != target.read_text(encoding="utf-8")
    result = drill.verify_recovery_helpers(restored)

    assert len(result) == 1
    assert result[0]["path"] == "usr/local/sbin/hes-helper"
    assert result[0]["sha256"] == drill.sha256_file(target)
    assert result[0]["integrity_basis"] == "RESTIC_VERIFIED_SNAPSHOT_CONTENT"


def test_recovery_helper_roots_exclude_mutable_ledgers_and_host_account_databases():
    immutable = {p.as_posix() for p in drill.IMMUTABLE_RECOVERY_HELPER_ROOTS}
    mutable = {p.as_posix() for p in drill.MUTABLE_RUNTIME_STATE_ROOTS}
    account = {p.as_posix() for p in drill.HOST_ACCOUNT_STATE_FILES}

    assert immutable.isdisjoint(mutable)
    assert immutable.isdisjoint(account)
    assert "/var/lib/hes-gateio-1m-integrity" in mutable
    assert "/etc/passwd" in account


def test_mutable_runtime_state_accepts_older_valid_append_only_jsonl(tmp_path):
    restored = tmp_path / "restore"
    state_root = Path("/var/lib/test-ledger")
    ledger = restored / state_root.relative_to("/")
    ledger.mkdir(parents=True)
    (ledger / "observations.jsonl").write_text(
        '{"event_id":"old-1","value":1}\n{"event_id":"old-2","value":2}\n',
        encoding="utf-8",
    )
    for rel in drill.HOST_ACCOUNT_STATE_FILES:
        target = restored / rel.relative_to("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("restored-account-state\n", encoding="utf-8")

    result = drill.verify_mutable_runtime_state(restored, state_roots=(state_root,))

    assert result["roots_verified"] == 1
    assert result["jsonl_files_verified"] == 1
    assert result["jsonl_rows_parsed"] == 2
    assert result["host_account_files_verified"] == len(drill.HOST_ACCOUNT_STATE_FILES)
    assert result["comparison_to_current_live_state"] == "NOT_PERFORMED_BY_DESIGN"


def test_mutable_runtime_state_rejects_corrupt_restored_jsonl(tmp_path):
    restored = tmp_path / "restore"
    state_root = Path("/var/lib/test-ledger")
    ledger = restored / state_root.relative_to("/")
    ledger.mkdir(parents=True)
    (ledger / "observations.jsonl").write_text('{"valid":true}\nnot-json\n', encoding="utf-8")
    for rel in drill.HOST_ACCOUNT_STATE_FILES:
        target = restored / rel.relative_to("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("restored-account-state\n", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid restored JSONL"):
        drill.verify_mutable_runtime_state(restored, state_roots=(state_root,))
