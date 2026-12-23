# SDE Gate.io Historical Cost Evidence v1 — Design

**Date:** 2026-12-23  
**Status:** Design approved for isolated implementation on PR #750  
**Scope:** Gate.io Public Spot `BTC_USDT`, SDE BULL/BEAR/RANGE research replay, 2021–2024 only.

## 1. Objective

Replace the current fixed slippage assumptions with reproducible, timestamp-bound historical order-book evidence. Calculate observed spread and market-impact/VWAP costs at defined quote-notional scenarios, attach evidence to the existing SDE replay events, and keep fee and all-in cost verification explicitly separate.

This is research-only. It does not authorize training, performance promotion, Mother decisions, Paper/Live activation, orders, deployment or scheduler execution.

## 2. Evidence discovered

Official Gate Historical Quotation documentation states:
- Spot market-depth archives begin in **August 2021**.
- `orderbooks` is one file per UTC hour. Each file starts with a full-depth `set` snapshot, followed by `take/make` updates aggregated at 100ms.
- Spot filled-order/deal archives begin in **January 2023**.
- Archive paths are UTC-based and use `https://download.gatedata.org/spot/{type}/{YYYYMM}/BTC_USDT-{YYYYMMDDHH}.csv.gz` for hourly `orderbooks` files.

Official API `GET /spot/trades` rejects public trade-history queries older than 30 days and directs clients to the historical archive. A live read-only test confirmed this response.

### Read-only archive probes on the VPS

- Hourly orderbook files returned HTTP 200 for 2021-08, 2021-12, 2022-01, 2022-12, 2023-01, 2023-12 and 2024-12.
- 2021-07 returned HTTP 404, consistent with the published August 2021 depth-archive start.
- 2024-01 monthly Spot deals archive returned HTTP 200.
- No 2025 URL or data was queried.

### Parsed sample evidence

2024-01-01 00:00–01:00 UTC, `BTC_USDT`:
- Compressed archive bytes: 2,808,999; decoded bytes: 19,755,355.
- SHA-256: `26cfed330f79792114a188a666dfde9d6df384bb860392131aff329b729a1ffc`.
- 357,963 rows: 23,032 initial `set` levels, 167,839 `make`, 167,092 `take`.
- Timestamps were monotonic. The snapshot had one update ID; for updates, the next `begin-id` equaled previous `begin-id + merged-count`, with zero sequence gaps across 334,931 updates.
- Reconstructing to 00:30 UTC produced a non-crossed book with no missing `take` levels and no `take` amount exceeding available level quantity.
- At that one timestamp, mid=42,424.15 USDT, spread=0.02357 bps. Example depth sweep: buy-side slippage from mid was 0.01179 bps for 100/500/1,000 USDT; sell-side was 0.01179/0.05214/0.06732 bps respectively.
- This is a parser feasibility sample only, not a representative cost estimate or a strategy-performance claim.

2021-08-01 00:00–01:00 UTC:
- Compressed archive bytes: 4,059,258; decoded bytes: 31,224,492.
- SHA-256: `c91947976c47732971d5b9d2221688082767f3e9f9b67a339a21e8d1bca53dc9`.
- 497,333 rows; 20,612 `set`, 237,845 `make`, 238,876 `take`.

## 3. Existing assumptions — do not mislabel as actual

- Wave02 currently uses 20/30/32/40/50 bps round-trip sensitivity cases; the primary 32 bps case is explicitly unverified.
- Range currently uses 20/30/40/50 bps sensitivity and a zero-cost screen marked unverified.
- Existing Tabdeal FAPI book/fee modules are venue- and instrument-specific; do not apply them to Gate.io Spot.
- Gate `GET /wallet/fee` returns personal maker/taker rates and requires API-key authentication. No credentials were used. A current account fee is not proof of the user's historical 2021–2024 fee rate.
- Therefore observed historical market impact can be verified independently, but `costs_verified` and all-in net-performance eligibility must remain false until fee evidence is independently verified.

## 4. Proposed architecture

Add a research-only Gate.io historical order-book source and cost-evidence builder. It must:
1. Build hourly UTC archive URLs from requested event timestamps only.
2. Download only unique required hourly files to a temporary directory; never mirror full archives or persist raw depth data.
3. Hash each compressed source file and record its URL, byte count, source hash, target timestamp and parser version.
4. Require one full `set` snapshot at the hour start, a single consistent snapshot update ID, valid positive Decimal prices/quantities, monotonic timestamps, and contiguous update IDs using `next_begin_id = previous_begin_id + previous_merged_count`.
5. Reconstruct the book with `make` adding and `take` subtracting quantity. Missing levels, over-takes, negative levels, malformed rows, sequence gaps, crossed/empty books, insufficient depth or out-of-hour target timestamps fail closed.
6. Sweep the actual reconstructed asks for buys and bids for sells. Use Decimal arithmetic and a stable base quantity across entry and exit: derive base quantity from the entry mid for each quote-notional scenario, then use that same base quantity at exit.
7. Report best bid/ask, mid, spread (diagnostic only), VWAP, depth levels consumed, and side-specific slippage relative to mid. Slippage already includes spread/half-spread; never add spread a second time.
8. Preserve notional scenarios of 100/500/1,000 USDT unless evidence justifies a different bounded grid. These are scenarios, not a claim about account size.
9. Attach entry/exit evidence to existing SDE replay events and include a versioned `cost_evidence_model_id` in the run material for new cost-aware runs. Do not create a second Journal or queue; do not rewrite immutable prior reports.
10. Preserve `costs_verified=false`, `performance_eligible=false`, and all authority flags false. Store `market_impact_evidence_verified=true` only for fully reconstructed, source-hashed observations; store fee status separately as unverified.

## 5. Execution-time and instrument boundaries

- Entry timestamp: the candidate's declared `entry_timestamp`.
- Exit timestamp: the replay's declared `exit_time` (candle close) for the first implementation. Label it `CANDLE_CLOSE_PROXY`; do not claim exact intrabar stop/target fill timing.
- A later refinement may use the 100ms book/deal stream to recover intrabar trigger/fill timing, but only after its semantics are independently validated.
- Gate.io Spot does not provide a Spot short borrow model in this data contract. Any SHORT candidate must be marked `SPOT_SHORT_UNSUPPORTED` for execution-cost evaluation; do not silently cost it as a Spot market order. Margin borrowing/interest requires separate evidence and authorization.
- Depth archives start August 2021. Any candidate before 2021-08-01 is `BOOK_DATA_UNAVAILABLE`; do not impute or backfill with fixed bps and do not claim verified cost.
- 2025 remains completely prohibited and unread.

## 6. Fee and all-in cost boundary

- Public market-depth evidence can establish spread and order-book sweep impact.
- Personal fee evidence requires authenticated `GET /wallet/fee`; historical personal fee schedules may require account records and are not assumed available.
- Until a trusted fee source is explicitly authorized and verified, preserve the existing 10/11/15 bps-per-side fee cases only as named unverified sensitivity scenarios.
- Report three distinct states: `MARKET_IMPACT_VERIFIED`, `FEE_UNVERIFIED`, `ALL_IN_COST_UNVERIFIED`.

## 7. Safety and non-goals

- No 2025 access, no private API keys, no account balances/trades, no authenticated endpoint, no order placement.
- No full archive download, no permanent raw archive cache, no persistent HES footprint growth from raw data.
- No production Journal append, no Blackbox production append, no scheduler/worker activation, no deployment.
- No changes to Mother, Confirmation, Risk Gate, training/performance authority, Paper/Live activation or execution.
- No changes to historical 2025 locks or existing immutable reports.

## 8. Acceptance criteria

- Synthetic parser tests prove correct snapshot/update reconstruction, sequence validation, Decimal sweep and fail-closed behavior.
- Exact 2021-08 and 2024 archive samples pass source hash, row count, update-ID continuity and book invariants.
- 2021-07 missing archive fails closed as expected.
- Entry/exit evidence is attached to existing replay events with source URLs/hashes and notional/side/time identity.
- Long Spot costs can be computed for supported notionals; SHORT Spot candidates are explicitly unsupported.
- 2021 Jan–Jul candidates remain cost-unverified; no fallback to zero cost or fixed-bps actual.
- Existing sensitivity cases remain visible and clearly labeled unverified.
- BULL/BEAR/RANGE reports show coverage, missing-cost reasons, market-impact distributions and fee-verification status.
- Full regression passes; PR remains Draft/Open/Unmerged; no production side effects.
