# LSR-01 Wick Sweep Reversal V1 — Results

**Decision: REJECT. Research only. 2025 was not opened or scored.**

## Frozen hypothesis

A 15m wick-only sweep of the previous 20-bar high/low, followed by a close back inside the prior range and a reversal-coloured candle. Entry at the next contiguous 15m open; stop beyond the signal wick by 0.10 × Wilder ATR(14); fixed 2R target; 32-bar maximum hold; one position at a time; STOP_FIRST. No volume, trend, news, or confirmation filters.

The preregistration SHA-256 is `b2df1b32ed5eb1ad66fb4e7a8a206b95ae095b0bb83e111f00db4f8428d9ae29`. Evaluator SHA-256 is `df983ec6ba623539a527e22f9c6ede6cc41eafc7e2779d6100a2c635f04b40f2`.

## Results at 32 bps round-trip stress

| Split | Resolved | Mean gross R | Mean net R | Net PF | Net 95% month-block CI |
|---|---:|---:|---:|---:|---:|
| 2021–2023 development | 3,959 | -0.0211 | -1.0770 | 0.237 | [-1.296, -0.879] |
| 2024 exploratory | 1,494 | +0.0158 | -1.1312 | 0.206 | [-1.261, -1.014] |

Both directions were well represented in both splits. Both splits fail positive net expectancy, PF > 1, and positive lower confidence bound. The hypothesis is rejected; no 2025 final check is permitted.

## Root cause

- The gross edge is effectively absent: -0.021R in development and only +0.016R in 2024.
- Median stop distance is only 44.7 bps in development and 35.3 bps in 2024.
- The unverified 32 bps round-trip stress assumption therefore creates mean cost drag of 1.056R and 1.147R respectively.
- Median cost drag is 0.716R and 0.907R respectively.
- Net PF collapses to 0.237 / 0.206. This is not a sample-size problem; it is a weak gross setup combined with very small stop geometry relative to assumed costs.

Do not widen stops, change lookback, alter target, or add filters to rescue this frozen hypothesis. That would be a new hypothesis requiring a new preregistration and independent sample.

## Audit and limitations

- 140,256 15m bars were read, exactly the 2021–2024 prefix; 2025 candle records were not read or scored.
- 140,214 per-bar event records were written to the append-only VPS ledger:
  `/opt/hes-trade-agent/data/research/lsr01_wick_sweep_reversal_v1/results.events.jsonl`
- Ledger SHA-256: `a356c3062bc30c8caed4101dd020a4260549ad0c98388d8b49864bc4fe6935ff`.
- Dataset manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- 32 bps is an unverified stress assumption, not measured Tabdeal fees/slippage. Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history; funding/borrow is omitted.
- OHLC cannot prove intrabar fill order; STOP_FIRST is conservative.
- The preregistration was frozen and hashed on the VPS before evaluation; the GitHub PR publication follows the evaluation, so GitHub itself is not a pre-score timestamp authority.

## Safety

No production strategy, Mother, Risk Gate, Journal, execution configuration, paper activation, deployment, or live orders changed. No 2025 scoring, merge to main, or promotion.
