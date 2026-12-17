# Tabdeal FAPI Readiness Matrix v1

**Assessment date:** 2026-12-17
**Scope:** evidence/readiness only. This document does not authorize Paper production, private-data polling, exchange execution, or leverage changes.

## Decision

**FAPI readiness: BLOCKED / NOT VERIFIED.** The repository already contains a signed-GET-only client, a historical fee-observation parser, and a hardened one-shot snapshot service. These are implementation capabilities, not proof that the exchange account, symbol contract, current fee tier, or order lifecycle are ready.

Keep all live execution and order writes disabled. A single owner-approved signed-GET diagnostic snapshot was captured on 2026-12-16 UTC; the exchange-side API-key permission scope was not independently verified. Treat that capture as diagnostic evidence only. Do not repeat or schedule private polling until the key is independently confirmed read-only through the exchange.

## Evidence labels

- **DOC-VERIFIED:** endpoint or behavior is visible in a pinned official Tabdeal source. The SDK/Postman collection is supporting evidence, not a substitute for a pinned formal API specification.
- **LIVE-CAPTURED:** raw unauthenticated public response captured from the official endpoint and preserved with byte count and SHA-256. This proves only the returned fields at capture time, not undocumented exchange semantics.
- **PRIVATE-LIVE-CAPTURED:** a one-time signed-GET diagnostic summary with source hash; it does not prove exchange-side API-key permission scope or authorize repeat polling.
- **IMPLEMENTED / NOT LIVE-VERIFIED:** the repository contains a bounded implementation or test, but no successful exchange response was captured in this assessment.
- **UNKNOWN:** current response schema, exact values, or behavior is not established by evidence.
- **BLOCKED:** must remain disabled until the listed evidence and approval exist.

## Readiness matrix

| Area | Evidence currently available | Status | What is still required |
|---|---|---|---|
| FAPI base/read routing | Official SDK uses `https://api1.tabdeal.org`, with separate `/fapi/` and `/r/fapi/` bases. | DOC-VERIFIED | Pin the SDK source revision used as evidence. |
| Public symbol metadata | Official endpoint response captured from the VPS without credentials: 131 symbols; exact BTC entry is `BTC_USDT`, `TRADING`, BTC/USDT, `pricePrecision=1`, `quantityPrecision=5`, `quotePrecision=3`. Raw response is preserved in `evidence/TABDEAL_FAPI_EXCHANGEINFO_20261216.json`. | LIVE-CAPTURED | Re-capture periodically and confirm exchange's precision semantics; this endpoint does not expose all order filters. |
| Symbol identity / aliases | Eight unauthenticated public GET variants across `/r/fapi/` and `/fapi/` were captured on 2026-12-16. `symbol=BTC_USDT` and `symbols=BTC_USDT` return the BTC record; `symbol=BTCUSDT` and `symbols=BTCUSDT` return an empty array. The official docs' sample and SDK use `BTCUSDT`, while the live public market list and WebSocket topic use `BTC_USDT`. | LIVE-CAPTURED / DOC DISCREPANCY | Keep exact observed public canonical `BTC_USDT`; do not normalize or alias. Resolve REST order/private symbol identity separately before any account polling or execution. |
| Price tick, quantity step, min/max quantity, min notional, contract status | Two additional live public captures on 2026-12-16: filtered `exchangeInfo?symbol=BTC_USDT` returns the same BTC record and still no `filters`/tick/step/min/max/notional fields (152 bytes; SHA-256 `3c6263613d11f8ca498c44f4cef4b68fb49927e63404451b1b45883c17630d5c`); `exchangeInfo?symbol=BTCUSDT` returns `{"symbols":[]}` (14 bytes; SHA-256 `7fc593a12f45ccba66e9c066a76d538a49f932e767ebd08b33d3ddc63f965d44`). | PARTIAL / UNKNOWN | Obtain authoritative order-filter rules and boundary semantics. Do not equate decimal precision with tick/step or minimum-notional constraints. |
| Leverage query | SDK exposes signed `GET /r/fapi/v1/leverage`; repository client implements a signed-GET allowlist. | IMPLEMENTED / NOT LIVE-VERIFIED | Confirm account access and returned symbol/value. This does not authorize changing leverage. |
| Leverage brackets / notional tiers | No verified bracket endpoint or response was established in the inspected SDK evidence. | UNKNOWN | Obtain official endpoint/schema or explicit exchange confirmation; otherwise block risk sizing based on assumed brackets. |
| Margin mode and position mode | No verified read endpoint/response for isolated/cross or one-way/hedge mode was established. | UNKNOWN | Obtain authoritative read evidence for both settings and their account/symbol scope. |
| Account, balances, positions | SDK exposes signed GET methods for account, balance and position risk; repository client implements read-only calls. | IMPLEMENTED / NOT LIVE-VERIFIED | No authenticated snapshot was taken; exact fields and account state remain unknown. |
| Mark price, liquidation price, maintenance margin | Position-risk endpoint exists, but the exact current response fields and semantics were not captured. | UNKNOWN | Capture and schema-validate actual response; establish units, update timing and nullability. |
| Open orders / order history | SDK exposes signed GET methods for open orders, all orders and individual order lookup. | DOC-VERIFIED | Verify status transitions, pagination/limits, timestamps and order identity from read-only evidence. |
| User trade history | SDK exposes signed GET `userTrades`; current repository parser enforces exact symbol and hashes payloads. The working implementation caps requests at 100; `fromId` pagination is not established as usable. | IMPLEMENTED / LIMITED | Prove complete time-window retrieval or retain explicit incomplete-coverage status. Never infer completeness from fewer than 100 rows. |
| Fees and commissions | SDK exposes signed GET `income`; repository parser reconciles observed trade commissions and income rows by asset without inventing missing conversions. | IMPLEMENTED / HISTORICAL ONLY | Current evidence is capped/incomplete; it cannot establish the exchange fee schedule or future maker/taker tier. |
| Forced liquidation history | SDK exposes signed GET `forceOrders` with symbol filtering. Existing code treats time-filter coverage as unsupported/unreliable and the result as capped. | IMPLEMENTED / LIMITED | No complete historical coverage claim until the exchange proves reliable time filtering/pagination. |
| Funding rate / funding settlement | No verified funding-rate or settlement endpoint/schema was established in the inspected SDK evidence. | UNKNOWN | Obtain official endpoint and sample response; verify interval, sign, units, timestamps and settlement history. |
| SL/TP trigger semantics and persistence | Official docs expose a mutating POST `/fapi/v1/position` for position SL/TP; no safe, verified readback/persistence contract is established here. | BLOCKED | Prove trigger source, accepted precision, persistence across reconnect/restart, partial close behavior and failure handling using official evidence or a separately approved test environment. |
| Close-position semantics | Official docs expose mutating `DELETE /fapi/v1/position`; the order API explicitly says `reduceOnly` is currently unsupported (default false). | BLOCKED | Obtain authoritative close/reduce-only semantics and prove side/quantity, partial-close behavior, idempotency and reconciliation before any execution adapter is considered. |
| API-key permission scope | SDK labels private methods as signed `TRADE`; that label does not prove the actual API key is exchange-side read-only. | BLOCKED | Verify the key's permission screen/settings independently. Never infer permissions from the client implementation. |
| Host snapshot service | A single owner-approved diagnostic run completed on 2026-12-16 UTC using the signed-GET-only client and encrypted systemd credentials. Summary evidence: `evidence/TABDEAL_FAPI_PRIVATE_READONLY_SNAPSHOT_20261217.json`. The unit is **static/inactive** after the run; no timer or recurring polling is configured. | ONE-SHOT COMPLETED / REPEAT BLOCKED | The exchange-side API-key permission scope remains UNKNOWN. Do not repeat, schedule, or broaden private polling until read-only scope is independently confirmed at Tabdeal. The diagnostic run is not an execution-readiness gate pass. |

## Live public FAPI response — captured evidence

- Endpoint: `GET https://api1.tabdeal.org/r/fapi/v1/exchangeInfo` (no API key or private credentials).
- Captured at: `2026-12-15T21:04:21.278069+00:00`.
- Raw response: `docs/protocol/evidence/TABDEAL_FAPI_EXCHANGEINFO_20261216.json`.
- Byte count: `18471`.
- SHA-256: `1390d0059a00acfcae2923c32be22c30a66b518d5e15aecef8f51b71179d8c5a`.
- Response contained 131 symbol records. The exact BTC record was `BTC_USDT`, `status=TRADING`, `baseAsset=BTC`, `quoteAsset=USDT`, `pricePrecision=1`, `quantityPrecision=5`, `quotePrecision=3`.
- Important limitation: this response did **not** contain BTC `filters`, `tickSize`, `stepSize`, minimum/maximum quantity, or minimum notional. Precision fields alone are insufficient to construct safe order quantities or prices.

## Targeted symbol-query captures — 2026-12-16

Both requests were unauthenticated public GETs from the enrolled VPS; no private credentials or account endpoints were used.

- `GET https://api1.tabdeal.org/r/fapi/v1/exchangeInfo?symbol=BTC_USDT` returned HTTP 200 and the exact BTC record only. Raw response: `docs/protocol/evidence/TABDEAL_FAPI_EXCHANGEINFO_BTC_USDT_FILTERED_20261216.json`; 152 bytes; SHA-256 `3c6263613d11f8ca498c44f4cef4b68fb49927e63404451b1b45883c17630d5c`.
- `GET https://api1.tabdeal.org/r/fapi/v1/exchangeInfo?symbol=BTCUSDT` returned HTTP 200 with `{"symbols":[]}`. Raw response: `docs/protocol/evidence/TABDEAL_FAPI_EXCHANGEINFO_BTCUSDT_ALIAS_20261216.json`; 14 bytes; SHA-256 `7fc593a12f45ccba66e9c066a76d538a49f932e767ebd08b33d3ddc63f965d44`.
- The pinned official Postman collection describes exchange info as returning active futures markets "with filters", but the current live all-symbol and symbol-filtered responses do not contain those filters. This is a documented-source/live-response discrepancy, not permission to infer missing rules. The canonical live symbol remains `BTC_USDT`; the `BTCUSDT` query alias is empty in this capture.
- Result: the missing order filters are confirmed absent from both observed response shapes. Keep order-filter readiness **BLOCKED** until Tabdeal supplies authoritative filter data or written boundary rules.

## Expanded public query-variant capture — 2026-12-16

Eight unauthenticated GET variants were executed from the enrolled VPS against the official host. No API key, account data, private endpoint, or mutation was used. Full request metadata, response byte counts, SHA-256 hashes, and the three distinct raw response bodies are preserved in `evidence/TABDEAL_FAPI_EXCHANGEINFO_QUERY_VARIANTS_20261216.json`.

- `/r/fapi/v1/exchangeInfo` and `/fapi/v1/exchangeInfo` both returned the same 131-symbol body (18,471 bytes; SHA-256 `1390d0059a00acfcae2923c32be22c30a66b518d5e15aecef8f51b71179d8c5a`).
- `symbol=BTC_USDT`, `symbols=BTC_USDT`, and `symbols=BTC_USDT,BTCUSDT` each returned the same one-symbol BTC body (152 bytes; SHA-256 `3c6263613d11f8ca498c44f4cef4b68fb49927e63404451b1b45883c17630d5c`).
- `symbol=BTCUSDT` and `symbols=BTCUSDT` each returned `{"symbols":[]}` (14 bytes; SHA-256 `7fc593a12f45ccba66e9c066a76d538a49f932e767ebd08b33d3ddc63f965d44`).
- Official docs section FAPI exchangeInfo (https://docs.tabdeal.org/, section “اطلاعات بازارهای اهرم حرفه ای”) describes `BTCUSDT` as its sample symbol and documents only precision fields in its example response; it does not specify `filters`, tick/step sizes, or minimum notional. The official Postman collection also uses `BTCUSDT` and claims filters, but has no saved response example. The current live endpoint rejects that alias in its filter and returns `BTC_USDT` as the market identifier.
- The discrepancy is unresolved. No automatic symbol rewrite, order parameter mapping, tick/step inference, or order readiness is allowed.

## Public FAPI market-symbol probes — 2026-12-16

Four additional unauthenticated public GETs were run against `/r/fapi/v1/depth` and `/r/fapi/v1/aggDepth`; metadata and response hashes are preserved in `evidence/TABDEAL_FAPI_MARKET_SYMBOL_PROBES_20261216.json`.

- Both endpoints accepted `symbol=BTC_USDT` (HTTP 200). The aggregated-depth response explicitly identified `market_info.symbol=BTC_USDT` and returned the BTC precision fields.
- Both endpoints rejected `symbol=BTCUSDT` with HTTP 400, code `1208`, message `Invalid symbol` (36-byte error body; SHA-256 `824713a733e7c149e2afdcf365f3375731cc0a5a80b6f4fe3198637107b85e50`).
- This independently corroborates underscore-form identity for these **public market-read endpoints only**. It does not prove that private order/account routes accept the same symbol; that remains unresolved and blocked.

## Official FAPI order-contract constraints — documentation review

The official FAPI documentation at https://docs.tabdeal.org/ (sections “ارسال سفارش اهرم حرفه ای” and “بستن پوزیشن”) was reviewed on 2026-12-16:

- The documented new-order endpoint is `POST /fapi/v1/order`; only `LIMIT` and `MARKET` are listed as supported order types.
- The docs explicitly state `reduceOnly` is **currently unsupported** and defaults to `false`. Therefore, an order cannot be treated as a safe reduce-only close merely by setting this parameter.
- For `MARKET`, the docs say `quantity` may be calculated by the server if needed. HES must not rely on an undocumented server-selected quantity for risk sizing; the safe adapter must supply and verify an explicit bounded quantity if the endpoint permits it.
- Order lookup and cancellation are documented by `orderId`; `origClientOrderId` is described as unsupported for lookup/cancel. The lifecycle therefore needs a tested exchange order-ID reconciliation path.
- A separate `DELETE /fapi/v1/position` close-position endpoint is documented. The docs do not establish partial-close, idempotency, or reconnect semantics sufficient for HES release.
- These are documentation-derived constraints, not live-tested behavior. No mutating endpoint was called.

## Existing repository safeguards

- `core/execution/tabdeal_fapi_readonly.py`: exact endpoint allowlist; signed GET only; rejects unknown endpoints/parameters; credential loading from systemd credential files; sanitized failures.
- `core/paper/tabdeal_fapi_fee_reconciliation_v1.py`: offline historical observation only; preserves unpriced commission assets; hashes input payloads; does not verify future fee tiers.
- `scripts/run_tabdeal_private_readonly_snapshot_v1.py`: one-shot summary capture; no raw user-trade, income or balance amounts persisted; exact symbol aliases remain independent.
- `deploy/systemd/hes-tabdeal-private-readonly-snapshot.service`: hardened one-shot service; currently not enabled or active on the inspected host.
- `tests/execution/test_tabdeal_fapi_readonly.py` and `tests/execution/test_tabdeal_private_readonly_snapshot_contract_v1.py`: enforce read-only endpoint and service boundaries.

These safeguards do not establish exchange-side permissions or live endpoint correctness.

## Release gates — ordered, no bypass

1. **Independent API permission check:** confirm the key has read-only permissions at the exchange. If this cannot be proven, stop.
2. **Public contract evidence:** capture and hash exact BTC `exchangeInfo` response; resolve canonical symbol and all quantity/price/notional filters.
3. **Private read-only evidence:** one owner-approved signed-GET diagnostic snapshot has already been captured before independent key-scope confirmation; it is recorded for transparency but does NOT satisfy gate 1 or authorize repeat polling. Any future snapshot requires gates 1–2, explicit operational approval, and independently confirmed exchange-side read-only key scope.
4. **Account/risk contract:** verify leverage, margin/position mode, balances, position-risk fields, mark/liquidation semantics, funding and liquidation evidence.
5. **Order lifecycle contract:** independently prove order status, SL/TP trigger/persistence, close/reduce-only and reconnect/reconciliation semantics in a non-live test environment.
6. **Owner + ChatGPT adversarial review:** the project operating model is owner + ChatGPT; no third-party human reviewer is assumed. ChatGPT performs adversarial review, and the owner retains final merge/deploy/product-acceptance authority. Any unresolved safety finding blocks release.
7. **Only then:** consider controlled Paper integration and prospective OOS collection. Market analysis remains Gate.io public Spot BTC_USDT; Tabdeal is not promoted to a market-data source.

## Current safety state

- `execution_enabled=false`
- `orders_placed=false`
- `live_execution_enabled=false`
- One signed-GET diagnostic snapshot was captured on 2026-12-16 UTC; source hash and sanitized result statuses are recorded in `evidence/TABDEAL_FAPI_PRIVATE_READONLY_SNAPSHOT_20261217.json`.
- No write endpoint was called; no order was placed; execution remained disabled.
- Exchange-side API-key permission scope remains UNKNOWN; no recurring private polling is enabled.
- No persistent service, timer, configuration, or active release was changed; the one-shot diagnostic service was started for this capture and returned to inactive.

## Additional official source — Postman collection

Official Tabdeal Postman collection:
https://github.com/Tabdeal-Exchange/tabdeal-api-postman/blob/5b63f61cc6551a2a847ac39af993717851c293fe/Tabdeal-API-Postman.postman_collection.json

- Upstream repository commit: `5b63f61cc6551a2a847ac39af993717851c293fe` (2026-05-11).
- Collection file blob SHA observed during inspection: `031882580b7a18d2c73332ac87d9a818f447a82b`.
- The collection corroborates the documented FAPI route inventory, including public `GET /r/fapi/v1/exchangeInfo`, private read routes, and the existence of mutating position/order routes.
- Its FAPI exchange-info request has no saved response example. It therefore does **not** establish current BTC filters, live response fields, account permissions, or order/SL-TP behavior. Older saved Spot examples are not evidence of current Futures contract values.
- Treat this as a pinned supporting source, not a formal OpenAPI schema or live exchange verification.

## Primary source — pinned revision

Official Tabdeal Python SDK, `tabdeal/future.py`:
https://github.com/Tabdeal-Exchange/tabdeal-python/blob/5d414c3997143b32b933366678a67a72698320c1/tabdeal/future.py

- Upstream commit: `5d414c3997143b32b933366678a67a72698320c1` (2026-05-10; message: `[fix] base_read_url for read apis`).
- The GitHub commit API reports this commit's signature as **unsigned**. The revision is pinned for reproducibility, not asserted as cryptographically verified.
- This SDK is supporting evidence only. Attach the formal API/Postman specification and exact response hashes before using this matrix as a release artifact.


## Official docs.tabdeal.org review + repeat public probe — 2026-12-17

The official documentation was read directly at https://docs.tabdeal.org/ (FAPI sections: exchangeInfo, depth, userTrades, income, and WebSocket). A fresh unauthenticated VPS probe was captured and hashed in `evidence/TABDEAL_FAPI_DOCS_AND_PUBLIC_REPROBE_20261217.json`.

### Documentation findings

- FAPI `exchangeInfo` is documented as `GET /r/fapi/v1/exchangeInfo`; `symbol` and `symbols` are optional. The docs' sample uses `BTCUSDT`, but the sample response contains only symbol/status/assets/precision fields and does not define filters, tick size, step size, min/max quantity, or minimum notional.
- The FAPI WebSocket depth topic explicitly uses underscore form, e.g. `special_margin@BTC_USDT@depth@1000ms`.
- FAPI `userTrades` is a signed `TRADE` GET. Its sample includes `commission`, `commissionAsset`, and `maker`.
- FAPI `income` is a signed `TRADE` GET. The documented `incomeType` values include `MakerCommission` and `TakerCommission`.
- These sections do not publish a current numeric FAPI maker/taker rate or the account's effective fee tier. Therefore documentation alone cannot set the Paper cost model.

### Fresh live public re-probe

Captured at `2026-12-16T21:17:04.982412+00:00` UTC from the enrolled VPS. All requests were public GETs with no credentials.

| Request | Result |
|---|---|
| `exchangeInfo` all symbols | HTTP 200; 131 symbols; BTC canonical value `BTC_USDT`; body SHA-256 unchanged from prior capture |
| `exchangeInfo?symbol=BTC_USDT` | HTTP 200; one BTC record; SHA-256 `3c6263613d11f8ca498c44f4cef4b68fb49927e63404451b1b45883c17630d5c` |
| `exchangeInfo?symbol=BTCUSDT` | HTTP 200; empty symbols; SHA-256 `7fc593a12f45ccba66e9c066a76d538a49f932e767ebd08b33d3ddc63f965d44` |
| `depth?symbol=BTC_USDT&limit=5` | HTTP 200; valid order book; SHA-256 `47a148ed7745d14b435c34a4bd77b0c461204237dbbc653eaf01f9acc8d45564` |
| `depth?symbol=BTCUSDT&limit=5` | HTTP 400; code `1208`, `Invalid symbol`; SHA-256 `824713a733e7c149e2afdcf365f3375731cc0a5a80b6f4fe3198637107b85e50` |

### Updated interpretation

The live result reproduces the underscore-form requirement for **public market-read endpoints only**. It does not resolve private order/account symbol identity; no automatic aliasing is permitted. Precision fields are not order filters. The FAPI fee rate remains unverified: the documented signed read endpoints provide a route to reconcile actual commissions later, but no authenticated request or account data was used here.

**Readiness remains BLOCKED.** Do not activate Paper or private snapshot polling. Next safe path: obtain exchange-confirmed order filters and current fee/tier evidence; only after separate owner approval and verified read-only key permissions may the private `userTrades`/`income` snapshot be considered.


## Official public fee schedule capture — 2026-12-17

The official Tabdeal commission page was fetched directly from the enrolled VPS using an unauthenticated HTTPS GET: https://tabdeal.org/commissions. Raw HTML byte count: 223,278; SHA-256: `47cdcda1fff6305060308ed92b59f3b53f0461de563f41e0143835ba7bbb12f6`. Evidence: `evidence/TABDEAL_FAPI_PUBLIC_FEE_SCHEDULE_20261217.json`.

- The page identifies the product as **اهرم حرفه‌ای** (Professional Leverage) and publishes **current fee = 0.001**, i.e. **0.1%** of traded value.
- The visible fee table labels Taker and Maker columns; all four displayed levels show `0.001` in both columns.
- The page explicitly says all users temporarily receive a trading-fee discount for this product. Treat this as a published, time-sensitive fee schedule, not a permanent guarantee.
- This improves the fee-rate evidence from UNKNOWN to **DOC/LIVE-WEB-CAPTURED published rate = 0.001** for Tabdeal Professional Leverage. It is not an authenticated account-specific fill reconciliation.

**Cost gate remains PARTIAL / BLOCKED:** do not mark total costs verified. Actual commission on fills, maker/taker classification, account-specific effective rate, slippage/market impact, and funding costs remain to be verified separately. A fee-only input must never be presented as complete execution cost evidence.


## Scope guard — do not apply FAPI fees to the current Paper proxy

A read-only inspection of the active VPS Paper risk context at `/opt/hes-trade-agent/data/forward/paper_risk_context_v1.json` confirms:

- Paper simulation scope is `source=gateio_public_spot`, `symbol=BTC_USDT`, `timeframe=15m`.
- `leverage=1`; `funding_cost_model=NOT_APPLICABLE_TO_SPOT_PROXY`.
- Current `fee_fraction_per_side=0.001` and `slippage_fraction_per_side=0.0005` are explicitly marked as test assumptions, not verified Gate.io fees or slippage.
- PR #662's PaperExecutionAdapter is explicitly local-only and has no venue transport, API credentials, or exchange order method. It is not a Tabdeal execution adapter.

Therefore, the published Tabdeal Professional Leverage rate `0.001` is **separate future-venue evidence** and must NOT be used to claim that the current Gate.io Spot Paper proxy costs are verified. The current Paper cost gate remains open until Gate.io Spot fee-tier and realistic slippage evidence are independently captured and reconciled. The Tabdeal fee capture only becomes relevant if/when the intended execution venue is explicitly switched to Tabdeal Professional Leverage under a separately reviewed contract.


## Sequence-semantics revalidation from official FAPI docs — 2026-12-17

The official docs HTML was fetched directly from the enrolled VPS: HTTP 200, 426,660 bytes, SHA-256 `c84ff7715cfefe568f1541f2e42dc07b8595f9b3ae6961d1b6680e6873943d8d`. Detailed extraction is recorded in `evidence/TABDEAL_FAPI_DOCS_AND_PUBLIC_REPROBE_20261217.json`.

- FAPI REST `aggDepth` shows a field named `sequence` in its sample response, but the docs do not define its scope, uniqueness, monotonicity, contiguity, gap-detection capability, or cross-request/reconnect comparability. Treat it as **opaque metadata**.
- FAPI WebSocket Stream depth messages document `e`, `E`, `s`, `b`, and `a`; no sequence or update-range field is documented. Do not infer depth gaps from timestamps or other numeric fields.
- FAPI Broadcast documents a `{"trade": {...}}` envelope but does not define inner trade fields, including any `trade.sequence`, nor trade identity, uniqueness, ordering, or replay semantics. No deduplication or gap detection may rely on that inner field without new authoritative evidence.
- The docs say that on a `connection closed ok` message, clients should close and reopen the FAPI WebSocket. This is a reconnect instruction, not a guarantee of sequence continuity across sessions.

This matches HES's conservative sequence registry rule: unknown stays unknown; exact raw-payload replay handling is separate from semantic ID deduplication; new sessions require a new scope. No sequence capability was promoted.


## Public FAPI depth microstructure snapshot — 30 samples

- Endpoint: `GET /r/fapi/v1/depth?symbol=BTC_USDT&limit=100`.
- Capture window: `2026-12-16T21:20:01.916Z` to `2026-12-16T21:21:04.289Z` UTC; 30 successful unauthenticated responses over 62.57 seconds.
- Full best-bid/ask spread: min **0.0457 bps**, median **0.1941 bps**, p95 **1.0049 bps** (nearest-rank empirical quantile), max **1.0952 bps**.
- Static order-book walk for 100/500/1,000 USDT quote notional: every sample was fully covered by the top price level alone. For the 1,000 USDT scenario, modeled cost versus mid had median **0.0970 bps**, p95 **0.5024 bps** (nearest-rank), and max **0.5476 bps** on each side.
- Per-sample timestamps, top-of-book values, response SHA-256, and modeled sweep results are preserved in `evidence/TABDEAL_FAPI_DEPTH_30SAMPLE_20261217.json`.

**Strict limitation:** this is a short point-in-time book snapshot and static book-walk, not realized execution slippage. The modeled values are just the observed crossing to the top quote because the first level covered all tested sizes. It excludes latency, queue position, adverse selection, moving liquidity, dynamic market impact, funding, and commissions. It cannot verify a production slippage model or the current Gate.io Spot Paper proxy. Extend sampling across sessions/volatility regimes and validate against approved Paper fill observations before promoting any cost parameter.


## Owner venue decision + FAPI order/risk contract review — 2026-12-17

The owner selected **Tabdeal FAPI / Professional Leverage** as the intended future execution venue. This is a venue decision only; it does not authorize private API access, credential use, configuration changes, Paper/Live activation, leverage changes, or order placement. Gate.io Public Spot remains the independent market-data source and the current Paper proxy.

A focused re-review of the current official documentation at https://docs.tabdeal.org/ was recorded in `evidence/TABDEAL_FAPI_ORDER_RISK_CONTRACT_REVIEW_20261217.json`. Key findings:

- **FAPI exchangeInfo:** official sample uses `BTCUSDT` and returns symbol/status/assets/precision only. It does not define FAPI tick/step/min/max/notional filters. Do not import filters from the separate Spot API documentation. The observed live public symbol discrepancy (`BTC_USDT` accepted, `BTCUSDT` rejected by public market reads) remains unresolved for private order routes.
- **Order submission:** FAPI explicitly lists only `LIMIT` and `MARKET`; supported `timeInForce` values are `GTC`, `IOC`, and `FOK`. `reduceOnly` is explicitly unsupported. The docs describe `newClientOrderId` as a user-generated unique order ID, but order lookup and cancellation currently support only `orderId`. HES must persist the client-ID-to-exchange-order-ID mapping and reconcile using returned `orderId`.
- **Risk snapshot:** Position Risk examples expose `markPrice`, `liquidationPrice`, `leverage`, `marginType`, and `positionSide`; the sample values are not proof of account settings or mode-switch behavior. Leverage has a signed GET read endpoint and a separate POST mutation; only the GET belongs in any read-only snapshot.
- **Trade/cost evidence:** `userTrades` exposes per-fill `commission`, `commissionAsset`, and `maker`; however `fromId` is explicitly unused and result limit is at most 100. `income` includes Maker/Taker Commission categories but is also capped at 100. Completeness must remain unproven unless a reliable time-window/pagination method is demonstrated. `forceOrders` is capped at 100 and its documented `startTime/endTime` filters are currently unused.
- **Position safety:** the close-position endpoint is documented as closing all open positions for a symbol via a market order. No partial-close or idempotency guarantee is documented. SL/TP uses `positionId` and `workingType` (`MARK_PRICE` or `CONTRACT_PRICE`), but the reviewed docs do not establish readback/persistence across reconnect/restart.
- **Still undocumented:** no FAPI funding-rate/settlement endpoint, leverage-bracket endpoint, or margin/position-mode setting endpoint was identified in the reviewed docs. The `TRADE` security label means API key + signature; it does not prove that a particular key is exchange-side read-only.

**Release consequence:** FAPI execution remains BLOCKED. No order adapter, risk sizing, fee verification, or funding model may infer missing exchange behavior. The next safe work is public-only evidence and contract clarification; the existing one-shot diagnostic does not establish exchange-side key permissions; any repeat private snapshot still requires separate explicit owner authorization and independent confirmation of the API key's read-only permissions. Paper and Live remain OFF.


### Additional WebSocket and safety constraints — 2026-12-17

The same official documentation review also establishes:

- FAPI depth WebSocket topics use underscore-form symbols (e.g. `BTC_USDT`), while the sample payload's `data.s` field uses the compact form (e.g. `BTCUSDT`). Preserve topic and payload symbol fields separately; do not silently normalize them or treat this as proof of private order-route symbol acceptance.
- The documentation says FAPI WebSocket connections may close about hourly and instructs clients to close and reopen. This is not a replay or sequence-continuity guarantee. The saved support response remains the authoritative conservative rule for `trade.sequence`.
- FAPI error code 1209 describes invalid credit/order quantity or price and includes min/max boundaries, but publishes no numerical BTC filter values. Error codes cannot replace tick/step/min/max/notional metadata.
- FAPI error codes 5017/5018 state that only one active stop-loss may exist per position. HES must not assume multiple simultaneous stop-loss layers.
- Generic API error 1213 reports an already-used clientOrderId. This supports enforcing unique client IDs at submission, but does not establish idempotent retry behavior or lookup by client ID.

Evidence details are in `evidence/TABDEAL_FAPI_ORDER_RISK_CONTRACT_REVIEW_20261217.json`.


## One-time private signed-GET diagnostic snapshot — 2026-12-16 UTC

A single owner-approved diagnostic snapshot was executed through the existing signed-GET-only client. It is recorded in `evidence/TABDEAL_FAPI_PRIVATE_READONLY_SNAPSHOT_20261217.json`; source snapshot SHA-256: `9ba4d96c5ced357d1ad708ba7bde4acd38bd7d483aae845ce68d9516bcb1fdd5` (7,550 bytes).

- Account, all-symbol position-risk, balance, and the `BTC_USDT` leverage read returned `OK`; the compact `BTCUSDT` leverage query failed.
- Historical fee observation for `BTC_USDT` is only an observation, not a verified fee tier; the `BTCUSDT` observation was not run because input was unavailable.
- No write endpoint was called, no order was placed, and no raw balance, income, or user-trade payload was persisted. The one-shot service is inactive after completion.
- **Critical limitation:** the exchange-side API-key permission scope was not independently verified. This is diagnostic evidence only; do not repeat or schedule private polling until Tabdeal confirms the key is read-only. It does not resolve private order symbol identity or any order filters/lifecycle gaps.


## Credential-free public contract re-probe + API-key scope review — 2026-12-17

A fresh public-only probe was run from the enrolled VPS at 2026-12-16T22:10:25.159372+00:00 UTC. It used five unauthenticated GET requests and no account credentials. Full sanitized metadata, response byte counts, SHA-256 hashes, and interpretation are preserved in evidence/TABDEAL_FAPI_PUBLIC_CONTRACT_REPROBE_20261217.json.

- exchangeInfo returned HTTP 200 with 131 symbols. BTC remained BTC_USDT, TRADING, BTC/USDT, with pricePrecision=1, quantityPrecision=5, and quotePrecision=3.
- exchangeInfo?symbol=BTC_USDT returned the one BTC record; exchangeInfo?symbol=BTCUSDT returned an empty symbol list.
- depth?symbol=BTC_USDT&limit=5 returned HTTP 200 with order-book keys E, asks, bids, and lastUpdateId.
- depth?symbol=BTCUSDT&limit=5 returned HTTP 400, code 1208, Invalid symbol.
- No filters, tick/step sizes, minimum/maximum quantity, or minimum notional appeared in either exchangeInfo response. The depth response is an order-book snapshot, not an order-filter contract.

### API-key permission scope

The official API documentation links API-key creation to https://tabdeal.org/panel/settings/api and defines authentication classes (TRADE, USER, NONE). The public documentation does not specify exchange-side read-only permission controls or a verifiable permission-scope API. The linked settings page did not expose readable content to an unauthenticated public page inspection. Therefore the exchange-side permission scope remains UNKNOWN / NOT INDEPENDENTLY VERIFIED.

Decision unchanged: do not repeat or schedule private API polling; do not infer read-only scope from successful signed GETs or from the local GET-only client allowlist. No private requests, writes, orders, credential access, or active-release changes were part of this re-probe. Public symbol evidence still does not resolve private order/account symbol identity. FAPI execution remains BLOCKED; Paper and Live remain OFF.
