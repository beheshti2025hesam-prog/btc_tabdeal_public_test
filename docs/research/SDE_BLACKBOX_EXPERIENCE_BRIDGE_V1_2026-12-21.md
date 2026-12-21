# SDE Wave 02 → Blackbox experience bridge v1

## Decision

Wave 02 historical events may enter Blackbox only as reference-only `FAMILY_RESEARCH`
experiences. They are not Paper fills, Shadow outcomes, TRAIN/OOS outcomes, or
qualified strategy-performance evidence.

The default `preview_sde_wave02_experiences()` path is read-only. It verifies
the frozen report and all six journals, then returns experience-memory-shaped
references without appending them. The separate
`append_sde_wave02_experiences(..., confirm_research_only=True)` operation requires
explicit opt-in, uses the canonical idempotent Blackbox append function, and still
cannot change any eligibility flags.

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
boundary mutation, symlink rejection, explicit append opt-in, and idempotent replay.

The focused GitHub Actions workflow also hydrates the frozen Wave 02 report and six
journals from exact PR #729 head `9becd771c3c069d60715325db95fd5ebf85b6d9d`
into its ephemeral CI workspace, then runs a real-artifact integration test through
the read-only preview. This is intentionally separate from the synthetic adversarial fixtures. The test
then round-trips the resulting events through Blackbox's canonical append/read API
inside pytest's disposable temporary directory, checking idempotent replay and
preservation of all ineligibility flags. No persistent Blackbox memory is written.

No production runtime, Mother policy, Risk Gate, Paper activation, execution,
deployment, mainline merge or orders are changed by this bridge.
