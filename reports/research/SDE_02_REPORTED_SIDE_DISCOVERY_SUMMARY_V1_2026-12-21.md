# SDE-02 — Reported-side imbalance discovery result

**Decision: reject both hypotheses. No promotion.**

## Frozen sample and controls

- Gate.io Spot BTC_USDT, 15m; 48 monthly source files, 140,256 total bars.
- Discovery window: 2021-03-01 through 2024-12-31 UTC; 134,584 eligible bars.
- One ambiguous-side bar and seven side-volume reconciliation failures excluded.
- Canonical Gate.io OHLC used for price; 569 deal-archive open/close discrepancies were diagnostic only.
- Data manifest SHA-256: `e69e2847e3e0f7874a423534521b233776d1e8b99ee485bedc1882939f61151d`.
- Preregistration SHA-256: `2fcccab5946ca4705ee721c94f02344d0913ce2497bb6f6109d34ffa011c90f9`.
- Shared candidate evaluator commit: `1c7d5e009bb664edef55da9565789808a9f9311a`; 8-bar horizon; next-open entry; STOP_FIRST collision; one position per hypothesis.
- Maximum 3 signals/day/hypothesis; 10,000 month-block bootstrap; Bonferroni raw p threshold 0.0016667.

## Candidate funnel

Each hypothesis produced 3,932 candidates and 130,660 NO_TRADE records in the scoring window. Of the NO_TRADE records, 103,063 were below the imbalance threshold, 27,589 were removed by the daily cap, one was ambiguous-side, and seven failed volume reconciliation.

| Hypothesis | Resolved | Overlap exclusions | Net win at 20 bps | Net win at 40 bps | Mean net R at 40 bps | Net PF at 40 bps |
|---|---:|---:|---:|---:|---:|---:|
| RDSI_CONT_01 | 3,040 | 892 | 34.87% | 22.04% | -0.5693 | 0.0855 |
| RDSI_INV_01 | 3,047 | 885 | 36.82% | 25.47% | -0.5328 | 0.1085 |

## Cost sensitivity

| Round-trip assumption | Continuation net win | Inverse net win |
|---:|---:|---:|
| 20 bps | 34.87% | 36.82% |
| 30 bps | 28.12% | 30.85% |
| 32 bps | 26.84% | 29.77% |
| 40 bps | 22.04% | 25.47% |
| 50 bps | 17.80% | 20.74% |

At the primary 40 bps scenario, both mean net expectancy values are negative, net profit factors are far below 1, and 95% Wilson lower bounds are 20.60% and 23.95%. Month-block bootstrap 95% intervals are entirely negative; one-sided p-values are 1.0 for both hypotheses, far above the preregistered 0.0016667 threshold.

## Interpretation and boundaries

Neither same-direction nor inverse reported-side imbalance showed a profitable predictive edge under the frozen rules. Do not tune thresholds or add rescue filters to this sample. Archive both hypotheses as failed. The observed `side` field is reported-side volume only; it does not establish maker/taker aggressor role, true OFI, or absorption. Costs are assumptions, not verified Tabdeal account costs. This is discovery evidence, not untouched OOS validation.

Research only. No Mother or production authority, no Paper activation, no service/timer changes, no deployment, and no orders.
