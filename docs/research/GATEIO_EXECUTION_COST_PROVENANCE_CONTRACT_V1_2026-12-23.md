# Gate.io execution-cost provenance contract v1

**Date:** 2026-12-23  
**Status:** RESEARCH CONTRACT / NOT VERIFIED / NO ACCOUNT ACCESS  
**Parent:** SDE Wave 02 outcome and cost review (PR #745)  
**Scope anchor:** Gate.io, exact instrument `BTC_USDT`; execution product must be explicit (`spot` or `perpetual_futures`) before any rate is accepted.  
**Primary historical stress assumption retained:** 32 bps round trip = 11 bps fee + 5 bps slippage per side. This remains an assumption, not an observed account cost.

## 1. Purpose and non-goals

This contract defines the evidence needed to replace an assumed fee/slippage input with reproducible, source-bound execution-cost evidence. It does not tune strategy parameters, select a cheaper scenario after viewing outcomes, authorize trading, or change Mother/Risk/Paper policy.

The 2021–2024 SDE outcome artifacts remain immutable. The 2025 seal remains in force. Any future rescore must consume a new, hash-bound cost evidence package and preserve the original 32 bps results as the historical baseline.

## 2. Venue/product identity is mandatory

Every evidence package must identify all of:

- venue: `gateio`
- product: exactly one of `spot` or `perpetual_futures`
- instrument: `BTC_USDT`
- settlement currency, where applicable: `USDT`
- account fee mode: standard / GT-discount / points / other documented mode
- order role: maker or taker, measured per fill rather than inferred solely from order type
- observation time and effective period (UTC)

Spot and perpetual-futures fee fields are not interchangeable. Gate's public futures contract schedule is not proof of the user's personalized rate. If the eventual execution venue/product differs from this scope, this contract must be versioned for that exact scope before scoring.

## 3. Fee evidence

### 3.1 Authoritative personal-rate source

Gate API v4 documents authenticated `GET /wallet/fee` as the personal trading-fee query. The method is GET, but the endpoint requires an API key and secret; a GET method alone is not proof that the exchange-side key has read-only permissions. For exact BTC/USDT perpetual futures, request the instrument-specific scope with `currency_pair=BTC_USDT` and `settle=USDT`; retain the returned `futures_maker_fee` and `futures_taker_fee`. For Spot, request `currency_pair=BTC_USDT` and retain `maker_fee`, `taker_fee`, and the applicable GT-discount fields.

Official source: https://www.gate.com/docs/developers/apiv4/en/wallet/

The older `GET /spot/fee` route is documented as deprecated in favour of `/wallet/fee`; it must not be used as the canonical personal-rate source.

### 3.2 Evidence to retain

- exact request path and non-secret query parameters (never API keys, signatures, headers, secrets, or user ID)
- official API documentation URL and retrieval timestamp
- raw response bytes in a restricted evidence store, or a redacted canonical response preserving all rate/mode fields
- SHA-256 of exact raw bytes and SHA-256 of the redacted canonical record
- account mode and the explicit confirmation that the response belongs to the intended execution account (identity itself is not copied into research artifacts)
- maker/taker rates, GT/points discount state, and product/settlement scope
- collector version/hash, response status, and retrieval time

A user-supplied masked export or screenshot can be accepted only if it clearly shows product, instrument, maker/taker rates, discount mode, and capture time. Mask account identifiers and balances. A public fee table, VIP tier estimate, old fill sample, or market-level default is not sufficient to certify the personal account rate.

### 3.3 Safety

No API key or secret may be pasted into ChatGPT, committed to Git, written into project artifacts, or copied into a journal. This research contract does not authorize an authenticated call. If a future read-only collector is separately approved, it must use an existing secure credential boundary, an explicit allowlist containing only the fee-query GET route, and must prove that no write-capable method/path is reachable.

## 4. Spread and visible-book impact protocol

Reuse the existing read-only book-cost adapter and its validation rules; do not create a second estimator.

For a new prospective observation series:

- exact instrument and product must match the declared execution venue/product
- sample the public order book on a fixed 60-second UTC cadence for 28 consecutive days
- freeze quote notionals before collection: 100, 500, 1,000, and 1,500 USDT
- record scheduled, successful, timeout, malformed, stale, crossed, empty, and insufficient-depth observations; never silently drop failures
- preserve exact raw response bytes, endpoint/query, HTTP status, local request-start/receive/processing timestamps, payload SHA-256, parser/adapter hash, and clock-offset diagnostic
- where the source has no authoritative exchange event timestamp, label it receive-time-only; never invent event time or claim exchange-time alignment
- require at least 95% valid observations overall and at least 90% in every UTC-hour and weekday/weekend stratum for a distributional report; otherwise return `INSUFFICIENT_EVIDENCE`

Report spread and buy/sell visible-book sweep impact distributions separately: count, coverage, median, p90, p95, maximum, stale/missing rates, and insufficient-depth rates by notional, UTC hour, and weekday/weekend.

A sweep from one book snapshot is an *instantaneous visible-book impact estimate*. It is not a realized fill, historical slippage, queue-position model, market-impact causal estimate, or proof of a fill at the displayed levels. Multiple notional calculations against the same payload count as one market observation.

## 5. Realized slippage protocol

Realized slippage requires a matched decision/arrival reference and actual fill records. Do not infer it from candle OHLC, mid-price after the fact, a single depth snapshot, or order submission price alone.

For each eligible fill, the minimum record is:

- stable internal decision/candidate ID and source market snapshot hash
- side, instrument, product, order intent type, TIF, maker/taker role, and intended quote notional
- decision timestamp, order-send timestamp, exchange acknowledgement timestamp, first-fill timestamp, each fill timestamp, and completion/cancel timestamp, with source and precision stated
- arrival reference price captured at the predeclared arrival event (prefer best bid/ask and mid from a synchronized book snapshot); record its raw source hash
- each fill price, base/contract quantity, quote value, fee amount/currency, rebate/discount, and exchange-reported role
- partial-fill aggregation, residual/cancelled quantity, and any conversion price used for fee currency
- latency and clock-offset diagnostics

For buys, compute signed implementation shortfall against the frozen arrival reference; for sells, reverse the sign so positive values consistently mean adverse cost. Report per-fill and per-order quantity-weighted results. Separate spread crossing, visible-book impact, latency/adverse selection, and residual unexplained shortfall only when the evidence supports that decomposition.

No real trades are to be created merely to collect slippage. If no naturally occurring, authorized fills exist, realized slippage remains `UNVERIFIED`; a replay or public-book simulation must be labelled simulated and cannot be promoted to realized execution evidence.

## 6. Other all-in cost components

For Spot, explicitly account for fee currency conversion, rebates/discounts, and any applicable borrow cost if margin is in scope. For perpetual futures, separately account for funding payments and their timestamps, contract/settlement rules, fee currency, and any other applicable charges. Funding is not a trading fee and must not be hidden inside maker/taker bps.

A cost package is incomplete if any material component for the chosen product is unknown. The all-in round-trip model must state entry and exit roles separately; it must not assume both legs are taker or maker without evidence.

## 7. Canonical evidence record

Each observation/evidence package must be append-only and include at least:

- schema/version and deterministic evidence ID
- venue/product/instrument/settlement scope
- source URL/endpoint, HTTP method, request parameters (non-secret), capture timestamp, and timestamp semantics
- raw response or restricted raw-artifact location, byte length, SHA-256, and redacted projection hash
- collector, parser, estimator, and policy source hashes
- fee schedule/account-mode evidence and effective time
- book sample coverage and quality counts
- matched fill count, matched notional, unmatched count, and realized-slippage distribution (or explicit unavailable reason)
- funding/other-charge status
- per-component status and final status
- `execution_enabled=false` and `orders_placed=false`

Do not include account IDs, API credentials, signatures, balances, positions, or unrelated personal data.

## 8. Verification states and fail-closed rules

- `UNVERIFIED`: personal fee evidence absent/stale/mismatched; insufficient book coverage; no matched fill data; unknown product; or a material cost component unresolved.
- `PARTIAL`: a bounded component (for example, spread distribution) is verified, but all-in cost is not. Partial evidence cannot qualify net performance.
- `VERIFIED_COMPONENTS`: fee schedule and one or more measured execution components independently pass their own source, scope, coverage, and hash checks; this label does not mean all-in cost is verified.
- `ALL_IN_COST_VERIFIED`: exact account/product/instrument fee rates are current and source-bound; spread/impact protocol passes; realized slippage has adequate matched evidence for the intended order style/size or is explicitly not required by a separately approved execution model; and all material product charges are accounted for.
- `INSUFFICIENT_EVIDENCE`: data or coverage is too weak to make the requested claim.

Never accept caller-supplied booleans, a 64-character hash without source bytes, a manually typed fee tier, or a single snapshot as proof. Existing central cost-verifier fail-closed behavior remains authoritative; this document does not override it.

## 9. Minimum review gates before any rescore

1. Confirm the exact execution product (Spot versus USDT perpetual) and order styles.
2. Obtain a current personal fee-rate record from the official read-only fee query or a suitably masked account export.
3. Independently validate the response scope, timestamp, raw-byte hash, and rate conversion to bps.
4. Collect and audit the frozen 28-day public book series for the exact execution instrument.
5. Establish matched realized-fill evidence without creating trades; if unavailable, keep realized slippage unverified.
6. Reconcile all applicable funding/borrow/fee components.
7. Have an independent reviewer verify the evidence package and central verifier result.
8. Only then create a new, separately versioned cost scenario and rescore; preserve the original 32 bps baseline and all prior outputs.

No fee/slippage value may be selected because it improves historical outcomes. The cost package must be frozen before any rescore.

## 10. Current disposition (2026-12-23)

`BLOCKED_ON_PERSONAL_FEE_AND_REALIZED_SLIPPAGE_EVIDENCE`

Public official documentation establishes the correct personal-rate query and the distinction between Spot and futures fields. It does not disclose this user's current personal fee rates. No authenticated account call was made and no user-specific fee tier is asserted.

Existing project evidence includes only a small capped historical fill sample and isolated public depth snapshots. Those artifacts do not establish a current personal fee schedule, a representative spread distribution, or a matched arrival-to-fill slippage distribution. The existing 32 bps stress assumption therefore remains unverified and unchanged.

SDE-06B separately confirms that the Tabdeal FAPI cost adapter is execution-cost-only and that one repeated depth payload is not a time series. Its Tabdeal venue-transfer study remains blocked on the official candle-source contract; that separate blocker is not solved or weakened by this Gate.io cost contract.

## 10A. Official public-book endpoint contract and timestamp semantics

The public book collector must be product-specific. These endpoints are unauthenticated public market-data reads; they are not execution or fill evidence.

### Spot

- Endpoint: `GET https://api.gateio.ws/api/v4/spot/order_book`
- Exact query: `currency_pair=BTC_USDT`, fixed `limit`, `with_id=true`.
- Official schema: `bids` and `asks` are price/quantity pairs; `current` and `update` are Unix milliseconds. `current` is the response-data generation time; `update` is when the order book last changed.
- Preserve both exchange timestamps exactly, plus local request-start, response-receive and processing timestamps. Do not silently substitute local receive time for exchange time.

### USDT perpetual futures

- Endpoint: `GET https://api.gateio.ws/api/v4/futures/usdt/order_book`
- Exact query: `contract=BTC_USDT`, fixed `limit`, `with_id=true`.
- Official schema: `bids` and `asks` contain objects with `p` (price) and `s` (size); `current` and `update` are `number(double)` fields. The official examples encode them as Unix seconds with fractional precision, and the live Gate.io payload captured for this checkpoint is consistent with seconds. `current` is response-data generation time; `update` is the last book-change time. Preserve the raw values and verify clock lag on every sample rather than silently assuming the unit.
- Preserve the original decimal timestamp values; do not round them to integer seconds.

The Spot and Futures payloads are different schemas and timestamp units. A parser must be selected by the explicit product field and reject a payload from the other product. Do not infer product from a symbol alone.

For USDT perpetual futures, the public order-book `s` field is contract size, not Spot base-asset quantity. Therefore a USDT-quoted sweep must NOT multiply `price × s` as though `s` were BTC. Before any futures notional sweep is computed, capture and hash the exact public contract record from `GET /futures/usdt/contracts/BTC_USDT`; validate `type`, `quanto_multiplier`, `status`, size precision and all applicable contract fields. Gate documents `quanto_multiplier` as the underlying-asset units represented by one contract. Until that record and its conversion formula are independently validated, Futures observations may report only book shape, best bid/ask and spread; depth-impact-by-USDT remains `NOT_COMPUTABLE_CONTRACT_MULTIPLIER_UNVERIFIED`.

The public contract record's `maker_fee_rate` and `taker_fee_rate` are market contract schedule fields, not proof of the account's personal rates. They must remain a separate benchmark from `GET /wallet/fee`.

For perpetual funding context, Gate documents public `GET /futures/usdt/funding_rate?contract=BTC_USDT&from=...&to=...`, returning timestamp `t` (Unix seconds) and decimal rate `r`. This is a historical market funding-rate series, not the user's realized funding cashflow. Preserve it separately; do not convert it into realized account cost without position size, direction, holding interval, contract conversion and settlement evidence.

The optional `id`/update-ID field is retained as opaque source metadata in each observation. Even where the official Futures documentation describes an incrementing book ID, this contract does not promote it to a cross-session identity, complete event sequence, replay detector, or proof of gap-free sampling. Raw-payload SHA-256 plus the scheduled observation identity remain the evidence identity. The existing exchange-sequence capability registry remains authoritative for any stronger sequence claim.

Official endpoint references:
- Spot depth: https://www.gate.com/docs/developers/apiv4/en/spot/
- USDT Futures depth: https://www.gate.com/docs/developers/apiv4/en/futures/

### Sampling arithmetic and coverage

A 60-second cadence over 28 complete UTC days has 40,320 scheduled observation slots. The journal must create one outcome per slot, including success and every failure class; it must not derive the denominator from successful rows. Missed slots are not backfilled with a later snapshot and must remain explicit gaps. A process restart starts a new collector epoch but does not reset the global UTC schedule or erase prior rows.

### Fee-rate interpretation

The official `GET /wallet/fee` response expresses rates as decimal fractions. Convert a rate to basis points only as `decimal_rate × 10,000` (for example, `0.001` = 10 bps). Preserve the original returned string and the conversion rule in the evidence record. Keep Spot `maker_fee`/`taker_fee` separate from Futures `futures_maker_fee`/`futures_taker_fee`; do not add GT/points deductions unless the returned mode fields prove they apply. The endpoint requires API key and secret authentication. Its GET method does not itself prove that the exchange-side key is restricted to read-only permissions.

### HES execution-scope isolation

This Gate.io evidence package is scoped only to the Gate.io product explicitly recorded in each observation. The current HES expected execution scope documented by the central transaction-cost verifier is Tabdeal Perpetual Futures `BTC_USDT`, while Gate.io Public Spot is the analysis-data source. Gate.io book/fee evidence must therefore NOT be injected into, relabelled as, or used to satisfy the Tabdeal execution-cost verifier. Any future change of execution venue/product requires a separate owner-approved execution-scope revision and verifier integration. This research contract does not make that change.

## 10B. Runtime and verifier deployment boundary (checked 2026-12-23)

The VPS active-release pointer resolves to immutable release `4f0d9365a39b650e9509bc43d154cd6927330f7b`. That release does not contain `forward/transaction_cost_verifier_v1.py`, `forward/execution_scope_v1.py`, or the Tabdeal book-cost estimator. The verifier implementation and its checkpoint are present in the separate dirty development working tree, but are not part of the active immutable release.

Consequently:
- This PR is a research contract only; it does not claim that Gate.io cost evidence is currently consumed by the active BULL/BEAR/RANGE analysis path.
- No current active strategy or range shadow service is modified by this PR.
- The central verifier's fail-closed contract remains the intended acceptance authority for a future separately reviewed integration, but operational availability in the active release must be proven again at that integration gate.
- No release pointer, active service, scheduled collector, or strategy policy is changed by this documentation update.

## 11. Official references

- Gate API v4 Wallet — personal fee query, `GET /wallet/fee`, product-specific fields and authentication requirement: https://www.gate.com/docs/developers/apiv4/en/wallet/
- Gate API v4 Spot — public `GET /spot/order_book`, response timestamp units and book fields: https://www.gate.com/docs/developers/apiv4/en/spot/
- Gate API v4 Futures — public `GET /futures/{settle}/order_book`, response timestamp units and book fields: https://www.gate.com/docs/developers/apiv4/en/futures/
- Gate API v4 Futures — public contract metadata including `quanto_multiplier`, order-size units and public maker/taker schedule: https://www.gate.com/docs/developers/apiv4/en/futures/
- Gate API v4 Futures — public historical funding-rate endpoint: https://www.gate.com/docs/developers/apiv4/en/futures/
- Gate API v4 Futures — contract maker/taker rates and authenticated `GET /futures/{settle}/fee`: https://www.gate.com/docs/developers/apiv4/en/futures/
- Gate Help Center — maker/taker distinction and position-value fee calculation: https://www.gate.com/help/futures/futures-logic/22079/futures-trading-fee-calculation
- Existing HES Tabdeal public depth estimator and capture remain the reusable implementation for the Tabdeal product only; they are not silently generalized to Gate.io.
