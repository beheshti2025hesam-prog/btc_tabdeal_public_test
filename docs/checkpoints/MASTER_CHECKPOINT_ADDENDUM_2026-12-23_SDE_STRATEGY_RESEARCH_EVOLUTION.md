# Master Checkpoint Addendum — SDE Strategy Research & Evolution
**Recorded:** 2026-12-23  
**PR:** #750 — Draft/Open/Unmerged  
**Head:** `e9626fed394dcdfa98880d2c07d86cdd00f5d094` (latest docs/code head at checkpoint update)  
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
4. The canonical Blackbox memory writer is not yet updated by the packet function; packet generation is implemented, durable ingestion remains a separate integration.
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
