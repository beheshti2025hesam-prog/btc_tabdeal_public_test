# RANGE-VOLUME-PROFILE-01 — Four-Hour Value-Area Re-entry Rotation

**Status:** PREREGISTERED BEFORE OUTCOME SCORING. Research only.
**Freeze date:** 2026-12-20 UTC.
**Intended regime:** RANGE only.
**Direction:** LONG and SHORT.

## Research question

In a 4h Range regime, does a failed auction outside a volume-profile value area followed by re-entry create a measurable rotation toward the point of control (POC), distinct from Bollinger re-entry, range-edge sweep/reclaim and midpoint acceptance?

The profile is a candle-volume approximation, not trade-level volume-at-price or order-book data.

## Frozen volume-profile construction

At each 4h signal close (t):

1. The SDE-REGIME-02 V2 label at (t) must be RANGE.
2. Build the reference profile from the 55 fully closed 4h bars ending at (t-4), i.e. bars (t-58) through (t-4). Exclude the three bars immediately preceding the signal and the signal candle itself so the tested auction cannot move its own reference value area.
3. Set profile low/high to the minimum low and maximum high of those 55 bars. Divide this interval into exactly 20 equal-width bins.
4. Assign each reference bar's entire quote_volume to exactly one bin using its typical price ((H+L+C)/3). A typical price at the upper endpoint is assigned to the final bin.
5. POC is the bin with the largest assigned quote_volume; ties choose the lower-index bin.
6. Starting at POC, expand the value area until at least 70% of total profile quote_volume is included. At each step compare the adjacent left and right bin volumes; choose the larger; ties choose the left. Value Area Low (VAL) and Value Area High (VAH) are the outer edges of included bins.
7. If total volume is zero, profile range is invalid, or the POC/value area cannot be constructed, record NO_TRADE.

## Frozen signal

- **SHORT:** Within the three fully closed bars immediately preceding (t), identify the most recent close crossing from at-or-below VAH to above VAH. Signal candle (t-1) must close above VAH, and signal candle (t) must close at-or-below VAH while remaining strictly above VAL. Enter SHORT at the next contiguous 4h open.
- **LONG:** Mirror condition: within the preceding three bars, identify the most recent close crossing from at-or-above VAL to below VAL. Candle (t-1) must close below VAL, and candle (t) must close at-or-above VAL while remaining strictly below VAH. Enter LONG at the next contiguous 4h open.
- SHORT stop = maximum high from the qualifying crossing candle through signal candle (t), plus 0.10 × Wilder ATR(14) through (t). Target = POC.
- LONG stop = minimum low from the qualifying crossing candle through (t), minus 0.10 × Wilder ATR(14). Target = POC.
- Target must be strictly beyond actual next-open entry in the intended direction; otherwise reject. If next open has already crossed stop or target, record NO_TRADE.
- Maximum holding period is 12 closed 4h bars. No alternate target, trailing stop, partial exit or discretionary management.

No Bollinger bands, EMA, RSI, MACD, VWAP, news, funding, or discretionary filters are allowed.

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


## Profile limitation

The 20-bin profile allocates each 4h candle's entire quote volume to one typical-price bin. It is not true volume-at-price. Any positive result would require replication with trade-level or finer-resolution volume data before promotion.
