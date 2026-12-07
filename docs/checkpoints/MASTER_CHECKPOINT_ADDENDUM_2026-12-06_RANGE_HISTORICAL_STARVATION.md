# Master Checkpoint Addendum — 2026-12-06 Range Historical Candidate Starvation

## Objective
Determine whether the Range v2 zero-candidate result was caused only by the recent Mother timestamp-binding defect or whether the current Range research policy itself is too selective on actual historical Gate.io Spot data.

## Data and method
- Source: Gate.io public Spot BTC_USDT, 15m closed-candle file:
  `/opt/hes-trade-agent/evidence/research/range_v2_gateio_oos_20261119_20261205/gateio_btcusdt_15m_closed_100d.jsonl`
- 9,600 closed 15m candles, gap-free.
- Source SHA-256: `185df68cd1bd73fdd5373d551507332a336c92ec86bcbddf808ee22e20ecfd3a`.
- Causal 1h and 4h candles were resampled only from contiguous closed 15m candles; no future candles were used.
- Evaluated 6,074 snapshots for which the engine had 220 closed candles available at each timeframe.
- Cost model used only as a discovery screen: `ZERO_COST_SCREEN_UNVERIFIED`, zero assumed round-trip cost, `verified=false`. This is not a realistic cost assumption and cannot approve a candidate.

## Result
- Research candidates: **0 / 6,074**.
- First-failure counts (mutually exclusive first-failure attribution):
  - `RANGE_CLASSIFIER_NOT_CONFIRMED`: 2,812
  - `BOUNDARY_TOUCHES_NOT_PERSISTENT`: 2,496
  - `TREND_STRENGTH_TOO_HIGH`: 376
  - `RANGE_WIDTH_OUT_OF_BOUNDS`: 322
  - `NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL`: 68
- Staging report:
  `/opt/hes-trade-agent/staging/range-historical-sweep-20261206.json`
- Report SHA-256: `92bf8e00071fb08a25d17f764635c3ec3bced8c7551f7d568df4dee67b845b30`.

## Prior research comparison (not independent OOS)
A separate earlier 90-day Range v2 report also recorded zero raw candidates (8,639 closed 15m candles, zero source gaps). Its source interval, 2026-08-06 through 2026-11-04, overlaps the current 100-day interval, 2026-08-27 through 2026-12-05. It is a separate prior research run, but **not an independent holdout** and must not be presented as independent OOS corroboration.

## Interpretation
- The timestamp defect in PR #587 was a real integration defect and is fixed, but it was not the reason for the historical zero-candidate result.
- Current Range v2 policy has not demonstrated candidate-generation viability on either historical study.
- First-failure counts identify where the policy most often stops, but do not establish which thresholds should change. No threshold or policy mutation is justified by these counts.
- Do not lower filters merely to manufacture candidates.
- A separate, versioned Range research hypothesis is needed, with preregistered changes, a distinct untouched holdout, causal feature definitions, realistic cost sensitivity, and minimum sample requirements. Keep current v2 frozen as the control.

## Mother / execution boundary
- Range remains research-only and excluded from Mother selection.
- No valid Range candidate reached Confirmation/Risk/Mother adjudication in this historical sweep.
- The current live snapshot previously produced no Range or Trend candidate; `NO_TRADE` remained correct.
- Range cost model remains unverified because execution venue/account fee tier and slippage assumptions are not verified.
- Historical News context is unavailable for this 100-day replay; do not infer historical News readiness or veto.
- No execution, orders, capital mutation, production Journal write, News ledger mutation, service restart, merge, or deployment occurred.

## Next acceptance gates
1. Keep PR #587 Draft/HOLD and retain the corrected exact-head CI evidence.
2. Design a separate Range v3 research hypothesis; do not alter v2 thresholds in place.
3. Require a pre-registered hypothesis, a distinct untouched holdout, overlapping predicate diagnostics, and realistic cost scenarios before any policy selection.
4. Only after a real research candidate exists, prove its independent Confirmation and Risk decisions and the full Mother → Journal replay with the same snapshot hash.
5. Verify the execution cost model for the eventual execution venue/account before any candidate can be considered cost-approved.
