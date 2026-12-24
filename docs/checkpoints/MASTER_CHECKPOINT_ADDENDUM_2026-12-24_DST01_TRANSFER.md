# Master Checkpoint Addendum — DST-01 Recovery and Cross-Symbol Maturity

**Checkpoint:** 2026-12-24 UTC  
**Scope:** Research-only DST-01 / SDE adapter maturation.  
**No production authority change.**

## Recovery result

- Recovered the exact DST-01 source branch `research/donchian-swing-trend-v1-20261220`, HEAD `cad54b015fed1c469c6ff9998b4140dc3b94cbd4`, and source PR #710.
- PR #710 remains Draft/Open/Unmerged. Its exact-head research workflow and three other observed workflows completed successfully (4/4).
- Original source files: `scripts/run_dst01_donchian_swing_trend_v1.py`, its tests, preregistration and aggregate result reports.
- Static audit found the original runner hashes and loads the complete 2021–2025 BTC archive, writes only aggregate statistics, and does not create per-event journal evidence. It must not be rerun under the sealed-2025 boundary.
- Original BTC hypothesis results remain unchanged and unpromoted. No rescoring occurred.

## Isolated implementation

- New isolated worktree/branch: `research/dst01-maturity-isolated-20261224`.
- Base HEAD is exact PR #750 HEAD `30d07a2c20b14ceeaab4c03f5d8d6a14479e5193`.
- PR #750 exact-head worktree remains clean and unchanged.
- Added `research/dst01_donchian_trend_adapter_v1.py`, registered it with the shared historical replay and SDE intake contracts, and explicitly gave it no optimizer parameter axes.
- The adapter uses only caller-supplied closed 4h rows; records Candidate, Entry, NO_TRADE, Rejected, Window Evaluated, Resolved and Censored events; preserves frozen Donchian55 / ATR20 / 2x stop / Donchian20 / STOP_FIRST semantics; and delegates immutable hash-chained persistence to the existing shared replay engine.
- Added a preregistered 14-symbol non-BTC cross-sectional transfer screen for 2023 Development and 2024 Exploratory. This is not pristine temporal OOS and cannot establish verified execution economics.
- Added a runner that verifies all 336 compressed 4h source partitions and exact 61,404-row universe before replay. It requires the frozen manifest and preregistration hashes and fails closed on unexpected months, symbols, gaps, duplicates, row counts, or 2025 seal metadata.
- The runner has no 2025 file path or 2025 scoring split. 2025 data is not downloaded, opened, read, hashed, scored, or inferred.
- The runner uses one per-symbol ledger from the existing shared replay engine; no parallel Journal is introduced.

## Evidence to date

- 189/189 `tests/research` tests passed after the DST-01 additions.
- The 14-symbol source preflight passed: 336 compressed files verified; 61,404 4h rows; 14 symbols; source manifest and subset hashes matched; manifest explicitly states `NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ` for 2025.
- Full repository regression passed: 2,403 passed, 1 skipped, 113 subtests passed (59.95 seconds).
- Cross-symbol replay/scoring has not yet been run. Preregistration exists before any scoring; the replay is gated on successful full regression and exact source preflight.

## Frozen acceptance and limits

- Minimum 100 resolved trades, 30 LONG and 30 SHORT, at least 10 of 14 symbols with at least 10 resolved trades each.
- At 32 bps assumed round-trip costs: pooled mean net R > 0, net PF > 1, monthly-block bootstrap 95% CI lower bound > 0; both 2023 and 2024 split mean net R and PF must remain positive.
- All symbols and zero-yield cohorts remain visible. No post-result symbol removal, parameter tuning, threshold changes, or cost-model optimization.
- Even a screen pass remains research-only: Gate.io Spot is a price proxy, costs are unverified, funding/borrow/futures effects are not modeled, and no Paper/Live authority is granted.

## Safety state

No merge to main, deployment, order activation, Paper activation, Mother/Confirmation/Risk Gate modification, production strategy modification, collector change, or live order. Existing production checkout and unrelated dirty worktrees are preserved. No historical 2025 data was accessed.

## Final cross-symbol result and aggregation correction — 2026-12-24

- Final code head: `3f0a80bf90733403645529b266032417491577f3`; PR #764 exact-head research workflow run #5 succeeded. Full repository regression: **2,405 passed, 1 skipped, 113 subtests passed**. Full research tests: **191 passed**.
- The preregistered 14-symbol replay completed: 61,404 rows, 336 compressed files, 61,954 journal events, 14/14 event chains independently verified. 898 resolved trades: 434 in 2023 Development, 464 in 2024 Exploratory; 507 LONG / 391 SHORT.
- Initial aggregate V1 report contained a pooled-cohort selector defect (the all-period cohort was filtered by a split ID that does not exist). V1 was preserved and hash-verified, not deleted or overwritten. Corrected V2 aggregation reused all 14 existing per-symbol ledgers idempotently and references V1's SHA-256 as superseded. No ledger was rewritten.
- Correct V2 at assumed 32 bps: pooled mean net R `+0.2478349`, Net PF `1.33794`, N=898, but month-block 95% CI `[-0.21544, +0.83231]` crosses zero. 2023 mean net R `+0.16901`, PF `1.21696`; 2024 mean net R `+0.32156`, PF `1.46555`; both split CIs also cross zero. All count/breadth gates pass (14/14 symbols >=10 trades), but the statistical acceptance gate fails.
- Post-hoc descriptive month diagnostic (not used to tune or change acceptance): 8/24 positive months, 16/24 negative; median monthly mean net R `-0.26943`. Cross-symbol means are heterogeneous (9 positive, 5 negative); no symbol was removed.
- Corrected aggregate report SHA-256: `9ba6040eea3afa653f150984ea2e5b66558bf1a6e93feea99b82212ec80c97d5`; monthly diagnostic SHA-256: `361b134cbf6f2917e2040515099ba9772ad3aabff326b15499af73386d864cb8`.
- Decision: `INSUFFICIENT_EVIDENCE_OR_REJECT`; DST-01 remains research-only. Do not tune on this sample, select positive symbols/months, or promote to Paper/Live. Next valid evidence requires a separately preregistered temporally fresh forward window and independently measured execution costs.
- No 2025 data was accessed. No BTC source rows were loaded in this transfer screen. No Mother/Confirmation/Risk Gate, production strategy, Collector, Paper or Live changes; no deployment, merge to main or orders.
- Fresh-data availability check: no 14-symbol 4h 2026 temporal dataset was found in the existing research/forward data inventory. The existing recovery artifact is BTC_USDT 1m only, 24h (1,440 new closed candles, 2026-12-20 to 2026-12-21); insufficient for a 14-symbol 4h temporal validation. It was inspected read-only and not extended or modified. No duplicate/new Collector was created.
