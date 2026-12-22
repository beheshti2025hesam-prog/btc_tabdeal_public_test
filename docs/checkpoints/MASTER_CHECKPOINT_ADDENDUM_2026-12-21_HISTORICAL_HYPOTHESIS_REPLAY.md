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


## Independent Range funnel diagnostics and frozen ER64 hypothesis — 2026-12-22

### Reproducible diagnostic scope
- Re-evaluated the unchanged Range v2 engine at stride 1 over all 35,040 closed 15m windows in 2023 and 35,136 in the 2024 exploratory slice. Causal 240-bar 15m/1h/4h windows were used. All 70,176 feature diagnostics completed; per-year first-rejection buckets exactly matched the prior full-resolution scans.
- The 2023 inputs are the 2021–2023 prefix only; the 2024 inputs are the 2021–2024 prefix only. No 2025 row was read.
- Engine blob: d03fe71502433c986baca1bb0d77cb54f9b9ba09. Diagnostic blob: 793525da36b223192747771ace38cad47f309503. Indicator blob: f5f8f7630b5d408fe96feb58642ef262ea0ca877.
- 2023 input SHA-256: 15m 9d07dfd7915627e9f554f0a670c81fbbadc8211cced0c5b29ff346a3c54bee26; 1h b7fd5b0e96e8ee0e1d7d1d8644563473540402ba17e7f6cbd3d7bac5f1c79993; 4h 7b1daff52621f6183f6c64dc376dd72307be16592f1e72c276fff83465152344.
- 2024 input SHA-256: 15m 84718b745bd4d371142f70ab971dcdbc294d2e387867ef86cbd56f930476f46e; 1h 112065b59c3853cb0d953117ad525b8250ac4323183f8ba542945fe958c84c0c; 4h 424b1f8a2f65420be010d40ed6dd141a4d002ede7c4caf90dbfce6de176ef1ab.

### Independent gate results
| Independent check | 2023 | 2024 exploratory |
|---|---:|---:|
| CHOP(14) fails minimum 58 | 30,649 / 35,040 (87.5%) | 29,205 / 35,136 (83.1%) |
| ER(20) fails maximum 0.25 | 11,523 (32.9%) | 12,064 (34.3%) |
| Both CHOP and ER fail | 10,676 (30.5%) | 10,880 (31.0%) |
| CHOP-only failure | 19,973 (57.0%) | 18,325 (52.1%) |
| ER-only failure | 847 (2.4%) | 1,184 (3.4%) |
| Both classifier predicates pass | 3,544 (10.1%) | 4,747 (13.5%) |
| Boundary touch separation fails | 14,655 (41.8%) | 15,364 (43.7%) |
| Both classifier and boundary checks fail | 13,173 (37.6%) | 13,439 (38.2%) |
| Classifier-only failure | 18,323 (52.3%) | 16,950 (48.2%) |
| Boundary-only failure | 1,482 (4.2%) | 1,925 (5.5%) |
| Both checks pass | 2,062 (5.9%) | 2,822 (8.0%) |

- The first-rejection counts understate the independent classifier failure: 31,496 windows in 2023 and 30,389 in 2024 fail at least one classifier predicate, even though only 16,272 and 15,696 respectively have the classifier as their first rejection.
- CHOP(14) is the dominant classifier blocker. Of the CHOP failures, 25,294 in 2023 (82.5%) and 23,088 in 2024 (79.1%) are more than five CHOP points below the threshold; only 848 and 1,075 respectively are within one point below 58. ER failures are also generally not marginal: 8,484 in 2023 and 8,917 in 2024 exceed 0.30.
- Boundary-touch counts are generally plentiful. Among separation failures, median lower and upper touch spans are both 11 bars in each year, just below the 12-bar requirement. Lower/upper/both-side failures: 2023 7,729 / 8,484 / 1,558; 2024 8,352 / 9,082 / 2,070.
- These patterns persist month to month: classifier-fail rates ranged 85.2–95.8% in 2023 and 81.9–91.5% in 2024; boundary-fail rates ranged 35.3–47.5% and 37.3–49.9%.
- A descriptive horizon comparison found CHOP(14) and CHOP(64) only weakly correlated (0.281 in 2023; 0.257 in 2024). CHOP(64) medians were 47.13 and 48.25, with 90th percentiles 54.71 and 56.12, both below the existing threshold of 58. ER(64) medians were 0.0986 and 0.1036. Simply substituting CHOP(64) while retaining a 58 threshold is therefore not supported by these distributions.

### Separate frozen research hypothesis: HES-RANGE-ER64-HORIZON-01
- To test the classifier bottleneck without changing Range v2, an isolated research replay replaced only the classifier condition CHOP(14) >= 58 AND ER(20) <= 0.25 with ER(64) <= 0.25, aligned to the existing 64-bar boundary lookback. All width, persistence, touch, ADX, HTF pressure, sweep/reclaim, geometry and research cost-floor gates remained in their existing order. The v2 engine/policy was not edited.
- 2023: 12 unique candidates versus 2 under baseline. 2024 exploratory: 13 versus 4. All six baseline candidate timestamps were retained.
- Combined: 25 unique candidates; 15 SHORT candidates rejected by Spot-only economics; 10 LONG candidates, of which 2 were excluded for overlap and 8 reached next-open replay. Stop-first outcomes: 6 STOP and 2 TARGET.
- The eight LONG outcomes totalled -1.5391R gross (mean -0.1924R). Under unverified assumed round-trip costs, mean net R was -0.5295 at 20bp, -0.6084 at 30bp, -0.6641 at 40bp and -0.7057 at 50bp. These eight outcomes are far too few for a performance claim; venue costs remain unverified.
- The alternative shifted first rejections toward trend strength (26,556 combined) and sweep/reclaim confirmation (7,422 combined), while the new ER(64) classifier itself rejected 2,527 windows after prior gates. Candidate frequency increased, but the small Spot-long outcome sample did not show an improvement. The hypothesis is NOT promoted.
- The result is a useful negative/limited experiment: do not repeat the same ER(64)-only classifier as a proposed fix, and do not loosen the existing v2 thresholds. Next root-cause priority is the trend-strength and sweep/reclaim gates, with any new design separately frozen and causally replayed.

### Research artifact hashes
- Independent funnel summary JSON SHA-256: 362d509559a830b79cd33028cbf99b7e2cd129c0e097bbdd72859fc5b4768438.
- Horizon-alignment diagnostic JSON SHA-256: 9364c1850fe517ecf0949c73cd321a27f3a41852df86c5414c756525c5f05f1f.
- ER64 hypothesis replay JSON SHA-256: 2023 c51ed5165a6e6bafc893be3782325bb6ed125bc653c564c27f031dc0a44c7c77; 2024 55770d8050dfa7b38b2c6d09fb29afdf57e959c9f6a92917ee49fb5d14dd2dfc.

### Safety and authority
No Range v2 policy or production engine threshold changed. The ER64 hypothesis ran in an isolated research process only. No merge to main, deployment, production writes, Paper/Live activation, training eligibility, orders or capital mutation. 2025 remains sealed.


## Direction-stratified Range audit checkpoint — 2026-12-22

A third independent evidence review recommends instrumentation before further strategy hypotheses. The reported final candidate sets are direction-skewed (baseline: 4 SHORT / 2 LONG across 2023–2024; ER64: 15 Spot-blocked SHORT / 10 LONG before overlap filtering), but these are configuration-level totals, not stage-by-stage funnel attribution and not proof of a causal execution mismatch. Do not combine the baseline and ER64 outcome samples without reconciling structural event overlap.

Next research order:
1. Reconcile baseline and frozen ER64 event identities/configuration using existing artifacts only; do not rerun ER64.
2. Build an outcome-free, event-deduplicated LONG/SHORT gate trace with each gate's pass/fail, first rejection and all rejection flags.
3. Verify timestamp/candle-close provenance, feature parity, cutoff/look-ahead invariance, and stable structural deduplication.
4. Only after event definitions and analysis are frozen, separately plan forward-excursion telemetry.

Window-level stride-1 counts remain descriptive pseudo-replicated diagnostics. Do not infer edge from 2 baseline LONG outcomes or 8 ER64 replay outcomes. Sample size must be justified prospectively by power analysis, not a universal minimum. 2024 remains exploratory; 2025 remains sealed. All thresholds, Spot eligibility, exits and execution policies remain frozen. PR #739 stays OPEN/DRAFT/UNMERGED; no deploy, Paper/Live, orders or capital mutation.

Detailed acceptance criteria: `docs/checkpoints/INDEPENDENT_AUDIT_DIRECTION_STRATIFIED_FUNNEL_2026-12-22.md`.


## Replay Source Mapping + Independent Validator implementation checkpoint — 2026-12-22

Completed on the isolated PR #739 head `c3034f54c26a2d29f87f2d89f140c137a806e076`:

- Added `docs/research/HES_REPLAY_SOURCE_TO_CONTRACT_MAPPING_V1_2026-12-22.md`, inventorying actual shared-runner, Range and SDE source branches and explicitly recording ten contract-resolution statuses.
- Added pure standalone `research/historical_replay_journal_validator_v1.py` with no strategy/adapter imports or runtime authority.
- Added nine deterministic synthetic validator tests, including missing gate row, hash tampering, partial identity, unauthorized entry, non-entry terminal, and pre-entry censor accounting.
- Added isolated CI workflow `.github/workflows/replay-journal-validator.yml`.
- Clarified Journal lifecycle: `CLOSED_NO_ENTRY` is explicit; pre-entry `CENSORED` is terminal but not entered; `entered_count` is counted from `ENTRY_RECORDED`.
- Updated Source-to-Contract mapping with occurrence-key proposal, exact timestamp conversion limits, and explicit unresolved anchor/decimal/split/event/evidence issues.

Verification at exact head: focused Validator tests PASS (9); full repository regression PASS (2,241 passed, 1 skipped, 113 subtests); shared replay contract PASS; Native OHLCV render smoke PASS; Dashboard single-path PASS. Earlier failed attempts were test-assertion expectation mismatches and were corrected; the exact current head is green.

Scope audit versus the previously inspected source head shows only five touched files: validator workflow, Journal schema clarification, Source-to-Contract mapping, validator module, and validator tests. No strategy, adapter, execution or historical artifact file was modified.

Status: PR #739 OPEN / DRAFT / UNMERGED. No merge to main, deployment, order activation, Paper/Live, or capital mutation. 2025 remains sealed/unread/unauthorized.

Next: complete evidence-backed gate manifest binding and legacy event disposition mapping; verify artifact-specific split boundaries; freeze identity payload/collision rules only after typed causal anchors exist. Adapter journal emission remains a separately authorized later step.


## Follow-up implementation — RUN_STARTED gate-manifest binding (2026-12-22)

- Validator commit: `7c476ec8053c79071c19c1af4c197b256b5fe960`.
- Test commit: `66654035df9f3db1561f1cf6cf02543bb3f3cf1b`.
- `RUN_STARTED.payload.gate_manifest` is required and must canonically equal `run_manifest.gate_manifest`; `RUN_STARTED.payload.run_id` must match the run manifest.
- New negative fixtures cover missing manifest, changed gate version (manifest mismatch), and mismatched run ID. The valid fixture now carries the manifest from run start.
- No adapter/strategy/runtime changes. This does not certify the truth of the declared gate inventory.
- Exact-head CI for the latest test commit is not yet confirmed. PR #739 remains Draft/Open/Unmerged; no merge, deployment, orders, Paper/Live, or capital action. 2025 remains sealed.

Next implementation slice after CI: terminal-state reconciliation and deterministic run-scoped occurrence-key helper/tests, still without adapter emission or strategy changes.


### CI finding and fixture correction — 2026-12-22

The first CI attempt for the new manifest-mismatch test correctly exposed a fixture aliasing issue: the test's RUN_STARTED manifest and external run_manifest shared the same Python list object, so mutating one mutated both. The implementation itself compiled; the test run showed 11 passed / 1 failed because the expected mismatch was not actually constructed. The fixture now changes the external run manifest independently, so the mismatch is real. Correction commit: `69c06c4b9c25d1b878cfc9920264cf9fc723dd85`. Exact-head validator CI has not yet been observed; do not call this slice green until it passes. No strategy/adapter behavior changed.


## Terminal-state reconciliation implementation — 2026-12-22

- Validator commit: `1bd9b7e15f9a7a0ddafc556b86c1e1eb08af541e`.
- Test commit: `0907adaa0ed7e2929c211b7158a7ba938482c895`; an additional error-timing test is queued in the current test update.
- Validator derives `terminal_counts` with six exclusive buckets: EXIT_RESOLVED, CENSORED_PRE_ENTRY, CENSORED_POST_ENTRY, CLOSED_NO_ENTRY, ERROR_PRE_ENTRY, ERROR_POST_ENTRY.
- RUN_COMPLETED must report the exact derived map; sum of buckets must equal finalized candidates. entered_count remains derived solely from ENTRY_RECORDED.
- No strategy, adapter, runtime, or market data behavior changed. No adapter event emission added.
- Next: exact-head CI; after green, proceed to deterministic occurrence-key helper and synthetic tests. PR #739 remains Draft/Open/Unmerged; no merge, deployment, orders, Paper/Live, or capital actions; 2025 remains sealed.


## Candidate occurrence-key utility — 2026-12-22

- Implementation commit: `9424617cbe7aae7531656f5569b950fa6e59d1ed`.
- Test commit: `01bfb5d2be31b77e02b7a28e5feaa5647dffd75b`.
- Helper hashes exactly run_id, adapter_id, adapter_version, decision_candle_id, and nonnegative zero-based evaluation_ordinal.
- Tests cover deterministic repeatability, sensitivity to every component, and invalid values including bool-as-int.
- Range decision candle = source 15m candle; SDE Wave02 = source 4h candle; ordinal = zero-based selected chronological split-row index, assigned before filtering branches.
- Pure helper only; not wired into adapters and does not mint structural opportunity IDs. No strategy, adapter, execution, or market-data behavior changed. CI pending.
- Continue to hold all safety boundaries: PR #739 Draft/Open/Unmerged; no merge/deploy/orders/Paper/Live; 2025 sealed.

## Read-only occurrence-key source audit — 2026-12-22

- Range decision candle identity is the source 15m open timestamp in epoch seconds; observed/decision time is close (open + 900). Ordinal must be assigned by enumerating the post-stride selected evaluation rows before any filter branch.
- SDE Wave02 decision candle identity is the source 4h open timestamp in epoch seconds; signal time is open + TF_SECONDS. Ordinal must enumerate the selected chronological rows before regime/signal/candidate branches.
- Existing adapter candidate IDs are hypothesis-dependent and are created only after successful candidate construction (Range even after outcome resolution); they do not cover all NO_TRADE/REJECTED observations. Do not reuse them as occurrence IDs.
- Pure helper remains unconnected. No adapter or strategy source was edited. A frozen source-row manifest is still required to prove ordinal stability under dataset/split changes.
- This source audit confirms field mapping, not permission to wire IDs into adapters. PR #739 remains Draft/Open/Unmerged; all execution and sealed-data boundaries remain.


## CI acceptance — terminal accounting and occurrence-key utility (2026-12-22)

Validated code/test revision: 01bfb5d2be31b77e02b7a28e5feaa5647dffd75b; source-audit/checkpoint docs subsequently advanced the branch without changing code/tests.

- Independent Replay Journal Validator: PASS, 28 tests.
- Shared historical hypothesis replay contract: PASS.
- Full repository regression: PASS — 2,260 passed, 1 skipped, 113 subtests passed.
- Native OHLCV Dashboard Single Path: PASS.
- Native OHLCV Browser Render Smoke: PASS.
- Exact workflow run IDs: validator 51063578270; replay contract 51063578194; full regression 51063578192; dashboard single path 51063578251; browser smoke 51063578233.
- The read-only adapter audit confirms Range's source decision candle is the 15m open timestamp and SDE Wave02's is the 4h open timestamp. Existing adapter IDs are hypothesis-dependent and do not cover all rejected/no-trade observations. The helper remains unconnected pending source-row manifest guarantees and explicit stage authorization.
- No adapter/strategy/runtime code changed. PR #739 remains Draft/Open/Unmerged. No merge, deployment, orders, Paper/Live, or capital action; 2025 remains sealed.
- Next: freeze and test the source-row ordinal contract (including behavior under split/data-manifest changes) as a research-only spec. Do not wire the helper into adapters until separately authorized.


### 2026-12-22 — Evaluation selection manifest contract
- Added pure, research-only `build_evaluation_selection_manifest_v1` and `evaluation_ordinal_map_v1` helpers to the independent Journal validator module.
- Manifest binds dataset-manifest digest, split ID and half-open boundaries, timeframe/cadence, full selection policy, selected row count, and ordered decision-candle-ID digest. Ordinals are zero-based over the full selected sequence before downstream filtering; duplicate IDs and missing/invalid source selection fail closed.
- Range ordinal domain is post-stride split rows; SDE ordinal domain is chronological split rows. Both adapters currently skip decisions at/after the exclusive split end, so boundary filtering must be frozen before any future wiring.
- Tests cover deterministic output, digest sensitivity to dataset/split/timeframe/stride/order/count, duplicate-ID rejection, pre-filter ordinal assignment, and missing-input rejection.
- Not wired into adapters or runner; no strategy/runtime behavior changed. Exact-manifest repeatability only; no claim of stability across changed data/splits/policies. PR #739 remains Draft/Open/Unmerged; no deployment, activation, orders, or Paper/Live. 2025 remains sealed.

- Follow-up boundary hardening: `validate_split_decision_rows_v1` now validates selected decision-candle open times before ordinal assignment. Decision candle close must be strictly before the exclusive split end; duplicate/non-increasing timestamps, invalid timestamp types and cadence misalignment fail closed. Fixtures explicitly cover Range 15m and SDE 4h rows whose close equals the split end. Still not wired into adapters; no runtime/strategy changes.


## 2026-12-22 — Range 96-bar cooldown historical impact audit

- Added `docs/checkpoints/RANGE_96_BAR_COOLDOWN_HISTORICAL_IMPACT_2026-12-22.md` (commit `664fa453a9ee0e21a143d9f01f33f03dcf12695f`).
- Retrospective reconstruction against the already completed full-resolution stride-1 baseline scans: 2023 35,040 windows / 2 unique candidates; 2024 exploratory 35,136 windows / 4 unique candidates.
- Both unique LONG positions stopped on their first eligible future 15m candle. The old maximum-horizon lock would unnecessarily cover 95 subsequent decision timestamps after each early exit (190 timestamps total).
- No other unique base-engine candidate appears inside either lock interval. The next 2024 candidate is 4,700 15m bars after the 2024 LONG decision; it is a Spot SHORT rejected by the existing execution constraint. The 2023 LONG has no later candidate in that year's complete candidate list.
- Measured impact on the six unique baseline candidates: zero candidate opportunities suppressed; baseline totals remain 6 candidates, 4 Spot-short rejections, 2 LONG entries, 2 resolved -1R outcomes.
- The 190 count refers to timestamps within the unnecessary lock intervals, not skipped engine evaluations. The adapter evaluates engine/motif predicates before applying overlap exclusion.
- This is a retrospective audit of previously completed, hash-identified scans, not a fresh replay. No 2025 access and no ER64 rerun.
- Current PR head already contains the isolated actual-exit cooldown correction and deterministic synthetic coverage. This report changes no code and does not authorize merge/deployment/promotion. Keep PR #739 OPEN/DRAFT/UNMERGED; preserve frozen thresholds, half-open split bounds, no VPS writes, no Paper/Live, no orders/capital changes, and 2025 sealed.


## 2026-12-22 — Independent cooldown and split-boundary review

- Added `docs/checkpoints/COOLDOWN_AND_SPLIT_BOUNDARY_INDEPENDENT_REVIEW_2026-12-22.md` (commit `75e5462c20b7ce5ef311fe01e67a487a6f3ede52`).
- Read-only review confirms both adapters set cooldown release to the actual exit candle index; the decision at that candle's close is eligible, while prior decisions remain blocked. Censored positions keep the lock through the split.
- Added deterministic SDE Wave02 TIME-exit fixture in commit `e87d883ea4599180189da8a304a9917f396a48df`: 12-bar frozen horizon, entry row 71, TIME exit row 82, next decision at exit close is eligible.
- Important unresolved contract: adapters record resolved `event_time` as the exit candle open but `exit_time` as its close. A final in-split candle can therefore have `event_time < split.end` and `exit_time == split.end`, while the runner validates only event_time. This may be intentional boundary-close attribution or may require CENSORED. Existing tests do not decide the equality case. No behavior changed.
- Next: explicitly choose and freeze one convention for both Range 15m and SDE 4h: (A) allow final in-split candle close exactly at split end, or (B) require `exit_time < split.end` and censor equality. Add paired STOP/TARGET/TIME fixtures and enforce consistently across adapters, runner, validator, Journal, and manifests.
- The new SDE fixture is in the workflow test path, but no workflow run is associated with its commit; it is NOT CI-verified. Prior green runs do not certify the new test.
- PR #739 remains OPEN/DRAFT/UNMERGED. No merge/deploy/VPS writes/Paper/Live/orders/capital actions; 2025 remains sealed; ER64 not rerun.


## 2026-12-22 — Option A split-close policy approved and implemented

- User decision: Option A. A resolved exit candle belongs to the prior split when its candle open is strictly before split end; its close may equal split end, but may not exceed it. No candle opening at/after split end is consumed; unresolved positions remain CENSORED.
- Range 15m and SDE 4h adapters already enforce candle-open selection below split end, so no adapter outcome policy was loosened.
- Runner now validates each RESOLVED event: `exit_time == event_time + manifest.timeframe_seconds` and `exit_time <= split.end_open_time_exclusive`. Later closes fail closed.
- Run identity/report material includes `split_exit_close_policy = ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1`; append-only ledger hash covers the explicit `exit_time`.
- Tests added: Range STOP/TARGET/TIME at exact split close; SDE STOP/TARGET/TIME at exact split close; runner accepts equality and rejects a close beyond split end.
- Commits: `7d1aec1f`, `154f3f03`, `712b93e2`, `9badfe71`, `f98d8160`, `be83da39`. Independent audit updated in the same continuation.
- CI must pass on latest head before treating these tests as verified. PR #739 remains OPEN/DRAFT/UNMERGED. No merge/deploy/VPS writes/Paper/Live/orders/capital changes; 2025 sealed; ER64 not rerun.


## 2026-12-22 — Option A now enforced by independent Journal validator

- User approved Option A: split ownership is determined by exit candle open. If the in-split exit candle closes exactly at the exclusive split boundary, its outcome belongs to the preceding split; closes after the boundary are forbidden.
- Shared replay runner already freezes `ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1` in run identity and validates `exit_time == event_time + timeframe` and `exit_time <= split_end`.
- Extended `research/historical_replay_journal_validator_v1.py` with optional frozen split-exit policy validation for `EXIT_RESOLVED`: split id, exit candle open membership, timeframe cadence, close-time equality and Option A boundary ownership. RUN_STARTED must exactly bind the same policy as the external run manifest.
- Added Journal fixtures for boundary equality acceptance, after-boundary rejection, exact manifest binding and unknown-policy rejection.
- Added Option A semantics to `docs/checkpoints/HES_REPLAY_JOURNAL_SCHEMA_V1_2026-12-22.md`. Full Journal writer/operational integration remains a separate unimplemented scope; this commit adds validator enforcement only.
- CI on the new validator and tests is pending; do not claim green until exact latest-head workflows finish.
- PR #739 remains OPEN/DRAFT/UNMERGED. No merge/deploy/VPS writes/Paper/Live/orders/capital actions; 2025 sealed; ER64 not rerun.


### Option A Journal validator CI evidence (code/test head 35d33627)

- Independent Replay Journal Validator: PASS, **47 tests** (push run 51091840754; PR run 51091860562).
- Shared historical hypothesis replay contract: PASS, **50 tests** (PR run 51091860512).
- Full repository regression: PASS, **2,293 passed, 1 skipped, 113 subtests passed** (PR run 51091860624).
- Dashboard Single Path: PASS (PR run 51091860246).
- Native OHLCV Browser Render Smoke was still in progress at the time of this checkpoint update; do not infer success until its run concludes.
- These tests ran against code/test head `35d33627a05b6115d72c542574503876c5d8374c`. Subsequent `a358a9f13b635f242e9813d801de1d01eccf283a` changed only the source-to-contract documentation. Latest PR head remains Draft/Open/Unmerged.


### Final Option A CI closure — 2026-12-22

All five workflows for code/test head `35d33627a05b6115d72c542574503876c5d8374c` completed successfully:
- Independent Replay Journal Validator: **47 passed**.
- Shared historical hypothesis replay contract: **50 passed**.
- Full repository regression: **2,293 passed, 1 skipped, 113 subtests passed**.
- Native OHLCV Dashboard Single Path: PASS.
- Native OHLCV Browser Render Smoke: PASS, including 15m/1m chart rendering, Mother multilingual selector/locales, desktop/mobile visual-first checks and screenshot evidence.
- Workflow IDs: validator `51091860562` (push `51091840754`), replay `51091860512`, full regression `51091860624`, dashboard `51091860246`, browser `51091860263`.

The validated code/test head is followed only by documentation commits; the latest PR branch head is recorded separately in GitHub. This is test acceptance of the Option A boundary contract and validator fixtures, not a merge/deployment or strategy-performance approval.


## 2026-12-22 — SDE-to-Blackbox shared replay identity wiring accepted

- Wired `build_evaluation_selection_manifest_v1`, `evaluation_ordinal_map_v1` and `candidate_occurrence_key_v1` into `research/sde_blackbox_replay_adapter_v1.py`.
- SDE's selected decision sequence is frozen before all regime/signal/candidate/overlap/geometry/outcome branches; decision candle ID is 4h source open timestamp; ordinal is zero-based chronological position after the strict decision-close boundary filter.
- All event types for a decision carry the same occurrence identity and selection-manifest digest.
- `run_historical_replay` injects run context, binds selection policy into run identity, enforces SDE 4h timeframe, and rejects missing, duplicate, inconsistent or incomplete occurrence coverage. Report retains manifest digest and decision count per split.
- Exact code/test head `8b582efd6b7067d2cf78760bd5bc3dae94208934` passed replay contract (51), independent Journal validator (47), full repository regression (2,294 passed, 1 skipped, 113 subtests), Dashboard Single Path and Browser Render Smoke.
- Remaining distinct work: Range adapter occurrence wiring; canonical Journal writer / adapter-to-Journal mapping; structural opportunity ID taxonomy; later statistical screening/tournament connection. Do not label the entire historical replay system complete from this SDE slice.
- PR #739 remains OPEN / DRAFT / UNMERGED. No merge, VPS deployment/write, orders, Paper/Live activation or capital action. 2025 sealed; ER64 not rerun.


## 2026-12-22 — Append-only Replay Journal Writer v1 isolated slice accepted by exact-head CI

- Created isolated Draft PR #740: `integration/replay-journal-writer-sde-v1-20261222`.
- Implemented `research/historical_replay_journal_writer_v1.py`: exclusive file creation, append-only JSONL records, per-record canonical payload/hash-chain sealing, fsync, no overwrite, and no fabricated RUN_COMPLETED on interrupted runs.
- Writer serializes explicit candidate observation, unresolved identity, ordered manifest gate results including NOT_EVALUATED reasons, decision finalization, optional entry schedule/record, and one terminal state. It derives terminal counters and calls the independent Validator before persisting RUN_COMPLETED.
- Added six deterministic Writer tests, including complete `NO_TRADE → CLOSED_NO_ENTRY`, gate NOT_EVALUATED, Entry/Exit, overwrite protection, incomplete lifecycle and malformed identity.
- Initial CI exposed a missing default candidate identity on RUN_STARTED; fixed in commit `23473ca37c2596de6d37a804b4240230e8139220`. Exact-head tests then passed.

**Exact code/test head:** `23473ca37c2596de6d37a804b4240230e8139220`.
- Validator + Writer: **53 passed**.
- Shared replay contract: **51 passed**.
- Full repository regression: **2,300 passed, 1 skipped, 113 subtests passed**.
- Dashboard Single Path: PASS.
- Browser Render Smoke: PASS.

**Acceptance boundary:** Writer serialization/durability and structural validation are accepted as an isolated slice. SDE adapter-to-Writer integration is NOT complete: the adapter's source branches still need a frozen executable gate manifest and structured per-decision trace; legacy reason strings must not be used to infer gate statuses. Next priority is to add source-site SDE gate tracing and a bridge that maps every selected decision occurrence to exactly one Journal lifecycle while retaining the legacy strategy candidate ID only as provenance. Then run full SDE NO_TRADE through RESOLVED/CLOSED_NO_ENTRY/CENSORED accounting on one exact SHA. Range follows only after SDE passes.

PR #740 remains OPEN / DRAFT / UNMERGED. PR #739 remains separately OPEN / DRAFT / UNMERGED. No merge, VPS/production deployment or writes, Paper/Live activation, orders, capital mutation, or 2025 access. Strategy predicates, thresholds, Mother, Confirmation and Risk Gate behavior remain unchanged.


## 2026-12-22 — SDE Wave02 → Journal Writer integration slice accepted on exact SHA

- Added a seven-gate, versioned per-decision source trace at the actual SDE adapter branch sites. Every selected decision, including NO_TRADE, receives a complete ordered trace; downstream gates are explicit NOT_EVALUATED with the upstream stop reason.
- Added the SDE legacy-event bridge. It recomputes occurrence keys, checks contiguous ordinals and selection-manifest consistency, retains legacy strategy candidate IDs only as provenance, and emits one Journal candidate lifecycle for every selected decision.
- Added a one-split SDE Journal orchestrator that takes only caller-supplied authorized context/split rows, binds dataset/selection/split/Option A manifests, writes append-only JSONL, and persists RUN_COMPLETED only after independent Validator acceptance.
- Terminal mapping is conservative: NO_TRADE/REJECTED → CLOSED_NO_ENTRY; Entry + RESOLVED → EXIT_RESOLVED; post-entry censor → CENSORED_POST_ENTRY. The existing conflated SDE split/data-end censor reason is represented as OTHER and preserved verbatim; no cause is invented.
- Structural IDs remain UNRESOLVED. SDE float prices are preserved as floats with an explicit raw-decimal-lexeme-unavailable marker. No structural opportunity ID or cross-family equivalence is inferred.
- Exact code/test SHA: `47e8f2fed09188fa9c3cf97861cc4c5d8d88ce97`.
- Independent Validator + Writer + bridge/orchestrator: **59 passed**; shared replay contract: **52 passed**; full repository: **2,307 passed, 1 skipped, 113 subtests passed**; Dashboard Single Path PASS; Browser Render Smoke PASS.

**Acceptance boundary:** SDE integration contract and synthetic end-to-end Journal lifecycle are accepted. A full authorized historical SDE development split has NOT yet been run through the new Writer. Next priority is one controlled development-split execution, independent persisted-Journal audit, and exact reconciliation against the existing SDE replay event ledger/report. Range follows only after this evidence review. No strategy predicate, threshold, signal, cooldown, Mother, Confirmation, Risk Gate, or execution policy changed.

PR #740 remains OPEN / DRAFT / UNMERGED. PR #739 remains separately OPEN / DRAFT / UNMERGED. No merge, deployment, VPS writes, Paper/Live activation, orders, capital mutation, or 2025 access.
