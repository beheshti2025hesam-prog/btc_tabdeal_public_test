# SDE Regime Labeler 01 — Frozen Policy V1

**Status:** Implemented as isolated research utility; no strategy outcome has been scored with it.
**Freeze date:** 2026-12-20 UTC.
**Module:** `research/sde_causal_regime_labeler_v1.py`

## Purpose and boundary

Provide deterministic, causal labels for research segmentation only. This module is not imported by production strategy, Mother, Risk Gate, Paper, or execution paths. It grants no candidate or decision authority.

## Input contract

- Gate.io Spot BTC_USDT closed OHLCV bars.
- Default interval: 15 minutes (900 seconds).
- Input must already be strictly chronological, unique, gap-free, and marked `closed=true`.
- Positive finite OHLC values and valid candle geometry are mandatory.
- The module rejects gaps, duplicate/out-of-order bars, open candles, invalid geometry and non-finite prices; it does not silently sort or repair data.

## Frozen causal rule

At each decision timestamp, use exactly the trailing 96 closed 15m candles ending at the current candle. No centered windows, future bars, future-derived values, or same-candle future information are used.

Let (C_0,ldots,C_{95}) be closes in that trailing window:

- Net return: (R=C_{95}/C_0-1).
- Path length: (P=sum_{i=1}^{95}|C_i-C_{i-1}|).
- Efficiency ratio: (ER=|C_{95}-C_0|/P), or zero if (P=0).

Frozen thresholds:
- **BULL:** (R ge 1.5%) and (ER ge 0.35).
- **BEAR:** (R le -1.5%) and (ER ge 0.35).
- **RANGE:** (|R| le 0.75%) and (ER le 0.25).
- **TRANSITION:** all other fully warmed-up observations.
- **INSUFFICIENT_DATA:** fewer than 96 bars are available.

TRANSITION is intentional; the classifier must not force ambiguous observations into Bull/Bear/Range. Strategy performance must be reported separately for each label, and no family is required to trade every label.

## Known limitations

- The thresholds are a transparent research convention, not a proven optimal market-regime model.
- The 24-hour trailing window can lag abrupt transitions.
- Price-only labels do not model order-book liquidity, funding, or venue-specific derivatives basis.
- The current policy uses close-to-close path efficiency and does not incorporate volume or ATR. Those may be studied only as separately preregistered alternatives, not silently added to this frozen version.
- Labels are not proof of an economically tradable regime and must not be tuned to maximize any strategy's win rate.

## Tests

Unit tests cover warm-up, Bull/Bear/Range classification, transition handling, causal prefix invariance (appending future candles cannot change prior labels), timestamp continuity, candle closure, OHLC validity, finite values, and research-only authority flags.

## Safety

Research only. No production imports, Mother or Risk Gate changes, candidate generation, Journal mutation, Paper activation, leverage claims, deployment, merge to main, or orders. The 2021–2024 historical period remains discovery/development data, not pristine out-of-sample validation.
