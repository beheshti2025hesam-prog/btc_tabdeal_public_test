# Range Structure v3 — Forward Holdout Collector Contract

**Contract:** `hes-range-structure-v3-forward-holdout-collector-v1.0.0`  
**Test registration:** `HES-RANGE-STRUCTURE-V3-FWD-2026-12-07-V2`  
**Status:** SPECIFICATION FROZEN / IMPLEMENTATION AND TEST GATE REQUIRED / NOT ARMED  
**Market:** Gate.io Public Spot `BTC_USDT`  
**Purpose:** capture auditable, causal classifier-coverage evidence for the separately preregistered 30-day holdout.

## 1. Non-duplication boundary

This is a read-only **snapshot consumer**, not a second market-data collector.

It MUST reuse the existing canonical Gate.io feed outputs:

| Timeframe | Canonical input |
|---|---|
| 15m | `data/forward/global_market_candles_v1.jsonl` |
| 1h | `data/forward/global_market_candles_1h_v1.jsonl` |
| 4h | `data/forward/global_market_candles_4h_v1.jsonl` |

The existing Gate.io feed services remain the only producers. The holdout consumer MUST NOT open another exchange WebSocket, call an alternate candle provider, modify source files, rewrite candles, or own feed recovery. It MUST NOT depend on Tabdeal, Binance, or exchange execution data.

The VPS unit definitions inspected on 2026-12-06 point to these exact output paths. The 15m, 1h and 4h Gate.io feed services were observed active at that inspection. This is a point-in-time observation, not a future uptime guarantee.

## 2. Frozen identity and version pairing

- Test ID: `HES-RANGE-STRUCTURE-V3-FWD-2026-12-07-V2`.
- Collector contract: `hes-range-structure-v3-forward-holdout-collector-v1.0.0`.
- Policy version string: `hes-market-structure-regime-policy-v3-research.0.1.0` (unchanged).
- Exact implementation tree used for the preregistered code/test pairing: commit `f89e750f278782fa51530f667d8057ab38067f93`.
- Policy source: `forward/market_structure_regime_policy_v3_research.py`, Git blob `1e460313efb6371578508a455fed7a8b3bcda1cf`.
- Audit runner: `scripts/audit_range_mother_structure_alignment_v1.py`, Git blob `d5150e8e18de97e922aa66002380bc683ce2d798`.
- The later branch head `12dcd2599adfea672ede587472a06c2deda9a117` contains checkpoint/documentation changes after that implementation commit. The policy and audit-runner source blobs above remain the pinned code identity.
- The policy's valid-input classification rules are unchanged. The pinned implementation includes stricter fail-closed validation of malformed event records and causal per-snapshot event construction. This registration explicitly pairs the test with that hardened implementation; it does not silently substitute it for the old preregistration.

Any source-code, dependency, policy, event-extraction, timestamp, or serialization change after this pairing invalidates the run. Stop and create a new registration before replacement collection. Documentation-only edits do not change the pinned source blobs.

## 3. Capture schedule and observation identity

- Observation interval: `[2026-12-07T00:00:00Z, 2027-01-06T00:00:00Z)`.
- One capture per eligible closed 15m candle, scheduled no earlier than 30 seconds after its close.
- The observation timestamp is the exact 15m candle `close_time`, not collector wall-clock time.
- Only observations whose 15m `close_time` is greater than or equal to the interval start and strictly less than the interval end are counted.
- The 1h and 4h inputs are the latest closed candles available at or before that 15m close. No candle closing after the observation timestamp may enter the snapshot.
- The collector's wall-clock timestamp is retained separately as `captured_at` for operations/audit only.

A stable `snapshot_id` MUST be derived from the test ID, exact 15m close timestamp, policy version, collector contract version, and the three canonical input-window hashes. The same snapshot re-captured with identical inputs is an idempotent duplicate. The same identity with different content is a hard integrity conflict and halts further capture.

## 4. Input validation and fail-closed rules

For each capture:

1. Validate schema, source `gateio_public_spot`, symbol `BTC_USDT`, timeframe identity, numeric OHLCV types, and `closed=true`.
2. Require at least 220 closed candles for each timeframe.
3. Require UTC-aligned open/close times and exact timeframe duration (900 / 3,600 / 14,400 seconds).
4. Reject duplicate open times, non-monotonic ordering, gaps in the required causal window, malformed JSONL rows, non-finite or impossible OHLC values, and invalid source identity.
5. Select no future data. The 1h/4h selection is by close time `<= observed_at`; 15m is bound to the exact observation candle.
6. Hash the exact raw source bytes and the canonical bounded input windows using the same serialization/window-selection contract as the pinned Range/Mother snapshot binding (last 240 rows; if only 220–239 are available, use all available rows).
7. Preserve row counts, first/last open and close times, raw-file SHA-256, canonical-window SHA-256, and validation counters.

A bad or incomplete timeframe invalidates that snapshot. Record a skipped-snapshot event with stable reason codes and the affected interval; do not interpolate, repair, silently drop malformed records, fetch replacement history, or backfill the holdout. The affected interval remains missing from coverage.

## 5. Append-only evidence schema

The collector writes only to a dedicated test-specific evidence directory, never to the production Decision Journal, Learning ledger, or canonical candle files.

Each successful record MUST include:

- `schema = hes_range_structure_v3_holdout_capture_v1`
- `test_id`, `collector_contract_version`, `policy_version`, `implementation_commit`
- `snapshot_id`, `observed_at`, `captured_at`
- `source`, `symbol`, and the three timeframe identities
- per timeframe: input path, closed-row count, exact used range, raw-file SHA-256, canonical-window SHA-256, first/last candle times
- `v2_regime`, `v2_reason_codes`, `v3_regime`, `v3_reason_codes`
- the frozen structural evidence needed to independently explain the result: latest eight labeled swings, swing availability times, contraction episode start where applicable, and in-episode directional events
- validation status and zero/nonzero counters for malformed, duplicate, gap, future-dated, and rejected evidence
- explicit flags: `trading_authority=false`, `mother_selection_eligible=false`, `candidate_generation_authorized=false`, `confirmation_approved=false`, `risk_approved=false`, `execution_enabled=false`, `orders_placed=false`, `policy_mutation_enabled=false`.

Skipped observations MUST use a separate schema `hes_range_structure_v3_holdout_skip_v1`, include the scheduled close, affected timeframe(s), stable reason code(s), and the feed-file hashes observed at the time. A skip is not silently omitted.

The evidence log is append-only. Writes use a single-writer lock, complete-line atomic append, fsync, and deterministic event IDs. Exact replay is idempotent; same ID with different canonical payload is a conflict that stops capture. No record is edited in place.

## 6. Archive, manifest, and reproducibility

The test directory MUST contain:

- immutable copies of the preregistration and this collector contract;
- exact implementation commit and source blob identities;
- daily raw source-file snapshots or immutable source segments sufficient to reconstruct every captured window;
- append-only successful-capture and skipped-capture JSONL logs;
- a daily manifest with UTC date, expected/observed capture counts, gaps/skips, file sizes and SHA-256 hashes;
- a final manifest with exact time boundaries, per-timeframe coverage, all file hashes, collector/test versions, and replay result.

The collector must not rely on a mutable symlink such as `current` to identify its code. The run manifest records the immutable source commit and hashes. Archive creation must not change source data. Restore verification must reproduce every manifest size and SHA-256 before the archive is considered complete.

## 7. Recovery and operational behavior

- A process restart resumes from the append-only manifest and last committed snapshot ID; it never replays missing intervals as if they were live observations.
- A missed schedule is recorded as a skip. There is no retrospective backfill.
- If a feed becomes stale, stops, changes schema, or develops a gap, capture fails closed for the affected interval and emits an operational alert.
- If the collector's code/config hash differs from the frozen manifest, it refuses to start.
- If any source or collector invariant fails, stop capture and preserve all prior evidence unchanged.
- The consumer is read-only with respect to the feed and production services. It must not restart, reload, or modify any Gate.io feed unit.

## 8. Required acceptance tests before arming

The implementation is not eligible to start the holdout until all tests below pass on the exact frozen source commit:

1. One valid 15m close produces exactly one successful capture with exact 1h/4h as-of selection.
2. A candle closing one second after `observed_at` is excluded.
3. Missing, stale, malformed, duplicate, out-of-order, or gapped input produces a skip and no successful capture.
4. A naive timestamp, future swing/event, invalid event kind/direction, or malformed structure record fails closed.
5. 219 rows fails; 220 valid rows passes the row-count floor.
6. Re-running an identical snapshot produces one event plus one duplicate count, with no log growth.
7. Same snapshot ID with changed payload halts with a conflict; it is not overwritten.
8. Process interruption between record construction and append cannot leave a partial JSONL record.
9. Restart resumes from the last committed record without duplicate capture or backfill.
10. Tampered source file, source hash, implementation commit, contract version, or config hash prevents arming.
11. A 24-hour fixture replay has exactly the expected scheduled/observed/skip counts and deterministic output hashes.
12. The collector cannot write to production journal, learning ledger, canonical feed paths, or any order/execution interface.

The exact-head full repository regression and these collector-specific tests are separate gates; a green general suite does not substitute for the collector tests.

## 9. Explicit non-goals and safety

This collector measures structural classifier coverage and causal integrity only. It does not evaluate strategy profitability, generate trade candidates, alter Range v2, change Mother policy v2, grant Range v3 Mother authority, or prove that a larger RANGE count is more accurate.

No Confirmation/Risk policy changes, Mother routing, Paper/Live activation, deployment, service restart, production Journal write, Learning mutation, or order placement is permitted by this contract.

**Arming state remains false until the collector implementation, exact-head CI, collector-specific acceptance tests, archive restore drill, and independent protocol review all pass.**
