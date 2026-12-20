# BEAR-STRUCTURE-01 — Lower-High Rejection Continuation

**Status:** PREREGISTERED BEFORE OUTCOME SCORING. Research only.
**Freeze date:** 2026-12-20 UTC.
**Intended regime:** BEAR only.
**Direction:** SHORT only.

## Research question

In an established 4h Bear regime, does a simple 15m lower-high pullback followed by a close breaking the previous candle low produce positive net expectancy without EMA or multi-indicator confirmation?

This is a structure-only continuation hypothesis. It is not a Donchian swing breakout, failed Donchian breakout reversal, wick sweep or EMA pullback.

## Frozen signal

At the close of each 15m candle (t):

1. The latest fully closed 4h regime label at or before the 15m signal close must be BEAR under SDE-REGIME-02 V2.
2. Count the maximal run (k) of consecutive higher closes immediately preceding (t): (C_{j}>C_{j-1}) for each of the (k) bars ending at (t-1). Require (2 le k le 6). A run longer than six is ineligible; do not truncate it.
3. Pullback high is the maximum high across those (k) bars.
4. Reference swing high is the maximum high across the 12 bars immediately preceding the pullback run. Require pullback high strictly below reference swing high (lower-high structure).
5. Signal candle (t) must be bearish and close strictly below the immediately preceding candle low.
6. Enter SHORT at the next contiguous 15m candle open.
7. Compute Wilder ATR(14) causally through signal candle (t). Stop = pullback high + 0.10 × ATR(14).
8. Target = actual next-open entry − 2.0 × initial risk. No alternate target, trailing stop, partial exit or discretionary management.
9. Reject invalid/non-positive risk geometry and any next open already beyond stop or target.

No volume, EMA, RSI, MACD, news, funding, or additional confirmation filter is allowed.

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

