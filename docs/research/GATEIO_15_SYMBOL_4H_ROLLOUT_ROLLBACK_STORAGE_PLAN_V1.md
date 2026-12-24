# Gate.io 15-Symbol 4h Capture — Independent Review, Rollout, Rollback and Storage Plan

Date: 2026-12-24  
PR: #765 — Draft / Open / Unmerged  
Reviewed implementation HEAD: `96ddb9416cfcb9b1247b25b984128c25903fb594`  
Base: `main` at `30b9dc3f6c113818b41041bf3c80446e26a0af17`

## 1. Review scope and result

The review covered the eight changed files, the complete PR diff, the native Gate.io adapter contract, the symbol-scoped reader, the sealed-JSONL segment implementation, the current 4h systemd unit, and read-only VPS storage/service state.

**Result: conditional implementation pass; not production/deployment ready.**

### Passed static checks

- The default configuration remains exactly BTC-only; multi-symbol mode requires explicit `HES_GLOBAL_CANDLES_SYMBOLS`.
- Multi-symbol mode is restricted to 4h and rejects unsupported, duplicate, empty, or BTC-omitting symbol lists.
- BTC continues to use the configured legacy output path and the legacy single-symbol loop.
- Each non-BTC symbol gets a distinct JSONL path and persisted source-symbol identity.
- REST values remain sourced from the shared native Gate.io adapter; WebSocket payloads are wake-up notifications only.
- Incremental REST reads start at the next expected candle. The adapter filters rows before the requested start and reports gaps in the returned batch.
- Symbol-specific validation and the shared file lock are used on reads and writes.
- A per-symbol sync exception is caught without terminating the other symbol loops.
- The research reader accepts an explicit symbol, while `load_market_input()` and the production strategy input remain BTC-only.
- No strategy, Mother, Confirmation, Risk Gate, Paper, Live, or order path is introduced by this PR.

### Operational blockers before activation

1. **Per-symbol health evidence is not implemented.** Current output logs only the exception type for a failed symbol. A supervised soak needs a durable/readable status for every configured symbol: last closed candle, age, latest REST success, consecutive failures, gap/conflict count, reconnect count, and output-file size.
2. **Feed-specific segment rotation is not wired.** `LIVE_WINDOW_CANDLES=5000` bounds a read tail, not disk retention. The collector appends durable JSONL history and does not call `seal_if_over()` for these market-data paths. The existing daily storage timer does not currently seal these candle files.
3. **No hard dataset budget is enforced by the collector.** Compression/segment support is available, but a bounded hot file alone does not bound total retained bytes.
4. **Subscription acknowledgements are counted, but not correlated to the requested symbol set.** The 15/15 live preflight succeeded; before production soak, harden the runtime acknowledgement check so duplicate/unexpected acknowledgements cannot satisfy the count.
5. The checkpoint addendum's recorded implementation HEAD was stale (`aaa8c803...`). This document records the actual reviewed PR HEAD; the addendum must be synchronized.

These are operational-readiness requirements, not evidence that the BTC path should be changed or that the PR should be merged now.

## 2. CI and source evidence

- PR state at review: Draft, Open, Unmerged; mergeable.
- No submitted GitHub reviews or inline review threads were present.
- The PR head's pull-request workflow query returned 32 completed successful runs.
- Previously recorded local validation: 65 focused tests passed; full regression 2,055 passed plus 113 subtests; compilation and `git diff --check` passed.
- These results validate the tested commit; they do not replace per-symbol operational health reporting or a deployment soak.

## 3. Read-only production baseline (2026-12-24)

- `hes-global-market-data-gateio-4h.service` is active, with PID 1453263, and has remained active since 2026-12-18 06:58:33 UTC.
- The service unit sets `HES_GLOBAL_CANDLES_INTERVAL=4h` and the existing BTC output path. It does not set `HES_GLOBAL_CANDLES_SYMBOLS`; therefore the running service remains BTC-only.
- The unit's writable path already includes `/opt/hes-trade-agent/data/forward`, so the proposed sibling per-symbol files fit the existing path sandbox.
- Existing BTC 4h file: 292,156 bytes, 865 rows (approximately 337.75 bytes/row).
- No non-BTC 4h candle files were found in the active forward-data directory.
- Root filesystem: 84,423,864,320 bytes total, 63,670,165,504 bytes used, 16,442,232,832 bytes available (80% used).
- A broad `du` traversal reported approximately 20.94 GB for `/opt/hes-trade-agent`, but also reported permission-denied subdirectories; this is not accepted as an authoritative complete-HES-footprint measurement. The official storage evidence directory was not readable to the SentinelX agent account during this review.
- Existing `hes-smart-storage-maintenance.timer` is already scheduled daily. Its current script performs the 5 GB storage audit and narrowly-scoped cache cleanup; it does not rotate the Gate.io candle JSONL files. Do not create a duplicate storage timer.

All VPS inspection was read-only. No service, file, timer, environment, release symlink, or dataset was changed.

## 4. Storage sizing and proposed retention policy

### Sizing estimate

Using the observed BTC 4h record size as a planning proxy:

- 15 symbols × 6 closed 4h candles/day = 90 rows/day.
- 90 × 337.75 bytes ≈ 30.4 KB/day.
- Estimated steady-state raw growth ≈ 11.1 MB/year before filesystem/manifest overhead.
- A 500-row bootstrap for all 15 symbols is approximately 2.53 MB. The existing BTC file already has 865 rows; the 14 new symbols would add approximately 2.36 MB at the same average row size.

This is an estimate, not a measured altcoin payload size. Use a 1.5× planning factor until a real soak provides per-symbol measurements.

### Proposed policy (must be implemented and tested before activation)

- Keep one hot JSONL file per symbol; preserve the BTC legacy path exactly.
- Seal each symbol's hot file with the existing `sealed_jsonl_segments_v1` mechanism at 1 MiB. Verify compressed SHA-256, source SHA-256, record count, and logical readback before considering the seal successful.
- Set a **256 MiB total dataset budget** across all 15 hot files, lock files, manifests, and sealed segments. Emit a warning at 192 MiB (75%). At the hard limit, fail closed before appending and report the affected symbol; never delete or rewrite historical evidence to make room.
- Keep sealed segments and manifests locally. No age-based deletion or compaction that loses source rows is permitted while replacement-host/offsite restore is not independently verified.
- Reconcile the 256 MiB dataset budget with the existing complete-HES target of less than 5,000,000,000 unique allocated bytes. The 256 MiB budget is a sub-budget, not permission to exceed the HES-wide target.
- Reuse the existing daily storage maintenance workflow for reporting; do not create a duplicate monitor/timer. Extend its existing report with the 15-symbol inventory only after a separately reviewed change.
- Any future deletion/eviction requires verified independent restore evidence, exact manifest/hash reconciliation, and explicit approval. Current backup/restore blockers mean deletion is prohibited.

## 5. Deployment plan (not authorized or executed)

Activation requires a separate explicit approval after PR review/merge and release validation.

1. Reconcile the stale checkpoint HEAD and land the reviewed source only through the normal immutable-release process. Do not deploy from a mutable worktree or edit the active release in place.
2. Before rollout, record the exact `current` release target, release commit/artifact hash, service-unit and drop-in hashes, service PID/status, BTC candle file size/row count/SHA-256, disk capacity, and official complete-HES storage report.
3. Confirm the official complete-HES footprint is below the 5 GB target with headroom. If not, hold activation; do not trade storage pressure for data loss.
4. Confirm the new release passes the full regression and the collector-specific tests. Verify the release does not regress any other service that consumes the shared `current` release pointer.
5. Add the explicit `HES_GLOBAL_CANDLES_SYMBOLS` value to the existing 4h service only. Do not add a second collector or service. Keep the existing BTC interval, output path, user, sandbox, and write permissions unchanged.
6. Perform one controlled restart only after approval. Verify one collector PID, one WebSocket connection, 15/15 symbol-correlated acknowledgements, successful REST bootstrap, per-symbol status, and no unresolved gaps.
7. Verify BTC file path and pre-existing prefix hash are unchanged; verify each altcoin ledger has only its own source symbol and monotonic closed candles.
8. Start a supervised soak only after the health and storage gates above pass. No strategy consumption, Paper/Live activation, or order placement is part of this rollout.

## 6. Rollback plan (not authorized or executed)

Trigger rollback on any BTC prefix/path change, symbol identity contamination, unresolved gap/conflict, repeated symbol staleness, failed subscription, health-report failure, or storage-budget breach.

1. Preserve the failed-run logs, per-symbol status, manifests, and file hashes; do not delete the evidence.
2. Restore the exact prior immutable release target recorded before rollout.
3. Remove only the multi-symbol environment setting from the 4h service configuration; retain the original 4h interval and BTC output path.
4. Validate the restored unit/drop-ins and release hashes, then perform one controlled restart after approval.
5. Confirm the service is back to the original BTC-only configuration, one process, one WebSocket subscription, and the same BTC output path.
6. Compare the BTC pre-rollout prefix hash and confirm it is unchanged. Preserve any newly collected altcoin files as research evidence; do not feed them into production strategy paths.
7. Record the rollback result and root cause before any retry.

The shared `current` release pointer may be consumed by other HES services; rollback must therefore use the release manager's coordinated procedure, not an isolated symlink edit.

## 7. Safety boundary

This plan does not authorize merge, deployment, service restart, environment change, historical backfill, 2025 dataset access, strategy activation, Paper/Live activation, or order execution. PR #765 must remain Draft/Open/Unmerged until the independent review and required hardening are complete.
