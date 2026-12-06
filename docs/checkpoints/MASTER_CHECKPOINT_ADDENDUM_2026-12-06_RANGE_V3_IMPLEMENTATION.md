# Master Checkpoint Addendum — Range v3 Research

**Date:** 2026-12-06
**PR:** #588 — feat(range): preregister and implement isolated Range v3 research
**Status:** DRAFT / HOLD / RESEARCH ONLY

## Frozen decision

- Range v2 remains frozen and unchanged as the control.
- Range v3 tests only H3-FA: a closed candle breaches and closes outside a structurally bounded range, followed by a later closed candle re-entering within three bars.
- Same-candle wick/reclaim is excluded.
- Frozen parameter grid remains 16 configurations; SHA-256 d30aeec5d5a8520e75dddb9596f6230271ad0f6a7ad08999f50079e5d871a1d4.
- Existing 100-day Gate.io BTC_USDT 15m source is development data only. The overlapping 90-day run is not independent evidence.
- The 52 candles collected after the 100-day endpoint are excluded from prospective holdout. No holdout has started.

## Initial Train result and implementation correction

The first train-only run evaluated all 16 configurations and emitted zero candidates. Validation was not run and no configuration was selected.

A follow-up diagnostic found that the implementation selected the last two confirmed pivots and rejected the boundary if those two were less than eight bars apart. This did not correctly implement the preregistered minimum-separation rule: an earlier pivot may satisfy the minimum separation even when the immediately preceding pivot does not.

Correction made without changing any threshold or grid value:
- Keep the latest confirmed pivot as the right member.
- Select the most recent earlier confirmed pivot at least eight bars before it.
- Apply the same frozen cluster-tolerance test to that pair.
- If no such pair exists, reject the boundary.

The initial report and its diagnostic are preserved under research/range_strategy_v3/ and explicitly marked superseded/diagnostic-only. The initial run did not inspect Validation or the prospective holdout.

## Current implementation

- Isolated engine: forward/range_strategy_engine_v3.py
- Research journal: forward/range_strategy_v3_journal.py
- Chronological replay: scripts/run_range_strategy_v3_research.py
- Tests: tests/strategy/test_range_strategy_engine_v3.py and tests/strategy/test_range_strategy_v3_research_runner.py
- Candidate entry reference remains the next contiguous 15m open; signal close is not used as a fill.
- Stop/target ambiguity is stop-first when lower-timeframe evidence is unavailable.
- Costs are 5/10/15/30 bp assumptions; actual execution fees/slippage remain unverified.
- Historical News context is unavailable and is not inferred.

## Next gate

Run the corrected implementation on the Train partition only. Do not inspect or run Validation unless the corrected Train run satisfies the preregistered minimum of 100 resolved non-overlapping events and positive mean net R at 15 bp. Do not widen the grid, relax thresholds, or start the prospective holdout before code/config hashes are frozen.

All authority flags remain false:
candidate_generation_authorized=false, mother_selection_eligible=false, execution_enabled=false, orders_placed=false.

No v2 edits, router/Mother/Confirmation/Risk changes, production Journal writes, Paper/Live activation, deployment, service restart, merge, or orders.

## Corrected Train result

The corrected Train-only run completed on the frozen 100-day source and the unchanged 16-configuration grid:

- Status: INSUFFICIENT_DEVELOPMENT_EVENTS.
- No configuration selected; Validation was not run.
- Only one underlying market event appeared across the grid. Eight parameter combinations emitted that same event; these are not eight independent observations.
- The event was SHORT, signalled at 2026-10-11 03:00 UTC. The next 15m open was 83,082.1; the midpoint target was reached on the next candle.
- Cost sensitivity for that one event: +0.2595R at 5 bp, -0.0848R at 10 bp, -0.2812R at 15 bp, and -0.5628R at 30 bp.
- At the primary 15 bp assumption, the only resolved event was negative after costs. The 100-event and positive-expectancy gates both fail.
- The dominant remaining rejection is unclustered upper swing pivots (13,007 boundary rejections for the 0.50 ATR cluster setting in the report); the tighter 0.25 ATR setting rejects still more.
- Eight config-specific evaluation records for the same underlying event were preserved in the research JSONL journal.

Decision: H3-FA is not viable for promotion on this development sample. Do not widen the cluster tolerance, lower the evidence requirement, run Validation, or start a prospective holdout for this hypothesis. Keep v2 frozen and H3-FA research-only. Any different Range family must have a distinct hypothesis, a new preregistration, and its own untouched prospective holdout.

## Final local validation

- Full repository regression after the pivot-pair correction and journal-path hardening: 1,837 passed, 84 subtests passed.
- Focused Range v3 engine and replay tests: 28 passed.
- The corrected Train report, single-event audit, and idempotent candidate journal are preserved in research/range_strategy_v3/.
- PR #588 remains Draft/HOLD pending exact-head GitHub Actions. No merge or deployment.
\n