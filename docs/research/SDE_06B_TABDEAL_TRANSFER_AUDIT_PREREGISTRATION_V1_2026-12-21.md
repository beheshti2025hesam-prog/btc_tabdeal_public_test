# SDE-06B — Tabdeal venue-transfer audit preregistration

**Status:** PREREGISTERED / READ-ONLY / NO STRATEGY SCORING  
**Date frozen:** 2026-12-21 UTC  
**Parent task:** [Issue #733](https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/issues/733)  
**Reference study:** SDE-06A, [PR #732](https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/732)  
**Exact prospective execution scope:** Tabdeal FAPI / perpetual futures / `BTC_USDT`  
**Canonical analysis-data venue:** Gate.io public Spot `BTC_USDT` (unchanged)

## 1. Research question

Do the four predeclared *descriptive* activity/realized-variance contrasts found on Gate.io BTC_USDT USDT perpetual during 2023–2024 also appear on the exact Tabdeal FAPI perpetual BTC_USDT instrument?

This audit does **not** test directional alpha, profitability, a trading strategy, a time filter, or the user's win-rate target. A transfer result cannot authorize a filter or Mother integration.

## 2. Frozen reference contrasts

Use UTC and preserve the original SDE-06A definitions. No post-view re-binning, alternate hour selection, threshold search, or date-window selection.

1. Volume share: 16:00–17:00 UTC versus the average of the other 23 UTC hours, normalized within each complete UTC day.
2. Realized-variance share: 16:00–17:00 UTC versus the average of the other 23 UTC hours, using the exact SDE-06A realized-variance construction once its source implementation/hash is pinned in the runner.
3. Weekend/weekday daily volume ratio.
4. Weekend/weekday daily realized-variance ratio.

The Gate.io reference reported 16:00–17:00 UTC volume share 6.024% versus 4.086% for the average other hour (+47.4%); realized-variance share 5.913% versus 4.091% (+44.6%); weekend volume 46.2% of weekday; and weekend realized variance 32.4% of weekday. These are descriptive venue-specific observations, not directional alpha.

## 3. Tabdeal source contract — hard preflight

Exact scope is `tabdeal / perpetual_futures / BTC_USDT`. Do not normalize the symbol to `BTCUSDT`, and do not mix Spot, Margin, and FAPI.

### Already evidenced public endpoint

- `GET https://api1.tabdeal.org/r/fapi/v1/depth?symbol=BTC_USDT&limit=100`
- Public, unauthenticated, read-only order-book snapshot.
- Existing adapter: `core/paper/tabdeal_fapi_book_cost_v1.py`.
- Its `lastUpdateId` is opaque audit metadata only; never treat it as a trade sequence, event timestamp, ordering key, or continuity proof.
- REST depth response has no authoritative exchange event timestamp in the existing evidence contract. Preserve local request-start, receive, and processing timestamps separately. Never manufacture an exchange timestamp.

### Not yet evidenced

No authoritative Tabdeal FAPI historical or streaming **exchange-published OHLCV candle** endpoint has been verified in the reviewed project evidence. The existing Tabdeal trade WebSocket is not a substitute: `trade.sequence` remains opaque and cannot be used to reconstruct candles, trade ordering, gaps, or event identity.

**Stop rule:** Before collecting a candle series, pin an official Tabdeal documentation source that explicitly defines the exact FAPI OHLCV endpoint, interval, timestamp semantics, closure/finality semantics, pagination, and volume units. Verify a small read-only response against the contract. If no such endpoint exists, mark the volume and realized-variance transfer tests `INSUFFICIENT_EVIDENCE`; do not infer bars from trades, ticker snapshots, or Gate.io data.

## 4. Observation design — if and only if source preflight passes

- Freeze this protocol and the exact collector/parser hashes before the first scored observation.
- Collect 52 complete consecutive UTC weeks (364 days) of exact-symbol Tabdeal FAPI 5m exchange-published OHLCV. No backfilled or reconstructed bars. A shorter partial interval may be used only for operational smoke checks and must not enter the inferential result.
- Collect public depth snapshots on a fixed 60-second cadence, 24/7, for the same window, using the existing adapter and public GET endpoint only. This cadence is for execution-book evidence, not a proxy for candle volume.
- Keep source timestamp, local request-start, local receive, and parse timestamps as separate fields. Record clock-offset diagnostics; do not silently shift timestamps to improve alignment.
- Retain raw response bytes (or immutable response payloads where permitted), endpoint, query, HTTP status, response hash, retrieval time, page/cursor boundaries, row counts, parser version, and exclusion reason. Do not retain credentials or private account identifiers.
- For every scheduled observation, record success, timeout, malformed response, stale response, missing interval, or explicit exclusion. Missingness is part of the journal, not silently dropped.
- No authenticated private endpoints, userTrades, account, balance, position, leverage, income, order, cancel, or write calls in this study.

## 5. Data quality and statistical procedure

- Reject duplicate or non-monotonic candle open times, unclosed candles, missing intervals, invalid OHLC geometry, non-finite/negative volume, symbol mismatch, and ambiguous units. Publish exact counts and reasons.
- Require at least 95% valid expected 5m candle coverage overall and at least 90% in every UTC hour and weekday/weekend stratum. If not met, return `INSUFFICIENT_EVIDENCE`.
- Require 52 complete UTC week blocks for the confirmatory report. Use the same week-block resampling unit and 5,000 bootstrap replicates as SDE-06A; pin the random seed and implementation hash before scoring.
- Report all four frozen contrasts with week-block 95% confidence intervals. Also report direction separately for the first and second 26-week halves. Do not add exploratory tests to the primary family.
- Adjust the four primary p-values with Holm correction. Report raw and adjusted values; do not treat statistical significance as evidence of directional alpha.
- No parameter tuning, alternative session windows, alternative weekend definitions, or outcome-conditioned exclusions.

## 6. Execution-cost evidence — separate from seasonality

Reuse the existing Tabdeal public depth adapter; do not rebuild it.

- Predeclare hypothetical quote notionals: 100, 500, 1,000, and 1,500 USDT; calculate bid/ask spread and buy/sell visible-book sweep VWAP from each captured snapshot.
- Report distributions by UTC hour and weekday/weekend, including median, p90, p95, valid-snapshot coverage, stale/missing rates, and visible-depth insufficiency.
- REST depth snapshots have receive time only under the current contract. Do not claim exchange event-time alignment or historical fill slippage from them.
- Existing one-point-in-time snapshots are not a historical distribution. Existing fee evidence is six capped fills at 10 bps per side and is not sufficient to establish current account fee tier or complete history.
- The existing conservative 11 bps fee + 5 bps slippage per side (32 bps round trip) remains an **unverified stress assumption**, not a measured cost.
- Fee tier, historical arrival-to-fill slippage, funding, and other instrument charges remain separate evidence requirements. If they cannot be independently verified, cost status remains `UNVERIFIED`; no net-performance claim is eligible.

## 7. Decision rules

- `TRANSFER_SUPPORTED`: only if the candle source contract passes, coverage gates pass, all four predeclared contrasts have week-block 95% intervals excluding zero in the same direction as Gate.io, and both 26-week halves agree in direction. This supports transfer of descriptive activity/variance seasonality only.
- `REJECT_TRANSFER`: source and coverage gates pass but one or more primary contrasts fail the frozen replication rule. Do not rescue by changing definitions.
- `INSUFFICIENT_EVIDENCE`: official OHLCV contract unavailable/ambiguous, data quality/coverage fails, too few complete weeks, or costs cannot be evidenced for any requested cost-qualified conclusion.
- Public depth cost distribution may be reported independently as `PARTIAL` if the candle source fails; it cannot substitute for OHLCV seasonality.

## 8. Existing evidence and reuse

- Existing public depth adapter: `core/paper/tabdeal_fapi_book_cost_v1.py`; exact-symbol GET-only; validates crossed/unsorted/duplicate levels and visible depth; retains opaque update ID without sequence semantics.
- Existing three-notional depth capture dated 2026-12-17: one response hash repeated across 100/500/1,000 USDT sweeps; spread approximately 0.111 bps; mid-to-VWAP impact approximately 0.0554 bps; not a historical distribution.
- Existing 2026-11-04 public depth capture: one 1,500 USDT sweep; spread approximately 0.3354 bps; impact approximately 0.1677 bps; not a historical distribution.
- Existing private fee capture: six exact `BTC_USDT` fills, maker/taker observation 10 bps per side, latest/capped only; insufficient to verify fee tier/history.
- Existing cost verifier remains the common gate. It currently returns `UNVERIFIED` for `tabdeal / perpetual_futures / BTC_USDT`; do not bypass or weaken it.
- SDE-03 Gate.io historical depth reconstruction incompatibilities are not Tabdeal evidence and must not be reused as verified cost data.

## 9. Safety and change boundaries

- Research-only, read-only, append-only artifacts.
- No production imports, Mother authority, Risk Gate changes, Paper activation, execution, leverage changes, account writes, service/timer changes, VPS deployment, or merge to main.
- Do not run or enable the existing private passive observer as part of this task. Public depth collection, if separately implemented, must use only unauthenticated GET.
- VPS working tree is currently dirty and on a non-main feature branch; do not reset, clean, checkout, stage, commit, or deploy it. Work from an isolated GitHub branch based on `main`.
- All result artifacts and source manifests must be SHA-256 bound and independently verifiable.

## 10. Initial disposition at preregistration

`BLOCKED_ON_OFFICIAL_TABDEAL_FAPI_OHLCV_CONTRACT`

The reviewed evidence confirms public FAPI depth and exact instrument identity, but does not yet establish a documented exchange-published Tabdeal FAPI candle source with interval/finality/pagination semantics. Therefore no Tabdeal volume/realized-variance transfer statistic is scored in this preregistration. The next implementation gate is documentation/source-contract verification, not strategy generation.
