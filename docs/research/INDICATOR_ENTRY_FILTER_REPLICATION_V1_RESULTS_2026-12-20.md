# Indicator Entry Filter Replication V1 — 2026-12-20

**Status:** exploratory research only; no variant promoted. 2025 untouched.

## Purpose
Follow-up to entry-timing diagnostics. Test one simple, pre-selected entry-quality condition per Indicator family, without changing stops, targets, cost assumptions or strategy production code.

## Protocol
- Gate.io BTC_USDT 15m candles; features measured only at the last closed signal candle; no future information in features.
- Dataset manifest SHA-256: 62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab.
- Outcomes reused from the frozen 32 bps stress ledger; positions de-overlapped per family.
- Development: 2021–2023. 2024 is an exploratory replication only (it was reused in previous research and is not pristine validation). 2025 was not read, featured or scored.
- Trend feature uses Wilder ATR(14) to normalize EMA20 slope over four bars. Breakout volume ratio compares signal-candle volume with the prior 20-bar median.
- Fees/slippage remain unverified stress assumptions; no net performance is eligible for promotion.

## Pre-selected hypotheses
- Trend Confirmation: retain only when direction-adjusted EMA20 slope over four bars is at least 0.50 ATR. Threshold chosen from development feature buckets.
- Momentum Breakout: retain only when relative volume is at least 2.0x its prior 20-bar median. Threshold chosen from development feature buckets.

## Results — Trend Confirmation
| Split | Cohort | N | Net win | Mean net R | Net PF |
|---|---|---:|---:|---:|---:|
| DEV_2021_2023 | Baseline | 931 | 24.9% | -0.594 | 0.492 |
| DEV_2021_2023 | Slope filter | 620 | 26.6% | -0.530 | 0.536 |
| VALIDATION_2024 | Baseline | 376 | 28.2% | -0.486 | 0.573 |
| VALIDATION_2024 | Slope filter | 260 | 28.8% | -0.419 | 0.614 |

## Results — Momentum Breakout
| Split | Cohort | N | Net win | Mean net R | Net PF |
|---|---|---:|---:|---:|---:|
| DEV_2021_2023 | Baseline | 640 | 24.7% | -0.571 | 0.511 |
| DEV_2021_2023 | Volume filter | 424 | 26.7% | -0.484 | 0.570 |
| VALIDATION_2024 | Baseline | 272 | 26.8% | -0.551 | 0.529 |
| VALIDATION_2024 | Volume filter | 207 | 29.5% | -0.443 | 0.603 |

## Interpretation
- Both simple filters modestly improved mean net R and win rate in the two observed splits, but neither came close to positive expectancy or PF above 1.
- Trend slope filter: development mean net R improved from -0.594R to -0.530R; 2024 from -0.486R to -0.419R. Filter retained 620/931 development and 260/376 2024 positions.
- Breakout volume filter: development mean net R improved from -0.571R to -0.484R; 2024 from -0.551R to -0.443R. Filter retained 424/640 development and 207/272 2024 positions.
- The Wilson confidence intervals overlap materially; these are modest directional improvements, not proof of edge. The 2024 repeat is exploratory, not a clean out-of-sample confirmation.
- This suggests a small amount of entry-quality context may help more than wholesale simplification, but entry filtering alone is not the root-cause solution.

## Decision
- Do not promote either filter. Keep Indicator V1 unchanged.
- Next experiment: a distinct retest-entry model for Momentum Breakout (breakout level → wait for retest/reclaim → enter on next candle), compared with immediate breakout entry using the same stop-risk multiple, 3R target, 96-bar horizon, STOP_FIRST and 32 bps stress cost model.
- Development-only rule design; one pre-registered retest definition; 2024 exploratory replication; keep 2025 untouched for a later final holdout.
- Do not add a pile of correlated indicator confirmations. Preserve Mother authority, Confirmation and Risk Gate.

## Safety
Research only. No strategy, Mother, Risk Gate, Observer, production Journal, execution configuration or live order state changed. No live orders or deployment.

Research JSON SHA-256: 8fe495d90de3d464b33846c06a2b92ee935f69353221366d6bf860e6a378808b.
