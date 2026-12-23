from datetime import datetime, timezone
from unittest.mock import patch

from scripts.ops.hes_smart_cleanup_manager_v1 import build_manager_report


def _audit(items=None):
    rows = []
    for raw in items or []:
        row = dict(raw)
        path = str(row.get("path", ""))
        logical = int(row.get("logical_allocated_bytes", row.get("allocated_bytes", 0)))
        unique = int(row.get("unique_allocated_bytes", logical))
        scope = row.get("ownership_scope")
        if scope is None:
            if path.startswith("/opt/hes-trade-agent/"):
                scope = "HES_PROJECT"
            elif path.startswith("/srv/hes-evidence/"):
                scope = "HES_EVIDENCE"
            elif path.startswith("/var/backups/hes-trade-agent/"):
                scope = "HES_BACKUP"
            elif path.startswith(("/tmp/", "/var/tmp/")):
                scope = "HES_TEMP"
            elif path.startswith(("/var/lib/hes-", "/var/log/hes-", "/var/cache/hes-")):
                scope = "HES_RUNTIME"
            else:
                scope = "OTHER"
        row.update({
            "allocated_bytes": int(row.get("allocated_bytes", logical)),
            "logical_allocated_bytes": logical,
            "unique_allocated_bytes": unique,
            "shared_inode_path_bytes": int(row.get("shared_inode_path_bytes", logical - unique)),
            "ownership_scope": scope,
            "scan_errors": int(row.get("scan_errors", 0)),
        })
        rows.append(row)
    return {
        "schema": "hes_data_lifecycle_audit_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY_DRY_RUN",
        "disk": {"total_bytes": 1000, "used_bytes": 800, "free_bytes": 200, "free_percent": 20},
        "worktree_registry": {"repo_root": "/opt/hes-trade-agent", "paths": ["/opt/hes-trade-agent", "/opt/hes-trade-agent/.worktrees/example"]},
        "scan_summary": {
            "item_count": len(rows),
            "scan_errors": sum(int(row.get("scan_errors", 0)) for row in rows),
            "logical_allocated_bytes": sum(int(row["logical_allocated_bytes"]) for row in rows),
            "unique_allocated_bytes": sum(int(row["unique_allocated_bytes"]) for row in rows),
            "shared_inode_path_bytes": sum(int(row["shared_inode_path_bytes"]) for row in rows),
            "unclassified_temp_items": sum(row["ownership_scope"] == "UNCLASSIFIED_TEMP" for row in rows),
            "unclassified_temp_bytes": sum(int(row["unique_allocated_bytes"]) for row in rows if row["ownership_scope"] == "UNCLASSIFIED_TEMP"),
            "missing_roots": [],
            "global_inode_dedup": True,
        },
        "items": rows,
    }


def _build_report(audit, **kwargs):
    kwargs.setdefault("scheduled_refs", [])
    kwargs.setdefault("scheduled_errors", 0)
    return build_manager_report(audit, **kwargs)


def test_unknown_and_protected_items_are_keep_and_never_deleted():
    report = _build_report(
        _audit([
            {"path": "/srv/hes-evidence", "classification": "KEEP_EVIDENCE", "allocated_bytes": 10},
            {"path": "/opt/unknown", "classification": "KEEP_UNKNOWN", "allocated_bytes": 20},
        ]),
        proc_refs=[], proc_errors=0,
        unit_refs=[], unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert [x["decision"] for x in report["items"]] == ["KEEP", "KEEP"]
    assert report["summary"]["delete_authorized"] == 0
    assert report["recovery_gate"]["cleanup_authorization"] is False


def test_open_process_reference_blocks_review_candidate():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE", "allocated_bytes": 10}]),
        proc_refs=[{"pid": 42, "comm": "worker", "kind": "fd", "path": "/tmp/cache-x/blob"}],
        proc_errors=0, unit_refs=[], unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    row = report["items"][0]
    assert row["dependency_status"] == "BLOCKED_REFERENCED"
    assert row["decision"] == "KEEP"


def test_registered_worktree_and_active_release_are_protected():
    report = _build_report(
        _audit([
            {"path": "/opt/hes-trade-agent/.worktrees/example", "classification": "REVIEW_STALE_TEMP"},
            {"path": "/opt/hes-trade-agent/releases", "classification": "KEEP_PROTECTED"},
        ]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["registered_worktree_related"] is True
    assert report["items"][0]["decision"] == "KEEP"
    assert report["items"][1]["decision"] == "KEEP"


def test_dependency_scan_error_fails_closed():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=1, unit_refs=[], unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "UNKNOWN_FAIL_CLOSED"
    assert report["items"][0]["decision"] == "KEEP"


def test_no_live_reference_still_means_review_only_not_delete():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0, active_targets=[], pointer_errors=[],
        backup_status={"local_latest_sidecar_verified": True, "offsite_latest_sidecar_verified": True,
                       "dropbox_remote_latest": {"size_bytes": 10}, "dropbox_quota": {"free_bytes": 10}},
    )
    assert report["items"][0]["dependency_status"] == "NO_LIVE_REFERENCE_OBSERVED"
    assert report["items"][0]["decision"] == "REVIEW_ONLY"
    assert report["summary"]["delete_authorized"] == 0
    assert report["recovery_gate"]["full_restore_gate"] == "BLOCKED_NOT_PROVEN"


def test_disk_pressure_thresholds():
    audit = _audit([])
    audit["disk"]["free_percent"] = 8
    report = _build_report(audit, proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0, backup_status={})
    assert report["disk_capacity"]["pressure"] == "CRITICAL"


def test_backup_integrity_gate_requires_remote_hash_and_size_match():
    backup = {
        "local_latest_sidecar_verified": True,
        "local_evidence_store_covered": True,
        "offsite_latest_sidecar_verified": True,
        "offsite_evidence_store_covered": True,
        "remote_hash_check": "NOT_RUN",
        "offsite_latest": {"size_bytes": 100},
        "dropbox_remote_latest": {"size_bytes": 100},
        "dropbox_quota": {"free_bytes": 500},
        "dropbox_quota_guard": "PASS",
    }
    report = _build_report(_audit([]), proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                                  backup_status=backup)
    assert report["recovery_gate"]["backup_integrity_gate"] == "INCOMPLETE"
    backup["remote_hash_check"] = "PASS"
    report = _build_report(_audit([]), proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                                  backup_status=backup)
    assert report["recovery_gate"]["backup_integrity_gate"] == "PASS"



def test_active_release_target_blocks_candidate_even_if_classified_review():
    report = _build_report(
        _audit([{"path": "/opt/hes-trade-agent/releases/f5-active", "classification": "REVIEW_STALE_TEMP"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0, backup_status={},
        active_targets=["/opt/hes-trade-agent/releases/f5-active"], pointer_errors=[],
    )
    assert report["items"][0]["active_or_rollback_release_related"] is True
    assert report["items"][0]["decision"] == "KEEP"


def test_unresolved_release_pointer_fails_closed():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0, backup_status={},
        active_targets=[], pointer_errors=["pointer_unresolved"],
    )
    assert report["items"][0]["dependency_status"] == "UNKNOWN_FAIL_CLOSED"
    assert report["items"][0]["decision"] == "KEEP"


def test_systemd_cache_and_state_directories_expand_to_paths():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _expand_systemd_path_reference

    cache = _expand_systemd_path_reference("example.service", "CacheDirectory", "hes-cache another-cache")
    state = _expand_systemd_path_reference("example.service", "StateDirectory", "hes-state:hes-user")
    assert {row["value"] for row in cache if row["property"].endswith("_resolved")} == {
        "/var/cache/hes-cache", "/var/cache/another-cache"
    }
    assert any(row["value"] == "/var/lib/hes-state" for row in state)



def test_uninstantiated_systemd_templates_are_not_queried():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _is_concrete_systemd_unit

    assert _is_concrete_systemd_unit("hes-worker@instance.service") is True
    assert _is_concrete_systemd_unit("getty@.service") is False
    assert _is_concrete_systemd_unit("hes-cleanup@.timer") is False


def test_systemd_directory_reference_blocks_review_candidate():
    report = _build_report(
        _audit([{"path": "/var/cache/hes-cache", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=0,
        unit_refs=[{"unit": "hes-worker.service", "property": "CacheDirectory_resolved", "value": "/var/cache/hes-cache"}],
        unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "BLOCKED_REFERENCED"
    assert report["items"][0]["decision"] == "KEEP"


def test_unverified_worktree_registry_fails_closed():
    audit = _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}])
    audit["worktree_registry"]["error"] = "git_worktree_list_failed"
    report = _build_report(audit, proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                                  backup_status={}, active_targets=[], pointer_errors=[])
    assert report["source_audit_gate"]["status"] == "FAIL_CLOSED"
    assert report["items"][0]["dependency_status"] == "UNKNOWN_FAIL_CLOSED"
    assert report["items"][0]["decision"] == "KEEP"


def test_stale_source_audit_fails_closed():
    audit = _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}])
    audit["generated_at"] = "2026-11-11T00:00:00+00:00"
    report = _build_report(audit, now=datetime(2026, 11, 12, tzinfo=timezone.utc),
                                  proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                                  backup_status={}, active_targets=[], pointer_errors=[])
    assert "source_audit_stale_or_future_dated" in report["source_audit_gate"]["errors"]
    assert report["items"][0]["decision"] == "KEEP"


def test_wrong_source_schema_fails_closed():
    audit = _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}])
    audit["schema"] = "unexpected"
    report = _build_report(audit, proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                                  backup_status={}, active_targets=[], pointer_errors=[])
    assert "unexpected_source_audit_schema" in report["source_audit_gate"]["errors"]
    assert report["items"][0]["decision"] == "KEEP"


def test_systemd_environment_file_reference_blocks_candidate():
    report = _build_report(
        _audit([{"path": "/etc/default/hes-worker", "classification": "REVIEW_STALE_TEMP"}]),
        proc_refs=[], proc_errors=0,
        unit_refs=[{"unit": "hes-worker.service", "property": "EnvironmentFiles", "value": "-/etc/default/hes-worker"}],
        unit_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "BLOCKED_REFERENCED"
    assert report["items"][0]["decision"] == "KEEP"


def test_cron_reference_blocks_review_candidate():
    report = _build_report(
        _audit([{"path": "/opt/hes-trade-agent/data/important.csv", "classification": "REVIEW_STALE_TEMP"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        scheduled_refs=[{"unit": "/etc/cron.d/job", "property": "cron", "value": "python /opt/hes-trade-agent/data/important.csv"}],
        scheduled_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "BLOCKED_REFERENCED"
    assert report["items"][0]["decision"] == "KEEP"


def test_enabled_user_systemd_reference_blocks_review_candidate():
    report = _build_report(
        _audit([{"path": "/home/alice/.cache/hes", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        scheduled_refs=[{"unit": "/etc/systemd/user/foo.service", "property": "enabled_user_systemd_unit",
                         "value": "WorkingDirectory=/home/alice/.cache/hes"}],
        scheduled_errors=0, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "BLOCKED_REFERENCED"
    assert report["items"][0]["decision"] == "KEEP"


def test_scheduled_job_scan_error_fails_closed():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        scheduled_refs=[], scheduled_errors=1, backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["dependency_status"] == "UNKNOWN_FAIL_CLOSED"
    assert report["items"][0]["decision"] == "KEEP"


def test_unknown_classification_fails_closed_to_keep():
    report = _build_report(
        _audit([{"path": "/tmp/cache-x", "classification": "DELETE_ME"}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        backup_status={}, active_targets=[], pointer_errors=[],
    )
    assert report["items"][0]["decision"] == "KEEP"
    assert report["items"][0]["automatic_action"] == "NONE"


def test_relative_worktree_registry_path_fails_closed():
    audit = _audit([{"path": "/tmp/cache-x", "classification": "REVIEW_REGENERABLE_CACHE"}])
    audit["worktree_registry"]["paths"] = ["relative/worktree"]
    report = _build_report(audit, proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                           backup_status={}, active_targets=[], pointer_errors=[])
    assert "worktree_registry_paths_invalid" in report["source_audit_gate"]["errors"]
    assert report["items"][0]["decision"] == "KEEP"



def test_cron_symlink_target_is_inventoried(tmp_path):
    from scripts.ops.hes_smart_cleanup_manager_v1 import _register_scheduled_file

    target = tmp_path / "job-target.sh"
    target.write_text("#!/bin/sh\necho /opt/hes-trade-agent/data/important.csv\n")
    cron_dir = tmp_path / "cron.daily"
    cron_dir.mkdir()
    link = cron_dir / "job"
    link.symlink_to(target)
    files = {}
    refs = []
    errors = _register_scheduled_file(link, "cron", None, None, files, refs)

    assert errors == 0
    assert target in files
    assert any(row["property"] == "cron_symlink_path" and row["value"] == str(link) for row in refs)
    assert any(row["property"] == "cron_symlink_target" and row["value"] == str(target) for row in refs)


def test_dangling_cron_symlink_fails_closed(tmp_path):
    from scripts.ops.hes_smart_cleanup_manager_v1 import _register_scheduled_file

    link = tmp_path / "dangling-job"
    link.symlink_to(tmp_path / "missing-target")
    files = {}
    refs = []
    errors = _register_scheduled_file(link, "cron", None, None, files, refs)

    assert errors == 1
    assert any(row["property"] == "cron_unresolved_path" for row in refs)


def test_systemd_path_match_parses_quoted_paths_with_spaces():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    path = "/var/cache/hes agent/cache.bin"
    refs = [{"unit": "hes-agent.service", "property": "ExecStart", "value": f'/usr/bin/python3 "{path}"'}]
    matches = _matches_unit(path, refs)
    assert len(matches) == 1
    assert matches[0]["match_reason"] == "NORMALIZED_PATH_TOKEN_MATCH"


def test_systemd_path_match_decodes_hex_escaped_spaces():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    path = "/var/cache/hes agent/cache.bin"
    refs = [{"unit": "hes-agent.service", "property": "ExecStart", "value": r"/usr/bin/python3 /var/cache/hes\x20agent/cache.bin"}]
    matches = _matches_unit(path, refs)
    assert len(matches) == 1
    assert matches[0]["match_reason"] == "NORMALIZED_PATH_TOKEN_MATCH"


def test_unresolved_environment_path_fails_closed_for_candidate():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    refs = [{"unit": "hes-agent.service", "property": "ExecStart", "value": "/usr/bin/python3 ${HES_CACHE_ROOT}/job.py"}]
    matches = _matches_unit("/var/cache/hes-agent", refs)
    assert len(matches) == 1
    assert matches[0]["match_reason"] == "UNPARSED_PATH_DECLARATION_FAIL_CLOSED"


def test_active_user_manager_without_bus_fails_closed(monkeypatch, tmp_path):
    from pathlib import Path
    from types import SimpleNamespace
    from scripts.ops import hes_smart_cleanup_manager_v1 as manager

    def fake_run(command, **kwargs):
        if command[:2] == ["loginctl", "list-users"]:
            return SimpleNamespace(returncode=0, stdout="1000 alice -\n")
        if command[:2] == ["systemctl", "list-units"]:
            return SimpleNamespace(returncode=0, stdout="")
        if command[:2] == ["loginctl", "show-user"]:
            return SimpleNamespace(returncode=0, stdout="State=active\nLinger=no\nRuntimePath=/run/user/1000\n")
        raise AssertionError(command)

    monkeypatch.setattr(manager.subprocess, "run", fake_run)
    monkeypatch.setattr(Path, "exists", lambda self: False)
    isolated_linger = tmp_path / "linger"
    isolated_linger.mkdir()
    refs, errors = manager._user_systemd_runtime_references(linger_dir=isolated_linger)
    assert refs == []
    assert errors == 1


def test_active_user_manager_units_are_queried(monkeypatch, tmp_path):
    from pathlib import Path
    from types import SimpleNamespace
    from scripts.ops import hes_smart_cleanup_manager_v1 as manager

    def fake_run(command, **kwargs):
        if command[:2] == ["loginctl", "list-users"]:
            return SimpleNamespace(returncode=0, stdout="1000 alice -\n")
        if command[:2] == ["systemctl", "list-units"]:
            return SimpleNamespace(returncode=0, stdout="")
        if command[:2] == ["loginctl", "show-user"]:
            return SimpleNamespace(returncode=0, stdout="State=active\nLinger=no\nRuntimePath=/run/user/1000\n")
        if command[0] == "runuser" and "list-units" in command:
            return SimpleNamespace(returncode=0, stdout="hes-user.service loaded active running User HES service\n")
        if command[0] == "runuser" and "list-unit-files" in command:
            return SimpleNamespace(returncode=0, stdout="hes-user.service enabled enabled\n")
        if command[0] == "runuser" and "show" in command:
            return SimpleNamespace(returncode=0, stdout="WorkingDirectory=/var/cache/hes-user\nExecStart={ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 /var/cache/hes-user/job.py ; }\n")
        raise AssertionError(command)

    original_exists = Path.exists
    monkeypatch.setattr(manager.subprocess, "run", fake_run)
    monkeypatch.setattr(Path, "exists", lambda self: True if str(self) == "/run/user/1000/bus" else original_exists(self))
    isolated_linger = tmp_path / "linger"
    isolated_linger.mkdir()
    refs, errors = manager._user_systemd_runtime_references(linger_dir=isolated_linger)
    assert errors == 0
    assert any(row["unit"] == "alice:hes-user.service" and row["property"] == "WorkingDirectory" for row in refs)



def test_generic_root_context_does_not_reference_every_candidate():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    refs = [
        {"unit": "generic.service", "property": "WorkingDirectory", "value": "/"},
        {"unit": "/etc/crontab", "property": "cron", "value": "cd /"},
        {"unit": "tmpfiles.conf", "property": "system_maintenance_config", "value": "q /var 0755 - - -"},
    ]
    assert _matches_unit("/var/backups/hes-trade-agent/offsite-staging", refs) == []


def test_explicit_cache_directory_access_blocks_nested_candidate():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    refs = [{"unit": "hes-agent.service", "property": "CacheDirectory_resolved", "value": "/var/cache/hes-agent"}]
    matches = _matches_unit("/var/cache/hes-agent/state/cache.db", refs)
    assert len(matches) == 1


def test_mount_requirement_does_not_claim_every_child_file():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    refs = [{"unit": "tmp.service", "property": "RequiresMountsFor", "value": "/var/tmp"}]
    assert _matches_unit("/var/tmp/old-candidate", refs) == []


def test_systemd_runtime_glob_is_scoped_to_stable_prefix():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _matches_unit

    refs = [{"unit": "systemd-tmpfiles", "property": "system_maintenance_config", "value": "x /tmp/systemd-private-%b-*"}]
    assert len(_matches_unit("/tmp/systemd-private-abc123", refs)) == 1
    assert _matches_unit("/tmp/hes-unrelated", refs) == []


def test_linger_registry_discovers_user_manager_without_interactive_logind_session(tmp_path):
    from types import SimpleNamespace
    from scripts.ops import hes_smart_cleanup_manager_v1 as manager

    linger_dir = tmp_path / "linger"
    linger_dir.mkdir()
    (linger_dir / "alice").touch()
    runtime = tmp_path / "run/user/1001"
    runtime.mkdir(parents=True)
    (runtime / "bus").touch()
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[:2] == ["loginctl", "list-users"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[:2] == ["systemctl", "list-units"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[:2] == ["loginctl", "show-user"]:
            return SimpleNamespace(returncode=0, stdout=f"State=active\nLinger=yes\nRuntimePath={runtime}\n", stderr="")
        if command[0] == "runuser":
            if "show" in command:
                return SimpleNamespace(returncode=0, stdout="WorkingDirectory=/home/alice/.cache/hes\n", stderr="")
            if "--type=service" in command and "list-units" in command:
                return SimpleNamespace(returncode=0, stdout="hes-user-agent.service loaded active running\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(command)

    with patch.object(manager.subprocess, "run", side_effect=fake_run), patch.object(
        manager.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=1001, pw_name="alice")
    ):
        refs, errors = manager._user_systemd_runtime_references(linger_dir=linger_dir)

    assert errors == 0
    assert any(command[:2] == ["loginctl", "show-user"] and command[2] == "alice" for command in calls)
    assert any(row["value"] == "/home/alice/.cache/hes" for row in refs)


def test_active_user_at_service_discovers_manager_missing_from_logind_list(tmp_path):
    from types import SimpleNamespace
    from scripts.ops import hes_smart_cleanup_manager_v1 as manager

    linger_dir = tmp_path / "linger"
    linger_dir.mkdir()
    runtime = tmp_path / "run/user/1002"
    runtime.mkdir(parents=True)
    (runtime / "bus").touch()
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[:2] == ["loginctl", "list-users"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[:2] == ["systemctl", "list-units"]:
            return SimpleNamespace(returncode=0, stdout="user@1002.service loaded active running\n", stderr="")
        if command[:2] == ["loginctl", "show-user"]:
            return SimpleNamespace(returncode=0, stdout=f"State=active\nLinger=no\nRuntimePath={runtime}\n", stderr="")
        if command[0] == "runuser":
            if "show" in command:
                return SimpleNamespace(returncode=0, stdout="WorkingDirectory=/home/bob/.cache/hes\n", stderr="")
            if "--type=service" in command and "list-units" in command:
                return SimpleNamespace(returncode=0, stdout="hes-user-worker.service loaded active running\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(command)

    with patch.object(manager.subprocess, "run", side_effect=fake_run), patch.object(
        manager.pwd, "getpwuid", return_value=SimpleNamespace(pw_uid=1002, pw_name="bob")
    ):
        refs, errors = manager._user_systemd_runtime_references(linger_dir=linger_dir)

    assert errors == 0
    assert any(command[:2] == ["loginctl", "show-user"] and command[2] == "bob" for command in calls)
    assert any(row["value"] == "/home/bob/.cache/hes" for row in refs)


def test_linger_registry_symlink_entry_fails_closed(tmp_path):
    from types import SimpleNamespace
    from scripts.ops import hes_smart_cleanup_manager_v1 as manager

    linger_dir = tmp_path / "linger"
    linger_dir.mkdir()
    target = tmp_path / "alice-target"
    target.touch()
    (linger_dir / "alice").symlink_to(target)

    def fake_run(command, **kwargs):
        if command[:2] == ["loginctl", "list-users"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[:2] == ["systemctl", "list-units"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(command)

    with patch.object(manager.subprocess, "run", side_effect=fake_run):
        refs, errors = manager._user_systemd_runtime_references(linger_dir=linger_dir)

    assert errors == 1
    assert any(row["property"] == "linger_entry_unexpected_type" for row in refs)


def test_full_snapshot_selector_ignores_partial_and_future_snapshots():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _select_latest_full_snapshot
    from datetime import timedelta
    now = datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc)
    roots = [f"/root/{i}" for i in range(41)] + ["/opt/hes-trade-agent", "/srv/hes-evidence"]
    older = {"id": "older", "hostname": "hes-vps-recovery-v1", "tags": ["hes-full-recovery-v1"],
             "paths": roots, "time": (now - timedelta(hours=1)).isoformat()}
    partial = {**older, "id": "partial", "paths": ["/srv/hes-evidence"],
               "time": (now + timedelta(minutes=1)).isoformat()}
    future = {**older, "id": "future", "time": (now + timedelta(minutes=10)).isoformat()}
    latest = {**older, "id": "latest", "time": (now - timedelta(minutes=2)).isoformat()}
    chosen = _select_latest_full_snapshot([older, partial, future, latest], now=now)
    assert chosen is not None and chosen["id"] == "latest"


def test_restic_backup_gate_requires_evidence_coverage_hash_match_and_quota():
    backup = {
        "backup_backend": "restic",
        "local_latest_sidecar_verified": True,
        "local_evidence_store_covered": True,
        "offsite_latest_sidecar_verified": True,
        "offsite_evidence_store_covered": True,
        "remote_hash_check": "PASS",
        "offsite_latest": {"size_bytes": 1000},
        "dropbox_remote_latest": {"size_bytes": 1000},
        "dropbox_quota": {"free_bytes": 300 * 1024 * 1024},
        "dropbox_quota_guard": "PASS",
        "latest_full_restore_matches": False,
    }
    report = _build_report(_audit([]), proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                           backup_status=backup, active_targets=[], pointer_errors=[])
    assert report["recovery_gate"]["backup_integrity_gate"] == "PASS"
    assert report["recovery_gate"]["archive_restore_gate"] == "STALE_OR_NOT_PROVEN"
    assert report["recovery_gate"]["replacement_host_restore_gate"] == "NOT_PROVEN"
    assert report["recovery_gate"]["full_restore_gate"] == "BLOCKED_NOT_PROVEN"
    assert report["recovery_gate"]["cleanup_authorization"] is False
    backup["dropbox_quota_guard"] = "BLOCKED_INSUFFICIENT_CAPACITY"
    report = _build_report(_audit([]), proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
                           backup_status=backup, active_targets=[], pointer_errors=[])
    assert report["recovery_gate"]["backup_integrity_gate"] == "INCOMPLETE"


def test_physical_inode_accounting_fields_are_preserved_through_cleanup_manager():
    report = _build_report(
        _audit([{
            "path": "/tmp/cache-x", "classification": "REVIEW_TEMP", "allocated_bytes": 100,
            "logical_allocated_bytes": 100, "unique_allocated_bytes": 60,
            "shared_inode_path_bytes": 40, "ownership_scope": "HES_TEMP", "scan_errors": 0,
        }]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        backup_status={}, active_targets=[], pointer_errors=[],
    )
    row = report["items"][0]
    assert row["logical_allocated_bytes"] == 100
    assert row["unique_allocated_bytes"] == 60
    assert row["shared_inode_path_bytes"] == 40
    assert row["ownership_scope"] == "HES_TEMP"
    assert row["scan_errors"] == 0
    assert report["source_audit_gate"]["status"] == "PASS"


def test_primary_repo_root_does_not_block_unrelated_project_children():
    report = _build_report(
        _audit([{"path": "/opt/hes-trade-agent/releases", "classification": "REVIEW_TEMP", "allocated_bytes": 10}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        backup_status={}, active_targets=[], pointer_errors=[],
    )
    row = report["items"][0]
    assert row["registered_worktree_related"] is False
    assert row["dependency_status"] == "NO_LIVE_REFERENCE_OBSERVED"
    assert row["decision"] == "REVIEW_ONLY"


def test_parent_of_registered_child_worktree_remains_blocked():
    report = _build_report(
        _audit([{"path": "/opt/hes-trade-agent/.worktrees", "classification": "REVIEW_TEMP", "allocated_bytes": 10}]),
        proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        backup_status={}, active_targets=[], pointer_errors=[],
    )
    row = report["items"][0]
    assert row["registered_worktree_related"] is True
    assert row["dependency_status"] == "BLOCKED_REFERENCED"
    assert row["decision"] == "KEEP"



def test_snapshot_selector_uses_exact_manifest_scope_instead_of_fixed_root_count():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _select_latest_full_snapshot
    from datetime import timedelta

    now = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)
    expected = {f"/root/{i}" for i in range(58)} | {
        "/opt/hes-trade-agent", "/srv/hes-evidence"
    }
    exact = {
        "id": "exact-60-roots", "hostname": "hes-vps-recovery-v1",
        "tags": ["hes-full-recovery-v1"], "paths": sorted(expected),
        "time": (now - timedelta(minutes=5)).isoformat(),
    }
    stale_43 = {
        **exact, "id": "stale-43-roots",
        "paths": sorted({f"/root/{i}" for i in range(41)} | {
            "/opt/hes-trade-agent", "/srv/hes-evidence"
        }),
    }
    future = {**exact, "id": "future", "time": (now + timedelta(minutes=10)).isoformat()}

    chosen = _select_latest_full_snapshot(
        [stale_43, future, exact], expected_paths=expected, now=now
    )
    assert chosen is not None
    assert chosen["id"] == "exact-60-roots"


def test_scope_manifest_loader_fails_closed_on_bad_count_or_missing_required_root(tmp_path):
    import json
    from scripts.ops.hes_smart_cleanup_manager_v1 import _load_expected_backup_scope

    scope = {
        "schema": "hes_restic_backup_scope_v1",
        "host": "hes-vps-recovery-v1",
        "tag": "hes-full-recovery-v1",
        "paths": ["/opt/hes-trade-agent", "/srv/hes-evidence", "/opt/hes-trade-agent/releases/current"],
        "path_count": 3,
        "release_targets": ["/opt/hes-trade-agent/releases/current"],
    }
    path = tmp_path / "scope.json"
    path.write_text(json.dumps(scope))
    loaded = _load_expected_backup_scope(path)
    assert loaded is not None
    assert loaded["path_count"] == 3

    scope["path_count"] = 4
    path.write_text(json.dumps(scope))
    assert _load_expected_backup_scope(path) is None

    scope["path_count"] = 2
    scope["paths"] = ["/opt/hes-trade-agent", "/opt/hes-trade-agent/releases/current"]
    path.write_text(json.dumps(scope))
    assert _load_expected_backup_scope(path) is None


def test_same_vps_restic_never_counts_as_offsite_or_local_space_reclaimed():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _classify_backup_locality

    state = _classify_backup_locality(
        local_bytes=18_000_000_000, local_files=1000,
        remote_bytes=0, remote_files=0, remote_hash_check="FAIL",
    )
    assert state["local_repository_locality"] == "SAME_VPS"
    assert state["offsite_status"] == "REMOTE_MISSING"
    assert state["same_host_repository_counts_as_offsite"] is False
    assert state["local_bytes_reclaimed_by_backup"] == 0
    assert state["offsite_repository_bytes"] == 0


def test_offsite_locality_requires_matching_remote_size_file_count_and_hash():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _classify_backup_locality

    good = _classify_backup_locality(
        local_bytes=1000, local_files=10,
        remote_bytes=1000, remote_files=10, remote_hash_check="PASS",
    )
    assert good["offsite_status"] == "VERIFIED_OFFSITE"
    assert good["offsite_repository_bytes"] == 1000
    assert good["local_bytes_reclaimed_by_backup"] == 0

    mismatch = _classify_backup_locality(
        local_bytes=1000, local_files=10,
        remote_bytes=999, remote_files=10, remote_hash_check="PASS",
    )
    assert mismatch["offsite_status"] == "NOT_VERIFIED"
    assert mismatch["offsite_repository_bytes"] == 0


def test_dropbox_folder_cap_blocks_full_restic_repo_even_when_account_quota_exists():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _dropbox_capacity_guard

    result = _dropbox_capacity_guard(
        local_bytes=18_415_664_595,
        remote_bytes=0,
        folder_used_bytes=364_211_075,
        account_free_bytes=2_000_000_000,
        folder_cap_bytes=400_000_000,
        reserve_bytes=128 * 1024 * 1024,
    )
    assert result["status"] == "BLOCKED_FOLDER_CAP"
    assert result["projected_folder_bytes"] == 18_779_875_670
    assert result["folder_cap_status"] == "BLOCKED_FOLDER_CAP"


def test_dropbox_capacity_guard_requires_both_folder_cap_and_account_reserve():
    from scripts.ops.hes_smart_cleanup_manager_v1 import _dropbox_capacity_guard

    good = _dropbox_capacity_guard(
        local_bytes=1000, remote_bytes=1000,
        folder_used_bytes=200_000_000, account_free_bytes=300_000_000,
    )
    assert good["status"] == "PASS"

    no_reserve = _dropbox_capacity_guard(
        local_bytes=200_000_000, remote_bytes=0,
        folder_used_bytes=200_000_000, account_free_bytes=100_000_000,
    )
    assert no_reserve["status"] == "BLOCKED_INSUFFICIENT_ACCOUNT_QUOTA"


def test_same_host_only_backup_cannot_pass_cleanup_backup_integrity_gate():
    backup = {
        "backup_backend": "restic",
        "local_latest_sidecar_verified": True,
        "local_evidence_store_covered": True,
        "offsite_latest": None,
        "offsite_latest_sidecar_verified": False,
        "offsite_evidence_store_covered": False,
        "backup_locality": {
            "local_repository_locality": "SAME_VPS",
            "offsite_status": "REMOTE_MISSING",
            "same_host_repository_counts_as_offsite": False,
            "local_bytes_reclaimed_by_backup": 0,
        },
        "remote_hash_check": "FAIL",
        "dropbox_quota_guard": "BLOCKED_FOLDER_CAP",
    }
    report = _build_report(
        _audit([]), proc_refs=[], proc_errors=0, unit_refs=[], unit_errors=0,
        backup_status=backup, active_targets=[], pointer_errors=[],
    )
    assert report["recovery_gate"]["backup_integrity_gate"] == "INCOMPLETE"
    assert report["recovery_gate"]["cleanup_authorization"] is False
