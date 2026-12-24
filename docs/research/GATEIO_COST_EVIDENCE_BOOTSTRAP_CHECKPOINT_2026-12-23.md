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

Two collector smoke rounds are stored in scheduled_journal.jsonl: 2 Spot and 2 Futures observations. All are explicitly marked MANUAL_SMOKE, have no scheduled slot ID, and do not count toward the 28-day denominator.

A later Spot smoke observation was attributed to the fresh 15m regime report:
- Cost observation: 2026-12-23 09:20:54.805 UTC; spread 0.0211223353 bps.
- Snapshot-only visible-book impact for 100–1,500 USDT: buy about 0.010561 bps; sell about 0.174420–0.179199 bps. These are point-in-time depth estimates, not realized slippage.
- Regime evidence: RANGE at 09:15 UTC; regime-to-cost lag 354.805 seconds.
- Existing route: range_mean_reversion, state FAMILY_IDENTIFIED_NOT_AUTHORIZED, activation RESEARCH_ONLY_NOT_ACTIVE; candidate and paper-candidate generation are not authorized.
- Attribution status: ATTRIBUTED for the analysis scope Gate.io Spot BTC_USDT; execution-scope match is false because the expected execution scope is Tabdeal Perpetual Futures BTC_USDT.
- Candidate effect NONE; strategy rules unchanged; confirmation/risk gates not bypassed; execution and orders remain false.

The earlier 09:08 and 09:10 bootstrap snapshots were not retroactively assigned to the 09:15 regime; doing so would introduce lookahead. BULL and BEAR mappings are covered by tests, but no real BULL/BEAR sample has yet been attributed. The exact report blob used at initial attribution was not retained at that moment; a subsequent report blob was preserved and all underlying regime, close-time, 15m input-batch, run-manifest and strategy-source hashes were confirmed identical. The reconfirmation is explicitly recorded as a later verification, not substituted as the original source.

## Integrity

- Bootstrap journal: 4 events; raw-response hashes rechecked successfully.
- Collector smoke journal: 4 events; event hash chain and raw-response hashes audited successfully.
- Regime attribution journal: 2 hash-linked events (initial attribution + source-snapshot reconfirmation).
- All eight public market-response files passed SHA-256 revalidation; the preserved strategy report snapshot also passed its raw SHA-256 check.
- Raw files, journals and manifests: mode 0600; evidence root: mode 0700.

| Artifact | SHA-256 |
|---|---|
| Bootstrap journal | 5c91c553e69dc6da86c44f2844b067fbe5ca9494b8e5ef2fa0660077406bf378 |
| Collector smoke journal | cf932d34ae00857b50c8f7281e4e84f0f0f18a3c28c550452d386e6474388e3e |
| Regime attribution journal | f550bd073bbe83b9cece8d642acb7e8eda20b30ccecd8f23c35be2524a8f442c |
| Regime summary | 90de61235a621190efd6ca92a7cb08e9de9e7afc8320258decc219094e8afb9b |
| Manifest | 12e96a615872fd7f4bc22cda7dd0a65e65844cb5915aaa7dba3b51c98cdaef03 |

Additional attribution provenance:
- Cost raw-response SHA-256: 147b1acb14a57ca5d8f666726de926a7897d848ab6b9c352ac73e342df6978e2
- Cost event SHA-256: 88833380574dbb263126953d33fec638c3f3222087b75ddb214a4484628592e5
- Regime report SHA-256: e3aa9cda1dc4df957ca5ce2db0df3fc7d785d8580b5f7b104aad259e460b31ec
- Attribution event SHA-256: 1dd371681a1afd7f48775d1f47e5cf2cad48b8142cb4c3cf3cf0d4b5ca27bd99
- Reconfirmation report SHA-256: fb7ad6e616e55304b1f2533713f5d3fc590c76f61a2084ce5830ed55ac0b1c90
- Reconfirmation event SHA-256: 1b91b103daa136f146d9770d74937cc48b5b05468c41e5b0d45e9d201003b54d
- Reconfirmation report path: raw/regime_source/strategy_policy_v2_eval_report_20261223T092224553656Z_fb7ad6e616e5.json

## Scheduled coverage state

- Cadence: 60 seconds.
- Planned duration: 28 days.
- Expected slots: 40,320 per product.
- Scheduled observations recorded: 0 Spot / 0 Futures.
- Manual smoke observations: 2 Spot / 2 Futures.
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

It rejects lookahead, stale regime evidence and scope mismatches. Although the legacy strategy_policy_v2_latest file is dated 2026-10-25, the current strategy_policy_v2_eval_report was updated at 09:20:32 UTC and carries a hash-verified closed 15m RANGE snapshot as of 09:15 UTC. One later Spot book sample was safely attributed to RANGE; earlier samples were not retroactively assigned. The resulting context is descriptive metadata only. It does not change candidate generation, confirmation, risk, entry, exit, RR, activation or execution. It is not eligible for net-performance qualification because the current expected execution scope remains Tabdeal Perpetual Futures.

## Next gates

1. Complete PR #746 public-source contract review and CI.
2. Complete PR #747 collector and report-only attribution review and CI.
3. Separately authorize and start the bounded 28-day foreground collection.
4. Audit scheduled-slot coverage, timestamp health, raw hashes and product-specific data quality.
5. Obtain account-specific fee evidence and matched authorized fills before claiming personal fees or realized slippage.
6. Continue no-lookahead attribution for subsequent scheduled samples; report BULL/BEAR/RANGE distributions only after sufficient per-regime coverage, without changing family rules.
