# SDE Cost Evidence — Reuse Audit and Scope Correction

**Date:** 2026-12-23  
**Status:** SUPERSEDED EXPLORATION / DO NOT IMPLEMENT A SECOND ESTIMATOR  
**SDE branch:** `research/sde-strategy-research-evolution-v1-20261223`

## Finding that changes the implementation path

Before proceeding with the exploratory Gate historical-archive prototype, an audit found that the project already has the approved cost-evidence workstream:

- PR #746: Gate.io execution-cost provenance contract.
- PR #747: product-specific Gate.io public-book collector, append-only evidence journal, fixed 28-day 60-second collection, atomic audit snapshots, and report-only BULL/BEAR/RANGE attribution.
- Existing Tabdeal FAPI book-cost and fee-reconciliation modules remain venue-specific and must not be relabelled as Gate.io evidence.
- The approved contract explicitly says to reuse the existing read-only book-cost adapter and validation rules; do not create a second estimator.

The contract also fixes an essential scope distinction:
- Gate.io Public Spot BTC_USDT is the analysis-data source.
- The currently documented expected execution scope is Tabdeal Perpetual Futures BTC_USDT.
- Gate.io Spot/Futures public-book observations cannot satisfy the Tabdeal execution-cost verifier.

Therefore the historical Gate archive parser prototype explored in this SDE branch was **not adopted**. Its module, tests, design spec and implementation plan were removed from the current PR tree. The temporary source archives were deleted and no raw archive was committed or retained. The exploration must not be treated as realized execution-cost evidence.

## Canonical cost-evidence workstream status

The original 28-day collector remains the single foreground process in its isolated worktree. It was not restarted, duplicated, moved into a service, or replaced.

Latest verified point-in-time state (2026-12-23 20:30 UTC):
- Run ID: `f207a906e163895c8fb321c5567b1307a4b859a4c0c378758bac3aff4abce913`.
- Window: 2026-12-23 09:34 UTC to 2027-01-20 09:34 UTC; 60-second cadence; 40,320 slots per product.
- Audit: PASS; 1,318 journal events = 1,314 scheduled product-slot events + 4 manual smoke rows (excluded from coverage).
- Spot: 657 recorded slots, 630 valid timestamped observations, 13 fetch failures, 11 missed slots, 3 stale timestamps.
- USDT Futures: 657 recorded slots, 638 valid timestamped observations, 8 fetch failures, 11 missed slots.
- Overall valid coverage: 1,268 / 80,640 = 1.5724%; scheduled coverage: 1,314 / 80,640 = 1.6295%. Status remains IN_PROGRESS / INSUFFICIENT_EVIDENCE; 95% overall and 90% per-product thresholds are not met.
- Scheduled journal SHA-256: `6e037819401d0d5c50b4ed658038af3328b1216890640c6fa1a58620325faf52`.
- Audit snapshot canonical SHA-256: `c9cd32e58e1e62c74b69f00da176d6b5aff68ba5f9574647d6d0e3e4bbb38e6d`.

The idempotent report-only attribution processor appended 468 new events; 578 attribution events now exist:
- BEAR: 215 Spot spread snapshots; P50 0.021169 bps, P95 0.021338 bps.
- RANGE: 362 Spot spread snapshots; P50 0.021319 bps, P95 0.129420 bps.
- BULL: 0 attributed samples.
- 56 valid Spot observations remain unattributed because no matching regime snapshot exists.

These are descriptive Gate.io Spot spread observations only. They are not actual fills, not realized slippage, not Tabdeal Perpetual Futures costs, and not net-performance evidence. No candidate, strategy rule, Mother decision, Confirmation Gate, Risk Gate or execution permission was changed.

## Remaining cost blockers

- Finish the already-running 28-day collection and meet the predeclared coverage thresholds.
- Obtain authoritative account/product-specific fee evidence through the approved secure boundary or a suitably masked export; no API key or secret may be pasted into ChatGPT or committed.
- Obtain matched authorized fill/arrival evidence before claiming realized slippage.
- Verify funding and all other material product charges for the exact execution product.
- Keep Gate.io market-data evidence separate from the Tabdeal Perpetual Futures execution-cost scope.
- Preserve the frozen 32 bps historical stress assumption as unverified; do not rescore or select a cheaper scenario based on outcomes.

## SDE outcome status and next priority

The frozen Wave02 review already evaluated BULL, BEAR and RANGE under the preregistered 20/30/32/40/50 bps sensitivity scenarios. No hypothesis was accepted; all six cohorts remain underpowered and the 2024 exploratory split does not validate the development results. Do not repeat the review, tune thresholds, or reinterpret the three BEAR exploratory wins as a stable edge.

The next SDE priority after this reuse/scope audit is the independent anti-overfitting review of the frozen outcomes and journals, while the existing 28-day collector continues in the background. Any future rescore must use a new immutable run and the exact verified execution-cost scope; 2025 remains sealed.

## Safety and change record

- No 2025 data read.
- No private account endpoint, credential, balance or fill data accessed.
- No production journal append, Blackbox production append, scheduler/service installation, deployment, release-pointer change, order or Paper/Live activation.
- PR #750 remains Draft/Open/Unmerged.
- The historical archive prototype was deliberately removed from the current PR tree to prevent a duplicate estimator and an execution-scope mismatch.
