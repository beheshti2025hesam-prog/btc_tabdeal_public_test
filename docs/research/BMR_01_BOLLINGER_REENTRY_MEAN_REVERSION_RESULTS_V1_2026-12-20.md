# BMR-01 Results — Bollinger Re-entry Mean Reversion V1
**Decision: REJECT as a profitable strategy. The sample gate passed, but net expectancy and profit-factor gates failed in every split.**

## Integrity and audit trail
- Preregistration SHA-256: `587ac9bc258f2a5c799f7b95e5a95f2da2e5757e02ba50b7854471e94400e119`.
- Evaluator SHA-256: `c4011ae0a84cb56da8f12d68b187e86f1ca4eb73255fda56a171b1687b84f972`.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 4h candle SHA-256 verified: `80d51a713af7457df1500db302690cd050b297aa5053129cfb79dc6f525292ae`.
- Append-only event ledger: 9,391 rows, stored on research VPS at `/opt/hes-trade-agent/data/research/bmr01_bollinger_reentry_mean_reversion_v1/results.events.jsonl`.
- Event ledger SHA-256: `b03e7c316973984aabc867157f991358e728aa19157f2a02e630606fa832f204`.
- Result JSON SHA-256: `c733b32eddc2906d14a327c33019d3866076d4388df7869c3a4021798e60e7b3`.
- The rule was preregistered before the one-time scoring run. 2025 was not retuned or rescored.

## Primary results — 32 bps round-trip stress
| Split | Independent N | LONG / SHORT | Mean gross R | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---:|---|
| 2021–2023 | 373 | 192 / 181 | +0.053 | -0.245 | 0.706 | [-0.390, -0.085] |
| 2024 exploratory | 121 | 62 / 59 | -0.045 | -0.329 | 0.621 | [-0.643, +0.019] |
| 2025 one-time final | 127 | 59 / 68 | -0.156 | -0.542 | 0.427 | [-0.860, -0.174] |

All splits passed the minimum sample count and LONG/SHORT representation. None passed profitability or confidence requirements.
- At 20 bps, mean net R remained negative in all splits: -0.133 / -0.223 / -0.397.
- The 2025 confidence interval was fully negative at all four cost scenarios.
- Win rate alone is not evidence of edge; gross expectancy was weak or negative and transaction costs worsened results.

## Funnel
| Split | No trade | Signals | Invalid geometry | Stop exits | Target exits | Time exits | Resolved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021–2023 | 4,498 | 381 | 8 | 230 | 132 | 11 | 373 |
| 2024 | 1,478 | 126 | 5 | 79 | 37 | 5 | 121 |
| 2025 | 1,518 | 131 | 4 | 82 | 41 | 4 | 127 |

## Decision
- Reject BMR-01 for promotion; preserve it as negative evidence.
- No parameter tuning, rule edits, Mother integration, Risk Gate integration or paper activation.
- This is a useful negative result: the classic band re-entry pattern did not produce net profitability even with more than 100 independent positions in each split.

## Limitations
- 4h bars are derived from verified official 15m candles, not an independent exchange feed.
- Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history.
- Cost scenarios are unverified stress assumptions; funding/borrow omitted.
- 2024 is exploratory, not pristine OOS; 2025 was one-time for this hypothesis but source data used by other HES studies.
- OHLC cannot establish intrabar path; STOP_FIRST resolves same-bar collision conservatively.
- R drawdown is diagnostic, not sized portfolio drawdown.

## Safety
Research only. No production strategy, Mother, Risk Gate, Journal, execution configuration, paper activation, deployment, merge to main or live orders changed.
