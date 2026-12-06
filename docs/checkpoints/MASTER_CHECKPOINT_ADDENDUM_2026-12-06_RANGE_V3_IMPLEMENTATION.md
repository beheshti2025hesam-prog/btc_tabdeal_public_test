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
