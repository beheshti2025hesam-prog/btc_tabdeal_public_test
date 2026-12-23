# SDE Wave 02 — Outcome Quality and Cost Sensitivity Review

**Date:** 2026-12-23  
**Status:** RESEARCH-ONLY; NO HYPOTHESIS ACCEPTED  
**Review type:** Read-only second-stage analysis of the frozen Wave 02 result artifact.

## Executive conclusion

No BULL, BEAR, or RANGE hypothesis passes its preregistered acceptance gates in both splits. The evidence is underpowered in every cohort, all fee/slippage scenarios are assumptions rather than verified execution costs, and the 2024 split is exploratory rather than pristine out-of-sample evidence. Therefore all three hypotheses remain `NOT_ACCEPTED`; 2025 remains sealed.

The most decision-relevant observations are:

- **BULL:** development is positive under all five modeled cost scenarios, but the 2024 exploratory replication is negative under all five. This is a failure to replicate, not a validated edge.
- **BEAR:** development is negative under all five cost scenarios. The positive 2024 result consists of only three resolved trades and cannot outweigh the development result.
- **RANGE:** both splits are negative under all five cost scenarios. Even the lightest 20 bps assumption leaves both cohorts negative.
- Lower modeled costs do not rescue any hypothesis into acceptance. Higher modeled costs predictably worsen net outcomes; this is sensitivity analysis, not a measurement of actual exchange execution.

## Evidence and scope

This review reads the already-frozen artifact:

- Results: `evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json`
- Independent audit: `evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_INDEPENDENT_AUDIT_V1.json`
- Evidence manifest: `evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_EVIDENCE_MANIFEST_V1.json`
- Original run evaluator head: `7bf92a37e52c97f6da49af07ea0b2692574fb3cf`
- Data manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`
- Source sample: exactly 8,766 closed 4h candles in 2021–2024. The archived run records `rows_2025_read=false`.

The six original journals passed the independent hash-chain, chronology, completion-marker, event-count, global sequence, and 2025-seal audit. This review does not regenerate or rewrite any journal and does not rerun the historical evaluator. The subsequent contract change that makes the compression guard explicit at t<70 is forward-compatible; archived outputs remain immutable. No target-regime rows in the archived t=63..69 interval were found, so that guard clarification does not change the recorded historical cohort.

## Primary-cost outcome summary

Primary modeled cost is 32 bps round trip: 11 bps fee plus 5 bps slippage per side. Both are explicitly unverified assumptions.

| Hypothesis | Split | Signals | Resolved N | Net win rate | Mean gross R | Mean net R | Net PF | Worst net R | Max DD diagnostic (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BULL | 2021–23 development | 12 | 10 | 40.0% | +0.255 | +0.187 | 1.419 | -1.058 | 2.804 |
| BULL | 2024 exploratory | 6 | 5 | 40.0% | -0.144 | -0.266 | 0.614 | -1.203 | 3.250 |
| BEAR | 2021–23 development | 15 | 15 | 20.0% | -0.086 | -0.163 | 0.701 | -1.138 | 4.845 |
| BEAR | 2024 exploratory | 3 | 3 | 100.0% | +1.006 | +0.942 | INF | +0.337 | 0.000 |
| RANGE | 2021–23 development | 83 | 72 | 51.4% | +0.119 | -0.131 | 0.706 | -1.980 | 17.656 |
| RANGE | 2024 exploratory | 14 | 14 | 57.1% | -0.083 | -0.315 | 0.443 | -1.460 | 7.771 |

Signal counts, resolved counts, and event counts are different measures. In particular, overlap exclusions and pre-entry rejections are not resolved trades. Win rate alone is not a quality or acceptance criterion.

## Cost sensitivity — mean net R / net profit factor

Each row holds the exact same candidate cohort and outcome path fixed; only the modeled per-side fee/slippage assumption changes. Values are `mean net R / net PF`.

| Hypothesis / split | 20 bps | 30 bps | 32 bps primary* | 40 bps | 50 bps |
|---|---:|---:|---:|---:|---:|
| BULL development | +0.213 / 1.492 | +0.192 / 1.430 | +0.187 / 1.419 | +0.170 / 1.372 | +0.149 / 1.317 |
| BULL 2024 | -0.220 / 0.664 | -0.259 / 0.622 | -0.266 / 0.614 | -0.297 / 0.584 | -0.335 / 0.548 |
| BEAR development | -0.134 / 0.743 | -0.159 / 0.707 | -0.163 / 0.701 | -0.183 / 0.674 | -0.207 / 0.643 |
| BEAR 2024 | +0.966 / INF | +0.946 / INF | +0.942 / INF | +0.926 / INF | +0.907 / INF |
| RANGE development | -0.037 / 0.904 | -0.116 / 0.736 | -0.131 / 0.706 | -0.194 / 0.600 | -0.272 / 0.490 |
| RANGE 2024 | -0.228 / 0.556 | -0.300 / 0.460 | -0.315 / 0.443 | -0.373 / 0.380 | -0.445 / 0.315 |

*32 bps = 11 bps fee + 5 bps slippage per side. The other frozen scenarios are 20 bps (10+0 per side), 30 bps (10+5), 40 bps (10+10), and 50 bps (15+10). These are modeled assumptions; none is verified against the user's actual fee tier, fills, spread, or realized slippage.

Interpretation:
- RANGE development has positive gross mean R (+0.119) but turns negative even at the 20 bps modeled scenario (-0.037). The cost burden is material relative to its gross expectancy.
- RANGE 2024 is already gross-negative (-0.083); costs compound the loss.
- BULL development retains positive modeled mean net R at 50 bps, but this isolated small-sample result fails to replicate in 2024.
- BEAR 2024 remains positive at all scenarios, but N=3 is far below the required minimum and has no inferential weight sufficient for acceptance.
- A cost scenario that looks more favorable cannot be selected after observing outcomes. The 32 bps scenario remains the frozen primary analysis.

## Funnel and lifecycle interpretation

| Hypothesis | Split | Main funnel observations |
|---|---|---|
| BULL | Development | 12 SIGNAL; 2 OVERLAP_EXCLUDED; 10 RESOLVED |
| BULL | 2024 | 6 SIGNAL; 1 OVERLAP_EXCLUDED; 5 RESOLVED |
| BEAR | Development | 15 SIGNAL / 15 RESOLVED |
| BEAR | 2024 | 3 SIGNAL / 3 RESOLVED |
| RANGE | Development | 83 SIGNAL; 10 ENTRY_GAP_THROUGH_TARGET; 11 OVERLAP_EXCLUDED; 72 RESOLVED |
| RANGE | 2024 | 14 SIGNAL; 1 ENTRY_GAP_THROUGH_TARGET; 14 RESOLVED |

The RANGE development row has 83 candidates/signals, of which 11 are overlap-excluded and 72 resolve. The 10 entry-gap rejections occur before a candidate becomes an accepted signal and must not be added to resolved N. The RANGE 2024 signal/candidate count is 14; one entry-gap rejection is separately recorded in the funnel and is not part of those 14 signals.

The large `REGIME_OR_WARMUP` count was previously decomposed: only six rows were true target-regime warmup; the rest were expected non-target regimes, TRANSITION, or INSUFFICIENT_DATA. This is not a reason to loosen regime filters. Compression, quote-volume, breakout, and value-area gates remain frozen.

## Statistical acceptance status

The preregistered minimum is at least 100 independent resolved positions per split, positive mean net R, net PF > 1, positive lower bound of the 95% month-block bootstrap interval, and Holm-adjusted significance across the three hypotheses.

- All six cohorts have resolved N below 100.
- Every month-block bootstrap result is `INSUFFICIENT_EVIDENCE`; no confidence interval or raw p-value is available.
- Holm adjusted p=1.0 in the artifact is a conservative fallback when valid raw p-values cannot be calculated; it is **not** a measured p-value.
- Wilson win-rate intervals are broad because of small N. For example, the BEAR 2024 3/3 win result has a 95% Wilson interval of approximately 43.9%–100%, not evidence of a stable 100% win rate.
- The RANGE development maximum drawdown diagnostic is 17.66 R, a material adverse-path warning; it is descriptive, not a portfolio-level risk estimate.

Consequently, no split passes, and no hypothesis passes the wave-level acceptance gate.

## Decision and next work

1. Keep all three hypotheses `NOT_ACCEPTED`; do not tune thresholds or choose a cost scenario based on observed performance.
2. Keep 2024 exploratory and explicitly non-pristine; do not describe it as independent untouched OOS.
3. Before any future cost-verified study, obtain authoritative fee-tier evidence and a separately specified execution/slippage measurement protocol. Historical OHLCV bars cannot verify actual fills, spread, or slippage.
4. If the project continues research, the next useful step is an evidence-quality/cost-provenance workstream—not a parameter sweep. Define the cost source, measurement window, instrument/venue, maker/taker assumptions, fill model, spread sampling, and reproducible slippage estimator before scoring another cohort.
5. Do not open 2025. The frozen gates have not passed in both earlier splits.

## Authority and immutability

Research only. No strategy acceptance, candidate-generation authorization, Mother authority, Risk Gate changes, production imports, training, tournament, Paper/Live activation, orders, service restart, deployment, or merge to main. The six historical journals, persisted Black Box memory, source data, and 2025 seal remain unchanged.
