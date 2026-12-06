# HES Range Strategy v3 — Preregistration and Research Decision

**Date:** 2026-12-06  
**Status:** PREREGISTERED DESIGN / IMPLEMENTATION NOT YET VALIDATED / RESEARCH ONLY  
**Family version target:** `hes-range-mean-reversion-v3.0.0-research`  
**Primary market:** Gate.io Public Spot BTC_USDT; 15m setup timeframe  
**Control:** Frozen `hes-range-mean-reversion-v2.0.0-research`  
**Authority:** `candidate_generation_authorized=false`, `mother_selection_eligible=false`, `execution_enabled=false`, `orders_placed=false`

## 1. Decision

Keep Range v2 unchanged as the frozen control. Do not loosen its filters and do not alter its thresholds based on its zero-candidate audit.

Develop v3 as a separate, versioned research family. The v3 hypothesis changes the *event model*, not merely the v2 thresholds: a structurally bounded range may produce a failed-auction reversal when price breaches a confirmed boundary and then re-enters the range within a short, explicitly bounded number of closed candles. The re-entry may occur on a later candle; it is not required to happen on the same candle as the breach.

This is a testable hypothesis, not a claim that the setup exists often or is profitable. No v3 code, candidate, or performance result is implied by this preregistration.

## 2. Evidence motivating the new hypothesis

- The 100-day source contains 9,600 gap-free closed 15m candles from 2026-08-27 18:15 UTC through 2026-12-05 18:15 UTC; SHA-256: `185df68cd1bd73fdd5373d551507332a336c92ec86bcbddf808ee22e20ecfd3a`.
- On that source, the frozen v2 engine was evaluated on 6,074 valid closed snapshots and emitted zero Range research candidates, even under an explicitly unverified zero-cost discovery screen.
- First-failure attribution was: classifier not confirmed 2,812; boundary touches not persistent 2,496; trend strength too high 376; width out of bounds 322; no unambiguous same-candle sweep/reclaim 68. These are mutually exclusive first-failure reasons, not independent gate counts.
- The earlier 90-day source overlaps the 100-day source. It is prior research, not independent OOS evidence.
- The latest forward candle file had 52 contiguous 15m bars after the 100-day source endpoint, through 2026-12-06 07:15 UTC. These bars are insufficient for validation and are not scored as v3 holdout data.

The evidence points to two candidate-generation design questions worth testing: whether confirmed swing structure describes range boundaries more robustly than rolling low/high quantiles, and whether a bounded multi-candle re-entry event is more observable than a same-candle wick/reclaim. It does **not** justify weakening any v2 condition.

## 3. Single primary hypothesis

**H3-FA — Multi-bar failed-auction re-entry**

In a range established from causally confirmed swing structure, an excursion beyond the upper or lower boundary followed by a close back inside within a fixed short horizon may create a mean-reversion research setup toward the range midpoint.

- Lower-boundary breach followed by re-entry: LONG hypothesis.
- Upper-boundary breach followed by re-entry: SHORT hypothesis.
- The event is one breach episode, not one candidate per candle. Repeated re-entry candles during the same episode must not duplicate the event.
- A boundary break that remains outside beyond the preregistered re-entry horizon invalidates that episode; it must not be relabeled as a reversal later.
- No separate interior-mean-reversion or breakout-continuation strategy is included in this confirmatory v3 experiment. Such ideas require their own preregistration and multiplicity accounting.

## 4. Causal feature and event contract

The implementation must satisfy all of the following. Exact tunable numeric parameters are selected only on the development partitions in Section 5, recorded in a frozen configuration, and never tuned on the prospective holdout.

### 4.1 Boundary discovery

- Use confirmed 15m swing pivots, not the v2 rolling 10th/90th percentile boundary calculation.
- A pivot may be used only after its right-side confirmation candles have closed. The initial implementation proposal is a symmetric two-bar left/right pivot; the pivot timestamp remains the original pivot bar, while its availability timestamp is the close of the final confirmation bar.
- Build upper and lower boundary clusters from confirmed pivots in a finite prior-only lookback. The lookback and cluster tolerance are selected from the frozen grid. Minimum pivot count (two per side) and minimum separation (eight bars) are fixed, not tuned.
- Boundary values are derived deterministically from the qualifying pivot cluster (median pivot price). The current signal candle is excluded from boundary construction.
- The range-state filter is structural: repeated upper and lower pivots plus a bounded share of closes remaining inside the envelope. CHOP and Efficiency Ratio may be recorded as diagnostic features, but v2's hard CHOP/ER conjunction is not copied into v3 by default.
- Any 1h/4h context must use fully closed candles available at the 15m decision timestamp. Resampled context must be labeled as derived from the same 15m source, not as an independent feed.

### 4.2 Failed-auction event

- A breach is measured against the already-confirmed boundary and normalized by ATR known at that time.
- The event begins on the first closed candle that breaches the boundary by the frozen minimum excursion **and closes outside that boundary**. A wick-only breach that closes back inside on the same candle is excluded; this keeps H3-FA distinct from v2's same-candle sweep/reclaim.
- Re-entry occurs only when a subsequent closed 15m candle closes back inside the same boundary. The maximum breach-to-re-entry horizon is fixed at three closed bars.
- The event is invalidated if the re-entry deadline expires, the range structure is invalidated, or required data are missing/gapped.
- Use the most extreme price from the breach episode for stop geometry. Do not use any candle after the re-entry decision to set the entry, stop, target, or features.
- Record breach time, re-entry time, boundary snapshot, ATR, excursion, pivot identities/availability times, and all input candle hashes in the candidate evidence.

### 4.3 Entry and outcome replay

- Research entry is the next contiguous 15m candle open after the re-entry candle closes. Never fill at the signal close.
- Stop is beyond the episode's extreme plus a train-selected ATR buffer. Initial target hypothesis is the range midpoint. Any alternative target is outside this preregistered experiment.
- Reject invalid geometry and report gross and net R separately.
- Maximum holding horizon is fixed at 64 closed 15m bars for the experiment. If neither stop nor target resolves, exit at the final permitted bar close.
- If stop and target both appear touched in one 15m candle and no complete lower-timeframe evidence can resolve order, use the conservative stop-first rule. A gap through the stop is filled at the bar open; do not assume a favorable fill.
- Do not use future pivots, future regime labels, future news, or post-entry values in signal features.

## 5. Development, validation, and holdout protocol

### 5.1 Historical development data

Use the existing 100-day file only as a **development dataset** for v3. Its exact source hash is listed in Section 2. The 90-day file is overlapping and must not be counted as another independent sample.

- Sort and verify all rows by canonical open time; require closed candles, unique timestamps, strict 900-second cadence, valid OHLCV, and a reproducible source hash.
- Split chronologically into 60% train, 20% validation, and 20% historical diagnostic partitions.
- Apply an embargo of at least the maximum outcome horizon (64 bars) at each partition boundary. No trade outcome may cross a partition boundary.
- Parameter selection occurs only on train. Validation is a one-shot reject-only check; it cannot select a different configuration or trigger retuning. The final historical 20% is reported once as a diagnostic after configuration lock; it is not independent OOS because the broader source and v2 research have already been examined.
- No random shuffle, random cross-validation, or same-sample retuning.

### 5.2 Limited parameter search and selection

The exact finite grid is frozen in `docs/checkpoints/RANGE_STRATEGY_V3_PARAMETER_GRID_2026-12-06.json` (SHA-256 `d30aeec5d5a8520e75dddb9596f6230271ad0f6a7ad08999f50079e5d871a1d4`). It contains 16 configurations: pivot lookback {64, 96} bars; pivot-cluster tolerance {0.25, 0.50} ATR; minimum breach excursion {0.10, 0.20} ATR; and stop buffer {0.10, 0.20} ATR. Fixed values: two left/two right pivot confirmation bars, at least two confirmed pivots per side, minimum pivot separation 8 bars, 64-bar containment window with 0.70 minimum close containment, three-bar breach-to-re-entry horizon, and 64-bar maximum holding horizon.

- The grid file and hash must be treated as immutable before the first v3 historical run. Do not expand the grid after seeing results.
- Train must contain at least 100 resolved, non-overlapping events for parameter selection. If it does not, stop with `INSUFFICIENT_DEVELOPMENT_EVENTS`; do not widen the grid or lower the sample requirement.
- Select one configuration on train by maximizing mean net R under the 15 bp round-trip assumption, constrained to valid causal data, non-overlapping events, and positive mean net R. Deterministic tie-breaks: lower max drawdown R, then higher resolved event count, then lexicographic config ID.
- Validation is a one-shot reject-only check of the selected configuration. It cannot trigger a new search, parameter change, or alternate winner. Zero resolved validation events means `VALIDATION_INCONCLUSIVE` and no prospective holdout starts; non-positive mean net R at 15 bp means `VALIDATION_REJECTED`. Positive validation expectancy means only `VALIDATION_NOT_REJECTED`, never acceptance. Report all 16 configurations and account for multiple comparisons; the best in-sample result is not proof of edge.
- If no configuration meets the train constraints or validation rejects it, stop and redesign under a new preregistration rather than widening this grid.

### 5.3 Prospective untouched holdout

- The prospective holdout begins with the first fully closed 15m candle after both this preregistration and the v3 code/configuration hashes are frozen (whichever is later). Previously collected candles, including the 52-bar post-endpoint segment noted above, are not part of this confirmatory holdout.
- Do not inspect holdout performance, tune parameters, change event definitions, or select among variants while the holdout is accumulating. Operational integrity checks (gaps, duplicates, source health) are allowed and must not expose outcome summaries.
- Keep the holdout sealed until it spans at least 90 calendar days **and** contains at least 100 resolved, non-overlapping candidate outcomes. If either condition is unmet, continue collecting; do not lower the sample requirement or manufacture a quota. If the candidate rate makes the requirement impractical, report that as a viability failure.
- If code or policy changes after the holdout starts, the changed version receives a new holdout start and a new version/hash. No retrospective relabeling.

## 6. Costs and evaluation

- Do not use a zero-cost model for candidate acceptance or performance claims.
- Report sensitivity at 5, 10, 15, and 30 bp round-trip cost assumptions. These are stress assumptions, not verified execution costs.
- The execution venue, account fee tier, spread, slippage, and actual fill model are not currently verified. Gate.io is the analysis data source, not a declared execution venue. No claim of realistic realized costs is allowed until those inputs are measured for the chosen execution venue.
- Report candidate frequency per 1,000 eligible 15m snapshots; resolved event count; win rate with 95% confidence interval; average/median net R; net expectancy; profit factor; maximum drawdown; tail loss/CVaR; holding duration; stop-gap frequency; and results by market regime and direction.
- Report overlapping-event suppression, invalidated episodes, missing-data rejects, and no-candidate outcomes. Do not suppress losing or inconvenient events.
- Preserve the project acceptance gates: at least 100 resolved eligible observations, strict paper win-rate target above 90%, positive net expectancy after verified costs, acceptable drawdown/tail risk, and stable chronological/independent OOS behavior. These are acceptance gates, not trade quotas or guaranteed outcomes. A high win rate without positive net expectancy is a failure.
- Historical News context is unavailable for the prior 100-day replay. Do not infer News readiness or News veto outcomes from that replay.

## 7. Required integration gates after research

A v3 research candidate must not be treated as a trade. Before any promotion review, prove the complete candidate-case path on the same provenance-bound snapshot:

1. Range v3 family evaluation and deterministic event identity.
2. Independent Confirmation/Consensus using its own evidence, not the Range signal relabeled as confirmation.
3. Risk Gate with explicit veto and NO_TRADE authority.
4. Mother adjudication across Range, Trend, News, Structure, and Risk.
5. Complete Journal write/read-back and deterministic decision reconstruction.
6. Counterfactual outcome tracking for both accepted and rejected/NO_TRADE opportunities, including costs and missed opportunities.

No Range v3 router eligibility, Mother selection, Paper activation, execution authority, or order path is included in this research implementation.

## 8. Stop conditions and safety boundary

Stop the experiment if causal timestamps cannot be proven, source gaps cannot be handled without lookahead, candidate identity is nondeterministic, event overlap cannot be controlled, the cost model is misrepresented, or the holdout is contaminated.

Until all research and integration gates pass:
- v2 remains frozen and unchanged.
- v3 remains research-only.
- `candidate_generation_authorized=false`
- `mother_selection_eligible=false`
- `execution_enabled=false`
- `orders_placed=false`
- No merge to main, deployment, service restart, production Journal write, News ledger mutation, policy mutation, Paper/Live activation, or order placement.

## 9. Immediate next engineering steps

1. Implement only the isolated v3 research engine, finite configuration grid, deterministic event journal, and tests in a separate branch/PR. Do not edit v2, the shared router, Mother, Confirmation, Risk, or production paths.
2. Verify the causal pivot availability timestamps and event-state machine with synthetic edge cases before historical evaluation.
3. Freeze and hash the v3 configuration before running the historical development partitions.
4. Run train/validation/historical-diagnostic once, publish every configuration result, and decide whether the hypothesis deserves prospective shadow collection.
5. Start the untouched prospective holdout only after the code/configuration hashes are frozen.

**Decision owner:** HES research workflow  
**Decision:** Proceed with v3 preregistration and isolated research design; do not activate or promote.
