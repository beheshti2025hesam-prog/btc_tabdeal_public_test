# SDE Wave 02 — Reproducible Execution & Evaluation V2

**Status:** Research-only evaluation; no hypothesis accepted.
**Frozen inputs:** PR #719 registry and three preregistrations (2026-12-20).

## Reproduction

Run from repository root on the authorized research host:

```bash
python scripts/run_sde_wave02_research_v2.py --out evidence/sde_wave02_v2_run_YYYYMMDD --bootstrap 5000
```

The output directory must be new/empty. The runner refuses to overwrite an existing journal or result. Each JSONL ledger is hash-chained and verified immediately after writing.

## Pinned dependencies and data

- Regime policy: SDE-REGIME-02 V2; policy digest `fd7bb65c5264d6739b7ced53b80833a0b86b92568be65f324f1d7191937ebcb4`.
- Policy module SHA-256: `e8166509c6b5a3a0af027047378ec5b3edde88b16c69a6f666b8e8661efff0e2`.
- Data manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`.
- Data: Gate.io public Spot BTC_USDT 4h candles aggregated from the official 15m archive, 8,766 rows from 2021-01-01 through 2024-12-31. The runner reads exactly 8,766 lines and stops; it does not parse or read any 2025 candle row.
- Outcome evaluator: vendored exact shared HES evaluator SHA-256 `d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c`.

## Method

Three frozen hypotheses only: BULL 4h compression-expansion breakout; BEAR 4h compression-expansion breakdown; RANGE 4h value-area re-entry rotation. Rules are defined in the corresponding preregistration documents and are not retuned here. Entry is next contiguous 4h open. Stops are STOP_FIRST; one position at a time per hypothesis; split starts flat; max holding is 24 bars for Bull/Bear and 12 for Range. The profile uses 20 bins and candle quote-volume approximation, not true trade-level volume-at-price.

Primary cost stress is 32 bps round trip (11 bps fee + 5 bps slippage per side); 20/30/40/50 bps sensitivity is also recorded. All fee/slippage assumptions remain **UNVERIFIED** and `net_performance_eligible=false`. The bootstrap resamples intact UTC calendar-month clusters, uses the plus-one empirical p-value correction, and applies Holm-Bonferroni across the three preregistered hypotheses. Underpowered cohorts are explicitly `INSUFFICIENT_EVIDENCE`.

Every in-split candle produces a SIGNAL or NO_TRADE/REJECTED event. Candidates also receive ENTRY and RESOLVED/CENSORED events, or OVERLAP_EXCLUDED. Every event carries preregistration, evaluator, manifest, regime-policy and candle-slice hashes; the ledger has a SHA-256 event chain.

## Reproduction result (32 bps assumed, not verified)

| Split | Hypothesis | Candidates | Resolved | Net win rate | Mean net R | Net PF | Decision |
|---|---|---:|---:|---:|---:|---:|---|
| 2021–2023 | BULL-VOLATILITY-01 | 12 | 10 | 40.00% | +0.1873 | 1.419 | Insufficient evidence |
| 2021–2023 | BEAR-VOLATILITY-01 | 15 | 15 | 20.00% | -0.1634 | 0.701 | Reject |
| 2021–2023 | RANGE-VOLUME-PROFILE-01 | 83 | 72 | 51.39% | -0.1313 | 0.706 | Reject |
| 2024 exploratory | BULL-VOLATILITY-01 | 6 | 5 | 40.00% | -0.2664 | 0.614 | Reject |
| 2024 exploratory | BEAR-VOLATILITY-01 | 3 | 3 | 100.00% | +0.9423 | INF | Insufficient evidence |
| 2024 exploratory | RANGE-VOLUME-PROFILE-01 | 14 | 14 | 57.14% | -0.3149 | 0.443 | Reject |

No hypothesis meets the preregistered 100 resolved-position minimum in both splits. No hypothesis is accepted. The 2024 100% Bear win rate is only 3 trades and is not evidence of a stable edge. Bull's development result does not replicate in 2024. Range is net-negative after assumed costs in both splits. Bear is net-negative in development; its tiny 2024 sample cannot reverse that result.

## Journal lifecycle and independent audit (V1)

The runner executes regimes in the required sequence: both BULL splits first, then both BEAR splits, then both RANGE splits. Holm-Bonferroni acceptance gates are calculated only after all three families have completed both splits. The runner writes each of the six split/hypothesis journals in nondecreasing event-time order:
- SIGNAL / NO_TRADE / REJECTED: decision `signal_time`.
- ENTRY / OVERLAP_EXCLUDED: candidate `entry_timestamp`.
- RESOLVED / CENSORED: outcome `exit_timestamp`.

Each journal ends with exactly one hash-chained `RUN_COMPLETED` terminal event. It records the completed market-event count, per-type counts, final market-event time, and UTC completion timestamp. The runner refuses to write a journal if its in-memory event order is invalid.

After a run, independently audit all six journals (this verifier recomputes every SHA-256 event hash without importing the runner):

```bash
python scripts/audit_sde_wave02_journals_v1.py evidence/sde_wave02_v2_run_YYYYMMDD
```

Acceptance requires all six expected journals, valid previous-hash links and event hashes, monotonic event-time ordering, exactly one final `RUN_COMPLETED` record per journal, and a matching completed market-event count. A successful pytest/CI run alone is not evidence that the full historical run completed; the six output journals must pass this independent audit.

## Scope and authority

2025 remains sealed because no hypothesis passed both earlier split gates. No strategy is promoted to production; no Mother authority, Risk Gate, Journal production, Paper activation, execution, deployment, merge to main, or orders are authorized.
