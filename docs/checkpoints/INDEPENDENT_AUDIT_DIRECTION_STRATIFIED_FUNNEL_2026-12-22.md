# Independent Audit Synthesis — Direction-Stratified Range Funnel
Date: 2026-12-22
Scope: documentation-only research checkpoint for PR #739. No strategy code, thresholds, datasets, runtime state, or execution policy changed.

## Executive decision

Keep PR #739 OPEN / DRAFT / UNMERGED and retain isolated research mode. Do not promote Range v2, change thresholds, deploy, enable Paper/Live, or place orders.

The evidence does not establish profitability, structural failure, or a permanent low-opportunity market law. The current outcome sample is tiny and exploratory. The next work is measurement, not strategy modification.

## Evidence currently reported

- Full-resolution stride-1 scans: 2023 35,040 windows -> 2 unique base-engine candidates; 2024 exploratory 35,136 -> 4 candidates.
- Across the six candidates: four SHORT candidates were rejected by the Spot-only execution constraint; two LONG candidates reached Spot replay and both resolved at -1R.
- 2024 is exploratory, not independent holdout. 2025 remains sealed and must not be accessed.
- The separately described ER64 experiment reported 25 candidates, 15 Spot-blocked SHORTs and 8 replayed LONG entries (6 STOP / 2 TARGET; gross -1.5391R). Do not add these 8 outcomes to the six baseline candidates as if independent: overlap and candidate identity across experiments must be reconciled. ER64 is frozen and must not be rerun or promoted.
- Window-level gate rates are descriptive over highly overlapping stride-1 windows, not independent sample counts or event-level confidence estimates.

## Critical interpretation

The direction skew is a high-value diagnostic lead, not yet a confirmed funnel root cause. The reported 4/6 and 15/25 ratios describe final candidate sets from two different configurations. They do not yet show the LONG:SHORT ratio at each generation and gate stage, nor prove that technical gates are misaligned with Spot execution.

The Spot-only short rejection is a hard execution constraint, not evidence that the Range signal logic is defective. Preserve this distinction in every report.

## Three audit issues to resolve before new hypothesis tests

1. **Experiment identity and overlap.** Reconcile the baseline six and ER64 25 by stable structural event identity, including direction, sweep timestamp, range/boundary identity, and source configuration. Report overlap, additions, removals, and the exact classifier predicates. Do not rerun ER64.
2. **Direction-stratified event funnel.** For each unique structural event, record direction and each existing gate's pass/fail, first rejection, all rejection flags, Spot eligibility, and dedup status. Report stage-level LONG/SHORT counts and ratios. Preserve window-level counts only as a separate descriptive diagnostic.
3. **Outcome-free telemetry and data integrity.** Produce a per-event trace without outcome columns for the first pass. Include source timestamps, feature availability/closed-candle times, feature values, gate decisions, stop distance/entry geometry, and provenance hashes. Add cutoff/truncation tests proving no value changes when data after the decision timestamp is removed.

## Required trace schema

Minimum fields:
- run_id, pinned_commit, dataset_id, source_hashes, timeframe, decision_timestamp_utc
- structural_event_id, range_id/boundary_id, direction, sweep_timestamp_utc
- feature name/value/timeframe/last_source_candle_close
- CHOP14 pass/fail, ER20 pass/fail, ADX per timeframe pass/fail, boundary separation pass/fail
- sweep depth, wick/body, reclaim, close confirmation, RSI/MFI state, timing predicates
- each gate's pass/fail, first_rejection_reason, all_rejection_reasons
- dedup_group_id, duplicate_of, Spot_execution_eligibility
- entry reference and stop distance geometry, without future outcome fields

Do not populate or inspect future MFE/MAE in this outcome-free trace. A separately authorized second phase may calculate forward excursion for every pre-defined event cohort after the event definitions and analysis plan are frozen.

## Statistical safeguards

- Never treat 70,176 overlapping windows as 70,176 independent observations.
- Never pool baseline and ER64 replay outcomes without event-level overlap reconciliation.
- Do not infer a strategy win rate or expectancy from 2 baseline outcomes or 8 ER64 outcomes.
- Determine sample-size requirements by prospective power analysis using a pre-specified effect size, event dependence assumptions, and confidence interval objective; do not use an arbitrary universal minimum such as 30 trades.
- Record all prior 2023–2024 feature/gate explorations and account for multiple testing. 2023–2024 are development/exploratory data, not clean confirmation.
- Keep transaction costs unverified until Tabdeal fee, spread, and slippage inputs are independently measured.

## What must remain frozen

- CHOP14, ER20, ADX, boundary separation, touch-span, sweep/reclaim and all other strategy thresholds.
- Entry, stop, target, exit, Spot-only eligibility, and replay sequencing.
- ER64 substitution: no rerun, no promotion.
- 2025 dataset: sealed; do not read, hash, sample, or use.
- PR #739: no merge, deployment, Paper/Live activation, orders, or capital mutation.

## Ranked next actions

1. Reconcile baseline vs ER64 event identities and exact experiment predicates using existing artifacts only.
2. Build the outcome-free, event-deduplicated direction-stratified gate trace and joint failure matrix.
3. Audit trace provenance, feature parity, timestamp/candle-close alignment, look-ahead and cutoff invariance.
4. Only after the event cohort and analysis plan are frozen, plan a separately controlled forward-excursion study; do not tune thresholds on its results.

## Acceptance criteria for this diagnostic phase

- Reproducible run on a pinned commit and authorized 2023/2024 exploratory inputs only.
- Stable structural event IDs and explicit deduplication audit.
- LONG/SHORT counts at generation and every gate stage.
- All-gate joint failure matrix and first-rejection attribution.
- No outcome fields in the first-pass trace.
- Automated cutoff/look-ahead tests and research/production feature parity evidence.
- Exact input/code hashes and a report that labels 2024 exploratory.
- No changes to policy, thresholds, sealed data, or execution state.

## Status

This checkpoint records a research plan and interpretation. It does not claim that the direction skew is causal or that any code defect is confirmed. No code changes or data replays were performed for this checkpoint.
