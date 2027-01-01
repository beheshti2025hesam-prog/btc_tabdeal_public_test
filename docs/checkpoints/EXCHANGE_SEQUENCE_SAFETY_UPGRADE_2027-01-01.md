# HES Exchange Sequence Semantics — Safety Upgrade and Roadmap

**Decision date:** 2027-01-01  
**Source:** `HES_Trade_Agent__Exchange_Sequence_Semantics_and_C.md` (research v1.0-draft, retrieved 2026-10-10)  
**Status:** Accepted as permanent architecture and roadmap requirement. This is a documentation/decision record, not an implementation-completion claim.

## Purpose

Prevent corrupt, duplicated, missing, reordered or stale exchange events from silently influencing HES market state, SDE/Blackbox research, strategy decisions or any later execution path.

## Current project baseline to preserve

The repository already contains sequence-related foundations, including:
- `forward/sequence_semantics_v1.py`
- `forward/sequence_semantics_registry_v1.py`
- `forward/sequence_semantics_registry_v1.json`
- `docs/protocol/sequence_semantics_registry_v1.json`
- `docs/documentation/EXCHANGE_SEQUENCE_SEMANTICS_RESEARCH_DIGEST_2026-10-10.md`
- `docs/checkpoints/SEQUENCE_CAPABILITY_STALENESS_2026-11-16.md`
- `.github/workflows/sequence-protocol-drift-watch-v1.yml`
- Existing sequence/Tabdeal collector regression tests.

The exact current code coverage and integration state must be re-audited on the target HEAD before changing implementation. Reuse these components and prior evidence; do not create a parallel registry, collector, supervisor, drift monitor or recovery path.

## Core protocol contract

The registry scope is the complete tuple:

`(venue, product, endpoint, channel, message_type, field_path, protocol_version)`

Session/connection epoch is part of the event evidence and comparison scope whenever the protocol does not explicitly permit cross-session comparison.

Capabilities are independent:
- event identity / uniqueness;
- exact-payload replay handling;
- ordering within scope;
- contiguity within scope;
- order-book update-range or previous/current linkage;
- gap detection;
- snapshot bootstrap and reset semantics;
- cross-reconnect comparability;
- checksum validation.

Unknown is not false and never authorizes a capability. A timestamp or numeric ID never creates ordering semantics by itself.

## Tabdeal-specific hard boundary

The reviewed official contract did not define the inner FAPI/Margin broadcast trade object or the meaning of `trade.sequence`. The project-owner-recorded Tabdeal response dated 2026-11-04 says not to assume uniqueness, ordering, consecutiveness, replay, gap detection or deduplication; depth sequence is separate and REST reconciliation is approximate.

Therefore:
- treat `trade.sequence` as opaque metadata;
- do not use it as an event identity, deduplication key, conflict key, ordering key, gap detector or cross-reconnect comparator;
- keep Spot depth, FAPI periodic depth, FAPI aggregate-depth REST and FAPI broadcast trades as separate adapter contracts;
- do not infer a WebSocket sequence contract from the REST `sequence` example;
- require newer authoritative, scope-specific evidence and tests before changing any capability from unknown.

## Required safety behavior

- Exact byte-identical raw-payload replay may be classified separately using a payload hash, only where the adapter contract allows it. Repeated opaque numeric values with different payloads are not automatically conflicts.
- Proven identity reuse with a different semantic payload is a conflict only inside its documented scope.
- Numeric gaps are actionable only for a documented contiguous update range/link.
- On reconnect, create a new session epoch; resubscribe and rebuild state from the exact documented snapshot procedure where available.
- If no snapshot/delta synchronization contract exists, do not claim a synchronized book.
- Missing required fields, schema drift, stale feed/heartbeat, timestamp-unit or clock anomaly, corrupt checkpoint, checksum mismatch, broken documented linkage and ambiguous identity force the affected state to `DEGRADED` / `NO_TRADE_ONLY`.
- Preserve raw payload, payload hash, venue and receive timestamps, endpoint/topic, symbol, connection/session epoch, schema fingerprint and registry revision for audit/replay.

## Implementation roadmap and acceptance

### P0 — audit and close safety gaps
1. Inspect exact target HEAD and map current registry, capability freshness, collector, adapter, observation supervisor and drift workflow to every invariant in this record.
2. Confirm scope isolation across venue, product, endpoint, channel, message type, field path, protocol version and session epoch.
3. Prove Tabdeal opaque `trade.sequence` cannot cause deduplication, conflict, ordering, gap or reconnect decisions.
4. Prove fail-closed lifecycle: `UNKNOWN → OBSERVING → SYNCHRONIZED → DEGRADED → NO_TRADE_ONLY`; only a valid adapter-specific recovery can restore synchronization.
5. Separate exact-payload replay from event-ID deduplication; prove byte-identical replay is idempotent where permitted and same opaque ID/different payload is not silently discarded.
6. Keep strategy/decision consumers blocked while required feed integrity is unknown or degraded.

### P1 — recovery and adversarial evidence
1. Test documented snapshot/buffer/delta/bootstrap/reset/checksum behavior separately for every stateful adapter. Never transplant Binance rules to Tabdeal or another venue.
2. Extend deterministic tests for opaque repeats, exact replay, proven identity conflicts, missing/changed fields, gaps, backwards/reset IDs, keepalives, batched trades, JSON bool-vs-int, timestamp units, reconnect epochs, corrupt checkpoints and checksum mismatch.
3. Add property-based tests: unknown/non-contiguous IDs never infer loss by arithmetic; scope/session changes prevent comparisons; malformed state cannot recover without a fresh valid bootstrap.
4. Reuse the existing 90-day capability freshness policy and protocol drift-watch workflow. Pin source hashes and schema fingerprints only when grounded in primary documentation or provenance-bearing captures.
5. Obtain Tabdeal clarification for broadcast trade schema, sequence scope/meaning, replay/reconnect behavior and any relationship to REST depth sequence. Capture evidence read-only and with provenance.

### P2 — operational promotion
1. Exact-head CI and all relevant regression workflows pass.
2. Bounded reconnect/soak tests and monitoring show feed-health transitions and alert visibility.
3. Recovery and rollback are reproducible and leave no stale book/session state.
4. A capability promotion is append-only, source-pinned, reviewed and limited to the exact scope proven.
5. Strategy consumers remain `NO_TRADE_ONLY` until every upstream data-integrity gate passes.

## Release and authority boundary

Research/documentation changes do not authorize live collectors, production state mutation, Paper/Live activation, orders, deployment, capital mutation or changes to Mother/Confirmation/Risk Gate. 2025 historical data remains sealed. No acceptance claim is made until exact-head evidence exists.

## Traceability

- Research digest: `docs/documentation/EXCHANGE_SEQUENCE_SEMANTICS_RESEARCH_DIGEST_2026-10-10.md`
- Registry: `docs/protocol/sequence_semantics_registry_v1.json`
- Freshness gate: `docs/checkpoints/SEQUENCE_CAPABILITY_STALENESS_2026-11-16.md`
- Drift workflow: `.github/workflows/sequence-protocol-drift-watch-v1.yml`
