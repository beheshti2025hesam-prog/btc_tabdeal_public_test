# SDE Regime Labeler 02 — Frozen Policy V2

**Status:** Candidate research policy frozen before any strategy-outcome scoring.
**Freeze date:** 2026-12-20 UTC.
**Module:** `research/sde_causal_regime_labeler_v2.py`

## Why V2 follows V1

V1 was a 96-bar 15m pilot. Its blind distribution audit on the verified 2021–2024 Gate.io archive classified only 1,288 of 140,256 observations as BULL and 470 as BEAR; most observations fell into TRANSITION. This showed that a short, noisy 15m classification horizon was too restrictive for a strategic regime label. No strategy outcomes or win rates were used in this diagnosis.

V2 therefore uses the slower 4h context, while strategy entry/exit signals may still operate on 15m candles. V1 remains immutable as the first pilot and is not silently overwritten.

## Data and causal contract

- Source: verified Gate.io Spot BTC_USDT historical archive.
- Regime timeframe: closed 4h candles, UTC aligned.
- Window: exactly 55 trailing closed 4h candles, including the current closed candle.
- Decision timestamp: current candle close time.
- Strictly increasing, unique, gap-free timestamps and valid finite positive OHLC geometry are required.
- The module rejects open candles, gaps, duplicates, out-of-order input, invalid geometry and non-finite prices.
- No centered windows, future candles, future-derived labels, or outcome-dependent tuning.

## Frozen classification

For closes (C_0,ldots,C_{54}):

- Net return (R=C_{54}/C_0-1).
- Path length (P=sum_{i=1}^{54}|C_i-C_{i-1}|).
- Efficiency ratio (ER=|C_{54}-C_0|/P), or zero if (P=0).

Rules:
- **BULL:** (R ge 5%) and (ER ge 0.20).
- **BEAR:** (R le -5%) and (ER ge 0.20).
- **RANGE:** (|R| le 2.5%) and (ER le 0.15).
- **TRANSITION:** all other warmed-up observations.
- **INSUFFICIENT_DATA:** fewer than 55 bars.

The thresholds were selected from price-only distribution diagnostics, not from strategy outcomes. They are frozen in the policy hash included in every label. Any future alternative must receive a new version, preregistration and independent audit.

## Pre-outcome distribution audit

The exact V2 rule was evaluated on 2021–2024 4h bars for label coverage only. No strategy candidate, trade outcome, PnL or win rate was scored.

| Year | Bull | Bear | Range | Transition |
|---|---:|---:|---:|---:|
| 2021 | 372 | 181 | 372 | 1,211 |
| 2022 | 202 | 429 | 603 | 956 |
| 2023 | 472 | 201 | 844 | 673 |
| 2024 | 507 | 190 | 527 | 972 |
| **Total** | **1,553** | **1,001** | **2,346** | **3,812** |

Total warmed-up observations: 8,712. Each calendar year contains all four labels, avoiding a regime that appears only in one isolated year. TRANSITION remains explicit and is not forced into one of the three strategy families.

## Reproducibility

Every label includes:
- schema and policy version;
- policy SHA-256;
- candle open time and decision time;
- regime label, window size, net return and efficiency ratio;
- research-only authority flags.

The policy hash changes if any parameter changes. The implementation is deterministic and standard-library-only.

## Limitations

- This is a price-only classification proxy, not a universal definition of market regimes.
- The 55-bar 4h window is approximately nine days and can lag abrupt changes.
- TRANSITION is expected and should be treated as a separate state where specialist strategies may abstain or use independent evidence.
- Distribution coverage does not establish predictive power, strategy edge, profitability, or suitability for leverage.
- 2021–2024 has already been used for discovery and other HES studies; it is not pristine out-of-sample validation.

## Safety

Research only. No production imports, Mother or Risk Gate changes, candidate generation, Journal mutation, Paper activation, leverage claims, deployment, merge to main, or orders.
