# SDE Wave 01 — Results and Decision

**Run:** \`sde_wave01_v1_20261220_run02\`
**Status:** Completed research-only evaluation.
**Period:** 2021–2023 development and 2024 exploratory replication.
**2025:** Sealed; not read or scored.

## Decision

**None of the three hypotheses passed. Do not run the 2025 final check and do not promote any Wave 01 strategy.**

- BULL-STRUCTURE-01: REJECT in both splits.
- BEAR-STRUCTURE-01: REJECT in 2021–2023; INSUFFICIENT_EVIDENCE in 2024, with negative net expectancy.
- RANGE-STRUCTURE-01: INSUFFICIENT_EVIDENCE in both splits; observed net expectancy was strongly negative in both.

All six split/hypothesis primary 32 bps mean net R values are negative, all net profit factors are below 1, all month-block bootstrap 95% confidence intervals lie below zero, and all Holm-adjusted p-values are 1.0.

## Primary results — 32 bps round-trip stress

| Split | Hypothesis | Resolved N | Net win rate | Mean gross R | Mean net R | Net PF | Decision |
|---|---|---:|---:|---:|---:|---:|---|
| 2021–23 | Bull structure | 380 | 29.7% | -0.061 | -0.953 | 0.266 | Reject |
| 2021–23 | Bear structure | 302 | 33.4% | +0.079 | -0.738 | 0.385 | Reject |
| 2021–23 | Range structure | 92 | 19.6% | -0.260 | -0.970 | 0.226 | Insufficient |
| 2024 | Bull structure | 190 | 33.2% | +0.045 | -1.104 | 0.238 | Reject |
| 2024 | Bear structure | 63 | 28.6% | -0.073 | -1.139 | 0.182 | Insufficient |
| 2024 | Range structure | 27 | 25.9% | -0.085 | -0.949 | 0.335 | Insufficient |

The 95% Wilson intervals for net win rate were broad and nowhere near a high-win-rate claim. For example, 2021–2023 Bull was 29.7% (25.4%–34.5%) and Bear was 33.4% (28.4%–38.9%).

## Cost sensitivity

Even the fee-only 20 bps lower-bound scenario (10 bps fee per side, zero slippage) produced negative mean net R for every hypothesis in both splits:

| Split | Bull | Bear | Range |
|---|---:|---:|---:|
| 2021–2023 | -0.618R | -0.432R | -0.704R |
| 2024 | -0.673R | -0.739R | -0.625R |

At the primary 32 bps stress, mean cost drag was approximately 0.71R–1.15R per resolved trade. Median stop distance ranged from 0.32% to 0.59%. This indicates that the current short-horizon stop geometry is economically too small relative to the modeled fee/slippage burden. It does **not** justify changing these frozen rules after observing results.

## Funnel and integrity

- 2021–2023: 1,045 candidates; 774 independent resolved positions; 271 overlap exclusions.
- 2024: 353 candidates; 280 independent resolved positions; 73 overlap exclusions.
- All event IDs were unique; SIGNAL event IDs matched the candidate ledger.
- No 2025 timestamps appeared in events, candidates or outcomes.
- The runner read only the first 140,256 15m and 8,766 4h rows, corresponding to 2021–2024. The 2025 candle rows were not read or scored.
- Data manifest, full-file hashes and 2021–2024 slice hashes are recorded in the accompanying JSON audit.
- 5,000 calendar-month block bootstrap replicates were run per primary cohort; Holm-Bonferroni correction covered all three hypotheses.

## Interpretation and next research direction

The first wave shows two separate weaknesses:
1. Entry structures did not produce sufficiently strong gross edge: Bull and Range were already negative gross in 2021–2023; Bear's modest positive gross result disappeared after costs.
2. Cost drag consumed roughly 0.7R–1.15R per trade under the primary stress model. Future hypotheses must be evaluated for net edge and stop-distance economics from the outset, not optimized for raw win rate.

Do not tweak the three Wave 01 rules. Preserve them as rejected/underpowered evidence. Wave 02 should explore genuinely different mechanisms and/or longer-horizon structures with wider, causally defined invalidation distances, preregistered before scoring. Any new hypotheses informed by this result must treat 2021–2024 as development data and require prospective or genuinely untouched validation before promotion.

## 2025 and leverage boundary

No Wave 01 hypothesis passed both earlier split gates, so the one-time 2025 hypothesis-specific check remains sealed and unperformed. No 15x–20x leverage replay was attempted: this Spot price path plus the unverified Tabdeal cost proxy is not a validated mark-price, margin-tier or liquidation model.

## Reproducibility

Full report and append-only event/candidate/outcome artifacts are preserved on the HES VPS at:

\`/opt/hes-trade-agent/data/research/sde_wave01_v1_20261220_run02\`

Their SHA-256 hashes, preregistration hashes, regime-policy hash, evaluator hashes and data-slice hashes are stored in \`SDE_WAVE_01_RESULTS_2021_2024_V1_2026-12-20.json\`.

## Safety

Research only. No Mother or Risk Gate changes, Paper activation, execution, deployment, merge to main, live orders or strategy promotion.
