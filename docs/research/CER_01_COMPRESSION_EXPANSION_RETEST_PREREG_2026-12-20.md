# CER-01 — Compression / Expansion / Retest
## Independent research preregistration

**Status:** DRAFT / RESEARCH ONLY / NOT RUN  
**Created:** 2026-12-20  
**Market:** Gate.io Public Spot BTC_USDT  
**Signal timeframe:** 15m  
**Control:** Frozen Range v2 and H3-FA are controls only; neither is modified or reused as the CER-01 signal engine.

## 1. Research question

After a measurable period of volatility compression, does a confirmed directional expansion followed by a successful retest of the broken boundary produce positive net risk-adjusted returns on BTC_USDT 15m, after conservative execution and funding assumptions?

This is a new event family, not a threshold adjustment to Range v2 or H3-FA. It tests continuation after expansion; H3-FA tests failed-auction reversal. No claim of edge or trade frequency is made.

## 2. Causal event definition — frozen initial specification

All features use only fully closed 15m candles available at the decision timestamp. CER-01 has no higher-timeframe context dependency in this version; this avoids introducing a second, loosely specified filter.

1. **Compression:** For each 15m decision candle, calculate ATR(14) using Wilder smoothing and the 20-bar Donchian width from the 20 candles immediately preceding the decision candle. Compression is present when the prior 20-bar high-low width divided by prior ATR(14) is at most 3.0. A compression episode begins on the first compressed observation after a non-compressed observation; consecutive compressed observations belong to that same episode.
2. **Expansion:** Within the next 8 closed 15m candles after the first observation of a compression episode, a candle must close at least 0.10 prior ATR beyond the relevant prior 20-bar Donchian boundary. The boundary is frozen from the 20 bars preceding the expansion candle. A wick-only break is not an event. Only the first qualifying expansion can belong to a compression episode.
3. **Retest:** Within the next 5 closed 15m candles after expansion, price must trade back to within 0.25 prior ATR of the broken boundary and close back on the breakout side of that boundary. The expansion candle cannot also be the retest candle.
4. **Direction:** Close above the upper boundary creates a LONG hypothesis; close below the lower boundary creates a SHORT hypothesis. The first valid retest after an expansion is the only event. Repeated touches or repeated compression observations associated with the same breakout are deduplicated.
5. **Invalidation:** No retest within 5 bars, a close back through the opposite side of the boundary, or missing/gapped data invalidates the episode. Invalidated episodes cannot be relabeled later.
6. **Entry:** Next contiguous 15m candle open after the retest candle closes. No fill at signal close.
7. **Initial risk geometry:** Stop is 0.5 ATR beyond the most extreme price recorded during the retest candle; target is fixed at 2.0R from the next-open entry. Reject non-positive or geometrically invalid risk.
8. **Resolution:** Maximum holding period is 32 closed 15m bars after entry. Stop-first when stop and target are both touched in one candle unless complete, timestamp-aligned 1m evidence proves order. Stop gaps fill at the worse bar open; target gaps do not receive favorable price improvement. Unresolved episodes are censored, not silently counted as wins/losses.

## 3. Frozen protocol and anti-leakage rules

- This document is the hypothesis definition, not evidence that the implementation is correct.
- Before any scored run, freeze the engine, test suite, source manifest, event rules, cost model, and hashes in a separate immutable preregistration record.
- Historical files previously inspected for Range v2/H3-FA are not independent validation or holdout for CER-01. They may be used only for code debugging and explicitly labeled exploratory diagnostics; no CER-01 performance claim may be based on them.
- Confirmatory evaluation uses only a prospective, untouched time window beginning after the code/configuration hashes and preregistration event have been persisted.
- The holdout is sealed for at least 90 calendar days and 100 resolved, non-overlapping events. If either condition is unmet, it remains sealed. If the event count is impractical, report a viability failure; do not lower the threshold.
- No parameter tuning, variant selection, event-definition changes, or outcome inspection during accumulation. Operational data-integrity checks are permitted but must not expose performance summaries.
- If the code, source contract, costs, or event definition changes after holdout start, invalidate that holdout for the changed version and preregister a new version with a new start.
- Use chronological event ordering and a purge/embargo at least equal to the 32-bar maximum holding horizon. No outcome may cross a partition boundary.
- Report all attempted events, invalidations, censored events, and NO_TRADE outcomes. Deduplicate by underlying breakout episode, not by parameter/config row.

## 4. Conservative cost and execution model

Costs are not currently verified. Gate.io public spot is the analysis data source, not a declared execution venue. Until the execution venue and account fee tier are evidenced, all cost scenarios must be labeled UNVERIFIED and cannot support an execution or Paper-performance claim.

Before simulation can be called cost-validated, capture and hash:
- Official fee schedule for the explicitly selected execution venue and account tier, including both entry and exit.
- Spread and order-book depth snapshots around candidate decision/entry times.
- A slippage model calibrated from timestamped executable depth or independently witnessed fills, with conservative market-impact assumptions.
- Funding only if the selected instrument is a funding-bearing derivative; use the official venue's historical funding records and exact position-side/time convention. For spot, record funding as NOT_APPLICABLE with evidence rather than inventing a charge.
- Conversion costs only where the actual quote/settlement currency requires conversion, using timestamped executable conversion rates and both-side costs.

Report gross and net R separately, and show cost sensitivity. Do not substitute assumed basis-point values for verified evidence. Missing or conflicting cost evidence fails closed.

## 5. Evaluation and rejection gates

Primary metrics: number of unique events, resolved/censored counts, net expectancy in R, median net R, profit factor, max drawdown in R, 95% CVaR, win-rate confidence interval, exposure time, and results by broad market regime. Report both event-level and aggregate evidence.

The hypothesis is rejected or remains inconclusive if:
- causal integrity, source identity, or event deduplication fails;
- fewer than 100 independent resolved holdout events are available after at least 90 days;
- verified cost evidence cannot be established for any claim labeled cost-validated;
- net expectancy is non-positive under verified conservative costs;
- results depend on favorable intrabar ordering, non-causal context, or a small number of clustered episodes.

Passing these gates does not authorize Mother selection, Paper, Live, or orders. It only permits a separate review for the next research stage.

## 6. Isolation and authority

CER-01 must run as an independent research engine and journal. It must not alter Range v2, H3-FA, Trend, Indicator, Mother, Confirmation, News, Risk, router, production Journal, Paper, Live, scheduler, or execution paths.

All authority flags remain false:
- candidate_generation_authorized = false
- mother_selection_eligible = false
- execution_enabled = false
- orders_placed = false

No merge, deployment, service activation, order placement, or production journal writes are part of this preregistration.

## 7. Immediate implementation gates

1. Verify existing shared OHLCV/ATR/Donchian/context utilities and reuse them rather than creating duplicate indicator code.
2. Implement the causal event detector and deterministic research-only JSONL journal in isolated modules.
3. Add tests for future leakage, candle gaps, boundary inclusivity, delayed retest, duplicate episode suppression, next-open entry, stop-first ambiguity, adverse stop gaps, censoring, and disabled authority.
4. Verify exact source manifest and obtain a fresh prospective closed-15m-candle stream. Do not treat old overlapping historical datasets as holdout.
5. Persist the immutable preregistration and hashes before the first holdout candle is scored.
6. Only after code tests pass and costs are evidenced, run conservative replay and holdout collection under the frozen protocol.

**Current decision:** CER-01 is a preregistered research proposal only. No engine implementation, scored result, holdout start, verified cost claim, candidate authority, or execution authority is implied.
