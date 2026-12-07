# Range Structural Regime v3 — Development Preregistration

**Frozen before replay:** 2026-12-06  
**Protocol:** hes-market-structure-regime-policy-v3-research.0.1.0  
**Purpose:** classifier coverage and causal-integrity development check only  
**Status:** exploratory; not accepted; no Validation

## Hypothesis

Policy v2 receives untimestamped directional BOS/CHOCH event names. Its “last three directional events” can therefore veto a later contracting structure even when those events belong to an earlier market-structure episode.

The v3 research hypothesis scopes a directional break to the current contraction episode rather than list recency.

## Frozen classification rule

1. Use the same confirmed 15m swing extraction and same-kind HH/HL/LH/LL labels as the existing Mother pipeline.
2. Use the latest eight labeled swings, with at least two high labels and two low labels.
3. Preserve directional classification exactly:
   - latest high HH + latest low HL → UPTREND
   - latest high LH + latest low LL → DOWNTREND
4. A possible RANGE requires latest high LH + latest low HL.
5. Define contraction episode start as the earlier timestamp of the latest LH high pivot and latest HL low pivot.
6. A directional BOS/CHOCH whose reference swing timestamp is at or after that episode start blocks RANGE.
7. A directional BOS/CHOCH strictly before that episode start belongs to the prior structure episode and does not veto the current contraction.
8. Insufficient, malformed, or future-dated evidence fails closed to UNKNOWN/error.

No new numeric thresholds are introduced. No Range v2 entry filters, costs, Confirmation checks, or Risk rules are changed.

## Independent historical development dataset

- Source: Gate.io public Spot, BTC_USDT.
- Archive: gateio_btcusdt_90d_20261104.
- Use only closed candles with close_time strictly before 2026-11-01 00:00:00 UTC.
- Exclude all candles at or after the cutoff from every timeframe.
- Require contiguous 15m/1h/4h source series and at least 220 closed candles in each timeframe before a snapshot is evaluated.
- This interval does not overlap the 2026-11-01 onward forward-shadow sample used to discover the v3 hypothesis.

The dataset is historical and precedes hypothesis discovery. It is an independent development diagnostic, not a forward chronological validation set and not a profitability test.

## Frozen outputs

Report only:
- number of eligible snapshots;
- v2 and v3 regime coverage;
- v2→v3 transition counts;
- number of contracting LH/HL pairs;
- how many are blocked by a directional event inside the current episode;
- age bins for the latest directional event on contracting-pair snapshots;
- source hashes and exact used time ranges.

Do not optimize the episode boundary, change the eight-label window, or tune any entry/exit parameter based on the results.

## Acceptance boundary

A result may justify a separate preregistration for a future forward holdout. It cannot itself authorize Mother integration, Paper/Live activation, strategy candidates, orders, or Validation. Profitability, trade frequency, win rate, and risk-adjusted return are outside this audit.
