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
