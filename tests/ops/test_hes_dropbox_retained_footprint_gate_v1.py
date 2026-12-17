from scripts.ops.hes_dropbox_retained_footprint_gate_v1 import evaluate_retained_footprint


def complete_manifest():
    return {
        "schema": "hes_dropbox_revision_inventory_v2",
        "coverage": {
            "complete": True,
            "current_file_count": 2,
            "current_file_paths": ["HES Trade Agent Backups/a.bin", "HES Trade Agent Backup Staging/b.bin"],
            "revision_record_count": 2,
        },
        "files": [
            {
                "path": "HES Trade Agent Backups/a.bin",
                "revisions": [
                    {"rev": "latest-a", "size_bytes": 10},
                    {"rev": "old-a", "size_bytes": 5},
                ],
            },
            {
                "path": "HES Trade Agent Backup Staging/b.bin",
                "revisions": [],
                "current_size_bytes": 20,
            },
        ],
        "summary": {"logical_revision_bytes": 15},
    }


def current_files():
    return [
        {"path": "HES Trade Agent Backups/a.bin", "size_bytes": 10},
        {"path": "HES Trade Agent Backup Staging/b.bin", "size_bytes": 20},
    ]


def test_counts_all_versions_without_deduplicating_and_passes_exact_cap():
    result = evaluate_retained_footprint(current_files(), complete_manifest(), cap_bytes=40, reserve_bytes=5)
    assert result["status"] == "PASS"
    assert result["revision_record_count"] == 2
    assert result["logical_revision_bytes"] == 15
    assert result["unversioned_current_file_bytes"] == 20
    assert result["retained_version_bytes"] == 35
    assert result["projected_retained_bytes"] == 40
    assert result["write_permitted"] is True


def test_reserve_must_fit_under_the_hard_cap():
    result = evaluate_retained_footprint(current_files(), complete_manifest(), cap_bytes=40, reserve_bytes=6)
    assert result["status"] == "BLOCKED_RESERVED_CAPACITY"
    assert result["write_permitted"] is False


def test_retained_revisions_over_cap_fail():
    result = evaluate_retained_footprint(current_files(), complete_manifest(), cap_bytes=34)
    assert result["status"] == "FAIL_RETAINED_VERSIONS_OVER_CAP"
    assert result["retained_version_bytes"] == 35


def test_partial_inventory_never_authorizes_a_write_even_if_summary_has_bytes():
    partial = {
        "schema": "hes_dropbox_revision_inventory_v1",
        "summary": {"logical_revision_bytes": 2_650_232_054},
        "records": [{"payload_export_status": "PENDING"}],
    }
    result = evaluate_retained_footprint(current_files(), partial, cap_bytes=400_000_000)
    assert result["status"] == "BLOCKED_REVISION_INVENTORY_INCOMPLETE"
    assert result["known_revision_bytes_lower_bound"] == 2_650_232_054
    assert "KNOWN_REVISION_BYTES_ALREADY_OVER_CAP" in result["reasons"]
    assert result["write_permitted"] is False


def test_current_file_coverage_must_be_exact():
    manifest = complete_manifest()
    manifest["coverage"]["current_file_paths"].pop()
    result = evaluate_retained_footprint(current_files(), manifest, cap_bytes=100)
    assert result["status"] == "BLOCKED_REVISION_INVENTORY_INCOMPLETE"
    assert "REVISION_COVERAGE_DOES_NOT_MATCH_CURRENT_FILES" in result["reasons"]


def test_latest_revision_must_match_current_file_size():
    manifest = complete_manifest()
    manifest["files"][0]["revisions"][0]["size_bytes"] = 9
    manifest["summary"]["logical_revision_bytes"] = 14
    result = evaluate_retained_footprint(current_files(), manifest, cap_bytes=100)
    assert result["status"] == "BLOCKED_REVISION_INVENTORY_INCOMPLETE"
    assert "LATEST_REVISION_SIZE_MISMATCH:HES Trade Agent Backups/a.bin" in result["reasons"]


def test_current_files_alone_over_cap_fail_closed():
    result = evaluate_retained_footprint(
        [{"path": "HES Trade Agent Backups/a.bin", "size_bytes": 401}],
        {"schema": "hes_dropbox_revision_inventory_v1", "summary": {"logical_revision_bytes": 0}},
        cap_bytes=400,
    )
    assert "CURRENT_FILES_OVER_CAP" in result["reasons"]
    assert result["write_permitted"] is False



def test_complete_revision_inventory_reports_current_files_over_cap_separately():
    result = evaluate_retained_footprint(current_files(), complete_manifest(), cap_bytes=25)
    assert result["revision_inventory_complete"] is True
    assert result["status"] == "FAIL_CURRENT_FILES_OVER_CAP"
    assert result["write_permitted"] is False
