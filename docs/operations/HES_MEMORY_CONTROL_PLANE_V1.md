# HES Memory Control Plane v1

## Scope

A cross-cutting control plane over the five existing memory/storage layers. It is not a sixth data store. It owns metadata, dependency relationships, policy decisions and audit evidence only; payloads remain in their existing layers.

## Reuse boundary

- Reuse the existing IDLM v1 lifecycle inventory; do not add another recursive filesystem scanner.
- Reuse the Smart Cleanup Manager v1 dependency scan; do not add another process/systemd/cron dependency resolver.
- Reuse existing backup/archive verifiers and restore evidence. A same-host restore is not independent-host recovery proof.
- This first implementation slice is pure policy logic. It performs no filesystem, network, backup, compression, retention, move, prune, deletion, service or timer operation.

## Initial implementation

`scripts/ops/hes_memory_control_plane_v1.py` provides:
- Validation for the five allowed layer identifiers and timestamped DataObject metadata.
- Replica metadata validation, including SHA-256 shape and non-negative byte size.
- Transitive dependency closure with UNKNOWN for unknown nodes or cycles.
- An explicit operation state-transition validator.
- A three-valued deletion evaluator: ALLOW, DENY or UNKNOWN. ALLOW requires a complete dependency graph, an independent-domain replica, valid hash/readability, successful independent-host restore including dependencies, active/rollback compatibility PASS, no retention hold, and a human approval reference.

The evaluator is advisory only and always reports `deletion_performed=false`.

## Test contract

The focused tests cover schema validation, unknown layers, malformed timestamps, invalid hashes/sizes, transitive dependency resolution, unknown/cyclic dependency graphs, same-host-vs-independent restore, missing/corrupt/unreadable replicas, retention holds, missing approval and illegal operation transitions.

## Safety / rollout

- Unknown or missing evidence must never produce ALLOW.
- No metadata schema is connected to production writers yet.
- No daemon, timer, service, new scanner, or new dependency resolver is introduced.
- No production data is read or changed by the unit tests; tests use synthetic fixtures.
- Do not merge to main, deploy to VPS, activate trading, change timers/services, or delete/move/prune/overwrite data as part of this candidate.
- Next gate: run exact-head CI and independent review, then expand the contract to append-only audit-chain and dry-run operation planning. Production adapters remain read-only until their compatibility and rollback gates are proven.
