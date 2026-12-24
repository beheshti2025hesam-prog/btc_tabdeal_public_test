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
- Latest code head: `2048b1611f88a15de4751ef92776baff1dc51e27`.
- Checkpoint document was initially added in commit `c85ced8d53a26d708015d7a3aa9e2e01ca4b35b9`; this document is maintained on the same PR branch.
- Files: `forward/sequence_semantics_guard_v1.py`, `tests/test_sequence_semantics_guard_v1.py`.
- Requires exact canonical `SequenceSemanticsRegistryV1` type AND pinned `DEFAULT_REGISTRY_SHA256`; a self-hashed but unpinned registry is rejected.
- Positive scalar sequence handling requires exact issuer-backed `SequenceCapabilitiesV1` from canonical resolver, with freshness checks; reuses `SequenceIntegrityV2`.
- Unknown/unverified semantics stay opaque; exact contract/scope checks, reconnect epoch reset, payload-byte limit and bounded state are enforced.
- Every result remains `NO_TRADE_ONLY`; `execution_allowed=False`.
- Latest code head HES Full Regression Gate: PASS.
- Latest code head Forward Integration Verification v1: PASS.
- Latest code head full repository pytest is still running; at checkpoint time the workflow set has 22/32 successful, 0 failed, 10 pending. Do not reuse earlier full-suite results for the latest trust-boundary changes.

### Combined Guard × Supervisor lab — PR #611
- Status: OPEN / DRAFT / unmerged; test harness only.
- Contains current Guard code from PR #609 plus exact Supervisor source from PR #247 head `455c4e417c93e53d0d31fdb421f9f401b696d424`.
- It is a coexistence harness, NOT a production adapter bridge: tests manually represent Guard outcomes as Supervisor lifecycle health. It proves separation of concerns and journal non-leakage, not live automatic wiring.
- Earlier combined head passed 3/3 workflows and full suite `1,789 passed + 84 subtests`. This was before the latest pinned-registry trust-boundary tightening.
- Latest synchronized combined head: `e85f4a6dc57f4d683e500395bcb83d4de38447d7`; HES Full Regression and full repository pytest are still running. Workflow set currently 14/31 successful, 0 failed, 17 pending.
- PR #610 was a stale-base draft; it was closed unmerged and must not be revived.

### Independent security review — finding on PR #247
PR #247 remains OPEN / DRAFT / unmerged and was not modified. Static review found issues that block acceptance of the combined candidate:
1. Storage-root check rejects a symlink at the final root component, but does not reject symlinked ancestor components. A configured root beneath a symlinked parent can be redirected.
2. Journal read performs `is_symlink()`, then `exists()`, then `Path.open()` without `O_NOFOLLOW`; this leaves a check/use race if the journal path is swapped after the check.
3. Journal loading has no explicit maximum byte size or event-count bound; `_read_verified` accumulates all parsed events in memory. A very large journal can cause excessive memory use.
4. Append uses `O_NOFOLLOW` for the final component but does not verify the opened file is a regular, single-link file with `fstat`; hard-link and special-file cases need explicit rejection.
5. The current #247 test file has no targeted symlink/hard-link or oversized-journal regression tests.

These are static review findings, not claims of a successful exploit. #247 needs descriptor-relative no-follow path handling, regular-file/link-count checks, configurable journal byte/event limits, and hostile tests before the combined Guard+Supervisor candidate can be considered safe.

### Hard safety decisions
- No merge, deployment, Production wiring, VPS changes, sockets, live collectors, services, dashboard changes, orders, or capital changes.
- No edits to PR #247 or the canonical registry.
- #609 and #611 remain Draft/HOLD; #247 remains Draft/HOLD.
- No durable raw-payload storage is claimed for Guard. The upstream capture/archive layer owns raw bytes and receive/venue timestamps.

### Next actions — avoid repeating completed work
1. Read final exact-head status for #609 and #611; inspect any failing job logs before changing code.
2. Complete PR #247 filesystem hardening: descriptor-relative no-follow path handling; reject non-regular or multi-link journal/lock files.
3. Add bounded journal byte/event limits and hostile tests for parent/final symlinks, race-safe open behavior, hard links, special files, and oversized/corrupt journals.
4. Rebuild #611 against the hardened exact #247 source head and rerun combined full-suite tests.
5. Keep all PRs unmerged and Production untouched until exact-head evidence and security review pass.
