# Preliminary Historical Evaluation — 2023–2025

**Status: partial research result; not the final 2021–2025 comparison.**

## Scope and provenance

- Market reference: Gate.io Spot BTC_USDT.
- Window: 2023-04-01 through 2025-12-31 UTC.
- Evaluation candles: closed 15m; 1h and 4h are supplied for frozen strategy features.
- The 2023–2025 candidate ledger was previously inspected. It is not untouched out-of-sample evidence.
- The 2021-01 through 2023-03 monthly deals archive is still being acquired and will be added before the final comparison.
- Precomputed candidate-source manifest SHA-256: 192e501072d166810edfbfbcd80e1c6bc7745dab08aa7594f68b7d396b71ca67.
- Evaluation dataset manifest SHA-256: 05adee3f41928e44637f2d42cedd3e08835388b61fa14c622b2cae09da3249a5.
- Report SHA-256: 8373e2338e5ffc3af518dbe618964d2d99362e563e09cd41f1e0bf4b9e9a3537.

Persistent VPS artifacts:
- Dataset: /opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2023_2025_validation_v1
- Results: /opt/hes-trade-agent/data/research/historical_candidate_evaluation_2023_2025_validation_v1/results

## Cohort

- Candidate events: 6,978.
- Resolved independent positions: 1,565.
- Within-family/variant overlap exclusions: 5,413.
- Cost scenarios: 30 bps, 32 bps, and 40 bps round trip.
- Every cost scenario produced the same market exit/outcome timestamps; only net PnL changed.

## Results at 32 bps round-trip cost

| Family / variant | Resolved | LONG / SHORT | Net win rate | Mean net R | 95% month-block CI |
|---|---:|---:|---:|---:|---:|
| Indicator Trend Confirmation | 914 | 457 / 457 | 26.9% | -0.660 | [-0.808, -0.506] |
| Indicator Momentum Breakout | 638 | 317 / 321 | 26.8% | -0.656 | [-0.793, -0.517] |
| Indicator Range Mean Reversion | 11 | 6 / 5 | 9.1% | -1.920 | [-2.596, -1.193] |
| Range V2 | 2 | 0 / 2 | 50.0% | +1.546 | Not estimable |

The two Indicator variants pass the minimum 100-position and 20-per-direction sample gates in this partial window. Both have negative mean net R and bootstrap confidence intervals wholly below zero. Variants are evaluated independently; no aggregate Indicator-family portfolio is ranked because the cross-variant arbitration policy is not frozen.

Range V2 and Indicator Range Mean Reversion do not meet the minimum sample/direction gates. The two Range V2 observations are not evidence of superiority.

## TP/SL collision and fill diagnostics

- Simultaneous TP and SL touches in the same 15m candle: 0 of 1,565 resolved positions in this sample.
- The evaluator is explicitly tested with synthetic same-candle collisions and applies STOP_FIRST.
- Stop-gap fills: 0; target-gap fills: 0.
- Stop-touch exits: 1,137; target-touch exits: 407; timeout-close exits: 21.
- The same market exit classifications were retained across the 30, 32, and 40 bps cost scenarios; changing costs did not change the market path.

## Gross edge and cost sensitivity

| Family / variant | Gross mean R | Gross PF | Fee-only 20 bps | 30 bps | 32 bps | 40 bps |
|---|---:|---:|---:|---:|---:|---:|
| Indicator Trend Confirmation | +0.069 | 1.095 | -0.387 | -0.615 | -0.660 | -0.842 |
| Indicator Momentum Breakout | +0.072 | 1.099 | -0.383 | -0.611 | -0.656 | -0.839 |
| Indicator Range Mean Reversion | -0.636 | 0.300 | -1.438 | -1.840 | -1.920 | -2.241 |
| Range V2 | +3.170 | 7.340 | +2.155 | +1.647 | +1.546 | +1.140 |

The 20 bps scenario is a theoretical lower bound: published 10 bps fee per side with zero slippage. Both sufficiently sampled Indicator variants remain negative even at this fee-only lower bound; their 95% month-block confidence intervals also remain below zero (Trend Confirmation [-0.514, -0.252], Momentum Breakout [-0.506, -0.259]). Their gross edge is small (about +0.07R per trade) and average cost drag is about 0.73R, so slippage is not the only issue. Tabdeal states that its product UI displays gross PnL excluding trading fees; the independent evaluator subtracts fees and modeled execution costs to reconstruct net PnL.

Slippage is not measured from historical Tabdeal order books; the 5 bps and 10 bps per-side values are sensitivities. The account-specific fee tier is not independently verified. Therefore no family is marked performance-accepted.

## Yearly consistency

At 32 bps, both sufficiently sampled Indicator variants were negative in each year:

- Trend Confirmation: 2023 -0.948 R; 2024 -0.486 R; 2025 -0.681 R.
- Momentum Breakout: 2023 -0.801 R; 2024 -0.551 R; 2025 -0.700 R.

## Interpretation

This partial window does **not** identify a winning family. It flags a material performance problem in the two Indicator variants under the independent STOP_FIRST, next-open, gap-aware evaluator and the Tabdeal cost scenarios. Do not disable or alter an active family based only on this partial study; complete the 2021–2025 replay, inspect candidate-generation and outcome distributions, and retain Mother/Risk Gate authority.

## Exclusions respected

- Trend Breakout V2: historical inputs/performance tuning are explicitly disabled by its strategy lock.
- HES R3: requires a separate futures mark-price/funding dataset.
- Combined-with-Indicator: historical News evidence is incomplete.
- Trend Pullback: no frozen independent predicate.
- Legacy Range Sweep/Reclaim and Range Band Re-entry: not in the current approved family manifest.

No live orders, production changes, merges, or deployments are part of this result.
