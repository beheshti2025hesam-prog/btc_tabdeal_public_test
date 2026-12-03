# Tabdeal FAPI — Order Execution Contract V1

**Status:** contract specified; adapter remains unimplemented; read-only / paper-only; live execution disabled.
**Venue priority:** Tabdeal first; Wallex second.
**Analysis-data authority:** Gate.io public Spot BTC_USDT remains unchanged and is not an execution venue.

## 1. Scope and safety boundary

This contract defines the common HES order intent, the Tabdeal FAPI mapping, order lifecycle/reconciliation requirements, and the evidence required before paper readiness. It is not an API client. No POST, DELETE, leverage mutation, transfer, SL/TP mutation, or order submission is implemented by this contract. The existing public preflight, read-only client, idempotency registry, order-state machine, and safety planner are reused; do not create a second Mother, risk gate, journal, or exchange-specific trading brain.

`ExecutionMode.DISABLED` remains the default. `SHADOW` means observe/validate without sending. Paper simulation is local and must not call Tabdeal write endpoints. There is no live mode in this contract. A future live adapter requires a separate owner authorization and a separate acceptance/release decision.

## 2. Canonical HES order intent

Every future venue adapter must consume the same venue-neutral intent fields:

- immutable `request_id` and unique `client_order_id`;
- `venue`, exact `product`, and exact venue symbol (no silent alias conversion);
- `side` (`BUY`/`SELL`) and intended position effect/direction (`OPEN`/`CLOSE`, `LONG`/`SHORT`);
- `order_type`, base `quantity`, optional `price`, and `time_in_force`;
- requested leverage and margin/position mode as evidence-bound values, never defaults;
- risk-gate approval, maximum loss budget, stop/exit plan, and a fresh account/position snapshot identity;
- exchange `order_id` after acceptance, raw response hash, event/receive timestamps, fill IDs, executed quantity, average price, fee amount/asset, and final reconciled order/position state.

All prices, quantities, fees, and PnL use decimal arithmetic. Precision, minimum quantity/notional, and tick/step checks must be derived from verified venue/product/account evidence. Unknown values block the gate; they are never guessed from display precision or another exchange.

## 3. Tabdeal FAPI request mapping (official documentation v0.9.0)

- Create order: `POST /fapi/v1/order` (`TRADE`). The FAPI section documents `LIMIT` and `MARKET` only; `side` is `BUY` or `SELL`; `timeInForce` is `GTC`, `IOC`, or `FOK` (default GTC). HES must send explicit quantity even where the API says a market quantity may be server-calculated.
- `LIMIT` requires `price`; `MARKET` does not use a limit price.
- `newClientOrderId` may be sent, but this is not an idempotency guarantee.
- `reduceOnly` is explicitly unsupported.
- Query order: `GET /fapi/v1/order`; the docs say only `orderId` is supported. `origClientOrderId` is not supported.
- Cancel order: `DELETE /fapi/v1/order`; only `orderId` is supported.
- Open/all orders and user trades are reconciliation sources, but the FAPI endpoints are classified `TRADE`, not `USER`/read-only.
- Close position: `DELETE /fapi/v1/position`; this closes **all open positions for the symbol** using a market order. It is not a partial-close endpoint.
- Position SL/TP: `POST /fapi/v1/positionSlTp`; requires `positionId`; `workingType` can be `MARK_PRICE` or `CONTRACT_PRICE`. Trigger persistence, replacement, restart survival, and execution guarantees remain unverified.

The official docs list private account, position-risk, order, leverage, and history reads under `TRADE` authentication. A client exposing only GET methods is a local code boundary; it does not prove that the API key itself is exchange-side read-only. API-key scope must be verified separately. Never place secrets in source, Git, logs, checkpoints, or chat.

## 4. Order lifecycle and ambiguous submission recovery

The adapter must preserve raw venue states and map them without loss into the shared HES lifecycle. At minimum, the Tabdeal states `NEW`, `PARTIALLY_FILLED`, `FILLED`, `CANCELED`, and `REJECTED` must remain distinguishable. An order is not considered filled merely because it was accepted or acknowledged.

If a create request is proven not transmitted, retry may be considered under the same immutable intent. If a response is accepted and contains `orderId`, query by that ID. If transmission outcome is ambiguous and no `orderId` was received, **never automatically retry**. Reconcile open orders, all orders, user trades, and current positions; if absence cannot be proven as a safe idempotency guarantee, hold for manual review. A negative snapshot is not proof that the original request did not execute.

For close operations, because `reduceOnly` is unsupported and the documented endpoint is whole-symbol flatten, a partial close is prohibited. A close plan may only be produced after fresh position confirmation, verified position mode, exclusive symbol lock, all symbol orders terminal, no concurrent submission, and explicit full-symbol-flatten authorization. The current production/live-execution gate remains disabled, so the plan is not executable.

## 5. Hard blockers before Tabdeal paper/live adapter acceptance

1. Exact authenticated symbol alias and account/product mapping: public `exchangeInfo` has returned `BTC_USDT`, while FAPI examples use `BTCUSDT`; do not normalize without endpoint-specific evidence.
2. Authenticated API-key permission scope. FAPI private GETs are labelled `TRADE`; do not call the key read-only based on a GET-only client.
3. Actual maximum leverage and leverage tiers for the exact BTC_USDT account/product. The docs publish minimum leverage 1 only; the user's 15x–20x request is not a verified capability or default.
4. Exact tick, step, minimum quantity and minimum notional; public precision fields alone are insufficient.
5. Actual account fee tier, funding/financing schedule and ledger representation.
6. Margin mode, position mode, maintenance-margin tiers, mark-price rules and liquidation calculation.
7. LONG/SHORT position semantics and whole-symbol close behavior under multiple positions/races.
8. SL/TP trigger source, replacement semantics, persistence across restart, and failure/gap behavior.
9. Proven fill/order/position reconciliation and ambiguous-create recovery with no blind retry.
10. Risk Gate, capital limits, service recovery, observability and rollback acceptance.

Until these are evidenced, the derivatives contract gate must return blocked, no venue-specific 15x–20x simulation is certified, and the decision remains `NO TRADE` for live execution.

## 6. Reuse and acceptance tests

Reuse:
- `core/execution/contract.py`, `idempotency.py`, and `order_state.py`;
- `core/execution/tabdeal_fapi_preflight.py` and `tabdeal_fapi_readonly.py`;
- `core/execution/tabdeal_safety_plan.py`;
- `core/paper/derivatives_contract_gate_v1.py` and existing Tabdeal book-cost/fee-reconciliation modules.

Required tests: request schema and Decimal precision; exact symbol/product scoping; order state mapping; duplicate identity; ambiguous submission never auto-retries; partial close rejected; whole-symbol close gate requires every precondition; public preflight never signs or writes; private read allowlist rejects write methods; missing contract/cost/risk evidence fails closed; no code path enables live execution.

## 7. Venue sequence

P0 Tabdeal contract, paper adapter and reconciliation acceptance. Only after these gates pass, P1 Wallex adapter on the same universal interface. Shared generic work is implemented once. Do not start a parallel Wallex implementation that delays Tabdeal.


## 8. Stream sequence and event-identity boundary

The public Tabdeal FAPI/Margin `special_margin/broadcast` documentation describes a `{"trade": {...}}` envelope but does not define the inner trade object or the semantics of a field named `trade.sequence`. HES must treat that field as opaque metadata: it is not an event-identity key, ordering guarantee, contiguous counter, gap detector, order ID, or fill ID. Do not infer missing trades from numeric jumps, deduplicate distinct payloads by repeated sequence values, or compare the value across reconnects. Preserve raw payload evidence and receive/event timestamps; exact raw-payload replay may be ignored idempotently only where the adapter explicitly supports that behavior.

Execution order/fill reconciliation must use the documented order identifiers and the endpoint-specific REST responses, not an undocumented broadcast sequence. Gate.io public Spot BTC_USDT remains the authoritative market-analysis feed; Tabdeal broadcast sequence values do not become an alternative analysis-data authority.
