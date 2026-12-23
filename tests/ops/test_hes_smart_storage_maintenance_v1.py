from types import SimpleNamespace

from scripts.ops.hes_smart_storage_maintenance_v1 import (
    filesystem_resize_preflight,
    temp_review_summary,
)


def test_40gb_preflight_requires_ten_gb_post_resize_free_reserve():
    stats = SimpleNamespace(f_blocks=40, f_frsize=1_000_000_000,
                            f_bfree=20, f_bavail=20)
    result = filesystem_resize_preflight(stats=stats)
    assert result["status"] == "CAPACITY_THRESHOLD_MET_REVIEW_REQUIRED"
    assert result["maximum_used_bytes_for_reserve"] == 30_000_000_000
    assert result["resize_authorized"] is False


def test_40gb_preflight_blocks_when_used_space_exceeds_target_minus_reserve():
    stats = SimpleNamespace(f_blocks=84, f_frsize=1_000_000_000,
                            f_bfree=18, f_bavail=17)
    result = filesystem_resize_preflight(stats=stats)
    assert result["used_bytes"] == 66_000_000_000
    assert result["status"] == "BLOCKED_CAPACITY"
    assert result["resize_authorized"] is False


def test_temp_review_only_reports_hes_owned_paths_and_never_authorizes_delete():
    report = {"items": [
        {"path": "/tmp/hes-a", "ownership_scope": "HES_TEMP",
         "unique_allocated_bytes": 100, "classification": "REVIEW_TEMP"},
        {"path": "/var/tmp/hes-b", "ownership_scope": "HES_TEMP",
         "allocated_bytes": 200, "classification": "KEEP_TEMP_EVIDENCE"},
        {"path": "/tmp/systemd-private-x", "ownership_scope": "PLATFORM_TEMP",
         "allocated_bytes": 999, "classification": "KEEP_PLATFORM_TEMP"},
    ]}
    result = temp_review_summary(report)
    assert result["candidate_count"] == 2
    assert result["candidate_bytes"] == 300
    assert result["top_paths"][0]["path"] == "/var/tmp/hes-b"
    assert result["deletion_authorized"] is False
    assert all(x["automatic_action"] == "NONE" for x in result["top_paths"])

def test_blocked_guard_result_is_atomically_persisted(tmp_path):
    import json
    import subprocess

    from scripts.ops.hes_smart_storage_maintenance_v1 import (
        persist_maintenance_report,
        storage_guard_summary,
    )

    guard = subprocess.CompletedProcess(
        args=["hes_40gb_storage_guard_v1.py"],
        returncode=2,
        stdout="",
        stderr="HES_40GB_STORAGE_GUARD_BLOCKED stale proof",
    )
    result = {
        "schema": "hes_storage_maintenance_result_v2",
        "storage_guard": storage_guard_summary(guard),
        "filesystem_resize_preflight": {"status": "BLOCKED_CAPACITY",
                                        "resize_authorized": False},
    }
    path = persist_maintenance_report(tmp_path, "2026-12-23T1300Z", result)
    saved = json.loads(path.read_text())
    assert saved["storage_guard"]["status"] == "BLOCKED"
    assert saved["storage_guard"]["returncode"] == 2
    assert "stale proof" in saved["storage_guard"]["stderr"]
    assert saved["filesystem_resize_preflight"]["resize_authorized"] is False
    assert not path.with_suffix(".tmp").exists()
