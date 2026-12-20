# Preregistered Research V1 — 1h Trend + 15m Pullback/Structure Reclaim

**Status: registered before scoring.** No parameters will be tuned after results are seen.

## Fixed rule
1. Latest fully closed 1h candle: EMA20 > EMA50 for LONG, EMA20 < EMA50 for SHORT.
2. Fully closed 15m candle: low/high touches the EMA20 band within ±0.25 × Wilder ATR(14).
3. Reclaim: long closes above 15m EMA20 and above the previous 15m candle high; short is symmetric.
4. Entry at next contiguous 15m open.
5. Stop distance = max(1.5 × signal-candle ATR(14), 1.10% of entry notional); target = 3R.
6. 96 × 15m horizon, STOP_FIRST collision, chronological non-overlap.

## Data and validation
- Gate.io BTC_USDT closed candles, scored only 2021–2024.
- Development: 2021–2023. 2024 is exploratory replication only, not pristine OOS.
- 2025 is a locked final holdout and must not be read or scored in this experiment.

## Costs
Tabdeal Professional Leverage stress model: 11 bps fee + 5 bps slippage per side (32 bps round trip), no hourly renewal fee. Account fee tier and actual slippage are unverified. A 1.10% minimum stop distance is chosen to keep modeled cost drag near 0.291R before gaps.

## Acceptance
At least 100 independent positions per split, both directions, positive mean net R, net PF > 1, controlled drawdown, confidence intervals, and verified costs before any promotion. Win rate alone is insufficient.

## No-sweep rule
Do not tune periods, tolerance, stop floor, target, horizon or thresholds after viewing results. If the single rule fails, reject it and design a new hypothesis from scratch.

Research only. No production strategy, Mother, Risk Gate, Journal or execution state may change.
