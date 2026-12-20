# Indicator Win-Rate Root-Cause Diagnostic V1 — 2026-12-20

**Status:** research-only diagnostic. No strategy or production changes.

## Evidence provenance
- Historical evaluation: 2021-01-01 through 2025-12-31 UTC.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- Root-cause JSON report SHA-256: `4b9e000f97d250d251f7c38d02e047d49ca85e7386b403a4f64c5763b303588b`.
- Inputs: frozen `candidates.jsonl` and `outcomes_stress_32bps.jsonl`.
- Cost model remains `UNVERIFIED_STRESS`; 32 bps round-trip is not measured historical slippage.

## Results

| Variant | Resolved | Net win rate | Mean gross R | Mean net R | Net break-even win rate |
|---|---:|---:|---:|---:|---:|
| indicator_strategy:momentum_breakout | 1150 | 25.5% | +0.011 | -0.593 | 40.5% |
| indicator_strategy:range_mean_reversion | 19 | 15.8% | -0.368 | -1.489 | 50.9% |
| indicator_strategy:trend_confirmation | 1642 | 25.9% | +0.019 | -0.587 | 40.9% |
| range_mean_reversion_v2 | 2 | 50.0% | +3.170 | +1.546 | 27.9% |

## Root causes supported by evidence

1. **Signal quality is near gross break-even before costs.** Trend Confirmation mean gross R is +0.019; Momentum Breakout is +0.011. Under the 32 bps stress model, net mean falls to about −0.59R for both.
2. **Cost drag is large relative to stop distance.** Mean cost drag is 0.607R for Trend Confirmation and 0.604R for Momentum Breakout. Median stop distance is about 0.63% in both cohorts.
3. **The two variants are not independent diversification.** 939 timestamps appear in both candidate sets; all 939 shared timestamps have identical direction, entry, stop and target. This is 39.5% of Momentum Breakout candidates.
4. **Current 3R / 1.5-ATR geometry does not compensate for low hit rate after costs.** Empirical net break-even win rates are about 40–41%, while observed net win rates are about 25–26%.
5. **Range evidence is too small to accept or reject.** Indicator Range Mean Reversion has 19 resolved positions; Range V2 has 2. Neither supports a statistically meaningful 90% win-rate claim.

## Required next experiment
- Keep the current frozen baseline immutable.
- Create a separately versioned research candidate with pre-registered entry-quality filters and cost-aware geometry; do not tune against the final holdout.
- Use chronological splits: 2021–2023 development, 2024 validation, 2025 untouched holdout. If 2025 informs any design choice, replace it with a new prospective holdout.
- Evaluate Trend Confirmation and Momentum Breakout jointly and report their shared-signal rate; do not count duplicate timestamps as independent evidence.
- Require positive net expectancy, confidence intervals, controlled drawdown, adequate LONG/SHORT coverage, and verified costs in addition to the requested win rate.
- Do not accept parameter changes or performance claims until the locked holdout passes.

## Safety
Research only. No Mother, Risk Gate, Observer, production Journal, execution configuration, or live order state was changed.
