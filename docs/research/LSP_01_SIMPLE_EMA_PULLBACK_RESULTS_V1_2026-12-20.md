# LSP-01 Simple EMA Pullback V1 — Results

**Decision: REJECT. Research only. 2025 was not opened or scored.**

## Why this experiment

The existing Indicator Strategy family uses stacked conjunctions: Trend Confirmation requires 5 reason gates across 15m/1h/4h plus EMA20/50/200, ADX/DMI, RSI, MACD and Supertrend; Momentum Breakout requires HTF alignment, Donchian break, ADX and momentum. LSP-01 deliberately removes those extra confirmations to test the user's concern that the strategy is too complex or restrictive.

## Frozen simplified rule

- 15m EMA20 reclaim after prior close on the opposite side.
- EMA50/EMA200 trend alignment and close on the correct side of EMA200.
- Wilder ATR14 stop at 2.5 × ATR; fixed 2R target; 32-bar maximum hold.
- Next contiguous 15m open entry; one position at a time; STOP_FIRST.
- No ADX/DMI, RSI, MACD, Supertrend, VWAP, MFI, news, volume, market-structure confirmation, or higher-timeframe alignment.

## Results at 32 bps round-trip stress

| Split | Resolved | Mean gross R | Mean net R | Net PF | Net 95% month-block CI |
|---|---:|---:|---:|---:|---:|
| 2021–2023 development | 2,718 | +0.009 | -0.454 | 0.443 | [-0.554, -0.366] |
| 2024 exploratory | 932 | +0.052 | -0.420 | 0.459 | [-0.514, -0.325] |

Both directions have ample samples. Neither split meets positive net expectancy, PF > 1, or positive confidence-bound acceptance. The frozen hypothesis is rejected; no 2025 check is allowed.

## What this tells us

- Simplification did what it was supposed to do on opportunity generation: it produced 3,650 resolved candidates across the two splits (2,718 + 932), with both directions represented.
- It did **not** create a gross edge: mean gross R was only +0.009 in development and +0.052 in 2024.
- The median stop distance was 91.7 bps / 76.8 bps. At the unverified 32 bps round-trip stress, average cost drag was 0.462R / 0.472R.
- Net expectancy stayed materially negative, with confidence intervals fully below zero.

**Conclusion:** the current bottleneck is not only excessive confirmation gates. Relaxing the gates increases candidate count but does not solve weak entry expectancy. Do not remove Mother, Confirmation, News, or Risk gates in production. Do not rescue this hypothesis with threshold tuning or alternate cost rescoring.

## Audit

- Preregistration SHA-256: `a9d59196ed1ff458ed329f76e7bf0f7a1aa2b716819073824b2a44685d72925d`.
- Evaluator SHA-256: `2d8f77b42f68d9d523942c18f25b23c6c3f14a516e1a8a4abdb7b1526126ba87`.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 2021–2024 candle-prefix SHA-256: `84718b745bd4d371142f70ab971dcdbc294d2e387867ef86cbd56f930476f46e`.
- 140,256 bars read (2021–2024 only); 2025 candle records were not read.
- Append-only per-bar ledger: 140,056 rows; SHA-256 `1250e0c558d730102f59f27d9ab82e0c0709a76499a7b91c76f7ba4f9b587cae`; retained on research VPS at `/opt/hes-trade-agent/data/research/lsp01_simple_ema_pullback_v1/results.events.jsonl`.
- 3,650 SIGNAL outcomes; 136,406 NO_TRADE rows, including bars while a position was already open.
- 32 bps is an unverified stress assumption, not measured Tabdeal cost. Actual Tabdeal fee tier and historical slippage remain unverified; Gate.io Spot is only the analysis price proxy.
- OHLC intrabar order ambiguity remains; STOP_FIRST is conservative.

## Safety

No production strategy, Mother, Confirmation, Risk Gate, Journal, execution configuration, paper activation, service, deployment, merge to main, or live orders changed.
