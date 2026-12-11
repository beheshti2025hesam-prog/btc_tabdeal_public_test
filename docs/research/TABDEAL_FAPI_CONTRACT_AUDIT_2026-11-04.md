# Tabdeal FAPI contract audit — 2026-11-04

## Scope and safety
Reviewed `https://docs.tabdeal.org/`, the official `Tabdeal-Exchange/tabdeal-python` SDK source, and performed unauthenticated public GET probes from the sole HES VPS. No API key/secret was used. No private endpoint, POST, DELETE, order, leverage change, transfer, service restart, or live configuration change was performed.

## Official documentation facts
- FAPI base: `https://api1.tabdeal.org`; read URLs use `/r/fapi/`; write URLs use `/fapi/`.
- Public endpoints: `GET /r/fapi/v1/ping`, `/time`, `/exchangeInfo`, `/depth`, `/aggDepth`.
- Private FAPI methods are all tagged `[TRADE]` in the docs: positionRisk, leverage GET/POST, account, balance, userTrades, income, forceOrders, position history, close position, position SL/TP.
- Auth: `X-MBX-APIKEY`, timestamp, HMAC-SHA256 signature. Docs do not document a distinct read-only private permission.
- Leverage POST only documents minimum 1; maximum is not published.
- `positionRisk` exposes positionAmt, entryPrice, markPrice, unrealized PnL, liquidationPrice, leverage, marginType, positionSide. No liquidation formula or maintenance-margin tier table is published in the FAPI doc.
- Order types only LIMIT and MARKET. `reduceOnly` is explicitly unsupported. `close_position` DELETE closes all open position(s) for a symbol using market order.
- Position SL/TP endpoint accepts positionId, optional symbol, slPrice and/or tpPrice, workingType MARK_PRICE or CONTRACT_PRICE. Docs do not guarantee trigger execution, persistence, atomic attachment, or behavior during disconnect/restart.
- `income` documents Transfer, TakerCommission, MakerCommission, TradePNL, AdlPNL, Liquidation, InsuranceFund. No funding fee type or public funding-rate endpoint is documented in the reviewed FAPI section.
- Public FAPI `exchangeInfo` sample exposes pricePrecision and quantityPrecision, but no tickSize/stepSize/minQty/notional filters. Docs do not list a FAPI klines/candlesticks endpoint; HES should continue to use Gate.io as authoritative candles/indicators source.
- FAPI WebSocket depth topic requires underscore symbol `special_margin@BTC_USDT@depth@PERIOD`; periods 100ms/200ms/1000ms/5000ms; more than 50 markets per socket may cause disconnect. Stream response data is JSON encoded inside `data` string. Broadcast requires sending raw text `BTC_USDT`, not a JSON SUBSCRIBE envelope. `connection closed ok` is expected around hourly and requires reconnect.
- Documented FAPI errors include 1207 Futures inactive (also ambiguous for time-range error in some endpoints), 1208 invalid symbol/asset, 1209 margin/quantity/price/minimum/maximum issue, 1203 missing/invalid parameter, 1204 order not found, 1300 server error. ForceOrders startTime/endTime currently unused. UserTrades fromId currently unused. AllOrders orderId currently unused. Order lookup/cancel only support orderId, not origClientOrderId.

## Official SDK source review
- Official public repo: `https://github.com/Tabdeal-Exchange/tabdeal-python`.
- `tabdeal/future.py` confirms `Future` routes public reads to `/r/fapi/` and private methods to `/fapi/` write base with GET read prefix; all private FAPI methods use `SecurityTypes.TRADE`.
- `tabdeal/client.py` implements HMAC-SHA256 and attaches `X-MBX-APIKEY` for TRADE. This independently confirms that SDK does not expose a distinct read-only permission type for FAPI private reads.
- `tabdeal/websocket_client.py` confirms `FutureWebsocketClient` defaults to Stream and `FutureBroadcastWebsocketClient` to Broadcast. The generic subscribe helper sends JSON payload, while docs explicitly require raw text for Broadcast; custom raw WebSocket handling is needed for Broadcast.
- PyPI package `tabdeal-python` version 0.4.7 published 2025-12-08; SDK is useful as reference but endpoint behavior must be verified against current server.

## Direct VPS public GET evidence (2026-11-04)
Host: existing sole VPS, repo `/opt/hes-trade-agent`; requests to `api1.tabdeal.org`; no credentials.
- `/r/fapi/v1/ping` -> HTTP 200, `{}`.
- `/r/fapi/v1/time` -> HTTP 200, serverTime `1793800266162`.
- `/r/fapi/v1/exchangeInfo` -> HTTP 200; BTC market returned as `BTC_USDT`, status `TRADING`, base BTC, quote USDT, pricePrecision 1, quantityPrecision 5, no `filters` field in returned market object.
- `/r/fapi/v1/exchangeInfo?symbol=BTCUSDT` -> HTTP 200 with empty symbols list.
- `/r/fapi/v1/exchangeInfo?symbol=BTC_USDT` -> HTTP 200 with BTC_USDT.
- `/r/fapi/v1/depth?symbol=BTCUSDT&limit=5` -> HTTP 400, code 1208 `Invalid symbol`.
- `/r/fapi/v1/depth?symbol=BTC_USDT&limit=5` -> HTTP 200, valid bids/asks and lastUpdateId.

## Important reconciliation
The public REST FAPI symbol is now confirmed as `BTC_USDT`, matching the underscore style in Stream/Broadcast topics. The official FAPI docs and SDK examples use `BTCUSDT` for authenticated private methods. Since public `exchangeInfo` and `depth` reject `BTCUSDT`, do not infer the private alias from examples; the authenticated symbol remains unresolved until a securely authorized GET-only test can be performed.

## Blockers / implementation implications
1. No documented read-only FAPI key scope; all private reads are marked TRADE. Do not create/install a general TRADE key for this purpose.
2. Need authenticated read-only capability or a safe dedicated test account/key with order/transfer/withdrawal permissions explicitly disabled.
3. Need official/live leverage ceiling and per-symbol leverage brackets / maintenance tiers.
4. Need liquidation formula, mark price source, and margin mode semantics.
5. Need fee tier and funding schedule/rates; Income endpoint as documented does not include funding type.
6. Need lot/tick/min-notional filters beyond decimal precision.
7. Need verified SL/TP trigger and persistence behavior, and safe position close semantics. No reduceOnly and whole-symbol close means no live multi-leg/partial exit assumptions.
8. Resolve private symbol alias and verify actual account eligibility; error 1207 can mean Futures inactive.

## HES decisions
- Keep Gate.io public Spot BTC_USDT as the sole authoritative market data source for candles/charts/indicators; do not rebuild market data.
- Keep Tabdeal as a separate prospective execution venue only.
- Keep execution disabled and leveraged simulation blocked until required contract/account evidence is complete.
- Keep all API probes read-only and public until credential permission model is proven.
