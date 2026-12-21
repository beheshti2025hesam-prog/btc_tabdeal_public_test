# SDE-05 — CUSUM Drift Event with Funding Crowding Veto V1

**Frozen:** 2026-12-21 UTC
**Branch:** research/sde05-cusum-funding-context-v1-20261221
**Base:** a846c1dade882d4acf97abc6721922a2e62a0342 (SDE-04 research branch)
**Status:** Research-only preregistration; discovery scoring is not yet run; no production authority.

## 1. Research question

Does a CUSUM change-point event on completed 4h Gate.io BTC_USDT perpetual returns, managed by a fixed volatility-scaled triple barrier and filtered only by a lagged executed-funding crowding veto, produce high-probability positive post-cost outcomes?

This is one exact hypothesis. No parameter grid, alternate timeframe, alternate threshold, or post-result filter sweep is allowed.

## 2. Data scope and holdout policy

- Instrument: Gate.io USDT perpetual BTC_USDT.
- Signal timeframe: 4h candles aggregated from exactly 48 consecutive 5m futures candles (or 16 consecutive complete 15m bars).
- Execution and mark resolution: official 5m futures and mark-price OHLC.
- Funding: executed funding_applies records only.
- Development/discovery: 2023-01-01 through 2024-12-31 UTC. This historical period is previously inspected and is not validation or OOS.
- Historical 2025-01-01 through 2026-11-30 is sealed for SDE-05: do not read for scoring, inspect candidate counts, tune, validate, or report strategy outcomes from it.
- Prospective validation: 2026-12-22 through 2027-06-30 UTC.
- Final untouched OOS: 2027-07-01 through 2027-12-31 UTC. If the final window has fewer than 100 resolved trades, the result is INSUFFICIENT_EVIDENCE; do not extend or shift the window after seeing results.
- The development collector must read only 2023-01 through 2024-12 archive files. The prospective collector must append only post-freeze data and bind raw and normalized SHA-256 manifests.
- No interpolation, forward-fill, synthetic candle repair, or use of incomplete 4h buckets. Any 4h candle with missing constituent data is omitted and resets CUSUM state.

## 3. Frozen entry event — CUSUM

For each fully completed, contiguous 4h candle t:

1. Let r_t be the natural-log return from the prior completed 4h close to the current completed 4h close.
2. Let sigma_t be the population standard deviation (ddof=0) of the previous 24 completed 4h log returns, strictly excluding r_t. Require all 24 observations and sigma_t > 0.
3. Set k_t = 0.5 * sigma_t and h_t = 2.5 * sigma_t.
4. Update positive and negative cumulative sums:
   - CUSUM+ = max(0, prior_CUSUM+ + r_t - k_t)
   - CUSUM- = min(0, prior_CUSUM- + r_t + k_t)
5. If CUSUM+ >= h_t, emit one LONG event and reset both sums to zero.
6. If CUSUM- <= -h_t, emit one SHORT event and reset both sums to zero.
7. Otherwise record NO_TRADE with the exact reason (warmup, zero sigma, no positive/negative threshold crossing).
8. CUSUM state resets after any data gap and after every emitted event. There is at most one event per 4h candle.

## 4. Funding crowding veto (not an entry signal)

At the 4h signal close, use only the latest executed funding event whose timestamp is at or before signal_close - 5 minutes. The event must be no more than 8 hours + 3 seconds old. Require the current event plus the previous 90 executed funding observations and a non-zero population standard deviation.

Compute z = (latest_executed_rate - mean(previous_90)) / std(previous_90).

- If z >= +1.50, veto LONG (longs are crowded).
- If z <= -1.50, veto SHORT (shorts are crowded).
- Otherwise, funding does not veto the CUSUM direction.
- If the funding history is insufficient, stale, malformed, or has zero variance, record NO_TRADE. Never substitute forecast funding_updates for executed funding_applies.

## 5. Entry and triple barriers

- Entry: first 5m execution open at the next contiguous 4h boundary after the completed CUSUM signal candle. No same-candle close fill.
- ATR: 14-period Wilder ATR of completed 4h bars, including the just-completed signal bar and no future bar.
- Stop distance: 1.50 * ATR14. If the stop distance is less than 0.25% of the raw entry price, record RISK_REJECTED and do not enter.
- Profit target distance: 1.25 * ATR14.
- Maximum holding period: 6 completed 4h bars (24 hours), then time exit at the first available 5m open.
- One position at a time. Every candidate while a position is open is journaled as OVERLAP_EXCLUDED.
- Same 5m candle stop/target collision resolves stop-first. Opening gaps are resolved before intrabar high/low checks.
- Funding cashflows are applied at actual executed settlement events while the position is open.
- Use the shared HES-R3 simulator at 1x research leverage only, with 0.25% equity risk per trade for the research equity curve; daily-loss and cooldown guards are disabled in this isolated comparator so they cannot silently change candidate eligibility. Do not infer 15x/20x tradability from this test.

## 6. Costs

Required round-trip stress sensitivities: 19 bps (7.5 bps fee + 2 bps slippage per side), 32 bps primary (11 bps fee + 5 bps slippage per side), and 40 bps (15 bps fee + 5 bps slippage per side). These are assumptions, not measured historical Tabdeal fills. Actual funding cashflows are applied separately and must not be double-counted as trading costs.

The central Tabdeal BTC_USDT perpetual cost evidence remains UNVERIFIED. No final net-performance eligibility or promotion claim is possible until exact account fee tier and historical arrival-to-fill slippage are verified.

## 7. Development and prospective decision gates

Development/discovery is scored once on 2023–2024 only. It may reject the hypothesis; it cannot accept or promote it. Continue to prospective validation only if at 32 bps the development sample has at least 100 resolved trades, positive mean net R, net PF > 1, and win rate >= 80%. These are screening gates, not final acceptance.

Prospective validation and final OOS each require:
- At least 100 resolved non-overlapping trades.
- Net win rate strictly greater than 90%; Wilson 95% lower bound strictly greater than 90%.
- Positive mean net R and total net R.
- Net profit factor > 1.
- Positive lower bound of a 95% UTC calendar-month block-bootstrap interval for mean net R.
- Complete decision and outcome journal; no lookahead, no unresolved outcome leakage, no selective deletion, and zero unexplained simulator non-fills.
- Same-direction positive net expectancy in prospective validation and final OOS.
- Exact-scope verified execution costs from the intended venue. Assumed costs never qualify.

If development fails its screen, status is REJECTED_FOR_FURTHER_VALIDATION. If a prospective cohort has fewer than 100 trades, status is INSUFFICIENT_EVIDENCE. Any failed numeric gate means NOT_ACCEPTED. No threshold relaxation or reuse of the prospective validation/final OOS periods is permitted.

## 8. Journaling and reproducibility

Every completed 4h candle must produce a reconstructable SIGNAL, NO_TRADE, CROWDED_SIDE_VETO, DATA_GAP, WARMUP, OVERLAP_EXCLUDED, ENTRY, RESOLVED, or CENSORED record as appropriate. Bind hypothesis ID, preregistration SHA-256, source code hash, raw/normalized data manifests, funding event ID and z-score, CUSUM state, ATR, direction, candidate ID, cost scenario, entry/exit timestamps, fill classification, stop/target, gross/net R, funding PnL, and event-chain hashes.

Every outcome horizon that crosses a missing execution/mark interval or the frozen period boundary is censored, not interpolated.

## 9. Safety boundary

Research-only. No Mother integration, no Candidate activation, no Risk Gate changes, no Paper activation, no account writes, no leverage changes, no deployment, no merge to main, and no orders. The central Risk Gate remains the only execution authority. This experiment cannot authorize Paper or Live trading.
