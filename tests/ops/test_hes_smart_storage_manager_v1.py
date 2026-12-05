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



def test_application_runtime_budget_is_separate_from_evidence_backup_and_temp():
    from scripts.ops.hes_smart_storage_manager_v1 import storage_budget
    items=[
      {"path":"/opt/hes-trade-agent/releases","allocated_bytes":1000,"logical_allocated_bytes":1000,"unique_allocated_bytes":600,"shared_inode_path_bytes":400,"ownership_scope":"HES_PROJECT"},
      {"path":"/srv/hes-evidence/gateio","allocated_bytes":100,"logical_allocated_bytes":100,"unique_allocated_bytes":100,"shared_inode_path_bytes":0,"ownership_scope":"HES_EVIDENCE"},
      {"path":"/var/backups/hes-trade-agent/encrypted-local","allocated_bytes":200,"logical_allocated_bytes":200,"unique_allocated_bytes":200,"shared_inode_path_bytes":0,"ownership_scope":"HES_BACKUP"},
      {"path":"/tmp/hes-review","allocated_bytes":300,"logical_allocated_bytes":300,"unique_allocated_bytes":300,"shared_inode_path_bytes":0,"ownership_scope":"HES_TEMP"},
      {"path":"/var/lib/hes-runtime","allocated_bytes":400,"logical_allocated_bytes":400,"unique_allocated_bytes":400,"shared_inode_path_bytes":0,"ownership_scope":"HES_RUNTIME"},
    ]
    summary={"scan_errors":0,"unclassified_temp_items":0,"unclassified_temp_bytes":0,"missing_roots":[],"global_inode_dedup":True}
    result=storage_budget(items,target_gb=5,scan_summary=summary)
    app=result["application_runtime"]
    assert app["target_bytes"]==10_000_000_000
    assert app["strictly_less_than_target_required"] is True
    assert app["unique_allocated_bytes"]==1000
    assert app["logical_path_bytes"]==1400
    assert app["shared_inode_path_bytes_not_double_counted"]==400
    assert app["components_bytes"]=={"project_checkout":600,"hes_runtime_state_and_logs":400}
    assert app["within_target"] is True
    assert result["components_bytes"]["independent_evidence_store"]==100
    assert result["components_bytes"]["local_backups_and_offsite_staging"]==200
    assert result["components_bytes"]["hes_owned_temporary_and_restore_artifacts"]==300


def test_application_runtime_budget_uses_strict_less_than_10gb_boundary():
    from scripts.ops.hes_smart_storage_manager_v1 import storage_budget
    items=[
      {"path":"/opt/hes-trade-agent/releases","allocated_bytes":9_999_999_999,"logical_allocated_bytes":9_999_999_999,"unique_allocated_bytes":9_999_999_999,"shared_inode_path_bytes":0,"ownership_scope":"HES_PROJECT"},
      {"path":"/var/lib/hes-runtime","allocated_bytes":1,"logical_allocated_bytes":1,"unique_allocated_bytes":1,"shared_inode_path_bytes":0,"ownership_scope":"HES_RUNTIME"},
    ]
    summary={"scan_errors":0,"unclassified_temp_items":0,"unclassified_temp_bytes":0,"missing_roots":[],"global_inode_dedup":True}
    app=storage_budget(items,target_gb=5,scan_summary=summary)["application_runtime"]
    assert app["unique_allocated_bytes"]==10_000_000_000
    assert app["within_target"] is False
    assert app["over_target_bytes"]==0
    assert app["bytes_over_strict_limit"]==1
