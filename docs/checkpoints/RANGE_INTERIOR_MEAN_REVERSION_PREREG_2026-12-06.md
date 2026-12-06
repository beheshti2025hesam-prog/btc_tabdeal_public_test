# HES Range Interior Mean-Reversion — Preregistration

**Date:** 2026-12-06  
**Hypothesis ID:** HES-RANGE-IMR-01  
**Status:** PREREGISTERED / RESEARCH ONLY / NOT ACTIVE / NO PAPER ELIGIBILITY  
**Base:** integration snapshot `493cf4fda9f67e709f81c207e0e45869aecdcedc`  
**Market/data contract:** Gate.io Public Spot BTC_USDT; closed 15m candles; 1m is not used for setup generation.  
**Family concept:** interior deviation-to-VWAP reversion. This is a new hypothesis, not a modification of Range v2 boundary sweep/reclaim or H3-FA failed-auction/re-entry.

## 1. Falsifiable hypothesis

During a confirmed RANGE regime, when price is materially displaced from a rolling, prior-only 64-bar volume-weighted mean and a closed 15m candle begins to reverse that displacement without touching or sweeping the outer range boundary, price may revert to the frozen VWAP reference often enough to produce positive net expectancy after realistic round-trip costs.

Null hypothesis: these signals do not produce positive net expectancy after costs, or their apparent edge disappears under chronological out-of-sample evaluation.

No profitability is presumed.

## 2. Separation from existing families

- No swing-pivot clustering, upper/lower range boundary touch counting, sweep, breakout, reclaim, wick/body rule, RSI/MFI reversal gate, or midpoint target.
- No H3-FA breach/re-entry state machine.
- No reuse or tuning of the v2/H3-FA parameter grids.
- The existing regime classifier may supply the RANGE label as an upstream context fact only; this hypothesis does not redefine or tune regime classification.
- The setup is an interior displacement relative to rolling VWAP. The target is that VWAP frozen at signal time, not the range midpoint or a boundary.

## 3. Causal feature and signal contract

For each eligible signal close at index t:

1. Input consists only of contiguous, closed 15m candles. Candle t must be fully closed at observed_at; no future candle or incomplete higher-timeframe candle may be read.
2. Compute the reference VWAP from exactly the preceding 64 candles, indices [t-64, t-1], excluding signal candle t:
   `VWAP64 = sum(quote_volume) / sum(base_volume)`.
   Reject if either volume field is missing, non-finite, negative, or the denominator is zero. The venue volume semantics must be qualified before any result is accepted.
3. Compute ATR(14) using data available through t. Define signed displacement `D_t = (close_t - VWAP64) / ATR14_t`.
4. LONG setup: prior close is at or below `VWAP64 - z*ATR14_t`; signal close is higher than prior close, remains below VWAP64, and is at least `z*ATR14_t` below VWAP64.
5. SHORT setup: prior close is at or above `VWAP64 + z*ATR14_t`; signal close is lower than prior close, remains above VWAP64, and is at least `z*ATR14_t` above VWAP64.
6. Signal candle's low/high must remain strictly inside the independently supplied current RANGE envelope. If the range envelope is unavailable, stale, not causally timestamped, or touched/breached, return NO_CANDIDATE. This prevents edge-sweep signals from entering this family.
7. Only one active observation per direction/configuration is allowed. No overlapping trades. A new signal is ignored until the prior observation resolves or expires.

The frozen VWAP reference, ATR, range envelope, regime provenance, signal close, and all input hashes must be recorded with each event.

## 4. Frozen configuration grid

The complete Cartesian grid is stored in `docs/checkpoints/RANGE_INTERIOR_MEAN_REVERSION_GRID_2026-12-06.json` and SHA-256 `6ceb815c1145d3bf7ef4b19213eecfe855b7eba768a99276062dbe278fb22971`.

- Deviation threshold z: 1.5, 2.0, 2.5 ATR.
- Stop distance: 0.75, 1.00, 1.25 ATR from next-open entry.
- Maximum holding period: 8 or 16 completed 15m candles.
- Total: 18 configurations.
- No parameter additions, removals, or threshold changes after observing outcomes. Any change requires a new hypothesis ID and untouched data.

## 5. Execution-neutral chronological replay

- Entry: next contiguous 15m candle open after signal close. Missing next candle or gap invalidates the event.
- Target: VWAP64 frozen at signal time. Do not recalculate target after entry.
- Stop: next-open entry price plus/minus the frozen stop-distance times signal ATR, on the adverse side.
- If stop and target both touch in one candle, resolve stop first (conservative).
- If neither resolves within the configured maximum holding period, exit at the close of the final eligible candle.
- If the market gaps through the stop, fill at the worse observed open, not the stop price.
- Include all costs in R accounting. Report 5/10/15/30 bp round-trip scenarios; these are assumptions until verified fills/fees/spread/slippage are available.
- Do not use exchange execution candles as analytical source. Gate.io public spot remains the research data source.

## 6. Data partitions and anti-leakage

- Existing 100-day H3-FA development file is not an independent holdout for this hypothesis. It may be used only for code-path smoke tests after the protocol is frozen; its outcomes must not select parameters or establish edge.
- First research run uses a separately acquired, hash-pinned chronological development dataset. Split chronologically 60/20/20 into Train/Validation/Test with a 64-bar embargo between partitions and no overlapping event windows.
- Train may select at most one configuration only if all Train gates pass.
- Validation is one-shot and reject-only. If it fails, stop; no retuning on Validation.
- Test remains sealed until the Train and Validation decisions are documented.
- A genuinely prospective holdout must start after preregistration and use newly arriving closed candles. It cannot be backfilled from the same historical file.

## 7. Acceptance / rejection gates

A configuration is eligible for further review only if all are satisfied:
- At least 100 resolved, non-overlapping Train events.
- Positive mean net R at the primary 15 bp round-trip cost assumption.
- Project strict paper-quality target of greater than 90% net win rate, reported alongside sample size and uncertainty; never manufacture it by excluding losses or unresolved events.
- Positive expectancy at 5/10/15/30 bp sensitivity or a documented, independently verified cost ceiling that explains any failure.
- Drawdown, consecutive-loss tail, exposure duration, and regime-transition failure rates within preregistered limits; limits must be set before outcomes are inspected.
- Validation and independent Test do not materially contradict Train.
- No configuration selection by gross return, raw signal count, or best-looking isolated trade.

If no configuration passes, record INSUFFICIENT_EVIDENCE / REJECTED. Zero candidates and NO_TRADE are valid outcomes.

## 8. Required audit and Mother boundary

Every signal and NO_CANDIDATE decision must have a deterministic event ID, source/config/code hashes, timestamp, feature snapshot, all rejection reasons, and journal append acknowledgement. Every candidate must be replayable from source candles. The journal must distinguish:
- no signal,
- signal rejected by data/regime/envelope/cost gate,
- candidate emitted for research,
- next-open entry invalidated,
- stop/target/time exit,
- unresolved/expired event.

Mother may later observe a research summary only after separate review. This preregistration grants no candidate-generation, Confirmation, Risk Gate, Paper, Live, execution, or order authority. Trend remains unchanged. No production Journal or Router mutation is part of this phase.

## 9. Stop conditions

Stop immediately on data gaps, unqualified volume semantics, look-ahead, timestamp mismatch, event duplication, non-deterministic replay, journal reconstruction failure, or any accidental path to an actionable candidate. Preserve failed evidence; do not repair a failed hypothesis by changing its frozen rules.

## 10. Decision

HES-RANGE-IMR-01 is a falsifiable, interior-only mean-reversion research hypothesis. Implementation is permitted only as an isolated research module after this preregistration and grid are committed. No validation, promotion, Mother wiring, Paper/Live activation, deployment, or orders are authorized by this document.
