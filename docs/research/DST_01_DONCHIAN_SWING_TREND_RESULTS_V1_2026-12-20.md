# DST-01 Results — Donchian Swing Trend V1
**Decision: DO NOT PROMOTE. Promising development signal, but statistical and regime-stability gates failed.**

## Integrity and frozen protocol
- Preregistration was committed before the scoring run.
- Rule: 4h Donchian55 close breakout; next-open entry; fixed 2×SMA(TR20) initial stop; opposite Donchian20 close exit at next open; one position at a time; no target or pyramiding.
- Gate.io BTC_USDT Spot-derived 4h data; manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 4h candle SHA-256 verified: `80d51a713af7457df1500db302690cd050b297aa5053129cfb79dc6f525292ae`.
- Scored once across the preregistered 2021–2023 development, 2024 exploratory, and 2025 hypothesis-specific final splits. No rule tuning or repeat 2025 scoring.

## Primary results — 32 bps round-trip stress
| Split | Independent N | LONG / SHORT | Mean gross R | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---:|---|
| 2021–2023 | 88 | 45 / 43 | +0.517 | +0.409 | 1.570 | [-0.245, +1.475] |
| 2024 exploratory | 34 | 18 / 16 | +0.671 | +0.557 | 1.728 | [-0.599, +2.447] |
| 2025 one-time final | 34 | 15 / 19 | -0.247 | -0.393 | 0.494 | [-0.775, +0.103] |

- Total across all three splits: 156 independent resolved positions; this pooled count is descriptive and cannot override split-specific acceptance gates.
- Development did not reach 100 independent positions (N=88).
- Month-block 95% CI lower bounds were negative in every split.
- 2025 reversed to negative gross and net expectancy and PF below 1.
- Even at 50 bps, the 2021–2023 and 2024 mean net R remained positive, but the confidence intervals still crossed zero and 2025 remained negative.
- Therefore, the model fails the preregistered sample, confidence and stability requirements. It is not a validated edge.

## Funnel
| Split | No breakout | Breakout signals | Stop exits | Donchian20 exits | Resolved |
|---|---:|---:|---:|---:|---:|
| 2021–2023 | 3,363 | 88 | 50 | 38 | 88 |
| 2024 | 944 | 34 | 21 | 13 | 34 |
| 2025 | 1,149 | 34 | 22 | 12 | 34 |

## Interpretation
This is the first tested structure in this sequence to show a meaningful positive gross edge in both development and exploratory 2024, and to retain positive mean net R under the stated stress costs in those periods. However, the small split samples, wide confidence intervals and 2025 reversal mean the evidence is not statistically conclusive and is not stable across regimes. Do not tune the Donchian or ATR parameters based on these results.

## Audit limitations
- The result file contains aggregate funnel and performance statistics, not an append-only per-event Journal. It must not be represented as production Journal evidence.
- The result JSON does not embed the preregistration hash; the preregistration commit predates the scoring run, but this linkage should be strengthened in the next evaluator version without rescoring this hypothesis.
- The 4h series is derived from the verified official 15m archive, not an independent exchange feed.
- Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history. Cost assumptions are unverified and funding/borrow costs are not modeled.
- 2024 is exploratory, not pristine OOS. 2025 was scored once for this hypothesis, but the underlying data source has been used by other HES studies.
- OHLC bars cannot establish intrabar path; STOP_FIRST resolves stop/exit collisions conservatively. R drawdown is diagnostic, not sized portfolio drawdown.

## Decision and safety
- Keep DST-01 research-only and reject promotion for now.
- No threshold sweep, parameter changes, repeat holdout scoring, paper activation, Mother/Risk Gate/Journal integration, deployment, merge to main or live orders.
- Next work should investigate why 2025 reversed and develop a separately preregistered structural hypothesis, not tune DST-01.
