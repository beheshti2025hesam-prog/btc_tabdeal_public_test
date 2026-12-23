# Gate.io Cost Evidence Collector V1

**Date:** 2026-12-23  
**Status:** Research-only / not scheduled / not integrated into strategy decisions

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
- The audit checks event-chain integrity, raw-response hashes, execution flags, duplicate slot IDs, scheduled denominators, missing slots, exchange timestamp health and per-product/overall valid coverage.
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

The companion `forward/gateio_regime_cost_context_v1.py` module attaches an observation to the latest already-closed, hash-verified 15m regime snapshot at or before the book's exchange timestamp. It rejects future regime evidence (lookahead), stale regime snapshots and scope mismatches.

- `UPTREND` is reported as BULL; `DOWNTREND` as BEAR; `RANGE` as RANGE.
- BULL and BEAR retain the existing trend-breakout family identity; RANGE retains the existing research-only range family identity.
- The output is descriptive cost-context metadata only. It does not feed candidate generation, confirmation, risk, entry, exit, RR, or activation rules.
- Gate.io Spot is the analysis scope, but the documented expected execution scope remains Tabdeal Perpetual Futures. Therefore this overlay is never eligible for net-performance qualification.

## Usage

\`\`\`bash
# One unscheduled smoke snapshot per product; does not count toward coverage.
python forward/gateio_cost_evidence_collector_v1.py --once

# Explicitly start the fixed 28-day foreground research collection.
python forward/gateio_cost_evidence_collector_v1.py --run-28d

# Verify journal hash links, raw payload hashes and coverage.
python forward/gateio_cost_evidence_collector_v1.py --audit
\`\`\`

Default evidence root:

\`data/research/gateio_cost_evidence_v1/\`

The bootstrap capture and the collector's scheduled journal are separate. A bootstrap sample never silently becomes a scheduled sample.

## Validation

- Unit tests cover Spot/Futures schema separation, timestamp units, crossed books, invalid timestamps, Futures no-sweep behavior, hash chaining, raw-file tampering and explicit scheduled-slot denominators.
- Latest isolated test run: **7 passed**.
- No service/timer was installed or enabled; no scheduled 28-day run has been started.
