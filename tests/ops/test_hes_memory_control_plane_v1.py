from scripts.ops.hes_memory_control_plane_v1 import (
    dependency_closure,
    evaluate_delete,
    transition_operation,
    validate_data_object,
    validate_replica,
)


def valid_object():
    return {
        "object_id": "hes:journal:trade:v1",
        "logical_name": "trade journal",
        "layer_id": "operational_memory",
        "object_type": "append_only_journal",
        "classification": "critical",
        "producer": "mother",
        "created_at": "2026-12-24T08:00:00Z",
        "last_verified_at": "2026-12-24T08:01:00+00:00",
    }


def valid_replica():
    return {
        "replica_id": "replica-1",
        "object_id": "hes:journal:trade:v1",
        "location_uri": "restic://independent-host/snapshot-1",
        "version_id": "v1",
        "size_bytes": 1024,
        "hash_algorithm": "sha256",
        "hash": "a" * 64,
        "independence_domain": "independent-host-b",
        "state": "VERIFIED",
    }


def test_valid_data_object_and_replica_pass_schema_checks():
    assert validate_data_object(valid_object()) == []
    assert validate_replica(valid_replica()) == []


def test_unknown_layer_and_naive_timestamp_are_rejected():
    item = valid_object()
    item["layer_id"] = "sixth_store"
    item["created_at"] = "2026-12-24T08:00:00"
    errors = validate_data_object(item)
    assert "UNKNOWN_LAYER" in errors
    assert "INVALID_TIME:created_at" in errors


def test_replica_rejects_bad_hash_and_negative_size():
    item = valid_replica()
    item["hash"] = "not-a-hash"
    item["size_bytes"] = -1
    errors = validate_replica(item)
    assert "INVALID_SHA256" in errors
    assert "INVALID_SIZE_BYTES" in errors


def test_dependency_closure_resolves_transitive_dependencies():
    result = dependency_closure(
        {"A"},
        [
            {"source_id": "A", "target_id": "B"},
            {"source_id": "B", "target_id": "C"},
        ],
        {"A", "B", "C"},
    )
    assert result["status"] == "PASS"
    assert result["object_ids"] == ["A", "B", "C"]


def test_dependency_closure_fails_closed_for_unknown_nodes():
    result = dependency_closure(
        {"A"},
        [{"source_id": "A", "target_id": "MISSING"}],
        {"A"},
    )
    assert result["status"] == "UNKNOWN"
    assert result["unknown_edges"]


def test_dependency_closure_fails_closed_for_cycles():
    result = dependency_closure(
        {"A"},
        [
            {"source_id": "A", "target_id": "B"},
            {"source_id": "B", "target_id": "A"},
        ],
        {"A", "B"},
    )
    assert result["status"] == "UNKNOWN"
    assert result["cycle_nodes"]


def valid_delete_kwargs():
    return {
        "object_id": "hes:journal:trade:v1",
        "source_domain": "production-vps",
        "dependency_graph": {
            "status": "PASS",
            "object_ids": ["hes:journal:trade:v1", "hes:config:v1"],
            "unknown_edges": [],
            "cycle_nodes": [],
        },
        "remaining_replicas": [{
            "object_id": "hes:journal:trade:v1",
            "independence_domain": "independent-host-b",
            "hash_valid": True,
            "readable": True,
            "independent_host_restore_status": "PASS",
            "dependencies_included": True,
        }],
        "retention_hold": False,
        "active_rollback_compatibility": "PASS",
        "human_approval_ref": "approval:change-123",
    }


def test_delete_is_allowed_only_with_independent_restorable_copy_and_approval():
    result = evaluate_delete(**valid_delete_kwargs())
    assert result["decision"] == "ALLOW"
    assert result["deletion_performed"] is False


def test_delete_denied_when_retention_hold_is_active():
    kwargs = valid_delete_kwargs()
    kwargs["retention_hold"] = True
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "DENY"
    assert "RETENTION_HOLD_ACTIVE" in result["blockers"]


def test_delete_unknown_without_independent_host_restore_proof():
    kwargs = valid_delete_kwargs()
    kwargs["remaining_replicas"][0]["independent_host_restore_status"] = "NOT_PROVEN"
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    assert "NO_PROVEN_INDEPENDENT_RESTORABLE_REPLICA" in result["unknowns"]


def test_same_host_replica_does_not_satisfy_independence_gate():
    kwargs = valid_delete_kwargs()
    kwargs["remaining_replicas"][0]["independence_domain"] = "production-vps"
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"


def test_delete_unknown_for_incomplete_dependency_graph_or_compatibility():
    kwargs = valid_delete_kwargs()
    kwargs["dependency_graph"]["status"] = "UNKNOWN"
    kwargs["active_rollback_compatibility"] = "NOT_PROVEN"
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    assert "DEPENDENCY_GRAPH_NOT_PROVEN_COMPLETE" in result["unknowns"]
    assert "ACTIVE_ROLLBACK_COMPATIBILITY_NOT_PROVEN" in result["unknowns"]


def test_delete_unknown_without_human_approval():
    kwargs = valid_delete_kwargs()
    kwargs["human_approval_ref"] = None
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    assert "HUMAN_APPROVAL_MISSING" in result["unknowns"]


def test_operation_state_machine_rejects_commit_without_approval():
    result = transition_operation("VERIFIED", "COMMITTED", evidence_refs=["verify:1"])
    assert result == {"allowed": False, "reason": "HUMAN_APPROVAL_REQUIRED"}


def test_operation_state_machine_requires_evidence_and_rejects_illegal_transition():
    missing = transition_operation("PROPOSED", "PREFLIGHT_PASSED")
    illegal = transition_operation("PROPOSED", "COMMITTED", approval_ref="approval:1")
    assert missing["reason"] == "EVIDENCE_REQUIRED"
    assert illegal["reason"] == "ILLEGAL_TRANSITION"


def test_operation_state_machine_accepts_verified_path_with_evidence_and_approval():
    assert transition_operation(
        "PROPOSED", "PREFLIGHT_PASSED", evidence_refs=["preflight:1"]
    )["allowed"]
    assert transition_operation(
        "PREFLIGHT_PASSED", "STAGED", evidence_refs=["stage:1"]
    )["allowed"]
    assert transition_operation(
        "STAGED", "VERIFIED", evidence_refs=["verify:1"]
    )["allowed"]
    assert transition_operation(
        "VERIFIED", "COMMITTED", evidence_refs=["verify:1"],
        approval_ref="approval:1",
    )["allowed"]


def test_delete_unknown_when_replica_hash_or_dependency_coverage_is_not_proven():
    kwargs = valid_delete_kwargs()
    kwargs["remaining_replicas"][0]["hash_valid"] = False
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    kwargs = valid_delete_kwargs()
    kwargs["remaining_replicas"][0]["dependencies_included"] = False
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"


def test_delete_unknown_when_retention_hold_state_is_unknown():
    kwargs = valid_delete_kwargs()
    kwargs["retention_hold"] = None
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    assert "RETENTION_HOLD_STATE_UNKNOWN" in result["unknowns"]


def test_delete_unknown_when_replica_is_unreadable():
    kwargs = valid_delete_kwargs()
    kwargs["remaining_replicas"][0]["readable"] = False
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"


def test_delete_unknown_when_verified_graph_omits_target_object():
    kwargs = valid_delete_kwargs()
    kwargs["dependency_graph"]["object_ids"] = ["hes:config:v1"]
    result = evaluate_delete(**kwargs)
    assert result["decision"] == "UNKNOWN"
    assert "OBJECT_NOT_IN_DEPENDENCY_CLOSURE" in result["unknowns"]

def test_operation_state_machine_rejects_blank_evidence_references():
    blank = transition_operation(
        "PROPOSED", "PREFLIGHT_PASSED", evidence_refs=[""]
    )
    whitespace = transition_operation(
        "PROPOSED", "PREFLIGHT_PASSED", evidence_refs=["   "]
    )
    assert blank == {"allowed": False, "reason": "EVIDENCE_REQUIRED"}
    assert whitespace == {"allowed": False, "reason": "EVIDENCE_REQUIRED"}

def test_operation_state_machine_rejects_blank_approval_reference():
    blank = transition_operation(
        "VERIFIED", "COMMITTED", evidence_refs=["verify:1"], approval_ref=""
    )
    whitespace = transition_operation(
        "VERIFIED", "COMMITTED", evidence_refs=["verify:1"], approval_ref="   "
    )
    assert blank == {"allowed": False, "reason": "HUMAN_APPROVAL_REQUIRED"}
    assert whitespace == {"allowed": False, "reason": "HUMAN_APPROVAL_REQUIRED"}
