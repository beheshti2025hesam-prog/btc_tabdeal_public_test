# HES Replay Cooldown and Split-Boundary Independent Review

**Date:** 2026-12-22  
**PR:** #739 — OPEN / DRAFT / UNMERGED  
**Classification:** Research-only code/test audit; no runtime or policy promotion

## 1. Scope

Read-only review of the current Range v2 and SDE Wave02 historical replay adapters, cooldown fixtures, censor-boundary fixtures, runner split selection, and the shared replay CI workflow. One additional deterministic SDE time-exit cooldown fixture was added. No strategy threshold, entry/exit policy, market data, or production runtime was changed.

## 2. Cooldown code review

### Range v2

The adapter's current behavior is internally consistent for valid adapter-produced outcomes:

- Entry occurs at the next contiguous 15m candle open.
- `_resolve_long` identifies the actual exit candle by its open timestamp and separately records the candle close as `exit_time = exit_event_time + 900`.
- The adapter maps that exit candle open back to its source index and sets `busy_until = exit_index`.
- Since the overlap guard is `i < busy_until`, a new decision on the exit candle's close is eligible; earlier decisions remain blocked.
- Censored positions retain the lock through the remainder of the split.
- Unmappable exit evidence fails closed for cooldown release by retaining the lock to the split end.

Existing fixtures cover STOP and TARGET early exits, full-horizon TIME exit, censored-at-split behavior, and next-open/decision split bounds.

### SDE Wave02

The current behavior is also consistent for valid adapter-produced outcomes:

- Entry is at the next 4h candle.
- A resolved position sets `busy_until = exit_index`, where `exit_index` is the actual exit candle index.
- Since the overlap guard is `t < busy_until`, a decision on the exit candle's close is eligible.
- A censored position retains the lock through `split_end_index`.
- The existing censor fixture proves rows from after the split are not used to resolve the position.

A new deterministic fixture was added in commit `e87d883ea4599180189da8a304a9917f396a48df`:
- Frozen RANGE Wave02 horizon: 12 bars.
- Entry at row 71; TIME exit at row 82.
- The next decision at row 82's close is eligible.
- It asserts that the TIME exit's close timestamp equals the next eligible decision timestamp.

## 3. Split-boundary contract issue found — unresolved, no behavior changed

The runner selects split rows by candle open time in the half-open interval:

`split.start_open_time <= candle.open_time < split.end_open_time_exclusive`

It then requires each emitted event's `event_time < split.end_open_time_exclusive`.

Both adapters distinguish a candle's open/event timestamp from its close/availability timestamp:

- Range `RESOLVED.event_time` is the exit candle's open timestamp; `exit_time` is that candle's close (`open + 900s`).
- SDE `RESOLVED.event_time` is the exit candle's open timestamp; `exit_time` is that candle's close (`open + 14,400s`).

Consequently, a position entered earlier in the split can resolve on the final candle whose open is inside the split and whose close equals `split.end_open_time_exclusive`. The runner accepts the event because its `event_time` is before the boundary, while the separate `exit_time` equals the boundary.

This may be a valid convention if the final in-split candle is allowed to close exactly at the boundary and the outcome is attributed to the preceding split. It may instead need to be censored if the contract requires every exit availability timestamp to be strictly less than the exclusive boundary. Existing fixtures do not settle this exact equality case:
- Current Range split fixture checks decision-close and next-open eligibility, not a resolved exit whose close equals the split end.
- Current SDE fixtures check post-split censoring and decision-at-boundary exclusion, not a TIME/STOP/TARGET exit whose close equals the split end.

**No code change was made.** Do not silently change this convention: it affects resolved/censored counts and must be frozen consistently for both adapters, the Journal, and the split manifest.

## 4. CI status

The additional test is included in `.github/workflows/shared-historical-hypothesis-replay.yml`'s pytest command and path filter. However, the latest commit created through the connected GitHub integration did not produce a new pull_request or push workflow run. Therefore the added fixture and latest head are **not CI-verified**. Earlier green runs on prior commits do not certify this new test.

## 5. Required next contract decision

Freeze one shared rule for both adapters:

A. **Boundary-close resolution allowed:** a final candle with open time before split end may resolve at its close exactly equal to split end; `event_time` remains the candle open, `exit_time` records the boundary close, and the previous split owns the result.

B. **Strict exit-availability boundary:** every resolved exit must satisfy `exit_time < split.end_open_time_exclusive`; otherwise the position is CENSORED at the boundary and cannot contribute a resolved outcome.

Whichever rule is selected must have paired Range 15m and SDE 4h fixtures for STOP, TARGET and TIME boundary equality, and must be enforced consistently in the adapter, runner, validator, and Journal. Do not mix the two conventions.

## 6. Safety boundaries

- PR #739 remains OPEN / DRAFT / UNMERGED.
- No merge, VPS write/deployment, Paper/Live activation, orders, or capital mutation.
- No 2025 access; 2025 remains sealed.
- No ER64 rerun; no threshold or strategy-policy changes.
