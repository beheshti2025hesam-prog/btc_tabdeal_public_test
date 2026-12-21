# RCL_RANGE_01 — Range Close-Location Edge Rejection

**Status:** frozen research-only preregistration; high overlap risk. No scoring before the master preregistration commit.

- Regime: SDE causal regime labeler v1.2.0 must return RANGE at the closed 15m signal time.
- Range: last 20 fully closed 1h candles; range width / Wilder ATR14(1h) must be between 2.0 and 8.0.
- Upper-edge short: signal high is at/just inside the upper boundary (0 to 0.15 * ATR14(15m) below it), never above it; close is at least 0.10 * ATR14 inside the boundary; close-location <= 0.25.
- Lower-edge long: signal low is at/just inside the lower boundary (0 to 0.15 * ATR14(15m) above it), never below it; close is at least 0.10 * ATR14 inside the boundary; close-location >= 0.75.
- Entry: next contiguous 15m open. Stop: signal extreme +/- 0.25 * ATR14(15m). Target: 1h range midpoint; no trade if midpoint is not favourable from entry. Max hold: 32 bars. One position at a time.
- Explicit exclusions: no Bollinger re-entry, no wick sweep/reclaim, no RSI/MFI reversal and no Range V2 two-sided sweep/reclaim. If any of those becomes necessary, reject this as a duplicate.
- Cost scenarios: provisional Tabdeal 20/30/32/40/50 bps round-trip assumptions; 40 bps is primary screening. Cost evidence is PARTIAL, so no final promotion.
- Discovery data: 2021-03 through 2024-12 only. 2025/2026 historical data locked. Final validation must be prospective.
- Statistical family: Bonferroni m=30, alpha=0.05, one-sided p <= 0.0016667 for positive net expectancy. Net win rate >90% and Wilson 95% lower bound >90% are required on untouched final validation.
- If the exact rule is changed after scoring, it becomes a new hypothesis ID. No parameter sweep.
