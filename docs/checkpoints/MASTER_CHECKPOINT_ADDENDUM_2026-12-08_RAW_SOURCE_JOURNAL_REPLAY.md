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

## Session close — 2026-12-08 (authoritative latest state)

This section supersedes earlier status/limitation wording above wherever it conflicts.

### Delivery decision
- Hard delivery date: **1 Bahman 1405 (21 January 2027)**. Work is reverse-planned from this date.
- Governing filter: only work that demonstrably moves the usable application toward delivery is currently prioritized. No speculative expansion, parallel redesign, or duplicate implementation.
- Anti-rework rule: inspect and reuse existing Mother, Journal writer, Replay, source reader, artifact store, and specialist implementations before changing code. Preserve evidence and exact tested commit identities; never infer that a later documentation-only commit has inherited an earlier CI result without checking exact-head CI.

### Latest verified PR state
- Repository: `beheshti2025hesam-prog/btc_tabdeal_public_test`
- Working branch: `feat/mother-raw-source-journal-replay-v1-20261208`
- PR #604: OPEN, Draft, unmerged; hardening head `8bbf2ac52d7852dc008bf5d29409509c93cb2098`; exact-head CI recorded as 1,908 passed + 84 subtests, dashboard-native PASS, browser-render PASS, 3/3 checks.
- PR #605: OPEN, Draft, unmerged; current head `3bdc8a6c9b137eac46c5a710825616c97284cb33`; validated code head `b31836ce22b4f6ae903eb50e013489650135adb9`; exact-head result recorded for the candidate as 1,913 passed + 84 subtests, dashboard-native PASS, browser-render PASS, 3/3 checks.
- PR #605 remains stacked on PR #604. Do not merge either PR, deploy, or modify VPS/production until the downstream acceptance gates are met and the integration is independently reviewed.

### Work completed — do not repeat
1. PR #604 immutable artifact store hardening: descriptor-relative filesystem access, symlink rejection, durability/fsync, typed artifact-scope validation, and regression coverage.
2. PR #605 exact raw-source capture for Gate.io 15m/1h/4h candle inputs, READY News snapshot, and segmented JSONL source (manifest bytes, all compressed segments, hot tail); replay reconstructs and verifies the logical source stream.
3. 1m precision-entry raw source is captured and checked against the existing 240-row batch hash.
4. Recovery-gate context/status is bound into Journal evidence; when recovery JSON exists, its exact bytes and internal digest/run ID are checked.
5. The pre-decision Mother evaluation Journal input is captured as immutable bytes, or explicitly marked MISSING/EMPTY/UNSAFE.
6. Replay restores that prior Journal input in an isolated temporary directory and reruns the existing Evaluation specialist at the original observation time. It compares agent version, state, reason codes, and evidence refs. Positive prior-Journal and missing-Journal paths are tested.
7. Sequence-like exchange fields remain opaque metadata; no generic sequence ordering, continuity, deduplication, or gap semantics are assumed.

### Remaining P0 acceptance gates — next work, no duplicate foundations
1. Capture and independently verify the full recovery-evidence dependency closure: candidate 1m ledger, sample ledger, collector log, soak wrapper, candidate collector manifest, and release-bound code/manifest inputs. Then prove 24-hour recovery-gate recomputation.
2. Extend raw-byte replay from Evaluation to the existing Mother stages: Market Structure, Signal/Proposal, Confirmation, Risk, Decision, and Range/Trend family evaluators. Compare each stage's output and provenance with the Journal event.
3. Run the integrated no-mock end-to-end regression, including NO-TRADE behavior, tamper/missing-input fail-closed cases, and deterministic replay.
4. Only after these pass, assess the smallest safe isolated integration/release-candidate path. Production stays untouched until explicit acceptance.

### Safety and no-regression boundary
- No merge, deployment, release-pointer change, VPS checkout or service/timer/feed mutation, production Journal write, schedule/backup mutation, Paper/Live authority increase, orders, leverage, or capital movement was performed in this work session.
- Gate.io public Spot remains the analysis-data source; execution venue is not an analysis source.
- No secrets or credentials are recorded in this checkpoint.
- Before any future edit, read this checkpoint and inspect current PR heads/status and exact-head checks. Continue from the remaining P0 gates above; do not redo completed artifact-store, segmented-source, 1m capture, or Evaluation replay work.


## Correction and next-slice precision — 2026-12-08

A deeper source inspection refined (and supersedes) the earlier shorthand that the Recovery Evidence verifier itself was incomplete:

- `verify_gateio_1m_recovery_evidence` already revalidates the five recovery components: sample ledger, candidate 1m candle ledger, collector log, soak wrapper, and candidate collector manifest. It also checks the release manifest/sidecar, the release-bound soak script, market reader, collector script and collector module, and recomputes the sample/candle/duration/freshness consistency rules.
- Therefore **do not rebuild or duplicate the 24-hour recovery validator**.
- The actual remaining Recovery gap is that PR #605 captures the recovery JSON as one immutable artifact, while its component artifacts and release/code dependencies remain resolved from the original VPS recovery/release directory during verification. The next change must capture those exact bytes as separate content-addressed references, bind them to the same Mother event, restore them into an isolated temporary root, and invoke the existing validator there. This is portable dependency closure, not a second validator.
- The actual remaining Mother gap is unchanged: `replay_mother_decision_event_v1` recomputes Mother authority and reruns Evaluation, but does not yet rerun Market Structure, Signal/Proposal, Confirmation, Risk, Decision, and Range/Trend family evaluators. Their stored outputs are evidence to compare against, not substitutes for execution.

### Anti-rework implementation artifacts

- Design: `docs/superpowers/specs/2026-12-08-mother-recovery-replay-closure-design.md`
- Plan: `docs/superpowers/plans/2026-12-08-mother-recovery-replay-closure.md`
- Both are committed on the existing PR #605 branch. No new PR or parallel subsystem was created.
- Implementation must begin with a focused failing test for portable recovery closure, then minimally extend the existing capture/replay path. Next, inspect the existing runtime orchestration entry point and reuse the actual specialists and family evaluators.
- If an exact code/policy dependency or evaluator entry point cannot be established from the repository, stop and report that blocker; do not guess paths or fabricate replay evidence.

### Current activity / safety

- PR #605 branch received documentation-only commits; these do not inherit prior CI results.
- Product code and tests have not yet been changed in this slice. No claim is made that the recovery closure or full decision replay is complete.
- PR #605 remains Draft/unmerged; PR #604 remains Draft/unmerged. No deployment, VPS mutation, journal write, execution authorization, or order activity.


## Recovery dependency closure — implementation slice verified (2026-12-08)

**Exact implementation head:** `eaa2c4024f2fe26762857bfaaa9688097ecfdc3d`  
**PR:** #605, OPEN / Draft / unmerged.

### Implemented by extending the existing PR #605 raw-source module

- Added `capture_mother_recovery_dependency_closure_v1` to capture exact immutable refs for all five artifacts already required by the existing recovery validator: candle ledger, sample ledger, collector log, soak wrapper, and candidate collector manifest.
- Captures the candidate 1m ledger that the existing validator also reads from the candidate market-data root.
- Captures the release manifest, SHA-256 sidecar, soak script, market-data reader, collector script, and collector module from the exact candidate release directory.
- Every ref binds exact bytes, SHA-256, byte length, type and Gate.io/BTC_USDT/1m scope in the existing content-addressed artifact store. No new store or artifact kind was introduced.
- Added `restore_mother_recovery_dependency_closure_v1` to restore only into a fresh isolated root, reject missing/mismatched refs and path traversal, and verify exact digest/length before writing.
- When the recorded recovery status is VERIFIED, capture binds this dependency closure into the existing raw-source envelope. Replay restores it, writes the captured recovery evidence JSON into the expected location, and invokes the existing `verify_gateio_1m_recovery_evidence` at the original Mother event time. It compares run ID, candidate head, evidence digest, release manifest digest, and the five artifact hashes.
- The existing recovery validator was reused; no second 24-hour validation implementation was introduced.

### Focused test and exact-head CI evidence

- Added `tests/strategy/test_mother_recovery_dependency_closure_v1.py` for exact-byte round-trip, missing-artifact fail-closed behavior, and path traversal rejection.
- First exact-head CI attempt found one real path-binding defect: 1,915 passed + 84 subtests, 1 failed. Dashboard-native and browser-render passed. The defect was corrected in the release-file restore path binding; no test was weakened or removed.
- Corrected exact head: `eaa2c4024f2fe26762857bfaaa9688097ecfdc3d`.
- Exact-head full repository regression: **1,916 passed, 84 subtests passed**.
- Dashboard-native path: PASS.
- Browser-render smoke: PASS.
- All **3/3 exact-head checks successful** (run IDs: `48111773737`, `48111773921`, `48111773787`).

### Remaining P0 — full Mother decision recomputation

Recovery dependency closure now has an isolated implementation and green exact-head CI. This does **not** close the full Mother replay gate.

Still required:
1. Restore the exact 15m/1h/4h and 1m candle bytes, News snapshot, prior Journal input, and runtime policy/config inputs into one isolated replay root.
2. Rebuild the same original context (event clock, snapshot hash, evidence hash, request ID, News context) and call the existing `LiveMarketContextV1`, `live_specialists_v1`, and `MotherOrchestratorV1`—not PrecomputedSpecialistV1 and not stored stage reports.
3. Recompute the seven real stages (Data Quality, Market Structure, Signal, Confirmation, Risk, Decision, Evaluation), consensus, Mother witness, and Range/Trend family outputs on the same memoized snapshot.
4. Compare the recomputed stage projections, versions, states, reason codes, evidence refs, consensus, decision, trace/audit hashes, and key runtime summaries with the immutable Journal event.
5. Capture/bind the runtime code and policy/config identities needed to reject replay under a different implementation or configuration. Do not silently use today's environment values as historical inputs.
6. Add no-mock positive, NO_TRADE, tamper, missing-input, changed-code/config, and deterministic double-replay tests.

### Safety boundary

- No merge, deployment, VPS mutation, production Journal write, service/timer/feed mutation, execution-authority change, or order activity.
- PR #604 and PR #605 remain Draft/unmerged. The green checks are exact-head CI evidence for this isolated branch only, not production acceptance.


## Precision-source and runtime-identity continuation — 2026-12-08

**Implementation head:** `b20fe03e164b1e62fbbb37ea495bc798f72c5311` (PR #605, Draft/unmerged).

- Added a focused no-mock regression for a BLOCKED 1m precision feed whose exact file is present but malformed for the canonical candle reader.
- The capture path now stores those exact bytes as a typed 1m market-candle artifact without trying to reinterpret or normalize them. It binds the source file state, SHA-256, byte length, and artifact ref to the same Mother raw-source envelope.
- Replay resolves and verifies the exact bytes for BLOCKED/PRESENT; it separately represents BLOCKED/MISSING. It does not falsely parse malformed bytes as valid candles.
- Expanded runtime code identity capture to include the raw-source capture/verifier itself, artifact store, sealed JSONL reconstruction, existing Journal, Mother replay, and Journal writer modules. This closes important self-definition gaps in the captured runtime identity.
- No production path, VPS, scheduler, journal, execution authority, or order behavior was changed.

**Validation state:** focused test added; exact-head CI has not yet been observed for this head. Do not treat this slice as accepted until exact-head regression, dashboard-native, and browser-render checks pass.

**Next P0:** add a replay seam that restores the complete source/config/runtime inputs into one isolated root and calls the existing `read_mother_runtime_dashboard` pipeline (real `LiveMarketContextV1`, seven live specialists, shared snapshot, Mother orchestrator and witness), then compares the recomputed journal projection stage-by-stage. No `PrecomputedSpecialistV1`, stored-stage substitution, or new specialist implementation. Preserve the existing recovery validator and ensure it is not needlessly run twice in one replay.


## Full Mother runtime replay — implementation and exact-head validation — 2026-12-08

**Validated implementation head:** `9978119aa5a60745bb2883575a6d579dea68f1fc`  
**PR #605:** OPEN / Draft / unmerged.

### What is now implemented

- BLOCKED 1m precision input is no longer represented only by a reason string. If its source file exists, exact bytes are stored as a typed 1m artifact with digest and byte length; if absent, MISSING is explicit. Replay verifies those bytes without treating malformed/stale content as valid candles.
- Runtime identity now includes the source-capture/verifier module itself, immutable artifact store, sealed JSONL reconstruction, existing Journal implementation, Journal writer, and Mother replay module, in addition to the live specialists, dashboard, policies, and strategy evaluators.
- `replay_mother_decision_event_v1` now passes the exact Journal event into source-aware replay. The verifier restores 15m/1h/4h market sources, the 1m precision source, exact News snapshot, prior Journal state, policy configs, and effective News interval into an isolated temporary root.
- Segmented market files are restored in the exact layout consumed by the existing Gate.io reader: manifest, compressed segments, and hot tail. The logical stream is revalidated before the runtime reader consumes it.
- Full replay calls the existing `read_mother_runtime_dashboard` entry point. That runs the actual `LiveMarketContextV1`, seven live specialists, same-snapshot Range/Trend family lane, `MotherOrchestratorV1`, consensus, and witness. No precomputed specialists or stored-stage substitutions are used.
- Recovery dependency closure is restored into the same isolated root; the existing 24-hour recovery validator is run through the normal live runtime path, not reimplemented. The separate Evaluation-only replay and separate recovery replay are skipped on the full-event path, so Evaluation and recovery are not needlessly executed twice.
- The existing Journal writer's stable projection is rebuilt from the recomputed runtime payload and compared against the immutable event: all seven stage projections, versions/states/reasons/evidence refs, consensus, Mother trace/audit/snapshot, proposal, market provenance/regime, precision and recovery summaries, family paper lane, and top-level Journal decision fields.
- Any missing/unrestorable input, changed code/config, mismatched stage or Journal projection fails closed. Execution and orders remain disabled.

### Exact-head evidence

- Exact head: `9978119aa5a60745bb2883575a6d579dea68f1fc`.
- Full repository regression: **1,919 passed, 84 subtests passed** (run `48116495708`).
- Dashboard-native path: PASS (run `48116495682`).
- Browser-render smoke: PASS (run `48116495723`).
- Exact-head checks: **3/3 successful**.
- The persisted no-mock E2E now asserts all seven real specialists were replayed, trace and audit hashes match, and a second replay produces the same stage list/trace/audit result.

### Remaining acceptance work

- Add explicit adversarial full-replay cases for changed runtime code/config, blocked 1m MISSING/PRESENT, tampered/missing 1m bytes, and recovery closure restore under the full pipeline.
- Add a dedicated NO_TRADE end-to-end fixture and compare all replay outputs.
- Exercise a positive VERIFIED 24-hour recovery bundle through the full runtime replay, not only the isolated recovery closure validator.
- PR #605 and PR #604 remain Draft/unmerged. No VPS, production, scheduler, service, Paper/Live authority, or order changes.


## Adversarial replay coverage continuation — 2026-12-08

**Validated code/test head:** `4bdeac46836323909b4eaf32339ffa22898513bc`  
**PR #605:** OPEN / Draft / unmerged.

Additional exact replay coverage:
- A present-but-invalid 1m precision file is captured and restored through the full Mother runtime replay. The no-mock E2E confirms the original BLOCKED state and exact source digest survive reconstruction.
- A segmented BLOCKED 1m source is captured as manifest + compressed segment + hot tail; the logical bytes are reconstructed and verified. Removing the compressed segment makes raw-source verification fail closed.
- A dedicated news-veto scenario verifies Confirmation becomes UNCONFIRMED, Risk becomes REJECTED, Mother records NO_TRADE, and full replay reconstructs that same NO_TRADE result.
- A captured policy config in PRESENT state is restored during replay; tampering with its immutable artifact makes replay UNVERIFIABLE.
- A simulated change to a captured Mother runtime source file makes replay UNVERIFIABLE through the runtime-code identity check.
- Deterministic double replay remains asserted for the standard no-mock event: same seven specialists, Trace ID, and Audit hash.

**Exact-head CI for `4bdeac46836323909b4eaf32339ffa22898513bc`:**
- Full repository regression: **1,920 passed, 84 subtests passed** (run `48118379957`).
- Dashboard-native path: PASS (run `48118380003`).
- Browser-render smoke: PASS (run `48118379949`).
- Exact-head checks: **3/3 successful**.

**Remaining P0 acceptance gap:** run a positive, genuinely VERIFIED 24-hour recovery-evidence bundle through the full Mother runtime replay, including restoration of the dependency closure and comparison of the recovery projection. Existing recovery closure round-trip and standalone 24-hour validator tests pass, but this combined positive path is not yet claimed as verified.

No merge, deployment, VPS mutation, production journal write, scheduler/service change, Paper/Live authority change, or order execution was performed.


## Runtime import-closure identity guard — 2026-12-08

**Validated code/test head:** `f86aaebaa8b57cb83662f61a67aa0327a6022051`  
**PR #605:** OPEN / Draft / unmerged.

A second pass over the actual imports of the live dashboard and seven-specialist runtime found additional code dependencies that were not yet in the runtime identity manifest. Added immutable identity capture for:
- `forward/range_research_observer_v1.py`
- `scripts/analyze_gateio_snapshot_v1.py`
- `scripts/runtime_paths_v1.py`
- `forward/activation_gate_v1.py`
- `forward/integration_gate_v1.py`
- `forward/decision_gate_firewall_v1.py`

These close the direct imported-module dependencies of the live Mother runtime, snapshot analysis, range observer, and recovery/paper gate. Added a regression guard so these imported dependencies cannot silently disappear from the runtime identity manifest.

**Exact-head evidence for `f86aaebaa8b57cb83662f61a67aa0327a6022051`:**
- Full repository regression: **1,921 passed, 84 subtests passed** (run `48119351084`).
- Dashboard-native path: PASS (run `48119351075`).
- Browser-render smoke: PASS (run `48119351101`).
- Exact-head checks: **3/3 successful**.

**Remaining P0 acceptance gap is unchanged:** execute a positive VERIFIED 24-hour recovery-evidence bundle through the full Mother replay, with the restored dependency closure and recovery projection compared to the stored event. No merge/deploy or production/VPS/execution changes.


## Positive VERIFIED recovery bundle through full Mother replay — 2026-12-08

**Exact validated code/test head:** `2403d8fe662320ba6325a003b2c6db1593c021c5`  
**PR #605:** OPEN / Draft / unmerged.

### Implemented and proven
- Added a no-mock end-to-end positive recovery fixture that constructs a complete release-bound 24-hour evidence bundle accepted by the existing `verify_gateio_1m_recovery_evidence` validator: 1,441 monotonic samples across 24 hours, 1,440 new closed 1m candles, immutable release files/manifest, candidate collector manifest, soak wrapper, collector log, candle ledger, and sample ledger.
- Captures the complete recovery dependency closure into immutable content-addressed artifacts and restores it into a fresh isolated runtime root.
- Preserves the original absolute candidate-root and release working-directory identity from the archived collector manifest. During isolated replay, the existing verifier checks these recorded paths for internal scope consistency while still validating actual restored files, symlinks, hashes, byte lengths, evidence immutability, release immutability, and artifact-directory immutability. Production/default verification remains bound to the actual data root; no validation threshold or acceptance rule was relaxed.
- Fixed the replay-only collector contract comparison so archived `WorkingDirectory` is compared against the recorded original release directory, not the temporary restored directory.
- Full Mother replay now compares the complete recomputed recovery projection with the stored Journal recovery projection and requires matching VERIFIED status, evidence digest, and dependency-closure result.
- Added granular Decision-stage evidence refs for the Paper execution gate and core final-gate projection, improving diagnosis of any future replay mismatch.
- The positive E2E asserts recovery status VERIFIED, closure status VERIFIED, full Mother replay VERIFIED, and all seven real specialists reconstructed.

### Exact-head CI
- Full repository regression: **1,922 passed, 84 subtests passed** (run `48122616537`).
- Dashboard-native path: PASS (run `48122616723`).
- Browser-render smoke: PASS (run `48122616739`).
- Exact-head checks: **3/3 successful**.

### Important scope qualification
The positive 24-hour bundle is a deterministic synthetic test fixture that passes the real production evidence validator. It proves that a valid accepted bundle can be captured, restored, independently revalidated, and replayed through Mother. It is **not** evidence that a new live 24-hour Gate.io soak was performed. A real operational soak remains a separate operational acceptance item.

### Safety boundary
PR #605 remains Draft and unmerged; PR #604 remains Draft and unmerged. No merge, deployment, VPS mutation, production Journal write, service/scheduler/feed change, Paper/Live authority increase, or order execution was performed.


## Positive recovery replay adversarial closure — 2026-12-08

**Exact validated code/test head:** `15a36c2131e4bdce0f8073ffdb82c0b6690ab077`  
**PR #605:** OPEN / Draft / unmerged.

Extended the positive VERIFIED recovery replay E2E to prove:
- A second complete Mother replay reconstructs the same seven-stage list, Trace ID, and Audit hash, while preserving VERIFIED recovery and dependency-closure status.
- Tampering with the archived 24-hour sample ledger makes full Mother replay return UNVERIFIABLE.
- Removing the archived release manifest makes full Mother replay return UNVERIFIABLE.
- Exact original artifact bytes are restored in the test after each adversarial case; the fixture remains isolated and does not alter production data.

**Exact-head CI for `15a36c2131e4bdce0f8073ffdb82c0b6690ab077`:**
- Full repository regression: **1,922 passed, 84 subtests passed** (run `48123034855`).
- Dashboard-native path: PASS (run `48123034766`).
- Browser-render smoke: PASS (run `48123034763`).
- Exact-head checks: **3/3 successful**.

The positive 24-hour bundle remains a synthetic validator-accepted test fixture, not a new live 24-hour Gate.io soak. Operational soak evidence remains separate. PR #604 and PR #605 remain Draft/unmerged; no merge, deployment, VPS mutation, production Journal write, service/scheduler/feed change, execution-authority change, or order activity was performed.


## Artifact size and confined-path adversarial closure — 2026-12-09

**PR #604 exact accepted prerequisite head:** `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`  
**PR #605 exact code/test head:** `7306e7706ba6cea89f5b6da8bc13a82cfc0d6b35`  
Both PRs remain OPEN / Draft / unmerged.

### PR #604 — bounded Artifact reads
- Raised the per-artifact limit from 64 MiB to 512 MiB.
- Reads regular files in bounded 1 MiB chunks.
- Checks the initial file size and enforces the same hard limit while reading, including file growth during the read.
- Preserves descriptor-relative directory traversal, no-follow opens, and content/hash verification.
- Added a real 64 MiB + 1 byte store/resolve regression test.

**Exact-head CI for #604 `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`:**
- Full repository regression: **1,910 passed, 84 subtests passed**.
- Dashboard-native path: PASS.
- Browser-render smoke: PASS.
- Exact-head checks: **3/3 successful**.

### PR #605 — unified confined source reads
- Added the shared descriptor-relative `read_confined_file` reader. It rejects absolute/traversal paths, symlinked ancestors, symlinked final targets, and non-regular files.
- Applied it to Market 15m/1h/4h, 1m precision, News, prior Journal, recovery evidence, and recovery dependency-closure files.
- Reads exact manifest bytes through the confined reader and validates the captured bytes rather than silently substituting a second manifest read.
- Reads compressed segment bytes through the same confined path and decompresses the captured bytes.
- Preserved sealed-segment/hot-tail rotation semantics: a rotated hot file may be shorter than the previous sealed prefix; same-inode truncation or mismatch still fails closed.
- Added adversarial tests for symlinked parent directories across market, plain-source, and recovery dependency reads, plus a payload larger than the legacy 64 MiB limit.

**Exact-head CI for #605 `7306e7706ba6cea89f5b6da8bc13a82cfc0d6b35`:**
- Full repository regression: **1,927 passed, 84 subtests passed**.
- Dashboard-native path: PASS.
- Browser-render smoke: PASS.
- Exact-head checks: **3/3 successful**.

### Acceptance and safety
The earlier review finding about symlinked parent directories and the inherited unbounded Artifact read is addressed in code and covered by the exact-head tests above. The 512 MiB bound is an upper bound per artifact, not a promise of unbounded or zero-memory streaming; the API still returns bytes to its caller.

PR #604 and PR #605 remain Draft/HOLD and unmerged. No merge to main, deployment, VPS mutation, production Journal write, service/scheduler/feed change, Paper/Live authority increase, order execution, leverage, or capital movement was performed. The synthetic validator-accepted 24-hour recovery fixture remains distinct from a new live 24-hour Gate.io soak.


## Integrated PR #604 + PR #605 merge-candidate verification — 2026-12-09

**PR #604 head:** `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`  
**PR #605 head:** `371730b0328ee4d334bedf5dc283f3f32461157c`  
**GitHub synthetic PR #605 merge candidate:** `e051f2ef2828b8492434f6445556b9c8025f8f40`  
**PR state:** #604 OPEN / Draft / unmerged; #605 OPEN / Draft / unmerged.

### Ancestry and integration finding
- Direct Git compare of #604 head to #605 head reports `ahead_by=107`, `behind_by=0`, with merge base equal to the #604 head `cf246111...`.
- Therefore #605 already contains the current #604 head in its ancestry. No rebase, force-push, branch rewrite, or base retarget was needed or performed.
- GitHub's current synthetic merge candidate is commit `e051f2ef...`, with message identifying merge of #605 head into #604 head.
- This corrects the earlier preliminary concern based on the stale recorded PR base SHA; the direct ancestry comparison is authoritative for the current refs.

### Integrated validation evidence
- Full repository pytest job checked out the actual synthetic merge ref `refs/remotes/pull/605/merge` at `e051f2ef...`, not merely the PR head.
- Full repository regression: **1,927 passed, 84 subtests passed**.
- Dashboard-native path workflow: PASS.
- Browser-render smoke workflow: PASS.
- All **3/3 PR workflows successful** (run IDs: `48209115196`, `48209115213`, `48209115352`).
- The dashboard/browser workflows explicitly checked out and asserted the exact PR #605 source head `371730b...`; the full repository pytest job explicitly checked out the synthetic merge candidate `e051f2ef...`.
- The dashboard smoke diagnostic reported `execution_enabled=false` and `orders_placed=false`.

### Decision and safety
- The two branches are integrated at the Git ancestry/merge-candidate level and the full repository suite passes on the synthetic merge candidate.
- This is strong integration evidence, but not blanket production acceptance. The PRs remain Draft and unmerged pending independent code review and any remaining product acceptance criteria.
- No main-branch merge, VPS deployment/mutation, production Journal write, service/scheduler/feed change, Paper/Live authority increase, order execution, leverage, or capital movement occurred.
- The earlier statement that #605 was behind #604 is superseded by the verified direct ancestry comparison above.


## Independent security/semantic review — 2026-12-09

**Reviewed PR #605 code/test head:** `371730b0328ee4d334bedf5dc283f3f32461157c`  
**PR #605 current head at review:** `8e4372c7906ee59b2454cb49185afb69df59dee7` (documentation-only checkpoint update after the reviewed code/test head).  
**PR state:** OPEN / Draft / unmerged. No merge, deployment, VPS, production Journal, service, scheduler, execution-authority, or order action.

### Findings — keep PR #605 in Draft/HOLD

1. **Unbounded Zstandard decompression (blocking resource-safety gap).** Both capture and replay call `subprocess.run(..., stdout=PIPE)`; the declared `source_bytes` is checked only after the entire decompressed output has already been buffered. A compressed segment can therefore expand beyond its declared size and exhaust memory/time. Required closure: validate a hard per-segment declared-size cap before decompression, enforce an actual streaming output ceiling, apply a total reconstructed-stream budget, and add a high-expansion adversarial test. Relevant code locations in the reviewed code/test head: `forward/mother_raw_source_capture_v1.py` around lines 163 and 299.

2. **Recovery-closure restore is not no-follow/atomic (defense-in-depth gap).** The helper checks destination freshness and then uses path-based `mkdir`, `write_bytes`, and `chmod`. Current full-replay callers use a private `TemporaryDirectory`, which narrows practical exposure, but the helper itself accepts arbitrary destination roots; a raced symlink can redirect writes, and mid-restore failure leaves a partial tree. Required closure: private staging, descriptor-relative no-follow creation, full ref/binding validation before publication, cleanup on every failure, and symlink/partial-failure tests. Relevant location: `forward/mother_raw_source_capture_v1.py` around lines 1615–1657.

An inline GitHub review was recorded on PR #605 (review ID `6254841263`). GitHub does not permit a repository owner to submit REQUEST_CHANGES on their own PR, so the review was correctly recorded as COMMENT with two inline findings. This is not approval or merge authorization.

### Validation qualification

The prior integrated regression remains valid for the exact code/test head and synthetic merge candidate recorded above; it does not cover these newly identified adversarial cases. The current documentation-only head `8e4372c...` has no exact-head CI claim. Do not mark PR #605 accepted until both findings are closed and exact-head plus synthetic merge-candidate checks pass again.


## Security review findings closed — exact integration validation — 2026-12-09

**PR #605 code/test head:** `684a885a31173e51114ce653919cc558e800d3b7`  
**Synthetic PR #605 merge candidate tested:** `216cf70886e7560b8eb94249e3fc700f97e5645d` (merge of PR #605 source head into PR #604 head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`).  
**PR #605:** OPEN / Draft / unmerged. **PR #604:** OPEN / Draft / unmerged.

### Fixes made after independent review

1. **Zstandard decompression resource bounds:** both capture and replay now use `_decompress_zstd_bounded`. The declared decompressed byte count is validated before starting zstd; each segment is capped at 512 MiB using child `RLIMIT_FSIZE`; output goes to a temporary file rather than `stdout=PIPE`; execution has a 60-second timeout; and the complete reconstructed logical stream is capped at 1 GiB. Added high-expansion and oversized-declaration adversarial tests.
2. **Recovery restore path safety:** added fresh-directory creation beneath a no-follow parent and descriptor-relative no-follow file creation with `O_EXCL`, `fchmod`, and `fsync`. Failed restores remove partial trees. Added tests for a symlinked destination parent and cleanup after a mid-restore missing-artifact failure.

Both inline review threads on PR #605 were updated with the fix and exact validation evidence, then resolved. A top-level PR comment records the findings, fixes, validation, and safety boundary.

### Exact validation evidence

- Full repository regression on GitHub's actual synthetic merge ref `refs/remotes/pull/605/merge`, resolved to `216cf70886e7560b8eb94249e3fc700f97e5645d`: **1,930 passed + 84 subtests passed** (run `48239812734`).
- Dashboard-native workflow checked out and asserted exact PR source head `684a885a31173e51114ce653919cc558e800d3b7`: **135 passed + 19 subtests passed** (run `48239812737`).
- Browser-render workflow checked out and asserted the same exact PR source head: **PASS** (run `48239812906`).
- Browser diagnostics retained `execution_enabled=false` and `orders_placed=false`; the strategy-v2 fixture remained `BLOCKED / NO_TRADE`.
- A local mechanism sanity check compressed 2 MiB to 83 bytes and confirmed the decompressor child was stopped at the declared 1 KiB output limit. This is supplementary only; the GitHub regression above is the authoritative project test result.
- Direct Git compare from PR #604 head `cf246111...` to PR #605 code/test head reports `ahead_by=116`, `behind_by=0`; PR #605 contains the current PR #604 head in its ancestry.

### Acceptance and safety boundary

The two newly identified security/resource findings are closed in code and covered by the passing integration regression. The PRs remain Draft/HOLD pending final product acceptance; no merge to main, VPS deployment/mutation, production Journal write, service/scheduler/feed change, Paper/Live authority increase, order execution, leverage, or capital movement occurred.

This checkpoint update is documentation-only and follows the validated code/test head. Do not claim that the later documentation-only head itself was tested; the exact tested source head and synthetic merge candidate are the SHAs recorded above. Do not merge or deploy without explicit authorization.


## Final semantic replay review — provenance and deterministic event identity — 2026-12-09

**PR #605 exact code/test head:** `aedf6deaea21e24e065899861fcb14052dddd88e`  
**Synthetic PR #605 merge candidate tested:** `900c17a5cde7e91a8f4916e3cd3ee8f417cc4556` (PR #605 source merged into PR #604 head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`).  
**PR #605:** OPEN / Draft / unmerged. **PR #604:** OPEN / Draft / unmerged.

### Additional semantic findings closed

1. **Direct market artifact metadata was under-validated.** For non-segmented market sources, the resolver verified the content-addressed ref and candle batch, but did not compare the descriptor's `logical_source_sha256` to the exact resolved bytes. The common verifier now checks the logical SHA for both direct and segmented sources, rejects ambiguous simultaneous artifact-ref/package declarations, and recomputes/compares exact event-time and receive-time range descriptors from the first and last source rows. Added tamper tests for all three metadata fields.
2. **Journal event identity was not being recomputed during full replay.** The writer first builds a deterministic base event ID, then wraps it with the hash of the complete raw-source evidence envelope. Full replay previously excluded `event_id` from its projection comparison. Replay now reconstructs the exact two-stage ID using the writer's canonical JSON encoding and the captured raw-source envelope digest, checks the envelope digest binding, and rejects a self-consistently rehashed forged event ID. Added an end-to-end adversarial test.

During implementation, a first attempt to compare the base ID directly caused four expected positive replay tests to fail; the workflow exposed the writer's second-stage raw-source binding. The implementation was corrected to reproduce the actual writer contract, and the final exact-head regression passed. This history is retained to avoid repeating the incorrect one-stage assumption.

### Exact final validation evidence

- Full repository regression on GitHub synthetic merge ref `refs/remotes/pull/605/merge`, resolved to `900c17a5cde7e91a8f4916e3cd3ee8f417cc4556`: **1,930 passed + 84 subtests passed** (run `48243486847`). Log confirms checkout merged exact source head `aedf6de...` into PR #604 head `cf246111...`.
- Dashboard-native workflow on exact PR source head `aedf6de...`: **135 passed + 19 subtests passed** (run `48243486693`).
- Browser-render workflow on exact PR source head `aedf6de...`: **PASS** (run `48243486640`).
- Browser diagnostics: all seven Mother specialists registered and executed; witness verified; final state `BLOCKED_RISK_VETO`; `execution_enabled=false`, `orders_placed=false`. Strategy V2 remained `BLOCKED / NO_TRADE`. Chart/API batch parity, 15m and 1m responsive render, stale/gap fail-closed UI, and multilingual Mother chat checks passed.
- Git compare from PR #604 head `cf246111...` to PR #605 source head `aedf6de...`: `ahead_by=125`, `behind_by=0`, merge base is PR #604 head.
- Both existing inline security review threads remain resolved.

### Remaining acceptance boundary

The source integrity, recovery dependency closure, seven-specialist full replay, direct-source provenance metadata, and deterministic event identity now have exact-head/synthetic-merge test evidence. This is not yet final product acceptance: PRs remain Draft/HOLD pending the remaining independent acceptance review and explicit authorization. No merge to main, VPS deployment/mutation, production Journal write, service/scheduler/feed change, Paper/Live authority increase, order execution, leverage, or capital movement occurred.

This checkpoint append is documentation-only and follows the validated code/test head. Do not claim that the later documentation-only head or its newly generated synthetic merge candidate has been independently tested; the tested code head and synthetic merge candidate are the SHAs recorded above.


## Final replay acceptance checks — shared snapshot and no Journal mutation — 2026-12-09

**Exact test/source head:** `245169b56ca57a31b2c201096da10c6e19869f07`  
**Synthetic PR #605 merge candidate:** `cc3f7ddce3ccc8a5fc641160734ca0202e7f6a41` (merged into PR #604 head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`).

Added explicit end-to-end assertions that the six market-dependent Mother specialists (Data Quality, Market Structure, Signal, Confirmation, Risk, Decision) carry the same set of market-batch evidence refs, while Evaluation remains journal-projection-only by design. The positive replay test now also snapshots the Journal bytes before replay and asserts that two full replays leave the Journal byte-for-byte unchanged (no duplicate row and no mutation).

Exact-head CI on `245169b...` and synthetic merge candidate `cc3f7dd...`:
- Full repository regression: **1,930 passed + 84 subtests passed** (run `48243862523`).
- Dashboard-native: **135 passed + 19 subtests passed** (run `48243862642`).
- Browser-render: **PASS** (run `48243862651`).
- Browser diagnostics again confirmed all seven specialists executed, witness verified, `BLOCKED_RISK_VETO`, `execution_enabled=false`, and `orders_placed=false`; chart/API parity, stale/gap fail-closed behavior, and multilingual chat checks passed.

This completes the current code-level acceptance checklist for immutable source provenance, recovery closure, seven-specialist replay, same-snapshot evidence, deterministic event identity, and replay read-only/idempotency behavior. PR #604 and PR #605 remain OPEN / Draft / unmerged. No production or deployment action was taken.

The following checkpoint append is documentation-only; the tested code/test head and synthetic merge candidate are the SHAs above. The resulting documentation-only head and its regenerated merge candidate are not being represented as independently tested.


## Consolidated anti-duplication / anti-regression audit — current PR heads — 2026-12-09

### Reuse map — do not rebuild these layers

- **PR #599** remains the persisted Mother runtime → seven specialists → Journal → Replay E2E baseline.
- **PR #600** remains the documentation/specification contract for immutable source artifacts and full Mother replay; it is not a second implementation to recreate.
- **PR #604** is the isolated immutable content-addressed source artifact store/resolver. Its diff from its declared base is limited to `forward/source_artifact_store_v1.py` and `tests/test_source_artifact_store_v1.py` (2 files).
- **PR #605** is the follow-on binding/capture/recovery/replay integration. It is stacked directly on the exact PR #604 head and does not duplicate the artifact store. Its additional recovery path context exists to replay recorded absolute VPS paths inside an isolated temporary root; specialist evidence projections bind the relevant gate outputs.
- **PR #601** remains the delivery-critical-path document; do not reopen scope or move the delivery date while these security/acceptance gates are being closed.

### Latest security closure on PR #604

The P2 oversized-artifact read finding is closed in the current PR #604 source head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`: `_read_regular_file` checks `fstat().st_size` against `_MAX_ARTIFACT_BYTES` before reading, uses bounded chunks with a one-byte overflow sentinel, and rejects growth beyond the cap during reading. The regression test replaces the digest target with a 129-byte on-disk file under a 128-byte cap and expects `SOURCE_ARTIFACT_SIZE_INVALID`.

Exact PR #604 synthetic merge candidate `3b60eed411812fc77eca49fa3fdb1dd7c93fa8c1`:
- Full repository regression: **1,910 passed + 84 subtests** (run `48208292422`).
- Dashboard-native and browser-render: both successful (runs `48208292355`, `48208292273`).
- The PR diff remains only the artifact store module and its tests; no runtime integration was pulled into this isolated layer.

### Current PR #605 exact-head validation

**Source/test head:** `3bb0eac6b23ec28d3ded1f65c8f81edea41322a0`  
**Synthetic merge candidate:** `ac453a8b05a648b0d1ec3314ffbff345a870a4c5`, merging the exact #605 source head into #604 head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`.  
**PR #605:** OPEN / Draft / unmerged; **PR #604:** OPEN / Draft / unmerged.

The 10 commits after the earlier `684a885...` validation head include code/test changes for direct-source provenance metadata, deterministic event identity, same-snapshot and Journal immutability assertions; they are not treated as documentation-only. The current exact-head CI has rerun all three workflows successfully:
- Full repository regression on actual synthetic merge ref: **1,930 passed + 84 subtests** (run `48244030429`; log checked out `ac453a8...`).
- Dashboard-native on exact source head `3bb0eac...`: **135 passed + 19 subtests** (run `48244030588`).
- Browser-render on exact source head: **PASS** (run `48244030359`).
- Browser diagnostics: seven specialists registered/executed, witness verified, `BLOCKED_RISK_VETO`, `execution_enabled=false`, `orders_placed=false`; Strategy V2 remained `BLOCKED / NO_TRADE`. Gate.io chart/API batch parity, visible candles, 1m/15m responsive render, stale/gap fail-closed states, and multilingual Mother chat checks passed.
- Both PR #605 inline security review threads remain resolved. PR #605 is 128 commits ahead of #604 and 0 behind; merge base is exactly #604 head.

### Stop conditions / next safe action

No duplicate artifact store, replay engine, or second integration PR should be created. Do not rebase/re-stack without a concrete ancestry defect. Do not mark the PRs ready, merge, deploy, write to production Journal, alter VPS/services/schedulers/feeds, enable Paper/Live execution, place orders, or move capital in this acceptance phase. The next action is an independent final review of the exact current PR heads and their synthetic merge candidate, then a separate explicit authorization decision. Any new code change invalidates the affected exact-head test claim and must rerun the same three acceptance workflows before reconsideration.

This is a documentation-only checkpoint append. The tested source heads and synthetic merge candidate are the exact SHAs recorded above; this new documentation commit itself is not represented as having been separately tested.


## Real VPS read-only recovery-bundle audit and latest exact-head status — 2026-12-09

### Exact VPS safety boundary
A read-only SentinelX inspection found the single enrolled host `HES-Trade-Agent-VPS`. Its active checkout is on branch `feat/no-trade-counterfactual-maturity-v2`, HEAD `30794d906e2a8ec4ea401c967c32bee1b1c08164`, with **1,109 dirty/untracked/deleted working-tree entries**. This is not the PR #605 branch and is not a clean test checkout.

**Hard stop:** do not checkout, reset, clean, stash, rebase, run project tests, or write PR files into this active VPS working tree. Do not change services, schedulers, feeds, Journal, or production data. The audit below was read-only.

### What the real VPS evidence proves
The existing recovery evidence JSON is present and self-digest-valid:
- Recovery run ID: `a209ca2f861949f0b8936f7272892dbc`.
- Recovery status: `PASS`.
- Candidate code head: `7bc87617440cee0861cce608c297ef26613ce020`.
- The declared evidence digest matches the recomputed digest.
- All five declared recovery artifacts (sample ledger, 1m candle ledger, collector log, soak wrapper, candidate collector manifest) are regular non-symlink files and each actual SHA-256 matches its declared SHA-256.
- The candidate 1m ledger exists as a regular file (1,499,751 bytes).
- The six required release inputs are present as regular non-symlink files: release manifest, manifest checksum, soak script, market-data reader, collector entry point, and collector module. The release manifest identifies the same candidate head and contains 642 listed files.

This proves integrity/presence of the **existing real VPS recovery bundle only**. It does **not** prove that PR #605's new capture/restore/replay code has yet been run against those real bytes.

### Latest GitHub exact-head validation
- PR #604 remains OPEN / Draft / unmerged at source head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`; its P2 bounded artifact-read finding is closed.
- PR #605 remains OPEN / Draft / unmerged at current head `0c7a1ad1edac8649b7469da6cf16def4d5bf960a`, stacked directly on PR #604.
- All three workflows are successful for the current PR #605 revision:
  - Full repository: **1,930 passed + 84 subtests** (run `48244842297`).
  - Dashboard-native: **135 passed + 19 subtests** (run `48244842220`).
  - Browser-render: **PASS** (run `48244842294`); chart/API parity and 1m/15m rendering plus multilingual chat checks passed; `execution_enabled=false`, `orders_placed=false`.
- PR #605 description was updated to remove stale/duplicated gates and distinguish implemented code-level replay from the remaining real-VPS and strategy-family acceptance work.

### Remaining P0 gates — no duplicate implementation
1. Validate the exact PR #605 implementation against a **read-only copy** of the real VPS recovery bundle in a separate isolated temporary environment. Never use or mutate the dirty active checkout; no production writes.
2. Prove explicit Range and Trend family evaluator outputs and provenance are reproducible from the same restored snapshot. Seven Mother-stage replay is not, by itself, proof of every strategy-family evaluator.
3. Complete the independent final review of the exact #604 → #605 stacked merge candidate.

No merge, deployment, production write, Journal mutation, service/scheduler/feed change, Paper/Live authority increase, order, leverage, or capital movement has occurred. This checkpoint append is documentation-only; the new documentation commit must receive its own exact-head CI before its test status is called green.


## Exact PR code replayed against the real VPS recovery bundle and live snapshot — 2026-12-09

### Isolated execution method and VPS integrity
The exact PR #605 head `cdf049a8d7956ae33a67a7c0dfe21472f51522ee` was shallow-cloned from GitHub into a temporary directory on the single VPS. A separate temporary runtime-data root was populated with read-only copies of the current persisted inputs, including the 15m/1h/4h/1m Gate.io candles, 1m sealed segment package, prior Journal, current News snapshot, recovery evidence and five recovery artifacts, candidate 1m ledger, and six required release inputs.

- Copied 333 direct regular files (140,173,407 bytes). One unrelated 1m integrity diagnostic file was skipped because the SentinelX read-only process lacked permission to read it; it was not an input to this replay.
- The exact cloned source HEAD was checked before execution and matched `cdf049a...`.
- All generated artifacts and the isolated Journal were confined to the temporary directory; the temporary directory was removed after each run.
- A post-run read-only check confirmed the active VPS checkout was unchanged: branch `feat/no-trade-counterfactual-maturity-v2`, HEAD `30794d906e2a8ec4ea401c967c32bee1b1c08164`, dirty-entry count still **1,109**, and zero leftover replay temp directories.
- Do not checkout/reset/clean/stash/rebase the active VPS working tree. Its dirty state remains an explicit safety boundary.

### Real recovery dependency closure
Using the exact PR implementation against the copied real recovery bundle:
- Captured the five declared recovery artifacts, candidate 1m ledger, and six release inputs into immutable refs.
- Restored all **12** dependencies into a fresh isolated root.
- Re-ran the official recovery verifier with recorded original path context.
- Result: **VERIFIED**, run ID `a209ca2f861949f0b8936f7272892dbc`, candidate head `7bc87617440cee0861cce608c297ef26613ce020`, release manifest SHA-256 `d1b88f17fba33f78aa0b2952ac1838253f30865a51398e98092f9a8d7f377d76`.

### Full Mother replay and Range/Trend family evidence
The exact PR implementation then captured the copied real VPS market/news/recovery inputs, wrote one event only to an isolated temporary Journal, and replayed that event twice:
- Full Mother replay: **VERIFIED**; all seven stages reconstructed: Data Quality, Market Structure, Signal, Confirmation, Risk, Decision, Evaluation.
- Recovery dependency closure within the full replay: **VERIFIED**.
- Second replay: **VERIFIED**; trace and audit identity stable.
- Journal bytes before/after replay were identical. No duplicate row or mutation.
- Range and Trend family evaluation matrix was included in the same Mother snapshot and compared by the full replay. Shared snapshot SHA-256: `bb05709bcc4e21add1052bec84202dbcb56593917d42b23f54d6c959be822cd8`.
  - Range Mean Reversion: `NO_CANDIDATE`, reason `BOUNDARY_TOUCHES_NOT_PERSISTENT`.
  - Trend Breakout: candidate count **0**.
- Mother decision: `NO_TRADE`, primary reason `MOMENTUM_OR_FLOW_NOT_CONFIRMED`. This is the expected fail-closed result for the evidence available; no forced trade.
- `execution_enabled=false`; `orders_placed=false`.

This closes the real-bundle capture/restore/reverification and same-snapshot Range/Trend replay gates for this exact PR head. The live VPS was not modified; this was a copied-data isolated execution.

### Exact-head CI on PR #605 head cdf049
All three workflows completed successfully on the same source head:
- Full repository regression: **1,930 passed + 84 subtests** (run `48245670609`).
- Dashboard-native: **135 passed + 19 subtests** (run `48245670286`).
- Browser-render: **PASS** (run `48245670481`). Browser diagnostics: seven specialists executed, `BLOCKED_RISK_VETO`, `execution_enabled=false`, `orders_placed=false`; Gate.io chart/API parity, 1m/15m responsive rendering, stale/gap fail-closed behavior, and multilingual chat checks passed.

### Current hold
PR #604 remains OPEN / Draft / unmerged at `cf246111a8114e9ad9cfb0ae6ed64464d08232a1`. PR #605 remains OPEN / Draft / unmerged at `cdf049a8d7956ae33a67a7c0dfe21472f51522ee`, stacked directly on #604. The remaining gate is final independent review of the exact #604 → #605 merge candidate, including its security/provenance diff. No merge, deployment, production Journal write, service/scheduler/feed change, Paper/Live authority increase, order, leverage, or capital movement is authorized by these tests.


## Journal artifact growth risk and compact Evaluation projection — 2026-12-09

### Risk discovered before merge
The current VPS Writer timer runs every 15 minutes (96 runs/day). The persisted Journal file was 53,791,011 bytes. The original PR #605 implementation stored the entire prior Journal as a new content-addressed artifact on every run. Since each append changes the file, this could add approximately 5,163,937,056 bytes (**4.81 GiB**) per day before accounting for file growth. This is a merge-blocking disk-footprint risk against the HES under-10-GB target.

### Measured replacement
The actual Evaluation specialist calls `read_decision_journal(limit=100)`; its consumed projection contains the latest 100 events, record/decision counts, truncation state, and event hashes. On the real VPS:
- Full Journal source: **53,791,011 bytes**.
- Exact Evaluation projection: **224,167 bytes**.
- Zstandard level-9 projection artifact: **11,568 bytes**.
- Estimated Journal projection storage at 96 runs/day: **1.06 MiB/day**, **31.77 MiB/month**, **0.377 GiB/year**. This excludes other market/news artifacts.

### PR #605 correction
- Store the exact Evaluation-consumed projection as a bounded, immutable `decision_journal_projection_zstd` artifact (2-MiB maximum).
- Preserve the full source Journal SHA-256 and byte length as provenance metadata; do not duplicate the full 53-MB Journal into the artifact store every 15 minutes.
- Read the Journal source once through the bounded safe-source reader, validate every record from the captured in-memory bytes (no temporary 53-MB disk copy or second disk scan), and compare the computed projection digest with the Evaluation specialist's own `decision_journal_projection_sha256` evidence ref. Preserve before/after file identity, size, and mtime checks; if the source changes during capture, fail closed.
- Full replay resolves, decompresses, hashes, validates, and injects the captured projection into `LiveMarketContext`; it does not depend on the later mutable Journal file.
- Tests now use a 200-row padded Journal to assert the 100-row projection and compression bound, mutate the source Journal after capture and still require full replay to verify, and tamper the compressed projection to require UNVERIFIABLE.
- This is an exact replay of the input consumed by Evaluation, with a full-file hash/size commitment; it is deliberately not a second full copy of the append-only Journal.

The correction is on the existing PR #605 branch (no new PR), code/test head **d5e6ba3724c0370b7a279370cd2c9232d4c4ef2d**. Exact-head validation completed successfully:
- Full repository regression on synthetic merge candidate **4bb2c840e53bc8a1afb23a1cbcf87bbac968f72e**: **1,930 passed + 84 subtests** (run 48250131435).
- Dashboard-native: **135 passed + 19 subtests** (run 48250131411).
- Browser-render: **PASS** (run 48250131431); seven specialists executed, witness verified, BLOCKED_RISK_VETO, execution_enabled=false, orders_placed=false; chart/API parity, responsive 1m/15m, stale/gap fail-closed, and multilingual chat passed.
- Targeted local tests on an isolated temporary clone of the exact source head: **15 passed**.
- PR #604 current head **cf246111a8114e9ad9cfb0ae6ed64464d08232a1**; comparison confirms #605 descends from #604 (132 commits ahead, 0 behind; merge base cf246111). PR #604 has no unresolved review threads; the two #605 review threads are resolved/outdated.

The compact Evaluation projection storage gate is now validated on the exact code/test head. PR #604/#605 remain OPEN / Draft / unmerged; independent final review is still required. No merge, deployment, production write, or order activation is authorized.


### Journal I/O reduction and exact-head verification — 2026-12-09
The full-file validation semantics are retained, but the redundant temporary-file round trip was removed:
- `read_decision_journal` now accepts an internal immutable byte payload for the capture path and uses an in-memory stream; the normal path-based reader retains its symlink/regular-file checks and trailing-newline preflight.
- Capture passes the already safely-read source bytes directly to the canonical validator. Every historical row is still parsed and validated (including row size, JSON/schema constraints, duplicate event IDs, provenance, execution-off, outcomes, and final newline); only the projection output is limited to the latest 100 events as before.
- No temporary copy of the 53-MB Journal is written and no second full disk read is performed. Full source SHA-256/byte-length provenance and before/after file identity/size/mtime checks remain intact.
- Added a regression assertion that byte-stream and path-based projections are exactly equal, and that a missing final newline is rejected.

Exact PR #605 head: `0a0a3960d4b666ceb2b478c9f61294c432211c59`.
All three workflows passed on this exact head:
- Full repository regression: **1,930 passed + 84 subtests** (run `48254973316`).
- Dashboard-native: **PASS** (run `48254973283`).
- Browser-render: **PASS** (run `48254973305`), including 1m/15m Gate.io chart/API parity and multilingual Mother chat.
PR #605 remains OPEN / Draft / unmerged, stacked on PR #604. These results do not authorize merge, deployment, live writes, or order activation.


### Final Journal byte-stream safety gate — 2026-12-09
A further security review retained path-level protections even when the validator receives the already-read byte payload:
- `read_decision_journal(..., _raw_bytes=...)` still rejects a symlink or non-regular path.
- It binds the supplied immutable bytes to the current file's stat size before parsing; the capture path additionally retains the pre/post device, inode, size, and mtime identity check.
- Added a regression test proving a symlink cannot bypass the regular-file check through the byte-stream path.
- The malformed trailing-newline fixture now preserves the original byte length so it isolates the newline validator rather than correctly failing earlier at the byte-length binding.

Final source/test head: `6b53f1543f04c915e917a15fcf434e1cfcf49bbc`.
All exact-head workflows passed:
- Full repository regression: **1,930 passed + 84 subtests** (run `48255441680`).
- Dashboard-native: **PASS** (run `48255441771`).
- Browser-render: **PASS** (run `48255441676`), including Gate.io 1m/15m chart/API parity and multilingual Mother chat.
The prior fixture-only test mismatch at head `507ea3ecf8e629fd9ba422afc08e0b7fb5ca41b0` was corrected; no production-code defect was indicated by that failure.

PR #605 remains OPEN / Draft / unmerged, based on PR #604. Comparison against PR #604 head `cf246111a8114e9ad9cfb0ae6ed64464d08232a1` is **140 ahead / 0 behind**, with that exact commit as merge base. Both PRs remain held for final independent security/provenance review; no merge, deployment, live data write, or order activation is authorized.



## Cross-workstream Master Checkpoint — 2026-12-10

### Recovery / immutable source chain
- PR #604 current exact head: `8a3a7c83f7dba884a04f4434b04cd090ba094208`; exact-head CI 3/3 successful.
- PR #605 current exact source/test head: `b4036df6150048eb4c931b03aab15510a65510a0`; exact-head full repository regression **1,937 passed + 84 subtests**, Dashboard-native PASS, Browser-render PASS (workflow runs 48508974084 / 48508974085 / 48508974105).
- The #605 code/test head `b4036df...` is **148 commits ahead / 0 behind** current #604 head. All subsequent commits in this refresh are documentation-only Master Checkpoint updates; the branch ancestry retains #604 head as merge base. The stacked branch remains on #604; do not retarget to main.
- Independent security audit found two additional path-confinement gaps and fixed them on the existing #605 branch: explicit `source_root` escape now fails closed; Full Replay market-source restoration now uses descriptor-relative `write_confined_file` rather than path-based mkdir/write. Added regressions for outside-root reads and symlinked destination parents.
- Existing adversarial coverage remains: artifact-size/growth checks, no-follow symlink traversal, nonblocking FIFO handling, bounded zstd expansion, canonical recovery artifact/candidate path checks, and injected mid-write failure with partial-tree cleanup.
- The original real-bundle copy-only acceptance on code head `cdf049a8...` has now been repeated on the latest exact code/test head `b4036df6150048eb4c931b03aab15510a65510a0` (the cloned PR branch head `9a974eafb...` contains only later documentation commits). The repeat copied 415 regular `data/forward` files / 162,915,607 bytes and all 644 candidate-release files / 72,337,526 bytes into an isolated temporary root; it skipped symlinks rather than following them and skipped one unreadable, unrelated 1m integrity diagnostic. The real Gate.io market inputs, prior Journal copy, 24-hour recovery bundle `a209...`, candidate root and release were used; a fresh synthetic News snapshot was used for this repeat. The candidate root and release copy were made read-only. The isolated writer recorded a NO_TRADE event with recovery status VERIFIED; two full replay calls both returned VERIFIED, including raw-source, evaluation, all seven Mother stages and recovery dependency closure. The second replay reproduced the same event/hash/trace/audit values; the isolated Journal bytes were unchanged during replay. The active VPS was not written by the test. The scheduled production Journal writer appended its own separate event `hes-mother-ce1bf635...` at 09:13:26 UTC during the second run; systemd confirms this was the normal timer/service, not the isolated test. The first latest-head copy-only run also returned VERIFIED. The exact `b4036df...` head has full green CI and the added path regressions.
- A fresh read-only run of the official verifier on the VPS on 2026-12-10 also returned `VERIFIED` for the same `a209...` bundle: 86,400-second soak, 1,440 new closed candles, 1,438 samples, zero gaps, zero duplicates, maximum observed candle age 82 seconds. The bundle window is 2026-11-13 to 2026-11-14; it remains within the verifier's 30-day evidence-age limit. This verifier check did not run Mother replay and did not write production data.
- PR #604/#605 remain OPEN / Draft / HOLD / unmerged. Review comments are owner-authored; an independent maintainer approval is still required. No merge, deployment, production write, Journal mutation, Paper/Live authority increase, or order activation.

### Release/version truth
- `current`, `precision-current`, Paper Evaluator, Learning Loop and Precision Journal resolve/run on immutable release `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`. The previous Evaluator skew to `4739e158...` is resolved.
- Range V2 shadow is a distinct research runner pinned to `9888a349...`; keep it separate pending compatibility review rather than forcing a global release-pointer change.
- Active checkout is heavily dirty and contains many preserved worktrees; do not reset, clean, garbage-collect, or use it as a test workspace.

### Strategy coverage / issue #576
- A read-only PR #577 diagnostic sidecar was executed against current immutable `6f03a3fd...` indicator logic and current closed Gate.io Spot BTC_USDT candles.
- Last 24h sample: 96 closed 15m windows; 75 diagnosable and 21 blocked by 15m UNKNOWN/TRANSITION; zero candidates across all six current variant/direction combinations.
- Existing indicator variants are `trend_confirmation`, `momentum_breakout`, and `range_mean_reversion`; there is no pullback-continuation variant. Range remains research-only and requires 15m/1h/4h RANGE.
- At the latest 08:45 UTC close, 15m/1h were BEARISH and 4h TRANSITION; Momentum Breakout SHORT passed Donchian, ADX, ROC and MACD but failed the existing 1h+4h alignment rule. Do not weaken the gate to force a candidate.
- Mother Paper-shadow permission is already true, but recent Mother events show `candidate_count=0` / `NO_TREND_FAMILY_CANDIDATE`. The live `CANDIDATE_LOCKED_NOT_ACTIVE` state belongs to the separate IDENTIFY route; it is not the reason the Mother Paper-shadow lane has zero candidates.
- The root coverage gap is missing pullback-continuation coverage plus strict multi-timeframe regime fragmentation. Any pullback strategy is a new hypothesis: preregister and freeze its rules, evaluate on separate chronological/OOS evidence with costs, and keep it research-only until independently accepted. No thresholds or authority were changed.
- Precision entry remains blocked by missing immutable 15m setup linkage; four existing records are not resolved closed trades and costs remain assumption-based. Range V2 has zero candidates in its current tested sample; do not relax filters based on yield alone.

### Current closure conditions
1. Completed: repeat copy-only restore and full Mother replay on exact #605 code/test head `b4036df...` using the real a209 recovery bundle and copied VPS inputs; two deterministic replay calls VERIFIED. The News snapshot in this repeat was synthetic; no production write was made by the test.
2. Obtain independent maintainer security/provenance review for #604/#605.
3. Preregister a pullback-continuation research hypothesis before any new backtest; preserve existing trend, confirmation, risk, 3R, news, and Range acceptance gates.
4. Resolve immutable 15m setup linkage and obtain verified cost/OOS evidence before any performance acceptance.

This checkpoint is evidence-only. All live execution and order placement remain disabled.


## Strategy-family coverage and release-chain verification — 2026-12-10

### #576 root-cause and research follow-up

- Root cause confirmed: the existing indicator family exposed Trend Confirmation, Momentum Breakout and Range Mean Reversion, but no pullback-continuation hypothesis. The previous evaluator/diagnostic path also returned early for 15m `TRANSITION`, preventing a dedicated pullback family from being evaluated there.
- Draft PR #607 (`feat/pullback-continuation-research-v1-20261210`) is stacked on diagnostic PR #577. It adds `pullback_continuation` as a separate research-only variant, allows 15m `TRANSITION` only for this variant, and keeps existing Trend/Momentum/Range gates unchanged. It is not in the Mother candidate list and has no Confirmation/Risk Gate or execution authority.
- Frozen rules and evaluation protocol: `docs/research/PULLBACK_CONTINUATION_RESEARCH_V1_PREREG_2026-12-10.md`. The prospective 30-day holdout has not started and requires separately approved deployment/activation.
- Coverage-only check over the latest 96 closed 15m windows: 41 BULLISH, 21 TRANSITION, 32 BEARISH, 2 RANGE; zero pullback candidates and zero diagnostic/evaluator parity mismatches. Over 192 direction-window rows, overlapping blocked reasons included price outside EMA20–EMA50 zone 179, RSI outside frozen band 155, 1h direction not confirmed 125, DMI not aligned 96, EMA stack not aligned 96, MACD not aligned 96, 4h opposed/unknown 48 and 15m opposed/unknown 77. This is not a performance test. No thresholds were tuned after seeing the result.
- Targeted tests on the new branch: 33 passed. Exact-head PR #607 CI on `b06a2e94...` is green 3/3: full repository regression **1,783 passed + 84 subtests passed**, Native OHLCV Browser Render Smoke success, Native OHLCV Dashboard Single Path success. PR #607 remains Draft pending independent review. Issue #576 remains OPEN; zero candidate yield in this sample means strategy coverage is not yet demonstrated.

### Release pointer and service-chain check

Read-only verification on the single VPS confirmed:
- `current` and `precision-current` both resolve to immutable release `6f03d8a...`.
- `hes-strategy-paper-evaluator.service` and `hes-strategy-learning-loop.service` run from release `6f03d8a...`.
- `hes-indicator-strategy-forward-paper.service` uses `/opt/hes-trade-agent/current`; `hes-precision-entry-journal.service` uses `/opt/hes-trade-agent/precision-current`.
- `hes-range-strategy-v2-shadow.service` is intentionally pinned to separate research release `9888a349...`, with its own 15-minute timer. This is an isolated research runner, not a mismatch in the active Paper/Learning/Precision release. No release pointer was changed.
- PR #604 and #605 remain unmerged. #605 code/test head `b4036df...` is aligned with #604 head `8a3a7c8...` (148 commits ahead, 0 behind); documentation-only checkpoint commits sit above the #605 code/test head. PR #607 is a separate Draft stack on #577 and does not change the active release chain.


### PR dependency graph — read-only verification 2026-12-10

The Recovery/Journal work now has a clean shared trunk with two sibling stacks:

`#585 (main)` → `#595` → `#598`, then:
- Mother runtime journal branch: `#599` → `#600` → `#601` (documentation/acceptance).
- Immutable artifact/replay branch: `#604` → `#605`.

Verified bases:
- #585 → `main`
- #595 → #585 branch `integration/range-mother-three-prs-20261205`
- #598 → #595 branch `integration/range-mother-holdout-20261207`
- #599 → #598 branch `feat/mother-authority-contract-v1-20261208`
- #600 → #599 branch `feat/mother-runtime-journal-e2e-v1-20261208`
- #604 → #598 branch `feat/mother-authority-contract-v1-20261208` (**retargeted 2026-12-10**)
- #605 → #604 branch `feat/immutable-source-artifact-store-v1-20261208`

Why #604 was retargeted: #604 is a clean descendant of #598 (**18 ahead / 0 behind**, merge base exactly #598 head `12db587...`). Against the old #600 base it diverged 9/7 because #599/#600 had additional documentation commits not present in #604. The relevant E2E test file from #600 is already in #604 with the identical Git blob SHA. No code/test dependency was lost. #604 and #600 are now siblings under #598. #605 remains a clean child of #604 (**161 ahead / 0 behind**, merge base exactly #604 head `8a3a7c...`); its code/test head `b4036df...` is 148 ahead / 0 behind, with 13 documentation-only commits above it.

All seven PRs remain OPEN/DRAFT/unmerged. Exact-head workflows are green: #585's 32 workflows succeeded; #595, #598, #599, #600, #604 and #605 each passed the three exact-head regression/native-OHLCV workflows. Do not merge out of order; independent review and approval remain required at each dependency boundary.

Separate stacks:
- #601 is a documentation/acceptance branch based on #600.
- #602 → #603 is a separate News freshness/browser-smoke stack.
- #577 → #607 is the separate strategy-coverage research stack; #577 has 32/32 workflows green; #607 is Draft, full CI green (1,783 repository tests + 84 subtests, plus both native OHLCV workflows). It is not part of the Recovery merge chain.

No PR was merged, no Release pointer changed, and no deployment/service restart was performed in this work.


### Mid-restore failure-injection proof — 2026-12-10

At test time the #605 branch head was `b3966dba905e9eec7e653295e38ad078b39909e3` (same code/test content as `b4036df...`; later commits through `9d36a8...` were documentation-only). The complete `tests/strategy/test_mother_recovery_dependency_closure_v1.py` file passed (**8 passed**). The explicit `test_recovery_dependency_restore_cleans_partial_tree_after_mid_write_failure` injects an `OSError` after the first successful dependency write, asserts fail-closed `RESTORE_FAILED`, and verifies that the partial destination tree is removed. It ran from an isolated temporary clone; no production files were written.


### Independent maintainer review handoff — 2026-12-10

Posted explicit top-level maintainer review requests (review-only; no merge/deploy authorization) on:
- #604 immutable source artifact store — comment `7582357946`; requests independent security review of descriptor-relative no-follow traversal, bounded/concurrent-growth reads, FIFO handling, atomic publication/fsync and malformed metadata contracts.
- #605 Recovery/source→Journal→Replay — comment `7582358891`; requests independent review of source capture integrity, bounded zstd expansion/resource caps, atomic no-follow restore and mid-write cleanup, deterministic replay/tamper rejection and actual resource budget.
- #607 pullback research — comment `7582359779`; requests independent strategy review of preregistration, TRANSITION isolation, parity/accounting, holdout protocol and costs/net expectancy/drawdown/missed-trade gates. Explicitly highlights zero candidates in the latest 96 windows.

Exact current-head CI rechecked 2026-12-10:
- #604 `8a3a7c83...`: 3/3 success (full repository regression, Native OHLCV Dashboard Single Path, Native OHLCV Browser Render Smoke).
- #605 `7720fd73...`: 3/3 success (same three workflows).
- #607 `b06a2e94...`: 3/3 success (same three workflows).

Review governance:
- All three PRs remain OPEN/DRAFT.
- #604 has author-authored COMMENTED reviews only; #605 has author-authored COMMENTED reviews only and its two inline threads are resolved by the author. #607 has no reviews.
- No independent maintainer approval has been received. No reviewer usernames were available from the current repository review metadata, so no arbitrary reviewer was assigned/requested. The explicit maintainer requests are posted in each PR conversation; awaiting a real maintainer response.
- #576 remains OPEN; zero-candidate research is not accepted as strategy coverage.
- No PR merge, Ready-for-review transition, production deployment, service restart, Release pointer change or order activation was performed.


## 2026-12-10 follow-up — restore-parent and cleanup hardening

- `create_confined_directory` now validates the already-opened destination parent descriptor: it must be a directory owned by the effective runtime user and must not be group/other writable. This closes the remaining replaceable-parent gap around the fresh restore destination.
- Failed recovery restores now attempt explicit cleanup and return `RECOVERY_CLOSURE_CLEANUP_FAILED` if cleanup itself fails. Cleanup errors are no longer swallowed or represented as a clean rollback.
- Added adversarial tests for a group/world-writable parent and for a partially written restore tree whose cleanup fails. The latter confirms the partial destination remains visible and the operation fails closed.
- Exact PR #605 head: `e1595969c7104f0023292f14ccdbee2fe6cf8521`.
- Exact-head full repository regression: **1,939 passed + 84 subtests passed**. Native dashboard single-path and browser-render checks also passed.
- This remains an isolated PR test/recovery result. No production restore, merge, VPS mutation, service restart, or order activation was performed. Independent maintainer review remains outstanding.


## 2026-12-10 VPS / offsite recovery audit — read-only findings

- Local Restic repository: **5,158,798,702 bytes** (about 5.16 GB), 358 files observed; latest snapshot metadata file timestamp observed at **2026-12-10 06:39 UTC**. The repository is on the same VPS, so it is not an independent offsite copy.
- Same-host restore marker exists with `status=PASS`, snapshot ID `ec1e3f3d1a842e48cc1c559702cf55b49d71b583402027e838f71a9ff0908391`, created `2026-12-10T06:39:43Z`. This is a same-host `/var/tmp` restore drill, not a replacement-host restore.
- Replacement-host restore attestation JSON, signature, and expected public key are absent. Retention pruning must remain blocked.
- The 2026-12-07 encrypted recovery capsule is **18,369,148 bytes**. Its actual SHA-256 was recomputed from the local encrypted file and matched both the sidecar and manifest exactly. This capsule is an application/operational recovery tier, not a full VPS/Restic image.
- Dropbox `HES Trade Agent Backups` currently contains **364,211,075 bytes**, below the 400,000,000-byte hard cap but with only about 35.8 MB remaining. Its `restic-production-v1` remote folder exposes data-shard directories, while `keys`, `snapshots`, `index`, and `locks` are empty and no root config file is visible; it is not a usable full Restic repository.
- Both `hes-encrypted-local-backup.timer` and `hes-restic-production-dropbox-sync.timer` are currently **disabled**. They were not enabled during this audit.
- Critical scope drift must be reconciled before any sync is enabled: the deployed local backup script currently defines **61** root entries; the Dropbox sync validator accepts only **45** paths; the recovery README still describes a **43-root** snapshot. The sync script also has a 400 MB total-folder cap and a 128 MiB free-quota reserve, so the 5.16 GB local repository cannot be mirrored into the current Dropbox allowance.
- App footprint measured at **11,883,872,256 bytes (~11.88 GB)**, about **1.88 GB above** the under-10-GB target. Largest top-level consumers: worktrees ~4.42 GB, candidates ~2.34 GB, releases ~1.84 GB, archive ~0.83 GB, staging ~0.57 GB. The root Git working tree contains numerous modified/untracked/deleted paths; no cleanup, pruning, or deletion was performed.
- No VPS files, services, timers, backup repositories, release pointers, or trading execution settings were changed. No remote sync or retention operation was run. A second free storage destination with at least ~6 GB available, plus reconciliation of the 61/45/43-root scope contract, is required before full offsite recovery can be considered complete.


## 2026-12-11 — authoritative backup architecture decision (user-confirmed)

**Decision:** HES will use the two existing cloud destinations, Dropbox and MEGA. Do not introduce Google Drive or any other new storage provider/subscription for this recovery work. This supersedes the earlier suggestion to add Google Drive.

### Operating contract
- Keep one existing HES Backup Manager / backup workflow; reuse and repair existing rclone integrations and scripts rather than creating a parallel manager or duplicating backup logic.
- Dropbox remains in the architecture with the already-established HES operational folder hard cap of **400,000,000 bytes**. The latest audit measured **364,211,075 bytes** in that folder, leaving approximately **35.8 MB** before the cap. Do not treat the Dropbox account's total quota as the HES folder cap.
- MEGA is the second existing destination and is the intended destination to evaluate for the full encrypted Restic recovery repository, subject to verified available quota and a successful live connection/read/write/restore test. Do not assume its current quota or availability from historical notes.
- Historical MEGA evidence (2026-11-27) records 21 files / approximately 329.82 MB transferred and SHA-256/content verification passed. This is historical evidence only, not proof that the current VPS connection works.
- The 2026-12-11 VPS audit found an existing MEGA-related rclone configuration, but the installed rclone build (1.60.1-DEV) did not recognize the MEGA backend. Preserve existing credentials/configuration; diagnose compatibility in an isolated, reversible way before changing the production binary or config.
- Reconcile the backup-scope contract before enabling any schedule: local backup script = **61** roots, Dropbox validator = **45** paths, recovery README = **43** roots. Do not silently omit roots or rewrite scope based only on counts; produce one explicit, reviewed manifest and make all producers/validators/docs agree.
- Keep encryption, immutable/versioned recovery evidence, SHA-256 verification, quota checks, and independent restore validation. A successful upload or same-host restore is not a replacement-host recovery proof.
- Do not enable backup/sync timers, prune/retention, delete old copies, or alter production backup data until the scope is reconciled, destination capacity is measured, and an independent restore drill passes.
- Current recovery blockers remain: local Restic repository approximately **5.16 GB**; Dropbox HES folder cannot hold it under the 400 MB operational cap; replacement-host restore attestation is absent; Dropbox's remote Restic layout was incomplete in the last audit.
- No new paid service, no Google Drive, no new parallel backup manager. Prefer zero-cost reuse of existing Dropbox + MEGA.

### Required next sequence
1. Inspect the existing MEGA configuration and historical integration artifacts without exposing credentials.
2. Resolve rclone/MEGA compatibility reversibly (test a compatible isolated binary or supported existing client; do not replace production rclone blindly).
3. Verify MEGA live identity, available quota, remote listing, and a harmless test-object upload/download/delete in a dedicated test folder only.
4. Reconcile 61/45/43 backup roots into one reviewed manifest and update the backup, sync validator, and recovery documentation consistently.
5. Determine a quota-safe split: Dropbox for selected critical/encrypted recovery artifacts within its 400 MB cap; MEGA for the full encrypted Restic repository if capacity and restore validation permit.
6. Run SHA-256 comparison and an isolated replacement-host restore drill; create independently verifiable attestation.
7. Only after all gates pass, propose enabling schedules and retention. Preserve every existing recovery copy until then.

**Safety status:** This is an approved architecture decision, not an authorization to change cloud data, credentials, production binaries, timers, retention, or live deployment. Those remain gated by the sequence above.


## 2026-12-11 — safe execution audit and delivery-critical corrections

### PR #604 → #605 exact-chain revalidation

- PR #604 remains OPEN / Draft / unmerged at head `8a3a7c83f7dba884a04f4434b04cd090ba094208`; its three exact-head workflows (full repository regression, dashboard-native, browser-render) completed successfully.
- PR #605 remains OPEN / Draft / unmerged at head `261a487fd6c9da0a1c65d12be7e099830a943ba7`. The latest commit is documentation-only; the latest code/test head remains `b4036df6150048eb4c931b03aab15510a65510a0`. The three workflows on the current PR head completed successfully.
- Current ancestry is synchronized: #605 is **174 commits ahead / 0 behind** #604, and the merge base is exactly #604 head. No commit transfer, rebase, retarget, or duplicate artifact store is needed.
- Revalidated implementation boundaries: #604 uses descriptor-relative no-follow traversal, regular-file checks, nonblocking opens, bounded reads and digest/length verification. #605 uses the shared confined reader, canonical recovery-path bindings, per-segment decompression cap 512 MiB, total logical-stream cap 1 GiB, 60-second timeout and bounded temporary output; restore writes use descriptor-relative no-follow/exclusive creation.
- Restore destination creation enforces an owner-controlled parent with no group/other write permission. Cleanup errors are surfaced rather than silently treated as success. **Residual review item:** failure cleanup still calls path-based `shutil.rmtree(destination)`; the current recovery test file covers injected cleanup failure but does not demonstrate an adversarial same-UID ancestor replacement during cleanup. Keep the stack HOLD until cleanup is anchored to the validated parent descriptor, or the private-parent threat model is explicitly accepted and the missing race case is tested.
- Existing review submissions are owner-authored technical comments, not a separate human approval. The project remains a two-person owner/technical-agent workflow: the owner retains final acceptance authority. No merge, deployment, release-pointer change, service restart, or execution-authority increase is implied by green CI.

### Single-VPS and production state — read-only

- Active production Git HEAD remains `30794d906e2a8ec4ea401c967c32bee1b1c08164`, branch `feat/no-trade-counterfactual-maturity-v2`; active `current` resolves to release `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`.
- The production checkout remains dirty with pre-existing modified/untracked/deleted paths. Do not reset, clean, prune, or use it as a test workspace.
- Disk audit: 70% used, approximately 23 GB free. No production files, services, timers, Journal, backup objects, release pointers, or trading settings were changed during this audit.

### Restic scope — exact producer/snapshot comparison

- The installed Restic producer declares **61 logical ROOTS entries**, which resolve to **60 unique paths**.
- Latest full snapshot `ec1e3f3d1a842e48cc1c559702cf55b49d71b583402027e838f71a9ff0908391` (2026-12-10 06:38:58 UTC) contains **60 paths**; its path set exactly matches the 60 unique producer paths (zero missing, zero unexpected).
- The current retention planner requires **44 paths**; all 44 are present in that snapshot. It is a subset check, not a complete producer/manifest equality check.
- The Dropbox sync validator still requires `len(snapshot.paths) == 45` (and checks three release targets). The actual verified snapshot has 60 paths, so this stale count gate rejects the current full snapshot even though the producer and snapshot agree exactly. Its error label also says `NO_VALID_44_ROOT_FULL_SNAPSHOT`, which does not match the literal 45-path condition.
- Do not change the count to 60 by guesswork. First create one canonical path manifest from the actual producer, bind it to the snapshot and test the producer, retention planner, sync validator and recovery documentation against that same manifest. No sync or retention action is authorized before this reconciliation.

### Dropbox / MEGA capacity and compatibility — read-only

- Dropbox active remotes in the protected rclone config are `hesdropbox` and `hesbox`; no `hesmega` remote is configured there. Credentials were not read or displayed.
- Installed rclone is `v1.60.1-DEV` with no build tags; `rclone help backend mega` returns “didn't find backend called mega”. The current production binary therefore cannot use MEGA. Do not replace the production binary or alter credentials/configuration during this audit.
- Dropbox `HES Trade Agent Backups`: **24 files / 364,211,075 bytes**, within its 400,000,000-byte root cap; the read-only retention plan found zero prune candidates and 17 unknown objects (49,858,969 bytes) that must remain preserved.
- Dropbox `HES Trade Agent Backup Staging`: **7 files / 357,101,008 bytes**, including the older 343,053,692-byte recovery core and candidate sidecar.
- The global HES Dropbox audit sums both roots to **721,312,083 bytes** and reports 321,312,083 bytes above its 400,000,000-byte cap. However, the production sync script's cap guard counts only `HES Trade Agent Backups`, while the global audit's `GLOBAL_HES_ROOTS` includes both Backups and Backup Staging. This is a policy-scope mismatch, not permission to delete staging data. Preserve all files until the owner-approved cap scope and object classifications are reconciled.
- Account quota reported 2 GiB total, 721,312,083 bytes used and 1,426,171,565 bytes free. Account free space does not override the stricter HES folder-cap policy.
- The remote `RESTIC-RECOVERY-README.md` is dated 2026-11-24 and is stale relative to the 2026-12-10 snapshot. It describes the Dropbox core as an application/rebuild tier, not a complete OS image. Its historical statements must not be used as current full-system restore proof.
- No upload, download-to-restore, delete, remote rename, sync, pruning, timer enablement, or MEGA write test was performed.

### Next safe priority order

1. Resolve the #605 cleanup threat-model/test gap without changing production; rerun exact-head security, regression and browser/dashboard workflows.
2. Build and review one canonical Restic path manifest; align the producer (60 unique paths), retention gate (44-path subset), Dropbox sync gate (stale 45-path count), and recovery documentation.
3. Diagnose MEGA compatibility using an isolated compatible client/binary; preserve production rclone and credentials until a separately approved test plan.
4. Reconcile Dropbox Backups versus Backup Staging cap scope and classify every existing object; preserve unknown objects and all recovery copies.
5. Only after scope, quota and MEGA compatibility are proven, request authorization for a harmless dedicated-folder upload/download/delete test and independent-host restore attestation.
6. Keep PRs Draft/HOLD, production untouched, live orders disabled, and all Paper/Live authority unchanged.

**Session result:** read-only evidence gathering and this checkpoint addendum only. No scheduled monitor was invoked; no production, backup, timer, cloud-object, release, or trading mutation was performed.


## 2026-12-11 — cleanup threat-model clarification

The recovery restore cleanup review note above is narrowed by a fresh exact-source/test inspection:

- `create_confined_directory` opens the destination parent without following symlinks and enforces that it is a directory owned by the effective runtime user with no group/other write bits.
- `tests/test_source_artifact_store_v1.py` includes a regression that rejects a group/world-writable parent with `PARENT_NOT_PRIVATE`.
- `tests/strategy/test_mother_recovery_dependency_closure_v1.py` includes a failure-injection test proving cleanup failure is surfaced as `RECOVERY_CLOSURE_CLEANUP_FAILED`, rather than silently reported as success.
- Therefore the previously noted different-principal ancestor replacement scenario is addressed by the private-parent precondition and its test. Path-based `shutil.rmtree` remains a same-effective-UID concurrency consideration; same-UID processes are not treated as separate principals in the current threat model. If that threat model changes, descriptor-anchored cleanup is the next hardening step.

**Ruling:** accept the enforced private-parent boundary for the current deployment threat model; do not hold the whole #604→#605 chain solely for a hostile same-UID race. Keep the PRs Draft/HOLD for integrated acceptance and owner decision; no merge or deployment is authorized by this ruling.


## 2026-12-11 — fresh VPS footprint inventory (read-only)

- Re-measured `/opt/hes-trade-agent` with a privileged read-only `du -x -d 1 --bytes`: **11,717,562,186 bytes** (11.72 GB decimal / about 10.91 GiB). The under-10-GB target remains unmet; this is approximately 1.72 GB above a 10-GB decimal target.
- Largest top-level consumers: `.worktrees` **4,301,567,368 bytes**; `candidates` **2,294,457,787 bytes**; `releases` **1,865,168,152 bytes**; `archive` **823,338,468 bytes**; `forward` **658,355,147 bytes**; `staging` **563,885,848 bytes**.
- Largest individual worktrees observed: `hes-pulse-v1-20261119` ~794 MB and `real-family-behavioral-integration-v1-20261205` ~261 MB. Largest candidate trees include `rc-universal-indicator-engine-v1-20261117` ~463 MB, `universal-indicator-mainline-20261117` ~290 MB and `quarantine` ~273 MB.
- These names/ages do not establish that the worktrees or candidates are obsolete. No deletion, compression, cache purge, Git GC, worktree pruning, release cleanup, or archive removal was performed. Their branch ownership, dirty state, unique evidence and recovery dependencies must be checked before any cleanup.
- Filesystem: **55,592,271,872 bytes used / 84,423,864,320 total (70%)**, **24,520,126,464 bytes available**. Disk capacity is not the same as the HES application-footprint target.
- Next safe optimization: inventory each large worktree/candidate by branch/ref, dirty/untracked state, unique non-Git bytes, and whether its evidence is already captured in the approved backup manifest. Only then produce a reversible, owner-reviewed consolidation/pruning plan. Preserve the one-VPS constraint and never use the dirty production checkout as a cleanup workspace.


## 2026-12-11 — strategy arithmetic and risk precision audit (isolated; no production mutation)

### Scope and environment

- Audited immutable active release `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8` on the single VPS; production checkout HEAD remains `30794d906e2a8ec4ea401c967c32bee1b1c08164`, and its pre-existing dirty tree was preserved.
- Reviewed the active strategy-family router, Trend/Range/Indicator family engines, precision-entry engine, strategy gate pipeline, Risk Gate/policy, shared position sizing, risk assumptions, family result journals and 24h NO_TRADE/matured validation evidence.
- Ran the active release's complete `tests/risk` and `tests/strategy` suites with bytecode and pytest cache disabled and temporary pytest output under `/tmp`: **301 passed, 49 subtests passed**.
- No code/config/strategy threshold/production artifact/service/timer/market-data journal/backup/release pointer was changed; no order was sent.

### Confirmed numerical defect — exact 3R rejected by binary float

- `forward/precision_entry_engine_v1.py::_valid_context` converts entry/stop/target to binary float and computes `reward / risk`; strict `rr < min_rr` rejects values infinitesimally below 3 caused only by representation.
- Deterministic LONG and SHORT reproduction at BTC-scale price grid: entry 50,000.00, stop distance 0.01, target distance 0.03. Exact decimal ratio is 3; float calculation is `2.9999999992724042`; validator returns `RISK_REWARD_BELOW_MINIMUM` for both directions.
- A synthetic deterministic exact-3R grid stress test (100,000 combinations per grid, prices and stop/target distances constructed on 0.1 and 0.01 increments) produced float ratios below 3 in 36,000/100,000 (36.00%) and 37,440/100,000 (37.44%), respectively. These are constructed threshold vectors, **not observed-market rejection rates**.
- The defect is real in the precision-entry validator. It is not yet linked to any specific production NO_TRADE event. Corrective design: use one shared decimal-safe price/ratio primitive (parse raw decimal representations before arithmetic, reject bool/nonfinite, explicit precision/context, no epsilon that silently relaxes policy); keep the 3R floor unchanged. Add LONG/SHORT exact-boundary, just-below, just-above, very-small-price and large-price regression/property tests.

### Shared sizing and risk findings

- `core/risk/position_sizing.py` uses floats for stop fraction, fee/slippage, budget, notional and quantity. Decimal-reference comparisons across BTC-scale, small-price and large-price LONG/SHORT cases showed quantity relative error approximately (10^{-14})–(3	imes10^{-13})% in tested vectors; no evidence this ordinary sizing error explains the current NO_TRADE cohort.
- Sizing correctly includes configured round-trip fee and slippage in its risk-budget denominator and rejects malformed/nonfinite/boolean inputs. Current simulation assumptions are: equity 10,000 USDT, 0.5% risk/trade (50 USDT), fee 0.1% per side, slippage 0.05% per side, max notional 100% equity, leverage 1. These are explicit assumptions, not verified exchange fees, user equity or futures parameters.
- The sizing API has no venue tick-size, quantity-step, minimum-quantity, minimum-notional or precision metadata and does not quantize quantity down. This is acceptable only as a paper sizing proposal; it is not execution-ready.
- Search found only one production call site for `size_position`: `forward/strategy_gate_pipeline_v1.py`. Range and Indicator family engines do not consume the same shared position-sizing result; their cost/geometry checks are family-local. Shared capital/risk integration across all families is therefore incomplete.
- Legacy `core/risk/boundary.py::RiskPolicy` accepts booleans for numeric RiskInput fields because bool is an int subclass and only `math.isfinite`/range checks are used. Isolated probes showed `equity=True`, `leverage=True` and `current_drawdown_fraction=False` can still return ALLOW_SIGNAL. Its current call sites are backtest/reconciliation/test paths, not the main forward risk-sizing call; nevertheless, harden type validation before reusing it as a trusted risk boundary.
- Risk defaults are not fully unified: legacy RiskInput default risk fraction is 1%, while the active paper risk context and sizing configuration use 0.5%. The forward path passes 0.5% explicitly; preserve that and consolidate configuration ownership rather than silently changing either threshold.
- The spot-proxy model explicitly does not model futures funding, leverage or verified execution costs.

### What actually explains the latest NO_TRADE cohort

- Latest 24h audit (generated 2026-12-11 07:36 UTC): **191 unique NO_TRADE decisions**; 190 decisions have complete gap-free 24h forward coverage. The feed freshness at audit time was FRESH; invalid candle records excluded = 0 and invalid timestamps excluded = 0.
- Matured attribution for those 191 decisions: **106 CONFIRMATION_REJECT**, **73 CANDIDATE_GENERATION_LOCKED**, **10 REGIME_UNCERTAINTY**, **2 INVALID_PROPOSAL_GEOMETRY**.
- The two “invalid geometry” records actually have valid proposal geometry and recorded RR=3.0; both are SHORT proposals conflicting with independent LONG structure candidates and both have UNCONFIRMED confirmation. They are direction/confirmation rejections, not decimal-RR failures.
- The dominant gate reasons include `NO_CONFIRMED_20_BAR_BREAKOUT` (179 occurrences), `CONFIRMATION_NOT_VALID` (91), `AGENT_GATE_NOT_PASSED:risk` (93), `AGENT_GATE_NOT_PASSED:confirmation` (89), and `NO_TREND_FAMILY_CANDIDATE` (64). Counts are reason occurrences, not unique-event counts.
- Latest Range V2 forward-shadow report: 3,627 evaluated windows, **0 candidate setups**. Rejections: `RANGE_CLASSIFIER_NOT_CONFIRMED` 1,688; `BOUNDARY_TOUCHES_NOT_PERSISTENT` 1,493; `TREND_STRENGTH_TOO_HIGH` 213; `RANGE_WIDTH_OUT_OF_BOUNDS` 200; `NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL` 33. This points to strict setup qualification, not price precision.
- Router currently recognizes Trend Breakout (candidate-locked, not active) and Range Mean Reversion (research-only, not active). Indicator family has three research variants (trend confirmation, momentum breakout, range mean reversion) but is not a live-authorized router profile.
- Family result projection: Trend has 95 candidates/90 raw outcomes (31 wins, 52 losses, 7 timeouts); Range has 62 candidates/62 raw outcomes (17 wins, 45 losses). **Both families have zero performance-eligible resolved outcomes and null eligible win rate.** These raw counts must not be presented as validated win rates.

### Priority corrective plan (no threshold relaxation)

1. P0: fix precision-entry exact-boundary arithmetic using shared Decimal-safe helper; add symmetric LONG/SHORT exact-3R tests. Keep minimum 3R unchanged.
2. P0: unify all family geometry, net-cost RR and sizing through one versioned numeric/risk contract; do not authorize Range/Indicator until they consume the same Risk Gate and sizing contract.
3. P0: harden legacy RiskPolicy boolean/type validation and align the risk-fraction source of truth (retain active paper 0.5% setting).
4. P1: add exchange/instrument filter adapter (tick, lot/step, min quantity/notional, fee tier, contract multiplier, funding where applicable); paper proposals must show pre/post quantization risk and reject if rounding breaks stop geometry or 3R.
5. P1: separately investigate strict Trend breakout/confirmation and Range classifier rejection rates from frozen evidence; do not weaken gates just to increase trade count.
6. Rerun isolated numerical property tests, full strategy/risk regression, and counterfactual validation after any proposed code change. No production deployment, Paper authority change or live trading without separate approval.

**Session ruling:** the float-based exact-3R rejection is confirmed; the latest NO_TRADE cohort is primarily caused by confirmation and candidate-authorization gates, not demonstrated decimal arithmetic failures. The precision defect is a valid P0 correction, but no fix has yet been applied.


## 2026-12-14 — Raw-source replay stack refresh and storage-growth gate

### Corrected implementation status — reuse existing work

- The earlier 2026-12-14 checkpoint statement that no source-artifact implementation was complete is superseded by the existing PR stack discovered and revalidated today:
  - PR #604 implements the content-addressed, exact-byte source artifact store/resolver. Current head: `8a3a7c83f7dba884a04f4434b04cd090ba094208`; exact-head Actions: **3/3 successful**.
  - PR #605 integrates the store with Mother capture, Journal evidence, recovery dependency closure, and full read-only replay. Current head: `aa6130deb96fd0572d04fa505e9c4b6b6c04e0b2`; exact-head Actions: **3/3 successful**.
  - #605 is directly stacked on #604. Both remain OPEN / Draft / HOLD / unmerged. Review comments exist, but the submitted review records are from the PR owner; independent maintainer approval is still absent.
- #605 includes no-follow source capture, bounded Zstandard restore, recovery dependency closure, seven-specialist replay, and a compact Evaluation journal projection. Its documented full copied-data replay was last repeated on code/test head `b4036df6150048eb4c931b03aab15510a65510a0`; current head `aa6130d...` is 30 commits ahead and has green exact-head CI, but that manual real-bundle replay has not been repeated on the current head. Do not claim current-head copied-data acceptance.
- Do not create another artifact store, Journal writer, Mother orchestrator, or duplicate replay branch. Continue from #604 → #605.

### New measured storage risk — not yet bounded

Read-only VPS measurements on the current persisted Gate.io inputs:

- 15m source: **1,393,050 B / 4,137 rows**.
- 1h source: **578,646 B / 1,720 rows**.
- 4h source: **271,829 B / 805 rows**.
- 1m source file: **9,608,953 B / 28,787 rows**. Its existing sealed manifest covers **9,095,227 B / 27,272 rows**; the changing unsealed hot tail is **513,726 B / 1,515 rows**.
- Mother Journal writer cadence is 15 minutes (**96 captures/day**). #605 stores exact whole-file artifacts for unsegmented 15m/1h/4h feeds and an exact hot-tail artifact for the segmented 1m feed. Content-addressing deduplicates identical bytes, but a newly closed candle changes the corresponding whole-file/hot-tail hash; stable historical prefixes in the unsegmented files are therefore stored again.
- Steady-state estimate, assuming each feed changes at its candle cadence and every 15-minute Mother run captures the source: approximately **198.6 MB/day / 5.96 GB per 30 days (5.55 GiB/month)** for these four market inputs alone. This excludes News, runtime code/config, manifests, and other artifacts. It is an estimate from current file sizes and capture cadence, not observed artifact-store growth.
- The compact Evaluation projection estimate in #605 (**1.06 MiB/day**) covers that projection only; it does not bound the market-source artifact growth above. The current #604/#605 implementation has no complete retention/garbage-collection policy for source artifacts.

### Required next gate — stable chunk reuse, exact replay, bounded retention

1. Preserve exact original JSONL record bytes; do not normalize them and label the result as raw bytes.
2. For unsegmented 15m/1h/4h sources, add stable UTC-time-bucketed immutable chunks so only the active bucket changes; each Journal event binds an immutable compact manifest of chunk refs and exact whole-source digest/count/time ranges.
3. Reuse #604's content-addressed store and #605's capture/replay path. Keep the existing sealed 1m segment package compatible; do not add a competing archive or rewrite the live collector merely to make a test pass.
4. Add tests proving byte-for-byte reconstruction, unchanged-chunk dedup across consecutive snapshots, changed-tail isolation, malformed/gap/duplicate rejection, manifest tamper rejection, and full Mother replay from the reconstructed source bytes.
5. Define reference-aware retention only after the Journal retention boundary and every live/replay reference are enumerated. Never delete an artifact merely because it is old; preserve every referenced digest. Prove a bounded disk envelope and safe GC behavior in an isolated test before any production capture or cleanup.

**Ruling:** #604/#605 have implemented the missing raw-source artifact and replay mechanism, but they are not accepted or deployed. The newly measured source-artifact growth estimate is a material storage blocker under the <10 GB application-footprint target. Keep both PRs Draft/HOLD until stable chunk reuse, reference-safe retention, current-head copied-data replay, and independent maintainer review are complete. No VPS file, production Journal, timer, service, release pointer, policy, authority, order, leverage, or capital state was changed in this audit.


### Follow-up proof — reuse the existing sealed JSONL segment layer (supersedes custom chunk proposal)

A read-only code inspection found a simpler existing mechanism than a new time-bucket archive:

- `forward/sealed_jsonl_segments_v1.py` already exposes `seal_if_over(path, max_hot_bytes=...)`. It seals a closed append-only JSONL prefix into a hash-verified Zstandard segment and leaves a bounded hot tail. The reader already merges verified segments and the hot tail.
- `forward/global_market_data_gateio_v1.py` appends normal new candles under the shared writer lock. It does not currently invoke `seal_if_over`. If historical backfill is attempted after a segment manifest exists, it deliberately fails closed with `SEGMENTED_HISTORY_BACKFILL_REQUIRES_SEGMENT_AWARE_COMPACTION` rather than flattening or silently rewriting segmented history.
- Isolated temporary proof against immutable active release `a86d7a872296904c4ba66a73bcc86da5a2134be6`: all four timeframe readers (1m/15m/1h/4h) accepted segmented histories; sealing, appending, re-sealing, logical SHA-256 reconstruction, and 221-row reader validation passed. A separate collector-level temporary proof confirmed append-after-seal succeeds and historical backfill is rejected with the expected fail-closed error. Only temporary directories were written; no production path was touched.

This means the next implementation should first test and extend the existing segment layer, not create a second bucket/chunk format:

1. Add a controlled `seal_if_over` call after the collector releases its existing writer lock (never recursively acquire the same lock). Use a per-feed hot-tail threshold selected by measured storage/replay tests; no threshold is approved yet.
2. Verify exact byte reconstruction and #605 capture/replay for all four feeds, plus restart, segment-manifest tampering, missing/corrupt compressed segments, and threshold-boundary behavior.
3. Explicitly decide how historical backfills are handled once a feed is segmented. Keep the current fail-closed behavior until a separately tested segment-aware compaction/rebuild exists; do not flatten the logical history or silently lose data.
4. Recalculate source-artifact growth from actual segment/hot-tail sizes and manifest versions. Reference-aware retention/GC remains required; no artifact may be deleted while any Journal or replay event references it.

**Correction:** the earlier proposed stable time-bucket chunker is a fallback only if the existing sealed-segment path cannot meet the measured storage bound. Do not build a parallel archive before proving that the existing segment writer is insufficient. This isolated proof is not collector integration, not a 24-hour soak, and not production acceptance.

Exact PR #605 head `7a3554f1d868f5fbec789cc644d522727978105e` subsequently completed **3/3 exact-head Actions workflows successfully**. Both #604 and #605 remain Draft/HOLD pending independent review and the new storage/backfill gates.


## 2026-12-14 — Collector sealing integration and source-read consistency

### Implementation now exists on PR #605 (not deployed)

- Extended the existing #605 dependency branch; did not create a parallel branch, archive format, or PR.
- Gate.io collector now calls existing `seal_if_over` **after releasing** the append lock. Default hot-tail limits: 64 KiB for 1m and 16 KiB for 15m/1h/4h. Optional override: positive integer `HES_GLOBAL_CANDLES_SEGMENT_MAX_HOT_BYTES`. These are conservative initial engineering bounds, not production-tuned thresholds.
- Mother raw-source capture now obtains the same shared read lock before reading either an unsegmented source or a segment manifest. This closes the concurrent-append snapshot race for the unsegmented case. Unsafe path/parent errors preserve the existing fail-closed `RAW_SOURCE_FILE_MISSING_OR_UNSAFE` contract.
- Historical backfill after segmentation remains fail-closed with `SEGMENTED_HISTORY_BACKFILL_REQUIRES_SEGMENT_AWARE_COMPACTION`. No history flattening or silent rewrite was introduced.

### Exact-head evidence

- Code/test head: `9e9720d909ecfce2fcc91a4991bf311be0c830df`.
- Exact-head GitHub Actions: **3/3 successful**.
- Full repository regression: **1,943 passed + 84 subtests**, zero failures. Dashboard-native and browser-render workflows also passed.
- New tests cover sealing only after writer-lock release, exact logical SHA-256 across multiple segment generations, exact Mother capture and resolver reconstruction from the automatically sealed source, below-threshold behavior, fail-closed historical backfill, and shared-lock capture of unsegmented sources.

### Still open — do not claim production acceptance

- No collector deployment, live feed segmentation, 24-hour soak, current-head full copied-data Mother replay, reference-aware artifact GC, or independent maintainer approval has occurred.
- The 5.96 GB/month whole-file baseline was an estimate. Actual post-segmentation artifact growth must be measured using all four persisted source formats, the real 15-minute Mother cadence, manifest versions and News artifacts.
- The hot-tail defaults are initial limits only. Change them only with measured disk-growth, replay-latency, CPU and recovery evidence.
- #604 and #605 remain OPEN / Draft / HOLD / unmerged. Keep the zero-qualified-paper-trade P0 priority intact; this raw-source work does not supersede it or authorize strategy/threshold changes.
- No production VPS file, Journal, timer, service, release pointer, risk/policy, authority, order, leverage or capital state changed.


### Final exact-head hardening — 2026-12-14

- Latest code/test head before this documentation-only update: `f240626ec6a0881cfdad5c29ed79eff908b6a83e`.
- Exact-head GitHub Actions: **3/3 successful**. Full repository regression: **1,945 passed + 84 subtests**, zero failures; dashboard-native and browser-render workflows passed.
- Additional fail-closed review found and fixed an ambiguity: an existing `.segments/` directory with a missing `manifest.json` must not be treated as an ordinary unsegmented file. Capture now rejects this state as `RAW_SOURCE_SEGMENT_MANIFEST_MISSING`; a regression test covers it.
- The shared-lock capture change also preserves the existing unsafe-path error contract for symlinked parents and avoids creating parent/lock paths when a source file is missing.
- With the initial hot-tail limits and a 15-minute Mother snapshot cadence, a cadence-based estimate for raw hot-tail artifact bytes alone is approximately **8.36 MB/day / 239 MiB per 30 days**: 1m 64 KiB × 96 snapshots/day; 15m 16 KiB × 96/day; 1h 16 KiB × 24/day; 4h 16 KiB × 6/day. This is not a measured total-store bound. It excludes manifest versions, compressed segments, News, metadata and other artifacts. The manifest versions can grow over time and still require reference-aware retention/GC.
- No production collector deployment, live feed segmentation, 24-hour soak, current-head full copied-data Mother replay, reference-aware GC, or independent maintainer approval. #604/#605 remain OPEN / Draft / HOLD / unmerged.
- No production VPS, Journal, timer, service, release pointer, risk/policy, authority, order, leverage or capital state changed.
