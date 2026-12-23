# SDE Wave 02 — Run Completion Checkpoint (2026-12-23)

**Status:** Six research cycles completed; independent evidence audit passed. No strategy accepted.

## Execution

- Repository: `beheshti2025hesam-prog/btc_tabdeal_public_test`
- Research branch / draft PR: `research/sde-wave02-run-completion-audit-v1-20261223` / #741
- Evaluator code head used for the run: `7bf92a37e52c97f6da49af07ea0b2692574fb3cf`
- Isolated VPS worktree: `/opt/hes-trade-agent/.worktrees/sde-wave02-run-completion-audit-v1-20261223`
- Command: `python scripts/run_sde_wave02_research_v2.py --out evidence/sde_wave02_v2_run_20261223 --bootstrap 5000`
- Source data manifest SHA-256: `62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab`
- Exactly 8,766 closed 4h rows from 2021–2024 were read. `rows_2025_read=false`; 2025 remains sealed.

## Required cycle order

1. BULL development 2021–2023 — global sequence 1
2. BULL exploratory 2024 — global sequence 2
3. BEAR development 2021–2023 — global sequence 3
4. BEAR exploratory 2024 — global sequence 4
5. RANGE development 2021–2023 — global sequence 5
6. RANGE exploratory 2024 — global sequence 6

Each journal ends with exactly one hash-chained `RUN_COMPLETED` record. Its terminal marker binds to the final market-event hash and records counts, sequence metadata and the sealed holdout state.

## Independent audit

Audit command:

```bash
python scripts/audit_sde_wave02_journals_v1.py evidence/sde_wave02_v2_run_20261223
```

**Result:** `all_passed=true`; 6 journals audited, 0 failed.

All six passed:
- SHA-256 event hashes and previous-hash links
- Monotonic event-time ordering
- Exactly one terminal `RUN_COMPLETED`
- Completion event count and per-type counts
- Terminal marker's reference to the final market-event hash
- Global BULL → BEAR → RANGE sequence and split order
- 2025 holdout seal

Evidence is archived in `evidence/sde_wave02_v2_run_20261223/`: six JSONL journals, results JSON, independent audit JSON and SHA-256 evidence manifest. Evidence manifest SHA-256: `91eabb8bdb1ca94489304fe746b5cbd66cbfc64620c534ec439403e0104cbefb`.

## Performance acceptance and authority

All three hypotheses remain `NOT_ACCEPTED`. No result is promoted as a proven edge:
- Minimum resolved sample of 100 per split was not met.
- Bootstrap evidence remains insufficient for the cohorts.
- Fee and slippage assumptions remain unverified.
- `final_2025_authorized=false`.

Research-only. No merge to main, deployment, Mother authority change, Risk Gate change, Paper activation, execution or orders.
