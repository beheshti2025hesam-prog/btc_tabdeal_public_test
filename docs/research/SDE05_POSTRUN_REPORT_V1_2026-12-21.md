# SDE-05 Post-Run Report V1 — 2026-12-21

## Decision

**REJECTED FOR FURTHER VALIDATION.** The frozen CUSUM + funding crowding veto hypothesis failed its 2023–2024 discovery screen. Do not tune its thresholds, funding veto, barrier ratios, or holding period against this result. Do not start the prospective validation window for this hypothesis.

This is not a trading signal. No Mother integration, Paper activation, Risk Gate changes, deployment, account writes, or orders are authorized.

## Frozen experiment and data

- Hypothesis: 4h CUSUM cumulative-drift event creates direction; latest available executed funding rate is only a same-side crowding veto; 4h ATR triple barrier controls exits.
- Final preregistration SHA-256: d03b5a8ed1c58fe37be7c091810e0d5b88b1ce7340ae7b670371f06c3bafa0ac.
- Development data manifest SHA-256: bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a.
- Gate.io BTC_USDT USDT perpetual; 2023-01-01 through 2024-12-31 only.
- 73 raw archive files verified; 210,527 futures 5m rows; 210,517 mark 5m rows; 2,193 executed funding events; 210,517 common execution/mark rows; 70,169 complete 15m bars; 4,380 complete 4h signal bars.
- Five common-data gaps were preserved; zero reconstructed 5m rows. Incomplete 4h buckets were excluded and CUSUM reset after gaps.
- Historical 2025–2026 rows were not scored or used for SDE-05 selection.
- 4,385 decision journal rows; 197 CUSUM candidates; 14 same-side crowding vetoes; 197/197 candidates resolved; zero overlap exclusions; zero unexplained simulator non-fills.

## Primary 32 bps development result

| Metric | Result |
|---|---:|
| Resolved trades | 197 |
| Wins | 108 |
| Win rate | 54.82% |
| Wilson 95% interval | 47.85%–61.61% |
| Mean net R | -0.0333R |
| Total net R | -6.5541R |
| Profit factor | 0.921 |
| Monthly block-bootstrap 95% CI for mean net R | -0.1630R to +0.1043R |
| Distinct entry months | 23 |

The win rate is far below the development screen (80%) and final target (>90%). Net expectancy is negative at the primary 32 bps assumption, PF is below 1, and the month-block interval includes zero.

## Cost sensitivity

| Round-trip stress | Win rate | Mean net R | Total net R | Profit factor | 95% month-block CI |
|---|---:|---:|---:|---:|---:|
| 19 bps | 56.35% | +0.0328R | +6.4705R | 1.079 | -0.1025R to +0.1749R |
| 32 bps | 54.82% | -0.0333R | -6.5541R | 0.921 | -0.1630R to +0.1043R |
| 40 bps | 54.82% | -0.0731R | -14.4077R | 0.835 | -0.2026R to +0.0624R |

The 19 bps result is a small positive point estimate, but its bootstrap interval includes zero and it is not robust. All cost cases are assumptions, not measured Tabdeal fills. Exact-scope Tabdeal costs remain UNVERIFIED; net-performance eligibility is false.

## Opportunity and outcome funnel

- 4,007 bars did not cross the CUSUM threshold.
- 145 bars were in CUSUM/ATR warmup.
- 10 events lacked sufficient funding history.
- 14 directional CUSUM events were vetoed because funding was extreme against the entry side.
- 197 candidates were entered and resolved.
- Exit reasons: 62 target, 41 target-gap, 23 stop, 38 gap-stop, 33 time exits.

The CUSUM event generator produced 197 candidates over 23 distinct entry months (about 8.6 per month). Funding vetoed only 14 events. At the primary cost, LONG trades had 56.31% win rate and -0.0194R mean net R; SHORT trades had 53.19% win rate and -0.0485R mean net R. Neither side provides a usable edge.

## Research conclusion

The failure is not candidate scarcity: the discovery sample had 197 resolved trades and complete accounting. The failure is trade quality after costs. The 4h CUSUM + fixed triple barrier did not generate the desired high-probability edge, and the funding veto did not rescue it.

Retire this exact hypothesis. Do not weaken the CUSUM threshold, change the funding z-score, or tune target/stop ratios after seeing these results. The 2025–2026 historical period remains excluded from SDE-05; the prospective validation and final OOS windows were never activated. A future strategy must be a materially distinct hypothesis with its own preregistration, not a parameter variation of this failed study.

## Reproducibility and safety

- Machine report SHA-256: ff91fea3bc170389133e35395131e6a2271beb96215dc73e49d2203c26ef148f.
- Decision journal: 4,385 rows; SHA-256 06fc2344a6af54226407f23abd5f51d7bfd5b198c55a05e656c91797c9bd4486.
- Outcome journals: 197 rows each; hashes are recorded below and in report.json.
  - 19 bps: 035ad61fe3efdc32d58428a84513cb6cbee0869ccb4e5e1a055012ca27380a28.
  - 32 bps: 1d74f1a64899e8fe2ae7480a6919dd8590be6dcdfe0d92360c2ea88c0cffca84.
  - 40 bps: 506924a1887674400ad17cc0e44db020cdb5ad57ca8b5958bf68e8de1b17e22f.
- Decision and outcome journals are hash-chained; the independent verifier is committed alongside this report.
- Development status: REJECTED_FOR_FURTHER_VALIDATION; acceptance status: DISCOVERY_ONLY; net_performance_eligible=false.
- No Paper activation, Mother integration, Risk Gate changes, deployment, account writes, leverage changes, or orders.
