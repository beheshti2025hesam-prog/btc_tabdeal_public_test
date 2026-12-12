"""Fail-closed accounting for current Dropbox files plus every retained revision."""
from __future__ import annotations

from typing import Any


def evaluate_retained_footprint(
    current_files: list[dict[str, Any]],
    revision_manifest: dict[str, Any] | None,
    *,
    cap_bytes: int = 400_000_000,
    reserve_bytes: int = 0,
) -> dict[str, Any]:
    """Count every revision, including the current revision, without deduplication.

    A complete v2 inventory must map every current file path to its full ordered
    revision list. Incomplete metadata never authorizes a remote write or prune.
    """
    if cap_bytes <= 0 or reserve_bytes < 0:
        raise ValueError("invalid_capacity_limits")

    current: dict[str, int] = {}
    for row in current_files:
        path = str(row.get("path", "")).strip("/")
        size = int(row.get("size_bytes", -1))
        if not path or size < 0 or path in current:
            raise ValueError("invalid_or_duplicate_current_file_inventory")
        current[path] = size

    current_bytes = sum(current.values())
    result: dict[str, Any] = {
        "schema": "hes_dropbox_retained_footprint_gate_v1",
        "cap_bytes": cap_bytes,
        "reserve_bytes": reserve_bytes,
        "current_file_count": len(current),
        "current_file_bytes": current_bytes,
        "revision_inventory_complete": False,
        "revision_record_count": None,
        "logical_revision_bytes": None,
        "unversioned_current_file_bytes": None,
        "retained_version_bytes": None,
        "projected_retained_bytes": None,
        "known_revision_bytes_lower_bound": None,
        "status": "BLOCKED_REVISION_INVENTORY_INCOMPLETE",
        "write_permitted": False,
        "reasons": [],
    }

    current_over_cap = current_bytes > cap_bytes
    if current_over_cap:
        result["reasons"].append("CURRENT_FILES_OVER_CAP")

    if not isinstance(revision_manifest, dict):
        result["reasons"].append("REVISION_INVENTORY_MISSING")
        return result

    summary = revision_manifest.get("summary")
    if isinstance(summary, dict):
        try:
            result["known_revision_bytes_lower_bound"] = int(summary.get("logical_revision_bytes", 0))
        except (TypeError, ValueError):
            result["known_revision_bytes_lower_bound"] = None

    coverage = revision_manifest.get("coverage")
    files = revision_manifest.get("files")
    if (
        revision_manifest.get("schema") != "hes_dropbox_revision_inventory_v2"
        or not isinstance(coverage, dict)
        or coverage.get("complete") is not True
        or not isinstance(files, list)
    ):
        result["reasons"].append("REVISION_INVENTORY_INCOMPLETE_OR_UNSUPPORTED_SCHEMA")
        if result["known_revision_bytes_lower_bound"] and result["known_revision_bytes_lower_bound"] > cap_bytes:
            result["reasons"].append("KNOWN_REVISION_BYTES_ALREADY_OVER_CAP")
        return result

    inventory_errors: list[str] = []
    coverage_paths = coverage.get("current_file_paths")
    if not isinstance(coverage_paths, list):
        result["reasons"].append("REVISION_COVERAGE_PATHS_MISSING")
        return result
    expected_paths = set(current)
    declared_paths = {str(x).strip("/") for x in coverage_paths}
    file_paths = {str(x.get("path", "")).strip("/") for x in files if isinstance(x, dict)}
    if len(coverage_paths) != len(expected_paths) or declared_paths != expected_paths or file_paths != expected_paths or len(files) != len(expected_paths):
        result["reasons"].append("REVISION_COVERAGE_DOES_NOT_MATCH_CURRENT_FILES")
        return result
    try:
        declared_file_count = int(coverage.get("current_file_count", -1))
    except (TypeError, ValueError):
        declared_file_count = -1
    if declared_file_count != len(current):
        result["reasons"].append("REVISION_CURRENT_FILE_COUNT_MISMATCH")
        return result

    revision_bytes = 0
    revision_count = 0
    unversioned_bytes = 0
    for file_row in files:
        path = str(file_row.get("path", "")).strip("/")
        revisions = file_row.get("revisions")
        if not isinstance(revisions, list):
            inventory_errors.append(f"REVISION_LIST_INVALID:{path}")
            continue
        if not revisions:
            unversioned = file_row.get("current_size_bytes")
            if unversioned is None or int(unversioned) != current[path]:
                inventory_errors.append(f"UNVERSIONED_CURRENT_SIZE_MISMATCH:{path}")
                continue
            unversioned_bytes += current[path]
            continue
        for revision in revisions:
            if not isinstance(revision, dict) or not revision.get("rev"):
                inventory_errors.append(f"REVISION_RECORD_INVALID:{path}")
                continue
            try:
                size = int(revision["size_bytes"])
            except (KeyError, TypeError, ValueError):
                inventory_errors.append(f"REVISION_SIZE_MISSING:{path}")
                continue
            if size < 0:
                inventory_errors.append(f"REVISION_SIZE_INVALID:{path}")
                continue
            revision_bytes += size
            revision_count += 1
        try:
            latest_size = int(revisions[0]["size_bytes"])
        except (IndexError, KeyError, TypeError, ValueError):
            inventory_errors.append(f"LATEST_REVISION_MISSING:{path}")
        else:
            if latest_size != current[path]:
                inventory_errors.append(f"LATEST_REVISION_SIZE_MISMATCH:{path}")

    declared_records = coverage.get("revision_record_count")
    try:
        declared_records = int(declared_records)
    except (TypeError, ValueError):
        declared_records = -1
    if declared_records != revision_count:
        inventory_errors.append("REVISION_RECORD_COUNT_MISMATCH")
    if isinstance(summary, dict):
        try:
            declared_bytes = int(summary.get("logical_revision_bytes", -1))
        except (TypeError, ValueError):
            declared_bytes = -1
        if declared_bytes != revision_bytes:
            inventory_errors.append("LOGICAL_REVISION_BYTES_MISMATCH")
    else:
        inventory_errors.append("REVISION_SUMMARY_MISSING")

    retained_bytes = revision_bytes + unversioned_bytes
    projected_bytes = retained_bytes + reserve_bytes
    result.update({
        "revision_inventory_complete": not inventory_errors,
        "revision_record_count": revision_count,
        "logical_revision_bytes": revision_bytes,
        "unversioned_current_file_bytes": unversioned_bytes,
        "retained_version_bytes": retained_bytes,
        "projected_retained_bytes": projected_bytes,
    })
    if inventory_errors:
        result["reasons"].extend(inventory_errors)
        result["status"] = "BLOCKED_REVISION_INVENTORY_INCOMPLETE"
        return result
    if current_over_cap:
        result["status"] = "FAIL_CURRENT_FILES_OVER_CAP"
        return result
    if retained_bytes > cap_bytes:
        result["status"] = "FAIL_RETAINED_VERSIONS_OVER_CAP"
        result["reasons"].append("RETAINED_VERSIONS_OVER_CAP")
    elif projected_bytes > cap_bytes:
        result["status"] = "BLOCKED_RESERVED_CAPACITY"
        result["reasons"].append("RESERVED_CAPACITY_EXCEEDS_CAP")
    else:
        result["status"] = "PASS"
        result["write_permitted"] = True
    return result
