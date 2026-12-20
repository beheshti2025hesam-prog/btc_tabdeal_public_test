# BMR-01 — Bollinger Re-entry Mean Reversion V1
**Preregistered before scoring — 2026-12-20 UTC**

## Research question
Does a volatility-band re-entry after an extreme 4h close produce a distinct mean-reversion edge with positive net expectancy after conservative transaction-cost stress?

This is a new mean-reversion structure, not a threshold adjustment to Trend Confirmation, Momentum Breakout, FBR-01 or DST-01.

## Frozen data and splits
- Gate.io BTC_USDT Spot-derived 4h closed candles from the verified archive.
- Verify candle SHA-256 against the existing manifest and verify continuity/closed flags.
- Development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC.
- Hypothesis-specific final check: 2025-01-01 through 2025-12-31 UTC, scored once after code/tests freeze. Underlying data source has been used by other HES studies; not globally pristine OOS.
- Each split starts flat. Unresolved trades at split boundary are censored.

## Frozen strategy rules
1. Calculate Bollinger bands from the last 20 fully closed 4h closes, including the current candle: SMA20 ± 2 population standard deviations.
2. LONG signal: prior closed candle's close was strictly below its own lower band; current closed candle closes back at or above its current lower band.
3. SHORT signal: prior closed candle's close was strictly above its own upper band; current closed candle closes back at or below its current upper band.
4. Entry at the next contiguous 4h open. No same-close fills.
5. Stop is fixed at the most extreme low/high from the prior excursion candle through the re-entry signal candle: minimum low for LONG; maximum high for SHORT.
6. Target is the SMA20 value calculated at the re-entry signal close. Reject if target is not strictly beyond entry in the intended direction or stop geometry is invalid.
7. Maximum horizon: 20 closed 4h bars after entry. If neither stop nor target is reached, exit at the next open after the 20th bar; if unavailable before split end, censor.
8. Stop has priority on same-bar stop/target collisions. Stop gaps fill at adverse open. Target gaps fill at target, with no favorable improvement.
9. One position at a time; no pyramiding, no same-bar reversal, no re-entry until a later new re-entry signal after the previous position has closed.

## Costs and reporting
- Round-trip stress: 20, 32, 40 and 50 bps of notional.
- 32 bps primary (11 bps fee + 5 bps slippage per side), explicitly unverified.
- Net R = gross directional PnL / initial risk minus round-trip cost / initial risk.
- Retain an append-only per-bar event ledger: NO_TRADE, SIGNAL, REJECTED, ENTERED, STOP_EXIT, TARGET_EXIT, TIME_EXIT, CENSORED, OVERLAP_SKIPPED. Include source candle time, reason, rule version, preregistration hash, data manifest hash and evaluator hash.
- Report funnel, independent resolved N, LONG/SHORT, gross/net win rate, mean gross/net R, net PF, worst trade, R-series drawdown diagnostic, Wilson 95%, and UTC month-block-bootstrap 95% CI.

## Acceptance gate
- At least 100 independent resolved positions overall, including at least 30 LONG and 30 SHORT.
- At 32 bps: mean net R > 0, net PF > 1, month-block bootstrap 95% CI lower bound > 0.
- Development must pass; 2024 exploratory and 2025 one-time final must not show sign reversal.
- If sample or statistical gates fail, record INSUFFICIENT_EVIDENCE or REJECT; never loosen the rule.

## No-sweep and safety
- No period, band width, timeframe, stop, target, horizon, universe, split or cost-model optimization after scoring.
- No repeated 2025 scoring or post-result tuning.
- Research only. No production strategy, Mother, Risk Gate, Journal, execution configuration, paper activation, deployment, merge to main or live orders.
