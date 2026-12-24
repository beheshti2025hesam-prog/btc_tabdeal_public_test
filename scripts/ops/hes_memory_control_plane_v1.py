#!/usr/bin/env python3
"""Pure, fail-closed policy primitives for the HES Memory Control Plane.

This module stores no payloads and performs no filesystem, network, backup,
compression, retention, or deletion operations. Existing IDLM and Smart
Cleanup managers remain the sources of inventory and dependency evidence.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime
import re
from typing import Any, Mapping

SCHEMA_VERSION = "hes_memory_control_plane_v1"
LAYERS = frozenset({
    "operational_memory",
    "smart_compressed_memory",
    "development_archive",
    "independent_backup",
    "smart_recovery",
})
OPERATION_STATES = frozenset({
    "PROPOSED", "PREFLIGHT_PASSED", "STAGED", "VERIFIED", "COMMITTED",
    "BLOCKED", "ROLLBACK_REQUIRED", "ROLLED_BACK",
})
_ALLOWED_TRANSITIONS = {
    "PROPOSED": {"PREFLIGHT_PASSED", "BLOCKED"},
    "PREFLIGHT_PASSED": {"STAGED", "BLOCKED"},
    "STAGED": {"VERIFIED", "BLOCKED", "ROLLBACK_REQUIRED"},
    "VERIFIED": {"COMMITTED", "BLOCKED", "ROLLBACK_REQUIRED"},
    "ROLLBACK_REQUIRED": {"ROLLED_BACK", "BLOCKED"},
    "COMMITTED": set(),
    "BLOCKED": set(),
    "ROLLED_BACK": set(),
}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _is_aware_iso8601(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_data_object(item: Mapping[str, Any]) -> list[str]:
    """Return validation errors; never silently repair incomplete metadata."""
    errors: list[str] = []
    required = (
        "object_id", "logical_name", "layer_id", "object_type",
        "classification", "producer", "created_at", "last_verified_at",
    )
    for key in required:
        if not isinstance(item.get(key), str) or not item[key].strip():
            errors.append(f"MISSING_OR_INVALID:{key}")
    if item.get("layer_id") not in LAYERS:
        errors.append("UNKNOWN_LAYER")
    for key in ("created_at", "last_verified_at"):
        if key in item and not _is_aware_iso8601(item.get(key)):
            errors.append(f"INVALID_TIME:{key}")
    return errors


def validate_replica(item: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    required = (
        "replica_id", "object_id", "location_uri", "version_id",
        "hash_algorithm", "hash", "independence_domain", "state",
    )
    for key in required:
        if not isinstance(item.get(key), str) or not item[key].strip():
            errors.append(f"MISSING_OR_INVALID:{key}")
    if item.get("hash_algorithm") == "sha256" and not _SHA256_RE.fullmatch(str(item.get("hash", ""))):
        errors.append("INVALID_SHA256")
    size = item.get("size_bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        errors.append("INVALID_SIZE_BYTES")
    return errors


def dependency_closure(
    root_ids: set[str],
    edges: list[Mapping[str, Any]],
    known_object_ids: set[str],
) -> dict[str, Any]:
    """Resolve transitive dependencies; unknown nodes and cycles fail closed."""
    adjacency: dict[str, set[str]] = defaultdict(set)
    unknown_edges: list[dict[str, str]] = []
    for edge in edges:
        source = str(edge.get("source_id", ""))
        target = str(edge.get("target_id", ""))
        if not source or not target or source not in known_object_ids or target not in known_object_ids:
            unknown_edges.append({"source_id": source, "target_id": target})
            continue
        adjacency[source].add(target)

    visited: set[str] = set()
    active: set[str] = set()
    cycle_nodes: set[str] = set()

    def visit(node: str) -> None:
        if node in active:
            cycle_nodes.add(node)
            return
        if node in visited:
            return
        active.add(node)
        for child in sorted(adjacency.get(node, set())):
            if child in active:
                cycle_nodes.update({node, child})
            else:
                visit(child)
        active.remove(node)
        visited.add(node)

    for root in sorted(root_ids):
        if root not in known_object_ids:
            unknown_edges.append({"source_id": root, "target_id": ""})
        else:
            visit(root)

    closure: set[str] = set()
    queue = deque(sorted(root_ids & known_object_ids))
    while queue:
        node = queue.popleft()
        if node in closure:
            continue
        closure.add(node)
        queue.extend(sorted(adjacency.get(node, set()) - closure))

    return {
        "status": "UNKNOWN" if unknown_edges or cycle_nodes else "PASS",
        "object_ids": sorted(closure),
        "unknown_edges": unknown_edges,
        "cycle_nodes": sorted(cycle_nodes),
    }


def transition_operation(
    current_state: str,
    next_state: str,
    *,
    evidence_refs: list[str] | None = None,
    approval_ref: str | None = None,
) -> dict[str, Any]:
    """Validate a state transition only; it does not execute the operation."""
    if current_state not in OPERATION_STATES or next_state not in OPERATION_STATES:
        return {"allowed": False, "reason": "UNKNOWN_STATE"}
    if next_state not in _ALLOWED_TRANSITIONS.get(current_state, set()):
        return {"allowed": False, "reason": "ILLEGAL_TRANSITION"}
    if next_state in {"PREFLIGHT_PASSED", "STAGED", "VERIFIED"} and (
        not isinstance(evidence_refs, list)
        or not evidence_refs
        or any(not isinstance(ref, str) or not ref.strip() for ref in evidence_refs)
    ):
        return {"allowed": False, "reason": "EVIDENCE_REQUIRED"}
    if next_state == "COMMITTED" and (
        not isinstance(approval_ref, str) or not approval_ref.strip()
    ):
        return {"allowed": False, "reason": "HUMAN_APPROVAL_REQUIRED"}
    if next_state == "VERIFIED" and not evidence_refs:
        return {"allowed": False, "reason": "VERIFICATION_EVIDENCE_REQUIRED"}
    return {"allowed": True, "reason": "TRANSITION_VALIDATED"}


def evaluate_delete(
    *,
    object_id: str,
    source_domain: str,
    dependency_graph: Mapping[str, Any],
    remaining_replicas: list[Mapping[str, Any]],
    retention_hold: bool,
    active_rollback_compatibility: str,
    human_approval_ref: str | None,
) -> dict[str, Any]:
    """Return ALLOW/DENY/UNKNOWN; never performs deletion.

    ALLOW requires a hash-valid, readable replica in a different independence
    domain, a successful independent-host restore including dependencies,
    a complete dependency graph, compatible active/rollback readers and
    writers, no retention hold, and explicit human approval.
    """
    blockers: list[str] = []
    unknowns: list[str] = []

    if not isinstance(object_id, str) or not object_id.strip() or not isinstance(source_domain, str) or not source_domain.strip():
        unknowns.append("SOURCE_ID_OR_DOMAIN_MISSING")
    if dependency_graph.get("status") != "PASS":
        unknowns.append("DEPENDENCY_GRAPH_NOT_PROVEN_COMPLETE")
    if object_id not in dependency_graph.get("object_ids", []):
        unknowns.append("OBJECT_NOT_IN_DEPENDENCY_CLOSURE")
    if dependency_graph.get("unknown_edges") or dependency_graph.get("cycle_nodes"):
        unknowns.append("DEPENDENCY_GRAPH_HAS_UNKNOWNS_OR_CYCLES")
    if retention_hold is True:
        blockers.append("RETENTION_HOLD_ACTIVE")
    elif retention_hold is not False:
        unknowns.append("RETENTION_HOLD_STATE_UNKNOWN")
    if active_rollback_compatibility != "PASS":
        unknowns.append("ACTIVE_ROLLBACK_COMPATIBILITY_NOT_PROVEN")
    if not isinstance(human_approval_ref, str) or not human_approval_ref.strip():
        unknowns.append("HUMAN_APPROVAL_MISSING")

    valid_independent_replica = False
    for replica in remaining_replicas:
        if replica.get("object_id") != object_id:
            continue
        if replica.get("independence_domain") == source_domain:
            continue
        if (
            replica.get("hash_valid") is True
            and replica.get("readable") is True
            and replica.get("independent_host_restore_status") == "PASS"
            and replica.get("dependencies_included") is True
        ):
            valid_independent_replica = True
            break
    if not valid_independent_replica:
        unknowns.append("NO_PROVEN_INDEPENDENT_RESTORABLE_REPLICA")

    if blockers:
        decision = "DENY"
    elif unknowns:
        decision = "UNKNOWN"
    else:
        decision = "ALLOW"
    return {
        "decision": decision,
        "object_id": object_id,
        "blockers": sorted(set(blockers)),
        "unknowns": sorted(set(unknowns)),
        "deletion_performed": False,
    }
