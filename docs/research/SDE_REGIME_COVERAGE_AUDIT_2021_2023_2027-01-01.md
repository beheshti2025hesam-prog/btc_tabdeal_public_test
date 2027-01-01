# SDE Regime Coverage Audit — Gate.io BTC_USDT 4h, 2021–2023

**Date:** 2027-01-01 UTC  
**Scope:** descriptive market-regime coverage only; no strategy performance claim.

## Result

The frozen causal regime labeler classifies all three target regimes in each calendar year:

| Year | BULL bars | BEAR bars | RANGE bars | TRANSITION bars |
|---|---:|---:|---:|---:|
| 2021 | 369 | 181 | 357 | 1169 |
| 2022 | 202 | 429 | 603 | 956 |
| 2023 | 472 | 201 | 844 | 673 |

Total labelled bars: BULL 1043, BEAR 811, RANGE 1804, TRANSITION 2798. Approximate BULL/BEAR/RANGE durations are 173.8, 135.2, and 300.7 days respectively. These are rolling 55-bar labels, not independent trades.

Frozen policy: 55 closed 4h bars; trend return threshold 5%; trend efficiency minimum 0.20; range absolute return maximum 2.5%; range efficiency maximum 0.15. Policy SHA-256: `fd7bb65c5264d6739b7ced53b80833a0b86b92568be65f324f1d7191937ebcb4`.

## Data integrity and limits

- 36 official monthly 4h archive files; 6564/6570 expected bars.
- Six bars are missing on 2021-08-31 (00:00–20:00 UTC, every four hours); no duplicate or extra timestamps. The labeler was run over the two contiguous segments and reset warmup at the gap.
- The existing January 2021 trade-derived sidecar is rounded to six decimal places: 1 OHLC field mismatch and NaN/186 base-volume rows exceed 1e-8 relative difference. Its rounded OHLC/base-volume fields are not accepted as canonical.
- The source-complete trade archive rebuild is incomplete. The July 2021 official archive download timed out from the VPS; the official REST endpoint rejects 2021 history beyond its 10,000-point age limit.
- The canonical replay runner still requires normalized 15m, 1h and 4h JSONL datasets with complete quote volume. Those inputs are not present; SDE and Range historical replay remain blocked.

Source manifest SHA-256: `9edcfb08bd1a09f1005517e96d4c8d5ca382754e9c919e97ab6b39f57666774b`. Labeler source SHA-256: `bae67aab70b70c545ea1064840f54f5b9fccd9339a269cd7bd4fe1a4263ac1d0`.

## Futures-cost boundary

Analysis data is Gate.io Spot; intended execution scope is Tabdeal Perpetual Futures. They are not interchangeable. The current Tabdeal stress assumptions are 11 bps fee and 5 bps slippage floor per side (32 bps round trip), still unverified. If initial margin is held fixed, that stress equals 4.8% of margin at 15x and 6.4% at 20x, before any funding, maintenance-margin or liquidation charges. These are sensitivity figures, not actual costs.

Personal fee tier, matched realized slippage, funding cashflows and liquidation/maintenance-margin costs remain unverified. Do not run the broad private snapshot script. Obtain a masked userTrades/income export or separately authorize a narrowly scoped read-only fee-only capture. The official Tabdeal API collection documents a 100-row cap and does not document a funding endpoint/type.

## Disposition

**PASS:** 2021–2023 contains repeated BULL, BEAR and RANGE regimes under the frozen causal classifier; suitable for initial descriptive regime coverage.  
**BLOCKED:** full SDE → Reconciler → Journal v2 Validator → Blackbox historical replay and actual-cost evaluation, pending source-complete quote-volume data and Tabdeal Futures cost evidence.

2024 and 2025 were not read by this audit. All outputs remain research-only; no training/performance/Paper/Live/order authority.
