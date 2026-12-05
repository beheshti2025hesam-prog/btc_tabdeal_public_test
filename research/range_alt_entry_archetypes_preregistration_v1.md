# Range V2 Alternative Entry Archetypes — Preregistration v1

- Preregistered at: 2026-12-05 13:38 UTC
- Scope: research only; Gate.io public Spot BTC_USDT; 15m setup with actual 1h/4h context and actual 1m forward-outcome candles
- Parent implementation: Range V2 policy 2.0.0-research
- Authority: none. No Paper candidate, Confirmation, Risk, order, execution, or capital authority.
- Threshold policy: existing Range V2 quality gates remain frozen. This experiment does not weaken or replace them.

## Research question

Can a distinct entry archetype find valid entries on windows that already satisfy every existing Range V2 quality gate but fail only the current same-candle sweep/reclaim entry condition?

The experiment is deliberately restricted to those windows. It must not reinterpret trending or poor-quality windows as ranges.

## Frozen sample-selection rule

A 15m observation is eligible only when all conditions below hold:

1. Existing Range V2 evaluator returns NO_CANDIDATE with first reason NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL.
2. Independent Range diagnostics return COMPLETE and exact first-failure parity.
3. The diagnostics report exactly one failed predicate: boundary_sweep_reclaim_reversal. Every range-width, persistence, two-sided interaction, touch-separation, range-classifier, trend-strength and HTF-pressure predicate must PASS.
4. All inputs are closed, canonical Gate.io Spot candles. 15m/1h/4h windows are aligned to the observation close and gap-free.
5. No future candle is used to select or construct a signal.

All other windows are excluded from this alternative-entry experiment. Their rejection reasons remain valid and are not relaxed.

## Hypothesis H1 — Multi-candle sweep then reclaim

Use the existing V2 range boundaries and quality features. Inspect only the three immediately preceding closed 15m candles for the most recent qualifying sweep candle.

LONG:
- A prior candle has low below the frozen lower boundary and closes at or below that boundary.
- The current closed candle reclaims above the lower boundary and closes within the lower 30% of the frozen range width.
- The current candle is bullish.
- RSI(14) is below 45 and rising; MFI is rising and below 60.
- Entry reference is current close; stop is the lower of the sweep/current lows minus 0.15 ATR; target is range midpoint.

SHORT is the exact mirror:
- A prior candle has high above the upper boundary and closes at or above that boundary.
- Current candle reclaims below the upper boundary and closes within the upper 30% of the range.
- Current candle is bearish.
- RSI(14) is above 55 and falling; MFI is falling and above 40.
- Entry reference is current close; stop is the higher of the sweep/current highs plus 0.15 ATR; target is range midpoint.

If both directions qualify, the observation is ambiguous and produces no signal. The most recent qualifying prior sweep candle is used; no best-of-window selection.

## Hypothesis H2 — Boundary rejection / rotation without a sweep

Use the same frozen V2 range boundaries, quality gates and reversal evidence.

LONG:
- Current low does not break below the lower boundary and is within 0.35 ATR above it.
- Current close is above the lower boundary and within the lower 30% of range width.
- Lower wick/body is at least 1.25.
- RSI(14) is below 45 and rising; MFI is rising and below 60.
- Entry reference is current close; stop is current low minus 0.15 ATR; target is range midpoint.

SHORT is the exact mirror:
- Current high does not break above the upper boundary and is within 0.35 ATR below it.
- Current close is below the upper boundary and within the upper 30% of range width.
- Upper wick/body is at least 1.25.
- RSI(14) is above 55 and falling; MFI is falling and above 40.
- Entry reference is current close; stop is current high plus 0.15 ATR; target is range midpoint.

If both directions qualify, the observation is ambiguous and produces no signal.

## Frozen cost and forward-outcome protocol

- Cost assumptions: 5, 10, 15 and 30 bps round-trip. These are scenarios, not verified exchange fees or fills.
- For each scenario, require positive net reward and net RR >= 1.20, matching the existing V2 research floor.
- Entry is a 15m close reference, not an execution fill. No slippage/fill precision is inferred.
- Outcome horizon is the next 24 hours, using exactly 1,440 contiguous closed 1m candles beginning at the 15m observation close.
- If the full 1m horizon is unavailable, mark PENDING; do not shorten the horizon.
- If stop and target are both touched in the same 1m candle, mark AMBIGUOUS; do not choose the favorable ordering.
- Otherwise classify first stop, first target, or NO_BARRIER_24H. Include cost-adjusted return/R only as a hypothetical reference.
- Report chronological train/holdout partitions. No random shuffling.

## Reporting and promotion guardrails

Report separately for H1 and H2:
- eligible windows, signal count, overlapping signal count, direction counts;
- cost-pass counts at each frozen cost scenario;
- 24h complete, pending, target-first, stop-first, ambiguous and no-barrier counts;
- gross and cost-adjusted R distribution, expectancy, drawdown and chronological holdout results;
- exact input hashes, policy version and sample bounds.

A small sample is descriptive only. No family promotion or threshold change is permitted unless at least 100 matured unique observations exist overall, at least 30 matured observations exist in chronological holdout, all four cost scenarios remain positive after costs, and independent review accepts the evidence. This is a minimum research gate, not an automatic activation rule.

## Non-goals

- No change to Range V2 thresholds, classifier, persistence, width, trend or HTF filters.
- No weakening of news, Confirmation, Risk or Paper gates.
- No adding Range to Mother candidates.
- No use of future candles in signal construction.
- No live or Paper execution, no capital mutation and no performance claim from assumed costs.
