# Range v2 — Gate Evidence and Calibration Audit
**Date:** 2026-12-20  
**Status:** READ-ONLY DIAGNOSTIC / NO THRESHOLD CHANGE / NO PROMOTION

## Scope and provenance

This audit reads the active immutable HES release:
`4f0d9365a39b650e9509bc43d154cd6927330f7b`

The active engine is `forward/range_strategy_engine_v2.py`. The current read-only shadow report is:
`data/forward/range_strategy_v2_forward_shadow_latest.json`

Source evidence recorded by that report:
- Gate.io Public Spot BTC_USDT 15m: 4,707 closed rows, 2026-11-01 06:00 UTC through 2026-12-20 06:45 UTC; SHA-256 `1f79412ca234eb1087f94cb7e06121d5921297906d4c53bd2bfdb7b35904e865`.
- Gate.io 1h: 1,862 rows; SHA-256 `5f37bb9303ac692606f5ea02187649e1d90b1e204534000baa6e19c80dd333c5`.
- Gate.io 4h: 840 rows; SHA-256 `303777fec1532f7ff1461402aef0099deae960082a5d73035f03a6ac0cb512a4`.
- Gate.io 1m: 64,595 rows; SHA-256 `c8693e7fdf33db7165c4f8fa8522343923417584814a93427a4682414ff039ad`.

The report is a historical read-only replay. It is not a live paper order or independent OOS study. All costs in it are assumptions, not verified fills or fee schedules. Candidate generation and execution remain disabled.

## First-failure attribution

There are 4,488 evaluated snapshots after the 219-bar warmup. Mutually exclusive first-failure counts in the latest shadow report:

| First failure | Count | Share |
|---|---:|---:|
| RANGE_CLASSIFIER_NOT_CONFIRMED | 2,134 | 47.6% |
| BOUNDARY_TOUCHES_NOT_PERSISTENT | 1,828 | 40.7% |
| TREND_STRENGTH_TOO_HIGH | 254 | 5.7% |
| RANGE_WIDTH_OUT_OF_BOUNDS | 219 | 4.9% |
| NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL | 53 | 1.2% |
| **Total** | **4,488** | **100%** |

The classifier and boundary-touch gates account for 88.3% of first failures. This identifies where evidence should be audited; it does not prove that either threshold is wrong.

## Gate decomposition using the active engine and shared indicator utility

A read-only recomputation over the same 15m source and active-release indicator functions decomposed the first two gates without changing the engine:

### Classifier gate

Among snapshots reaching the classifier after width, persistence and touch checks:
- Choppiness-only failure (`CHOP < 58`, ER passes): 1,322.
- Efficiency-Ratio-only failure (`ER > 0.25`, CHOP passes): 101.
- Both fail: 711.
- Both pass: 307.

Thus CHOP is involved in 2,033 of 2,134 classifier rejections; ER is involved in 812. The current thresholds are a conjunctive filter, and their interaction—not a single scalar threshold—must be studied.

Across all 4,488 eligible snapshots, descriptive quantiles were:
- Choppiness: p10 36.256, p25 42.391, median 49.279, p75 55.296, p90 60.351.
- Efficiency Ratio: p10 0.0348, p25 0.0921, median 0.1999, p75 0.3344, p90 0.4680.

Within the 2,441 snapshots that passed width, persistence and boundary-touch checks, classifier-feature quantiles were:
- Choppiness: p10 37.966, median 50.149, p90 60.733.
- Efficiency Ratio: p10 0.0316, median 0.1787, p90 0.4253.

These are descriptive in-sample/forward-shadow diagnostics only. They are not a basis for selecting new cutoffs.

### Boundary-touch persistence gate

Among snapshots that passed width and close-persistence checks and had at least two touches on each side, 1,828 failed the 12-bar minimum separation rule:
- Lower-side separation only: 990.
- Upper-side separation only: 597.
- Both sides: 241.
- Both sides passed: 2,441.

Median touch counts were 10 lower-side and 11 upper-side. The dominant issue is therefore not simply too few touches; it is the temporal span between the earliest and latest qualifying touches on at least one boundary.

Touch-span quantiles among those snapshots:
- Lower side: p10 8 bars, median 19, p90 53.
- Upper side: p10 8 bars, median 22, p90 51.

## Interpretation and next tests

1. **Do not loosen either gate.** The current data has already been used for monitoring and historical exploration; tuning cutoffs against it would create selection bias.
2. **Classifier evidence study:** evaluate whether CHOP and ER add independent predictive value for *subsequent* outcomes, using frozen features and chronological partitions. Include ablations (CHOP-only, ER-only, both) as diagnostic comparisons, not as immediate production candidates. Measure calibration and outcome quality, not candidate count alone.
3. **Boundary evidence study:** test whether touch timing, clustering, and boundary stability predict subsequent range continuation/reversal outcomes. Distinguish repeated touches clustered in time from genuinely independent boundary interactions. Do not replace the 12-bar separation rule until an independently preregistered hypothesis proves value.
4. **No look-ahead:** calculate every feature from candles available at the snapshot time; use next-open entry semantics and conservative outcome resolution.
5. **Independent data:** use a new preregistration and an untouched prospective holdout. Existing 100-day and 90-day overlapping development samples and this monitored 50-day shadow segment are not independent confirmatory evidence.
6. **Costs:** the shared verifier currently remains UNVERIFIED. Existing Tabdeal evidence has only six fee observations and no historical arrival-reference slippage series; the 32 bp round-trip value is a stress assumption, not a verified cost. Funding/borrow and other venue charges remain separate requirements.

## Safety boundary

This document makes no runtime change. Range v2 remains frozen. H3-FA remains research-only and not viable on its development sample. CER-01 is a separate hypothesis in its own draft preregistration. No Mother, Confirmation, News, Risk, router, production Journal, Paper/Live, scheduler, service, or execution authority is changed. No deployment, merge, activation, or orders are authorized by this audit.
