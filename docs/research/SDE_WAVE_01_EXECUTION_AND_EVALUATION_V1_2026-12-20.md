# SDE Wave 01 — Evaluator and Execution Contract V1

**Status:** Research implementation; no historical outcomes scored by this PR.
**Date:** 2026-12-20 UTC.

## Reuse boundary

SDE does not fork or reimplement trade outcome resolution. It dynamically loads the shared `research/historical_candidate_eval_v1.py` contract from the pinned PR #703 head commit `fa6311c7708391fd04abf7a929b07ba7673ddd81`. The CI workflow checks out that exact commit under `deps/historical-evaluator` and runs both evaluator test suites. Any future dependency change must be deliberate, reviewed, and hash-pinned.

SDE owns only:
- the three preregistered signal predicates;
- causal mapping of the frozen 4h regime labels to 15m signal closes;
- ATR14 and target/stop construction required by the preregistrations;
- event metadata, data/provenance hashes and the multiple-testing layer.

The shared evaluator owns:
- next-open preparation where applicable;
- OHLC stop-first resolution and adverse stop-gap fills;
- fee, slippage, conversion and funding accounting;
- chronological non-overlap and resolved/censored outcome semantics.

## Frozen runtime parameters

- Entry timeframe: closed 15m bars, next contiguous 15m open.
- Regime timeframe: SDE-REGIME-02 V2, 55 closed 4h bars.
- ATR: Wilder ATR(14), computed causally through signal candle.
- Max holding: 48 15m bars.
- Initial target: 2R for Bull/Bear; fixed opposite range quartile for Range.
- Stop buffer: 0.10 × ATR14.
- Costs: 20 / 30 / 32 / 40 / 50 bps round-trip scenarios; 32 bps is primary and unverified.
- Instrument-cost model: Tabdeal Professional Leverage stress assumptions, 1x baseline only; no liquidation model or 15x–20x claim.

## Event and outcome semantics

- A signal is timestamped at the signal candle close; entry timestamp is the next candle open.
- Entry price is the actual next candle open, and Bull/Bear 2R targets are computed from that fill.
- A next-open gap through stop or target is recorded as NO_TRADE, not as a filled trade.
- Each hypothesis has an independent non-overlap group.
- Every bar should be represented in the event stream as SIGNAL or NO_TRADE with an explicit reason. Outcome streams retain RESOLVED, CENSORED, OVERLAP_EXCLUDED and REJECTED states.
- Every event binds the hypothesis/preregistration, evaluator, dataset, candle and regime-policy hashes.
- 2025 is sealed in the first execution pass; it is not read or scored until each hypothesis passes both earlier split gates.

## Statistical layer

- Net R, net PF, win rate and Wilson interval are reported per split and cost scenario.
- Primary 32 bps results use 5,000 UTC calendar-month block bootstrap replicates, seed 20261220.
- One-sided bootstrap p-values are corrected across the three preregistered hypotheses using Holm-Bonferroni at family-wise alpha 0.05.
- No parameter sweep or post-result rule edits. Underpowered hypotheses remain INSUFFICIENT_EVIDENCE.

## Safety

Research only. No production strategy changes, Mother decision authority, Risk Gate changes, production Journal mutation, Paper activation, execution, leverage activation, VPS deployment, merge to main or orders.
