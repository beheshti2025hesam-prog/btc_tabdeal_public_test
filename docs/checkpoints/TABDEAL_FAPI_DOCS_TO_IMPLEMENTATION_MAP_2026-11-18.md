# Tabdeal FAPI — Official Docs to HES Implementation Map

Captured 2026-11-18 from https://docs.tabdeal.org/ (Tabdeal API Documentation, displayed version 0.9.0, latest changelog 0.9.0 / Ordibehesht 1405).
Local HTML snapshot: /tmp/tabdeal-docs-current.html (426,660 bytes). SHA-256: c84ff7715cfefe568f1541f2e42dc07b8595f9b3ae6961d1b6680e6873943d8d.
Disposition: research / paper only. No exchange write request, credential change, order, transfer, leverage change, or deployment performed.

## 1. Critical security classification correction

The docs define:
- NONE: no key/signature.
- USER: API key.
- TRADE: API key plus HMAC-SHA256 signature and timestamp.

Crucially, the following private FAPI read endpoints are explicitly labelled [TRADE], despite using HTTP GET:
- GET /r/fapi/v1/leverage
- GET /r/fapi/v3/account
- GET /r/fapi/v3/balance
- GET /r/fapi/v3/positionRisk
- GET /r/fapi/v1/openOrders
- GET /r/fapi/v1/allOrders
- GET /r/fapi/v1/userTrades
- GET /r/fapi/v1/income
- GET /r/fapi/v1/forceOrders
- GET /r/fapi/v1/position
- GET /r/fapi/v1/transfer (history)

Therefore “GET-only client” is only a local method/HTTP boundary. It does NOT prove the exchange API key is Read-only or lacks trading permissions. The signed endpoints are classified TRADE by Tabdeal docs. Do not claim true exchange-side read-only permission until verified in the account's API-key management UI or confirmed in writing by Tabdeal. Do not infer scope from account.canTrade/canWithdraw sample fields.

Write-capable endpoints explicitly include:
- POST /fapi/v1/order (new order)
- DELETE /fapi/v1/order (cancel)
- POST /fapi/v1/leverage (change leverage)
- POST /fapi/v1/transfer (wallet transfer)
- POST /fapi/v1/positionSlTp (set/update SL/TP)
- DELETE /fapi/v1/position (close all positions for the symbol by market order)

The current HES adapter at core/execution/tabdeal_fapi_readonly.py only exposes signed GET and rejects unlisted endpoints; it contains no write method. This is a useful client-side safety boundary, not proof of API-key permission scope. Maintain strict no-write design.

## 2. Public market endpoints and exact contract metadata exposed

- GET /r/fapi/v1/exchangeInfo [NONE]: symbol(s) optional; all active leveraged markets when omitted. Docs example uses symbol BTCUSDT and returns symbol, status, baseAsset, quoteAsset, pricePrecision, quantityPrecision, quotePrecision.
- GET /r/fapi/v1/depth [NONE]: symbol required; limit default 100, range 5..100; returns lastUpdateId, E, bids, asks.
- GET /r/fapi/v1/aggDepth [NONE]: symbol and aggregationPrecision required; aggregationPrecision > 0; optional limitRows; returns asks/bids, sequence and market_info.
- Docs show no explicit tickSize, stepSize, minQty, minNotional, leverage tiers or maintenance margin fields in the exchangeInfo example.

Prior live HES preflight observed 96 symbols and BTC_USDT active, with pricePrecision=1, quantityPrecision=5, quotePrecision=3. This differs from docs' BTCUSDT example (2/6/2); never hardcode the docs sample or silently normalize aliases. Exact REST endpoint symbol behavior must be captured per endpoint. Prior private GET leverage accepted BTC_USDT and rejected BTCUSDT (API code 1208), while docs examples use BTCUSDT. This remains an endpoint-specific observed/documented mismatch.

## 3. Private account and historical data endpoints documented

- GET /r/fapi/v3/account [TRADE]: account assets and positions. Example fields: canTrade, canDeposit, canWithdraw; assets walletBalance, unrealizedProfit, marginBalance, availableBalance, crossWalletBalance, crossUnPnl; positions symbol, positionAmt, entryPrice, markPrice, unrealizedProfit, liquidationPrice, leverage, marginType, positionSide.
- GET /r/fapi/v3/balance [TRADE]: per-asset walletBalance, availableBalance, crossWalletBalance, crossUnPnl.
- GET /r/fapi/v3/positionRisk [TRADE]: open positions; symbol optional; fields include amount, entry/mark/liquidation price, leverage, marginType, positionSide.
- GET /r/fapi/v1/leverage [TRADE]: current leverage for symbol. POST same path changes leverage. Docs state minimum 1 only; no maximum is published.
- GET /r/fapi/v1/userTrades [TRADE]: symbol required; time filters; limit default 50, min 1, max 100; fromId is currently not used. Example includes id, orderId, price, qty, quoteQty, commission, commissionAsset, time, buyer, maker.
- GET /r/fapi/v1/income [TRADE]: history of balance changes; incomeType values Transfer, TakerCommission, MakerCommission, TradePNL, AdlPNL, Liquidation, InsuranceFund; limit default 100, min 1, max 100.
- GET /r/fapi/v1/forceOrders [TRADE]: forced/liquidation orders; max 100; startTime/endTime currently not used.
- GET /r/fapi/v1/position [TRADE]: position history; inspect full parameter contract before adding to adapter.
- GET /r/fapi/v1/transfer [TRADE]: transfer history; type filter; limit default 50, range 1..100; revoked currently not used.

Historical commissions and realized income can calibrate actual past fees/PNL; they do not establish prospective fee tier or future funding rate.

## 4. Stops, order semantics and no-reduceOnly constraint

- POST /fapi/v1/positionSlTp [TRADE]: positionId required; optional symbol; at least one of slPrice or tpPrice; workingType is MARK_PRICE or CONTRACT_PRICE.
- Docs describe setting/updating SL/TP for a specific position. This is a write endpoint and MUST NOT be called by the read-only audit or Paper simulator.
- FAPI order creation docs: POST /fapi/v1/order [TRADE]; only LIMIT and MARKET supported; LIMIT requires price and quantity; MARKET quantity may be computed by server if omitted; reduceOnly is documented as “currently not supported” (default false).
- Order response examples contain stopPrice, workingType, priceProtect and closePosition fields, but those examples do not prove every trigger/close behavior. Position SL/TP is the documented protective route, subject to further venue clarification and failure-mode testing.
- Do not assume reduceOnly, attached stop, atomic bracket, or guaranteed stop execution. Paper simulator must model adverse gaps and stop failure separately.

## 5. WebSocket details confirmed in docs

- Stream: wss://api1.tabdeal.org/special_margin/stream/; JSON SUBSCRIBE; depth topic format special_margin@BTC_USDT@depth@100ms|200ms|1000ms|5000ms.
- Docs recommend separate sockets for >50 markets; a single socket above 50 may disconnect.
- Broadcast: wss://api1.tabdeal.org/special_margin/broadcast/; plain-text market symbol; recent trades and real-time trade/order updates.
- Docs say “connection closed ok” means close and reopen, typically about once per hour.
- Do not infer undocumented replay/gap recovery or treat a sample sequence as a guaranteed trade ID. Retain the project's existing sequence semantics policy: trade.sequence is not a documented trade ID or gap-detection counter; do not deduplicate or infer missed trades from it; persist full payloads and reconcile approximately with REST after reconnect.

## 6. HES implementation comparison

Existing core/execution/tabdeal_fapi_readonly.py allowlist currently covers:
- leverage, account, positionRisk, openOrders, allOrders, userTrades, position.
- It does not yet expose balance, income, forceOrders, or transfer history.
- The client allows only GET and an exact endpoint/parameter allowlist; no POST/DELETE method.
- The current private account snapshot service previously succeeded and showed no open positions. The private GET endpoint permission classification is TRADE in Tabdeal docs, so credential scope remains unverified and is a hard security gate.

Existing core/paper/futures_simulator_v1.py already requires evidence for max_leverage, maintenance_margin_tiers, liquidation_formula, mark_price_rules, funding_schedule_and_history, fee_schedule, quantity_step_and_minimum, price_tick, position_mode, margin_mode, stop_trigger_semantics. It fails closed when missing.
Existing scripts/tabdeal_paper_entry_gate_v1.py requires hashes for those same evidence categories.
Existing simulator config includes funding stress rate/interval/source and mark-price verification flags; this does not make the values venue-verified.

## 7. Explicit implementation backlog (no changes made in dirty root checkout)

P0 Security:
1. User must verify API-key permissions in Tabdeal UI. Since private GETs are classified [TRADE], do not describe current key as exchange-side read-only until proven. If true read-only scope cannot be selected for those endpoints, stop using private key for this purpose or obtain written venue confirmation; keep HES client GET-only.
2. Add an explicit credential-permission evidence field and keep it UNKNOWN until user/venue evidence exists.

P1 Read adapter parity:
3. Add strictly allowlisted GET methods for balance, income, forceOrders and transfer history only after reviewing exact documented parameters and tests.
4. Add safe response schema validation and provenance hashes; never log secrets/signatures/full sensitive account payloads.
5. Keep exchangeInfo/depth/aggDepth public unauthenticated data in a separate public adapter; don't route through signed private client.

P1 Paper model:
6. Extend Paper data model with mark-price source, position-specific SL/TP semantics, workingType, and explicit “stop order not atomic/guaranteed” assumptions.
7. Calibrate historical fees from userTrades/income only when verified account history is available; do not infer a forward fee schedule from sample output.
8. Funding schedule/rate, maintenance tiers, liquidation formula, max leverage, tick/step/minimums remain unknown until official venue evidence. Keep real-contract-specific Paper Futures and final Risk Gate approval blocked.
9. Add tests for endpoint allowlist boundaries, private [TRADE] classification metadata, no write calls, SL/TP trigger basis, stop gaps/failures, and incomplete evidence fail-closed.

## 8. Safety and repository state

No write endpoint was called. No order, cancel, leverage change, transfer, SL/TP mutation, close position, deployment or service restart occurred.
The sole VPS checkout /opt/hes-trade-agent is heavily dirty; do not reset/clean/checkout/stage/commit/push or edit live source until an isolated clean worktree and explicit change review are prepared.
Current final disposition: HOLD / NO_TRADE_ONLY for live execution; Paper Futures only as synthetic/research simulation with documented evidence gates. Risk Gate final approval NOT GRANTED.


## 9. Order execution contract correction — 2026-12-02

Rechecked against the official FAPI sections in the current Tabdeal documentation (displayed API version 0.9.0): order creation is `POST /fapi/v1/order`; lookup is `GET /fapi/v1/order` by `orderId` only; cancel is `DELETE /fapi/v1/order` by `orderId` only; whole-symbol position close is `DELETE /fapi/v1/position`. `origClientOrderId` is explicitly unsupported for FAPI lookup/cancel, `reduceOnly` is unsupported, and create supports LIMIT/MARKET with GTC/IOC/FOK. `newClientOrderId` does not prove idempotent recovery. Any ambiguous create remains no-auto-retry and requires reconciliation/manual hold.

This official endpoint/method confirmation supersedes any inconsistent older local note that describes FAPI position close as POST. No write request was sent. See `docs/execution/TABDEAL_FAPI_ORDER_EXECUTION_CONTRACT_V1.md`.
