# Master Checkpoint Addendum — Raw Source → Journal → Replay — 2026-12-08

**Delivery target:** 1 Bahman 1405 / 2027-01-21  
**Current mode:** isolated GitHub branches only; production HOLD  
**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`

## Reverse-plan control

Every task must directly reduce a delivery blocker for a usable application by 2027-01-21. Avoid parallel redesign, duplicate subsystems, strategy threshold changes, and non-delivery polish.

| Window | Required result | Exit evidence |
|---|---|---|
| 8–11 Dec | Close PR #604 storage hardening; bind 15m/1h/4h + News to Journal/Replay; preserve segmented source packages | Exact-head CI, immutable artifact round-trip, manifest/segment digest validation, no hot-tail-only capture |
| 12–16 Dec | Close the dependency closure of the 1m recovery-evidence gate; capture runtime policy/config inputs; extend deterministic replay beyond Evaluation | Same-event refs/hashes for all recovery artifacts, activation/ruleset inputs and exact stage outputs |
| 17–23 Dec | Re-run the existing Gate.io reader, indicator snapshots, proposal, structure, Confirmation, Risk and Range/Trend family evaluators from restored raw bytes | Exact input/output hashes and deterministic comparison against Journal evidence |
| 24–30 Dec | Complete one no-mock full Mother → source artifacts → Journal → Replay vertical slice | Same-snapshot proof across all stages, deterministic replay, explicit NO_TRADE correctness |
| 31 Dec–7 Jan | Close P0 usability blockers and run integrated regression | News freshness, real Confirmation/Risk evidence, Paper candidate path, dashboard/browser checks |
| 8–14 Jan | Prepare isolated release candidate and recovery/install/rollback evidence | Reproducible install, backup restore test, VPS resource budget evidence |
| 15–20 Jan | Release-candidate freeze, only P0/P1 fixes, final user acceptance | Full regression green, no known critical blocker, operational runbook |
| 21 Jan | Deliver usable application | Versioned release, verified recovery path, no unauthorized live trading |

The schedule is a control plan, not a claim that the listed gates have passed. If a gate slips, cut non-delivery work; do not lower safety or evidence requirements.

## PR #604 — immutable source artifact store

- PR #604 remains Draft and unmerged, based on the validated PR #599 branch.
- Final hardening head: `8bbf2ac52d7852dc008bf5d29409509c93cb2098`.
- Replaced path-check-then-use filesystem access with descriptor-relative directory traversal, `O_NOFOLLOW`, `fstat`, and descriptor-relative link/unlink/read.
- Rejects symlinks in every configured-root ancestor and artifact path component.
- Fsyncs artifact file data and relevant directories after directory creation, publication, and temporary-name cleanup.
- Validates `kind` as a string before membership checks; candle and market-snapshot artifacts require a timeframe, while News snapshots explicitly allow none.
- Added malformed-kind, missing-timeframe, ancestor-symlink, digest-directory-symlink, tamper, missing-artifact, and exact-byte round-trip coverage.
- Exact-head CI: **1,908 passed, 84 subtests passed**; dashboard-native path PASS; browser-render PASS; **3/3 checks successful**.
- This is acceptance evidence for the isolated store code only. PR #604 remains Draft/HOLD pending independent review and the downstream source-to-Journal proof.

## PR #605 — raw source binding to Journal and Replay

**Branch:** `feat/mother-raw-source-journal-replay-v1-20261208`  
**Parent:** PR #604 final hardening head above  
**State:** segmented raw-source capture/reconstruction, 1m precision-source binding, pre-decision Journal input capture, and independent Evaluation-stage replay passed on exact head `b31836ce22b4f6ae903eb50e013489650135adb9`; PR #605 remains Draft/HOLD.

Exact-head CI: **1,913 passed, 84 subtests passed**; dashboard-native path PASS; browser-render PASS; **3/3 checks successful**. The persisted no-mock Mother E2E verifies 1m precision raw bytes against the existing batch hash. The exact pre-decision Journal input is captured as immutable bytes (or its MISSING/EMPTY/UNSAFE state is explicit); Replay restores it in an isolated temporary directory and reruns the existing Evaluation specialist at the original event time, comparing its state, reason codes, version, and evidence refs. Positive (existing journal) and negative (missing journal) paths are covered. Recovery-gate status is bound into Journal evidence, and when its JSON file exists the exact bytes are stored and its internal evidence hash/run ID are checked. The segmented-source test creates real sealed Zstandard segments, captures manifest + every compressed segment + hot tail, reconstructs the logical stream, and verifies all three market timeframes. Tamper and corrupt-manifest tests fail closed.

Implemented candidate path:
1. Capture exact original Gate.io closed-candle JSONL bytes for 15m, 1h, and 4h.
2. Verify each raw file's last-240-row canonical batch hash against the already-existing MarketData provenance before storing it.
3. Store exact News Monitor snapshot bytes and independently verify snapshot and brief digests against the READY News context.
4. Store content-addressed references in the immutable artifact store and bind the complete source-reference envelope into the Journal evidence hash, event hash, and event identity.
5. Replay resolves and re-hashes all referenced source bytes, rechecks candle batch hashes and News digests, and fails closed on missing, altered, or mismatched artifacts.
6. Source timestamps remain distinct: candle event-time range uses open/close times; receive/observation-time range retains the original `observed_at` values.
7. Any sequence-like field remains raw opaque metadata. No generic uniqueness, ordering, contiguity, gap detection, replay ordering, or deduplication semantics are inferred.

### Explicit limitation — do not hide

The initial PR #605 slice rejected non-empty sealed-segment manifests rather than capturing only the hot tail. The accepted candidate path now preserves the exact manifest bytes, every referenced compressed segment, and the hot tail as separate typed immutable artifacts. Replay resolves and verifies each component, decompresses each segment, checks compressed/source hashes, byte lengths, record counts, manifest sequence and filename integrity, reconstructs the exact logical JSONL stream, and verifies its SHA-256. Tests cover multi-component round-trip, hot-tail reconstruction, compressed-artifact tampering, corrupt-manifest rejection, and the full 15m/1h/4h segmented capture-and-verification path.

**Still open:** this verifies source integrity and existing bounded batch hashes; it does not yet rerun every indicator and strategy-family evaluator from raw bytes. The Journal currently records provenance for 15m/1h/4h; Mother also consumes a 1m precision-entry feed and a release-bound 1m recovery-evidence bundle. Those additional inputs must be captured before claiming full decision replay.

This PR verifies exact source artifact retrieval and the existing bounded batch hashes; it does not yet rerun every indicator and strategy-family evaluator from raw bytes. That is the next replay acceptance gate, not a completed capability.

## No-regression / production boundary

- No merge, deployment, release-pointer change, VPS checkout modification, service/timer/feed mutation, production Journal write, scheduler change, or backup deletion.
- No Paper/Live authority increase, orders, leverage, or capital movement.
- Gate.io public Spot remains the market-data source; execution venue is not an analysis source.
- Do not interpret exchange `sequence` values generically. Preserve full raw payload bytes and separate venue/event timestamps from local receive timestamps.
- Existing Journal writer, Mother replay, MarketData reader, and News validation are extended, not rebuilt.
