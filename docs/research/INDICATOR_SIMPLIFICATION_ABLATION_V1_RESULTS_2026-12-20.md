# Indicator Simplification Ablation V1 — Results (2026-12-20)

**Status:** research-only; no strategy promoted. 2025 remains the untouched holdout.

## Question
Does removing correlated Indicator V1 entry gates improve the number and quality of opportunities? The original family is frozen; all simplified rules are separate research-only variants.

## Method
- Gate.io BTC_USDT closed candles; 15m and 1h inputs; 2021-01 through 2024-12 only. 2025 rows were not parsed or used for features, candidate generation or outcome evaluation.
- Dataset manifest SHA-256: 62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab.
- Entry at the next 15m open; Wilder ATR(14); unchanged 1.5 ATR stop, 3R target, 96-bar horizon and conservative STOP_FIRST collision rule.
- Costs held constant at 32 bps round trip (Tabdeal Professional Leverage: 11 bps fee + 5 bps slippage each side; no hourly renewal fee; conversion 0). This remains an unverified stress assumption, not measured execution cost.
- Chronological development: 2021–2023. Validation: 2024. No threshold optimization or promotion was performed.
- Baseline is the frozen historical Indicator V1 ledger. Simplified variants are independent ablations; non-overlapping positions are counted within each variant and split.

## Simplified rules
- **Trend EMA20/50 only:** 15m EMA20 versus EMA50 determines direction; no regime classifier, higher timeframe, ADX, DMI, RSI, MACD or Supertrend.
- **Trend EMA20/50 + 1h:** same 15m direction plus 1h EMA20/EMA50 agreement.
- **Breakout Donchian20 only:** close crosses the prior 20-bar high/low; no higher timeframe, ADX, ROC or MACD.
- **Breakout Donchian20 + 1h:** same price breakout plus 1h EMA20/EMA50 agreement.

## Results — development 2021–2023
| Variant | Independent positions | Net win rate | Wilson 95% CI | Mean gross R | Mean net R | Net PF |
|---|---:|---:|---:|---:|---:|---:|
| Trend Confirmation (frozen) | 931 | 24.9% | 22.2–27.8% | -0.022R | -0.594R | 0.492 |
| Trend EMA20/50 only | 5,170 | 25.6% | 24.4–26.8% | +0.020R | -0.666R | 0.467 |
| Trend EMA20/50 + 1h | 3,997 | 25.4% | 24.1–26.8% | +0.010R | -0.670R | 0.463 |
| Momentum Breakout (frozen) | 640 | 24.7% | 21.5–28.2% | -0.021R | -0.571R | 0.511 |
| Donchian20 only | 3,562 | 24.0% | 22.7–25.5% | -0.037R | -0.789R | 0.407 |
| Donchian20 + 1h | 2,145 | 23.9% | 22.2–25.8% | -0.043R | -0.790R | 0.408 |

## Results — validation 2024
| Variant | Independent positions | Net win rate | Wilson 95% CI | Mean gross R | Mean net R | Net PF |
|---|---:|---:|---:|---:|---:|---:|
| Trend Confirmation (frozen) | 376 | 28.2% | 23.9–32.9% | +0.101R | -0.486R | 0.573 |
| Trend EMA20/50 only | 1,798 | 26.9% | 24.9–29.0% | +0.060R | -0.653R | 0.473 |
| Trend EMA20/50 + 1h | 1,395 | 27.2% | 25.0–29.6% | +0.072R | -0.618R | 0.492 |
| Momentum Breakout (frozen) | 272 | 26.8% | 21.9–32.4% | +0.065R | -0.551R | 0.529 |
| Donchian20 only | 1,213 | 27.0% | 24.6–29.6% | +0.076R | -0.688R | 0.465 |
| Donchian20 + 1h | 749 | 27.5% | 24.4–30.8% | +0.090R | -0.678R | 0.475 |

## Findings
- Simplification increased opportunity frequency substantially, but did **not** improve profitability. The EMA-only trend version produced 5,170 independent development positions and 1,798 validation positions, versus 931 and 376 for the frozen Trend Confirmation baseline; its mean net R was worse in both splits.
- The Donchian-only breakout produced 3,562 development and 1,213 validation positions, versus 640 and 272 for frozen Momentum Breakout; its mean net R was also worse in both splits.
- Raw candidate counts were 140,035 (EMA-only trend), 94,425 (trend + 1h EMA), 12,460 (Donchian-only) and 6,509 (Donchian + 1h EMA). Non-overlap reduced these to the independent-position counts above.
- Adding one 1h EMA confirmation reduced candidate count but did not restore positive expectancy. Every simplified variant remained negative after the same 32 bps stress costs.
- No tested simplified variant met positive net expectancy, PF above 1, or the required win-rate objective. More trades are not automatically better trades.
- Therefore, the hypothesis that the existing strategies are simply too strict is only partly supported: the original predicates are complex and restrictive, but removing most entry filters increases frequency while degrading trade quality. The main blocker is not solved by predicate removal alone.
- Prior root-cause evidence also found 939 shared timestamps between Trend Confirmation and Momentum Breakout with identical direction, entry, stop and target. These are correlated/duplicated signals, not independent diversification.
- Range V2 must not be loosened blindly: an earlier moderate relaxation produced 7 candidates, of which 6 resolved trades lost. The 1m precision confirmation bundle also showed poor results when loosened.

## Decision and next step
- Reject all simplified variants for promotion. Keep the original Indicator V1 frozen; do not replace it with these high-frequency rules.
- Next research should target **entry timing and setup structure**, not add more generic indicator confirmations and not merely remove gates: false-breakout rejection, late-entry/overextension detection, and one orthogonal confirmation at most.
- Preserve the 3R requirement, cost model, independent-position rules, Mother authority, Confirmation and Risk Gate. Keep 2025 untouched until a single frozen candidate is ready for final holdout evaluation.
- Acceptance still requires at least 100 independent positions per claimed variant, directional coverage, positive net expectancy, PF above 1, controlled drawdown, confidence intervals, and verified fees/slippage. A 90% point estimate alone is not sufficient.

## Safety
Research only. No Mother, Risk Gate, Observer, production Journal, execution configuration or live order state was changed. No merge, production deployment or live orders.

Research JSON SHA-256: e2dad8001eba8dd1de2f7369c63c3f8c7e5284efce26d455f2907e5097e54eb5.
Experiment script SHA-256: 77f90ec6f1a999a42870eb38b846ef50511c239e9b56c6f7515f40e87b1601c2.
