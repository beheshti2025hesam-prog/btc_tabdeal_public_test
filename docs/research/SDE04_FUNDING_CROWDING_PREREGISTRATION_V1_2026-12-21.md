# SDE-04 — Funding-Crowding Reversal Context V1

**Frozen:** 2026-12-21 UTC
**Branch:** `research/sde04-funding-context-v1-20261221`
**Base:** `ac1010509b3159dbabb0d6f557498eafc3d8a048` (`origin/main`)
**Status:** Research-only preregistration; no outcomes inspected; no production authority.

## 1. Research question

Does an unusually crowded executed funding rate, when aligned with a strong preceding one-hour move, identify a short-horizon contrarian setup with positive post-cost expectancy on Gate.io BTC_USDT USDT perpetuals?

This is one combined hypothesis, not a search across parameter grids. Positive funding means longs pay shorts; negative funding means shorts pay longs. The directional hypothesis fades the crowded side only when the preceding one-hour price move is in the same direction as the funding sign.

## 2. Frozen market/data scope

- Instrument: Gate.io USDT perpetual `BTC_USDT` only.
- Evaluation source: official Gate.io public historical futures archives.
- Period: 2023-01-01 through 2026-11-30 UTC.
- Signal timeframe: 15-minute bars aggregated from official 5-minute futures candles.
- Execution resolution: official 5-minute futures candles.
- Mark-price resolution: official `mark_prices` records aggregated to 5-minute OHLC for the shared futures simulator's mark/liquidation path.
- Funding: executed `funding_applies` records, not forecast `funding_updates`.
- No other symbols, exchanges, or timeframes may be introduced after scoring begins.

Frozen data evidence (all hashes are SHA-256):

- Normalized dataset manifest: 0d4ef4eaa96452d1ca751834b61042bf87d8acf40d60a9ff6e787c1dbc5d4326.
- Raw futures/funding archive manifest: 733547197c4179e0af67f89f1ff207a391f8188894546254aa1638f9c329d475.
- Mark-price archive manifest: 23f7aa7d472ade7336d33fbfa2e52dc63b9a3ff755925e590506bf005605f8ca.
- Diagnostic 1m gap-archive manifest: 15dfe7ec8fd40020cf3e9cf7e34aac5aa4c29dc3644274ad2d2f3d5bc2f19e7a.
- Data audit: c9821f40f84124dd695cb667edcfff13bdec80b443db14774c36992f5d7aba9e.
- 2026 API/archive funding cross-check: f7b5d4731b0feaef6cea3d01d3f76e866776b6e27cd240bf43cba494fbcfcc3e.
- 146 raw archive files are verified against these committed manifests before the evaluator may score any event.

Official archive paths follow `https://download.gatedata.org/futures_usdt/{type}/{YYYYMM}/BTC_USDT-{YYYYMM}.csv.gz`; Gate documents `candlesticks_*`, `mark_prices`, `funding_updates`, and executed `funding_applies` as separate futures archive types. The public funding-history API supports `from`/`to`, but the API rejects historical windows older than 180 days; the official monthly archive is therefore the source for older periods. API/archive overlap is used only as a cross-check, not as a substitute for missing archive data.

## 3. Frozen signal definition

At each executed funding timestamp `t`:

1. Use only funding records strictly earlier than `t` to calculate the mean and population standard deviation of the previous **90** executed funding rates. Require all 90 observations and non-zero standard deviation.
2. Calculate `z = (current_executed_funding_rate - mean(previous_90)) / std(previous_90)`. The current rate is observable only at its settlement timestamp; the trade is never entered at that timestamp.
3. Calculate the last fully completed one-hour return ending at the most recent UTC hour boundary not later than the funding timestamp, from Gate futures OHLC bars. Require absolute return of at least **0.50%**.
4. Emit exactly one contrarian direction only when both conditions agree:
   - `z >= +1.50` and prior one-hour return `>= +0.50%` → SHORT.
   - `z <= -1.50` and prior one-hour return `<= -0.50%` → LONG.
   - Otherwise record `NO_TRADE` with the exact failed predicate.
5. Funding settlement timestamps can be offset by seconds. Use the 15-minute signal slot immediately preceding the eligible entry open and the last fully completed hourly bar (floor(t / 3600) - 3600). Apply a fixed 5-minute information-latency buffer after the actual funding timestamp, then enter at the first 15-minute bar open strictly after (funding timestamp + 5 minutes). This avoids a same-boundary race and does not assume instant publication of the executed rate. The preceding 15-minute slot is used only as the simulator's candidate-map key; no price from that slot is used in the signal.
6. Stop distance is one 14-period simple ATR of completed one-hour bars ending at the most recent UTC hour boundary not later than the funding timestamp; target distance is exactly 1.0 times the stop distance (1R). ATR is computed only from completed hourly bars available at that boundary.
7. Maximum holding time is **96** 15-minute bars (24 hours). Stop/target collision within the same execution candle resolves stop-first; opening gaps are resolved before intrabar high/low checks.
8. One position at a time. Any candidate while a position is open is journaled as `OVERLAP_EXCLUDED`, not silently discarded.
9. Funding cashflows are applied at each subsequent executed funding timestamp while the position remains open, using the actual archived rate and correct long/short payer direction.
10. No leverage above 1x. Risk sizing is 0.25% equity per initial stop; no consecutive-loss cooldown or daily stop is used in this edge-isolation experiment. Mother/Risk Gate remain untouched and are not bypassed in production; this is a standalone research simulator only.

## 4. Costs and execution assumptions

Primary conservative sensitivity: **32 bps round trip** (11 bps fee + 5 bps slippage per side), inherited from the central Tabdeal verifier's stress fallback. This is explicitly **UNVERIFIED** and does not qualify as measured Tabdeal cost evidence. It is used only as a conservative research stress, not as a claim about Gate or Tabdeal actual fills.

Required sensitivities: 19 bps round trip (7.5 bps fee + 2 bps slippage per side; unverified assumption, not historical account-specific evidence) and 40 bps round trip. All reports must show all three without selecting the most favorable result. Actual archived funding cashflows are added separately. No funding rate may be substituted for trading costs. The central HES verifier currently reports Tabdeal Perpetual Futures BTC_USDT cost evidence as UNVERIFIED (six fee observations and zero historical slippage observations); therefore no net-performance claim is eligible until exact-scope costs are independently verified.

## 5. Frozen splits and purge

- Development/train: 2023-02-01 00:00 through 2024-12-30 23:59 UTC.
- Purge: 2024-12-31 00:00 through 2025-01-01 23:59 UTC.
- Validation: 2025-01-02 00:00 through 2025-12-30 23:59 UTC.
- Purge: 2025-12-31 00:00 through 2026-01-01 23:59 UTC.
- Untouched OOS: 2026-01-02 00:00 through 2026-11-30 23:59 UTC.

The 90-event funding feature may use prior historical observations across a split boundary because those observations are genuinely available at decision time. Outcomes may not cross a split boundary. No parameter, threshold, stop, target, or timeframe may be tuned on validation or OOS. OOS is scored once after this preregistration is committed.

## 6. Data-quality and censoring rules

- Every raw monthly archive is SHA-256 hashed and retained outside Git; a compact manifest and row-level audit are committed.
- Market timestamps must be UTC, unique, strictly increasing, and aligned to the 5-minute grid. Executed funding timestamps must be unique/increasing with 8-hour spacing (28,799–28,802 seconds); absolute event timestamps may be up to 3 seconds past a 15-minute boundary. OHLC must be finite/positive and satisfy high/low constraints.
- 15m signal bars are created only from exactly three consecutive 5m candles. Mark and execution bars must match timestamps exactly.
- A candidate is censored if the next 24 hours cross any missing execution or mark interval, or if its 24-hour outcome horizon crosses a split boundary. No interpolation or forward-fill of missing prices is allowed.
- Missing/censored events remain in the decision journal with explicit reason codes.
- No 2026 OOS candidate count, win rate, expectancy, or PnL may be inspected before the preregistration commit.

## 7. Acceptance gates

The single hypothesis is `ACCEPTED` only if the untouched OOS has all of:

- At least **100 non-overlapping resolved trades**.
- Win rate **strictly greater than 90%** at the primary 32 bps stress cost.
- Positive mean net R, positive total net R of at least **+3.0R**, and profit factor greater than 1.0.
- Positive lower bound of a 95% month-cluster bootstrap confidence interval for mean net R.
- No lookahead, no unresolved outcome leakage, no selective deletion, and complete reconstructable decision/outcome journal.
- The same direction of net expectancy in validation; validation is diagnostic, not a tuning set.
- Verified, exact-scope execution cost evidence from the intended execution venue. Stress assumptions alone can never produce an ACCEPTED strategy.

If the OOS sample has fewer than 100 trades, status is `INSUFFICIENT_EVIDENCE`, not a pass. If the numeric performance gates pass but exact-scope cost evidence remains UNVERIFIED, status is `CONDITIONAL_NOT_ACCEPTED_COST_UNVERIFIED` (research screen only, not net-performance eligible). If any numeric gate fails, status is `NOT_ACCEPTED`. No post-hoc relaxation, alternate threshold sweep, or reuse of the OOS as development data is allowed. A new hypothesis requires a new preregistration and a fresh untouched window.

## 8. Shared evaluator reuse and provenance

The simulator is reused from the isolated HES-R3 research implementation, not reimplemented from scratch:

- Source repository snapshot: `3260c8785161e1651f6b01bded3c84bd477864c6`.
- Source file: `research/hes_r3/btc_regime_backtest_v2.py`.
- Original SHA-256: `64a785f01bfbb22c0a50c2edc9f285a7332eb8daa3c3471241f193c345631dcc`.
- Vendored additive provenance patch SHA-256: `f014ef2903a09f7997aa95235ec9e8bbe12b2852cbbf9872d921e8f5f5e924c2`.
- Patch changes only candidate identity, signal timestamp, and entry timestamp fields in the returned trade journal; execution, stop/target precedence, funding, cost, and sizing logic are unchanged. Exact unified patch: `docs/research/SDE04_SHARED_SIMULATOR_METADATA_PATCH_V1.diff`.
- Vendored path in this research branch: `research/sde04/shared_r3_futures_simulator_v2.py`.

Any local patch must be additive and limited to provenance metadata or fail-closed data-gap handling; it must not change stop/target precedence, funding accounting, cost arithmetic, or position sizing. The original source hash and patch hash must both be reported.

## 9. Safety boundary

This research does not authorize merge to main, deployment, Paper activation, Mother integration, Risk Gate changes, account writes, leverage changes, or orders. Gate.io results are not automatically transferable to Tabdeal. Any later execution-venue claim requires exact Tabdeal cost evidence through the central verifier and separate human approval.
