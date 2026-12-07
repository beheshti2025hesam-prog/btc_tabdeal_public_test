# Range Structure v3 — Forward Holdout Collector Implementation

**Date:** 2026-12-07
**Implementation branch:** `feat/range-v3-holdout-collector-20261207`
**Base:** PR #593 head `65ece380fde57f218af10e97ee75e2f298bd9617`
**Status:** Implemented in isolated worktree; not deployed, not armed, not capturing.

## Scope

This collector is a read-only consumer of the existing canonical Gate.io Public Spot BTC_USDT closed-candle streams:

- `data/forward/global_market_candles_v1.jsonl` (15m)
- `data/forward/global_market_candles_1h_v1.jsonl` (1h)
- `data/forward/global_market_candles_4h_v1.jsonl` (4h)

It does not create or alter a market-data producer. It uses the existing sealed-JSONL segment reader internals while holding the already-existing source lock read-only. If a source lock is absent or invalid, it fails closed without creating a lock file.

For each eligible 15m close, the collector selects the last 220–240 closed candles per timeframe, excludes every candle closing after the exact 15m observation close, validates identity/order/duplicates/alignment/OHLCV and gap-free causal windows, and computes the v2 and timestamp-aware v3 structural regime observations from the bounded 15m window. The same canonical window serialization used by the existing Range/Mother provenance helper supplies the three input-window hashes.

Each successful record includes:
- deterministic snapshot and event identities;
- exact observed/captured timestamps and implementation/policy/contract versions;
- per-timeframe source path, row count, used range, raw logical-source hash, hot-file hash, segment-manifest hash, and canonical-window hash;
- v2/v3 regime outputs and reason codes;
- latest eight classified swings, their availability timestamps, contraction episode start, and in-episode directional events;
- explicit validation counters and non-authority flags.

## Evidence integrity and recovery

- Success and skip records use separate append-only JSONL logs, a single-writer lock, complete-line append, fsync, deterministic identities, idempotency checks, and hard conflict detection.
- A missed scheduled close becomes a skip record; the collector never retrospectively captures missed intervals.
- A changed payload for an existing event identity, a same-close collision, or a source-archive prefix conflict halts capture rather than being converted into an ordinary skip.
- The raw source archive is append-only. Immutable daily source snapshots and daily manifests record expected/observed/skipped/unaccounted counts, reason counts, sizes and SHA-256 values.
- Daily restore verification checks manifest integrity, file sizes and hashes after copying the archived files into a temporary restore location. A final manifest records the exclusive interval, 15-minute schedule replay, per-timeframe coverage, daily restore results and all evidence-file hashes.
- Evidence writes are restricted to a dedicated directory below `evidence/research/`; production candles, trade journals, training/learning ledgers, services and execution interfaces are not write targets.

## Arming boundary

The collector requires both a future-only v3 registration and a separate operator-created armed manifest. The registration pins the 30-day UTC interval, exact source hashes, implementation commit, policy version and collector contract version. The armed manifest must also carry explicit evidence references for all of these gates:

1. collector acceptance tests passed;
2. exact-head GitHub CI passed;
3. exact-head full repository regression passed;
4. archive restore verification passed;
5. independent protocol review passed;
6. future preregistration frozen.

No registration or armed manifest was created in this implementation step. The earlier V2 registration is not reusable: the policy/audit source changed after its pinned implementation tree, and its 2026-12-07 00:00 UTC start boundary has already passed. No retrospective backfill or holdout observation is allowed. A new future 30-day interval must be preregistered only after this implementation is committed, exact-head CI and full regression pass, restore evidence is verified, and independent review is recorded.

## Validation state

The dedicated acceptance suite currently contains 27 passing cases and covers valid capture construction, as-of exclusion, malformed/stale/duplicate/out-of-order/gapped inputs, 219/220-row boundary, fail-closed structure evidence, deterministic identity/idempotency, conflicting payloads, interrupted pre-append behavior, restart/no-backfill behavior, tamper/arming gates, 24-hour schedule replay, production-path exclusion, archive restore, append-only source archive continuity, and armed end-to-end capture in temporary fixtures.

The tests use temporary fixture data only. The production Gate.io source files were not read or modified by this implementation test suite. No live holdout capture was run.

## Hard non-actions

- No merge, deploy, release pointer change, service restart, timer creation/change, or feed mutation.
- No Mother/Range/Trend routing or candidate-authority change.
- No Paper/Live activation, order placement, production journal write, or Learning mutation.
- No cleanup, file deletion, archive pruning, or backup rotation.
- PR #592 and PR #593 remain Draft/HOLD pending their independent gates; this collector branch must also remain Draft/HOLD until its own exact-head evidence is complete.


## Read-only VPS source smoke test

After fixture tests, the collector reader was exercised against the existing VPS Gate.io files under the pre-existing shared locks. This was an in-memory diagnostic only; no holdout record was written.

- Observation close: 2026-12-07T08:00:00Z
- Source rows: 15m 3,464; 1h 1,552; 4h 763
- Bounded windows: 240 rows for each timeframe
- Future rows included in the windows: 0
- v2 regime: UPTREND
- v3 research regime: UPTREND
- Source and lock-file size/mtime values were unchanged before and after the read.
- The canonical feed stores OHLCV values as decimal strings; the collector now validates these with finite Decimal parsing and has a dedicated regression test.

This smoke result is not a holdout observation, trade candidate, profitability result, or validation claim.
