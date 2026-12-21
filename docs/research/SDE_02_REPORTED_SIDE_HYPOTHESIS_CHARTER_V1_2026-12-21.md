# SDE-02 — Reported-side imbalance hypotheses (pre-scoring charter)

## Research question

Does Gate.io's **reported buy/sell side-volume imbalance** in a completed 15m BTC_USDT spot bar predict the direction of the next short-horizon move, in either the same or the opposite direction? This is an empirical proxy test only. The public data does not expose maker/taker role, so neither hypothesis may be described as aggressor flow, true OFI, or absorption.

## Why this is distinct

The signal input is trade-side volume from the historical deal tape, not EMA, MACD, RSI, Donchian, Bollinger, candle-pattern, wick-sweep, or a filter applied to the three failed SDE-01 OHLCV hypotheses. The two directions are preregistered as separate competing hypotheses so the sign is not selected after observing outcomes.

## Frozen candidate rules

Both hypotheses use the same event definition and execution geometry; only the sign mapping differs.

- Compute `reported_buy_share = reported_buy_side_base_volume / (reported_buy_side_base_volume + reported_sell_side_base_volume)` from one fully closed 15m bar.
- If `reported_buy_share >= 0.70`, a high-reported-buy-side event occurs. If `reported_buy_share <= 0.30`, a high-reported-sell-side event occurs. Otherwise NO_TRADE.
- Enforce a maximum of **3 signals per UTC day per hypothesis**: among threshold events, retain the top three by absolute imbalance `abs(2 × share - 1)`, tie-break by earliest signal time. Journal every threshold event omitted by this cap as `NO_TRADE_DAILY_CAP` with its deterministic rank.
- **RDSI_CONT_01 (continuation):** high reported buy side → LONG; high reported sell side → SHORT.
- **RDSI_INV_01 (inverse):** high reported buy side → SHORT; high reported sell side → LONG.
- Signal is evaluated only after the 15m bar is fully closed. Entry is the next contiguous 15m candle open.
- Use Wilder ATR14(15m) known at signal close. Stop distance = 3 × ATR14 from actual next-open entry; target distance = 2 × ATR14 from actual next-open entry; maximum hold = 8 bars; one position at a time per hypothesis.
- No other indicator, regime, candle-shape, price-location, volume-count, or news filter.

## Scoring and acceptance (frozen before scoring)

- Discovery window: 2021-03-01 through 2024-12-31 UTC. No 2025/2026 historical data.
- Cost scenarios: 20/30/32/40/50 bps round trip; 40 bps primary. These remain assumptions until Tabdeal account fees and historical slippage are verified.
- Reuse the exact shared historical candidate evaluator from commit `1c7d5e009bb664edef55da9565789808a9f9311a`; do not duplicate next-open preparation, stop/target resolution, stop-first collision, gap handling, or overlap handling.
- Preserve every threshold event, every NO_TRADE reason, every daily-cap exclusion, every overlap exclusion, and every resolved/censored/unscorable outcome in a reconstructable journal.
- 10,000 calendar-month block bootstrap with fixed seed `20261221`; Bonferroni family size 30, family-wise alpha 0.05, per-test raw p threshold 0.0016666667.
- Target: net win rate >90%, Wilson 95% lower bound >90%, positive net expectancy, net PF >1, and at least 100 resolved trades. Both hypotheses are separate tests under the same multiple-testing budget.
- No post-result parameter changes, threshold tuning, or rescue filters. Failure means reject/archive.
- Even a passing result remains **reported-side predictive evidence only** until maker/taker role semantics are independently validated. No production, Mother, Paper, or execution authority is granted.

## Frozen data manifest

The complete 48-month manifest is ready and frozen:

- Source window: 2021-01 through 2024-12 UTC; scoring window: 2021-03-01 through 2024-12-31 UTC.
- Total bars: **140,256**; eligible bars in scoring window: **134,584**.
- Eight bars excluded from side-feature scoring: one ambiguous-side bar and seven side-volume reconciliation failures. The 5,664 January–February bars are ATR warm-up/outside the scoring window.
- 569 deal-archive open/close discrepancies are diagnostic only; canonical Gate.io OHLC is the price source. High/low discrepancies: zero.
- Manifest: `/tmp/hes_sde_flow_joined_15m_2021_2024_manifest.json`.
- Manifest SHA-256: `e69e2847e3e0f7874a423534521b233776d1e8b99ee485bedc1882939f61151d`.
- Preregistration SHA-256: recorded in `reports/research/SDE_02_REPORTED_SIDE_PREREGISTRATION_V1_2026-12-21.json.sha256`.

The exact JSON preregistration and data manifest were frozen before scoring. Discovery scoring is now complete. Both hypotheses failed the frozen acceptance gates and were rejected; no post-result parameter changes or filter sweeps were performed. See `reports/research/SDE_02_REPORTED_SIDE_DISCOVERY_SUMMARY_V1_2026-12-21.md` and the machine-readable result. The committed data-manifest copy is `reports/research/SDE_02_REPORTED_SIDE_DATA_MANIFEST_V1_2026-12-21.json` and has the same SHA-256 recorded above.

## Final discovery result

- **RDSI_CONT_01:** 3,040 resolved; 22.04% net win at 40 bps; mean net -0.5693R; PF 0.0855; month-block p=1.0.
- **RDSI_INV_01:** 3,047 resolved; 25.47% net win at 40 bps; mean net -0.5328R; PF 0.1085; month-block p=1.0.
- Both 95% Wilson lower bounds are far below 90%; both month-block 95% intervals are entirely negative.
- **Decision: reject both; no promotion.** Costs remain assumptions and reported-side maker/taker semantics remain unverified.
