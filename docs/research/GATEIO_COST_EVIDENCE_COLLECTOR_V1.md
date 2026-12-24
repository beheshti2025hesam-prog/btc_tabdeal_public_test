# Gate.io Cost Evidence Collector V1

**Date:** 2026-12-23  
**Status:** Research-only / bounded 28-day collection running / not integrated into strategy decisions

## Purpose

Collect independent Gate.io public order-book observations for exact \`BTC_USDT\` product scopes. Preserve raw responses, SHA-256 provenance and a hash-linked append-only journal. This is a measurement layer, not an execution adapter and not a strategy-rule change.

## Source contracts

- Spot: public \`GET /api/v4/spot/order_book?currency_pair=BTC_USDT&limit=100&with_id=true\`.
  - Level sizes are base-asset quantities.
  - \`current\` and \`update\` are Unix milliseconds.
  - Spot visible-book quote-notional sweeps may be calculated from price × base quantity.
- USDT perpetual: public \`GET /api/v4/futures/usdt/order_book?contract=BTC_USDT&limit=100&with_id=true\`.
  - Level sizes are contracts, not BTC quantities.
  - \`current\` and \`update\` are Unix seconds with fractional precision.
  - Depth sweeps remain disabled until exact contract multiplier and quote-notional conversion are independently reviewed. A symbol match alone is insufficient.

The product parsers are intentionally separate. The optional book ID is retained as opaque metadata; it is not used as a cross-session identity or proof of complete event continuity.

## Collection protocol

- Fixed UTC cadence: 60 seconds.
- Fixed window: 28 complete days.
- Expected slots: 40,320 per product; 80,640 product-slot events for Spot + Futures.
- Each scheduled slot must produce either a valid observation or an explicit failure/missed-slot event.
- Missed slots are recorded as \`MISSED_PROCESS_GAP_NOT_BACKFILLED\`; no later book is substituted.
- Manual \`--once\` captures are smoke evidence only and never count toward scheduled coverage.
- \`--run-28d\` is a foreground, bounded command. This module does not install, enable or start a systemd service or timer.

## Evidence and journal

- Exact raw response bytes are stored separately and SHA-256 hashed.
- Raw files, journal and manifests use restrictive file modes.
- Journal events link to the preceding event hash; each event hash covers the canonical event payload and predecessor hash.
- Append logic reads the complete final journal line in bounded chunks, including events larger than 4 KiB, before selecting the predecessor hash.
- The evidence manifest is `manifest.json`; the independent scheduled-window manifest is `scheduled_run_manifest.json`. They are separate so a run cannot overwrite the evidence inventory.
- The audit checks event-chain integrity, raw-response hashes, archived regime-report hashes, execution flags, duplicate slot IDs, scheduled denominators, missing slots, exchange timestamp health and per-product/overall valid coverage. `--audit-snapshot` takes a shared journal lock, writes an atomic point-in-time `scheduled_audit_latest.json` snapshot, and refreshes the dynamic coverage counters and snapshot hash pointer in `manifest.json`; the snapshot records the exact journal and scheduled-run-manifest hashes it audited. A plain `--audit` remains read-only.
- Only `SCHEDULED_60S` events with scheduled slot IDs contribute to scheduled coverage. Manual smoke observations never inflate valid coverage.
- The audit reports integrity and coverage separately. A valid hash chain does not imply adequate temporal coverage or valid costs.

## What this collector does not prove

- Personal maker/taker fees: no authenticated \`/wallet/fee\` request is made.
- Realized slippage: no account fills or order-arrival references are collected.
- Realized funding cashflows: public funding-rate history is not account settlement evidence.
- Futures depth impact: not computed until contract-size conversion is independently validated.
- Representative cost distribution: one or a few snapshots are not a 28-day sample.

## HES integration boundary

Cost observations may later be attached as a separate, versioned analysis metadata layer to BULL, BEAR and RANGE reports. They must not alter their setup, confirmation, risk, entry, exit, RR or activation rules. No strategy is promoted by this collector.

Gate.io Public Spot is the canonical analysis source. The current documented expected execution scope remains Tabdeal Perpetual Futures \`BTC_USDT\`; Gate.io observations cannot satisfy Tabdeal execution-cost verification. Any future execution-scope change requires a separate owner-approved decision and reviewed integration.

## BULL / BEAR / RANGE report-only attribution

The companion `forward/gateio_regime_cost_context_v1.py` module attaches an observation to the latest already-closed, hash-verified 15m regime snapshot at or before the book's exchange timestamp. The collector now archives the exact HES strategy-evaluator report by SHA-256 and stores its provenance in each eligible Spot event. It rejects reports generated after the book timestamp, future candle closes, stale reports/candles, invalid 15m input hashes and scope mismatches.

- `UPTREND` is reported as BULL; `DOWNTREND` as BEAR; `RANGE` as RANGE.
- BULL and BEAR retain the existing trend-breakout family identity; RANGE retains the existing research-only range family identity.
- Each Spot event can carry the archived report hash/path plus a compact regime_snapshot with closed-candle time, report update time, 15m input-batch hash, run-manifest hash and strategy-source hash.
- Futures book events are deliberately not assigned the Spot strategy regime.
- The output is descriptive cost-context metadata only. It does not feed candidate generation, confirmation, risk, entry, exit, RR, or activation rules.
- Gate.io Spot is the analysis scope, but the documented expected execution scope remains Tabdeal Perpetual Futures. Therefore this overlay is never eligible for net-performance qualification.

## Usage

\`\`\`bash
# One unscheduled smoke snapshot per product; does not count toward coverage.
python forward/gateio_cost_evidence_collector_v1.py --once

# Explicitly start the fixed 28-day foreground research collection.
python forward/gateio_cost_evidence_collector_v1.py --run-28d

# Verify journal hash links, raw payload hashes and coverage (read-only).
python forward/gateio_cost_evidence_collector_v1.py --audit

# Persist an atomic audit snapshot and synchronize manifest coverage counters.
python forward/gateio_cost_evidence_collector_v1.py --audit --audit-snapshot

# Append newly available prior-closed Spot regime snapshots to the report-only BULL/BEAR/RANGE journal.
python forward/gateio_regime_cost_context_batch_v1.py
\`\`\`

Default evidence root:

\`data/research/gateio_cost_evidence_v1/\`

The bootstrap capture and the collector's scheduled journal are separate. A bootstrap sample never silently becomes a scheduled sample.

## Validation

- Unit tests cover Spot/Futures schema separation, timestamp units, crossed books, invalid timestamps, Futures no-sweep behavior, hash chaining, raw-file tampering, explicit scheduled-slot denominators, atomic audit snapshots and manifest counter synchronization.
- Latest isolated focused tests: **20 passed**; full repository regression: **2,124 passed, 113 subtests passed**.
- All three GitHub workflows passed on code head f2b0aba61b51ec5de620bce7451b4ddd093f1c06.
- A bounded 28-day collection was started from an isolated PR worktree; no active HES release pointer was changed and no systemd service/timer was installed or enabled.
- Scheduled coverage remains IN_PROGRESS until the fixed window ends and the independent audit passes its 95% overall / 90% per-product valid-observation thresholds.

## Scheduled-run manifest and regime-source capture hardening

- The scheduled window is stored in scheduled_run_manifest.json; manifest.json remains the evidence inventory. The collector uses a non-blocking run lock and resumes the same fixed window without resetting its start/end timestamps.
- Manual smoke rows are excluded from both scheduled coverage numerator and denominator. Every missed scheduled slot is explicitly journaled and is never backfilled.
- For each valid Gate.io Spot observation, the collector attempts to archive the exact current HES strategy_policy_v2_eval_report.json by content hash. It attaches a report-only 15m regime snapshot only when the report update and closed-candle time are both no later than the exchange book timestamp, the report and closed candle are each no more than 15 minutes old, and source/input/run/strategy hashes and safety flags validate.
- The regime snapshot uses the 15m candle close as observed_at_utc; the later report-generation timestamp is retained separately. This prevents a freshly generated report from making an old candle appear fresh.
- The event journal hash covers the attached regime metadata; the audit independently verifies the archived report bytes against their SHA-256.
- Mapping remains UPTREND → BULL, DOWNTREND → BEAR, RANGE → RANGE. No strategy family rule, Mother decision, Confirmation Gate, Risk Gate, entry/exit rule or execution permission is changed.

## Live audit snapshot and report-only batch processor

- `--audit --audit-snapshot` now acquires a shared lock on the append-only scheduled journal, audits one consistent byte snapshot, stores `scheduled_audit_latest.json` atomically, and updates dynamic counters plus a snapshot-hash pointer in `manifest.json`. Plain `--audit` remains read-only.
- `forward/gateio_regime_cost_context_batch_v1.py` verifies the source journal audit/hash and existing attribution chain before appending. It deduplicates by source event hash, preserves the attribution hash chain, and writes `regime_cost_context_summary_latest.json` atomically. The summary and evidence manifest record the exact source-journal and attribution-journal hashes.
- Latest point-in-time checkpoint is in `GATEIO_COST_EVIDENCE_RUNTIME_CHECKPOINT_2026-12-23.md`; it is not a final 28-day acceptance report.
