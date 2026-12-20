# LSP-01 Simple EMA Pullback V1 — preregistration

Status: FROZEN BEFORE OUTCOME SCORING. Research only. This experiment tests whether removing stacked confirmations increases valid opportunity generation without destroying net expectancy.

## Frozen hypothesis and rule
- Instrument/data: Gate.io BTC_USDT public Spot-derived 15m OHLCV archive only.
- Indicators: causal EMA(20), EMA(50), EMA(200), and Wilder ATR(14), computed on 15m bars. No other indicator or external gate.
- LONG: prior close <= prior EMA20; current close > current EMA20; current EMA50 > EMA200; current close > EMA200.
- SHORT: prior close >= prior EMA20; current close < current EMA20; current EMA50 < EMA200; current close < EMA200.
- No ADX/DMI, RSI, MACD, Supertrend, VWAP, MFI, news, market-structure confirmation, volume filter, or higher-timeframe alignment. Mother/Risk are not evaluated or bypassed; this is a standalone research candidate generator only.
- Entry: next contiguous 15m bar open.
- Initial stop: exactly 2.5 × signal-bar Wilder ATR(14) from actual entry; stop fixed for life of trade.
- Target: exactly 2.0R from actual next-open entry.
- Maximum hold: 32 bars after entry; exit at 32nd bar close if no barrier hit.
- One position at a time across both directions; no pyramiding.
- Intrabar collision: STOP_FIRST; adverse gap-through stop fills at bar open; target gap fills at target.
- Invalid/non-positive risk or missing next contiguous bar is NO_TRADE/REJECTED with explicit reason.

## Frozen splits and sequencing
- Development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC.
- 2025 is sealed and MUST NOT be read or scored unless both prior splits independently satisfy every acceptance gate.
- Trades must enter and resolve inside their split; discard end-of-split setups without full 32-bar horizon.

## Costs and acceptance
- Primary round-trip cost stress: 32 bps. Net R = gross R - (0.0032 × entry price / initial stop distance). This is an unverified stress assumption, not measured Tabdeal cost.
- Each split: at least 100 resolved trades, at least 30 LONG and 30 SHORT, positive mean net R, net PF > 1, and calendar-month block-bootstrap 95% CI lower bound > 0.
- If either prior split fails, reject; do not read/score 2025. No parameter sweep, no threshold changes, no alternative exit/cost rescoring.

## Audit contract
- Append one event per evaluated decision bar: SIGNAL with eventual outcome, NO_TRADE with explicit reason, or REJECTED. Record preregistration/evaluator/data hashes in each row and final result.
- Deterministic month-cluster bootstrap seed 20261220, 5,000 replicates.
- Data provenance: Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history. Funding, borrow, exact Tabdeal fee tier and historical execution slippage are not verified.
- OHLC intrabar order ambiguity remains; STOP_FIRST is conservative, not proof of actual fill path.

## Safety boundary
Research only. Do not modify production strategies, Mother, Confirmation, Risk Gate, Journal, execution configuration, paper activation, services, deployment, or live orders. Do not merge to main.
