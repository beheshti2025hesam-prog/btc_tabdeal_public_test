# BEAR-VOLATILITY-01 — Four-Hour Compression-Expansion Breakdown

**Status:** PREREGISTERED BEFORE OUTCOME SCORING. Research only.
**Freeze date:** 2026-12-20 UTC.
**Intended regime:** BEAR only.
**Direction:** SHORT only.

## Research question

In an established 4h Bear regime, does a low-volatility compression followed by a high-volume breakdown of the compressed structure create a distinct continuation edge with wider 4h invalidation than the Wave 01 15m pullback rules?

This is a volatility-state transition hypothesis, not a 55-bar Donchian swing breakout or failed-breakout reversal.

## Frozen signal

At the close of 4h candle (t):

1. The SDE-REGIME-02 V2 label at (t) must be BEAR.
2. Define the current compression range from the eight fully closed bars immediately preceding (t): (CR_t=max(H_{t-8:t-1})-min(L_{t-8:t-1})).
3. Build 55 reference eight-bar ranges, each ending at one of the 55 bars immediately preceding the compression window (end indices (t-9) through (t-63)). Each reference range is the maximum high minus minimum low of its eight bars. Require (CR_t) to be at or below the nearest-rank 20th percentile of those 55 reference ranges.
4. The signal candle close must be strictly below the lowest low of the eight-bar compression window.
5. Signal candle quote_volume must be at least 1.5 times the median quote_volume of the 20 fully closed bars immediately preceding (t).
6. Enter SHORT at the next contiguous 4h open.
7. Compute Wilder ATR(14) causally through signal candle (t). Stop = compression-window high + 0.10 × ATR(14).
8. Target = actual next-open entry − 2.0 × initial risk. No trailing stop, partial exit, alternate target or discretionary management.
9. Reject invalid/non-positive risk geometry and any next open already beyond stop or target.

No EMA, RSI, MACD, Bollinger band, news, funding, or additional confirmation filter is allowed.

## Costs, outcomes and acceptance

## Shared frozen evaluation contract

- Instrument/reference: Gate.io Spot BTC_USDT. Entry and outcome timeframe: fully closed, UTC-aligned 4h candles. Regime context: SDE-REGIME-02 V2 (55 fully closed 4h bars).
- Development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC. This period has already been used by prior HES studies and Wave 01; it is not pristine OOS.
- Hypothesis-specific one-time final check: 2025-01-01 through 2025-12-31 UTC, only if the exact hypothesis passes both earlier split gates after all rules, evaluator, costs and tests are frozen. 2025 is not a globally pristine holdout. This Wave 02 runner must not read 2025 until explicitly authorized by the frozen gate.
- Each split starts flat. No position may enter in one split and resolve in another; unresolved positions at split boundary are censored.
- Signal is evaluated only after a fully closed 4h candle. Entry is the next contiguous 4h open; no same-close fills. If next open has already crossed stop or target, reject entry.
- One open position at a time per hypothesis; chronological non-overlap is applied after constructing eligible events.
- Stops are checked before targets on an OHLC candle (STOP_FIRST). Stop gaps fill at the adverse candle open; target gaps fill at target price with no favorable improvement.
- Maximum holding period: 24 closed 4h bars for Bull/Bear; 12 closed 4h bars for Range. Time exit at the final permitted bar close.
- Primary cost stress: 32 bps round trip (11 bps fee + 5 bps slippage per side), explicitly unverified. Also report 20, 30, 40 and 50 bps scenarios. Do not call assumed slippage measured execution cost.
- Baseline is 1x notional. No 15x/20x results are authorized by this Spot replay; leverage requires a separate validated mark-price, margin-tier, liquidation, fee and fill model.
- Report gross/net win rate, resolved independent N, gross/net mean R, net PF, R drawdown diagnostic, worst trade, Wilson 95% interval, calendar-month block-bootstrap interval for mean net R, event funnel and all rejection/censor/overlap reasons.
- Bootstrap: 5,000 UTC calendar-month cluster replicates, deterministic seed 20261220. For this three-hypothesis wave, report one-sided bootstrap p-values and apply Holm-Bonferroni family-wise correction at alpha 0.05.
- Initial evidence gate per split: at least 100 independent resolved positions, positive mean net R, net PF > 1, and positive lower bound of the 95% month-block bootstrap CI. A wave hypothesis must also pass Holm-adjusted significance. Win rate is reported with uncertainty; it is not optimized independently of payoff and tail loss.
- If a split is underpowered or any gate fails, mark INSUFFICIENT_EVIDENCE or REJECT and do not loosen rules. The 2025 one-time check is not run if either earlier split fails.
- All SIGNAL, NO_TRADE, REJECTED, ENTRY, OVERLAP_EXCLUDED, RESOLVED and CENSORED events must be retained in append-only research ledgers with hypothesis, preregistration, evaluator, data-manifest, candle-slice and regime-policy hashes.
- Wave 01 rules remain frozen and are not retuned. Wave 02 hypotheses are new mechanisms, not parameter variants of Wave 01.
- These are frozen research hypotheses, not production strategies. No production imports, Mother authority, Risk Gate changes, Journal mutation, Paper activation, execution, deployment or orders.

