# LSR-01 Wick Sweep Reversal V1 — preregistration

Status: FROZEN BEFORE OUTCOME SCORING. Research only.

## Hypothesis
A wick-only sweep of a recent 15m swing extreme that closes back inside the prior range and reverses candle direction may represent a failed liquidity probe, distinct from a close-breakout/re-entry system.

## Frozen signal
- Instrument: Gate.io BTC_USDT public Spot-derived 15m OHLCV archive only.
- Evaluate only fully closed, contiguous 15m bars.
- Lookback: exactly 20 prior bars, excluding the signal bar.
- LONG: signal low is strictly below the minimum low of the prior 20 bars; signal close is above that prior minimum; signal close is above signal open.
- SHORT: signal high is strictly above the maximum high of the prior 20 bars; signal close is below that prior maximum; signal close is below signal open.
- No additional indicator, volume, news, trend, or confirmation filter.
- Entry: next contiguous 15m bar open.
- ATR: Wilder ATR(14), computed causally through the signal bar.
- Stop: signal-bar extreme plus/minus 0.10 × signal ATR(14).
- Target: fixed 2.0R from actual next-open entry.
- Maximum holding period: 32 bars after entry; time exit at the 32nd bar close.
- One position at a time across both directions; no pyramiding.
- Intrabar collision: STOP_FIRST. Stop gaps fill at adverse bar open; target fills at target price.
- Invalid/non-positive entry risk is rejected. Signals whose next bar is missing/non-contiguous are NO_TRADE.

## Frozen sample and sequencing
- Development: 2021-01-01 through 2023-12-31 UTC.
- Exploratory replication: 2024-01-01 through 2024-12-31 UTC.
- 2025 is sealed and MUST NOT be read or scored unless both prior splits independently satisfy every acceptance gate below.
- Each trade must enter and resolve within its assigned split; no cross-boundary outcome.

## Economics and acceptance
- Primary round-trip cost stress: 32 bps, explicitly unverified and not a Tabdeal fee claim. Net R = gross R minus (0.0032 × entry price / initial stop distance).
- Each split requires at least 100 independent resolved positions, at least 30 LONG and 30 SHORT, positive mean net R, net profit factor > 1, and calendar-month block-bootstrap 95% CI lower bound > 0.
- If either 2021–2023 or 2024 fails, reject and do not read/score 2025. No parameter sweep, no threshold tuning, no alternative exit/cost rescoring.
- A pass only permits a single frozen 2025 final check; promotion still requires independent venue execution/cost verification and broader validation.

## Audit contract
- Record every evaluated bar as SIGNAL, NO_TRADE with explicit reason, or REJECTED with explicit reason in append-only JSONL.
- Bind preregistration SHA-256, evaluator SHA-256, dataset manifest SHA-256, and 15m candle SHA-256 into every ledger row and final results.
- Deterministic bootstrap seed: 20261220. 5,000 month-cluster bootstrap replicates.
- Data provenance limitation: Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history; funding/borrow and actual account costs are not verified.
- OHLC intrabar path ambiguity remains; STOP_FIRST is conservative but not proof of actual fill path.

## Safety boundary
Research only. Do not modify production strategies, Mother, Risk Gate, Journal, execution configuration, paper activation, services, deployment, or live orders. Do not merge to main.
