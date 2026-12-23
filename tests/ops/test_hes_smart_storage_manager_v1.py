from datetime import datetime, timezone, timedelta
from pathlib import Path
import pytest
from scripts.ops.hes_smart_storage_manager_v1 import archive_inventory, build_report, compression_advice, load_inventory, remote_restore_assessment, restore_assessment

NOW=datetime(2026,11,15,15,0,tzinfo=timezone.utc)

def source_reports():
    rows=[
      {"path":"/var/tmp/a","classification":"REVIEW_TEMP","allocated_bytes":4096,
       "logical_allocated_bytes":4096,"unique_allocated_bytes":4096,"shared_inode_path_bytes":0,
       "ownership_scope":"HES_TEMP","scan_errors":0,"file_count":1,"directory_count":0},
      {"path":"/var/backups/hes-trade-agent/a","classification":"KEEP_BACKUP","allocated_bytes":8192,
       "logical_allocated_bytes":8192,"unique_allocated_bytes":8192,"shared_inode_path_bytes":0,
       "ownership_scope":"HES_BACKUP","scan_errors":0,"file_count":1,"directory_count":0},
    ]
    idlm={"schema":"hes_data_lifecycle_audit_v1","mode":"READ_ONLY_DRY_RUN",
          "generated_at":NOW.isoformat(),"items":[dict(x) for x in rows],
          "scan_summary":{"item_count":2,"scan_errors":0,"logical_allocated_bytes":12288,
             "unique_allocated_bytes":12288,"shared_inode_path_bytes":0,
             "unclassified_temp_items":0,"unclassified_temp_bytes":0,"missing_roots":[],
             "global_inode_dedup":True}}
    cleanup={"schema":"hes_smart_cleanup_manager_v1","mode":"READ_ONLY_DEPENDENCY_AWARE_DRY_RUN",
      "generated_at":NOW.isoformat(),"source_audit_schema":idlm["schema"],
      "source_audit_generated_at":idlm["generated_at"],"source_audit_gate":{"status":"PASS","errors":[],"age_seconds":1},
      "dependency_scan":{"process_scan_errors":0,"scheduled_job_scan_errors":0,"unit_scan_errors":0,
                         "active_pointer_errors":[],"process_reference_count":2,"running_unit_reference_count":1,
                         "scheduled_job_reference_count":3},
      "inventory_items":2,"items":rows,
      "recovery_gate":{"full_restore_gate":"BLOCKED_NOT_PROVEN","cleanup_authorization":False}}
    return idlm,cleanup

def test_inventory_reuses_exact_idlm_and_cleanup_snapshot():
    idlm,cleanup=source_reports()
    result=load_inventory(idlm,cleanup,NOW)
    assert result["status"]=="PASS" and result["items"]==2
    assert result["classification_storage"]["KEEP_BACKUP"]["allocated_bytes"]==8192
    assert result["deletion_authorized"] is False

def test_stale_idlm_report_fails_closed():
    idlm,cleanup=source_reports()
    idlm["generated_at"]=(NOW-timedelta(minutes=16)).isoformat()
    with pytest.raises(ValueError,match="stale"): load_inventory(idlm,cleanup,NOW)

def test_cleanup_must_reference_exact_idlm_snapshot():
    idlm,cleanup=source_reports(); cleanup["source_audit_generated_at"]="2026-11-15T14:00:00+00:00"
    with pytest.raises(ValueError,match="exact IDLM"): load_inventory(idlm,cleanup,NOW)

def test_stale_cleanup_report_fails_closed():
    idlm,cleanup=source_reports()
    cleanup["generated_at"]=(NOW-timedelta(minutes=16)).isoformat()
    with pytest.raises(ValueError,match="Smart Cleanup report stale"): load_inventory(idlm,cleanup,NOW)

def test_missing_dependency_scan_field_fails_closed():
    idlm,cleanup=source_reports(); cleanup["dependency_scan"].pop("unit_scan_errors")
    with pytest.raises(ValueError,match="field missing"): load_inventory(idlm,cleanup,NOW)

def test_dependency_scan_error_blocks_inventory():
    idlm,cleanup=source_reports(); cleanup["dependency_scan"]["unit_scan_errors"]=1
    with pytest.raises(ValueError,match="dependency scan"): load_inventory(idlm,cleanup,NOW)

def test_missing_or_mismatched_schema_fails_closed():
    idlm,cleanup=source_reports(); cleanup["schema"]="wrong"
    with pytest.raises(ValueError,match="schema/mode"): load_inventory(idlm,cleanup,NOW)

def test_malformed_inventory_rows_fail_closed():
    idlm,cleanup=source_reports(); cleanup["items"][0].pop("path")
    with pytest.raises(ValueError,match="malformed"): load_inventory(idlm,cleanup,NOW)

def test_archive_inventory_detects_same_day_duplicates(tmp_path):
    (tmp_path/"hes-full-20261115T010000Z.tar.gz.gpg").write_bytes(b"a"*10)
    (tmp_path/"hes-full-20261115T020000Z.tar.gz.gpg").write_bytes(b"b"*20)
    (tmp_path/"hes-full-20261115T020000Z.tar.gz.gpg.sha256").write_text("sidecar")
    result=archive_inventory(tmp_path,"hes-full-")
    assert result["archive_count"]==2 and result["total_bytes"]==30
    assert len(result["same_day_multiple"]["20261115"])==2

def test_missing_archive_directory_is_not_reported_as_empty_success(tmp_path):
    result=archive_inventory(tmp_path/"missing","hes-full-")
    assert result["status"]=="MISSING" and result["errors"]==1

def test_compression_evidence_is_required_and_validated():
    assert compression_advice(None)["status"]=="NO_BENCHMARK"
    assert compression_advice({"source_bytes":100})["status"]=="INVALID_EVIDENCE"

def test_zstd_recommendation_is_prototype_only():
    result=compression_advice({"source_bytes":1000,"gzip1_bytes":600,"zstd3_bytes":580,"zstd9_bytes":500})
    assert result["recommendation"]=="PROTOTYPE_ZSTD9_FOR_LOCAL_BACKUP_V2"
    assert result["legacy_gzip_restore_required"] and not result["production_format_changed"]

def test_small_gain_keeps_gzip():
    result=compression_advice({"source_bytes":1000,"gzip1_bytes":600,"zstd3_bytes":598,"zstd9_bytes":590})
    assert result["recommendation"]=="KEEP_GZIP1"

def test_report_has_no_mutation_authority():
    idlm,cleanup=source_reports()
    result=build_report(idlm=idlm,cleanup=cleanup,now=NOW,disk={"pressure":"WARN"},
                        quota={"status":"READ_OK","free_bytes":123},evidence=None)
    assert result["inventory_source"]=="IDLM_V1_GLOBAL_INODE_ACCOUNTING_PLUS_SMART_CLEANUP_MANAGER_V1"
    assert result["policy"]["deletion_authorized"] is False
    assert result["policy"]["move_authorized"] is False
    assert result["policy"]["compression_authorized"] is False
    assert result["policy"]["automatic_cleanup_timer_authorized"] is False
    assert result["inventory"]["recovery_gate"]["full_restore_gate"]=="BLOCKED_NOT_PROVEN"
    assert result["recovery_assessment"]["status"] == "NOT_PROVEN"
    assert result["policy"]["full_archive_restore_verified"] is False
    assert "remote restore" in result["policy"]["backup_retention"]

def test_nested_full_scope_compression_evidence_is_parsed_without_overclaiming_local_scope():
    evidence={
      "schema":"hes_zstd_full_scope_benchmark_v1",
      "source":"exact offsite builder include-list semantics; active and rollback releases included",
      "source_bytes":4077824000,
      "results":{
        "gzip_1":{"bytes":1601064546},
        "zstd_3_single_thread":{"bytes":1407220695},
        "zstd_9_single_thread":{"bytes":1228742799}
      },
      "gpg_encryption_included_in_size_benchmark":False,
      "restore_roundtrip_status":"PASS_FULL_SCOPE_ZSTD_GPG_STREAM_TEST"
    }
    result=compression_advice(evidence)
    assert result["status"]=="FULL_SCOPE_STREAM_BENCHMARK_NOT_LOCAL_BACKUP_PROOF"
    assert result["zstd9_vs_gzip1_saving_percent"]==23.25
    assert result["recommendation"]=="PROTOTYPE_ZSTD9_FOR_LOCAL_BACKUP_V2"
    assert result["legacy_gzip_restore_required"] is True
    assert result["production_format_changed"] is False
    assert result["roundtrip_status"] == "PASS_FULL_SCOPE_ZSTD_GPG_STREAM_TEST"
    assert result["compression_authorized"] is False

def test_storage_budget_counts_direct_children_once_and_separates_backup_copies():
    from scripts.ops.hes_smart_storage_manager_v1 import storage_budget
    items=[
      {"path":"/opt/hes-trade-agent/releases","allocated_bytes":500,"logical_allocated_bytes":500,"unique_allocated_bytes":500,"shared_inode_path_bytes":0,"ownership_scope":"HES_PROJECT"},
      {"path":"/opt/hes-trade-agent/releases/active","allocated_bytes":100,"logical_allocated_bytes":100,"unique_allocated_bytes":100,"shared_inode_path_bytes":0,"ownership_scope":"HES_PROJECT"},
      {"path":"/opt/hes-trade-agent/data","allocated_bytes":200,"logical_allocated_bytes":200,"unique_allocated_bytes":200,"shared_inode_path_bytes":0,"ownership_scope":"HES_PROJECT"},
      {"path":"/srv/hes-evidence/gateio","allocated_bytes":50,"logical_allocated_bytes":50,"unique_allocated_bytes":50,"shared_inode_path_bytes":0,"ownership_scope":"HES_EVIDENCE"},
      {"path":"/srv/hes-evidence/gateio/raw","allocated_bytes":25,"logical_allocated_bytes":25,"unique_allocated_bytes":25,"shared_inode_path_bytes":0,"ownership_scope":"HES_EVIDENCE"},
      {"path":"/var/backups/hes-trade-agent/encrypted-local","allocated_bytes":1000,"logical_allocated_bytes":1000,"unique_allocated_bytes":1000,"shared_inode_path_bytes":0,"ownership_scope":"HES_BACKUP"},
      {"path":"/var/backups/hes-trade-agent/encrypted-local/a.gpg","allocated_bytes":500,"logical_allocated_bytes":500,"unique_allocated_bytes":500,"shared_inode_path_bytes":0,"ownership_scope":"HES_BACKUP"},
    ]
    summary={"scan_errors":0,"unclassified_temp_items":0,"unclassified_temp_bytes":0,"missing_roots":[],"global_inode_dedup":True}
    result=storage_budget(items,target_gb=0,scan_summary=summary)
    assert result["components_bytes"]=={
      "project_checkout_including_releases_candidates_worktrees":700,
      "independent_evidence_store":50,
      "local_backups_and_offsite_staging":1000,
      "hes_owned_temporary_and_restore_artifacts":0,
      "hes_runtime_state_and_logs":0,
      "unclassified_temporary_paths_counted_conservatively":0,
    }
    assert result["total_local_hes_bytes_including_backups"]==1750
    assert result["complete_footprint_within_target"] is False
    assert result["agent_core_bytes_excluding_backup_copies"]==750
    assert result["scope_complete"] is True
    assert result["scope_status"]=="OVER_BUDGET"
    assert result["no_data_mutated"] is True


def test_storage_budget_counts_unique_physical_bytes_and_includes_temp_runtime():
    from scripts.ops.hes_smart_storage_manager_v1 import storage_budget
    items=[
      {"path":"/opt/hes-trade-agent/releases","allocated_bytes":1000,"logical_allocated_bytes":1000,"unique_allocated_bytes":600,"shared_inode_path_bytes":400,"ownership_scope":"HES_PROJECT"},
      {"path":"/srv/hes-evidence/gateio","allocated_bytes":100,"logical_allocated_bytes":100,"unique_allocated_bytes":100,"shared_inode_path_bytes":0,"ownership_scope":"HES_EVIDENCE"},
      {"path":"/var/backups/hes-trade-agent/encrypted-local","allocated_bytes":200,"logical_allocated_bytes":200,"unique_allocated_bytes":200,"shared_inode_path_bytes":0,"ownership_scope":"HES_BACKUP"},
      {"path":"/tmp/hes-review","allocated_bytes":300,"logical_allocated_bytes":300,"unique_allocated_bytes":300,"shared_inode_path_bytes":0,"ownership_scope":"HES_TEMP"},
      {"path":"/var/lib/hes-runtime","allocated_bytes":400,"logical_allocated_bytes":400,"unique_allocated_bytes":400,"shared_inode_path_bytes":0,"ownership_scope":"HES_RUNTIME"},
      {"path":"/tmp/unclassified","allocated_bytes":50,"logical_allocated_bytes":50,"unique_allocated_bytes":50,"shared_inode_path_bytes":0,"ownership_scope":"UNCLASSIFIED_TEMP"},
    ]
    summary={"scan_errors":0,"unclassified_temp_items":1,"unclassified_temp_bytes":50,"missing_roots":[],"global_inode_dedup":True}
    result=storage_budget(items,target_gb=0,scan_summary=summary)
    assert result["components_bytes"]["hes_owned_temporary_and_restore_artifacts"]==300
    assert result["components_bytes"]["hes_runtime_state_and_logs"]==400
    assert result["components_bytes"]["unclassified_temporary_paths_counted_conservatively"]==50
    assert result["total_local_hes_bytes_including_backups"]==1650
    assert result["total_local_hes_logical_path_bytes"]==2050
    assert result["shared_inode_path_bytes_not_double_counted"]==400
    assert result["scope_complete"] is False
    assert result["scope_status"]=="SCOPE_INCOMPLETE_OVER_BUDGET"
    assert result["complete_footprint_within_target"] is False

def test_local_backup_benchmark_is_distinguished_from_offsite_scope():
    evidence={
      "schema":"hes_local_backup_zstd_benchmark_v1",
      "scope":"local_backup",
      "source_bytes":7315415040,
      "results":{
        "gzip_1":{"bytes":2453424957},
        "zstd_3_single_thread":{"bytes":2193274296},
        "zstd_9_single_thread":{"bytes":1920590051}
      },
      "gpg_encryption_included_in_size_benchmark":False,
      "archive_written":False,
      "fixture_roundtrip_status":"PASS_ZSTD_GPG_AND_LEGACY_GZIP_VERIFIER_FIXTURES"
    }
    result=compression_advice(evidence)
    assert result["status"]=="LOCAL_BACKUP_STREAM_BENCHMARK"
    assert result["zstd9_vs_gzip1_saving_percent"]==21.72
    assert result["recommendation"]=="PROTOTYPE_ZSTD9_FOR_LOCAL_BACKUP_V2"
    assert result["production_format_changed"] is False
    assert result["roundtrip_status"] == "PASS_ZSTD_GPG_AND_LEGACY_GZIP_VERIFIER_FIXTURES"
    assert result["compression_authorized"] is False


def valid_full_restore_evidence():
    return {
        "schema": "hes_restic_fullscope_restore_drill_v1",
        "integrity_check": "PASS_READ_DATA_45_OF_45_PACKS_NO_ERRORS",
        "full_restore": {
            "status": "PASS",
            "restic_verify": "PASS_32927_FILES",
            "restored_files": 32927,
            "restored_file_bytes": 4475458842,
            "required_recovery_paths": "PASS_18_OF_18",
            "static_content_comparison": "PASS_8_FILES",
        },
    }


def test_full_archive_restore_evidence_is_distinguished_from_replacement_host_restore():
    idlm, cleanup = source_reports()
    result = build_report(
        idlm=idlm,
        cleanup=cleanup,
        now=NOW,
        disk={"pressure": "WARN"},
        quota={"status": "READ_OK", "free_bytes": 123},
        restore_evidence=valid_full_restore_evidence(),
    )
    assert result["recovery_assessment"]["status"] == "FULL_ARCHIVE_RESTORE_VERIFIED"
    assert result["recovery_assessment"]["full_archive_restore"] == "PASS"
    assert result["recovery_assessment"]["replacement_host_restore"] == "NOT_PROVEN"
    assert result["recovery_assessment"]["remote_restore"] == "NOT_RUN"
    assert result["recovery_assessment"]["cleanup_authorized"] is False
    assert result["policy"]["full_archive_restore_verified"] is True
    assert result["policy"]["replacement_host_restore_proven"] is False
    assert result["policy"]["deletion_authorized"] is False
    assert result["inventory"]["recovery_gate"]["full_restore_gate"] == "BLOCKED_NOT_PROVEN"


def test_missing_restore_evidence_keeps_archive_restore_not_proven():
    result = restore_assessment(None)
    assert result["status"] == "NOT_PROVEN"
    assert result["full_archive_restore"] == "NOT_PROVEN"
    assert result["cleanup_authorized"] is False


def test_invalid_or_incomplete_restore_evidence_fails_closed():
    evidence = valid_full_restore_evidence()
    evidence["full_restore"]["restored_files"] = 0
    result = restore_assessment(evidence)
    assert result["status"] == "INCOMPLETE_EVIDENCE"
    assert result["full_archive_restore"] == "NOT_PROVEN"
    assert result["cleanup_authorized"] is False


def test_storage_budget_uses_decimal_five_gb_hard_target():
    from scripts.ops.hes_smart_storage_manager_v1 import storage_budget
    result=storage_budget([],target_gb=5,scan_summary={"scan_errors":0,"unclassified_temp_items":0,"unclassified_temp_bytes":0,"missing_roots":[],"global_inode_dedup":True})
    assert result["target_bytes"] == 5_000_000_000
    assert result["target_gb"] == 5
    assert result["complete_footprint_within_target"] is True


def test_archive_inventory_recognizes_versioned_zstd_and_git_bundle(tmp_path):
    from scripts.ops.hes_smart_storage_manager_v1 import archive_inventory
    (tmp_path/"hes-recovery-core.tar.zst.gpg").write_bytes(b"z"*11)
    (tmp_path/"strategy.bundle").write_bytes(b"b"*17)
    (tmp_path/"archive.tar.zst.gpg.manifest.json").write_text("{}")
    result=archive_inventory(tmp_path)
    assert result["archive_count"] == 2
    assert result["total_bytes"] == 28
    assert {x["format"] for x in result["archives"]} == {"zstd+gpg","git-bundle"}


def valid_remote_restore_evidence():
    return {
        "schema":"hes_dropbox_core_restore_drill_v1",
        "remote_archive_sha256":"f"*64,
        "manifest_sha256":"f"*64,
        "remote_archive_bytes":398216865,
        "remote_restore":{
            "status":"PASS","rclone_copy":"PASS","remote_hash_match":"PASS",
            "gpg_decrypt":"PASS","zstd_integrity":"PASS","tar_safe_path_verification":"PASS_8897_MEMBERS",
            "full_extract":"PASS","required_core_roots":"PASS_5_OF_5",
            "active_release":"PASS_PRESENT","rollback_release":"PASS_PRESENT",
            "main_git_connectivity":"PASS","restored_files":57748,"restored_file_bytes":9759758674
        }
    }


def test_remote_restore_requires_hash_and_full_extract_evidence():
    result=remote_restore_assessment(valid_remote_restore_evidence())
    assert result["status"]=="PASS"
    assert result["cleanup_authorized"] is False
    bad=valid_remote_restore_evidence(); bad["remote_archive_sha256"]="0"*64
    assert remote_restore_assessment(bad)["status"]=="INCOMPLETE_EVIDENCE"


def test_storage_report_distinguishes_local_and_remote_restore_from_replacement_host():
    idlm,cleanup=source_reports()
    result=build_report(idlm=idlm,cleanup=cleanup,now=NOW,restore_evidence=valid_full_restore_evidence(),remote_restore_evidence=valid_remote_restore_evidence())
    rec=result["recovery_assessment"]
    assert rec["full_archive_restore"]=="PASS"
    assert rec["remote_restore"]=="PASS"
    assert rec["replacement_host_restore"]=="NOT_PROVEN"
    assert "replacement-host recovery remains separate" in rec["reason"]
    assert rec["cleanup_authorized"] is False
    assert result["policy"]["remote_restore_verified"] is True
    assert result["policy"]["safe_cache_maintenance_timer_enabled"] is True
    assert result["policy"]["automatic_project_data_cleanup_authorized"] is False

def test_load_inventory_fails_closed_when_global_inode_accounting_is_missing():
    idlm,cleanup=source_reports()
    idlm["scan_summary"].pop("global_inode_dedup")
    with pytest.raises(ValueError,match="summary missing"):
        load_inventory(idlm,cleanup,NOW)


def test_load_inventory_fails_closed_when_cleanup_drops_physical_fields():
    idlm,cleanup=source_reports()
    cleanup["items"][0].pop("unique_allocated_bytes")
    with pytest.raises(ValueError,match="malformed"):
        load_inventory(idlm,cleanup,NOW)


def test_build_report_integrates_growth_governor_and_keeps_recovery_gates_closed():
    idlm, cleanup = source_reports()
    result = build_report(
        idlm=idlm, cleanup=cleanup, now=NOW,
        disk={"total_bytes": 79_000_000_000, "used_bytes": 66_000_000_000,
              "free_bytes": 13_000_000_000},
        quota={"status": "READ_OK", "free_bytes": 123},
    )
    governor = result["growth_governor"]
    assert governor["schema"] == "hes_storage_growth_governor_v1"
    assert governor["mode"] == "READ_ONLY_GROWTH_AND_ADMISSION_PLAN"
    assert governor["admission"]["decision"] == "THROTTLE"
    assert governor["admission"]["parallel_heavy_runs"] == 1
    assert governor["resize_gate"]["ready"] is False
    assert "replacement_host_restore_not_proven" in governor["resize_gate"]["blockers"]
    assert governor["policy"]["restic_prune_authorized"] is False
    assert governor["policy"]["filesystem_resize_authorized"] is False


def test_build_report_does_not_infer_governor_capacity_when_disk_metrics_missing():
    idlm, cleanup = source_reports()
    result = build_report(idlm=idlm, cleanup=cleanup, now=NOW,
                          disk={"pressure": "WARN"}, quota={"status": "READ_OK"})
    assert result["growth_governor"]["status"] == "BLOCKED_INPUT_MISSING"
    assert result["growth_governor"]["policy"]["delete_authorized"] is False


def test_growth_history_loader_uses_only_recent_valid_smart_storage_reports(tmp_path):
    import json
    from scripts.ops.hes_smart_storage_manager_v1 import load_growth_history
    old = tmp_path / "2026-10-01"
    recent1 = tmp_path / "2026-11-14"
    recent2 = tmp_path / "2026-11-15"
    for folder in (old, recent1, recent2):
        folder.mkdir()
    def report(stamp, used, schema="hes_smart_storage_manager_v1"):
        return {"schema": schema, "generated_at": stamp,
                "disk": {"used_bytes": used}}
    (old / "hes-smart-storage-old.json").write_text(json.dumps(
        report("2026-10-01T00:00:00+00:00", 100)))
    (recent1 / "hes-smart-storage-a.json").write_text(json.dumps(
        report("2026-11-14T00:00:00+00:00", 200)))
    (recent2 / "hes-smart-storage-b.json").write_text(json.dumps(
        report("2026-11-15T00:00:00+00:00", 300)))
    (recent2 / "hes-smart-storage-invalid.json").write_text("{")
    (recent2 / "hes-smart-storage-wrong-schema.json").write_text(json.dumps(
        report("2026-11-15T01:00:00+00:00", 400, "other")))
    rows = load_growth_history(tmp_path, now=NOW, max_age_days=7)
    assert [row["used_bytes"] for row in rows] == [200, 300]


def test_disk_state_matches_df_used_and_separates_reserved_blocks(monkeypatch):
    from types import SimpleNamespace
    import scripts.ops.hes_smart_storage_manager_v1 as manager
    monkeypatch.setattr(manager.os, "statvfs", lambda _path: SimpleNamespace(
        f_blocks=100, f_frsize=1000, f_bfree=20, f_bavail=10,
        f_files=1000, f_favail=500))
    result = manager.disk_state(Path("/"))
    assert result["total_bytes"] == 100_000
    assert result["used_bytes"] == 80_000
    assert result["free_all_bytes"] == 20_000
    assert result["free_bytes"] == 10_000
    assert result["reserved_bytes"] == 10_000
