# Indicator Exit Geometry Experiment V1 — Results (2026-12-20)

**Status:** research-only; no strategy promoted. 2025 holdout untouched.

## Method and evidence

- Candidate ledger: 10,208 frozen Indicator V1 candidates (2021–2024).
- Candidate outcomes scored: 102,080 across 10 geometry scenarios.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 2021–2023 development; 2024 validation; 2025 excluded from candidates, features, outcomes and scoring.
- Recovered ATR from the frozen baseline stop distance (1.5 × ATR); changed only stop/target geometry.
- Costs: 32 bps round-trip stress, not verified account-level costs. STOP_FIRST for same-candle TP/SL.
- Non-overlap re-applied independently within each strategy variant and geometry. Wilson 95% confidence intervals reported.

## 2024 validation — Trend Confirmation

| Geometry | N | Net win rate (95% CI) | Mean net R | PF |
|---|---:|---:|---:|---:|
| RR_1_0 | 655 | 47.5% (43.7%–51.3%) | -0.574 | 0.275 |
| RR_1_5 | 536 | 40.7% (36.6%–44.9%) | -0.556 | 0.399 |
| RR_2_0 | 473 | 36.2% (32.0%–40.6%) | -0.499 | 0.501 |
| RR_2_5 | 409 | 33.0% (28.6%–37.7%) | -0.431 | 0.590 |
| RR_3_0 | 376 | 28.2% (23.9%–32.9%) | -0.486 | 0.573 |
| RR_4_0 | 335 | 25.4% (21.0%–30.3%) | -0.411 | 0.652 |
| STOP_ATR_0_75_RR_3 | 732 | 26.0% (22.9%–29.3%) | -1.129 | 0.292 |
| STOP_ATR_1_0_RR_3 | 570 | 27.0% (23.5%–30.8%) | -0.794 | 0.417 |
| STOP_ATR_1_25_RR_3 | 462 | 26.8% (23.0%–31.1%) | -0.639 | 0.488 |
| STOP_ATR_2_0_RR_3 | 298 | 29.9% (25.0%–35.3%) | -0.334 | 0.667 |

## 2024 validation — Momentum Breakout

| Geometry | N | Net win rate (95% CI) | Mean net R | PF |
|---|---:|---:|---:|---:|
| RR_1_0 | 345 | 45.2% (40.0%–50.5%) | -0.603 | 0.252 |
| RR_1_5 | 319 | 38.6% (33.4%–44.0%) | -0.619 | 0.357 |
| RR_2_0 | 300 | 33.3% (28.2%–38.8%) | -0.615 | 0.426 |
| RR_2_5 | 283 | 28.3% (23.3%–33.8%) | -0.633 | 0.449 |
| RR_3_0 | 272 | 26.8% (21.9%–32.4%) | -0.551 | 0.529 |
| RR_4_0 | 254 | 22.0% (17.4%–27.5%) | -0.550 | 0.559 |
| STOP_ATR_0_75_RR_3 | 371 | 23.2% (19.2%–27.7%) | -1.252 | 0.249 |
| STOP_ATR_1_0_RR_3 | 330 | 23.0% (18.8%–27.9%) | -0.988 | 0.323 |
| STOP_ATR_1_25_RR_3 | 296 | 24.0% (19.5%–29.2%) | -0.784 | 0.400 |
| STOP_ATR_2_0_RR_3 | 231 | 28.1% (22.7%–34.3%) | -0.395 | 0.618 |

## Findings

1. **No geometry reached 90% win rate.** The highest 2024 net win rate was 47.5% for Trend Confirmation at 1R target / 1.5 ATR stop; Momentum Breakout peaked at 45.2% under the same geometry.
2. **None achieved positive net expectancy.** Every adequately sampled Trend Confirmation and Momentum Breakout geometry had negative mean net R and net PF below 1.
3. **Wider 2 ATR stops with 3R target were the least negative in 2024:** Trend Confirmation −0.334R (29.9% win rate, PF 0.667); Momentum Breakout −0.395R (28.1%, PF 0.618). Still not acceptable.
4. **Lower RR raised hit rate but worsened expectancy.** At 1R target, win rates approached 45–47%, but mean net R remained around −0.57 to −0.60R because stop losses and costs outweighed the smaller winners.
5. **Baseline reproduction matched exactly** against the prior quality-filter experiment for all three variants in 2024, confirming evaluator consistency.
6. Range Mean Reversion has only 4 resolved 2024 positions; no statistical claim is justified.

## Decision and next step

- Reject all tested geometries for promotion; keep Indicator V1 frozen.
- Stop tuning stop/target geometry in isolation. Next work must improve entry selection and reduce false entries, especially Momentum Breakout false breaks and Trend Confirmation late entries.
- Use only development data to design the next separately versioned entry-quality candidate, validate once on 2024, then test 2025 once as untouched holdout.
- Require positive net expectancy, stable drawdown, at least 100 independent positions per claimed variant, verified costs, and confidence intervals. Win rate alone is not a pass criterion.

## Safety

Research only. No Mother, Risk Gate, Observer, production Journal, execution configuration or live order state changed. No merge, production deployment or live orders.

Results JSON SHA-256: `639195a23f7fd0b33cbb9ff645cf67982d428108c9408311add3239beb461b39`.
