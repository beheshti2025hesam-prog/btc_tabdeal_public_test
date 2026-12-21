# SDE-06A Post-Run Report V1 — 2026-12-21

## Decision

**ROBUST ACTIVITY/VOLATILITY SEASONALITY SUPPORTED — descriptive evidence only.**

This audit found stable time-of-day and weekday/weekend differences in Gate.io BTC_USDT perpetual activity and realized variance. It did not test directional alpha, strategy win rate, true liquidity, or execution costs. It produced no trade candidates and consumes no confirmatory SDE strategy slot.

## Frozen data and method

- Gate.io BTC_USDT USDT perpetual, 5-minute OHLCV, 2023-01-01 through 2024-12-31 UTC only.
- 210,527 futures 5m rows; futures file SHA-256 782e7c8a42370f835213069d0e190a227adaf432350fb470c7809fec9ab781c7.
- Normalized-data manifest SHA-256 bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a.
- Preregistration SHA-256 0da4e11f33a2c456502931a2d7b23789163178689c39876773e0b0774172787b.
- 729 complete UTC days; 2 excluded days; 103 complete week blocks; 3 excluded weeks.
- 2023: 51 weekly blocks. 2024: 52 weekly blocks.
- Four fixed primary contrasts; 5,000 week-block bootstrap resamples; 20,000 sign-flip permutations; Holm correction across all four tests.
- Historical 2025–2026 data was not read. No SDE-05 trade outcomes or directional return signs were used.

## Primary results

All four primary tests passed the preregistered stability rule: Holm-adjusted p = 0.00019999, week-block 95% confidence interval excludes zero, and direction agrees in 2023 and 2024.

| Predeclared contrast | Mean effect | Week-block 95% CI | Holm p |
|---|---:|---:|---:|
| 16:00–17:00 UTC volume share vs average other hour | +1.963 percentage points | +1.642 to +2.286 pp | 0.00020 |
| 16:00–17:00 UTC realized-variance share vs average other hour | +1.849 percentage points | +1.466 to +2.280 pp | 0.00020 |
| Weekend vs weekday daily volume, log ratio | -0.7716 | -0.8433 to -0.6971 | 0.00020 |
| Weekend vs weekday daily realized variance, log ratio | -1.1278 | -1.2613 to -0.9851 | 0.00020 |

### Interpretable effect sizes

- The 16:00–17:00 UTC hour accounted for 6.024% of daily volume versus 4.086% for the average other hour: **47.4% higher**.
- The same hour accounted for 5.913% of daily realized variance versus 4.091% for the average other hour: **44.6% higher**.
- Weekend daily volume was about **46.2% of weekday volume** (about 53.8% lower).
- Weekend daily realized variance was about **32.4% of weekday realized variance** (about 67.6% lower).

### Important restraint

The descriptive 24-hour profile's largest point estimate was 14:00 UTC for both volume and realized variance, not 16:00 UTC. The preregistered 16:00–17:00 contrast was nevertheless materially above the other-hour average and passed the fixed test. The 14:00 observation is exploratory only; it is not being promoted into a new filter or hypothesis after looking at the profile.

## What this does and does not mean

- It supports a stable **activity/volatility timing effect** on this Gate.io perpetual dataset.
- It does not show that 16:00–17:00 produces more winning trades, higher expected return, or a 90% win rate.
- It does not prove that the same pattern exists on Tabdeal.
- The OHLCV range-per-volume field is only an unvalidated proxy. No bid/ask spread, order-book depth, or actual market impact was measured.
- Higher realized variance may increase opportunity and risk simultaneously; it is not automatically a favorable entry window.
- Lower weekend activity may reduce opportunity count; it is not proof that weekend signals lose more often.

## Next research gate

Before a session-aware trading hypothesis is written, verify whether the activity pattern transfers to Tabdeal using source-bound, read-only market observations and exact-scope cost evidence. The two existing Tabdeal depth snapshots are insufficient to establish an intraday/weekend distribution. Do not hardcode a session filter into Mother or any strategy from this descriptive audit alone.

A later strategy must have its own frozen entry/exit rule, candidate journal, costs, non-overlap accounting, and unseen prospective validation. No parameter tuning or strategy scoring was performed in SDE-06A.

## Reproducibility and safety

- Machine report SHA-256: 77f5660961586fb6c5b1db574bc8f49e177fe96539fe840072c14ab6f991e829.
- The report and four CSV artifacts are hash-bound by artifact_manifest.json and independently checked by the SDE-06 verifier.
- strategy_scored=false; candidate_generated=false; sde_confirmatory_hypothesis_slot_consumed=false; true_liquidity_measured=false.
- No Mother/Paper/Risk Gate integration, deployment, account writes, leverage changes, or orders.
