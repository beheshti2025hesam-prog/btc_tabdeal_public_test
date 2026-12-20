# Indicator Entry Timing Root-Cause Study V1 — 2026-12-20

**Decision: no strategy promoted.** All experiments are research-only; 2025 remains untouched.

## Data and controls
- Gate.io BTC_USDT closed 15m/1h candles, scored only through 2024-12-31 UTC. The 2025 rows were not read, featured or scored.
- Dataset manifest SHA-256: 62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab.
- Baseline is the frozen historical candidate/outcome ledger. Each family is de-overlapped chronologically.
- 3R target, 1.5 ATR original stop geometry, 96-bar horizon and STOP_FIRST collision policy retained where applicable.
- Cost scenario is 32 bps round trip: 11 bps fee plus 5 bps slippage each side. Both are unverified at account/order-book level; net performance is not eligible for promotion.
- 2021–2023 is development. 2024 is only exploratory replication because it was reused in earlier experiments; it is not pristine out-of-sample validation.

## Root-cause evidence
| Frozen family | Split | N | Mean gross R | Mean net R | Net PF |
|---|---|---:|---:|---:|---:|
| Trend Confirmation | 2021–2023 | 931 | -0.022 | -0.594 | 0.492 |
| Trend Confirmation | 2024 | 376 | +0.101 | -0.486 | 0.573 |
| Momentum Breakout | 2021–2023 | 640 | -0.021 | -0.571 | 0.511 |
| Momentum Breakout | 2024 | 272 | +0.065 | -0.551 | 0.529 |
- Development gross expectancy is already slightly negative before costs in both families. The 32 bps stress model adds roughly 0.55–0.62R of average cost drag in these cohorts.
- Winners and losers have very similar EMA extension, candle range/body and volume medians. That means no single obvious overextension or volume threshold cleanly separates good from bad entries.
- Existing Trend and Momentum families also share 939 timestamps with identical direction and trade geometry in the earlier root-cause audit; treat those as correlated signals, not independent diversification.

## Simple entry-quality filters
| Family / rule | Split | N | Net win | Mean net R | PF |
|---|---|---:|---:|---:|---:|
| trend_confirmation: EMA20 directional slope >= 0.50 ATR (Baseline) | DEV_2021_2023 | 931 | 24.9% | -0.594 | 0.492 |
| trend_confirmation: EMA20 directional slope >= 0.50 ATR (Filtered) | DEV_2021_2023 | 620 | 26.6% | -0.530 | 0.536 |
| trend_confirmation: EMA20 directional slope >= 0.50 ATR (Baseline) | VALIDATION_2024 | 376 | 28.2% | -0.486 | 0.573 |
| trend_confirmation: EMA20 directional slope >= 0.50 ATR (Filtered) | VALIDATION_2024 | 260 | 28.8% | -0.419 | 0.614 |
| momentum_breakout: relative volume >= 2.0x (Baseline) | DEV_2021_2023 | 640 | 24.7% | -0.571 | 0.511 |
| momentum_breakout: relative volume >= 2.0x (Filtered) | DEV_2021_2023 | 424 | 26.7% | -0.484 | 0.570 |
| momentum_breakout: relative volume >= 2.0x (Baseline) | VALIDATION_2024 | 272 | 26.8% | -0.551 | 0.529 |
| momentum_breakout: relative volume >= 2.0x (Filtered) | VALIDATION_2024 | 207 | 29.5% | -0.443 | 0.603 |

Both filters modestly improved the observed cohorts, but all filtered cohorts remain loss-making with PF well below 1. This is not sufficient to promote or change the live strategy.

## Entry-timing experiments
| Model | Split | N | Net win | Mean net R | PF |
|---|---|---:|---:|---:|---:|
| Breakout retest/reclaim — Immediate entry | DEV_2021_2023 | 640 | 24.7% | -0.571 | 0.511 |
| Breakout retest/reclaim — Delayed entry | DEV_2021_2023 | 391 | 23.8% | -0.576 | 0.497 |
| Breakout retest/reclaim — Immediate entry | VALIDATION_2024 | 272 | 26.8% | -0.551 | 0.529 |
| Breakout retest/reclaim — Delayed entry | VALIDATION_2024 | 175 | 24.0% | -0.668 | 0.447 |
| Trend EMA20 pullback/reclaim — Immediate entry | DEV_2021_2023 | 931 | 24.9% | -0.594 | 0.492 |
| Trend EMA20 pullback/reclaim — Delayed entry | DEV_2021_2023 | 573 | 27.1% | -0.459 | 0.578 |
| Trend EMA20 pullback/reclaim — Immediate entry | VALIDATION_2024 | 376 | 28.2% | -0.486 | 0.573 |
| Trend EMA20 pullback/reclaim — Delayed entry | VALIDATION_2024 | 235 | 27.7% | -0.476 | 0.584 |

- Breakout retest/reclaim was worse in both splits. Of 1,832 source candidates, 637 were invalidated by the original stop before retest, 128 reached the original target first, 202 had no retest, and 865 found a retest. The retest cohort still underperformed immediate entry.
- Trend EMA20 pullback/reclaim modestly improved mean net R in development (-0.459R vs -0.594R) but barely changed 2024 (-0.476R vs -0.486R); PF remained below 0.59. It is not a validated edge.

## Decision and next research
- Reject the simplified filters and both delayed-entry models for promotion. Preserve Indicator V1 unchanged.
- Do not continue sweeping thresholds on the reused 2024 period. Keep 2025 untouched as the final holdout.
- The evidence says the main problem is not just excessive complexity or strictness. The current signal definitions do not show robust gross edge, and transaction costs amplify the losses.
- Next research should change the setup thesis rather than add/remove generic indicator gates: test a structurally distinct 1h trend + 15m pullback/market-structure entry with cost-aware minimum stop distance, pre-register one rule on 2021–2023, then perform one limited 2024 replication. Only after the rule is frozen should 2025 be opened once.
- Acceptance remains: at least 100 independent positions, positive net expectancy, PF above 1, controlled drawdown, confidence intervals, both directions, and verified real fee/slippage. 90% win rate alone is not sufficient.

## Safety
Research only. No strategy, Mother, Risk Gate, Observer, production Journal, execution configuration or live order state changed. No merge to main, deployment or orders.

Research JSON SHA-256:
- Entry diagnostic: adb3b7c546be8a79785930b0916069e0eb969881bf458afa55b91335ff8b321f
- Entry filter replication: 8fe495d90de3d464b33846c06a2b92ee935f69353221366d6bf860e6a378808b
- Breakout retest: c8b58fb9cd6ff09a5fc7f384cdb8d45c392d59bd5bce69988bfbe00c3f8fc633
- EMA20 pullback: b7a1f6670a9e7565c618e9004283a458a813103ff35f40512622e1c404e90d15
