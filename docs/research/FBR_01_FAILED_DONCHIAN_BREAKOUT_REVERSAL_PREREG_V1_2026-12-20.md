# FBR-01 — Failed Donchian Breakout Reversal (V1)
**Pre-registered before this hypothesis is scored — 2026-12-20 UTC**

## Research question
Can a failed 15m Donchian20 breakout, followed by a confirmed opposite-side microstructure break, produce a distinct mean-reversion/reversal family with positive net expectancy after conservative transaction-cost stress?

This is a new research structure, not a threshold variant of Indicator V1. It is not a production strategy.

## Frozen data and splits
- Source: Gate.io BTC_USDT Spot closed 15m candles, joined to the frozen historical Indicator candidate ledger only to identify original Momentum Breakout events.
- Use only rows dated 2021-01-01 through 2025-12-31 UTC.
- Development: 2021–2023. Exploratory replication: 2024 (not pristine OOS because the period was used in earlier experiments).
- 2025 is sealed for this FBR-01 hypothesis and may be scored once only after the rule, evaluator, tests and source hashes are frozen. No post-result rule edits or repeated 2025 scoring.
- Verify the source candle SHA-256 against the existing dataset manifest and record the manifest hash.
- Candidate events must match the frozen Momentum Breakout variant and use only closed candles. The entry timestamp must be the next contiguous 15m open after the breakout signal candle.

## Frozen signal and entry rule
1. Start from each frozen Momentum Breakout LONG/SHORT event.
2. Reconstruct the Donchian20 boundary from the 20 fully closed candles immediately preceding its breakout signal candle. The breakout signal candle must close outside that boundary in the candidate direction.
3. Within the first 8 fully closed 15m candles after the original breakout entry, require a close back inside the prior Donchian20 boundary. This is the failed-breakout event.
4. After the first re-entry close, wait at most 4 additional fully closed 15m candles for an opposite-side structure confirmation:
   - Failed LONG breakout: a candle closes below the immediately preceding candle low.
   - Failed SHORT breakout: a candle closes above the immediately preceding candle high.
5. Enter the opposite direction at the next contiguous 15m open after that confirmation candle. No same-close fills.
6. Stop is beyond the most extreme high/low from the original breakout signal candle through the confirmation candle:
   - Failed LONG breakout → SHORT; stop at the maximum high of that interval.
   - Failed SHORT breakout → LONG; stop at the minimum low of that interval.
7. Target is the midpoint of the frozen pre-breakout Donchian20 channel. If the target is not strictly beyond entry in the intended direction, or stop geometry is invalid, reject the event and record the reason. No alternative target is allowed.
8. Maximum holding horizon: 96 closed 15m bars. Same-bar stop/target collision: STOP_FIRST. Stop gaps fill at the adverse open; target gaps receive no favourable improvement.
9. One open FBR-01 position at a time; chronological non-overlap is applied after all eligible events are constructed, separately per split. Censored positions do not count as resolved.

## Costs and reporting
- Report gross and net results at 20, 32, 40 and 50 bps round-trip stress scenarios.
- 32 bps is the primary conservative stress case (11 bps fee + 5 bps slippage per side), carried from prior HES research. It is an unverified assumption, not measured Gate.io or Tabdeal account cost. No funding/borrow charge is represented by the Spot price proxy.
- Report all event funnel counts and rejection reasons, candidate/independent/resolved counts, direction split, gross/net win rate, mean gross/net R, net PF, drawdown diagnostic, worst trade, Wilson 95% CI, and calendar-month block-bootstrap 95% CI for mean net R.
- Report original Momentum Breakout outcomes for the matched source events as a descriptive paired baseline; do not treat correlated source events as independent additional positions.

## Acceptance gate
- At least 100 independent resolved FBR-01 positions overall, with at least 30 LONG and 30 SHORT.
- At 32 bps: mean net R > 0, net PF > 1, and calendar-month block-bootstrap 95% CI lower bound > 0.
- The sample and statistical gates must pass in development and show no sign reversal in the 2024 exploratory replication. 2025 is a one-time hypothesis-specific final check, not an opportunity to retune.
- A win-rate point estimate alone is never sufficient. If the sample gate fails, report INSUFFICIENT_EVIDENCE; do not loosen it.
- Even if statistical gates pass, do not claim execution economics until actual target-venue fees, spread, slippage, contract/mark-price semantics and funding are verified.

## No-sweep and safety boundaries
- No parameter, timeframe, target, stop, holding horizon, source universe, split or cost-model changes after scoring.
- No threshold optimization, no result-based rule edits, no selective symbol/time filtering, and no removal of failed or NO_TRADE events.
- Research only. No Mother/Risk Gate/Journal/production strategy/execution configuration changes; no paper activation, deployment, merge to main or live orders.
