# HES Historical Candidate Evaluation — 2021–2025

## Purpose

Create an independent, reproducible outcome ledger for frozen HES strategy candidates using closed Gate.io Spot BTC_USDT candles. The evaluation is research-only and does not change Mother, Risk Gate, live candidate generation, journals, or execution.

## Dataset

- Required window: 2021-01-01 00:00 UTC through 2025-12-31 23:59 UTC.
- Base resolution: closed 15m candles.
- 1h and 4h candles are derived from the same 15m series using UTC-aligned groups of 4 and 16 bars.
- Expected coverage: 175,296 15m, 43,824 1h, and 10,956 4h candles.
- The builder combines official monthly Gate.io Spot deals through 2023-03 with the previously verified official Spot archive from 2023-04 through 2025-12.
- Every input month/file and every output timeframe is SHA-256 checked. Duplicate or missing 15m bars fail the build.

## Candidate families evaluated

1. trend_breakout: frozen Strategy V2 proposal plus causal market-structure confirmation.
2. range_mean_reversion_v2: current Range V2 policy.
3. range_sweep_reclaim: frozen research Range Sweep/Reclaim policy.
4. range_band_reentry: frozen research Range Band Re-entry policy.
5. indicator_strategy:trend_confirmation.
6. indicator_strategy:momentum_breakout.
7. indicator_strategy:range_mean_reversion.

The following are explicitly not ranked:
- trend_pullback: no frozen, independently reproducible predicate.
- combined_indicator: complete historical combined-rule and News context is unavailable.

Each indicator variant has its own independence group. One variant does not suppress another variant's candidate.

## Outcome semantics

- A signal is eligible only after its 15m candle is closed.
- Entry is the open of the next contiguous 15m candle; the signal candle close is not treated as an executable fill.
- If the next open has already crossed the stop or target, the candidate is not entered.
- If a later candle gaps through the stop, the adverse candle open is used as the stop fill.
- If a later candle gaps through the target, the target price is used; no favorable gap improvement is credited.
- If stop and target are both touched in one candle, STOP_FIRST is applied.
- Maximum holding horizon is 96 candles (24 hours). If neither barrier is hit after the full horizon, the trade exits at the final candle close as TIMEOUT. A shorter, incomplete horizon without an exit is CENSORED.
- Only one position may be open at a time within a family/variant independence group. Different families are evaluated in separate cohorts, so one family's candidate does not suppress another family's candidate.
- All resolved, censored, unscorable, and overlap-excluded records are retained in the output ledgers.

## Tabdeal execution-cost model

The comparison uses Tabdeal Professional Leverage as the execution-cost model and Gate.io Spot as the historical reference price path.

- Published Professional Leverage fee: 0.1% per side (10 bps), as shown on Tabdeal's [official fee page](https://tabdeal.org/commissions).
- The same product page states there is no hourly renewal fee and supports both long and short directions: [Professional Leverage product details](https://tabdeal.org/special-margin).
- Existing HES read-only evidence also observed 10 bps per side across six fills. The account-specific fee tier is not independently verified.
- Slippage: 5 bps per side is a stress assumption. Historical Tabdeal order-book depth and fill-level slippage are not available in this dataset.
- Base comparison: 10 bps fee + 5 bps slippage per side = 30 bps round trip.
- Conservative stress comparison: 11 bps fee + 5 bps slippage per side = 32 bps round trip.
- Per-trade BTC_USDT conversion cost is modeled as zero. Any initial fiat-to-USDT conversion spread or bank/deposit/withdrawal charge is outside this trade-level model.
- Funding is modeled as zero for the documented Tabdeal Professional Leverage product because Tabdeal states that it does not charge an hourly renewal fee. Gate.io funding rates are not imported into Tabdeal PnL.
- Baseline leverage is 1x. The product is cross-margin and documents 0.5% maintenance margin; liquidation is not simulated in this baseline. Any higher-leverage comparison requires a separate liquidation-aware replay.

Because historical slippage and the account fee tier are not fully verified, the net-performance status remains UNVERIFIED_STRESS; results are provisional and cannot be accepted as a final performance claim.

## Statistical and sample-size gates

A family/variant is eligible for comparison only if it has:
- At least 100 resolved, non-overlapping positions.
- At least 20 LONG and 20 SHORT resolved positions.
- Positive mean net R.
- A month-block bootstrap 95% confidence interval for mean net R whose lower bound is above zero.
- Verified execution costs before final acceptance.

The report may show a provisional ordering under the 30 bps and 32 bps scenarios, but it must not declare a final winner while cost verification or sample gates fail. No thresholds are loosened to manufacture 100 trades.

The 2021-01 through 2023-03 segment is reported separately because it was not present in the previously inspected 2023–2026 Spot replay. It is a retrospective historical holdout, not prospective live validation.

## Outputs

The runner writes only to the explicit research output directory:

- candidates.jsonl
- outcomes_published_fee_plus_slippage_30bps.jsonl
- outcomes_stress_32bps.jsonl
- excluded.jsonl
- report.json

The report contains data and source hashes, candidate counts, gate/rejection counts, independent resolved counts, yearly and early/late slices, direction coverage, net R metrics, confidence intervals, both cost scenarios, limitations, and explicit safety flags.

## Safety boundary

research_only=true, candidate_generation_authorized=false, decision_authority=false, risk_gate_bypass=false, execution_enabled=false, and orders_placed=false. No merge, VPS deployment, live order, or Mother authority change is part of this research step.
