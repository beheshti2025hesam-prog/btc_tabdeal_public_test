# HES Master Checkpoint — 2026-12-10
## Exchange Sequence Semantics Guard laboratory

### Controlling contract
- Basis: `HES_Trade_Agent__Exchange_Sequence_Semantics_and_C.md`, research version 1.0-draft, retrieved 2026-10-10.
- Sequence semantics are exact to venue, product, endpoint, channel, message type, field path, protocol version, and declared scope. Field names and numeric values carry no generic ordering guarantee.
- Tabdeal FAPI `special_margin/broadcast` `trade.sequence` remains UNKNOWN/opaque. No monotonicity, uniqueness, contiguity, gap detection, identity-conflict, or cross-reconnect comparison is authorized.
- Guard returns exact raw bytes as passthrough plus SHA-256 for accepted-size inputs (default 1 MiB maximum). It is not a durable archive and does not create receive/venue timestamps. The upstream adapter/storage layer must durably preserve raw payload and timestamps before downstream processing.

### Guard candidate — PR #609
- Status: OPEN / DRAFT / unmerged.
- Branch: `feat/sequence-semantics-guard-lab-v1-20261210`.
- Code head: `048d693bec5f877746252ff56cea78b3d0bb9c41`; documentation checkpoint commit: `c85ced8d53a26d708015d7a3aa9e2e01ca4b35b9`.
- Files: `forward/sequence_semantics_guard_v1.py`, `tests/test_sequence_semantics_guard_v1.py`.
- Reuses the canonical pinned `SequenceSemanticsRegistryV1.load_default()` and `SequenceIntegrityV2`; no parallel registry/engine.
- Unknown/unverified semantics stay opaque; exact contract/scope checks, reconnect epoch reset, payload-byte limit and bounded state are enforced.
- Every result remains `NO_TRADE_ONLY`; `execution_allowed=False`.
- Exact-head GitHub Actions: **32/32 PASS**. HES Full Regression Gate PASS; Forward Integration Verification v1 PASS; full repository suite **1,787 passed + 84 subtests**.
- A previous failed run was a branch-composition mistake: a test in standalone #609 imported Supervisor source that exists only on unmerged #247. That test was removed from #609; no code weakness was concealed.

### Combined Guard × Supervisor lab — PR #611
- Status: OPEN / DRAFT / unmerged; test harness only.
- Contains current Guard candidate code plus the exact Supervisor source from PR #247 head `455c4e417c93e53d0d31fdb421f9f401b696d424`.
- Tests confirm raw-byte passthrough, opaque Tabdeal sequence handling, lifecycle-only Supervisor journal (no raw payload/sequence leakage), and interruption invalidating continuity.
- Exact-head GitHub Actions: **3/3 PASS** (dashboard single-path, browser render, full repository pytest).
- Full repository suite: **1,789 passed + 84 subtests**.
- PR #610 was a stale-base draft; it was closed unmerged and must not be revived.

### Independent security review — finding on PR #247
PR #247 remains OPEN / DRAFT / unmerged and was not modified. Static review found issues that block acceptance of the combined integration:
1. Storage-root check rejects a symlink at the final root component, but does not reject symlinked ancestor components. A configured root beneath a symlinked parent can be redirected.
2. Journal read performs `is_symlink()`, then `exists()`, then `Path.open()` without `O_NOFOLLOW`; this leaves a check/use race if the journal path is swapped after the check.
3. Journal loading has no explicit maximum byte size or event-count bound; `_read_verified` accumulates all parsed events in memory. A very large journal can cause excessive memory use.
4. Append uses `O_NOFOLLOW` for the final component but does not verify the opened file is a regular, single-link file with `fstat`; hard-link and special-file cases need explicit rejection.
5. The current #247 test file has no targeted symlink/hard-link or oversized-journal regression tests.

These are code-review findings, not claims of a successful exploit. #247 needs descriptor-relative no-follow path handling, regular-file/link-count checks, configurable journal byte/event limits, and hostile tests before the combined Guard+Supervisor candidate can be considered safe.

### Safety state
- No merge, deployment, Production wiring, VPS changes, sockets, live collectors, services, dashboard changes, orders, or capital changes.
- No edits to PR #247 or the canonical registry.
- #609 and #611 remain Draft/HOLD; #247 remains Draft/HOLD.
- No durable raw-payload storage is claimed for Guard. The upstream capture/archive layer owns raw bytes and receive/venue timestamps.

### Next actions — do not repeat completed work
1. Harden PR #247 path handling using directory descriptors and no-follow opens; reject non-regular or multi-link journal/lock files.
2. Add bounded journal byte/event limits and tests for parent/final symlinks, race-safe open behavior, hard links, special files, and oversized/corrupt journals.
3. Rerun PR #247 full regression and then rebuild PR #611 against the new exact #247 head; rerun combined full-suite tests.
4. Independently re-review Guard Registry trust, reconnect epochs, payload size, and raw passthrough after any changes.
5. Keep all PRs unmerged and Production untouched until exact-head evidence and security review pass.
