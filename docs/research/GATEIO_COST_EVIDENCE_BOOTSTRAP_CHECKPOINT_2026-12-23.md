# Gate.io Cost Evidence Bootstrap Checkpoint

**Captured:** 2026-12-23 UTC  
**Status:** BOOTSTRAP ONLY / INSUFFICIENT EVIDENCE  
**Execution:** disabled; no orders placed

## Scope and boundary

- Analysis-data source: Gate.io Public Spot BTC_USDT.
- Separate market research scope: Gate.io USDT perpetual BTC_USDT.
- Expected execution scope currently documented by HES: Tabdeal Perpetual Futures BTC_USDT.
- Gate.io book, fee-schedule and funding-rate observations do not satisfy Tabdeal execution-cost verification.
- No authenticated account endpoint was called. No personal fee tier, account fills, realized slippage or realized funding cashflows were obtained.

## Bootstrap public observations

Four bootstrap source captures were persisted in data/research/gateio_cost_evidence_v1/journal.jsonl:

| Source | Result | Important observation |
|---|---|---|
| Gate.io Spot order book | HTTP 200 / parsed | Mid 47,358.35 USDT; spread about 0.021116 bps |
| Gate.io USDT Futures order book | HTTP 200 / parsed | Mid 47,350.05 USDT; spread about 0.021119 bps |
| Futures contract metadata | HTTP 200 / parsed | BTC_USDT, direct, multiplier 0.0001, status trading |
| Futures historical funding rates | HTTP 200 / parsed | 84 public rate rows over the requested 28-day range |

The Spot point-in-time depth sweep showed approximately 0.010558 bps impact against mid for the tested 100, 500, 1,000 and 1,500 USDT quote notionals in that single captured book. This is a hypothetical snapshot estimate, not realized slippage and not a representative distribution.

The Futures book parser records best bid/ask and spread only. Contract-size-to-quote-notional sweep remains blocked pending independent conversion review. Public contract maker/taker schedule fields are not personal account fee rates. Public funding rates are not realized account funding cashflows.

A further two manual smoke observations were captured through the versioned collector and stored in scheduled_journal.jsonl. They are explicitly marked MANUAL_SMOKE, have no scheduled slot ID, and do not count toward the 28-day denominator.

## Integrity

- Bootstrap journal: 4 events; raw-response hashes rechecked successfully.
- Collector smoke journal: 2 events; event hash chain and raw-response hashes audited successfully.
- All six raw response files passed SHA-256 revalidation.
- Raw files and journals: mode 0600; evidence root: mode 0700.

| Artifact | SHA-256 |
|---|---|
| Bootstrap journal | 5c91c553e69dc6da86c44f2844b067fbe5ca9494b8e5ef2fa0660077406bf378 |
| Collector smoke journal | d2411cc7ab8b23a9248f6f4a2b0400c156534d3bece64583d4592e95330c35ac |
| Manifest | e0afa7939c09bd8f71be765b5aad0b0e6d64de53b3b3e4ffa741268cd035cd18 |

## Scheduled coverage state

- Cadence: 60 seconds.
- Planned duration: 28 days.
- Expected slots: 40,320 per product.
- Scheduled observations recorded: 0 Spot / 0 Futures.
- Manual smoke observations: 1 Spot / 1 Futures.
- Collection state: BOOTSTRAP_CAPTURE_ONLY_NOT_SCHEDULED.
- No service or timer was installed, enabled or started.

Therefore time coverage is NOT STARTED, not 0% of a completed run. The current evidence status remains INSUFFICIENT_EVIDENCE.

## Existing HES candle-feed quality audit

A separate read-only audit of the current persisted Gate.io BTC_USDT candle files found no malformed rows, cadence gaps or OHLCV-invalid rows in the audited files:

| Interval | Rows | Coverage | Gaps | Invalid rows | Latest closed age |
|---|---:|---:|---:|---:|---:|
| 1m | 41,784 | 696.4 h | 0 | 0 | 48 s |
| 15m | 5,004 | 1,251 h | 0 | 0 | 408 s |
| 1h | 1,937 | 1,937 h | 0 | 0 | 408 s |
| 4h | 859 | 3,436 h | 0 | 0 | 4,008 s |

These checks establish the observed candle-file continuity for this audit only. They do not prove book-snapshot coverage or strategy profitability.

## Regime attribution boundary

The companion report-only module maps the latest already-closed, hash-verified 15m regime to:
- UPTREND → BULL / trend_breakout
- DOWNTREND → BEAR / trend_breakout
- RANGE → RANGE / range_mean_reversion

It rejects lookahead, stale regime evidence and scope mismatches. The currently persisted strategy_policy_v2_latest report is dated 2026-10-25, so it is not a valid contemporaneous regime reference for the 2026-12-23 bootstrap observations. No BULL/BEAR/RANGE attribution has therefore been applied to those samples yet; the report-only join awaits a fresh, hash-verified 15m regime snapshot. The resulting context is descriptive metadata only. It does not change candidate generation, confirmation, risk, entry, exit, RR, activation or execution. It is not eligible for net-performance qualification because the current expected execution scope remains Tabdeal Perpetual Futures.

## Next gates

1. Complete PR #746 public-source contract review and CI.
2. Complete PR #747 collector and report-only attribution review and CI.
3. Separately authorize and start the bounded 28-day foreground collection.
4. Audit scheduled-slot coverage, timestamp health, raw hashes and product-specific data quality.
5. Obtain account-specific fee evidence and matched authorized fills before claiming personal fees or realized slippage.
6. Join each book sample to the latest prior closed 15m regime snapshot, then report BULL/BEAR/RANGE distributions without changing family rules.
