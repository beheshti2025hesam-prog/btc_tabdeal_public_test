# DST-01 — Donchian Swing Trend V1
**Preregistered before scoring — 2026-12-20 UTC**

## Research question
Does a classic, slower swing-trend structure on 4h candles produce a positive gross and net edge after conservative costs, unlike the current 15m Trend Confirmation and Momentum Breakout families?

This is a new strategy structure, not a threshold adjustment to either existing family.

## Frozen data and splits
- Gate.io BTC_USDT Spot-derived 4h closed candles from the existing verified archive.
- Verify 4h SHA-256 against the dataset manifest; verify 4h continuity and closed flags.
- Development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC.
- Hypothesis-specific final check: 2025-01-01 through 2025-12-31 UTC, scored once only after code/tests are frozen. The data source has been used by other HES studies; this is not globally pristine OOS.
- Each split starts flat and cannot carry a position across split boundaries. Positions unresolved by the split end are censored and reported.

## Frozen strategy rules
1. Evaluate only fully closed 4h candles.
2. LONG signal: close strictly above the highest high of the preceding 55 fully closed bars.
3. SHORT signal: close strictly below the lowest low of the preceding 55 fully closed bars.
4. Entry at the next contiguous 4h bar open. No same-close fills.
5. Compute true range on the signal bar and prior bars; ATR20 is the simple arithmetic mean of the last 20 true ranges, including the signal bar.
6. Initial stop is exactly 2.0 × ATR20 from actual entry: below entry for LONG, above entry for SHORT. Stop remains fixed; no trailing-stop adjustment.
7. Exit signal: LONG closes below the lowest low of the preceding 20 fully closed bars; SHORT closes above the highest high of the preceding 20 fully closed bars. Exit at the next contiguous 4h open.
8. Stop has priority if touched on a candle that also closes through the Donchian20 exit. Stop gaps fill at the adverse open. Donchian exits fill at next open.
9. One position at a time; no pyramiding, no same-bar reversal, no re-entry until a later fresh 55-bar breakout after the previous position has closed.
10. No profit target. Maximum position horizon is the split boundary; unresolved positions are censored, not force-closed or counted as resolved.

## Costs and reporting
- Round-trip stress scenarios: 20, 32, 40 and 50 bps of notional.
- 32 bps is primary (11 bps fee + 5 bps slippage per side), explicitly an unverified stress assumption, not measured exchange cost.
- Net R = gross directional PnL divided by initial risk, less round-trip cost divided by initial risk.
- Report all signal, rejection, entry, stop, Donchian exit, censored, overlap and resolved counts.
- Report independent resolved N, LONG/SHORT counts, gross/net win rate, mean gross/net R, net PF, worst trade, R-series drawdown diagnostic, Wilson 95% interval, and UTC calendar-month block-bootstrap 95% CI for mean net R.
- Do not infer portfolio capital drawdown from R-series drawdown.

## Acceptance gate
- At least 100 independent resolved positions overall, including at least 30 LONG and 30 SHORT.
- At 32 bps: mean net R > 0, net PF > 1, and month-block bootstrap 95% CI lower bound > 0.
- Development must pass; 2024 exploratory and 2025 one-time final check must not show a sign reversal.
- If sample or statistical gates fail, record INSUFFICIENT_EVIDENCE or REJECT; do not loosen rules.

## No-sweep and safety boundaries
- No period, ATR multiple, timeframe, stop, exit, universe, split or cost-model optimization after scoring.
- No parameter sweep or repeated 2025 scoring.
- Research only. No production strategy, Mother, Risk Gate, Journal, execution configuration, paper activation, deployment, merge to main or live orders.
