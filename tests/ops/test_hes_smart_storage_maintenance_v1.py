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
