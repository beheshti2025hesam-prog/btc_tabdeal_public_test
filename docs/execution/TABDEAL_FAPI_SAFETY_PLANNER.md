# Tabdeal FAPI safety planner — no-write contract

Status: deterministic, execution-free safety planning only. No HTTP client, credentials, signing, POST, DELETE, cancel, leverage mutation, or order submit is implemented.

## Why this layer exists

The existing venue-neutral order state machine does not represent two Tabdeal-specific hazards established in the official FAPI documentation:

1. An order-create timeout can be ambiguous. The documented lookup/cancel path requires exchange orderId; client-order-id recovery is not proven. Therefore an ambiguous create must never be blindly retried. The planner requires account reconciliation and ends in manual hold even if a snapshot appears to show no matching order/trade; absence is not a proven idempotency guarantee.
2. The documented position-close endpoint closes the whole symbol via market order, while reduceOnly is documented as unsupported. It cannot implement a partial close. A plan is produced only if live execution is enabled, position mode and fresh position state are verified, an exclusive symbol lock is held, all symbol orders are terminal, concurrent submissions are excluded, full-symbol flatten is explicitly authorized, and a position is confirmed.

## Contract

- plan_submission_recovery returns a recovery instruction, not an action.
- plan_full_symbol_close returns a plan for DELETE /fapi/v1/position, not a network request.
- All missing, unknown, or false safety facts fail closed.
- Current production configuration remains live_execution_enabled=false.
- This module does not prove endpoint behavior; it encodes documented hazards into local safety gates.

## Tests

Tests cover each close gate, ambiguous create recovery, explicit rejection, exchange order-id lookup, and prohibition on automatic retry after a negative reconciliation snapshot.


## Authenticated read-only client preparation (2026-11-02)

- Official FAPI docs explicitly define HMAC-SHA256 over query string plus timestamp, with X-MBX-APIKEY header (security/authentication section).
- Official GET-only inspection endpoints used by the client: /r/fapi/v1/leverage, /r/fapi/v3/account, /r/fapi/v3/positionRisk, /r/fapi/v1/openOrders, /r/fapi/v1/allOrders, /r/fapi/v1/userTrades, and /r/fapi/v1/position.
- Added core/execution/tabdeal_fapi_readonly.py. It has a strict endpoint and query-parameter allowlist; it constructs GET requests only, performs no retries, exposes no POST/DELETE method, and loads credentials only from a private systemd credential directory.
- No credentials have been provisioned or read; no authenticated request has been sent. The client is tested with mocked transport only.
- Symbol mapping remains unresolved: public exchangeInfo identifies the market with BTC_USDT, while authenticated FAPI documentation examples use BTCUSDT. The client does not rewrite symbols; authenticated calls must remain blocked until exact symbol mapping is proven.
- Documentation samples expose positionSide and marginType inside position-risk/account responses, but no separate position-mode GET endpoint has yet been established. Do not infer global account mode solely from an example response.
