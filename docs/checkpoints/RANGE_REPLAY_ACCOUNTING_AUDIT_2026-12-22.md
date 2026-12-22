# Range Replay Accounting Audit — 2026-12-22

Scope: read-only source review of PR #739 at prior audited commit `c7e6cf0fee000ac93d4277cc38c31323733bd2ca` and current PR head `37c044811adeeee4895ef5bad279fc55796deb33`. No strategy code, thresholds, data, replay outputs, execution state, or policy changed. No 2025 data accessed.

## Executive result

One replay accounting defect is independently confirmed in the current head: the Range adapter blocks later candidates until the maximum 96-bar horizon even when the position resolves earlier. The split-boundary concern is a confirmed contract/semantics discrepancy to resolve, but cannot yet be classified as a code defect without fixing the intended meaning of the split endpoint and decision timestamp.

## Finding 1 — confirmed: cooldown uses maximum horizon, not actual exit

File: `research/blackbox_range_replay_adapter_v1.py`

- `MAX_HOLD_BARS = 96` (around line 34).
- `_resolve_long` returns `exit_event_time` and `exit_time` when STOP or TARGET resolves (around lines 98–115).
- The candidate loop builds the forward outcome window (around line 329).
- After resolution, `busy_until` is set to `min(split_end_index - 1, i + 1 + MAX_HOLD_BARS - 1)` (around lines 338–340), independent of the actual `outcome["exit_event_time"]`.

Consequences:
- A trade that exits on its first eligible future candle can still suppress subsequent decision timestamps for almost the entire 96-bar horizon.
- Suppressed events are emitted as `OVERLAP_EXCLUDED`.
- This can undercount post-exit opportunities and bias event conversion/funnel counts. It does not itself imply look-ahead; it is an overly conservative overlap lock.

Test coverage:
- `tests/research/test_blackbox_range_replay_adapter_v1.py` tests stop-first sequencing and Candidate/Entry/Resolved identity, but contains no test asserting that the next candidate is eligible immediately after the actual exit bar.
- The passing CI therefore does not currently disprove this defect.

Required future correction (not applied):
- Derive the lock boundary from the actual exit bar/time, with an explicit convention for whether a new decision at the exit candle close is eligible.
- Preserve exclusion while a position is open; do not simply remove overlap protection.
- Add deterministic fixtures for STOP on first bar, TARGET on an early bar, TIME exit at bar 96, and censored-at-split-end.
- Assert exact first eligible subsequent decision timestamp and that outcome labels do not influence earlier decisions.

Confidence: High, confirmed by current source. No quantitative historical impact has been measured.

## Finding 2 — split endpoint semantics: unresolved discrepancy

File: `research/blackbox_range_replay_adapter_v1.py`

Relevant logic:
- `split_end_index = bisect_left(b15_open_times, split.end_open_time_exclusive)` (around line 175).
- Decisions whose candle close time is `>= split.end_open_time_exclusive` are skipped (around line 181).
- Next-open entry is rejected if `i + 1 >= split_end_index` (around lines 303–306).
- The shared orchestrator selects rows using `start_open_time <= open_time < end_open_time_exclusive` and validates emitted event times as strictly less than the split end (in `research/historical_hypothesis_replay_v1.py`, around lines 376–395).

Interpretation:
- Under a half-open split contract `[start, end)`, an observation whose candle close equals `end` is outside the split; a next-open entry at `end` is also outside it. The current exclusion can therefore be correct.
- The reported claim that the final decision window at the split boundary should be included conflicts with the current half-open event-time contract unless “decision window” refers to a different timestamp (e.g. last in-split candle close strictly before end) or the split endpoint is intended to include close-time events.
- Do not change the comparison operator until the contract is explicit. Simply allowing entry at `end` could leak across splits or violate the orchestrator's event-time validation.

Required resolution:
1. Write down whether split bounds apply to candle open times, candle close/decision times, and entry open times.
2. Define whether an entry on the first bar after the split is forbidden (recommended for strict split isolation).
3. Add fixtures for: final in-split candle, its close exactly at end, next-open exactly at end, and one bar before end.
4. Reconcile the protocol/report wording with the chosen half-open contract.

Confidence: High that the semantic/reporting discrepancy exists; Medium/Low that the implementation is defective until the contract is clarified.

## Current CI and test coverage

At head `37c044811adeeee4895ef5bad279fc55796deb33`, the four returned GitHub Actions workflows completed successfully:
- Shared historical hypothesis replay contract
- Native OHLCV Dashboard Single Path v1
- Native OHLCV Browser Render Smoke v1
- Gate.io Dashboard Full Repository Regression

The focused adapter tests cover stop-first resolution and event identity but do not cover early-exit cooldown release or the split-endpoint edge cases described above.

## Required next work — impact measurement only

1. Build synthetic deterministic tests/fixtures for the two edge cases; do not modify production or strategy code in this phase.
2. Define the split endpoint contract and resolve whether finding 2 is a defect or documentation mismatch.
3. Using only already-authorized 2023 development and 2024 exploratory artifacts, quantify how many candidates would have been suppressed by the 96-bar lock after earlier exits. Do not access 2025.
4. Do not rerun or promote ER64. Do not tune any strategy threshold.
5. Only after independent review and explicit approval, propose a narrowly scoped replay-adapter fix with regression tests.

## Restrictions preserved

PR #739 remains OPEN / DRAFT / UNMERGED. No merge, deployment, VPS write, Paper/Live activation, order, or capital mutation. No 2025 data access. All strategy thresholds and execution policy remain frozen. This document records source findings only; it does not claim historical impact has been measured.

## Follow-up implementation and deterministic contract tests — 2026-12-22

The confirmed cooldown defect is corrected in an isolated replay-adapter worktree:

- For a resolved outcome, busy_until now maps the exact exit_event_time to its 15m candle index and validates exit_time == exit_event_time + 900.
- A new decision at that exit candle's close is eligible because the position is already resolved at the same timestamp. Decisions before that close remain overlap-excluded.
- If the exit event cannot be mapped exactly, the adapter fails closed and retains the lock through the split. Censored outcomes also remain locked through the split.
- The split contract is explicitly half-open: decision-close and next-open entry timestamps must both be strictly before end_open_time_exclusive. A decision close or entry open exactly at the endpoint is excluded; no boundary operator was loosened.

Deterministic coverage added/updated:
- Early STOP and TARGET release at actual exit close.
- TIME exit retains the lock through the 96th future bar and releases at that bar's close.
- CENSORED outcome retains the lock through the split.
- Exact split-end decision/entry boundary is excluded.
- The previous test that asserted the erroneous full 96-bar lock after an early exit was corrected to assert the actual lifecycle.

Validation on the isolated PR-head worktree:
- Range adapter + cooldown fixtures: 15 passed.
- Related replay/journal/censor/runner/SDE modules: 69 passed.
- py_compile: PASS; git diff --check: PASS.
- No market dataset was replayed for this fix; no 2025 data accessed. No thresholds, strategy policy, Paper/Live authority, service, timer, production checkout, dashboard, or order state changed.
- Exact-head GitHub CI is pending until the isolated change is pushed. PR remains Draft/unmerged; independent review and controlled release gates remain required.
