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
