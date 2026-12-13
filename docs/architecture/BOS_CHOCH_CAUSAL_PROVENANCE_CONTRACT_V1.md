# BOS/CHOCH Causal Provenance Contract v1

Status: APPROVED DESIGN / IMPLEMENTATION IN PROGRESS
Scope: 15m structure evidence only. This contract does not authorize trading or execution.

## Required timestamps

Every confirmed swing and derived structure event must preserve three distinct times:

1. `reference_candle_time`: close time of the pivot/reference candle.
2. `causally_confirmed_at`: close time of the second subsequent contiguous, closed 15m candle required by Structure Policy v1.
3. `observed_at`: the snapshot/evaluation time at which the system processed the evidence.

The causal confirmation time must come from the actual second right-hand candle's `close_time`, not from the later snapshot time. Historical replay must therefore produce the same causal confirmation timestamp regardless of when the replay is run.

## Fail-closed validation

- All timestamps must be timezone-aware.
- A causal confirmation timestamp must not precede the reference candle close.
- A causal confirmation timestamp later than `observed_at` is invalid.
- Missing causal provenance must never be silently replaced with `observed_at`.
- Legacy event records without causal confirmation time remain diagnostic only.

## Freshness policy — deliberately not defined yet

No fixed number of candles or elapsed-time threshold is approved in this version. Until a separately versioned freshness policy is supported by chronological walk-forward and out-of-sample evidence, a matching BOS/CHOCH event with known provenance is not sufficient to PASS the Confirmation structural-event check; that check remains `UNKNOWN`.

Freshness research must compare candidate windows without tuning on the final holdout, account for event direction and invalidation, and report both missed valid opportunities and stale-event false confirmations. A threshold must not be selected merely to improve win rate or increase trade count.

## Safety boundary

This contract changes evidence provenance and fail-closed interpretation only. It does not change candidate generation, regime thresholds, alignment vetoes, Risk Gate limits, paper authorization, live execution, or order placement. The final decision remains `NO_TRADE` and execution remains disabled until separate approvals and gates are satisfied.
