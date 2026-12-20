# RANGE-STRUCTURE-01 — Failed Midpoint Acceptance Rotation

**Status:** PREREGISTERED BEFORE OUTCOME SCORING. Research only.
**Freeze date:** 2026-12-20 UTC.
**Intended regime:** RANGE only.
**Direction:** LONG and SHORT, evaluated separately and together.

## Research question

In a 4h Range regime, does failure to sustain acceptance beyond the range midpoint create a measurable rotation toward the opposite quartile, distinct from edge sweeps, Bollinger re-entry and generic mean reversion?

This hypothesis trades failed acceptance around the range midpoint, not a liquidity sweep at the outer boundary.

## Frozen signal

At the close of each 15m candle (t):

1. The latest fully closed 4h regime label at or before the 15m signal close must be RANGE under SDE-REGIME-02 V2.
2. Use the same trailing 55 fully closed 4h bars that generated the regime label. Define range high as the maximum high, range low as the minimum low, midpoint (M=(H+L)/2), upper target (Q_U=L+0.75(H-L)), and lower target (Q_L=L+0.25(H-L)). These values are known at the decision timestamp.
3. SHORT failed acceptance: within the eight fully closed 15m bars ending at (t), there must be a crossing close from at-or-below (M) to above (M), followed by at least two consecutive closes above (M); candle (t-1) closes above (M), and signal candle (t) closes below (M).
4. LONG failed acceptance is the exact mirror: a crossing from at-or-above (M) to below (M), at least two consecutive closes below (M), candle (t-1) closes below (M), and signal candle (t) closes above (M).
5. For SHORT, stop is the maximum high from the first qualifying crossing candle through signal candle (t), plus 0.10 × Wilder ATR(14) computed causally through (t); target is (Q_L).
6. For LONG, stop is the minimum low from the first qualifying crossing candle through signal candle (t), minus 0.10 × Wilder ATR(14); target is (Q_U).
7. Enter at the next contiguous 15m open. Target must be strictly beyond entry in the intended direction and stop geometry must be valid; otherwise reject.
8. If multiple qualifying crossings exist in the eight-bar window, use the most recent crossing that has the required two-bar acceptance sequence. No alternative midpoint, lookback, target or stop is allowed.

No Bollinger bands, VWAP, EMA, RSI, MACD, volume spike, news, edge sweep or discretionary filter is allowed.

## Costs, outcomes and acceptance

## Shared frozen evaluation contract

- Historical reference: Gate.io Spot BTC_USDT, 15m OHLCV; regime context: the frozen SDE-REGIME-02 V2 4h labels.
- Regime labels are computed causally from the 55 fully closed 4h candles ending at the latest 4h close not later than the 15m signal close.
- Discovery/development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC. This period is already used by other HES studies and is not pristine OOS.
- Hypothesis-specific final check: 2025-01-01 through 2025-12-31 UTC, at most once, only after the rule, evaluator, tests, costs and acceptance criteria are frozen and both earlier splits meet the sample/statistical gate. 2025 is not a globally pristine holdout.
- Every split starts flat. No trade may enter in one split and resolve in another; unresolved positions at split boundary are censored.
- Signal is evaluated only after a fully closed 15m candle. Entry is the next contiguous 15m open; no same-close fills. If next open has already crossed stop or target, reject entry.
- One open position at a time per hypothesis; chronological non-overlap is applied after constructing eligible events.
- Stops are checked before targets on an OHLC candle (STOP_FIRST). Stop gaps fill at the adverse candle open; target gaps fill at target price with no favorable improvement. Missing next bars are NO_TRADE.
- Maximum holding period: 48 closed 15m bars after entry; time exit at the 48th bar close.
- Primary cost stress: 32 bps round trip (11 bps fee + 5 bps slippage per side), explicitly unverified. Also report 20, 30, 40 and 50 bps scenarios. Do not call assumed slippage measured execution cost.
- Baseline is 1x notional. No 15x/20x results are authorized by this Spot replay; leverage requires a separate validated mark-price, margin-tier, liquidation, fee and fill model.
- Report gross/net win rate, resolved independent N, direction, gross/net mean R, net PF, R drawdown diagnostic, worst trade, Wilson 95% win-rate interval, calendar-month block-bootstrap interval for mean net R, event funnel and all rejection/censor/overlap reasons.
- Bootstrap: 5,000 calendar-month cluster replicates, deterministic seed 20261220. For this three-hypothesis wave, report one-sided bootstrap p-values and apply Holm-Bonferroni family-wise correction at alpha 0.05. Preserve every tested hypothesis, including failures.
- Initial evidence gate per split: at least 100 independent resolved positions, positive mean net R, net PF > 1, and positive lower bound of the 95% month-block bootstrap CI. A wave hypothesis must also pass Holm-adjusted significance. Win rate is reported with uncertainty; it is not optimized independently of payoff and tail loss.
- If a split is underpowered or any gate fails, mark INSUFFICIENT_EVIDENCE or REJECT and do not loosen rules. The 2025 one-time check is not run if either earlier split fails.
- All SIGNAL, NO_TRADE, REJECTED, ENTRY, OVERLAP_EXCLUDED, RESOLVED and CENSORED events must be retained in append-only research ledgers with hypothesis, preregistration, evaluator, data-manifest, candle-slice and regime-policy hashes.
- These are frozen research hypotheses, not production strategies. No production imports, Mother authority, Risk Gate changes, Journal mutation, Paper activation, execution, deployment or orders.

