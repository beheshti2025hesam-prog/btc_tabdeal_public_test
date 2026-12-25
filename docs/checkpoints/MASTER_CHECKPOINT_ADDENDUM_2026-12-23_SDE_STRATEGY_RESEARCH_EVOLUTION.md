# Master Checkpoint Addendum — SDE Strategy Research & Evolution
**Recorded:** 2026-12-23  
**PR:** #750 — Draft/Open/Unmerged  
**Verified code/test head:** `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6` (SDE dataset identity + Range/Wave02 Blackbox bridge + persisted audit escalation test)  
**Base:** shared historical replay PR #739 (Draft/Open/Unmerged)  
**Authority:** isolated research implementation only; no merge, deploy, promotion, Paper/Live activation or orders.

## User requirement
SDE needs a bidirectional, recurring strategy-research lifecycle:
- automatically discover strategy ideas from trusted external sources and internal market/Blackbox findings;
- accept manually supplied strategies/hypotheses through the same contract;
- preregister and version each hypothesis before evaluation;
- replay against authorized historical data;
- preserve the complete event funnel and reasons, including NO_TRADE and rejected cases;
- create controlled, immutable variants and compare them without overfitting;
- route only provenance-bound research evidence to Blackbox;
- accept Blackbox hypotheses back into the same SDE historical-testing path.

Win Rate is an important target metric, but never a standalone optimizer objective. Net expectancy after verified costs, PF, drawdown/tail risk, sample size, uncertainty, regime stability, chronological independence and multiple-testing correction remain mandatory.

## Implemented in PR #750
- Unified intake sources: MANUAL, AUTO_EXTERNAL, AUTO_MARKET, BLACKBOX_FEEDBACK.
- Immutable content-addressed hypothesis and preregistration records with source hashes, parent lineage and multiple-testing family.
- Internal discovery batch intake; whole batch validates before any queue append.
- Bounded Cartesian parameter-variant generation with an upper bound checked before materializing combinations.
- Process-locked, fsync'd, append-only, idempotent hash-chain queue storing the complete frozen hypothesis payload.
- Bridge to the canonical shared replay hypothesis schema; SDE Wave02 IDs are checked against the frozen registry.
- Queue dispatcher calls the existing canonical historical replay runner using caller-supplied authorized rows, manifest, splits and adapters. Completed runs are skipped; interrupted runs can resume via immutable replay outputs.
- Conservative evidence comparison gates; a high win rate with negative expectancy cannot become eligible.
- Hash-bound Blackbox research packet, classified FAMILY_RESEARCH / RESEARCH_REFERENCE_ONLY.
- Documentation: `docs/research/SDE_STRATEGY_RESEARCH_EVOLUTION_ENGINE_V1_2026-12-23.md`.

## Verification
- Focused tests: 15 passed.
- Full isolated PR worktree regression: 2,309 passed, 1 skipped, 113 subtests passed.
- GitHub Actions on code head `862d8ebca013972cebf682e2b059a2f8db267a33`: Full Repository Regression, Dashboard Single Path and Browser Render Smoke all succeeded.
- Latest PR head includes a subsequent documentation-only commit.

## Explicitly unresolved — do not claim complete automation
1. Trusted external source registry and scheduled external discovery/fetch/normalization are not implemented.
2. Runtime scheduler/worker and production dataset loader are not implemented or installed.
3. Strategy-specific parameter schemas/adapter consumption are not yet wired; generated variants are immutable research hypotheses, not proof of actual strategy optimization until their adapter consumes the mutated parameters.
4. A verified, explicit and idempotent SDE shared-Replay → canonical Blackbox `FAMILY_RESEARCH` writer primitive now supports both Wave02 (4h) and Range (15m/1h/4h), with dataset/run identity binding, split/time boundary checks, provenance and authority audits. It is not yet invoked by a recurring worker; automatic scheduling/recovery remains unimplemented.
5. The research comparison gate is not a substitute for the existing Blackbox tournament and independent validation process.

## Data and authority boundaries
- 2021–2023: development.
- 2024: already used as exploratory; not independent OOS.
- 2025 Wave02: sealed/unread/unauthorized; do not read.
- No Mother, Confirmation or Risk Gate policy mutation.
- No automatic acceptance/promotion, training authority, Paper/Live activation, deployment or order execution.

## Next priority sequence
1. Define and validate a trusted external source allowlist, source provenance and deduplication contract.
2. Add strategy-family-specific tunable parameter schemas and prove each adapter consumes them.
3. Connect the canonical Blackbox research packet to the Blackbox research-only intake/writer with hash and idempotency checks.
4. Build a resumable worker that loads only authorized dataset manifests, dispatches the queue, records every terminal result and survives restart.
5. Add a recurring schedule only after operational review; keep it research-only and isolated from production authority.
6. Run independent integration/regression and inspect real SDE/Range/Indicator candidate funnels before considering any promotion.


## Disk budget and retention safety (added 2026-12-23)

The SDE implementation now has fail-closed storage limits:
- Append-only queue: 64 MiB, 100,000 events, 256 KiB/event.
- Queue write reserve: stop below 512 MiB free disk.
- Replay dispatch reserve: stop below 2 GiB free disk.
- SDE replay output root: 1 GiB cap; complete the current immutable run, then stop before starting another run.
- Each replay is limited to 250,000 emitted events; an over-limit hypothesis is blocked before its canonical event ledger is persisted.
- No automatic deletion, truncation or compaction of queue/replay evidence. Any archive/retention action requires separate review and explicit approval.
- SDE must not persist duplicate raw market datasets, downloaded archives, per-run environments or copied strategy source.

VPS baseline at the 2026-12-23 inspection: 79 GiB filesystem, 62 GiB used, 13 GiB available (83% used). SDE research worktree measured approximately 2.4 MiB; no file larger than 20 MiB was found inside it. Overall VPS usage remains a host-wide concern and must be monitored independently of SDE.


## Master checkpoint — permanent storage governance and dashboard follow-through

**Status:** storage safeguards documented as a permanent HES rule; SDE queue/replay enforcement and regression tests are present in PR #750. The latest exact-head CI after the final test refinement still needs confirmation. PR #750 remains Draft/Open/Unmerged; no deployment, release-pointer change, order activation, Paper/Live authority or production scheduler activation.

**Fixed SDE limits:** queue 64 MiB / 100,000 events / 256 KiB per event; queue write reserve 512 MiB free; replay-start reserve 2 GiB free; replay-output root 1 GiB; 250,000 emitted events per run. All limits fail closed. No automatic delete/truncate/compact of immutable evidence.

**Dashboard acceptance requirements (not yet a claim of UI implementation):** show host filesystem total/free/used and utilization; SDE queue bytes and event count; replay output bytes and run count; growth rate/trend; quota thresholds; latest quota-stop reason and timestamp. Distinguish total VPS pressure from SDE-owned bytes. Show warning/critical states and explain that research is paused by a storage guard. Do not offer destructive cleanup from the dashboard without explicit approval and a verified archive/recovery workflow.

**Retention/cleanup contract:** no automatic expiry or deletion. Any future archival must be an explicit, auditable operation with SHA-256 verification, a manifest, recovery verification and operator approval. Prefer avoiding duplicate raw datasets, downloaded archives, per-run environments, copied source and redundant result payloads at creation time.

**Next roadmap actions:** (1) obtain exact-head CI after the latest SDE test refinement; (2) implement dashboard storage telemetry and alerts; (3) add low-disk, threshold-boundary and quota-exhaustion integration tests; (4) continue adapter parameter consumption and Blackbox writer integration; (5) only after operational review, build a resumable research worker. Never enable recurring execution merely because storage guards exist.


## SDE → Blackbox replay writer follow-up (2026-12-23)
- Added `preview_sde_replay_experiences`: verifies canonical replay report SHA-256, full event hash chain, report/ledger count and run identity, SDE adapter identity, and 2021–2024 event timestamps before producing compact memory references.
- Added `append_sde_replay_experiences`: explicit research-only opt-in, safe path/symlink/source-overwrite guards, canonical Blackbox locked/fsync/idempotent append.
- Every imported event is `FAMILY_RESEARCH`; training/research eligibility stays zero, provenance and costs remain unverified, net R remains null, and no authority flags are raised.
- Added dedicated tests for preview mapping, explicit append/idempotency, ledger tampering and 2025 timestamp rejection.
- This closes the missing writer primitive, not the recurring worker. Exact-head CI is pending for this follow-up.


## Exact-head verification and adapter parameter contract — 2026-12-23

**Verified code/test head:** `9f382a5307c3bf18abd3ef3d7a8fce8b62d3bc56` on PR #750. The following GitHub Actions runs completed successfully against this exact PR revision:
- Universal Indicator Engine V1, manual dispatch run #369 (`51405074326`): formula parity/full repository regression, Python compile, DOM/localization/fail-closed smoke, desktop/Persian RTL/mobile browser acceptance, JavaScript syntax and artifact upload all succeeded.
- Universal Indicator Engine V1, pull-request run #368 (`51400702074`): all steps succeeded.
- Gate.io Dashboard Full Repository Regression run #3328 (`51400702087`): exact-candidate full repository pytest job succeeded.
- Native OHLCV Dashboard Single Path run #3581 (`51400702162`): exact-source dashboard/API/frontend acceptance succeeded.
- Native OHLCV Browser Render Smoke run #3713 (`51400702236`): exact-source desktop/mobile, 15m/1m rendering and Mother locale checks succeeded.

This closes the exact-head CI gate for the current SDE parameter-consumption slice. It is software/contract verification, not evidence of profitable trading or strategy promotion.

### Adapter parameter-consumption truth table

- `sde_wave02_v2`: no optimizer tunables are currently exposed. Its hypothesis identifier is checked against the frozen Wave02 registry; arbitrary definition keys are rejected rather than being presented as effective variants.
- `blackbox_range_v2`: accepted axes are limited to adapter-consumed fields: `regime`, `feature`, `bucket`, `operator`, `value`, and `evaluation_stride_bars`. Schema validation rejects invalid regimes, features, buckets, operators, and stride types/ranges. Behavioral tests prove each of the five motif axes (`regime`, `feature`, `bucket`, `operator`, `value`) can alter predicate matching against fixed data. Bucket-only legacy motifs retain their prior behavior; when a threshold predicate is also present, bucket narrows the domain and does not shadow operator/value evaluation.
- `blackbox_indicator_v1`: excluded from SDE replay intake until a real independent replay adapter exists. This does not delete or disable the separate Universal Indicator Engine; it prevents falsely claiming that SDE variants are tested by an adapter that is not present.

## Next implementation stage: trusted external source discovery

The next stage is design and isolated implementation of a bounded, provenance-first source registry and discovery intake. It must not enable an unattended scheduler or external execution. Requirements: explicit source/domain allowlist; source identity and trust tier; licensing/attribution and permitted-fetch policy; freshness and bounded request cadence; canonical URL and content-hash deduplication; immutable compact provenance; extraction/version lineage; untrusted-content isolation; bounded payload/storage; no arbitrary code execution; no copying large source archives; and fail-closed rejection of unknown domains, missing provenance, disallowed licenses, stale material and oversized payloads. External material may generate hypotheses only; all candidates must pass the existing frozen intake/preregistration/replay path. No Mother, Confirmation, Risk Gate, dataset authority, promotion or trading authority changes.


## Roadmap status update — exact-head CI closed (2026-12-23)

The manual Universal Indicator Engine V1 run #369 and the PR-triggered run #368 both passed on exact head `9f382a5307c3bf18abd3ef3d7a8fce8b62d3bc56`. The Full Repository Regression, Dashboard Single Path and Browser Render Smoke runs also passed on that exact head. The current schema/adapter-consumption slice is therefore CI-verified. The next priority is trusted external source registry/discovery design and bounded intake; see `docs/research/SDE_TRUSTED_EXTERNAL_SOURCE_DISCOVERY_CHARTER_V1_2026-12-23.md`. This does not authorize recurring scheduling, merge, deployment, dataset expansion, strategy promotion or trading.

### Corrected adapter status

The current adapter contract is now explicit: SDE Wave02 has no optimizer tunables; Range variants are restricted to actual consumed fields and behaviorally tested; Indicator is excluded from SDE replay intake until an independent replay adapter exists. This replaces any older blanket statement that parameter schemas are entirely unwired. The SDE → Blackbox writer primitive exists but is not called by a recurring worker.


## Trusted external source intake — first bounded implementation slice (2026-12-23)

Implemented on the current research branch, pending exact-head CI:
- Added `research/sde_trusted_source_registry_v1.py` with pure validation only; it performs no network access or source retrieval.
- Requires an explicit caller-supplied enabled source registry record, exact host/path scope, approval reference, trust tier, retrieval method, approved license class, attribution, freshness policy and bounded response cap. No production source records/domains have been pre-approved or embedded.
- Enforces HTTPS, rejects credentials, IP/private/local hosts, out-of-scope redirects and paths, encoded traversal/separators, sensitive or duplicate query keys, unsupported content types, oversized/mismatched bodies, stale timestamps and missing extractor identity.
- Binds raw-content, normalized-text, registry and canonical-URL SHA-256 values into compact immutable provenance. Full source bodies are not copied into the SDE queue.
- Added `ingest_external_discovery_batch`: validates and freezes the whole batch before the first append; exact hypothesis enqueue remains idempotent and uses the existing append-only hash-chain queue.
- Closed the legacy bypass: generic internal discovery ingestion rejects `AUTO_EXTERNAL`; `freeze_intake` accepts external records only when called through the private validator token path and the provenance hashes match. Non-external hypotheses omit the optional provenance field to preserve their prior content hashes.
- Added adversarial tests for URL scope, private hosts, token leakage, encoded traversal, stale/unlicensed sources, forged provenance, batch atomicity and provenance persistence.

**Not implemented / not authorized:** no actual approved external domains, no HTTP client/fetcher, no web crawler, no scheduled worker, no automatic source retrieval, no recurring schedule. The fixture domain `research.example` exists only inside tests. Current code head `7ea98d0e0ac1c84eb6e043db3be98543ccec8336` has not yet passed CI; the earlier exact-head CI pass at `9f382a5...` does not validate these newer changes. Re-run the Universal Indicator Engine V1 workflow and full regression on this new head before treating this slice as accepted.


## Exact-head CI closure for trusted external-source validation — 2026-12-23

**Verified code/test head:** `a6388d0469ba08f3ac910fd0bfd405a2b0d31c41`. The syntax error observed on the preceding candidate was corrected in the URL canonicalizer before this revision. The following four exact-PR-revision GitHub Actions workflows all completed successfully:
- Universal Indicator Engine V1 run #386 (`51408674542`): focused Indicator tests **27 passed**; full repository suite **2,346 passed, 1 skipped, 113 subtests passed**; Python compile; DOM/localization/fail-closed; desktop/Persian RTL/mobile browser acceptance; JavaScript syntax; artifact upload — all successful.
- Gate.io Dashboard Full Repository Regression run #3348 (`51408674728`): **2,346 passed, 1 skipped, 113 subtests passed**.
- Native OHLCV Browser Render Smoke run #3733 (`51408674582`): successful.
- Native OHLCV Dashboard Single Path run #3601 (`51408674755`): successful.

This verifies the new provenance-gated external-source intake code and its tests on this exact code/test revision. It does not authorize or imply that any real external source is approved, that network retrieval exists, or that a recurring worker is active. The only domain in fixtures is `research.example`; the production source registry remains empty/unapproved. No merge/deploy, scheduler, dataset expansion, Mother/Risk changes, promotion, Paper/Live activation or orders.


## License-specific source hardening and candidate-source review — 2026-12-23

A second review tightened the external-source contract so that generic `OPEN_ACCESS` or free-to-read status can never be treated as permission to reuse content. The validator now requires a per-item license status and an HTTPS license-evidence URL inside the allowlisted source host/path scope. Accepted classes are limited to `CC0`, `PUBLIC_DOMAIN`, `CC_BY_4_0`, and `PERMISSION_GRANTED` with recorded evidence. Unknown licenses, generic OA, NC/ND, and unapproved publisher-specific terms fail closed. Exact code/test head `c4a67b27741f3d9996569354aed9c25801e7b7c1` passed Universal Indicator Engine V1, Full Repository Regression, Dashboard Single Path and Browser Render Smoke: 27 focused tests; full suite 2,348 passed, 1 skipped, 113 subtests passed.

External candidate review: `docs/research/SDE_EXTERNAL_RESEARCH_SOURCE_CANDIDATE_REVIEW_2026-12-23.md`. OpenAlex is recommended first for CC0 bibliographic metadata only; Crossref second for metadata/DOI enrichment only; abstracts and full text remain excluded unless the exact item has explicit reusable license evidence. arXiv is deferred pending commercial terms and per-item license review. No real source is enabled or allowlisted yet; `research.example` remains test-fixture-only. No network fetcher, full-text download, crawler or scheduler is active.


## User-approved OpenAlex + Crossref metadata-only allowlist — 2026-12-23

User explicitly authorized enabling OpenAlex and Crossref for bibliographic metadata only. Added `research/sde_external_metadata_sources_v1.py` and tests. The code-level allowlist contains exactly `api.openalex.org/works` and `api.crossref.org/works`, both HTTPS-only, 1 request/second, concurrency 1, max 25 records/batch and 256 KiB response. URL host/path/query scope is checked; credentials, fragments, duplicate query keys and unapproved query parameters are rejected. Normalization recursively rejects abstracts, abstract inverted indexes, snippets, descriptions, PDFs/PDF URLs, raw content and full text. It stores compact CC0 bibliographic metadata only, with response and metadata SHA-256, retrieval time, license/terms references; `metadata_only=true`, `full_text_ingested=false`. Core AUTO_EXTERNAL intake admits this separate metadata provenance schema only with CC0 + explicit metadata-only/no-full-text flags and matching hashes. Resulting hypotheses retain research-only/no-training/no-performance/no-execution/no-risk-bypass authority flags.

This authorizes and enables the source registry entries, **not an active network fetcher**: no HTTP calls have been made by HES and no scheduler/worker exists yet. The caller must provide a bounded response plus byte count/hash and retrieval timestamp. A separately gated fetcher/worker is still required. arXiv remains deferred. 2025 stays sealed; Mother/Confirmation/Risk Gate untouched; no merge/deploy/orders/Paper/Live.

Implementation details: `docs/research/SDE_EXTERNAL_METADATA_CONNECTOR_V1_2026-12-23.md`. CI for exact head is running; acceptance is pending green checks.


## SDE metadata integrity review — 2026-12-23 (latest follow-up)

Latest previously verified CI head `8f70f9fb23622b6352bfefd9a85265fd2ea891bc`: all four workflows passed; full suite `2363 passed, 1 skipped, 113 subtests passed`; Universal Indicator focused tests `27 passed`. This green result predates the following follow-up commits and must not be attributed to them.

Follow-up hardening on the same isolated PR branch: canonical DOI normalization/validation; explicit normalized metadata/source/license/hash revalidation at freeze boundary; response byte-count and SHA-256 verification against exact bounded response bytes; OpenAlex select projection narrowed to omit primary_location (avoids incidental PDF/landing-page metadata); official OpenAlex CC0 evidence URI corrected. Added tests for DOI normalization, tampered metadata/license/source, response hash mismatch and byte-size mismatch. Full regression workflow now supports `workflow_dispatch` for exact branch verification.

**Current acceptance status:** code review improvements committed, exact latest HEAD CI not yet run. Do not mark the new tests green based on prior HEAD. Next action: run `.github/workflows/gateio-dashboard-full-suite.yml` manually with branch `research/sde-strategy-research-evolution-v1-20261223`; fix only failures from that run, then record the exact tested SHA. No external API retrieval, recurring worker, scheduler or production activation has occurred. OpenAlex/Crossref remain code-allowlisted metadata-only, but automated retrieval is still absent. 2025 sealed; Mother/Confirmation/Risk Gate untouched; no merge/deploy/orders/Paper/Live.


The exact current branch HEAD is always the PR #750 head SHA; select the latest PR branch in the manual full-suite workflow rather than reusing an older CI SHA.

## SDE OpenAlex/Crossref retrieval slice — implementation checkpoint (2026-12-23)

Added `research/sde_external_metadata_ingestion_v1.py` and focused mocked
transport tests `tests/research/test_sde_external_metadata_ingestion_v1.py`.
The adapter uses the existing provider URL validator, metadata normalizer,
hypothesis freezer and HashChainQueue. Redirects are rejected, body reads are
bounded, provider envelopes are checked, 429/5xx fail closed without retries,
and source identity + exact metadata/response hashes are deduplicated atomically
inside the existing queue lock. No parallel Journal, Registry, resume system or
Blackbox bridge was created.

The adapter has not been run against live providers; no external HTTP request,
scheduled worker, VPS deployment, merge, Paper/Live activation or order occurred.
Focused tests and full regression still require execution against the exact
latest PR HEAD. Do not mark this slice accepted until CI evidence exists.


## Live OpenAlex/Crossref ingestion smoke — 2026-12-23

**Code under test:** exact source files fetched from commit `c043fd2635de4a21b7c74b67aef97e2689cca9fb` (the last fully green CI head before the new recovery-test commit).

A one-shot, read-only provider connectivity check from the HES VPS returned HTTP 200 from both allowlisted endpoints using one record per provider and the exact metadata-only projections:
- OpenAlex: 4,627 response bytes; SHA-256 `a8982f1155be77afc7130c1f4c8abaadcf32e8809918d5839718e03e06e18bac`.
- Crossref: 578 response bytes; SHA-256 `4eb64960af62f41e5111e4c12f029aeb2d51dbb47b62888801ea38c7f66c5271`.

Then the exact PR-head ingestion adapter was executed on the VPS against both live providers. Each response was normalized, frozen, and appended to a temporary isolated `HashChainQueue`. The resulting two Journal events retained provider identity, CC0 license evidence, metadata hash, exact response hash, `metadata_only=true`, and `full_text_ingested=false`. All decision, Mother, Risk Gate bypass, training, performance, paper, execution and order authority flags remained false. Re-ingesting the same captured provider response returned the original event SHA and added no duplicate event for either provider.

**Persistence boundary:** this was an isolated temporary Journal used only for the smoke test and was deleted at test completion. No persistent HES Journal, production data, VPS service, scheduler or deployed code was changed. This proves live provider connectivity and the adapter-to-queue provenance contract, but does not mean a persistent production SDE ingestion run has occurred.

## Resume recovery fault-injection follow-up — 2026-12-23

Added a test that simulates a process crash after the canonical replay report and event ledger have been written, but before the SDE queue receives `REPLAY_COMPLETED`. On restart, the shared replay runner must verify/reuse the immutable output, append the completion event, and avoid invoking the strategy adapter a second time. A subsequent run must skip the completed hypothesis. Commit: `e7a33da7403bd4d4be814ae5dd1a5db852b9b189`.

**Verification:** exact-head CI for this new recovery test is pending. The prior green CI applies to `c043fd2635de4a21b7c74b67aef97e2689cca9fb`, not the new test commit.



## Exact-head VPS regression closure — 2026-12-23

**Verified code/test head:** `2ba6151445dec7e7d02e37af9a166a0a22a1d453` (includes the crash-recovery fault-injection test and live-provider evidence docs).

Executed from a fresh, temporary clone of the exact PR branch on the HES VPS using the same full-suite command as the repository workflow:
- Focused SDE cycle + external metadata ingestion tests: **36 passed**.
- Full repository regression: **2,378 passed, 1 skipped, 113 subtests passed** in 50.01 seconds.
- Clone and test outputs were isolated under a temporary directory and removed at completion; the production HES worktree and services were not changed.

This closes the exact-code-head test gate for the current metadata ingestion, Journal deduplication and replay-resume slice. It is an independently executed VPS regression, not a GitHub Actions run. PR #750 remains Draft/Open/Unmerged. No persistent SDE Journal append, merge, deployment, scheduler, Paper/Live activation or orders occurred.


## Continuation checkpoint — shared replay and Range → Blackbox v2 (2026-12-23)

- Canonical historical replay reports now include `dataset_identity` (venue, market, symbol, timeframe, timeframe_seconds) inside run material. Dataset identity therefore changes immutable `run_id` and report hash; existing immutable reports are not rewritten.
- Shared Blackbox bridge now supports only `sde_wave02_v2` and `blackbox_range_v2`. Wave02 remains 4h-only; Range supports 15m/1h/4h.
- Bridge validates run-ID/dataset binding, report and ledger hashes, adapter allowlist, venue/market/symbol/timeframe consistency, DEVELOPMENT/EXPLORATORY splits within 2021–2024, event membership/time bounds, and all research-only authority flags.
- Blackbox rows preserve original event type, split role/ID, adapter/dataset/run/hypothesis identity and provenance hashes. NO_TRADE/REJECTED/DATA_EXCLUDED map to NO_TRADE. Persisted-memory audit rejects missing/raised authority or eligibility fields.
- Existing Blackbox append-only memory and explicit idempotent writer are reused. No parallel Journal, automatic append, or production memory write was performed.
- Exact code/test HEAD: `c8d68ad9242249c926075d7f963c9e8e418b42c3`.
- Focused replay + bridge tests: 29 passed. Full repository regression: 2,389 passed, 1 skipped, 113 subtests passed (49.02s) on a temporary VPS source snapshot.
- PR #750 remains Draft/Open/Unmerged. No merge/deploy, worker/scheduler activation, Mother/Confirmation/Risk Gate mutation, training/performance authority, Paper/Live activation or orders. 2025 data remains sealed and unread.

### OpenAlex/Crossref evidence clarification
A manual, bounded VPS test performed one metadata-only live GET per approved provider through the adapter, froze both responses into a temporary queue, verified provenance/hash/idempotency, then deleted the temporary artifacts. This establishes provider reachability only. It did not activate an HES runtime fetcher, persistent production Journal ingestion, crawler, worker or scheduler. Full-text/abstract/PDF ingestion remains disabled.


## Latest exact-head verification — 2026-12-23

- Code/test HEAD: `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.
- Focused replay + Blackbox tests on VPS: 30 passed.
- GitHub Actions Full Repository Regression #3411: 2,390 passed, 1 skipped, 113 subtests passed.
- Dashboard Single Path #3664, Browser Render Smoke #3796 and Universal Indicator Engine #444 succeeded.
- Prior independent VPS full regression on immediately previous code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`: 2,389 passed, 1 skipped, 113 subtests passed.
- Latest exact-head full-suite VPS snapshot was not completed because the temporary GitHub archive download stalled before pytest; exact-head GitHub full suite and exact-head VPS focused tests are green.
- Subsequent branch commits are documentation/PR metadata only; no code/test changes after `c2d2bb0`.


## Replay gate reconciliation continuation — 2026-12-24

**Current PR #750 HEAD:** `200e6a845c65f67549a21eed64d999d3e91e0b9f` (Draft/Open/Unmerged). The latest code/test head is `944d5c5b63d6d77efbc3ffb5188bb15c2dd0b0a6`; the only commit after that code head is documentation-only.

Added the isolated pure reconciler `research/sde_replay_gate_reconciler_v1.py` and focused tests `tests/research/test_sde_replay_gate_reconciler_v1.py`. It validates strict source-event envelopes, manifest/adapter/occurrence binding, evidence hashes, controller-bound branch witnesses, branch-proven `NOT_EVALUATED`, and `MANY` loop START/END boundaries with exact iteration counts/indexes. It returns Journal-shaped rows in memory only; it performs no file I/O and does not append or mutate a Journal.

**Exact code/test head CI:** all four PR workflows passed on `944d5c5b63d6d77efbc3ffb5188bb15c2dd0b0a6`:
- Full repository regression: **2,439 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: passed.
- Native OHLCV Dashboard Single Path: **136 passed, 19 subtests passed**.
- Native OHLCV Browser Render Smoke: passed.

Source review identified important branch-controller constraints, now frozen in `docs/research/SDE_REPLAY_GATE_RECONCILIATION_CONTRACT_V1_2026-12-24.md`:
- Range's existing `UNAMBIGUOUS_SWEEP_RECLAIM` predicate proves XOR, not which side; LONG and SHORT need distinct source direction-selector evidence.
- Wave02 Range and Transition classifier branches require multiple prior classifier failures; a single binary controller is insufficient. Ordered multi-controller evidence must be supported before instrumentation.
- Wave02 candidate direction must be proven from its source selector.
- Loop boundaries and indexes must be emitted by the source, not hard-coded by the reconciler.

**Still incomplete / blocked:** production Range/Wave02 branch and loop instrumentation; frozen controller/loop/applicability manifest metadata; multi-controller branch expression support; Journal v2 `ONE`/`MANY` cardinality and proof-reference integration; real adapter end-to-end fixtures; exhaustive hostile branch matrix; independent review.

The isolated reconciler tests use a strict contract fixture and do not establish that current Range/Wave02 source emits the required events. Shared Writer remains blocked. Scorecard and Semantic Admission remain OFF. PR stays Draft/Open/Unmerged. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes occurred.


## Ordered multi-controller reconciliation continuation — 2026-12-24

**Current PR #750 HEAD:** `7a5f5a1072059ca27aab32d2f59873d8161a0359` (Draft/Open/Unmerged). Latest code/test head: `d9f7b9a5a07fe984dae8b698eaac109c8cb726f3`; the only commit after it is documentation-only.

The isolated pure reconciler now supports both:
- single-controller branch witnesses; and
- frozen ordered `ALL` multi-controller branch expressions, where each controller identity/result is checked against its own source predicate and the exact declared order. Source flow-order regression, controller-order reversal, mapping conflicts, and identity/schema tampering fail closed.

Added positive and hostile tests for the Wave02-style Bull+Bear failed → Range branch. The source branch witness must preserve both controller references/results; it cannot be inferred from the final regime label.

**Exact code/test head CI:** all four PR workflows passed on `d9f7b9a5a07fe984dae8b698eaac109c8cb726f3`:
- Full repository regression: **2,442 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: passed (27 focused tests; full regression/browser acceptance passed).
- Native OHLCV Dashboard Single Path: **136 passed, 19 subtests passed**.
- Native OHLCV Browser Render Smoke: passed.

**Still incomplete / blocked:** production Range/Wave02 source instrumentation; production manifest controller/loop/applicability metadata; Journal v2 `ONE`/`MANY` cardinality and proof-reference integration; source-to-Journal real adapter fixtures; exhaustive branch matrix; independent review. The strict fixtures prove the reconciler contract only, not current adapter emission. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF.

PR remains Draft/Open/Unmerged. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes occurred.


## Exact-source reconciliation wiring audit — 2026-12-24

**Code/test head inspected:** `1b8c1cecb113481a68d4d492f1e1ba030c5b1222`. The current PR branch's four required GitHub Actions workflows were all completed successfully on this exact head: Full Repository Regression, Universal Indicator Engine V1, Native OHLCV Dashboard Single Path, and Native OHLCV Browser Render Smoke. The audit below is source inspection only; it did not execute a replay or read any historical dataset.

A source-to-reconciler wiring review found the next real integration blocker:

- **Range:** the existing adapter already threads its optional predicate sink into the Range engine and diagnostic. However, the current rows are legacy predicate traces; actual branch decisions, exact loop boundaries/indexes, applicability events, and the reconciler's occurrence/event identity envelope are not emitted. The XOR sweep/reclaim predicate still cannot prove LONG versus SHORT.
- **Wave02:** the evaluator defines optional trace sinks for its signal and candidate functions, but the actual `main()` call sites do not pass a sink. The existing trace helper emits legacy predicate rows only; it does not prove the ordered Bull → Bear → Range cascade, source direction selection, or exact loop boundaries.
- **Journal v2:** its validator still has no reconciler-backed `ONE`/`MANY` coverage or proof-reference validation.

Updated contract document: `docs/research/SDE_REPLAY_GATE_RECONCILIATION_CONTRACT_V1_2026-12-24.md`, section 6.2. The decision is to instrument actual source branch points and loop boundaries in optional trace mode, connect Wave02's sink through the real evaluator call graph, and verify trace-on/off parity before freezing production manifest metadata. Do not fabricate branch or loop events from old traces, regime labels, candidate outputs, or fixed loop assumptions.

No duplicate trace collector was added. No strategy decision, return value, Journal, Mother, Confirmation, Risk Gate, or runtime behavior was changed. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged. No merge, deployment, worker/scheduler activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes occurred.

The contract-document-only follow-up commit is `2d9541a608adfe298f328bf1303b6440da30d478`; it does not change the verified code/test head.


## Wave02 evaluator predicate-trace path connection — 2026-12-24

Added a minimal, opt-in connection from the actual Wave02 evaluator `main()` call path to its existing predicate trace hooks:

- Added `evaluate_hypothesis_signal` and `evaluate_hypothesis_candidate` dispatch helpers; `main()` now uses them and passes one shared per-occurrence sink through signal and candidate evaluation.
- Added CLI opt-in `--predicate-trace`. Default remains off (`trace_out=None`), so ordinary evaluator behavior and report size are unchanged. When enabled, predicate rows are attached to the corresponding decision event and the report header records trace-enabled/schema metadata.
- Added focused tests proving helper dispatch and trace-on/trace-off return parity for Range and compression early exits plus candidate construction. This does not run the evaluator or access the historical dataset.

**Test evidence:** commit `2466cd6bfee8a079e65465a76bfb83e56871500c` passed all four PR workflows, including full repository regression **2,443 passed, 1 skipped, 113 subtests passed**. A later report-header metadata experiment was reverted; the source file was restored byte-for-byte to the CI-verified version. All remaining follow-up commits are documentation/checkpoint-only.

**Important boundary:** this connects only the legacy predicate trace rows. It does not yet emit reconciler source events, branch witnesses for the ordered regime cascade, source direction-selector evidence, or exact loop START/END boundaries and indexes. It is not yet source-to-reconciler or Journal v2 integration. Do not infer branch or loop proof from final labels/candidates or legacy row order.

Next priority: add source-event envelope and actual branch/loop evidence at the source points, keeping it opt-in and behavior-preserving; then build real-output reconciliation fixtures. Range still needs the same source-event instrumentation. Journal v2 cardinality/proof integration remains blocked. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF. PR #750 stays Draft/Open/Unmerged. No replay, historical data read, persistent Journal append, deployment, worker/scheduler activation, Paper/Live, orders, capital mutation, or Mother/Confirmation/Risk changes occurred.


## Wave02 source loop-boundary evidence — 2026-12-24

Implemented the next narrow source-instrumentation slice on PR #750:

- Optional control-flow trace rows are emitted at the actual source loop boundaries in `compression_signal` and `range_signal`.
- Compression reference-window scan records START/END and its exact executed descending indexes.
- Range value-area cross scan records START/END separately for upper/lower MANY check identities and the exact executed ascending indexes.
- Wave02 manifest MANY entries now freeze loop IDs and index directions; the upper/lower checks share a single flow-order position because they are interleaved within the same source loop.
- The existing `--predicate-trace` opt-in attaches the control-flow evidence to the corresponding decision event; trace remains off by default. Synthetic tests verify exact iteration indexes/counts and unchanged return values.

The first CI run found a test-only event-ID collision between upper/lower loop records; the digest was corrected to include check identity. The next CI run exposed a test assertion reading an END-only field from a START record; that assertion was corrected. Source commit: `5337c6de91bb3a6d6945b991d4bc52848bdca340`; test correction: `ab8cc257ecf9374efea0d266ed9f9d0f68e6823e`. Final-head CI is pending.

**Not yet reconciler-ready:** control-flow records are still source-local; they do not carry the full occurrence/candle/evaluation envelope or a globally monotonic source-event ordinal interleaved with predicate rows. Actual branch-controller witnesses (regime cascade, direction selector) are also still missing. Do not feed these records directly to the reconciler or Journal v2. No replay or 2025 dataset access, production Journal write, deployment, worker activation, Paper/Live, orders, capital mutation, or Mother/Confirmation/Risk changes occurred. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged.


**Final exact-head CI result for the Wave02 loop-boundary slice:** PR head `8a67346ab1a466f2ac0da594f51ae3b8729b99e5` passed all four workflows: full repository regression **2,447 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 passed; Native OHLCV Dashboard Single Path v1 passed; Native OHLCV Browser Render Smoke v1 passed. This verifies only the current optional source-local loop-boundary evidence and tests. Full occurrence/event envelope, branch-controller witnesses, real source-to-reconciler integration and Journal v2 remain open blockers.


## Exact-head verification and Wave02 loop-evidence pass-through — 2026-12-25

**Verified code/test HEAD:** `d0dc994586a37e6fdd3c7524cee26bd7eea92a0e`.

Changes:
- Fixed the MANY test fixture's terminal recorded-at monotonicity after loop-row insertion.
- Corrected MANY fixture semantics so loop rows are actual observed PASS evaluations; proof-backed NOT_EVALUATED remains singleton-only.
- Wave02 replay adapter now passes the existing optional control trace sink into the real compression/range signal functions and preserves source-emitted loop START/END/index evidence on the corresponding decision events. Trace-off behavior remains unchanged.

Exact-head CI: all four workflows passed:
- Full Repository Regression: **2,450 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: **27 focused tests passed**; full regression/browser acceptance passed.
- Native OHLCV Dashboard Single Path: **136 passed, 19 subtests passed**.
- Native OHLCV Browser Render Smoke: passed.

**Still open — do not overstate completion:** the frozen production manifests still need actual branch-controller metadata; Wave02 still needs globally ordered source-event envelopes and branch witnesses; Range still needs source branch/direction evidence. No source-to-reconciler end-to-end fixture or Journal v2 Writer integration is complete. Shared Writer, Scorecard and Semantic Admission remain OFF. PR #750 stays Draft/Open/Unmerged. No merge, deployment, worker/runtime activation, production append, 2025 access, Paper/Live, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Wave02 regime branch witness checkpoint — 2026-12-25

Code/test HEAD: `a9d6ab4e260e7cd1e77bcc63e50b786e7d0c08d3`.

Implemented optional source-level branch witnesses in the actual causal regime labeler for warmup, bull rejection, bear rejection and range rejection; Wave02 adapter now preserves those witnesses by decision index together with existing loop boundary evidence. Added tests across BULL/BEAR/RANGE/TRANSITION outcomes and adapter pass-through. Trace remains opt-in and does not alter label or replay decisions.

**CI status: pending/unavailable for this exact head at checkpoint time** (GitHub returned no workflow runs/status checks). Do not claim green. Next: obtain exact-head CI, then instrument actual candidate LONG/SHORT branch selection, add Range direction/branch evidence, and only then bind source events to the existing reconciler with complete occurrence envelope and global ordering. Source-local traces must not be sent directly to the reconciler or Journal.

Shared Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged. No merge, deployment, runtime activation, production append, 2025 access, Paper/Live, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Wave02 candidate LONG/SHORT source evidence — 2026-12-25

Code/test HEAD: 885207d2c9a0c2a3d178291adddcd36786f1912e.

Implemented in the existing Wave02 source path:
- candidate_for emits explicit LONG and SHORT direction predicates at the actual source branch.
- It emits a branch witness bound to the exact selected direction predicate.
- The existing replay adapter preserves the witness in its existing control-flow trace.
- Frozen Wave02 manifest now records direction predicate entries and branch-controller mappings for the corresponding LONG/SHORT risk branches.
- Tests cover LONG and SHORT selection and unchanged candidate output when tracing is enabled.

CI pending/unavailable: no workflow runs or commit statuses have been returned for this exact head. The change is not accepted as regression-clean until exact-head CI passes.

The pure source-event reconciler already exists on this PR. This slice is not yet reconciler-ready: source events still need globally ordered occurrence/candle/evaluation envelopes, and full manifest controller coverage plus actual Range direction evidence remain open. Do not create a second reconciler or pass local trace rows directly into the existing one. Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged. All production and capital safety locks remain unchanged.


## Exact-head CI — Wave02 candidate direction evidence — 2026-12-25

Verified code/test HEAD: da01466039455c723d9cbb003df1dcc5b94ebbac.

The first CI attempt found a test-only expectation omission for SIGNAL_DIRECTION_VALID; the test was corrected to assert the complete source predicate sequence and the SHORT path. The follow-up exact-head CI passed all four workflows:
- Full Repository Regression: 2,451 passed, 1 skipped, 113 subtests passed.
- Universal Indicator Engine V1: 27 focused tests passed, with full regression/browser acceptance successful.
- Native OHLCV Dashboard Single Path: success.
- Native OHLCV Browser Render Smoke: success.

This verifies only the current Wave02 candidate direction source-local evidence and its tests. It does not certify reconciler integration. The existing reconciler remains canonical; its globally ordered occurrence/candle/evaluation envelope and source-event ordinal/time are still missing from these local traces. Full manifest controller coverage, Range direction/branch evidence, and real-output end-to-end reconciliation remain open. Writer, Scorecard and Semantic Admission remain OFF; PR #750 remains Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025 access/Paper/Live/orders/capital changes.


## Wave02 + Range source direction evidence — exact-head CI — 2026-12-25

Verified code/test HEAD: d264606a105399942cd43cd5c9463e25473cb71e.

Implemented:
- Wave02 candidate builder now records both LONG and SHORT branch decisions, including the selected and unselected branch, each bound to its source predicate result.
- Range engine now records the actual sweep/reclaim short-circuit and both direction-selection results; the existing replay adapter preserves its control-flow trace and does not fabricate branch evidence when the engine exits earlier.
- Frozen manifests include explicit controller mappings for the new direction branches. Tests cover both directions, unselected branches, invalid Wave02 direction, sink pairing, evidence digests and observational parity.

Exact-head CI passed:
- Full Repository Regression: 2,451 passed, 1 skipped, 113 subtests passed.
- Universal Indicator Engine V1: 27 focused tests passed plus full regression/browser acceptance.
- Native OHLCV Dashboard Single Path: success.
- Native OHLCV Browser Render Smoke: success.

Not yet reconciler-ready: source events still lack the globally ordered interleaved event ordinal/time and complete occurrence/candle/evaluation envelope. Manifest controller/applicability metadata is only partial. Next: normalize all source events through one shared ordering/envelope, finish actual-source controller metadata, then test source output -> existing pure reconciler -> Journal v2 validator. Never duplicate the reconciler or send local trace rows directly to it. Writer, Scorecard and Semantic Admission remain OFF; PR #750 stays Draft/Open/Unmerged; all production and capital safety locks remain unchanged.


## Source-to-reconciler readiness audit — 2026-12-25

Audited the current PR #750 tree (documentation HEAD `32fb12fd4bb9750f8edb1cd84c45cdc81192aeef`; latest code/test HEAD `d264606a105399942cd43cd5c9463e25473cb71e`) against the existing `research/sde_replay_gate_reconciler_v1.py` contract.

### Confirmed source facts
- The SDE and Range adapters still keep predicate rows and control-flow rows in separate per-occurrence lists. Their source helpers assign only list-local `evaluation_order`; neither adapter nor source engine emits `source_event_ordinal` or `source_event_time_s`.
- Wave02 loop-boundary evidence is emitted by `trace_loop_boundary` into the control-flow sink, while predicates are emitted by `trace_predicate` into a different sink. Their local list positions cannot establish the true interleaved order.
- Range engine and Range diagnostic trace helpers likewise emit predicate-only local rows. Range engine/diagnostic do not yet emit the reconciler's canonical loop-boundary event envelope.
- The adapters create decision identity at the replay layer (decision candle and evaluation ordinal, plus a candidate occurrence key when replay context exists), but that identity is not yet attached to each source trace row using the reconciler's exact `occurrence_key` field contract.
- The reconciler itself requires strict event-level occurrence/candle/evaluation identity, monotonically increasing global source ordinal/time, stable event IDs and evidence digests, and source/trace identity. It must not be fed the current local arrays directly.
- Manifest controller metadata remains incomplete for conditional entries; the source-grounded controller matrix must be completed from actual predicates and branch witnesses, including ordered multi-controller cascade cases. No missing controller may be guessed from final regime, candidate, or disposition.

### Implementation gate — no shortcut
1. Introduce one opt-in, evaluation-scoped ordering sink shared by every predicate, branch and loop emitter in that evaluation; allocate ordinals at the actual emission point, not by sorting or concatenating finished arrays.
2. Thread that same sink through the existing Wave02 and Range source call graphs, including adapter, labeler, signal, candidate, diagnostic and loop-boundary emitters. Preserve trace-off behavior and trace-on/trace-off return parity.
3. Normalize emitted observations into the reconciler's canonical event types and attach the complete occurrence/candle/evaluation envelope, deterministic event identity, actual source time and original evidence digest. Reject missing/duplicate ordinals, timestamps or identity rather than repairing them.
4. Emit exact loop ID, START/END marker, declared iteration count and actual iteration indexes from source execution. Do not derive loop counts from manifest constants.
5. Complete every conditional manifest controller/applicability mapping from source-level evidence, then test positive and hostile branch/loop cases.
6. Only after these gates pass, send real adapter output through the existing reconciler and Journal v2 validator in memory. Do not build another reconciler or activate any writer.

This audit is a source/contract inspection only: no historical replay, dataset read, runtime execution, Journal append or strategy decision change was performed. No source code was changed in this audit because the current connector session cannot execute the repository test suite locally; shipping an untested event-ordering refactor would create avoidable regression risk. The next code change must be one cohesive shared-ordering implementation with exact-head CI, not a second trace collector or adapter-side inferred ordering.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Shared source-event ordering and envelope — exact-head CI passed — 2026-12-25

Code/test HEAD: `594854b91f2aeaed43509568aae465f913dcae3c`.

Implemented one reusable `research/sde_source_event_order_v1.py` helper and threaded it through the existing Wave02 and Range adapter trace paths:
- Predicate and control-flow sinks now share one evaluation-scoped ordinal allocator. Ordinals are assigned by the list-compatible sink at the actual source `append` point, not inferred from timestamps or from concatenating local arrays.
- Wave02 regime-label traces use isolated per-decision counters; the adapter resumes that same decision's counter for signal, candidate and adapter checks. Range engine, diagnostic and adapter checks share one counter for each occurrence.
- Each emitted trace row carries its actual `source_event_ordinal` and `source_event_time_s`. The adapter normalizer merges the two streams by the assigned ordinal and emits canonical `PREDICATE_EVALUATED`, `BRANCH_DECIDED` and `LOOP_BOUNDARY` source events with `occurrence_key`, `decision_candle_id`, `evaluation_ordinal`, source identity/version, trace contract, evidence digest and deterministic event ID.
- Loop boundaries preserve the source loop ID, START/END marker, declared iteration count and actual iteration indexes. Missing timestamps, preassigned ordinals, duplicate/non-increasing ordinals, non-monotonic event times, missing provenance and incomplete occurrence identity fail closed. No synthetic applicability event is created.
- Trace-off behavior and strategy decision/output parity remain covered by the existing adapter tests; new helper tests cover interleaving, per-occurrence isolation, invalid ordering/time and loop envelope preservation.

Exact-head CI passed all four workflows:
- Full Repository Regression: **2,456 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: **27 focused tests passed**, full regression/browser acceptance successful.
- Native OHLCV Dashboard Single Path v1: success.
- Native OHLCV Browser Render Smoke v1: success.

**Remaining gate — still not reconciler-ready:** this milestone supplies globally ordered source observations and the complete event envelope, but full manifest branch-controller/applicability coverage is still incomplete. Some conditional source branches still lack explicit source-emitted branch witnesses; do not infer them from predicate rows or final outcomes. Therefore the normalized source events are not yet passed into the existing Reconciler, and no Journal v2 end-to-end certification is claimed. Next: complete controller/applicability witnesses from actual source control-flow, validate all frozen manifests, then run real adapter output through the existing `research/sde_replay_gate_reconciler_v1.py` and Journal v2 validator in memory. Do not build a parallel reconciler.

No replay or historical dataset access was performed for this change. No production Journal append, writer activation, runtime/worker activation, or strategy decision/geometry change occurred. PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge/deploy, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Source branch/applicability coverage audit — 2026-12-25

Audit record: `docs/research/SDE_SOURCE_BRANCH_APPLICABILITY_COVERAGE_AUDIT_2026-12-25.md`.

Audited documentation HEAD `c55540dcf55454df4b6cc43f3937c0e9dd72d60a`; latest verified code/test HEAD remains `594854b91f2aeaed43509568aae465f913dcae3c`. Four workflows on the documentation HEAD are green: Full Repository Regression #3653, Universal Indicator Engine #621, Dashboard Single Path #3906, Browser Render Smoke #4038.

The global source-event ordering/envelope is delivered, but the existing Reconciler is still blocked: conditional Range/Wave02 manifest entries are missing required controller metadata; Wave02's frozen cascade branch IDs do not all have matching source-emitted witnesses; Range diagnostic `NOT_EVALUATED` rows are not valid reconciler predicate rows and need explicit applicability evidence; and `normalize_source_trace_events` does not yet map `APPLICABILITY_DECIDED`. Do not infer branch/applicability from outcomes and do not create a second reconciler.

Next: complete the source-to-manifest controller/applicability matrix; instrument exact source branch points using the existing shared ordering sink; normalize applicability events explicitly; validate both manifests; then pass real trace-enabled adapter output through the existing reconciler and Journal v2 validator in memory with hostile tests and trace-on/off parity. Shared Writer remains unauthorized until this passes.

No replay/dataset read or source strategy behavior change in this audit. PR #750 remains Draft/Open/Unmerged. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother/Confirmation/News/Risk remain untouched; Shared Writer, Scorecard and Semantic Admission remain OFF.


## Applicability event normalization — exact-head CI passed — 2026-12-25

**Verified code/test HEAD:** `a5ecaa81b0329b54387aa691c0c0eb2d03befe77` on PR #750.

The shared source-event normalizer now explicitly preserves `APPLICABILITY_DECIDED` as a distinct canonical event (not a predicate), including exact gate/controller identity, controller result, negative applicability flag, source ordinal/time, occurrence envelope and evidence digest. Positive applicability claims, malformed controller identity/result, unknown event types and incomplete provenance fail closed. Focused positive/hostile tests were added.

All four exact-head workflows passed:
- Full Repository Regression #3659 (`51758856806`): success.
- Universal Indicator Engine V1 #626 (`51758856861`): success.
- Native OHLCV Dashboard Single Path #3912 (`51758856837`): success.
- Native OHLCV Browser Render Smoke #4044 (`51758856842`): success.

**Remaining critical gate:** this closes only the normalizer capability. It does not claim that Range or Wave02 source paths emit complete applicability/branch witnesses, that the two full manifests validate against the existing reconciler, or that a real adapter output has passed Reconciler → Journal v2 Validator. Complete the source-to-manifest matrix and actual source instrumentation next; then run the in-memory end-to-end path with hostile tests and trace-on/off parity.

PR #750 remains Draft/Open/Unmerged. No merge, deploy, worker/runtime activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched. Shared Writer, Scorecard and Semantic Admission remain OFF.


## Source-to-manifest matrix inspection — 2026-12-25

Audit: `docs/research/SDE_SOURCE_BRANCH_APPLICABILITY_COVERAGE_AUDIT_2026-12-25.md` (new source-to-manifest matrix section).

Verified source relationships without replay or dataset access:
- Range LONG/SHORT selection and geometry controllers are already source-grounded; retain them. Remaining Range gaps are per-side touch-count applicability, net-RR availability applicability, diagnostic geometry controller metadata, and the diagnostic-complete gate controlling regime classification.
- Wave02 Bull and Bear classifier controller relationships are individually source-grounded. Range classifier and Transition fallback require ordered multi-controller cascade witnesses. Adapter/hypothesis/signal branch evidence still needs emission at actual source call sites. Direction-valid/long/short predicates are all evaluated after contiguous-next-open passes; preserve both direction observations rather than treating one as skipped.
- Existing Reconciler supports ordered ALL branch witnesses and separate applicability controllers; no new reconciler is needed.

This was a static audit and documentation-only update. No code, strategy behavior, replay, dataset, runtime or Journal was changed. Do not mark the matrix as implementation-complete. Next: instrument the exact Range applicability points and Wave02 cascade/adapter branch points through existing shared ordering sinks, add hostile tests, then validate both manifests and run real adapter → existing Reconciler → Journal v2 Validator in memory.

PR #750 remains Draft/Open/Unmerged. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother/Confirmation/News/Risk remain untouched. Writer, Scorecard and Semantic Admission remain OFF.


## Wave02 causal-regime cascade — implementation checkpoint 2026-12-25

Implemented and exact-head CI-verified on code head `b22630f1a9095611dff1994a41444ec921a1ebe7`:
- CausalRegimeLabelerV2 emits explicit Range-branch and Transition-fallback selection predicates plus branch decisions on both selected and short-circuited paths, including insufficient warmup.
- Wave02 manifest binds Bull, Bear, Range and Transition classifier branches to real source predicates; manifest version advanced to `SDE-WAVE02-GATE-MANIFEST-v2`.
- Existing source event normalizer preserves and validates multi-controller witnesses; no duplicate event-ordering or Reconciler infrastructure.
- Tests cover four regimes, warmup non-entry, exact manifest controller mapping, multi-controller normalization and hostile malformed witnesses.
- Exact-head CI: Full Repository Regression #3674, Universal Indicator Engine #641, Native OHLCV Dashboard Single Path #3927 and Browser Render Smoke #4059 all SUCCESS.

Still incomplete: adapter `main` does not yet thread trace sinks into the regime labeler; remaining Wave02 hypothesis/adapter branch controllers are outstanding; Range touch-count and Net-RR applicability are outstanding; neither complete manifest is certified; real adapter → existing Reconciler → Journal v2 Validator is not yet proven. Continue with Range applicability first, then Wave02 adapter threading and full in-memory reconciliation.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission OFF. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.



## Range diagnostic applicability evidence — exact-head CI passed — 2026-12-25

PR #750 code/test HEAD `c5dc7a2b4ec43b1ca229ccf17d04c7462efc4a08` closes the Range lower/upper touch-count and Net-RR availability applicability slice.

- Range diagnostic source version: `hes-range-multi-failure-diagnostics-v1.1.0`; Range manifest: `RANGE-GATE-MANIFEST-v2`.
- Lower/upper touch-count controller predicates use the canonical `MIN_TOUCHES_PER_SIDE` threshold. Insufficient counts produce exact `APPLICABILITY_DECIDED(applicable=false)` evidence bound to the controller predicate; no skipped predicate is fabricated.
- Net-RR availability is explicit. Missing Net-RR marks cost-adjusted research geometry not applicable; present Net-RR runs the actual geometry predicate.
- The existing Range adapter threads the diagnostic control events through its existing shared source-order sinks. The existing source normalizer preserves the applicability event and its occurrence envelope.
- Trace-on/trace-off output parity and focused applicability/adapter tests are covered.

Exact-head CI: Full Repository Regression #3684 — **2,464 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 #653, Dashboard Single Path #3937 and Browser Render Smoke #4069 all SUCCESS.

**Not yet complete:** remaining Range conditional branch controllers, Wave02 adapter-level trace threading and remaining branch controllers, complete manifest certification by the existing Reconciler, and real adapter → existing Reconciler → Journal v2 Validator in-memory proof. Continue in that order. Do not duplicate the Reconciler or writer.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission OFF. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.



## Wave02 per-occurrence regime-to-signal source trace threading — exact-head CI passed — 2026-12-25

PR #750 code/test HEAD `a664993bcbe336ae0b8bf0ca2fda0dc2a5600327` completes the Wave02 per-decision source ordering and occurrence envelope across the existing regime labeler, signal function and candidate builder when `--predicate-trace` is enabled.

- Existing `SourceEventOrderList(order_by_key=decision_index)` gives each decision an independent source-event ordinal stream. The labeler emits its real regime predicate/branch events; signal predicates/loop boundaries and candidate predicates/branch events continue the same decision-scoped order.
- Main now passes both predicate and control sinks into the existing candidate builder.
- A deterministic occurrence key binds adapter/version, hypothesis, split, decision candle, split-relative ordinal, preregistration hash and dataset manifest hash.
- Existing source normalizer emits canonical events with occurrence/candle/evaluation envelope. Trace remains opt-in; strategy calculations and outcomes are unchanged.
- Exact-head tests verify regime → signal → candidate ordering, source time and occurrence envelope.

Exact-head CI: Full Repository Regression #3689 — **2,465 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 #657, Dashboard Single Path #3942 and Browser Render Smoke #4074 all SUCCESS.

**Still not complete:** adapter-level regime availability/hypothesis routing/warmup branch witnesses; remaining conditional signal/candidate geometry controllers; full Range/Wave02 manifest validation by the existing Reconciler; and real adapter → existing Reconciler → Journal v2 Validator in-memory proof. No replay or dataset read was performed. Continue with the exact Wave02 adapter branch matrix, then full manifest/reconciler tests.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission OFF. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.



## Wave02 adapter hypothesis/regime branch witnesses — exact-head CI passed — 2026-12-25

PR #750 code/test HEAD `36320f1b033a031ee38ae464a1d22b5d1cade366` completes the actual Wave02 adapter's hypothesis-family and regime-availability branch evidence.

- Actual source function is `sde_wave02_adapter` in `research/sde_blackbox_replay_adapter_v1.py`.
- Always-evaluated controller predicates: `HYPOTHESIS_IS_RANGE`, `HYPOTHESIS_IS_BULL_OR_BEAR`, `REGIME_LABEL_AVAILABLE`.
- Emits `BRANCH_DECIDED` for both `RANGE_HYPOTHESIS` and `BULL_OR_BEAR_HYPOTHESIS`, selected from ordered ALL-controller witnesses: hypothesis-family identity plus regime-label availability. Both selected and non-selected paths are evidenced.
- Range regime-match/warmup and Bull/Bear expected-regime/warmup manifest entries now use matching ALL-controller mappings. Existing source-order sinks preserve the actual emission ordinals.
- Wave02 manifest version advanced to `SDE-WAVE02-GATE-MANIFEST-v3`; no duplicate adapter or Reconciler.

Exact-head CI: Full Repository Regression #3698 — **2,465 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 #666, Dashboard Single Path #3951 and Browser Render Smoke #4083 all SUCCESS.

**Still not complete:** signal-level compression/Range loop and short-circuit branch controllers; candidate geometry and post-candidate/overlap/risk branch controllers; complete Range/Wave02 manifest certification by the existing Reconciler; real adapter → existing Reconciler → Journal v2 Validator in-memory proof. No replay or dataset read. Continue with signal-level branch matrix, then candidate/adapter gates, then full manifest/reconciler proof.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission OFF. No merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.


## Master checkpoint — Wave02 compression/Range signal branch evidence — 2026-12-25

PR #750 latest branch ref: `945cd254d872059880ececf1edaa5276ad65c205`. Last CI-verified code/test head: `7e1586e9f13f429ffe3dedc6e1c3a14ae39de558` (all four workflows green; full suite **2,465 passed, 1 skipped, 113 subtests**). Latest branch-label normalization commits are not yet CI-verified.

Completed in this slice: source branch witnesses and manifest/test bindings for Wave02 compression and Range signal regime/warmup, compression reference-loop completion, Range value-area cross-scan completion, short re-entry/POC and long re-entry path selection. Existing per-occurrence source-order stream is reused; no duplicate Reconciler or Journal Writer.

**Still not complete:** source-grounded Applicability for all short-circuit exits; candidate geometry and adapter overlap/risk branches; Range engine/diagnostic/adapter full branch coverage; full Range/Wave02 manifest validation by the existing Reconciler; and real in-memory adapter → Reconciler → Journal v2 Validator proof. No replay/data read. Continue in that order.

Hard locks remain: Writer OFF, Scorecard OFF, Semantic Admission OFF, no merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk untouched.



## Master checkpoint — Range diagnostic geometry and completion branch witnesses — 2026-12-25

PR #750 branch `research/sde-strategy-research-evolution-v1-20261223`; verified code/test HEAD `381344e087b882980cc4d7f7cd791ecb185949b2`. Exact-head CI: Full Repository Regression **2,469 passed, 1 skipped, 113 subtests**; Universal Indicator Engine, Dashboard Single Path and Browser Render Smoke all passed.

Completed: Range diagnostic long/short setup predicates and branch witnesses with evidence digests; matching manifest controllers; Range adapter diagnostic-completion branch witness bound to `RANGE_DIAGNOSTIC_COMPLETE`; exact-head tests; existing Reconciler structural admission test for the full Range manifest.

Not complete: per-occurrence source-event reconciliation across all Range early exits; Wave02 remaining candidate/adapter branch controllers and full manifest validation; genuine Range/Wave02 adapter → existing Reconciler → Journal v2 Validator in-memory proof. No replay or dataset read.

Continue with source-grounded early-exit applicability and remaining Wave02 candidate/adapter branches, then Wave02 manifest validation, then real in-memory adapter-to-Journal validation. Writer, Scorecard and Semantic Admission remain OFF. PR stays Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.



## Master checkpoint — Wave02 candidate next-open branch evidence — 2026-12-25

PR #750 branch `research/sde-strategy-research-evolution-v1-20261223`; verified code/test HEAD `49611b28787b026e600ea9033f42b8fe9b5c3119`. Exact-head CI: Full Repository Regression **2,470 passed, 1 skipped, 113 subtests**; Universal Indicator Engine, Dashboard Single Path and Browser Render Smoke all passed.

Completed: source branch witnesses after `NEXT_OPEN_WITHIN_SPLIT` and `NEXT_OPEN_CONTIGUOUS`, including false witnesses before early returns; Wave02 manifest v4 controller binding; tests for split boundary and non-contiguous next-open rejection with unchanged candidate output.

Still incomplete: Wave02 LONG/SHORT risk and target geometry short-circuit evidence, candidate-record construction and adapter overlap/next-open-risk branches; full Wave02 manifest admission to existing Reconciler; real Range/Wave02 adapter → Reconciler → Journal v2 Validator in-memory proof.

Continue in that order. Writer, Scorecard and Semantic Admission remain OFF. PR stays Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025 access/Paper or Live/orders/capital changes. Mother, Confirmation, News and Risk remain untouched.


## 2026-12-25 continuation — Wave02 geometry and adapter branch evidence

Verified code/test HEAD: `6eb80ea4e30c9db36c8cb552632d83c29f901911`.

- Added an explicit source-bound candidate geometry result for every reached candidate geometry path, including false evidence before LONG/SHORT risk or target rejection returns.
- Bound `CANDIDATE_RECORD_CONSTRUCTED` to the `GEOMETRY_PASSED` branch, controlled by the exact `CANDIDATE_GEOMETRY_PASSED` predicate.
- Added adapter-level `CANDIDATE_CONSTRUCTION_ATTEMPTED`, `CANDIDATE_CONSTRUCTED`, `OVERLAP_LOCK_CLEAR`, and `NEXT_OPEN_RISK_POSITIVE` witnesses. Each branch is emitted immediately after its real controller predicate and before any early return.
- Bumped the frozen Wave02 manifest to v5 and added regression tests for the new contract.
- Exact-head CI passed: **2,471 passed, 1 skipped, 113 subtests passed** in both full repository regression and Universal Indicator Engine V1; both Native OHLCV workflows passed.
- Trace instrumentation remains observational; tests preserve trace-on/off output parity. No Mother, Confirmation, News, or Risk Gate authority was changed.

### Remaining required gates

1. Complete Wave02 LONG/SHORT target/risk and candidate-record applicability coverage under hostile short-circuit scenarios.
2. Complete adapter overlap and next-open-risk branch reconciliation for real per-occurrence outputs.
3. Validate complete Range and Wave02 source-event streams with the existing Reconciler, then the existing Journal v2 Validator, in memory.
4. Only after those pass, reconsider enabling Writer/Scorecard/Semantic Admission under the already-frozen controls.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, or capital mutation is permitted.


## 2026-12-25 continuation — Wave02 manifest v7 / Reconciler structural validation

Verified code/test HEAD: `2bd545795a2587583533ca271d2b684294a489e9`.

- Wave02 manifest v7 now represents `EXPECTED_REGIME` as unconditional within its own source function and binds LONG/SHORT target checks to the exact direction selector.
- A failed LONG/SHORT risk gate now emits explicit `APPLICABILITY_DECIDED` evidence for the corresponding target geometry check, including the exact risk-controller identity/result and evidence digest.
- Added a test proving the complete Wave02 v7 manifest is structurally admissible to the existing Reconciler, including all branch-controller and applicability-controller references.
- Exact-head CI passed: **2,472 passed, 1 skipped, 113 subtests passed** in both full repository regression and Universal Indicator Engine V1; both Native OHLCV workflows passed.

### Remaining acceptance boundary

Structural manifest admission is not equivalent to a successful real per-occurrence Reconciler → Journal v2 Validator path. Nested branch short-circuits and non-selected Range/compression signal-family paths still need explicit source-grounded applicability semantics and real output fixtures. Keep Writer, Scorecard and Semantic Admission OFF until those paths pass.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/News/Risk Gate changes.


## 2026-12-25 continuation — Wave02 v8 short-circuit completeness

Verified code/test HEAD: `9fc77b3daaf3f1c1663fd9b4c51664a26ca46a0c`.

- Candidate next-open traces now emit both split and composite contiguity decisions, including an explicit false result when the split boundary prevents inspecting the next candle.
- Candidate geometry now has a source-bound false witness on split-boundary and non-contiguous returns, as well as invalid direction and risk/target rejection paths. The candidate-record branch is therefore reconstructable for those paths.
- Invalid direction now emits LONG and SHORT equality predicates and branch witnesses before rejection.
- Adapter risk-gate applicability is explicitly proven when candidate construction fails; the witness is controlled by the real failed candidate-construction predicate. Wave02 manifest is v8.
- Exact-head CI passed: **2,472 passed, 1 skipped, 113 subtests passed** in both full repository regression and Universal Indicator Engine V1; both Native OHLCV workflows passed.
- Trace-on/off parity remains tested. Mother, Confirmation, News and Risk Gate were not changed.

### Remaining acceptance gate

Run actual per-occurrence source events through the existing Reconciler and then Journal v2 Validator in memory. Do not equate manifest structural admission with end-to-end evidence reconciliation. Keep Writer, Scorecard and Semantic Admission OFF until that path passes.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation.


## 2026-12-25 — Actual candidate_for Reconciler probe: blocker

Code/test HEAD: `29a3b37b169affac3ccead8572120598b3ad2300`.

- Added an actual in-memory `candidate_for` source-event integration probe: source predicates/control events → existing normalizer → existing Reconciler, across success and five rejection/short-circuit scenarios.
- This probe exposed a real fail-closed blocker: split-boundary short-circuit paths do not yet provide the downstream LONG/SHORT branch witnesses needed by the Reconciler. A v9 attempt to make next-open contiguity composite removed a required branch witness; the Reconciler correctly rejected the trace.
- Latest exact-head CI is therefore **not green**: the two Python regression workflows failed on the new integration test; both Native OHLCV workflows passed. Earlier green CI applies only to its earlier exact code head.
- Do not claim end-to-end source reconciliation or Journal v2 validation. The next fix must preserve original rejection precedence while ensuring direction branches and explicit risk/target applicability are source-proven on early next-open returns.

Writer, Scorecard and Semantic Admission remain OFF. PR #750 stays Draft/Open/Unmerged. No merge, VPS deployment, runtime activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation.

## Master checkpoint — Wave02 candidate_for Reconciler slice closed — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.
Verified code/test HEAD: `a537e456450e6424e0e38bfeafd08d94c7fe44e5`.
Wave02 manifest: `SDE-WAVE02-GATE-MANIFEST-v10`.

Completed:
- Fixed the real split-boundary/non-contiguous candidate short-circuit branch-evidence gap.
- Direction predicates are emitted before next-open predicates; rejection precedence remains unchanged.
- LONG/SHORT selection witnesses are now source-grounded composite ALL proofs over direction selection and next-open continuity. No risk/target check is fabricated when the next-open gate fails.
- Actual `candidate_for` source events for six success/rejection scenarios pass the existing normalizer and existing Reconciler in memory.
- Trace-on/trace-off candidate return parity remains covered.
- Exact-head CI: Full Repository Regression #3752 and Universal Indicator Engine V1 #718 each **2,473 passed, 1 skipped, 113 subtests passed**; Native OHLCV Dashboard Single Path #4005 and Browser Render Smoke #4137 both SUCCESS.

Still incomplete:
1. Extend actual Reconciler integration to Wave02 adapter and compression/Range signal source traces.
2. Run reconciled Journal gate rows through the existing Journal v2 Validator in memory, proving exact occurrence/gate coverage and lossless MANY handling.
3. Only after those pass, reconsider any downstream writer/scorecard/admission gate. They remain OFF.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.

## Master checkpoint — adapter/signal source scopes and Journal v2 slice closed — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.
Verified code/test HEAD: `6694530e22d5e16b00a605c14dff64a1042bcaf3`.
Wave02 manifest: `SDE-WAVE02-GATE-MANIFEST-v14`.

Completed:
- Actual adapter early-gate traces now pass the existing normalizer and Reconciler, including a BULL-hypothesis/BEAR-regime veto with explicit warmup-gate applicability.
- Actual `compression_signal` and `range_signal` traces reconcile in their source scopes; compression MANY loop evidence and the compression-not-low short-circuit are covered.
- Reconciler supports source-backed applicability for conditional gates when a branch was not entered or is unselected; focused tests prove fail-closed controller binding.
- The existing Journal v2 Validator accepts reconciled adapter early-gate rows in memory for both warmup/no-trade and regime-veto/NOT_APPLICABLE scenarios.
- Prior actual `candidate_for` six-scenario Reconciler probe remains covered.
- Exact-head CI: Full Repository Regression #3781 and Universal Indicator Engine V1 #746 each **2,476 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**; Native OHLCV Dashboard Single Path #4034 and Browser Render Smoke #4166 both SUCCESS.

Still incomplete:
1. Reconstruct one complete per-occurrence source stream across regime labeler → adapter → compression/Range signal → candidate builder → outcome.
2. Reconcile that stream against the complete frozen v14 manifest, without scoped omissions.
3. Pass the complete reconciled gate-row set through the existing Journal v2 Validator in memory, including exact occurrence/gate coverage and lossless MANY loop rows.
4. Only after those pass, reconsider downstream writer/scorecard/admission gates. They remain OFF.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


## 2026-12-25 — Journal v2 applicability semantics root-cause correction

The exact-head full-regression CI exposed a genuine integration defect: the complete Wave02 adapter trace reached Journal v2, but source-proven NOT_APPLICABLE results for Range signal gates were rejected because the manifest defined conditional only from branch_id. Three gates are unconditional inside range_signal but can be legitimately skipped by the upstream adapter; their exact adapter-level applicability witnesses already exist. The manifest/reconciler contract now treats a declared applicability controller as Journal-conditional while retaining source-proof requirements. The frozen Wave02 manifest is now v19. Follow-up regression fixtures also ensure source-only projections remove upstream applicability semantics when their controller is excluded, and a CANDIDATE disposition has its required CANDIDATE_OBSERVED Journal record. No strategy decision, threshold, or authority changed. PR remains Draft/Open/Unmerged pending exact-head CI. No deployment, runtime activation, production Journal write, 2025 access, Paper/Live activation, orders or capital mutation.


## Master checkpoint — real Wave02 and Range candidate paths validated through Journal v2 — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.

Verified code/test HEAD: `f2d1d54980a399729ee9c505c536fb928179538f`.
Documentation checkpoint commit: `478d1e6bf9a9f31c638e4c835a356994cba725c0`.

### Completed

- **Wave02:** an actual trace-enabled adapter candidate occurrence now traverses the complete, unprojected manifest v19 → existing source-event Reconciler → existing Journal v2 Validator in memory. Journal validation passes with structural-only scope.
- **Range:** an actual trace-enabled Range LONG-candidate occurrence from the real engine, diagnostic and adapter traverses the complete, unprojected Range manifest v2 → same existing Reconciler → same Journal v2 Validator in memory. Journal validation passes with structural-only scope.
- A hostile Range trace with the real `INPUT_SCOPE` predicate removed is rejected. No Gate was weakened, no missing check was inferred, and no scoped manifest projection was used for either full-path proof.
- Extracted one shared in-memory Journal v2 test fixture for both adapter tests; removed the duplicate test-side builder.
- Fixed a real Range diagnostic source-order defect by emitting the LONG branch witness at its actual direction-decision point, after both LONG/SHORT selector predicates and before geometry. Strategy calculations, thresholds and decisions remain unchanged.
- Exact code/test HEAD CI: Full Repository Regression #3832 and Universal Indicator Engine V1 #789 each **2,478 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**; Dashboard Single Path #4085 **136 passed, 19 subtests passed**; Browser Render Smoke #4217 successful with zero console/browser errors.

### Remaining — do not overstate

- Range's no-direction/early-sweep-short-circuit fixture is still not full-manifest Journal v2 certified. The existing Reconciler correctly rejects the unexplained downstream absence as `RECONCILIATION_ONE_ABSENCE_UNPROVEN`. This remains a source-coverage task; do not convert it to an inferred NOT_APPLICABLE or bypass the Gate.
- Full-path PASS is currently proven for one real Wave02 candidate occurrence and one real Range LONG-candidate occurrence. Universal coverage of every no-trade, rejection, warmup, short-circuit and outcome path is not yet established.
- Continue by adding source-grounded branch/applicability evidence for the remaining Range early-return paths, then test those actual traces through the same full manifest → Reconciler → Journal v2 path. Reuse existing code and shared order sinks; no parallel Reconciler or writer.

### Permanent safety boundary

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Journal Writer, Scorecard and Semantic Admission remain OFF. Mother, Confirmation, News and Risk Gate remain untouched.


## Master checkpoint — Range no-sweep short-circuit reconciles through Journal v2 — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.

Verified code/test HEAD: `849befd6b7230b23bc10e85d678b57d80f379c49`.

### Completed

- Closed the previously open real Range no-direction / `UNAMBIGUOUS_SWEEP_RECLAIM=FAIL` short-circuit. The engine now emits source-bound applicability evidence only for downstream checks skipped by that exact return.
- Closed the downstream adapter no-candidate short-circuit with source-bound applicability witnesses controlled by the actual `ENGINE_RESEARCH_CANDIDATE=FAIL` predicate.
- The complete, unprojected Range manifest v2 reconciles the actual trace-enabled NO_TRADE occurrence through the existing Reconciler. Its full gate-row set passes the shared in-memory Journal v2 Validator with structural-only scope.
- Gate semantics remain distinct: direction selectors are `NOT_EVALUATED` by their witnessed unselected sweep branch; downstream engine and adapter checks are `NOT_APPLICABLE` only where their exact source controller proves the return.
- No strategy thresholds, candidate logic, trade outcomes or execution behavior changed. No Gate bypass, fabricated event, scoped manifest, second Reconciler or duplicate Journal fixture was introduced.

### Exact-head verification

On code/test HEAD `849befd6b7230b23bc10e85d678b57d80f379c49`, all four workflows passed: Full Repository Regression #3836 and Universal Indicator Engine V1 #793 each **2,479 passed, 1 skipped, 113 subtests passed**; focused Indicator checks **27 passed**; Dashboard Single Path #4089 **136 passed, 19 subtests passed**; Browser Render Smoke #4221 successful with zero browser errors.

### Remaining — do not overstate

This closes the actual no-sweep/no-direction and adapter no-candidate paths, not every possible Range early return. Earlier engine validation failures, diagnostic short-circuits, warmup/split rejection, overlap rejection, geometry failure and outcome branches still need their own source-grounded full-manifest evidence where applicable. Continue by selecting the next uncovered path and reusing the existing source sinks, manifest, Reconciler and Journal v2 test fixture.

### Permanent safety boundary

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Journal Writer, Scorecard and Semantic Admission remain OFF. Mother, Confirmation, News and Risk Gate remain untouched.


## 2026-12-25 — SDE Range no-sweep Journal v2 checkpoint

- PR #750 remains Draft/Open/Unmerged on `research/sde-strategy-research-evolution-v1-20261223`; latest code/test HEAD: `849befd6b7230b23bc10e85d678b57d80f379c49`.
- Range full-manifest proof now covers both actual LONG candidate and actual no-sweep NO_TRADE occurrences through the existing Reconciler and existing Journal v2 Validator in memory. Hostile removal of INPUT_SCOPE still fails closed. Trace-on/off parity retained.
- Wave02 full-manifest candidate occurrence remains proven on prior code/test head `f2d1d54980a399729ee9c505c536fb928179538f`; no duplicate Journal builder, Reconciler or Writer.
- Exact-head CI on `849befd6b7230b23bc10e85d678b57d80f379c49`: Full Regression 2,479 passed / 1 skipped / 113 subtests; Universal Indicator 2,479 passed / 1 skipped / 113 subtests plus 27 focused checks; Native OHLCV 136 passed / 19 subtests; Browser Smoke PASS with zero browser errors. All four workflows SUCCESS.
- Remaining next slice: extend source-grounded applicability/branch coverage to earlier Range engine early-return paths, diagnostic rejection paths, and additional adapter/no-trade/rejection occurrences. Preserve source event order and MANY cardinality; use only the existing Reconciler and Journal v2 Validator. Never weaken fail-closed behavior.
- Safety locks unchanged: Writer, Scorecard, Semantic Admission OFF; no merge/deployment/runtime activation/production append/2025 access/Paper or Live activation/orders/capital mutation; Mother, Confirmation, News and Risk Gate untouched.



## 2026-12-25 — Range alternative Applicability / Diagnostic early-error checkpoint

- PR #750 remains Draft/Open/Unmerged on `research/sde-strategy-research-evolution-v1-20261223`; code/test HEAD before this documentation-only update: `c55e66b8ea807418de3908eaf7cd22953df27df6`.
- Existing Reconciler now supports versioned v2 `ANY` alternative applicability proofs: one exact prior failed controller is selected from the declared alternatives. `ALL` retains ordered all-controller semantics; degenerate mappings are rejected; legacy single-controller manifests remain supported.
- Range manifest advanced to `RANGE-GATE-MANIFEST-v5`. Five Diagnostic early exits now emit source-backed applicability events for skipped downstream Diagnostic gates; the adapter emits equivalent source evidence for skipped downstream adapter gates after an incomplete Diagnostic.
- Added a full-unprojected-manifest integration loop for all five Diagnostic early-error cases. Each is expected to reconcile through the existing Reconciler and pass the existing Journal v2 Validator in memory, with disposition `DATA_EXCLUDED`. Existing candidate-path and no-sweep proofs remain intact.
- **Exact code/test HEAD CI is green:** Full Repository Regression run 3882 — 2503 passed, 1 skipped, 113 subtests passed; Universal Indicator Engine V1 run 838 — PASS; Native OHLCV Dashboard Single Path run 4135 — PASS; Native OHLCV Browser Render Smoke run 4267 — PASS.
- Adapter Split and next-open Geometry rejection now pass full Range manifest → existing Reconciler → structural Journal v2 tests. Warmup and Overlap have source-level trace tests, but their full-manifest Journal v2 proofs remain incomplete; this is the next priority. Warmup needs a principled upstream-to-downstream applicability source contract rather than fabricated engine evidence. Overlap needs a real repeated-candidate occurrence under the existing chronological split and lock rules.
- Preserve source evidence, split chronology, trace-on/off parity and loop order. Do not create a parallel Reconciler or Writer.
- Safety locks unchanged: Writer, Scorecard and Semantic Admission OFF; no merge/deployment/runtime activation/production append/2025 access/Paper or Live activation/orders/capital mutation; Mother, Confirmation, News and Risk Gate untouched.


## Master checkpoint — Range Warmup and Overlap full-manifest Journal v2 proof — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.

Exact code/test HEAD: `a237f0037da058d320510f027b671a28e4e20309`.

### Completed

- Versioned Range manifest is now `RANGE-GATE-MANIFEST-v7`. The real Adapter Warmup FAIL is an alternative applicability controller for every downstream Engine, Diagnostic and Adapter gate.
- The Warmup short-circuit emits the actual failed controller and manifest-bound NOT_APPLICABLE witnesses in source-flow order. The complete manifest passes the existing Reconciler and structural Journal v2 Validator; no Engine/Diagnostic evidence is fabricated.
- A real second Range candidate is generated while the first candidate remains unresolved. The second is rejected by the actual overlap lock. Both occurrences are reconciled and validated together in one ordered Journal v2 run with ordinals 0 and 1.
- Candidate, no-sweep, five Diagnostic early-error cases, Split, Overlap and next-open Geometry now have full-manifest Reconciler coverage and structural Journal v2 validation.
- Exact code/test HEAD CI is green, **4/4**: Full Repository Regression run 51818511710 — 2503 passed, 1 skipped, 113 subtests passed; Universal Indicator Engine V1 run 51818511650 — PASS; Native OHLCV Dashboard Single Path run 51818511666 — PASS; Native OHLCV Browser Render Smoke run 51818511833 — PASS.

### Next work

Move to the next unverified source branch/occurrence family in the existing SDE Adapter inventory. Keep the same source evidence → existing Reconciler → Journal v2 Validator path, and prove ordered MANY cardinality, trace-on/off parity and tamper rejection where not already covered. Do not duplicate the Reconciler or Writer, and do not claim strategy performance from structural validation.

### Safety boundary

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, sealed 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


## Master checkpoint — Wave02 MANY loop integrity and trace parity — 2026-12-25

PR #750 branch: `research/sde-strategy-research-evolution-v1-20261223`.

Exact code/test HEAD: `ad99e92e74d973eb18cd698def1919af7d7078bd`.

- The existing full-manifest Wave02 candidate test now proves the actual `compression_signal` `REFERENCE_WINDOW_COMPLETE` MANY loop through the source trace, existing Reconciler and Journal v2 Validator.
- Exact descending source loop indexes are preserved in Reconciler gate rows; loop START/END boundaries and declared iteration count/indexes match the actual iterations.
- Tampering with a real normalized loop index is rejected by the existing Reconciler (`LOOP_INDEX_COVERAGE_MISMATCH`).
- Trace-on/trace-off behavioral parity is asserted on the same real candidate input.
- Exact-head CI: Full Repository Regression run 51822097969 — 2503 passed, 1 skipped, 113 subtests passed; Universal Indicator Engine V1 run 51822097937 — PASS; Native OHLCV Dashboard Single Path run 51822097964 — PASS; Native OHLCV Browser Render Smoke run 51822097939 — PASS.
- Audit doc updated at commit `60cf4f135978456a80105c042eddde24c683387b`.

Next priority: create a real `RANGE-VOLUME-PROFILE-01` Wave02 occurrence and prove the separate `range_signal` value-area cross-scan MANY path (ascending loop order), including truthful zero-iteration/short-circuit evidence, through the complete manifest → existing Reconciler → Journal v2 Validator. Then continue remaining unverified source branch/occurrence families. Do not duplicate the Reconciler or Writer; preserve source evidence and fail-closed tamper behavior.

Safety boundary unchanged: PR #750 stays Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission OFF. No merge, deployment, runtime/worker activation, production Journal append, sealed 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate untouched.
