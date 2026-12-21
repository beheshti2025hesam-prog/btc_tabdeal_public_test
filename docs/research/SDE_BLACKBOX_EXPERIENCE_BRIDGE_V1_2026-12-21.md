# SDE Wave 02 → Blackbox experience bridge v1

## Decision

Wave 02 historical events may enter Blackbox only as reference-only `FAMILY_RESEARCH`
experiences. They are not Paper fills, Shadow outcomes, TRAIN/OOS outcomes, or
qualified strategy-performance evidence.

The bridge is deliberately read-only. `preview_sde_wave02_experiences()` verifies
the frozen report and all six journals, then returns experience-memory-shaped
references. It does not append them. A separately reviewed caller may explicitly
pass the returned events to `append_experience_events()`.

## Required source integrity

The bridge verifies:

- report schema, frozen 2021–2024 row count, six expected split/hypothesis ledgers;
- research-only authority flags and disabled candidate/execution/order/Paper authority;
- costs remain unverified and 2025 remains unread and unauthorized;
- each journal's exact file SHA-256, event count, terminal event hash and per-event
  SHA-256 chain;
- hypothesis, split, preregistration, data-manifest, evaluator and regime-policy
  hashes on every journal event;
- safe repository-relative source paths, rejecting symlinks and path traversal.

## Blackbox mapping

Each SDE event becomes a reference-only Blackbox experience:

- `experience_type=FAMILY_RESEARCH`;
- `training_eligible=false`, `provenance_complete=false`,
  `costs_verified=false`, `net_r=null`;
- hypothesis, split, event type and all upstream hashes are retained as explicit
  research metadata;
- Bull/Bear/Range map to Blackbox's BULLISH/BEARISH/RANGE labels. TRANSITION and
  INSUFFICIENT_DATA map to NO_TRADE context, not a directional trade.

This preserves the SDE learning trace without letting historical OHLC research
pollute Blackbox's verified Paper/OOS performance cohort or hypothesis acceptance.

## Validation

The focused test suite covers six-ledger ingestion, non-eligibility invariants,
source-byte tampering, hash-chain tampering, authority escalation, cost/2025
boundary mutation, and symlink rejection.

No production runtime, Mother policy, Risk Gate, Paper activation, execution,
deployment, mainline merge or orders are changed by this bridge.
