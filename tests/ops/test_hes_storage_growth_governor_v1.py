from datetime import datetime, timedelta, timezone
import pytest

from scripts.ops.hes_storage_growth_governor_v1 import (
    build_plan, growth_forecast, plan_safe_actions,
)

NOW = datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)


def disk(used=67_000_000_000, free=12_000_000_000, total=79_000_000_000):
    return {"total_bytes": total, "used_bytes": used, "free_bytes": free}


def inventory(complete=True):
    return {"scope_complete": complete, "scan_errors": 0,
            "unclassified_temp_bytes": 0}


def test_forecast_uses_median_pairwise_growth_and_clamps_negative():
    history = [
        {"timestamp": (NOW-timedelta(hours=3)).isoformat(), "used_bytes": 1000},
        {"timestamp": (NOW-timedelta(hours=2)).isoformat(), "used_bytes": 1100},
        {"timestamp": (NOW-timedelta(hours=1)).isoformat(), "used_bytes": 1200},
    ]
    result = growth_forecast(history, now=NOW)
    assert result["status"] == "PASS"
    assert result["growth_bytes_per_hour"] == 100
    assert result["projected_growth_bytes"] == 2400
    falling = [{"timestamp": (NOW-timedelta(hours=2)).isoformat(), "used_bytes": 1000},
               {"timestamp": (NOW-timedelta(hours=1)).isoformat(), "used_bytes": 900}]
    assert growth_forecast(falling, now=NOW)["projected_growth_bytes"] == 0


def test_forecast_missing_or_future_history_is_not_guessed():
    assert growth_forecast([], now=NOW)["status"] == "INSUFFICIENT_HISTORY"
    future = [{"timestamp": (NOW+timedelta(hours=1)).isoformat(), "used_bytes": 100}]
    assert growth_forecast(future, now=NOW)["status"] == "FUTURE_HISTORY"


def test_invalid_disk_accounting_fails_closed():
    with pytest.raises(ValueError, match="inconsistent"):
        build_plan(disk=disk(used=70, free=20, total=79), inventory=inventory())


def test_incomplete_inventory_blocks_heavy_run():
    result = build_plan(disk=disk(), inventory=inventory(False),
                        expected_run_growth_bytes=100_000_000, now=NOW)
    assert result["admission"]["decision"] == "BLOCK"
    assert result["admission"]["parallel_heavy_runs"] == 0


def test_reserve_is_preserved_and_low_headroom_throttles():
    result = build_plan(disk=disk(used=70_000_000_000, free=9_000_000_000),
                        inventory=inventory(), expected_run_growth_bytes=100_000_000, now=NOW)
    assert result["admission"]["decision"] == "BLOCK"
    result = build_plan(disk=disk(used=68_000_000_000, free=11_000_000_000),
                        inventory=inventory(), expected_run_growth_bytes=100_000_000, now=NOW)
    assert result["admission"]["decision"] == "THROTTLE"


def test_current_headroom_allows_only_bounded_work():
    result = build_plan(disk=disk(used=66_000_000_000, free=13_000_000_000), inventory=inventory(),
                        expected_run_growth_bytes=500_000_000, now=NOW)
    assert result["admission"]["decision"] == "THROTTLE"
    assert result["admission"]["parallel_heavy_runs"] == 1
    assert result["admission"]["reason"] == "growth_forecast_unavailable_limit_parallelism"


def test_growth_forecast_increases_projected_peak():
    history = [
        {"timestamp": (NOW-timedelta(hours=2)).isoformat(), "used_bytes": 60_000_000_000},
        {"timestamp": (NOW-timedelta(hours=1)).isoformat(), "used_bytes": 61_000_000_000},
    ]
    result = build_plan(disk=disk(), inventory=inventory(), history=history, now=NOW)
    assert result["forecast"]["projected_growth_bytes"] == 24_000_000_000
    assert result["disk"]["projected_peak_bytes"] == 91_500_000_000


def test_cache_candidate_requires_every_exact_live_guard():
    evidence = {k: True for k in (
        "is_directory", "not_symlink", "older_than_24h", "same_filesystem",
        "no_open_handles", "no_active_build_process", "no_process_reference",
        "no_unit_or_schedule_reference", "rechecked_immediately_before_action")}
    item = {"path": "/tmp/pip-old", "classification": "REVIEW_REGENERABLE_CACHE",
            "unique_allocated_bytes": 1234, "cleanup_evidence": evidence}
    result = plan_safe_actions([item])
    assert len(result["cache_candidates"]) == 1
    assert result["cache_candidates"][0]["execution"] == "NOT_EXECUTED"
    evidence["no_open_handles"] = False
    result = plan_safe_actions([item])
    assert result["cache_candidates"] == []


def test_cache_path_traversal_and_nested_paths_never_eligible():
    evidence = {k: True for k in (
        "is_directory", "not_symlink", "older_than_24h", "same_filesystem",
        "no_open_handles", "no_active_build_process", "no_process_reference",
        "no_unit_or_schedule_reference", "rechecked_immediately_before_action")}
    for path in ("/tmp/pip-old/nested", "/tmp/../var/tmp/pip-old", "/var/tmp/pip-old"):
        item = {"path": path, "classification": "REVIEW_REGENERABLE_CACHE",
                "unique_allocated_bytes": 100, "cleanup_evidence": evidence}
        assert plan_safe_actions([item])["cache_candidates"] == []


def test_compression_candidate_requires_reader_integrity_and_rollback():
    evidence = {k: True for k in (
        "reader_compatibility", "roundtrip_verified", "checksum_verified",
        "no_open_handles", "no_active_consumers", "atomic_write_supported",
        "rollback_ready", "manifest_ready")}
    item = {"path": "/data/journal.jsonl", "kind": "file",
            "classification": "REVIEW_TEXT_COMPRESSIBLE",
            "unique_allocated_bytes": 1000,
            "compression_evidence": {**evidence, "compressed_bytes": 200}}
    result = plan_safe_actions([item])
    assert result["compression_candidates"][0]["estimated_saving_bytes"] == 800
    assert result["compression_candidates"][0]["execution"] == "NOT_EXECUTED"
    item["compression_evidence"]["rollback_ready"] = False
    assert plan_safe_actions([item])["compression_candidates"] == []


def test_resize_gate_requires_independent_recovery_and_human_approval():
    recovery = {"replacement_host_restore": "PASS", "independent_key_escrow": "PASS"}
    backup = {"remote_readback_hash_manifest_restore": "PASS"}
    result = build_plan(disk=disk(used=39_000_000_000, free=40_000_000_000,
                                  total=79_000_000_000), inventory=inventory(),
                        recovery=recovery, backup=backup, now=NOW)
    assert result["resize_gate"]["ready"] is False
    assert "explicit_human_resize_approval_missing" in result["resize_gate"]["blockers"]
    approved = build_plan(disk=disk(used=39_000_000_000, free=40_000_000_000,
                                    total=79_000_000_000), inventory=inventory(),
                          recovery=recovery, backup=backup, human_resize_approval=True, now=NOW)
    assert approved["resize_gate"]["ready"] is True


def test_same_host_restore_does_not_count_as_offsite():
    result = build_plan(disk=disk(used=39_000_000_000, free=40_000_000_000,
                                  total=79_000_000_000), inventory=inventory(),
                        recovery={"replacement_host_restore": "PASS",
                                  "independent_key_escrow": "PASS"},
                        backup={"remote_readback_hash_manifest_restore": "FAIL"},
                        human_resize_approval=True, now=NOW)
    assert result["resize_gate"]["ready"] is False
    assert "offsite_readback_hash_manifest_restore_not_verified" in result["resize_gate"]["blockers"]


def test_no_mutation_authority_is_ever_returned():
    result = build_plan(disk=disk(), inventory=inventory(), now=NOW)
    assert all(value is False for key, value in result["policy"].items()
               if key.endswith("_authorized"))
    assert result["policy"]["same_host_backup_counts_as_offsite"] is False
    assert result["mode"] == "READ_ONLY_GROWTH_AND_ADMISSION_PLAN"


def test_forecast_growth_is_reserved_before_admitting_new_runs():
    history = [
        {"timestamp": (NOW-timedelta(hours=2)).isoformat(), "used_bytes": 60_000_000_000},
        {"timestamp": (NOW-timedelta(hours=1)).isoformat(), "used_bytes": 61_000_000_000},
    ]
    result = build_plan(
        disk=disk(used=66_000_000_000, free=13_000_000_000),
        inventory=inventory(), history=history,
        expected_run_growth_bytes=500_000_000, now=NOW,
    )
    assert result["admission"]["forecast_growth_bytes_in_reserve"] == 24_000_000_000
    assert result["admission"]["minimum_free_bytes_required"] == 34_500_000_000
    assert result["admission"]["decision"] == "BLOCK"


def test_compression_candidate_must_be_a_regular_file():
    evidence = {k: True for k in (
        "reader_compatibility", "roundtrip_verified", "checksum_verified",
        "no_open_handles", "no_active_consumers", "atomic_write_supported",
        "rollback_ready", "manifest_ready")}
    item = {"path": "/data/journal-dir", "kind": "directory",
            "classification": "REVIEW_TEXT_COMPRESSIBLE", "unique_allocated_bytes": 1000,
            "compression_evidence": {**evidence, "compressed_bytes": 200}}
    assert plan_safe_actions([item])["compression_candidates"] == []
