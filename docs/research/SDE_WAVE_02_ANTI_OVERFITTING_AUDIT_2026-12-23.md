# SDE Wave02 — Independent Anti-Overfitting Audit

**Date:** 2026-12-23  
**Audit status:** PASS FOR INTEGRITY ONLY — NO HYPOTHESIS ACCEPTED  
**Source run head:** \`7bf92a37e52c97f6da49af07ea0b2692574fb3cf\`  
**Audit artifact:** \`evidence/sde_wave02_anti_overfit_audit_20261223/SDE_WAVE_02_ANTI_OVERFITTING_AUDIT_V1.json\`

## Scope and method

This is a second, read-only audit of the frozen Wave02 results. It does not rerun the evaluator, change parameters, append to the six source journals, open raw market candles, open the source data manifest, or access the sealed 2025 holdout.

The independent script \`scripts/audit_sde_wave02_overfitting_v1.py\`:

1. Recomputes SHA-256 and byte size for the original six event journals, result report and structural-audit report against the frozen evidence manifest.
2. Verifies the pinned run source at \`7bf92a37...\`, including the exact 8,766-row read loop, the pre-2025 timestamp guard, 4h timeframe, split boundaries, next-bar entry bound, decision slice with no future rows, and outcome slice bounded by each split.
3. Re-hashes the hypothesis registry, causal regime policy module and all three preregistration documents; confirms the per-cohort preregistration hashes are identical to the hashes carried by the frozen run.
4. Checks all six journals for candidate lifecycle, signal/entry/exit chronology, overlap exclusions, split boundaries, provenance, authority fences and the 2025 seal.
5. Independently recomputes gross/net R aggregates for all six cohorts and all five cost scenarios from the event-level journals, then compares them with the frozen result report.
6. Verifies cost-scenario monotonicity and that the 32 bps primary assumption remains explicitly unverified and non-performance-eligible.

**Result: 42/42 audit checks passed.** The five focused unit tests for the audit helpers also passed. The audit overlay is stored separately; the original evidence manifest and six immutable journals were not modified.

## Frozen split contract and 2025 seal

| Split | Open-time interval | Role |
|---|---|---|
| Development | 2021-01-01 inclusive to 2024-01-01 exclusive | DEVELOPMENT |
| 2024 | 2024-01-01 inclusive to 2025-01-01 exclusive | EXPLORATORY only |

The audit verified:
- Exactly 8,766 4h rows are declared for the 2021–2024 run; the pinned source reads exactly that many lines and rejects candle open-times at or beyond 2025-01-01.
- Candidate entries remain inside their own split. Outcome candles are truncated at the split boundary.
- The development RANGE cohort has one exit timestamp at 2024-01-01 00:00 UTC, but its exit candle opened at 2023-12-31 20:00 UTC. It is the close of the final development candle, not a read of a 2024 candle.
- The six terminal \`NO_TRADE\` markers at split-end timestamps are closes of the final in-split candle (open time = split end minus four hours), with no candidate ID or candidate record. The 2025-01-01 marker is therefore the close of the final 2024 candle, not a 2025 row.
- No candidate entry, outcome candle, or source row crosses into 2025. \`rows_2025_read=false\` and \`final_2025_authorized=false\` remain intact.

The audit itself did not open the raw candle file, source data manifest, external evaluator dependency, or any 2025 data. The source data manifest and external evaluator hashes are recorded and cross-bound to the run, but their underlying files were not reopened during this audit.

## Independent lifecycle and aggregate results

Across the six frozen journals:

- 26,154 per-bar NO_TRADE observations
- 133 signals
- 119 entries and 119 resolved outcomes
- 14 overlap-excluded candidates
- 11 rejected events
- 0 censored outcomes

These are counts for these three specific historical research hypotheses, not a measure of Mother’s total opportunity generation or live trading frequency.

### Primary 32 bps unverified sensitivity

| Hypothesis | Split | Resolved N | Mean gross R | Mean net R | Net PF | Net win rate |
|---|---|---:|---:|---:|---:|---:|
| BULL | 2021–2023 development | 10 | 0.255 | 0.187 | 1.419 | 40.0% |
| BULL | 2024 exploratory | 5 | -0.144 | -0.266 | 0.614 | 40.0% |
| BEAR | 2021–2023 development | 15 | -0.086 | -0.163 | 0.701 | 20.0% |
| BEAR | 2024 exploratory | 3 | 1.006 | 0.942 | INF | 100.0% |
| RANGE | 2021–2023 development | 72 | 0.119 | -0.131 | 0.706 | 51.4% |
| RANGE | 2024 exploratory | 14 | -0.083 | -0.315 | 0.443 | 57.1% |

All six cohorts have fewer than the preregistered 100 resolved outcomes. All month-block bootstrap results remain \`INSUFFICIENT_EVIDENCE\`; confidence intervals and one-sided p-values are unavailable. Holm-adjusted p=1.0 is the conservative no-p-value fallback, not a measured significant p-value. Every cohort and every scenario remains \`accepted_in_split=false\`.

### Anti-overfitting interpretation

- **BULL:** positive development mean does not replicate in the 2024 exploratory sample; the exploratory net mean is negative.
- **BEAR:** development is negative. The 2024 result is 3 wins from 3 trades, but its Wilson 95% interval is approximately 43.9%–100%; this is far too small to establish an edge.
- **RANGE:** net expectancy and net profit factor are negative in both splits. Positive development gross expectancy is erased by the modeled costs.

No hypothesis is accepted. No threshold, regime filter, stop/target, horizon, or cost scenario is selected or tuned from these outcomes. The 2024 split is exploratory, not a final untouched out-of-sample validation.

## Cost and execution-scope boundary

The five frozen sensitivity cases are 20, 30, 32, 40 and 50 bps round trip. The 32 bps case remains the primary unverified assumption. The audit independently confirmed that gross R is unchanged across scenarios and net R declines monotonically as modeled costs rise.

Every resolved outcome is explicitly labeled \`GATE_IO_SPOT_REFERENCE\` / \`BTC_USDT\` / \`SPOT\`; fee rate, slippage and funding model are unverified; \`net_performance_eligible=false\`.

The expected HES execution scope remains **Tabdeal Perpetual Futures BTC_USDT**. The Wave02 reference-price outcomes do not establish Tabdeal execution costs or realized net performance. No account-specific fee rate, matched-fill slippage or realized funding cashflow was verified. The independent audit therefore confirms the cost fence; it does not certify profitability.

## Provenance anchors

- Evidence manifest SHA-256: \`91eabb8bdb1ca94489304fe746b5cbd66cbfc64620c534ec439403e0104cbefb\`
- Run head: \`7bf92a37e52c97f6da49af07ea0b2692574fb3cf\`
- Run evaluator script SHA-256: \`c68d72eaff000211ed79322c50f5b3e430172cf7a0f0748ee4aa2b9c51442c42\`
- Source data manifest SHA-256 recorded by the run: \`62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab\`
- Registry SHA-256: \`b184674333755405c599ce6d8936f60517d2999eede8cd553a405640a49037c6\`
- Policy module SHA-256: \`e8166509c6b5a3a0af027047378ec5b3edde88b16c69a6f666b8e8661efff0e2\`
- Policy SHA-256: \`fd7bb65c5264d6739b7ced53b80833a0b86b92568be65f324f1d7191937ebcb4\`
- External historical evaluator SHA-256 recorded by the run: \`d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c\`

## Decision and next step

**Decision:** accept the audit as a successful integrity and anti-overfitting-control review only. Do not accept any Wave02 hypothesis, claim statistical significance, or promote the outputs to Mother/Blackbox decision or execution authority.

The next SDE implementation priority remains the existing shared SDE→Blackbox replay bridge. Cost evidence collection continues separately under PR #747; the Gate.io public-book series does not change this frozen Wave02 result or its execution-scope limitation.

No 2025 read, strategy-rule change, production Journal append, Blackbox production append, deployment, scheduler activation, Paper/Live activation, or order action occurred.
