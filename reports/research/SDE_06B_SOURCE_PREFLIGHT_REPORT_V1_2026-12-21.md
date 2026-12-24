# SDE-06B — Source preflight and public-depth smoke report

**Captured:** 2026-12-21 UTC  
**Protocol:** `SDE_06B_TABDEAL_TRANSFER_AUDIT_PREREGISTRATION_V1_2026-12-21.md`  
**Disposition:** `BLOCKED_ON_OFFICIAL_TABDEAL_FAPI_OHLCV_CONTRACT`  
**Scope:** Tabdeal FAPI / perpetual futures / `BTC_USDT`  
**Mode:** unauthenticated public GET only; no strategy scoring

## 1. Official documentation source review

Official documentation reviewed: https://docs.tabdeal.org/ (retrieved 2026-12-21).

The documented FAPI public endpoints include:
- `GET /r/fapi/v1/ping` [NONE]
- `GET /r/fapi/v1/time` [NONE]
- `GET /r/fapi/v1/exchangeInfo` [NONE]
- `GET /r/fapi/v1/depth` [NONE]
- `GET /r/fapi/v1/aggDepth` [NONE]

The documentation's FAPI navigation and full-text search did not expose a Kline, candle, OHLCV, or historical-candle endpoint. Its WebSocket navigation distinguishes periodic OrderBook Stream from live-trade Broadcast; neither is documented as an exchange-published OHLCV candle history service. The existing HES contract also prohibits treating Tabdeal `trade.sequence` as a unique/ordered trade identity or reconstructing bars from it.

**Conclusion:** exact-symbol public depth is source-verifiable, but the official Tabdeal FAPI candle source contract required for volume and realized-variance transfer testing is not established. Do not score those contrasts or build a trade-derived candle reconstruction.

## 2. Live public-depth endpoint smoke check

The existing `core/paper/tabdeal_fapi_book_cost_v1.py` adapter was reused unchanged. Four separate unauthenticated GET requests were made to:

`https://api1.tabdeal.org/r/fapi/v1/depth?symbol=BTC_USDT&limit=100`

Capture interval: 2026-12-21 18:08:22.995954–18:08:23.066371 UTC.

All four responses had the same payload SHA-256:
`b99975d6e131a03150283d561d720279ede3ba258627f36b3e6d88e6c4451ab6`.

This means the four notional calculations below are four separate GETs but only **one distinct observed book payload**; they are not four independent time observations.

| Quote notional (USDT) | Mid (USDT) | Spread (bps) | Buy impact from mid (bps) | Sell impact from mid (bps) |
|---:|---:|---:|---:|---:|
| 100 | 44,872.8 | 0.08914 | 0.04457 | 0.04457 |
| 500 | 44,872.8 | 0.08914 | 0.08095 | 0.04457 |
| 1,000 | 44,872.8 | 0.08914 | 0.09619 | 0.04457 |
| 1,500 | 44,872.8 | 0.08914 | 0.10127 | 0.04457 |

Adapter stress floor remained 5 bps per side for all sweeps. Every result carried `execution_enabled=false` and `orders_placed=false`.

Limitations:
- REST depth has no verified authoritative exchange event timestamp in the current contract; only local receive time was captured.
- One distinct book payload cannot estimate an intraday/weekend distribution, spread quantiles, depth stability, or historical fill slippage.
- These calculations remain execution-cost-only and are not strategy data.

## 3. Existing fee/cost evidence remains unchanged

The existing cost-verifier checkpoint reports six capped exact-`BTC_USDT` fills, 10 bps historical fee observation per side, zero qualifying historical arrival-to-fill slippage observations, and no verified account fee tier/history. The central verifier remains `UNVERIFIED`; the existing 11 bps fee + 5 bps slippage per side (32 bps round trip) remains an assumed stress value, not measured all-in cost.

No authenticated private endpoint was called during this SDE-06B preflight.

## 4. Operational safety

- No VPS working-tree files were modified.
- No service or timer was started, stopped, or changed.
- No credentials, account, balance, position, leverage, userTrades, or income endpoint was accessed.
- No candidate, trade outcome, win rate, PnL, or directional alpha was scored.
- No Mother/Risk/Paper integration, deployment, merge, or order activity occurred.

## 5. Next gate

SDE-06B remains blocked until Tabdeal supplies an authoritative, documented FAPI OHLCV source with exact symbol, interval, volume units, candle-finality, timestamp, and pagination semantics. If no such source is available, the four venue-transfer tests must end as `INSUFFICIENT_EVIDENCE`. The public depth endpoint can be separately observed over time for execution-book diagnostics, but it cannot substitute for OHLCV or prove a directional market edge.
