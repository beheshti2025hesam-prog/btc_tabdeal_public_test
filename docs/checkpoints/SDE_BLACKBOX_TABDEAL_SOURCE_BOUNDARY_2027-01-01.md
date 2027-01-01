# SDE → Blackbox: Tabdeal Broadcast source boundary and evidence rules

**Decision date:** 2027-01-01  
**Status:** Binding data-integrity requirement; not an implementation-completion claim.

## Binding Tabdeal clarification

The original Persian exchange response is preserved at:
- `docs/protocol/evidence/tabdeal_broadcast_reply_2026-11-04.fa.txt`
- `docs/protocol/evidence/tabdeal_broadcast_reply_2026-11-04.metadata.json`
- Normalized contract: `docs/protocol/tabdeal_broadcast_clarification_2026-11-04.md`

The exchange's written answer is authoritative for Tabdeal FAPI/Margin Broadcast:
- `trade.sequence` is informational metadata only.
- Do not assume global, per-market or per-connection uniqueness; strict ordering or consecutiveness; replayability; reset behavior; or cross-reconnect comparability.
- Do not deduplicate by equal sequence values or infer missing trades from numeric jumps.
- Process every received trade message as an independent event.
- Persist full raw payload, market/symbol, event timestamp, local reception timestamp, connection/session epoch and a local receive ordinal.
- After disconnect, reconnect and resubscribe. REST reconciliation is only an approximate recent snapshot, not guaranteed recovery of every missed trade.
- Depth sequence is a separate domain and cannot recover or validate Broadcast trade completeness.
- Until a stronger official contract exists, Broadcast completeness remains UNKNOWN and cannot be promoted to decision-grade market data.

## Explicit boundary for SDE and Blackbox

SDE historical replay is currently scoped to **Gate.io Public Spot BTC_USDT** datasets. The existing shared replay runner fixes this source identity, and the Blackbox replay bridge accepts only Gate.io Spot dataset identity. Tabdeal Broadcast events are not an admissible substitute for Gate historical candles/trades and must never be silently mixed into the SDE historical dataset.

The Tabdeal collector/event journal is a separate forward-observation path. Its purpose is to preserve received events faithfully, not to claim a lossless market history. Its records must not enter SDE/Blackbox historical performance evaluation while completeness remains UNKNOWN. Approximate REST snapshots cannot fill or certify missing Broadcast events.

The exchange's Tabdeal response must not be generalized to Gate.io archive fields. Conversely, Gate archive `dealid` must not be treated as a Tabdeal sequence contract. For Gate archive processing, use the documented CSV schema (`timestamp, dealid, price, amount, side`; amount is base/stock quantity) and preserve provenance. Do not infer event identity or ordering from an undocumented identifier. Use timestamps for time buckets and official candle archives/REST for independent reconciliation.

## Required SDE data admission gates

1. Pin venue, product, symbol, endpoint/archive type, timeframe, exact date bounds, source URL, retrieval time, compressed byte count and SHA-256.
2. Validate archive integrity, row schema, timestamp bounds, chronological bucket coverage and numeric fields. Preserve every source row; never deduplicate by an unverified ID.
3. Reconcile trade-derived base volume and OHLC against official Gate candle archives at the finest common timeframe. Any unexplained discrepancy blocks admission.
4. Where available, independently reconcile quote volume against Gate REST candle data. A base-volume match is necessary evidence, not by itself a guarantee of complete quote-volume provenance.
5. Build 15m/1h/4h only from verified source data. Never infer quote volume as base volume multiplied by close.
6. Inventory the normalized JSONL with the existing shared replay inventory, requiring exact expected row counts, closed candles, no duplicate timestamps, no gaps, valid OHLCV and complete source hashes.
7. Only then run SDE → Applicability → existing Reconciler → Journal v2 Validator. A failed gate yields NO_TRADE/blocked research, not a repaired or silently accepted dataset.

## No parallel path / authority boundary

Reuse the existing SDE, shared replay, Reconciler, Journal v2 Validator, Blackbox bridge and append-only experience memory. Do not add a second collector, reconciler, journal, queue or memory.

Any Blackbox import must use the existing bridge's read-only preview first. If an append is later explicitly authorized, it must remain `FAMILY_RESEARCH`, idempotent, provenance-bound, `research_only=true`, and `training_eligible=false`; it must not create strategy candidates or grant performance/decision authority.

No merge, deployment, production writer activation, Paper/Live activation, orders, capital changes, 2025 data access, or Mother/Confirmation/Risk Gate changes are authorized by this decision.
