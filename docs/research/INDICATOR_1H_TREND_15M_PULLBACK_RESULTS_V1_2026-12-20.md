# 1h Trend + 15m Pullback/Structure Reclaim — Results V1 (2026-12-20)

**Decision: research candidate only; not promoted.** The rule was preregistered before scoring; 2025 remains untouched.

## Fixed rule (no tuning)
- Latest fully closed 1h candle: EMA20 > EMA50 for LONG, EMA20 < EMA50 for SHORT.
- Fully closed 15m candle touches EMA20 within ±0.25 × Wilder ATR(14), closes back beyond EMA20 and breaks the previous 15m candle high/low in the trend direction.
- Entry at next contiguous 15m open.
- Stop distance = max(1.5 × 15m ATR(14), 1.10% of entry notional); target 3R; 96-bar horizon; STOP_FIRST; one position at a time.
- Tabdeal Professional Leverage stress costs: 11 bps fee + 5 bps slippage each side (32 bps round trip), no hourly renewal fee. Account tier and actual slippage remain unverified.

## Data and integrity
- Gate.io BTC_USDT closed 15m/1h candles. Only 2021-01-01 through 2024-12-31 UTC was read and scored.
- Dataset manifest SHA-256: 62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab.
- 2021–2023 is development; 2024 is exploratory replication only (not pristine OOS because previously reused).
- 2025 was not read, featured or scored.
- 7,076 rule signals formed; 7,075 were resolved before overlap removal. The independent-position rule was then applied chronologically.

## Results
| Split | Model | Independent positions | Net win | Mean gross R | Mean net R | Net PF | Cost drag |
|---|---|---:|---:|---:|---:|---:|---:|
| DEV_2021_2023 | New 1h/15m rule | 1518 | 28.7% | +0.027 | -0.252 | 0.701 | 0.278R |
| DEV_2021_2023 | Frozen Trend baseline | 931 | 24.9% | -0.022 | -0.594 | 0.492 | 0.572R |
| EXPLORATORY_2024 | New 1h/15m rule | 450 | 30.4% | +0.005 | -0.282 | 0.656 | 0.288R |
| EXPLORATORY_2024 | Frozen Trend baseline | 376 | 28.2% | +0.101 | -0.486 | 0.573 | 0.587R |

## Direction and cost diagnostics
- Development: LONG 770 positions, mean gross +0.006R / net -0.278R; SHORT 748, gross +0.048R / net -0.224R. Neither side is net profitable.
- 2024 exploratory: LONG 240 positions, gross +0.096R / net -0.193R; SHORT 210, gross -0.098R / net -0.384R. Directional behavior is inconsistent across periods.
- The 1.10% stop floor reduced average cost drag to about 0.28R, versus about 0.57R for the frozen Trend baseline. However, the setup's gross expectancy remained too small.
- Even the theoretical 20 bps fee-only / zero-slippage lower bound stayed negative: -0.147R in development and -0.174R in 2024. This is a sensitivity calculation, not a measured cost result.

## Interpretation
- This is the best of the simple entry models tested so far: it improves on frozen Trend baseline and keeps a useful sample in both directions.
- But it still fails the core acceptance test: net expectancy is negative and PF is below 1 in both periods. Net win rate is only 28.7% and 30.4%, far from 90%.
- The result shows simplification plus a cost-aware stop floor can reduce losses, but it does not create a durable trading edge. More signal frequency or a wider stop alone will not solve the problem.

## Decision and next step
- Do not promote this rule. Keep production Indicator V1 unchanged and keep 2025 locked.
- Do not sweep EMA periods, pullback tolerance, stop floor or R multiple on these reused periods.
- Next research should focus on a new, structurally distinct price-action hypothesis or independent multi-symbol validation—not more threshold tuning. A new hypothesis must be preregistered before scoring.
- Acceptance remains at least 100 independent positions, both directions, positive net expectancy, PF > 1, controlled drawdown, confidence intervals and verified costs. Win rate alone is insufficient.

## Safety
Research only. No production strategy, Mother, Risk Gate, Observer, Journal, execution configuration or live order state changed. No deployment or orders.

Results JSON SHA-256: 4668582b2c29abab044b0904ab181790c78ce0548fc82b2003d022308814e0a7.
