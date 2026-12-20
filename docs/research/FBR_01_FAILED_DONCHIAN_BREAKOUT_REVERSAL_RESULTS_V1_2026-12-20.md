# FBR-01 Results — Failed Donchian Breakout Reversal V1
**Decision: REJECT as a profitable strategy. Research only; no promotion.**

## Protocol and integrity
- Rule and machine-readable preregistration were committed before scoring.
- 2,380 frozen Momentum Breakout source candidates were examined from the verified Gate.io BTC_USDT 15m archive.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 15m candle SHA-256 verified: `f19f98f929791a3c4e3bb975a7388099aa57f0c436a254d580ffb3976f7c30b0`.
- 2021–2023 = development; 2024 = exploratory replication; 2025 = one hypothesis-specific final check after the code and tests were frozen. The underlying data source has been used by other research, so 2025 is not globally pristine.
- 2025 was not retuned or rescored after this run.

## Event funnel
| Stage / reason | Count |
|---|---:|
| Source Momentum Breakout candidates | 2,380 |
| No re-entry inside Donchian20 within 8 bars | 806 |
| Re-entry but no opposite structure confirmation within 4 more bars | 475 |
| Invalid stop/target geometry | 131 |
| Constructed FBR candidates | 968 |
| Independent resolved — 2021–2023 | 373 |
| Independent resolved — 2024 | 171 |
| Independent resolved — 2025 | 183 |
| Overlap excluded — 2021–2023 / 2024 / 2025 | 109 / 59 / 73 |

Each split exceeded the minimum sample count and had both directions represented.

## Primary results — 32 bps round-trip stress
| Split | N | LONG / SHORT | Net win | Mean gross R | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---:|---:|---|
| 2021–2023 | 373 | 217 / 156 | 41.6% | -0.037 | -0.413 | 0.365 | [-0.520, -0.309] |
| 2024 exploratory | 171 | 85 / 86 | 36.3% | -0.066 | -0.529 | 0.238 | [-0.669, -0.412] |
| 2025 one-time check | 183 | 102 / 81 | 32.2% | -0.054 | -0.638 | 0.230 | [-0.755, -0.509] |

The theoretical 20 bps sensitivity was also negative in every split:
- 2021–2023: -0.272R mean net, PF 0.516, CI [-0.360, -0.181].
- 2024: -0.355R, PF 0.391, CI [-0.477, -0.247].
- 2025: -0.419R, PF 0.380, CI [-0.505, -0.319].

Gross expectancy is negative in all three splits before costs. The failure is therefore not explained by transaction costs alone.

## Matched comparison with original Momentum
On the subset where the original Momentum outcome was available, FBR-01 reduced the loss but did not become profitable:
- 2021–2023: FBR-01 -0.413R vs original Momentum -1.327R (212 matched source events).
- 2024: -0.529R vs -1.349R (94 matched).
- 2025: -0.638R vs -1.461R (86 matched).

This relative improvement is not evidence of a positive edge and must not be used to promote FBR-01 or silently alter Momentum.

## Decision
- Reject FBR-01 as a profitable strategy. No threshold tuning, parameter sweep, promotion or paper activation.
- Preserve the result as negative evidence. The failed-breakout reversal hypothesis did not pass even at the 20 bps sensitivity.
- The matched comparison suggests a possible future *risk-veto / loss-avoidance* research question, but that is a separate hypothesis and must be preregistered and independently tested. No production Momentum rule changes are authorized by this result.

## Limitations
- Gate.io Spot candles are a price proxy, not Tabdeal futures mark-price execution history.
- 32 bps is an unverified stress assumption; actual fee tier, spread and slippage are unverified. Funding is not modeled.
- OHLC bars do not reveal intrabar path; STOP_FIRST resolves same-bar ambiguity conservatively.
- Drawdown is an R-series diagnostic, not a sized portfolio drawdown.
- The report retains aggregate funnel counts, not a per-event append-only Journal. It is research evidence, not a production Journal record.

## Safety
No production strategy, Mother, Risk Gate, Journal, execution configuration, paper activation, deployment, merge to main or live order state changed.
- Result JSON SHA-256: `8e801281ea7df16abf6c562d16c4f1e420042c1d59e7328c9821dbee2f128b05`.
