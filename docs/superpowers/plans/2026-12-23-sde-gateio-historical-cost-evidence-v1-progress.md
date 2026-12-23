# SDE Gate.io Historical Cost Evidence v1 — Progress

**Design:** `docs/superpowers/specs/2026-12-23-sde-gateio-historical-cost-evidence-v1-design.md`  
**Plan:** `docs/superpowers/plans/2026-12-23-sde-gateio-historical-cost-evidence-v1-plan.md`  
**Status:** Discovery complete; implementation not started.  
**Code/test base:** `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.

## Discovery completed — 2026-12-23

- Existing Wave02 20/30/32/40/50 bps and Range 20/30/40/50 bps are unverified sensitivity assumptions. Range strategy screen itself uses `ZERO_COST_SCREEN_UNVERIFIED`.
- Existing Tabdeal FAPI cost modules are venue/instrument-specific and must not be reused as Gate.io Spot evidence.
- Gate official Historical Quotation docs show Spot market-depth data from August 2021; hourly orderbooks contain a full `set` snapshot plus 100ms-aggregated `take/make` updates. Spot deals archive begins January 2023.
- Public `GET /spot/trades` older than 30 days returned HTTP 400 with `INVALID_PARAM_VALUE` and directs clients to historical downloads.
- `GET /wallet/fee` is account-specific and requires API-key authentication; no credentials or private account data were accessed.

### Archive availability probes (VPS, read-only HEAD)

- HTTP 200: 2021-08, 2021-12, 2022-01, 2022-12, 2023-01, 2023-12, 2024-12 hourly orderbooks.
- HTTP 404: 2021-07 hourly orderbook.
- HTTP 200: 2024-01 monthly Spot deals archive.
- No 2025 archive URL or data was queried.

### Parsed archive samples (temporary files, deleted after test)

**2024-01-01 00:00–01:00 UTC orderbook**
- Compressed 2,808,999 bytes; decoded 19,755,355 bytes.
- SHA-256 `26cfed330f79792114a188a666dfde9d6df384bb860392131aff329b729a1ffc`.
- 357,963 rows; 23,032 `set`, 167,839 `make`, 167,092 `take`.
- 334,931 update rows; update IDs contiguous when next begin ID is previous begin ID + previous merged count; zero gaps.
- At 00:30 UTC, reconstructed book had no missing `take` levels, no over-takes, monotonic timestamps and a non-crossed best bid/ask.
- Single-snapshot example only: mid 42,424.15, spread 0.02357 bps; BUY 100/500/1,000 USDT slippage 0.01179 bps; SELL 100/500/1,000 USDT slippage 0.01179/0.05214/0.06732 bps.

**2021-08-01 00:00–01:00 UTC orderbook**
- Compressed 4,059,258 bytes; decoded 31,224,492 bytes.
- SHA-256 `c91947976c47732971d5b9d2221688082767f3e9f9b67a339a21e8d1bca53dc9`.
- 497,333 rows; 20,612 `set`, 237,845 `make`, 238,876 `take`.

## Current decisions

- Use archived historical book state at candidate entry and declared exit timestamps; exit is explicitly `CANDLE_CLOSE_PROXY` in v1.
- Use 100/500/1,000 USDT scenario notionals; derive base quantity from entry mid and reuse the same base quantity at exit.
- Spread is diagnostic only; side-specific slippage vs mid already includes half-spread.
- Pre-2021-08 candidates remain `BOOK_DATA_UNAVAILABLE`; no fixed-bps fallback is called verified.
- SHORT candidates on Spot remain `SPOT_SHORT_UNSUPPORTED` until margin/borrow evidence exists.
- Market-impact evidence and account-specific fee evidence remain separate. `costs_verified=false` and `performance_eligible=false` stay enforced.

## Next action

Start Task 1 with synthetic TDD fixtures for archive parsing, update-ID continuity, book reconstruction and Decimal buy/sell sweeps. Do not download full historical archives or write production data.


## Implementation update — 2026-12-23

- TDD RED confirmed before module creation: the new cost-evidence test suite failed because `research.gateio_spot_historical_orderbook_cost_v1` did not yet exist.
- Added `research/gateio_spot_historical_orderbook_cost_v1.py` and `tests/research/test_gateio_spot_historical_orderbook_cost_v1.py`.
- Focused synthetic suite: **20 passed**.
- The downloader is bounded to 20 MiB, validates the exact official Gate archive host/path, reads in chunks, checks Content-Length, and rejects all timestamps at/after 2025 before network access.
- The parser validates gzip/CSV schema, a single full-depth snapshot, positive Decimal levels, monotonic timestamps, exact `begin-id` continuity using previous `merged` count, and all `make/take` changes across the complete hour. It rejects missing/over-takes, crossed books, unsupported symbol, insufficient depth and out-of-hour targets.
- Actual VPS end-to-end source test through the module fetched and reconstructed 2021-08-01 00:30 UTC and 2024-01-01 00:30 UTC from official archives. Both source hashes and row counts matched the earlier raw probes; full-hour updates passed sequence and book-invariant checks.
- The 2024-01 sample produced observed spread 0.02357148 bps; same-timestamp market-impact round-trip samples were 0.02357148/0.06392592/0.07910592 bps for 100/500/1,000 USDT. These are one-time snapshots only, not historical averages or strategy results.
- The 2021-08 sample produced observed spread 1.21787626 bps at its selected timestamp. This demonstrates why a single fixed slippage value is not a historical cost model.
- Fees remain UNVERIFIED; all-in costs and performance eligibility remain false. Raw archives were held in temporary memory/download scope and deleted; no persistent archive cache was created.

## Next implementation step

Integrate the cost-evidence provider into the existing shared replay event path (one Journal only), bind the versioned cost model ID into new replay run material, and attach source-hashed entry/exit market-impact evidence to resolved/censored candidate events. Preserve the explicit `CANDLE_CLOSE_PROXY` exit timing, missing-data statuses, Spot-short unsupported status and all false authority flags.
