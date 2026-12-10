# HES Master Checkpoint — 2026-12-10
## Exchange Sequence Semantics Guard laboratory

### Scope and source contract
- The controlling research contract is `HES_Trade_Agent__Exchange_Sequence_Semantics_and_C.md` (research version 1.0-draft, retrieved 2026-10-10).
- Sequence-like fields have no generic meaning. Authorization is exact to venue, product, endpoint, channel, message type, field path, protocol version, and declared scope.
- Current Tabdeal FAPI `special_margin/broadcast` `trade.sequence` remains UNKNOWN/opaque. No monotonicity, uniqueness, contiguity, gap detection, identity conflict, or cross-reconnect comparison is permitted.
- Raw payload evidence and receive/venue timestamps must be preserved by the upstream adapter/storage layer. Guard returns the exact raw bytes as passthrough plus SHA-256; Guard itself is not a durable archive and does not synthesize timestamps.

### Current implementation
- Guard candidate PR: #609 — OPEN / DRAFT / unmerged.
- Branch: `feat/sequence-semantics-guard-lab-v1-20261210`.
- Exact head: `048d693bec5f877746252ff56cea78b3d0bb9c41`.
- Files: `forward/sequence_semantics_guard_v1.py`, `tests/test_sequence_semantics_guard_v1.py`.
- Reuses the canonical pinned `SequenceSemanticsRegistryV1.load_default()` and `SequenceIntegrityV2`; no parallel registry/engine.
- Unknown/unverified semantics stay opaque; payload byte bound defaults to 1 MiB; in-memory record state is bounded; exact contract/scope checks and reconnect epoch reset are enforced.
- Every result remains `NO_TRADE_ONLY`; `execution_allowed=False`.
- Oversized/malformed/invalid inputs fail closed. Raw bytes are passed through for accepted-size observations; digest is supplied. The caller must persist bytes/timestamps durably before any later processing.

### Supervisor integration
- Existing Supervisor PR #247 remains OPEN / DRAFT / unmerged, exact source head `455c4e417c93e53d0d31fdb421f9f401b696d424`.
- Standalone Guard PR #609 intentionally does not import unmerged #247, preventing a hidden dependency and keeping the Guard independently testable.
- Combined integration harness PR #611 is OPEN / DRAFT / unmerged. It layers the exact #247 Supervisor source with current Guard code and tests lifecycle-only journaling, no raw-payload leakage into the lifecycle ledger, and interruption invalidating continuity.
- Superseded stale integration PR #610 was closed unmerged; do not revive it.

### Verification status at checkpoint
- PR #609 exact-head HES Full Regression Gate: PASS.
- PR #609 exact-head Forward Integration Verification v1: PASS.
- PR #609 workflows: 31/32 completed successfully; 1 exact-head full-repository pytest run still in progress at checkpoint time; no failures reported in the 32-workflow set so far.
- PR #611 exact-head combined integration: full-repository pytest and browser smoke workflows still in progress at checkpoint time; no failure reported yet.
- Earlier failed full regression was traced to an invalid test dependency: the Supervisor source exists only on unmerged PR #247 and was absent from the standalone PR #609 branch. The integration test was removed from #609 and isolated in #611. This is a branch-composition issue, not a reason to copy or alter #247's implementation.

### Hard safety decisions
- No merge, deployment, Production wiring, VPS changes, sockets, live collectors, services, dashboard changes, orders, or capital changes.
- No edits to PR #247 or the canonical registry.
- Keep #609 and #611 Draft/HOLD until exact-head CI is complete and independent review closes remaining findings.
- Do not claim Guard has durable payload retention; that responsibility remains with the upstream capture/archive layer.

### Next actions — avoid repeating completed work
1. Read exact-head final status for #609 and #611; inspect any failing job logs before changing code.
2. Run focused hostile tests for payload byte limit, scope mismatch, reconnect epoch, malformed bytes, state bound, and journal separation.
3. Independently review symlink/path safety of the #247 ledger and verify combined tests run against the exact PR #247 source commit.
4. Update this checkpoint and PR descriptions with final evidence; only then decide whether a further isolated review PR is needed.
5. Keep all PRs unmerged and Production untouched pending explicit acceptance.
