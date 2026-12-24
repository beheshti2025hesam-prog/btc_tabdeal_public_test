# DST-01 Cross-Symbol Transfer Screen V1

**Status: PREREGISTERED BEFORE THIS SCREEN — 2026-12-24 UTC**

## Purpose and evidence class

Test whether the already-frozen DST-01 Donchian swing-trend rule transfers across a fixed set of Gate.io Spot symbols other than BTC. This is a **cross-sectional transfer / historical research screen**, not a pristine temporal out-of-sample test, not verified execution economics, and not a promotion decision.

The original BTC DST-01 hypothesis and results are not rescored or modified. Original preregistration SHA-256: `0f38c35ee21ce3217d83a38a471b0a6a6255f0c89bf72a8c6e635d4248587e45`.

## Frozen universe and data boundary

- Venue/source: Gate.io Public Spot OHLCV price proxy.
- Market: Spot; timeframe: 4h closed candles only.
- Fixed universe: `ETH_USDT`, `BNB_USDT`, `XRP_USDT`, `ADA_USDT`, `DOGE_USDT`, `SOL_USDT`, `DOT_USDT`, `LTC_USDT`, `TRX_USDT`, `ETC_USDT`, `BCH_USDT`, `LINK_USDT`, `AVAX_USDT`, `ATOM_USDT`.
- `BTC_USDT` is excluded because DST-01 was already evaluated on BTC; no symbol substitution or post-result exclusions are permitted.
- Development: 2023-01-01 through 2023-12-31 UTC.
- Exploratory transfer: 2024-01-01 through 2024-12-31 UTC.
- Dataset contains exactly 24 monthly partitions per symbol (336 compressed 4h files total), 4,386 rows per symbol, and 61,404 rows overall.
- Dataset manifest SHA-256: `da2aadb650885f91c4fe952cd873e0f6175ec4de2ba1f1f44b5e0c7c30a2c804`.
- Frozen 14-symbol 4h source-subset SHA-256: `7e13afb526e09d706116efc4996f1201e31ed9d414459bcd619978e966d49595`.
- The source manifest explicitly states `holdout_2025=NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ`. No 2025 file, candle, row, hash, statistic, or report may be opened, read, hashed, scored, or inferred in this work.
- First 55 rows in the 2023 split are lookback-excluded because this dataset has no earlier warm-up history. The 2024 split may use preceding 2023 candles for indicator lookback only. Positions reset flat at each split boundary; no position carries between splits. Unresolved positions are censored at the split boundary.

## Frozen DST-01 rules (no changes)

1. Evaluate fully closed 4h candles only.
2. LONG when close is strictly above the highest high of the preceding 55 fully closed bars; SHORT when close is strictly below the lowest low of those bars.
3. Enter at the next contiguous 4h bar open; never fill at signal close.
4. ATR20 is the arithmetic mean of true range on the signal bar and the preceding 19 bars.
5. Initial stop is fixed at exactly 2.0 × ATR20 from actual entry; no trailing stop or profit target.
6. LONG exits when close is below the lowest low of the preceding 20 fully closed bars; SHORT exits when close is above the highest high. Exit at the next contiguous 4h open.
7. STOP_FIRST collision policy. Stop gaps fill at the adverse open; otherwise at the stop price. Donchian exits fill at next open.
8. One position at a time per symbol; no pyramiding, same-bar reversal, or overlapping positions. After exit, resume signal evaluation on a later bar.
9. Split-boundary open positions and exit signals without a valid next open are censored, never force-closed.

## Costs and metrics

- Round-trip stress scenarios: 20, 32, 40, and 50 bps; 32 bps is primary.
- 32 bps (11 bps fee + 5 bps slippage per side) remains an **unverified assumption**, not measured Gate.io or Tabdeal execution cost. Funding, borrow, futures basis, and contract effects are not verified or modeled.
- Net R = gross directional PnL / initial risk minus round-trip cost / initial risk, using entry notional as the cost base.
- Record every decision window, Candidate, Entry, NO_TRADE, rejection, resolved outcome, and censored position in the existing shared hash-chained replay ledger.
- Report aggregate, per-symbol, and per-split N; LONG/SHORT; win rate; mean gross/net R; net PF; worst net R; R drawdown diagnostic; and UTC calendar-month block-bootstrap 95% CI (10,000 deterministic resamples).
- Resample calendar-month clusters across all symbols together to preserve within-month cross-symbol co-movement. This does not make the observations independent across time or prove portfolio drawdown.

## Frozen transfer-screen acceptance

All conditions are required for a **research-only transfer-screen pass**:
- At least 100 resolved trades overall, at least 30 LONG and 30 SHORT.
- At least 10 of the 14 symbols have at least 10 resolved trades each.
- At 32 bps, pooled mean net R > 0, net PF > 1, and pooled month-block 95% CI lower bound > 0.
- Both 2023 Development and 2024 Exploratory splits have positive mean net R and net PF > 1 (no sign reversal).
- Report all symbols, including zero-yield and negative-yield symbols. No symbol or month may be removed after observing results.

Failure means INSUFFICIENT_EVIDENCE or REJECT; no thresholds, universe, costs, split dates, or rules may be relaxed. Passing does not establish a validated edge or authorize Paper/Live use because the sample is historical/cross-sectional, Gate.io Spot is only a price proxy, and execution costs remain unverified.

## Safety and non-goals

Research only. No 2025 access. No rescoring of the original BTC DST-01 hypothesis. No parameter sweep, no optimization, no threshold changes, no production strategy, Mother, Confirmation, Risk Gate, or live Journal modification. No Paper activation, execution enablement, deployment, merge to main, or live orders. The existing shared replay engine is the sole event-ledger writer; no parallel Journal is introduced.
