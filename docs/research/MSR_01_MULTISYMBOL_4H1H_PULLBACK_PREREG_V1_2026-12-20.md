# MSR-01 — Multi-Symbol 4h Trend / 1h Pullback Reclaim
**Status: preregistered before outcome scoring — 2026-12-20 UTC**

## Purpose
Test whether the previously studied higher-timeframe trend + lower-timeframe pullback/structure-reclaim idea generalizes across a fixed multi-asset universe. This is a separate research variant, not a production strategy and not a parameter search.

## Frozen universe
BTC_USDT, ETH_USDT, BNB_USDT, XRP_USDT, ADA_USDT, DOGE_USDT, SOL_USDT, DOT_USDT, LTC_USDT, TRX_USDT, ETC_USDT, BCH_USDT, LINK_USDT, AVAX_USDT, ATOM_USDT.

The universe is fixed before scoring. No ranking by present-day market capitalization or future performance is permitted. Every symbol/month is coverage-checked before outcome scoring. Missing months, delisted pairs, or invalid data are reported explicitly; no symbol is silently replaced after results are seen.

## Data window and splits
- Official Gate.io historical Spot archives only.
- 1h and 4h candles, UTC, 2023-01-01 through 2024-12-31 only.
- 2023 = development.
- 2024 = exploratory replication only; it is not pristine OOS.
- No 2025 data may be downloaded, read, featured, or scored.
- All source files are SHA-256 pinned in a manifest. 1h/4h joins use only the last 4h candle whose close time is no later than the 1h signal candle close.

## Fixed long-only rule
1. Latest fully closed 4h candle: EMA20 > EMA50.
2. On a fully closed 1h candle, calculate EMA20 and Wilder ATR(14).
3. Pullback touch: the 1h candle range intersects the EMA20 band [EMA20 - 0.25×ATR, EMA20 + 0.25×ATR].
4. Reclaim: the same 1h candle closes above EMA20 and above the previous 1h candle high.
5. Enter at the next contiguous 1h candle open.
6. Stop distance = max(1.5×signal-candle ATR(14), 1.10% of entry price); target = 3R.
7. Maximum holding horizon = 96 closed 1h bars. Same-bar stop/target ambiguity resolves STOP_FIRST. Stop gaps fill at the adverse open; target gaps do not receive favorable improvement.
8. At most one open position per symbol. Apply chronological non-overlap independently within each symbol and split. A position must resolve within its split or be censored.
9. Long-only because the input is Spot. This experiment makes no short-side claim.

## Costs and limitations
Report gross R and sensitivity at 20, 32, 40 and 50 bps round trip. 32 bps is a conservative stress scenario carried from the Tabdeal Professional Leverage research model (11 bps fee + 5 bps slippage per side); it is NOT verified actual Tabdeal execution cost and is not a Gate Spot fee quote. No funding/borrow charge is modeled for Spot. No promotion or execution-economics claim is permitted until the actual target instrument, fee tier, spread, slippage and (if derivatives) funding/contract semantics are verified.

## Statistical reporting and acceptance
Report each symbol and pooled results separately: resolved positions, gross/net win rate, mean gross/net R, net PF, max drawdown in R, worst trade, Wilson 95% interval, and calendar-month block-bootstrap 95% CI for mean net R. Resample calendar months as clusters so contemporaneous cross-symbol dependence is not treated as independent.
- Minimum 100 resolved non-overlapping positions pooled and at least 5 symbols with 20 or more positions each.
- A positive point estimate is insufficient: mean net R must be >0, net PF >1, and the month-block 95% CI lower bound must be >0 at 32 bps.
- If sample or coverage gates fail, report INSUFFICIENT_EVIDENCE / REJECT; do not relax thresholds.
- Win rate alone cannot pass the gate. This is exploratory replication, not final holdout validation.

## No-sweep / safety
No threshold, timeframe, stop, target, horizon, universe, cost or split changes after scoring begins. Any change requires a new preregistration version. Research only: no production strategy, Mother, Risk Gate, Journal, scheduler, service, execution config or live order state may change. No merge to main, deployment, paper activation, or live orders.
