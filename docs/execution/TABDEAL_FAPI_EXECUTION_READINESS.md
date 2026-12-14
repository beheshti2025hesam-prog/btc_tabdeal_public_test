# Tabdeal FAPI execution readiness — staged integration

**Status:** public read-only preflight implemented and tested; authenticated order adapter deliberately not enabled.

## Existing components reused

- `core/execution/contract.py`: venue-neutral execution port, default `DISABLED`.
- `core/execution/idempotency.py`: logical request identity guard.
- `core/execution/order_state.py`: immutable order lifecycle state machine.
- Existing Tabdeal read-only collector/transport remains observation-only and is not repurposed for orders.
- Gate.io remains the independent canonical market-data source. This FAPI component is an execution-venue preflight only.

## Verified public API contract

Official docs: https://docs.tabdeal.org/ (FAPI sections: exchangeInfo, order, leverage, account, position, close position, position SL/TP).

- Public GETs: `/r/fapi/v1/ping`, `/r/fapi/v1/time`, `/r/fapi/v1/exchangeInfo`.
- Authenticated order endpoint: `POST /fapi/v1/order`; documented types LIMIT/MARKET; `timeInForce` supports GTC/IOC/FOK. `reduceOnly` is explicitly unsupported. HES sends explicit quantity even where the API permits server-side quantity calculation for MARKET.
- Authenticated order lookup/cancel requires exchange `orderId`; FAPI docs explicitly say `origClientOrderId` is not supported. `newClientOrderId` is accepted on create but the sample response has an empty `clientOrderId`; it is not a proven idempotency/recovery key. Ambiguous create outcomes must never be blindly retried.
- `reduceOnly` is explicitly documented as not supported. `DELETE /fapi/v1/position` closes all open positions for the symbol via market order; it is not a partial-close endpoint. A full-symbol close plan requires fresh position state, verified position mode, exclusive symbol lock, terminal open orders, no concurrent submission, and explicit full-flatten authorization.
- Leverage GET/POST endpoints exist. The public page documents minimum leverage 1, not the maximum for BTC_USDT or account tier. Therefore target 20x is not yet verified.
- Public `exchangeInfo` sample gives symbol/status/baseAsset/quoteAsset/pricePrecision/quantityPrecision only; it does not provide max leverage, step size, min quantity, min notional, margin mode, or position mode. Precision alone is not a complete order filter contract.
- Position SL/TP endpoint exists (`POST /fapi/v1/positionSlTp`); its lifecycle and behavior still require authenticated non-live verification.

## Live public preflight (VPS)

On 2026-11-02 the VPS successfully called all three public endpoints. `ping` returned HTTP 200 `{}`; `time` returned HTTP 200; unfiltered `exchangeInfo` returned 75 symbols. The exact active instrument is `BTC_USDT` (underscore), status `TRADING`, base BTC, quote USDT, price precision 1, quantity precision 5. Querying `exchangeInfo?symbol=BTCUSDT` returned an empty symbol list; do not use the compact alias. No authenticated endpoint or order endpoint was called.

`core/execution/tabdeal_fapi_preflight.py` now provides the same read-only check, including response hashes, clock offset, exact symbol matching, precision validation, and explicit `execution_ready=false` / `max_leverage_verified=false` outputs. It does not load credentials or expose any write operation.

## Hard gates before a concrete order adapter

1. Independently verify 20x is accepted for BTC_USDT and determine margin mode / position mode from the authenticated account and leverage endpoints; no order write during preflight.
2. Establish exact quantity/price tick, minimum quantity, minimum notional and contract constraints; current exchangeInfo precision fields alone are insufficient.
3. Prove LONG/SHORT semantics and one-way/hedge position behavior using an exchange-approved sandbox or controlled test account.
4. Design safe close semantics around the documented whole-symbol close endpoint; account for partial fills, multiple positions and concurrent order races.
5. Prove timeout recovery and duplicate prevention. Because FAPI lookup requires exchange `orderId`, a timeout after request transmission is ambiguous; reconcile open/all orders, user trades and position state before any retry. Never blindly resend.
6. Verify SL/TP endpoint attachment, trigger source, replacement semantics, and survival across service/network restart.
7. Store API credentials in root-readable secret storage only; trade permission only; withdrawal and transfer permissions disabled. Never write keys into repository, logs, checkpoints, or chat.
8. Require explicit separate owner authorization before any live order submission. Runtime remains `live_execution_enabled=false`.

## Formal order contract

See `TABDEAL_FAPI_ORDER_EXECUTION_CONTRACT_V1.md` for the canonical venue-neutral order intent, exact FAPI mapping, lifecycle/reconciliation rules, unknowns, and acceptance gates.

## Scope

This module is intentionally a public, read-only readiness probe. It is not a trading adapter and cannot submit/cancel orders, set leverage, transfer funds, or close positions.


## Authenticated read-only evidence snapshot — 2026-12-03 07:38 UTC

The existing `hes-tabdeal-private-readonly-snapshot.service` was run once using its encrypted systemd credentials. The client exposes signed GET methods only. The previous snapshot was preserved before replacement.

- Account, all-symbol position-risk and balance read endpoints returned `OK`. The snapshot persists only response hashes and a non-amount balance summary; raw balances, trades and income rows are not persisted.
- The leverage endpoint accepted `BTC_USDT` and rejected `BTCUSDT`. This is endpoint-specific evidence; automatic symbol rewriting remains disabled. The snapshot stores only the response hash, so the actual leverage value and tier remain **unverified**.
- `userTrades` accepted `BTC_USDT` (6 rows in the latest capped response) and failed for `BTCUSDT`. Income accepted `BTC_USDT` (9 rows) and `BTCUSDT` (0 rows). `forceOrders` accepted both aliases (0 rows). Do not generalize one endpoint's alias behavior to another.
- The `BTC_USDT` fee observation is `HISTORICAL_OBSERVATION_ONLY`, based on an end-time-only capped query with no lower-bound completeness guarantee. `fromId` pagination is documented as unused. Future fee tier and fee schedule remain unverified.
- The account/position-risk read success does not expose or prove API-key permission scopes. Tabdeal's `TRADE` authentication label is not a read-only permission scope; a GET-only local client is not proof that the key cannot write.
- `execution_enabled=false`, `orders_placed=false`, `write_endpoints_called=false`; no order, cancel, leverage mutation, transfer, SL/TP mutation or position close was attempted.

The current snapshot narrows the exact private alias and confirms private GET reachability, but it does not clear the remaining gates: API-key scope, actual leverage tiers/value, tick/step/minimums, margin/position mode, maintenance/liquidation model, SL/TP lifecycle, and complete order/fill/position reconciliation.
