# Gate.io 14-Symbol 4h Forward Capture — Design and Safety Contract

Status: implementation proposal; not deployed or enabled.

## Scope

Extend the existing Gate.io public Spot collector as one process and one WebSocket
connection. The default configuration remains BTC-only. Multi-symbol operation
requires an explicit HES_GLOBAL_CANDLES_SYMBOLS setting and is restricted to
4h. The configured list must include the existing BTC_USDT feed plus the
pre-registered 14 non-BTC symbols. The explicit activation value is:

BTC_USDT,ETH_USDT,BNB_USDT,XRP_USDT,ADA_USDT,DOGE_USDT,SOL_USDT,DOT_USDT,LTC_USDT,TRX_USDT,ETC_USDT,BCH_USDT,LINK_USDT,AVAX_USDT,ATOM_USDT

## Data isolation

BTC continues to use the exact legacy output path configured by
HES_GLOBAL_CANDLES_OUTPUT. Each additional symbol gets its own JSONL file
(global_market_candles_4h_SYMBOL_v1.jsonl). Records retain the existing
hes_global_candle_v1 schema and explicitly identify their source symbol.
The existing bounded-tail, lock, idempotency, gap, duplicate, conflict and
sealed-segment protections are reused per file.

The existing reader gains an explicit symbol argument for research reads.
Its default remains BTC; load_market_input() and the production strategy
runtime remain BTC-only and are not changed by this work.

## Collection and date boundary

Each symbol is fetched through the existing GateioSpotKlineSource adapter.
The 4h bootstrap is limited to the newest 500 closed candles per symbol; it is
not a historical backfill and does not touch the sealed 2025 dataset. WebSocket
messages are wake-up notifications only; persisted values continue to come
from REST. Only exact symbol-qualified WebSocket candle names are accepted in
multi-symbol mode.

## Live public-source preflight (2026-12-24)

- REST: all 14 non-BTC pairs returned 499 closed 4h candles each, with zero
  reported gaps. The inspected window was 2026-10-02T04:00:00Z through
  2026-12-24T04:00:00Z. These rows were held in memory only; no candle file
  was created or modified.
- WebSocket: one public connection accepted all 15 subscriptions (BTC plus
  the 14 transfer symbols), with 15/15 successful acknowledgements.
- The existing Gate.io API documentation permits multiple candlestick
  subscriptions on one connection and lists 4h as a supported interval.
- The proposed multi-symbol steady-state schedule is 15 REST requests per
  20 seconds (0.75 requests/second total). Gate.io currently documents a
  900 requests/second limit for Spot public endpoints. See Gate.io API v4 docs.

## Activation contract

No systemd unit, active release, running collector, production reader default,
strategy, Mother, Confirmation, Risk Gate, Paper or Live path is changed here.
Deployment must be a separate reviewed action. The service must be explicitly
configured with BTC plus all 14 symbols; absent that setting, it remains BTC-only.

## Validation completed and remaining

- PASS: all 14 pairs returned recent 4h REST candles with zero reported gaps.
- PASS: one WebSocket connection received 15/15 successful subscription acknowledgements.
- PASS: focused collector/reader/native tests (65 passed).
- PASS: full repository regression (2,055 passed; 113 subtests passed).
- Remaining before activation: independent code review, deployment/rollback plan,
  bounded disk-growth and retention review, and a supervised forward soak with
  per-symbol freshness/gap health reporting.
- The 2025 dataset was not accessed; no historical research artifacts were
  rewritten, and no candle data was persisted during preflight.
