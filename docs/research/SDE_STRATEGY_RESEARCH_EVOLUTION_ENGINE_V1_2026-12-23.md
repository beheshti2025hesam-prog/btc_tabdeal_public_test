# SDE Strategy Research & Evolution Engine v1

Status: isolated research implementation on Draft PR; no merge/deploy/activation.

## One bidirectional lifecycle

1. Intake: manual user hypothesis, trusted external discovery, internal market/feature discovery, and Blackbox feedback all enter one schema.
2. Freeze: validate adapter allowlist, source hashes, label-free definition, parent lineage and multiple-testing family; compute immutable hypothesis and preregistration hashes.
3. Queue: append idempotent, fsync'd, hash-chained lifecycle events. Duplicate hypothesis hashes are not enqueued twice.
4. Replay: dispatch only through the existing shared historical replay adapters. The queue does not bypass dataset manifests, chronological splits, purge, sealed-period restrictions or replay authority flags.
5. Diagnose: retain event funnel outcomes, including NO_TRADE, REJECTED, CANDIDATE, ENTRY, RESOLVED, CENSORED and DATA_EXCLUDED, with reasons and source hashes.
6. Evolve: create bounded parameter variants as new immutable hypotheses linked to a parent. Never overwrite the parent, strategy source or previously tested definition.
7. Compare: Win Rate is reported, not optimized in isolation. Comparison requires sufficient resolved sample, verified costs, independent purged OOS, complete provenance, multiple-testing adjustment, positive net expectancy, PF above one and bounded drawdown.
8. Blackbox feedback: produce a hash-bound FAMILY_RESEARCH packet with RESEARCH_REFERENCE_ONLY; Blackbox may use it to formulate another hypothesis, but it is not Paper performance, training data or policy authority.

## Current implementation boundary

research/sde_strategy_research_cycle_v1.py provides unified MANUAL / AUTO_EXTERNAL / AUTO_MARKET / BLACKBOX_FEEDBACK intake, immutable preregistration and parent lineage, bounded Cartesian variants (maximum 256), process-locked append-only queue with idempotent enqueue and hash-chain verification, conservative evidence score and provenance-bound Blackbox research packet.

Internal Blackbox discovery batches can be frozen and enqueued through the same contract; a bridge converts a preregistered intake into the canonical shared-replay hypothesis schema and rejects SDE identifiers outside the frozen Wave02 registry. The queue dispatcher now invokes the canonical shared replay runner with caller-supplied authorized rows, manifest, splits and adapters; completed runs are skipped and interrupted runs resume through the shared runner's immutable/idempotent output. Discovery batches validate fully before any append. It deliberately does not schedule a daemon, fetch external sources, mark evidence as independently validated, or mutate Mother/Confirmation/Risk Gate. Remaining integration gates are trusted external-source ingestion, adapter-owned parameter consumption, production dataset loading and a separately authorized recurring runtime schedule.

## Safety and dataset policy

- 2021–2023 remains development history.
- 2024 has already been used as exploratory and is not independent OOS.
- 2025 Wave02 remains sealed/unread/unauthorized.
- No automatic strategy promotion, Mother/Confirmation/Risk policy mutation, Paper/Live activation, deployment or orders.
- A high in-sample win rate never overrides costs, expectancy, sample size, uncertainty, drawdown, regime stability or multiple-testing controls.

## Acceptance

- Manual and automatic intake produce the same frozen contract.
- Hypothesis and optimizer variants are immutable, content-addressed and traceable to parent/source hashes.
- Queue is idempotent, append-only and tamper-evident.
- Label leakage, invalid adapters, oversized grids and invalid metrics fail closed.
- A high Win Rate with negative expectancy is ineligible.
- Blackbox packets remain research-only and provenance-bound.
- Existing shared replay and journal validators remain the only route to historical event generation.


## Disk and artifact budget (added 2026-12-23)

SDE storage is bounded by fail-closed quotas; the engine does not silently prune immutable evidence:
- Queue JSONL: 64 MiB maximum, 100,000 events maximum, 256 KiB per event maximum.
- Queue writes stop when free disk space falls below 512 MiB.
- Historical replay dispatch stops before starting a new run when free space is below 2 GiB.
- SDE replay output root is capped at 1 GiB; reaching the cap completes and retains the current immutable run, then blocks the next run.
- Each replay is capped at 250,000 emitted events; exceeding the cap fails the hypothesis before the canonical replay ledger is written.
- Variant fan-out remains bounded at 256 hypotheses maximum (default 64).
- No raw market candles, downloaded source archives, duplicate datasets, per-run Python environments, or copied strategy source are persisted by this lifecycle.
- No automatic cleanup, truncation, compaction, or deletion of append-only queue/replay evidence. Any future retention/archive policy must be separately reviewed, content-hash verified, and explicitly approved.
- Quota errors are explicit and retryable after an approved archive/retention action.


## SDE replay → Blackbox durable reference writer (2026-12-23)

The bridge now includes `preview_sde_replay_experiences` and an explicitly gated `append_sde_replay_experiences` path for completed shared-replay runs. It verifies the report's canonical hash, the complete replay event hash chain, report/ledger event counts, run identity, SDE adapter identity and the 2021–2024 event-time boundary before creating compact references in the canonical Blackbox experience memory.

Every imported row is `FAMILY_RESEARCH`, with `training_eligible=false`, `provenance_complete=false`, `costs_verified=false`, and `net_r=null`. The complete event ledger remains the source of truth; Blackbox receives references, not duplicate raw replay payloads. Append requires explicit `confirm_research_only=True`, uses the existing locked/fsync/idempotent Blackbox writer, and rejects unsafe/symlinked paths or source overwrite. Replaying the same import yields exact replays rather than duplicate memory rows.

This closes the missing *writer primitive* for SDE shared-replay output. It does **not** yet install or enable an automatic recurring worker; scheduler/worker recovery, source discovery, adapter-owned optimizer parameter consumption, and independent validation remain separate acceptance gates.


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


## Shared replay → Blackbox bridge v2 — 2026-12-23

The canonical replay report now binds `dataset_identity` (venue, market, symbol, timeframe, timeframe_seconds) into immutable run material, `run_id` and report hash. The existing Blackbox bridge accepts only `sde_wave02_v2` and `blackbox_range_v2`; Wave02 remains 4h-only, while Range supports 15m/1h/4h with exact timeframe_seconds consistency.

Before preview or append, the bridge verifies the canonical run-ID binding, report hash, event hash chain/count, dataset identity, adapter allowlist, DEVELOPMENT/EXPLORATORY split roles and 2021–2024 bounds, event-to-split membership and event timestamps. Any 2025-touching split, out-of-range event, unsupported identity, unknown adapter, missing/raised authority flag or tampered report/ledger fails closed. Original event type and split role/ID are retained. NO_TRADE, REJECTED and DATA_EXCLUDED map to Blackbox NO_TRADE.

Every imported record remains FAMILY_RESEARCH only: research_eligible=false, training_eligible=false, matured=false, provenance_complete=false, costs_verified=false, net_r=null, and all decision/Mother/Confirmation/Risk-bypass/execution/order/Paper flags false. The record carries adapter, normalized dataset identity, run/hypothesis/split identity and event/manifest/report/hypothesis/source hashes. Persisted-memory audit enforces these constraints. Existing explicit opt-in, locked, fsync'd, idempotent Blackbox append is reused; no parallel Journal or automatic append is introduced.

Verification on exact code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`, using a temporary VPS source snapshot:
- Focused replay + Blackbox tests: 29 passed.
- Full repository regression: 2,389 passed, 1 skipped, 113 subtests passed (49.02s).
- No production Blackbox memory append, scheduler/worker activation, deployment, Mother/Confirmation/Risk Gate mutation, Paper/Live activation or orders. No 2025 data read.

### OpenAlex/Crossref retrieval clarification

A bounded, manual VPS verification did perform one live metadata-only GET against each approved provider through the adapter, then froze the responses into a temporary test queue and verified provenance/hash/idempotency. The temporary artifacts were deleted. This proves provider reachability and adapter contract only; it did **not** activate an HES runtime fetcher, persistent production Journal ingestion, crawler, worker or scheduler. Full text/abstract/PDF ingestion remains disabled; only approved bibliographic metadata is retained.


## Latest exact-head verification update — 2026-12-23

After adding a persisted Blackbox-memory audit test that rejects decision-authority escalation, the exact code/test HEAD is `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.
- Focused replay + Blackbox tests on VPS: **30 passed**.
- GitHub Actions Full Repository Regression #3411: **2,390 passed, 1 skipped, 113 subtests passed**.
- Dashboard Single Path #3664, Browser Render Smoke #3796 and Universal Indicator Engine #444: success.
- Prior independent VPS full regression on immediately previous code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`: **2,389 passed, 1 skipped, 113 subtests passed**.
- A repeat full-suite VPS snapshot attempt on `c2d2bb0` was cancelled because the temporary GitHub archive download stalled before pytest began; it was not a test failure. The exact-head GitHub full suite and exact-head VPS focused tests passed.
- Following commits are documentation/PR metadata only; no code or test changes after `c2d2bb0`.

PR #750 remains Draft/Open/Unmerged. No production Blackbox memory append, worker/scheduler activation, deployment, Mother/Confirmation/Risk Gate mutation, training/performance authority, Paper/Live activation, orders or 2025 access.
