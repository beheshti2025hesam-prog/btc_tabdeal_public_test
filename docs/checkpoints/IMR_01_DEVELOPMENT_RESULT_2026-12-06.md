# IMR-01 Development Result — 2026-12-06

**Status:** `INSUFFICIENT_DEVELOPMENT_EVENTS` — no Validation authorized or run.

## Dataset

- Gate.io official Spot archive, BTC_USDT, 1h candles.
- Interval: 2026-05-01 00:00 UTC through 2026-08-27 00:00 UTC (exclusive).
- 2,832 closed candles; zero gaps and duplicates.
- Normalized dataset SHA-256: `713649768edfe151bf4e05168618d6ea7e621a9e9f218b82593b07bd954ee997`.
- The interval is non-overlapping with the prior 100-day 15m development dataset.
- Archive does not provide quote volume; engine uses OHLC only and does not claim VWAP.

## Frozen IMR-01 result

- Candidate events: 9
- NO_TRADE events: 2823
- Resolved events: 7 (minimum required: 100)
- Two candidate signals were rejected by next-open geometry; seven outcomes resolved (five targets, two stops).
- At 5 bp: mean net R `-0.03828808`
- At 10 bp: mean net R `-0.08720811`
- At 15 bp: mean net R `-0.13115545`, profit factor `0.54095591`, max drawdown `1.46006843R`
- At 30 bp: mean net R `-0.2399371`

The 71.4286% win rate at 15 bp is based on only seven resolved events and is not evidence of an edge. Mean net R is negative at every tested cost assumption. The sample is far below the pre-registered 100-event floor.

## Journal integrity

- One deterministic journal event for every input candle: 2,832 unique records.
- First write: 2,832 appended, zero duplicates.
- Second identical run: zero appended, 2,832 duplicates; no journal growth.
- Journal SHA-256: `f7d458c98cc0d8512a2c13f5ca6b38fe2bb35fb84fbae343b24cdae70de73599`.

## Decision

IMR-01 does **not** pass its development gate. Do not run Validation, tune the frozen thresholds, widen the sample rules, or promote this engine. Preserve the result as a negative/insufficient research outcome. Any different mean-reversion idea must receive a new hypothesis ID, independent preregistration, and untouched development/holdout protocol.

All authority flags remain false: no Mother selection, Confirmation/Risk approval, Paper/Live activation, execution, or orders.

## Reproducibility fingerprints

- Engine SHA-256: `482bbaec8d8bab3763791c8a7f64cd7eb25f7e9dca853a3adb28cb7debc6adec`
- Journal writer SHA-256: `7acbe7c5bb7b4ac40e297b3611ddbcefe237ff7cc2066ab1729d7133f19ed27c`
- Research runner SHA-256: `5e8f6bb624190532ffe38e15d9b1c7fbcc078bb2b786e99801a97f7917b6ee45`
- Frozen config SHA-256: `7a3c2025011e3c9e2fa92198b0cb52998c959cef60d83a4a5c2b7b2f7e6efe5f`
- Input manifest SHA-256: `2b57a04aac40836c8100457f6d469a541314a40f38e792b9307d1e30ac066dda`
- Full input snapshot SHA-256: `a48c97a43c008f8052ab7238ab43f300c6396568916890f9886eeaf05c08b49f`

## Test verification

- IMR-01 focused tests: 7 passed.
- Full repository regression on the isolated IMR-01 worktree: 1,822 passed, 84 subtests passed.
- No production services were restarted or modified; no deployment, merge, or order activation occurred.
