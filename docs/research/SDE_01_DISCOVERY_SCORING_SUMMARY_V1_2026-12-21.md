# SDE-01 discovery scoring — 2026-12-21

## Decision

**No hypothesis promoted.** All three frozen hypotheses have negative net expectancy and net profit factor below 1 in the primary 40 bps round-trip stress scenario. Even the lowest-cost 20 bps scenario does not produce positive expectancy or a win rate near the 90% target. No post-result parameter changes or filter sweeps were performed.

## Scope and reproducibility

- Data: Gate.io public spot `BTC_USDT`, 15m/1h/4h; discovery window 2021-03-01 through 2024-12-31 UTC. No 2025/2026 historical data used.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- Preregistration SHA-256: `8d16b9bc7b0f445dde4cd72ecae98ed27c5c078495b5ef5540f7d497afac2f7b`.
- Outcome resolver reused from PR #708 exact commit `1c7d5e009bb664edef55da9565789808a9f9311a`; next-open preparation and evaluation were independently reproduced with matching event IDs and net-R values.
- 5,844 raw trigger events journaled: 1,848 became regime-qualified candidates; 3,996 were recorded as NO_TRADE. Of 1,848 candidates, 1,145 were excluded due to same-family overlapping positions; 703 were evaluated and resolved.
- All 1,848 next-open candidates passed preparation; zero entry-price mismatches. All evaluated event IDs and net-R values reproduced exactly.

## Primary results — 40 bps round-trip stress

| Hypothesis | Resolved | Net win rate | Wilson 95% CI | Mean net R | Net PF | One-sided p |
|---|---:|---:|---:|---:|---:|---:|
| VCE_BULL_01 | 504 | 25.79% | 22.17–29.79% | -1.2596 | 0.168 | 1.0000 |
| SPL_BEAR_01 | 172 | 33.14% | 26.54–40.47% | -0.2069 | 0.528 | 1.0000 |
| RCL_RANGE_01 | 27 | 18.52% | 8.18–36.70% | -1.1447 | 0.122 | 0.9996 |

## Lowest-cost scenario — 20 bps round-trip

| Hypothesis | Resolved | Net win rate | Mean net R | Net PF |
|---|---:|---:|---:|---:|
| VCE_BULL_01 | 504 | 29.17% | -0.6875 | 0.367 |
| SPL_BEAR_01 | 172 | 38.95% | -0.1120 | 0.700 |
| RCL_RANGE_01 | 27 | 29.63% | -0.6199 | 0.318 |

## Interpretation

- **VCE_BULL_01:** reject current rule. Adequate discovery sample, but strongly negative expectancy and very low net win rate.
- **SPL_BEAR_01:** reject current rule. Adequate discovery sample, but negative expectancy; 132/172 resolved outcomes were TIMEOUT, indicating the frozen structural continuation rule did not reach its fixed barriers effectively.
- **RCL_RANGE_01:** underpowered and reject current rule. Only 27 resolved trades (12 long, 15 short), below the preregistered 20-per-direction range sample gate; negative expectancy and PF far below 1.

The 10 bps-per-side fee and 0–15 bps-per-side slippage inputs are provisional/assumed scenarios, not verified historical Tabdeal execution costs. This prevents any final cost-adjusted promotion claim. However, the poor results under the lowest-cost scenario already reject these current rule definitions for promotion.

## Safety and next step

Research only. No Mother authority, production changes, Paper activation, execution, or orders. Preserve these results as failed discovery candidates; do not tune the frozen rules or reuse this dataset as untouched OOS. Any new idea must be materially distinct and receive a fresh preregistration before scoring.

Full event journal, scenario results, exact evaluator reproduction, and exclusion journal are in the adjacent JSON reports and SHA-256 sidecars.
