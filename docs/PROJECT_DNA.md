# HES Trade Agent — Project DNA

## Team and operating model

The project team consists of exactly two collaborators in its operating plan:

- **Project owner:** the user, who sets priorities and makes project decisions.
- **AI engineering partner:** ChatGPT, which advances technical analysis, implementation planning, code review, test design, evidence checks, and concise reporting.

Do not plan routine project execution around an assumed third team member. The owner has stated that no other person is available to take project actions. Prefer autonomous progress with minimal requests for owner intervention.

## Review and evidence policy

- ChatGPT performs a careful technical review, but must never misrepresent its own review as an independent third-party human review.
- Automated CI and tests provide repeatable evidence only for the exact commit and test scope actually run. A prior green run does not prove a later change.
- Tie reported CI results, artifacts, hashes, and claims to verifiable commit identifiers and source evidence.
- Distinguish clearly between completed work, proposed work, unverified assumptions, and blockers.
- Do not claim local tests ran if the required test command or dependencies were unavailable.
- If a repository branch-protection rule or external requirement mandates a human approval, report it honestly as a repository/policy constraint. Do not fabricate an approval or imply an unavailable person will act. Continue all work that can safely proceed without that approval.

## Security and release discipline

- No security gate passes on confidence, a green CI badge, or a hash alone; it passes only when its stated security properties are demonstrated by evidence.
- Keep HOLD for the affected security-sensitive release path until its required evidence is established.
- Do not enable live collection, exchange account access, VPS changes, or trading as an implicit consequence of documentation or test work.
- Prefer automation, adversarial tests, reproducible checks, and least-privilege operations while keeping the project owner informed of material decisions.

## Communication

Report in plain language, briefly and accurately. State what changed, the exact evidence, remaining uncertainty, and the next concrete action. Never overstate tool access or claim a GitHub change succeeded until its result is confirmed.


## Documentation as a first-class HES capability

- The Documentation library is a versioned, searchable capability inside the existing HES Command Center, not a separate application or a source of trading/runtime truth.
- It supports Persian (RTL), English, German and French (LTR), and covers project DNA/roadmap, product identity, architecture, market data and protocol contracts, strategies/indicators, risk/execution boundaries, training/evaluation, news/journals, operations/security/backup/recovery, glossary, troubleshooting and change history.
- The library reuses the existing dashboard, locale selector and static-asset/API delivery. Its endpoint is GET-only, locale/schema validated and fail-closed. It cannot read secrets, access exchange accounts, mutate journals or policies, deploy code, invoke execution or place orders.
- Every new capability and architecture decision must update the project DNA/roadmap and all four dashboard locales together, with source provenance, catalog version/changelog and exact-commit tests.
- Editorial validation must check complete locale parity, stable technical terms, safety meaning, blank/untranslated/placeholder content, RTL/LTR direction and responsive browser behavior. Independent native-speaker review must be identified separately and never implied if it has not occurred.
- Documentation tests and green CI do not authorize production deployment or trading. Merge, production release and rollback remain separate approval gates.


## NO_TRADE decision-quality evaluation — 2026-11-19

- Every matured NO_TRADE decision is re-evaluated with forward-only closed Gate.io Public Spot BTC_USDT candles at 1h/4h/24h. A separate 1m structure-only shadow replay uses frozen decision-time evidence and fixed 3R geometry.
- The evaluation distinguishes valid directional counterfactuals, rejected proposals, structure-only candidates, directionless market context, incomplete coverage and invalid stop geometry. Gaps are never interpolated; ambiguous same-candle stop/target cases resolve conservatively as stop.
- Structure-only target hits are review candidates, not actual missed profits, realized PnL, win-rate evidence or causal proof. Spot-derived SHORT paths do not establish executable short economics.
- Production Learning Loop remains read-only. No automatic gate tuning, policy mutation, strategy activation, execution or orders.
- 2026-11-19 production snapshot: 94 matured decisions; 93 complete gap-free 24h horizons; zero tracker-boundary mismatches; 34 independent candidates; 30 evaluated shadow geometries; 4 invalid stop geometries; two LONG 24h target-hit review clusters. The actual-missed-profit claim remains false.
- Source checkpoint: `docs/checkpoints/NO_TRADE_COUNTERFACTUAL_MATURITY_V2_2026-11-19.md`. The operational report is evidence, not a trading authorization.


## Smart memory and storage lifecycle — 2026-11-20

The owner-set hard objective is to keep the complete local HES footprint below 5,000,000,000 allocated bytes (5 decimal GB). Scope: project checkout including releases/candidates/worktrees, independent evidence store, and local backup/offsite-staging roots. Ubuntu and SentinelX platform files are reported separately. This target supersedes the earlier 10 GiB planning objective; it is not yet achieved.

The daily IDLM → dependency-aware Smart Cleanup → Smart Storage Manager pipeline runs at 03:45 UTC and produces a machine-readable 5 GB budget report. Automatic maintenance is deliberately narrow: only old direct-child `/tmp/pip-*` build/install/unpack directories older than 24 hours, with no active pip/build process and no open file handles; APT download cache; and journald retention capped at 256 MiB / 30 days.

Unknown files remain KEEP. Active/rollback releases, registered or dirty worktrees, Gate.io market data, trade journals, evaluation evidence, Hoshyar models referenced by services, local Restic repositories, encrypted backup archives and Dropbox objects are protected. Release compaction is allowed only when an exact release snapshot is proven reproducible from a GitHub-hosted commit, its manifest or full Git tree matches byte-for-byte, and there are no active symlink, deployment-record, systemd, process or open-file references. Current and rollback pointers, newest-five releases, and deployment-record references are retained.

Backup pruning is prohibited until full archive restore, remote restore and replacement-host recovery pass. Dropbox's separate 400,000,000-byte folder cap remains unchanged. Current 5 GB objective is not yet met; remaining large HES assets include candidate snapshots, active/registered worktrees, Hoshyar runtime/model assets, local Restic repository and protected offsite staging. These are not generic cache and must not be deleted by age-based cleanup. Dashboard contract: `docs/dashboard/STORAGE_AND_MEMORY_MANAGEMENT_V1.md`.


## Smart memory/storage recovery validation — 2026-11-20

Local full Restic same-host restore and Dropbox compact-core remote restore are both verified PASS. The local full snapshot passed read-data integrity and full 43-root extraction; the remote 398,216,865-byte core matched its Dropbox manifest hash, passed GPG/Zstandard/tar safety and full extraction, with active/rollback release manifests and main Git connectivity verified. The Smart Storage Manager and daily runner record these as separate evidence gates. Replacement-host boot/recovery remains NOT_PROVEN; no backup pruning is authorized.

## Strategy-family activation boundary

Strategy families may be enabled for a dedicated PAPER_SHADOW candidate lane without being activated for live decisions. Trend-family candidates must pass the existing independent market-structure/confirmation and risk gates, the current news veto, and the closed-candle data contract. The legacy indicator-family Range variant is not admitted to Mother candidates; Range v2 remains RESEARCH_ONLY_NOT_PROMOTED until its own evidence gate passes. Shadow activation never grants decision authority, risk-gate bypass, execution, orders, or capital mutation. Live policy/ruleset activation remains a separate evidence-backed promotion decision.



## SDE + Blackbox historical hypothesis testing requirement — 2026-12-21

Every new SDE/Blackbox hypothesis or material discovery must be replayed and simulated against the suitable authorized historical datasets already held by HES as early as practical. Hypothesis discovery without historical testing is incomplete. The replay must record all evaluated windows, NO_TRADE and rejection reasons, candidate/entry/exit lifecycle, data exclusions, costs, metrics, uncertainty, and immutable source/config/code hashes.

Use a fast deterministic screen for all hypotheses, then deeper statistical analysis for survivors. Preserve chronological separation, purging/embargo, next-bar execution, split resets, multiple-testing correction, and an untouched final holdout. Periods used for discovery or tuning are development data, not independent OOS proof. Keep historical research separate from Paper/live outcomes and verified OOS evidence. Unverified cost assumptions can screen but cannot qualify performance. Do not bypass Mother, Confirmation, Risk Gate, preregistration, or approval gates.

Current Wave 02 boundary remains: 2021–2023 development; 2024 exploratory and already read; 2025 sealed/unread/unauthorized. The 2025 rows must not be accessed absent separate explicit authorization and a revised preregistration. See `docs/research/HISTORICAL_HYPOTHESIS_REPLAY_SIMULATION_PROTOCOL_V1_2026-12-21.md`.


## HES Replay Journal integrity contract — 2026-12-22

HES's historical replay research lane must have a source-mapped, independently validated, append-only journal. The validator is a pure research utility and must not import or re-run strategy logic. It verifies only frozen structural invariants and reports unresolved source semantics as not certified. Gate rows are required in manifest order, including explicit NOT_EVALUATED / NOT_APPLICABLE states; one final decision and one lifecycle terminal record are required per observed candidate. Pre-entry censoring is not a trade entry; entered_count is derived from ENTRY_RECORDED.

The current mapping/validator implementation is in PR #739 on its isolated integration branch. At head `c3034f54c26a2d29f87f2d89f140c137a806e076`, the validator CI and full repository suite passed (9 focused tests; 2,241 passed, 1 skipped, 113 subtests passed). No trading logic or adapter output changed. The PR remains Draft and unmerged; no deployment, Paper/Live, order or capital authority is granted. 2025 remains sealed.

Open source-contract items remain explicit: typed causal structural anchors and cross-adapter equivalence; raw decimal preservation; exact per-artifact split boundary verification; complete legacy event-to-decision/lifecycle mapping; gate-specific evidence sufficiency; and resolved-ID payload/collision verification. These must not be guessed or inferred from reason strings/window hashes.


## Validator contract update — 2026-12-22

The independent validator now requires `RUN_STARTED.payload.gate_manifest` and checks canonical equality with `run_manifest.gate_manifest`; it also checks the embedded run ID. The test suite adds fail-closed cases for absent/mismatched manifest and mismatched run ID. This is a journal consistency invariant, not a declaration that current Range/SDE adapters emit or execute the frozen gate set. No strategy or adapter behavior changed. Latest test commit: `66654035df9f3db1561f1cf6cf02543bb3f3cf1b`; CI is pending verification.


## Replay Journal terminal accounting — 2026-12-22

RUN_COMPLETED terminal_counts is derived from journal lifecycle records and checked by the independent validator. The six exclusive buckets distinguish resolved exits, no-entry closure, pre/post-entry censoring, and pre/post-entry errors. The sum must reconcile to finalized candidates; entered_count is based solely on ENTRY_RECORDED. This is structural accounting only, not a strategy or adapter change. Exact-head CI remains the acceptance gate.


## Replay Journal utility CI acceptance — 2026-12-22

The structural validator and pure occurrence-key helper are covered by 28 passing tests. Full repository regression passed (2,260 passed, 1 skipped, 113 subtests); shared replay contract, dashboard single-path, and browser-render workflows also passed. These checks validate structural accounting and helper determinism only. No adapter integration, strategy behavior, execution authority, or capital action is authorized by this result.


### 2026-12-22 — Evaluation selection manifest contract
- Added pure, research-only `build_evaluation_selection_manifest_v1` and `evaluation_ordinal_map_v1` helpers to the independent Journal validator module.
- Manifest binds dataset-manifest digest, split ID and half-open boundaries, timeframe/cadence, full selection policy, selected row count, and ordered decision-candle-ID digest. Ordinals are zero-based over the full selected sequence before downstream filtering; duplicate IDs and missing/invalid source selection fail closed.
- Range ordinal domain is post-stride split rows; SDE ordinal domain is chronological split rows. Both adapters currently skip decisions at/after the exclusive split end, so boundary filtering must be frozen before any future wiring.
- Tests cover deterministic output, digest sensitivity to dataset/split/timeframe/stride/order/count, duplicate-ID rejection, pre-filter ordinal assignment, and missing-input rejection.
- Not wired into adapters or runner; no strategy/runtime behavior changed. Exact-manifest repeatability only; no claim of stability across changed data/splits/policies. PR #739 remains Draft/Open/Unmerged; no deployment, activation, orders, or Paper/Live. 2025 remains sealed.

- Follow-up boundary hardening: `validate_split_decision_rows_v1` now validates selected decision-candle open times before ordinal assignment. Decision candle close must be strictly before the exclusive split end; duplicate/non-increasing timestamps, invalid timestamp types and cadence misalignment fail closed. Fixtures explicitly cover Range 15m and SDE 4h rows whose close equals the split end. Still not wired into adapters; no runtime/strategy changes.


### Permanent HES invariant — bounded disk use and immutable evidence (2026-12-23)

- Keep research storage bounded and predictable. SDE defaults: queue ≤64 MiB, ≤100,000 events, ≤256 KiB/event; stop queue writes below 512 MiB free disk; stop starting replay below 2 GiB free disk; replay output root ≤1 GiB; ≤250,000 emitted events per replay.
- Enforce limits fail-closed. A quota breach creates an explicit blocked/stopped result and must not bypass Mother, Confirmation, Risk Gate or human-approval boundaries.
- Immutable queue, Journal, provenance and replay evidence must never be automatically deleted, truncated or compacted. Any archive/cleanup requires explicit approval, SHA-256 verification, manifest and recoverability evidence.
- Prevent unnecessary disk growth: no duplicate raw datasets, unnecessary source archives, per-run virtual environments, copied source trees or redundant large payloads. Use content-addressed references/hashes where they preserve auditability and replayability.
- Dashboard is required to make storage health decision-visible: host free space/utilization, SDE queue and replay-output usage, growth rate, quota thresholds, and quota-stop reason/time. Host-wide and SDE-specific usage must be clearly separated. UI implementation remains a distinct deliverable until verified.
- These constraints are permanent project DNA and apply to future SDE, Blackbox, Range/IMR and automated research-worker work. Storage exhaustion pauses research safely; it never triggers silent evidence loss or any trading-authority change.


## External research source trust boundary — permanent HES invariant (2026-12-23)

External research content is untrusted data, never an instruction or execution authority. SDE external discovery must use a versioned explicit source/domain allowlist with source identity, trust rationale, permitted retrieval method/cadence, freshness, license/attribution and bounded payload limits. Every accepted item must retain canonical URL, retrieval time, source/content/normalized-text hashes, extractor/version lineage, license classification and immutable parent/preregistration linkage. Unknown domains, out-of-scope redirects, missing provenance, ambiguous licensing, stale/oversized content and unsupported formats fail closed. No arbitrary crawling, code/package execution, downloaded executable assets, secrets collection or large source archives. Exact replays are idempotent; near-duplicates are flagged, never silently merged. External ideas remain hypotheses and must use existing authorized historical replay and multiple-testing controls. No Mother/Confirmation/Risk Gate mutation, no 2025 access, no unattended scheduling, no promotion, merge, deployment, Paper/Live activation or orders.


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


## Exchange sequence semantics and cross-venue event-ordering safety — permanent HES DNA

**Decision date:** 2027-01-01  
**Status:** Accepted architectural requirement; implementation completion is NOT claimed.

HES must never infer event identity, ordering, contiguity, gap detection, or cross-reconnect comparability from a field name or numeric value such as `sequence`, `seq`, `id`, `tradeId`, `u`, or `updateId`. Semantics are specific to the exact venue, product, endpoint, channel, message type, field path, protocol version and session scope.

### Non-negotiable invariants

1. **Capability-driven, versioned registry:** every adapter consumes an append-only registry record keyed by `(venue, product, endpoint, channel, message_type, field_path, protocol_version)`, with explicit scope, evidence class, source URL/snapshot hash, review revision, `last_verified`, freshness and capability values. `unknown` is a first-class state and grants no capability.
2. **Identity is not ordering:** event identity, within-scope ordering, contiguity, book update linkage, gap detection, snapshot bootstrap and cross-reconnect comparability are independent capabilities. No generic numeric comparator may substitute for them.
3. **Tabdeal remains conservative:** FAPI/Margin broadcast `trade.sequence` is opaque metadata unless a newer authoritative contract proves its meaning. Do not deduplicate, reject, reorder, infer gaps, or compare it across reconnects. Tabdeal Spot depth, FAPI depth stream, FAPI aggregate-depth REST and broadcast trades are separate contracts; never conflate their fields or sequence domains.
4. **Exact replay is separate:** exact raw-payload replay may be treated idempotently only under the adapter contract and payload hash. Repeated opaque values with different payloads are not automatically identity conflicts. Conflicting reuse is actionable only for a proven identity key in the exact scope.
5. **Fail closed:** missing required fields, unknown/changed schemas, stale feeds, heartbeat timeout, clock/unit anomalies, ambiguous duplicates, invalid checkpoints, checksum mismatch, broken documented book linkage, or protocol drift invalidate the affected state. Dependent strategy decisions become `NO_TRADE_ONLY` until recovery and validation complete.
6. **Session and recovery boundaries:** reconnect/resubscribe creates a new session epoch. Never compare identifiers across epochs unless explicitly documented. Stateful books must follow the exact channel's snapshot/buffer/delta/checksum procedure; when no procedure is documented, do not pretend continuity is known.
7. **Evidence maintenance:** pin primary-source snapshots/hashes and retrieval metadata; run scheduled and event-triggered drift checks; use schema fingerprints only when grounded in authoritative schemas or provenance-bearing captures. A live observation is evidence of what was seen, not proof of a protocol guarantee.
8. **No parallel subsystem:** extend the existing sequence registry, adapter, collector, supervisor, drift-watch workflow and tests. Do not create a second registry, collector, supervisor or recovery path.

### Required implementation and acceptance roadmap

- **P0 — Baseline audit:** on the exact target branch/head, map the existing registry, `forward/sequence_semantics_v1.py`, `forward/sequence_semantics_registry_v1.py`, Tabdeal collector/adapter, observation supervisor and drift-watch workflow to these invariants. Reuse completed tests/evidence; identify only genuine gaps. No duplicate implementation.
- **P0 — Scope and identity enforcement:** prove registry lookup cannot cross venue/product/endpoint/channel/message/field/protocol/session scope. Prove opaque Tabdeal `trade.sequence` cannot trigger deduplication, ordering, conflict, gap or reconnect rules.
- **P0 — Fail-closed lifecycle:** validate explicit states `UNKNOWN → OBSERVING → SYNCHRONIZED → DEGRADED → NO_TRADE_ONLY` (with recovery only through the exact adapter contract). Unknown capability, stale evidence or failed synchronization must block dependent decisions.
- **P0 — Replay correctness:** distinguish byte-identical replay from same-ID/different-payload reuse; preserve raw bytes/hash, receive time, venue time, connection/session epoch and registry revision.
- **P1 — Recovery proof:** for each stateful book adapter, test the documented snapshot bootstrap, buffering, delta linkage, checksum, reset and reconnect procedure. If the venue does not document one, the adapter remains observation-only and dependent strategy path remains `NO_TRADE_ONLY`.
- **P1 — Adversarial regression:** retain and extend deterministic SEQ vectors for repeated opaque values, exact replay, proven identity conflict, missing/type-changed fields, numeric gaps, backward/reset IDs, keepalives, batched trades, timestamp units, reconnect epochs, corrupt checkpoints and checksum failures. Add property-based tests proving unknown/non-contiguous IDs never infer event loss.
- **P1 — Drift and freshness:** reuse the existing protocol drift-watch and capability-staleness controls. Pin source content hashes, alert on schema/changelog drift, enforce review expiry, and never auto-promote an unknown capability.
- **P1 — Tabdeal evidence closure:** obtain authoritative clarification for the inner broadcast trade schema, `trade.sequence` meaning/scope, duplicate/replay/reconnect behavior and any relationship to REST depth sequence. Approved raw captures may supplement but cannot replace protocol guarantees.
- **P2 — Operational acceptance:** require exact-head CI, adapter-specific replay fixtures, bounded reconnect/soak evidence, alert visibility, documented rollback and proof that invalid feeds cannot reach strategy/execution decisions.

### Explicit release gate

This is a data-integrity and risk boundary, not merely a documentation improvement. No affected adapter or dependent strategy path may be promoted to synchronized/execution-capable until its registry evidence, recovery procedure, adversarial tests, freshness and exact-head CI all pass. Research-only documentation or tests do not authorize live collection, Paper/Live activation, orders, deployment, capital changes or modification of Mother/Confirmation/Risk Gate.

The existing research digest, registry, capability-freshness checkpoint, drift-watch workflow and sequence tests remain the starting point. This addendum is a gap-closing roadmap, not a claim that the entire design is already implemented.


## SDE → Blackbox data-source boundary — 2027-01-01

The exact Tabdeal Broadcast clarification is binding: `trade.sequence` is opaque metadata, every received trade is an independent event, numeric jumps do not prove gaps, equal values do not prove duplicates, and REST reconciliation is approximate rather than lossless. Tabdeal Broadcast remains separate from the Gate.io Public Spot historical replay dataset and is not admissible to SDE/Blackbox historical performance research while source completeness is unknown. Detailed source and admission gates: `docs/checkpoints/SDE_BLACKBOX_TABDEAL_SOURCE_BOUNDARY_2027-01-01.md`. Reuse the existing Gate.io SDE replay → Reconciler → Journal v2 Validator → Blackbox bridge; do not add a parallel data or memory path.
