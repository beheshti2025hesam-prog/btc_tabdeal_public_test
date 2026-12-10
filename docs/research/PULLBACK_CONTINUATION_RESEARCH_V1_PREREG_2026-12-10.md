# Pullback Continuation Research V1 — Preregistration

**Status:** DRAFT / RESEARCH ONLY / NOT DEPLOYED  
**Parent:** Issue #576 — strategy-family coverage  
**Dependency:** PR #577 diagnostic sidecar  
**Family version:** `hes-indicator-strategy-family-v1.1.0`  
**Variant:** `pullback_continuation`

## Purpose and boundary

The current indicator family has Trend Confirmation, Momentum Breakout and Range Mean Reversion, but no pullback-continuation hypothesis. The 24-hour coverage diagnostic showed zero candidates in the existing variants and 15m UNKNOWN/TRANSITION blocks in a portion of the sample.

This adds one separately identified pullback-continuation hypothesis to the research-only indicator observer. It does **not** loosen the existing Trend Confirmation, Momentum Breakout or Range gates. It does **not** enter the Mother candidate-selection path, Confirmation, Risk Gate or execution path. It cannot authorize a candidate, bypass a gate, create a position on an exchange, or place an order.

The present implementation is a research observer for the canonical Gate.io Public Spot BTC_USDT feed. The rules themselves use the universal 15m/1h/4h indicator snapshot contract; cross-market portability is not yet demonstrated.

## Frozen candidate rules

All inputs must be closed candles, with at least 220 closed candles available for each timeframe. Signal timeframe is 15m; 1h and 4h are context. No current/future higher-timeframe candle may be used.

A LONG research candidate requires every condition below:

1. 1h regime is BULLISH.
2. 4h regime is BULLISH or TRANSITION; BEARISH, RANGE and UNKNOWN reject.
3. 15m regime is BULLISH or TRANSITION; BEARISH, RANGE and UNKNOWN reject.
4. EMA20 is strictly above EMA50.
5. The closed 15m close is inclusively inside the EMA20–EMA50 band: `EMA50 <= close <= EMA20`.
6. ADX(14) is at least 20.
7. +DI is strictly above -DI.
8. MACD histogram is strictly positive.
9. RSI(14) is inclusively between 45 and 60.

A SHORT research candidate requires every condition below:

1. 1h regime is BEARISH.
2. 4h regime is BEARISH or TRANSITION; BULLISH, RANGE and UNKNOWN reject.
3. 15m regime is BEARISH or TRANSITION; BULLISH, RANGE and UNKNOWN reject.
4. EMA20 is strictly below EMA50.
5. The closed 15m close is inclusively inside the EMA20–EMA50 band: `EMA20 <= close <= EMA50`.
6. ADX(14) is at least 20.
7. -DI is strictly above +DI.
8. MACD histogram is strictly negative.
9. RSI(14) is inclusively between 40 and 55.

Missing, invalid or non-finite required inputs fail closed. No partial score, weighted vote or fallback condition can replace a failed predicate.

## Frozen paper-evaluation semantics

- Entry reference: first available 1m open after the qualifying closed 15m signal candle.
- Stop distance: 1.5 × 15m ATR(14).
- Target distance: 3.0 × stop distance (3R).
- If stop and target are both touched in one 1m candle, resolve stop first.
- A gap through the stop resolves at the adverse 1m open.
- Maximum holding period: 1,440 one-minute bars; then time exit under the existing observer semantics.
- At most one active research position per variant under the existing forward-paper observer state.
- Only closed 1m bars may resolve outcomes. Higher-timeframe snapshots are as-of the 15m signal close.

The existing 20 bps round-trip cost field is an **assumption**, not verified venue cost evidence. Any results using it remain assumption-based and performance-ineligible.

## Research and authority constraints

Every candidate/outcome must retain:

- `research_only=true`
- `candidate_generation_authorized=false`
- `mother_selection_eligible=false`
- `decision_authority=false`
- `risk_gate_bypass=false`
- `execution_enabled=false`
- `orders_placed=false`
- `performance_eligible=false`
- `training_label_eligible=false`

The variant is visible in diagnostic output and `research_families.pullback_continuation`, but excluded from the Mother candidate list. A future promotion requires a separate reviewed change that routes it through the normal Mother → Confirmation → Risk Gate chain. No direct path from this research observer to orders is permitted.

## Evaluation protocol

The prospective holdout has **not started**. It begins only after an explicitly approved deployment/activation of this research-only observer. The holdout is 30 consecutive calendar days from that verified activation timestamp. If fewer than 20 resolved candidate outcomes exist, extend the observation period without changing the rules.

Record, including NO_TRADE and missed opportunities:

- eligible and rejected candidates by direction and reason;
- candidate frequency per day;
- resolved, unresolved and time-exit counts;
- win rate, average R, gross and net expectancy, profit factor and maximum drawdown;
- holding-time distribution and stop/target/gap outcomes;
- actual fees, spread and slippage where independently measurable;
- comparison against existing Trend Confirmation, Momentum Breakout, Range V2 and a no-trade baseline.

Do not tune thresholds, select a better sub-window, discard inconvenient outcomes, or reuse the holdout for parameter selection. Any rule change creates a new family version and a new prospective holdout.

## Promotion / rejection gates

Promotion is not automatic. Before any Mother selection eligibility is considered, require:

1. At least 20 resolved prospective outcomes; otherwise extend the holdout.
2. Independently verified fees, spread and slippage; assumption-only economics cannot pass.
3. Positive net expectancy after verified costs, with drawdown and tail-loss behavior inside the project's predeclared risk budget.
4. Reproducible event-level evidence, complete outcome journal and no look-ahead/data-gap defects.
5. Comparison against existing families and the no-trade baseline, including missed-trade analysis.
6. Independent review and a separate explicit approval for routing through Mother Confirmation and Risk Gate.

Failure to meet these conditions means remain research-only or reject the hypothesis. No target win rate is prescribed and no candidate-yield target justifies weakening the predicates.

## Current implementation state

The code and tests in this PR only add the frozen research hypothesis, diagnostics and forward-paper observation. No deployment, service restart, release-pointer change, Paper/Live authority increase, production Journal write or order activation is included.
