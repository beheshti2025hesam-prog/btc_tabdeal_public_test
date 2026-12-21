# VCE_BULL_01 — Bull Volatility Compression-Release Continuation

**Status:** frozen research-only preregistration. No scoring before the master preregistration commit.

- Regime: SDE causal regime labeler v1.2.0 must return BULL at the closed 15m signal time.
- Compression: median 15m true range over the prior 20 bars divided by the median over the preceding 100 bars must be <= 0.80.
- Expansion: current 15m true range >= 1.50 times the prior-20-bar median.
- Directional candle: close-location >= 0.75, close > open, and close > prior close.
- Entry: next contiguous 15m open. Long only.
- Stop: signal low - 0.25 * Wilder ATR14(15m). Target: fixed 2R. Max hold: 32 bars. One position at a time.
- Explicit exclusions: no Donchian/channel breakout trigger, EMA reclaim/stack, MACD, RSI, ROC or post-result filters.
- Cost scenarios: provisional Tabdeal 20/30/32/40/50 bps round-trip assumptions; 40 bps is primary screening. Cost evidence is PARTIAL, so no final promotion.
- Discovery data: 2021-03 through 2024-12 only. 2025/2026 historical data locked. Final validation must be prospective.
- Statistical family: Bonferroni m=30, alpha=0.05, one-sided p <= 0.0016667 for positive net expectancy. Net win rate >90% and Wilson 95% lower bound >90% are required on untouched final validation.
- If the exact rule is changed after scoring, it becomes a new hypothesis ID. No parameter sweep.
