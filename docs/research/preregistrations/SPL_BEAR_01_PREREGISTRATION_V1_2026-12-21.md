# SPL_BEAR_01 — Bear Structural Pullback Continuation

**Status:** frozen research-only preregistration. No scoring before the master preregistration commit.

- Regime: SDE causal regime labeler v1.2.0 must return BEAR at the closed 15m signal time.
- Use only confirmed 1h swing pivots: strict 2-left/2-right pivots, available only after both right-hand 1h candles close.
- Let H_prev/H_pullback be the latest two confirmed swing highs and L_prev/L_base the latest two confirmed swing lows. Require H_pullback after L_base, H_pullback below H_prev, and L_base below L_prev.
- Trigger: a closed 15m candle closes below L_base and below its own open.
- Entry: next contiguous 15m open. Short only.
- Stop: H_pullback + 0.25 * Wilder ATR14(1h). Target: fixed 2R. Max hold: 32 bars. One position at a time.
- Explicit exclusions: no EMA reclaim/pullback bands, Donchian/channel breakout, RSI, MACD, wick sweep or post-result filters.
- Cost scenarios: provisional Tabdeal 20/30/32/40/50 bps round-trip assumptions; 40 bps is primary screening. Cost evidence is PARTIAL, so no final promotion.
- Discovery data: 2021-03 through 2024-12 only. 2025/2026 historical data locked. Final validation must be prospective.
- Statistical family: Bonferroni m=30, alpha=0.05, one-sided p <= 0.0016667 for positive net expectancy. Net win rate >90% and Wilson 95% lower bound >90% are required on untouched final validation.
- If the exact rule is changed after scoring, it becomes a new hypothesis ID. No parameter sweep.
