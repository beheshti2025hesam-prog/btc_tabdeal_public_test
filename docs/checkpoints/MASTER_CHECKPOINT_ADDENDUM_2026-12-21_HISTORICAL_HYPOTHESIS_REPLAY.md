# Master Checkpoint Addendum — Historical Hypothesis Replay — 2026-12-21

## Owner decision

SDE and Blackbox must test and simulate their hypotheses and discoveries on the suitable historical market datasets already held by HES, as early as practical. This is now a durable HES project-DNA and P0 roadmap requirement, not merely a conversational preference.

## Why this matters

The goal is to shorten the research feedback loop and avoid spending time waiting for live/Paper samples when useful historical data already exists. The system should rapidly reject weak hypotheses, diagnose failure modes and prioritize promising hypotheses for rigorous independent validation. This does not justify relaxing risk, statistical or economic evidence standards.

## Current evidence baseline

- SDE Wave 02 used Gate.io Public Spot BTC_USDT 4h history: 8,766 closed rows from 2021-01-01 through 2024-12-31.
- 2021–2023 is the development split; 2024 is exploratory and has already been read, so it is not an untouched final holdout.
- No Wave 02 hypothesis was accepted. Samples were below the preregistered 100 resolved-position minimum and fee/slippage assumptions remain unverified.
- 2025 remains sealed, unread and unauthorized. Do not inspect or use those rows absent separate explicit authorization and revised preregistration.
- Other historical archives/timeframes must be independently inventoried for integrity and provenance before use.

## Required SDE / Blackbox loop

1. Discover a causal hypothesis and freeze its definition, scope and provenance.
2. Run a deterministic historical replay on authorized history immediately; no hypothesis should remain only in a registry or memory.
3. Preserve every window, NO_TRADE, rejection reason, candidate, entry, exit, overlap, censoring and data-quality exclusion.
4. Use next-bar execution, chronological split boundaries, purging/embargo, state resets, multiple-testing correction and no future-data leakage.
5. Screen all discoveries cheaply; reserve bootstrap and expensive statistics for survivors.
6. Report cost sensitivity, verified/unverified cost status, baseline, sample size, uncertainty, drawdown, tail behavior, regime/time-period results and hashes.
7. Keep historical simulation, SDE research, Blackbox FAMILY_RESEARCH, Paper outcomes and independent OOS evidence as separate classes.
8. Only frozen/preregistered hypotheses with adequate independent chronological OOS evidence, verified costs and existing tournament gates may advance. No Mother/Risk/Confirmation bypass, candidate authority, training, activation, deployment or orders.

## P0 next implementation

Build a shared research-only historical replay queue/runner for SDE and Blackbox. It must inventory authorized local datasets, accept frozen discoveries including Range motifs, execute deterministic simulations, write idempotent hash-verifiable experiment ledgers/reports, retain all NO_TRADE/rejections and route only qualified evidence to preregistration/tournament.

## Durable documentation

- `docs/research/HISTORICAL_HYPOTHESIS_REPLAY_SIMULATION_PROTOCOL_V1_2026-12-21.md`
- `docs/HES_DNA_AND_ROADMAP.md`
- `docs/PROJECT_DNA.md`
- `docs/strategy/blackbox_learning_cycle_and_tournament_v1.md`
- `docs/research/SDE_BLACKBOX_EXPERIENCE_BRIDGE_V1_2026-12-21.md`

## Safety boundary

This addendum records a research requirement only. It does not authorize reading 2025, production/VPS changes, merging to main, deployment, Paper/Live activation, strategy policy changes, orders or capital mutation.



## Read-only VPS dataset inventory — 2026-12-21

A read-only inventory of the current canonical Gate.io forward candle files on HES VPS found:
- 1m: 39,526 closed rows, 2026-11-24 through 2026-12-21.
- 15m: 4,853 rows, 2026-11-01 through 2026-12-21.
- 1h: 1,899 rows, 2026-10-24 through 2026-12-21.
- 4h: 849 rows, 2026-10-24 through 2026-12-21.

These current forward files are useful for short-window replay/integration checks but do not by themselves provide multiple years of history. The known multi-year research baseline remains the separate SDE Gate.io 4h archive for 2021–2024 described above. No 2025 row was read, parsed, hashed or sampled during this inventory. No data or service was modified.


## Implementation status — 2026-12-21

Draft PR #739 now contains the shared replay core plus concrete SDE Wave02 and Blackbox Range v2 adapters. Exact-head focused CI passed: 22 tests in 0.20s; Python compilation passed. The implementation is research-only and does not alter Mother, Confirmation, Risk Gate, Paper/Live, execution, deployment or orders.

A temporary VPS replay was launched against only the 2021–2023 development prefix with exact row caps (15m 105,120; 1h 26,280; 4h 6,570). 2024 and 2025 are excluded from the read loop. Results remain pending until the background job completes and its output is independently checked. The Range pass is currently a baseline screen; Range motif discovery and a separate exploratory replay remain follow-up work.


### Range discovery integration update

The shared Range adapter now optionally captures canonical, outcome-free feature snapshots during the same historical evaluation pass. The snapshots retain the exact 15m/1h/4h window hashes and canonical discovery schema; the adapter also accepts the existing Blackbox `feature_definition` format directly. Exact-head CI for code commit `c85653f40142b19f1ba423fe6ec1e947b402288a`: 22 passed in 0.13s and Python compilation passed. The historical VPS run launched earlier predates this optional sink and remains the baseline replay; a subsequent development-window run will use the sink to discover motifs before later chronological screening.


## First real historical replay + bounded follow-up — 2026-12-21

- SDE Wave02 completed on the 2021-2023 development prefix (6,570 4h candles per hypothesis). At 20bp assumed costs: Bull Volatility 10 resolved, mean +0.2046R, 40% win rate, PF 1.493; Bear Volatility 15 resolved, mean -0.1297R, 20% win rate, PF 0.739; Range Volume Profile 74 resolved, mean -0.0323R, 50% win rate, PF 0.902. Costs are unverified and samples are too small for promotion; all remain historical research only.
- The initial full-resolution Range 15m pass reached the 600-second run limit before writing its ledger. SDE output was independently recovered from its completed per-hypothesis ledgers. The timed-out temporary workspace was removed; no production VPS files were changed.
- Added reusable `scripts/run_shared_historical_hypothesis_replay_v1.py`. It enforces exact 2021-2023 row counts and first/last timestamps, runs SDE hypotheses, captures Range feature snapshots from 2021-2022, discovers RANGE motifs without outcomes, then screens frozen motifs on 2023. Range uses explicit stride-4 coarse screening, full 15m context for causal warmup, exact outcome-window hashes, deterministic Candidate/Entry/Outcome links, and shared window-evaluation caching across motifs.
- Exact-head focused CI at code commit `ccf1a0a2f62380ce179895efe9983de281c39cfc`, run `50886690244`: 27 passed in 0.18s; all six Python modules/scripts compiled.
- New bounded coarse Range + SDE runner started on the VPS as background job `job_83c904b6bfdb`. It copies only 2021-2023 prefixes and explicitly does not read 2024 or 2025. Results are pending until the job completes and its full summary is checked.


### SDE NO_TRADE root-cause split

A reason-only adapter refinement was replayed on the same authorized 2021-2023 4h development prefix; frozen signal functions were not changed. For Bull Volatility, Bear Volatility and Range Volume Profile, the former combined `REGIME_OR_WARMUP` reason is now separated into true 55-bar label warmup, warmed-up regime mismatch (with exact label), and signal/ATR warmup. Across the three ledgers, 2,839 observations were TRANSITION and only 54 were insufficient 55-bar warmup. Therefore the dominant bottleneck is regime suitability, not missing warmup data. Keep this diagnostic separate from any future policy change; do not relax gates just to create more trades.


## Blackbox Range discovery and 2023 screen — verified result

- Discovery sidecar from the 2021-2022 development window: 16,640 complete outcome-free snapshots (708 RANGE, 15,932 NO_TRADE), SHA-256 `933b1fb951cc5ef3db9c2a36dffcd0d43ecc083325d6b68d3d78bf1015741072`.
- 60 RANGE-regime quartile motifs (minimum support 100) were frozen and screened on 2023 at stride 4. All 60 reports and event chains verified: 525,600 NO_TRADE, zero Candidate/Entry/Resolved.
- Motif mismatch accounted for 521,684 events. The other 3,916 motif-matched decisions represented 204 unique timestamps: 106 failed unambiguous sweep/reclaim/reversal, 91 failed boundary-touch persistence, and 7 failed Range-width bounds.
- Interpretation: the 2021-2022 motifs have low recurrence in 2023, and the current Range engine also rejects every matched 2023 window at existing candidate gates. Do not loosen gates to increase counts. Next investigate these 204 unique near-miss timestamps and run the frozen motifs against the separately labelled 2024 exploratory slice. 2024 is previously read/exploratory, not independent OOS; 2025 remains sealed.
- Research-only: no costs verified, no performance/training eligibility, no Paper/Live, no execution or orders.


## Resume safety and 2024 exploratory continuation

- Shared replay core now verifies existing report hashes, run identity, authority flags, event counts and event hash chains before reusing completed immutable runs. It skips adapter re-execution only for a fully verified run; corrupted or partial outputs fail closed.
- Added `scripts/run_shared_historical_hypothesis_exploratory_2024_v1.py`: exact 2021-2024 prefix caps and terminal timestamp checks; pinned 2021-2022 discovery sidecar; SDE Wave02 plus all frozen Range motifs replayed on the 2024 EXPLORATORY split. The script does not read 2025. This is an exploratory stability check, not independent OOS or promotion evidence.


## Full-resolution Range candidate-generation audit — 2026-12-22

### Method and scope
- Replayed the canonical Range v2 engine at stride 1 over every closed 15m window in 2023 (35,040 windows) and 2024 (35,136 windows), using causal 240-bar 15m/1h/4h windows and the unchanged engine.
- Each annual scan was split into two non-overlapping chunks; chunk boundaries and total evaluation counts were verified. First-rejection counts plus candidate counts exactly equal the annual window totals.
- The 2024 split is exploratory only. No 2025 row was read. Costs remain unverified; performance/training eligibility is false.

### Full-resolution results
- 2023: 35,040 windows, 2 unique base-engine candidates:
  - SHORT at 2023-06-18 19:45 UTC; rejected by Spot-only economics (no Spot short entry/outcome).
  - LONG at 2023-10-10 19:00 UTC; next-open entry 27,355.7; stop 27,290.172242314846; target 27,518.47; stop-first outcome -1R.
- 2024 exploratory: 35,136 windows, 4 unique base-engine candidates:
  - SHORT at 2024-03-10 13:15 UTC; rejected by Spot-only economics.
  - SHORT at 2024-03-23 10:45 UTC; rejected by Spot-only economics.
  - LONG at 2024-06-28 18:15 UTC; next-open entry 60,834.1; stop 60,690.9389726083; stop-first outcome -1R.
  - SHORT at 2024-08-16 17:15 UTC; rejected by Spot-only economics.
- Combined: 70,176 windows, 6 unique candidates; 4 non-executable Spot SHORTs and 2 Spot-eligible LONGs, both resolved at -1R. This is a tiny exploratory sample, not a performance claim.

### Sampling and motif findings
- The previous stride-4 grid missed 2 of the 2023 candidates and 1 of the 2024 candidates because their timestamps were off-grid. Stride 4 is a coarse screen only; candidate-count claims require full stride 1 or an equivalently validated event-driven prefilter.
- Regenerated the 60 frozen RANGE quartile motifs (minimum support 100) from the exact 2021–2022 outcome-free sidecar, SHA-256 `933b1fb951cc5ef3db9c2a36dffcd0d43ecc083325d6b68d3d78bf1015741072`.
- All six full-resolution candidate snapshots matched 14–19 of the 60 motifs, covering 70–95% of the 20 available feature dimensions. The motifs recognize broad RANGE context and do not add candidates beyond the base engine.
- The 2023 stride-4 near-miss set remains 204 unique timestamps: all were RANGE, none were candidates on that sampled grid; 106 failed sweep/reclaim/reversal, 91 failed boundary-touch persistence, 7 failed range-width bounds.
- Of the 106 sweep near-misses, only 3 directional predicates were one component short; a prior 1–8 bar rejection-wick plus current reclaim diagnostic matched only 1/106.
- Of the 91 persistence near-misses, 61 failed lower-boundary 12-bar spacing and 43 failed upper-boundary spacing (13 failed both). Touch counts were generally plentiful but clustered too closely.
- Do not loosen existing thresholds. Next research priority is root-causing the sparse opportunity funnel (especially range classification and boundary-touch persistence) and testing any alternative confirmation design as a separately frozen hypothesis on chronological development/exploratory data.

### Safety
No policy/threshold changes, merge, deployment, production writes, Paper/Live activation, training eligibility, orders or capital mutation. 2025 remains sealed.
