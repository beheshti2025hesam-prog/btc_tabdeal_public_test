# Indicator Quality Filter Experiment V1 — Results (2026-12-20)

**Status:** research-only; no strategy promoted. 2025 holdout was not used.

## Data and method

- Verified dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- Frozen candidates evaluated: 10,208 Indicator candidates (2021–2024).
- Feature snapshots: 9,483; independently recomputed outcomes: 10,210.
- 2021–2023 = development; 2024 = validation; 2025 untouched holdout.
- All candidate outcomes were recomputed individually from closed 15m candles; overlap removal was then re-applied within each variant after each filter.
- Conservative same-candle collision policy remains STOP_FIRST. Cost model: 32 bps round-trip stress, not verified account-level actual cost.
- Win-rate confidence intervals are Wilson 95%. A result requires at least 100 independent positions and positive net expectancy; 90% is not accepted from point estimate alone.

## Results

| Split | Filter | Variant | N | Net win rate (95% CI) | Mean net R | PF | Decision |
|---|---|---|---:|---:|---:|---:|---|
| DEV_2021_2023 | ADX_GE_25 | momentum_breakout | 512 | 27.0% [23.3%, 31.0%] | -0.468 | 0.581 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | ADX_GE_25 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | ADX_GE_25 | trend_confirmation | 796 | 24.6% [21.8%, 27.7%] | -0.596 | 0.487 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | ADX_GE_30 | momentum_breakout | 370 | 30.3% [25.8%, 35.1%] | -0.322 | 0.695 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | ADX_GE_30 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | ADX_GE_30 | trend_confirmation | 614 | 26.9% [23.5%, 30.5%] | -0.492 | 0.558 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | BASELINE | momentum_breakout | 640 | 24.7% [21.5%, 28.2%] | -0.571 | 0.511 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | BASELINE | range_mean_reversion | 9 | 22.2% [6.3%, 54.7%] | -1.032 | 0.309 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | BASELINE | trend_confirmation | 931 | 24.9% [22.2%, 27.8%] | -0.594 | 0.492 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | ER_GE_030 | momentum_breakout | 535 | 25.2% [21.7%, 29.1%] | -0.520 | 0.541 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | ER_GE_030 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | ER_GE_030 | trend_confirmation | 682 | 25.2% [22.1%, 28.6%] | -0.570 | 0.503 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | RVOL_GE_12 | momentum_breakout | 582 | 25.1% [21.7%, 28.8%] | -0.541 | 0.531 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | RVOL_GE_12 | range_mean_reversion | 9 | 22.2% [6.3%, 54.7%] | -1.032 | 0.309 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | RVOL_GE_12 | trend_confirmation | 699 | 24.3% [21.3%, 27.6%] | -0.611 | 0.483 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | TREND_QUALITY | momentum_breakout | 429 | 26.8% [22.8%, 31.2%] | -0.443 | 0.599 | FAIL_NEGATIVE_NET_EXPECTANCY |
| DEV_2021_2023 | TREND_QUALITY | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| DEV_2021_2023 | TREND_QUALITY | trend_confirmation | 454 | 22.9% [19.3%, 27.0%] | -0.636 | 0.456 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ADX_GE_25 | momentum_breakout | 206 | 28.6% [22.9%, 35.2%] | -0.470 | 0.588 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ADX_GE_25 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | ADX_GE_25 | trend_confirmation | 318 | 28.9% [24.2%, 34.1%] | -0.443 | 0.603 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ADX_GE_30 | momentum_breakout | 167 | 26.3% [20.3%, 33.5%] | -0.539 | 0.532 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ADX_GE_30 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | ADX_GE_30 | trend_confirmation | 258 | 27.9% [22.8%, 33.7%] | -0.461 | 0.584 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | BASELINE | momentum_breakout | 272 | 26.8% [21.9%, 32.4%] | -0.551 | 0.529 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | BASELINE | range_mean_reversion | 4 | 0.0% [0.0%, 49.0%] | -1.971 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | BASELINE | trend_confirmation | 376 | 28.2% [23.9%, 32.9%] | -0.486 | 0.573 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ER_GE_030 | momentum_breakout | 222 | 28.4% [22.9%, 34.6%] | -0.467 | 0.589 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | ER_GE_030 | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | ER_GE_030 | trend_confirmation | 282 | 25.5% [20.8%, 30.9%] | -0.574 | 0.509 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | RVOL_GE_12 | momentum_breakout | 256 | 27.3% [22.2%, 33.1%] | -0.529 | 0.544 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | RVOL_GE_12 | range_mean_reversion | 3 | 0.0% [0.0%, 56.1%] | -2.131 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | RVOL_GE_12 | trend_confirmation | 301 | 28.9% [24.1%, 34.3%] | -0.485 | 0.578 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | TREND_QUALITY | momentum_breakout | 180 | 28.3% [22.3%, 35.3%] | -0.473 | 0.588 | FAIL_NEGATIVE_NET_EXPECTANCY |
| VALIDATION_2024 | TREND_QUALITY | range_mean_reversion | 0 | — | +0.000 | 0.000 | INSUFFICIENT_SAMPLE |
| VALIDATION_2024 | TREND_QUALITY | trend_confirmation | 199 | 26.6% [21.0%, 33.2%] | -0.546 | 0.536 | FAIL_NEGATIVE_NET_EXPECTANCY |

## Findings

1. **No filter reached 90% net win rate.** Observed rates remained roughly 22.9%–30.3% in samples with at least 100 positions.
2. **No tested filter achieved positive net expectancy.** Every adequately sampled Trend Confirmation and Momentum Breakout cohort had negative mean net R and net profit factor below 1.
3. **ADX ≥30 improved development Momentum Breakout** to 30.3% net wins and −0.322 mean net R, but 2024 validation fell to 26.3% and −0.539 mean net R. This does not generalize.
4. **ADX ≥25 modestly improved 2024 Trend Confirmation** to 28.9% net wins and −0.443 mean net R; still loss-making.
5. **The combined TREND_QUALITY filter did not help** enough to overcome negative expectancy. Range Mean Reversion sample remains far below 100.
6. The current Indicator V1 families are not ready for paper-trading promotion based on these results. Do not select a winner from these filters.

## Next research direction

- Stop threshold-only filtering of the current Indicator V1 predicates; the experiment did not solve the edge deficit.
- Investigate entry/exit geometry and payoff asymmetry, regime-conditioned false breakouts, stop placement and adverse excursion, while keeping 2025 locked.
- Build a separately versioned candidate that is preregistered using 2021–2023 development only; select once on 2024 validation; then run the untouched 2025 holdout once.
- Require positive net expectancy, stable drawdown, 100+ independent positions per claimed strategy, and verified fees/slippage before acceptance.

## Safety

Research only. No Mother, Risk Gate, Observer, production Journal, execution configuration or live order state was changed. No merge or deployment.

Root-cause experiment JSON SHA-256: `21f69d470991dfcfb6aee6f9a84529fc5d90f4df1ebe9db09c7e8734af90b94c`.
