# SDE Gate.io Historical Cost Evidence v1 — Implementation Plan

**Design:** `docs/superpowers/specs/2026-12-23-sde-gateio-historical-cost-evidence-v1-design.md`  
**Status:** Approved for isolated research-only implementation  
**Base code/test head:** `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`

## Task 1 — Freeze the archive contract and test fixtures

- [x] Add synthetic hourly orderbook fixtures covering initial snapshot, make/take updates, merged update counts, multiple timestamps and known book states.
- [x] Add tests for URL construction (UTC month/hour), gzip/hash parsing, row schema, Decimal-only prices/quantities and hour bounds.
- [x] Add failing tests for update-ID gaps, invalid merged counts, missing/duplicate snapshots, missing take level, over-take, negative quantity, crossed book, insufficient depth and out-of-range target time.
- [x] Record exact 2024-01 and 2021-08 source hashes/row counts in the progress ledger; raw archives remain outside the repository.

## Task 2 — Implement the Gate.io historical orderbook source

- [x] Add `research/gateio_spot_historical_orderbook_cost_v1.py` (or an equivalent research-only module) with deterministic URL builder, bounded GET-only downloader, in-memory/temporary-only handling and source SHA-256.
- [x] Reconstruct one hourly book from `set` + `make` + `take`, verifying update-ID continuity as `next_begin_id = previous_begin_id + previous_merged_count`.
- [x] Support multiple target timestamps per hourly archive in one pass; fetch each unique hour once and delete the raw file after processing.
- [x] Fail closed on any parser, sequence, timestamp, book-invariant or depth failure.

## Task 3 — Implement observed market-impact calculations

- [x] Implement Decimal base-quantity sweeps across asks (BUY) and bids (SELL).
- [x] Derive base quantity from entry mid for 100/500/1,000 USDT notional scenarios and reuse the same base quantity at exit.
- [x] Return spread diagnostics, side-specific VWAP/slippage relative to mid, depth levels consumed, source URL/hash, target timestamp and parser/model version.
- [x] Ensure spread is not double-counted because slippage relative to mid already includes half-spread.
- [x] Add tests for buy/sell VWAP, insufficient depth, exact rounding, monotonicity and deterministic evidence hashes.

## Task 4 — Bind cost evidence to SDE replay events

- [ ] Add a versioned `cost_evidence_model_id` to new cost-aware replay run material so old immutable runs are not overwritten.
- [ ] Build an adapter/enrichment boundary that receives existing replay candidate/outcome events, gathers only their entry/exit timestamps, and attaches observed book evidence to ENTRY/RESOLVED/CENSORED events.
- [ ] Entry uses candidate `entry_timestamp`; exit uses declared `exit_time` with `CANDLE_CLOSE_PROXY` explicitly recorded.
- [ ] Do not fetch cost archives for NO_TRADE/REJECTED/DATA_EXCLUDED events.
- [ ] Keep one existing SDE event ledger and existing replay runner; no second Journal, queue or automatic Blackbox append.
- [ ] Mark pre-2021-08 observations `BOOK_DATA_UNAVAILABLE`; mark SHORT Spot as `SPOT_SHORT_UNSUPPORTED`; never replace missing evidence with zero cost.

## Task 5 — Keep fee evidence separate and preserve research-only status

- [ ] Keep fee assumptions 10/11/15 bps per side as unverified sensitivity only.
- [ ] Record `market_impact_evidence_verified`, `fee_evidence_status`, and `all_in_cost_verified` separately.
- [ ] Keep `costs_verified=false`, `performance_eligible=false`, and all authority flags false until fee evidence is independently verified.
- [ ] Add persisted audit checks for source hashes, adapter/model IDs, fee status, market-impact evidence, unsupported directions and no 2025 access.

## Task 6 — Evaluate BULL, BEAR and RANGE with cost coverage

- [ ] Run the same predeclared candidate cohorts with actual book-impact evidence for supported LONG Spot candidates.
- [ ] Preserve gross results and existing fee sensitivity cases; report observed market impact separately from fee assumptions.
- [ ] Report coverage by regime, timeframe, year, entry/exit side, notional, missing-data reason and book reconstruction failure.
- [ ] Do not claim BEAR SHORT cost verification on Spot; keep it separately unsupported until an authorized margin/futures cost source exists.
- [ ] Do not open 2025 or any holdout.

## Task 7 — Regression, evidence and checkpoint

- [ ] Run focused cost-evidence tests on exact HEAD.
- [ ] Run full repository regression and all relevant CI workflows.
- [ ] Record archive probes, sample hashes, cost-model version, coverage and unresolved fee gap in the SDE docs and Master Checkpoint.
- [ ] Confirm no raw archives remain, no production append occurred, PR #750 is Draft/Open/Unmerged, and no deployment/activation occurred.


## Implementation checkpoint — 2026-12-23

- Tasks 1–3 complete: 20 focused tests pass; the real 2021-08 and 2024-01 hourly archives were fetched and reconstructed on VPS with complete update-stream validation.
- Latest module/test commits are on the isolated PR branch; the raw archives were not committed or retained.
- Tasks 4–7 remain pending: SDE event integration, fee-status persistence, BULL/BEAR/RANGE coverage evaluation, and final regression/checkpoint.
