# HES Historical Hypothesis Replay & Simulation Protocol V1

**Recorded:** 2026-12-21  
**Status:** Accepted project requirement; research-only implementation plan.  
**Owners:** SDE hypothesis discovery and Blackbox research/tournament.

## 1. Non-negotiable objective

SDE and Blackbox must not stop after discovering, registering, or storing a hypothesis. Every new hypothesis or material discovery must be tested and simulated against the suitable historical market datasets already held by HES, as early as practical. The purpose is to shorten the research feedback loop, reject weak ideas quickly, and spend compute and human attention only on hypotheses with evidence.

The required loop is:

1. Discover a hypothesis from causal, decision-time features.
2. Freeze its definition, source lineage and intended market/regime scope.
3. Replay it on authorized historical data, including every NO_TRADE/rejection and candidate lifecycle event.
4. Evaluate gross and cost-stressed outcomes, drawdown, tail behavior, sample size, uncertainty, turnover and regime concentration.
5. Reject, mark inconclusive, or advance to a separately preregistered validation stage.
6. Send only evidence-qualified hypotheses to the existing Blackbox tournament and approval process.

A discovered hypothesis that has not been historically replayed is DISCOVERED_UNTESTED, not a promising strategy and not a candidate for activation.

## 2. Dataset inventory and access boundaries

The replay orchestrator must inventory the actual available datasets before each run. For each dataset record its venue/source, symbol, timeframe, first/last timestamp, row count, closed-candle status, gap/duplicate/conflict counts, schema, manifest hash, and access/holdout classification. Never infer availability from a path or a filename.

Known frozen SDE Wave 02 source:
- Gate.io Public Spot BTC_USDT 4h, 8,766 closed rows, 2021-01-01 through 2024-12-31.
- Development split: 2021-01-01 through 2023-12-31.
- 2024 is an exploratory split, already read by Wave 02; it is not an untouched final holdout.
- 2025 remains sealed, unread and unauthorized under the current Wave 02 decision. Do not inspect, parse, hash, sample, or use 2025 rows unless a separate explicit authorization and revised preregistration are recorded.

Other Gate.io candle archives and timeframes may be used only after their actual integrity and scope are independently inventoried. Missing candles are never interpolated. Unclosed candles, conflicting duplicates, unresolved gaps, invalid OHLCV, and unknown source lineage fail closed.

## 3. Leakage-resistant experiment design

- Use only features available at the historical decision timestamp; entries occur no earlier than the next eligible bar/open under the frozen execution model.
- Freeze hypothesis logic, feature definitions, regime policy, stop/target geometry, max holding period, and cost scenarios before each evaluation slice.
- Use chronological development/validation splits with purging/embargo at least as long as the maximum outcome horizon; reset positions and state at split boundaries.
- Hypothesis discovery and feature/threshold selection on a period make that period development data, not independent OOS evidence.
- Use walk-forward or nested chronological evaluation for iterative discovery. Keep a final untouched holdout sealed until the preregistered development gates pass.
- Correct for multiple testing across the family of hypotheses (for example Holm-Bonferroni) and report the full number of attempted hypotheses, including rejected and inconclusive ones.
- Record every evaluated window, signal, NO_TRADE, rejection reason, candidate, entry, exit, overlap exclusion, censored outcome and data-quality exclusion in a reproducible append-only/hash-chained experiment ledger.

## 4. Economic realism and reporting

Report, at minimum:
- candidate funnel and NO_TRADE/rejection counts by reason and regime;
- resolved/censored sample counts and coverage;
- gross and net R, win rate with confidence interval, expectancy, profit factor, max drawdown, adverse/favorable excursion where available, worst outcomes and tail risk;
- baseline comparison, regime/time-period breakdown and turnover;
- sensitivity across fee, slippage, spread and funding assumptions appropriate to the instrument/venue;
- cost evidence source and explicit costs_verified state;
- data, code, configuration, policy, preregistration and output hashes.

Assumption-based costs are useful for screening and stress analysis, but must remain visibly unverified and cannot qualify a hypothesis for acceptance or performance claims. Spot data must not be used to claim executable futures/short economics without independent evidence for those economics.

Use a two-stage compute budget: cheap deterministic screening for all discovered hypotheses first; run expensive bootstrap/statistical analysis on survivors, while retaining the complete attempt/rejection ledger. Never weaken risk or evidence gates to speed up research.

## 5. SDE and Blackbox responsibilities

**SDE**
- Generate and maintain explicit hypotheses and preregistrations.
- Run the frozen historical evaluator on authorized development/exploratory history immediately after discovery.
- Diagnose why a hypothesis fails (scarcity, regime mismatch, costs, poor payoff, unstable period behavior, or data quality) and propose a new version rather than silently tuning the tested version.
- Keep the 2025 Wave 02 holdout sealed under the current authorization.

**Blackbox**
- Consume SDE and strategy-family research hypotheses as research references, not as verified Paper outcomes.
- Schedule/execute historical replay for each eligible DISCOVERED hypothesis through a dedicated research experiment path; persist experiment results separately from canonical Paper/OOS performance memory.
- Keep FAMILY_RESEARCH, historical simulations, verified Paper outcomes and independent OOS evidence as distinct evidence classes.
- Only hypotheses with frozen preregistration, adequate independent chronological evidence, verified costs and all existing tournament gates may enter the acceptance decision.
- Never count a historical simulation as live/Paper performance or grant Mother, Confirmation, Risk, candidate-generation, training, or execution authority.

## 6. Acceptance criteria for the implementation

- Dataset inventory is manifest-backed and holdout-aware.
- A newly discovered hypothesis can be replayed reproducibly on authorized history with no future-data leakage.
- All NO_TRADE and rejected windows are retained with reason attribution.
- Replaying the same experiment is idempotent and source/output hashes are verifiable.
- Results include costs and uncertainty, and distinguish unverified assumptions from verified economics.
- Adversarial tests prove sealed-period exclusion, split purging, next-bar execution, outcome-label leakage rejection, multiple-testing accounting, idempotency, and strict research-only authority.
- No production runtime, Mother policy, Risk Gate, Paper/Live activation, deployment, or orders are changed by the research implementation.

## 7. Current known baseline and next work

SDE Wave 02 already executed one historical simulation on 2021-2024 data: 8,766 4h rows, 2021-2023 development and 2024 exploratory. No hypothesis was accepted; sample sizes were below the preregistered 100 resolved-position minimum, costs were unverified, and 2025 remained unread. This is a useful screening baseline, not a reason to wait passively for 100 trades.

The next implementation priority is a shared, research-only historical replay queue/runner for SDE and Blackbox that:
1. inventories authorized local historical datasets;
2. accepts frozen discovered hypotheses (including Range motifs) and executes deterministic replay;
3. emits a complete event funnel and experiment report;
4. performs cheap screening first and full statistical evaluation only for survivors;
5. routes results into preregistration/tournament without conflating research with performance evidence.



## Read-only VPS dataset inventory — 2026-12-21

A read-only inventory of the current canonical Gate.io forward candle files on HES VPS found:
- 1m: 39,526 closed rows, 2026-11-24 through 2026-12-21.
- 15m: 4,853 rows, 2026-11-01 through 2026-12-21.
- 1h: 1,899 rows, 2026-10-24 through 2026-12-21.
- 4h: 849 rows, 2026-10-24 through 2026-12-21.

These current forward files are useful for short-window replay/integration checks but do not by themselves provide multiple years of history. The known multi-year research baseline remains the separate SDE Gate.io 4h archive for 2021–2024 described above. No 2025 row was read, parsed, hashed or sampled during this inventory. No data or service was modified.


## Implementation status — shared runner and adapters — 2026-12-21

The first shared execution slice is implemented on Draft PR #739:

- Orchestrator: `research/historical_hypothesis_replay_v1.py`.
- SDE adapter: `research/sde_blackbox_replay_adapter_v1.py`, reusing the frozen Wave02 signal functions and causal regime labeler.
- Blackbox Range adapter: `research/blackbox_range_replay_adapter_v1.py`, invoking the canonical Range v2 engine and diagnostics on 15m/1h/4h closed candles.
- Contracts include prefix-only dataset inventory and hashing, frozen hypothesis content addressing, explicit adapter allowlist, dataset-bound split roles, chronological purge validation, deterministic run IDs, idempotent immutable output, and hash-chained full event ledgers.
- The SDE adapter hard-rejects timestamps at or after 2025-01-01. For mixed authorized history, development and exploratory splits are explicitly distinct; validation role cannot be inferred from a development/exploratory archive.
- Range adapter applies the frozen discovery-window quartile definition, next-contiguous-open entry, stop-first OHLC outcome resolution, cost sensitivity as unverified assumptions, and rejects Spot SHORTs.
- Focused exact-head CI on PR #739 head `8515cb3231573bfa211220860c0381f55bc94a80`: 22 passed in 0.20s; all adapter/core modules compiled.

A separate read-only temporary replay was launched on the VPS for the 2021–2023 development prefix only: 6,570 4h rows for SDE; 105,120 15m, 26,280 1h and 6,570 4h rows for the Range baseline screen. The script copies only those exact prefix counts into a temporary workspace, never reads 2024 or 2025, and removes its temporary files on completion. Results are pending and must be added as a separate evidence record after verification.

Important distinction: the current Range run is a frozen Range v2 baseline screen, not yet a motif newly discovered from the historical Range feature sidecar. The next follow-up is to run the Range feature-snapshot discovery pass on development history, freeze the resulting motif registry, then replay those motifs on separate exploratory slices without promoting the same discovery window to independent OOS.


## Range snapshot capture from shared replay

The Blackbox Range v2 adapter now accepts an optional in-memory discovery sink. For every complete causal diagnostic window it emits the canonical `hes_blackbox_range_feature_snapshot_v1` record from the same Range engine evaluation used by replay, including 15m/1h/4h input-window hashes, regime, feature values and explicit research-only/no-outcome/no-authority flags. It does not write to production paths; the caller owns persistence in its isolated research workspace.

The adapter accepts the canonical Blackbox discovery `feature_definition` shape directly, including discovery-window-frozen quartile cutoffs. This allows the shared replay output to feed `discover_canonical_shadow_hypotheses` without translating or recomputing a second set of Range features. Snapshot capture is covered by the focused adapter tests. It is a discovery input only, not evidence of expectancy or independent validation.


Snapshot capture also supports a streaming callback, so large historical discovery windows can be written incrementally to a temporary research ledger instead of retaining every feature row in memory. This is the preferred mode for multi-year 15m replay.


## Reproducible 2021-2023 runner and coarse-to-fine Range screening

Reusable entry point: `scripts/run_shared_historical_hypothesis_replay_v1.py`.

- Copies exactly 105,120 15m, 26,280 1h and 6,570 4h Gate.io BTC_USDT rows, then fails closed unless the first open is 2021-01-01 and the final open is the last candle of 2023 for each timeframe. The copy loop stops at those exact row caps; 2024 and 2025 are not included.
- SDE Wave02 runs all three frozen hypotheses on the 2021-2023 4h development slice.
- Blackbox Range uses a coarse 4-bar (1-hour spaced decision) screen first. It discovers descriptive motifs from outcome-free 2021-2022 feature snapshots, then freezes RANGE-regime motifs and screens them on the later 2023 development slice. This is still development research, not independent OOS validation.
- Full 15m context is preserved for warmup and future outcome resolution while the decision rows are restricted to each chronological split. Outcome windows are hashed and Candidate/Entry/Outcome events share deterministic candidate IDs.
- Range engine/diagnostic evaluations are cached by timestamp and exact 15m/1h/4h input hashes across hypotheses, so the engine is evaluated once per unique market window. Discovery snapshots can stream to a temporary JSONL sink.

### First real SDE development replay

The first bounded VPS run completed the SDE component before the full-resolution Range component reached its 600-second runtime limit. The SDE ledgers contain:
- BULL-VOLATILITY-01: 6,570 rows; 10 resolved; 20bp assumed mean net R +0.2046; win rate 40%; PF 1.493.
- BEAR-VOLATILITY-01: 6,570 rows; 15 resolved; 20bp assumed mean net R -0.1297; win rate 20%; PF 0.739.
- RANGE-VOLUME-PROFILE-01: 6,570 rows; 74 resolved; 20bp assumed mean net R -0.0323; win rate 50%; PF 0.902.

These are small-sample historical development screens with unverified assumed costs. None is performance-eligible, Paper/Live evidence, or promotion evidence. The full-resolution Range attempt produced no completed Range ledger before timeout; its temporary workspace was explicitly removed. The reusable runner therefore defaults to a bounded stride-4 coarse screen before any later full-resolution finalist pass.


## SDE NO_TRADE reason decomposition

The SDE replay adapter now preserves the frozen signal evaluator while distinguishing:
- `REGIME_WARMUP_INSUFFICIENT_55_BARS`: true causal-label warmup.
- `REGIME_NOT_MATCHED:<label>`: the market is warmed up but is in a regime not accepted by that hypothesis.
- `SIGNAL_WARMUP_OR_ATR_UNAVAILABLE`: the signal-specific lookback/ATR is unavailable.

On the 2021-2023 development replay, the former combined reason decomposed into 2,839 TRANSITION labels and only 54 insufficient 55-bar warmup rows. This identifies regime suitability, not data warmup, as the dominant source of this SDE NO_TRADE funnel. Do not loosen regime gates solely to increase trade count; test any alternate regime policy as a separately frozen hypothesis on chronological data.


## First Blackbox Range motif screen — verified result

The 2021-2022 discovery pass emitted 16,640 complete, outcome-free feature snapshots: 708 labelled RANGE and 15,932 NO_TRADE. Sidecar SHA-256: `933b1fb951cc5ef3db9c2a36dffcd0d43ecc083325d6b68d3d78bf1015741072`.

From those snapshots, 60 RANGE-regime quartile motifs with minimum discovery support 100 were frozen and screened on the separate 2023 development slice at 15m stride 4 (one decision per hour). All 60 motif ledgers completed: 525,600 NO_TRADE events; zero Candidate, Entry or Resolved events. All 60 report hashes and event chains were independently verified, and every authority flag remained research-only.

Across motif-specific decisions, 521,684 were `DISCOVERED_MOTIF_NOT_SATISFIED`. The remaining 3,916 motif-matched decisions mapped to only 204 unique market timestamps: 106 rejected for `NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL`, 91 for `BOUNDARY_TOUCHES_NOT_PERSISTENT`, and 7 for `RANGE_WIDTH_OUT_OF_BOUNDS`. This indicates two separate bottlenecks: the frozen 2021-2022 motifs rarely recur in 2023, and when they do recur the current Range candidate gates still reject the window. No threshold relaxation is authorized from this screen; investigate these near-misses and compare the previously-read 2024 exploratory period before designing separately frozen alternatives.

The 2023 screen is a coarse development screen, not independent OOS, not Paper/Live performance and not promotion evidence. Costs were not used to rank these motifs because no trade outcomes were generated.


## Immutable resume and 2024 exploratory adapter

The shared core now checks an existing run's canonical report hash, run identity, authority flags, event count and hash chain before returning an immutable prior result. It does not call the adapter again for a verified completed run; partial, tampered or authority-invalid outputs fail closed. This makes long motif screens resumable without repeating completed hypotheses.

The separate `scripts/run_shared_historical_hypothesis_exploratory_2024_v1.py` consumes the frozen 2021-2022 Range discovery sidecar (pinned by SHA-256), copies only the exact 2021-2024 candle prefix and validates the final 2024 candle timestamp for each timeframe. It runs SDE Wave02 and the same frozen Range motifs on 2024 with split role `EXPLORATORY`. It never reads 2025. This period was previously read and is not independent OOS.


## Full-resolution Range candidate-generation evidence — 2026-12-22

A stride-4 replay is a coarse screen only. It is not sufficient to make a complete claim about the base engine's candidate count: full stride-1 scans found off-grid candidates that the stride-4 screen did not evaluate. For any candidate-generation audit, use stride 1 or a separately validated event-driven prefilter whose recall is demonstrated against stride 1.

Verified full stride-1 screens:
- 2023 development: 35,040 windows, 2 unique base-engine candidates (one Spot SHORT rejected by Spot economics; one LONG resolved at -1R).
- 2024 exploratory: 35,136 windows, 4 unique candidates (three Spot SHORTs rejected by Spot economics; one LONG resolved at -1R).
- Both 2023 and 2024 LONG outcomes were -1R. Costs remain unverified and this six-candidate sample is far too small for a performance claim.
- The previous stride-4 grid missed two 2023 and one 2024 candidate timestamps. All six full-resolution candidates matched 14–19 of the 60 frozen RANGE motifs (70–95% of the 20 available feature dimensions). Motif match counts are descriptive feature-bucket coverage, not independent predictive signals and not evidence that motifs create new opportunities.

Root-cause evidence:
- First-rejection buckets show the largest 2023/2024 funnel losses are `RANGE_CLASSIFIER_NOT_CONFIRMED` and `BOUNDARY_TOUCHES_NOT_PERSISTENT`.
- On the 2023 stride-4 near-miss set, all 204 unique motif-match timestamps were RANGE but failed at least one candidate gate. Touches were often plentiful but clustered too closely; only one of 106 sweep near-misses matched the diagnostic prior-sweep-wick/current-reclaim alternative.
- Do not relax the existing thresholds from these small exploratory samples. Investigate classifier and boundary-persistence behavior, and test any alternative as a separately frozen hypothesis with chronological replay, full outcome accounting and verified economic assumptions.


## Split-boundary exit-close ownership — Option A (approved 2026-12-22)

The split is half-open by **candle open time**. A candle whose open timestamp is strictly before `split.end_open_time_exclusive` belongs to the preceding split. If that final in-split candle resolves an open position, its close may equal the exclusive split boundary and the outcome remains RESOLVED in the preceding split.

Normative rules:
- Decision/entry/exit-candle open timestamps must remain strictly less than the split end.
- A resolved event records `event_time = exit_candle.open_time` and `exit_time = exit_candle.open_time + timeframe_seconds`.
- `exit_time == split.end_open_time_exclusive` is allowed (Option A); `exit_time > split.end_open_time_exclusive` is forbidden.
- No candle whose open timestamp is at or after the split end may be used to resolve the preceding split.
- If the final in-split candle does not resolve the position, the position remains CENSORED; do not borrow the next split's candles.
- The runner freezes `split_exit_close_policy = ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1` into run identity/report material and validates every RESOLVED event's exit close against the manifest timeframe and split boundary.

This rule is shared by Range 15m and SDE 4h adapters, the replay runner, and the append-only event ledger. Deterministic fixtures cover STOP, TARGET and TIME exits whose candle close equals the split end for both adapters, plus runner acceptance at equality and rejection beyond the boundary.


## SDE shared-replay identity wiring — 2026-12-22

The SDE Wave02 adapter now freezes its complete eligible 4h decision selection and assigns occurrence ordinals before any regime/signal/candidate/outcome branch. Each decision event carries a run-scoped occurrence key and the hash of its dataset/split/timeframe/selection manifest. The shared runner injects the frozen run context and enforces exact decision coverage, ordered contiguous ordinals, unique occurrence keys, consistent manifest hash, and 4h timeframe. Per-split manifest hashes and row counts are retained in the report.

Exact code/test head `8b582efd6b7067d2cf78760bd5bc3dae94208934` passed: replay contract 51 tests; Journal validator 47 tests; full repository 2,294 passed / 1 skipped / 113 subtests; Dashboard Single Path; Browser Render Smoke. This closes the SDE adapter's evaluation-selection/occurrence-identity connection to the shared Blackbox research replay path. It does **not** close Range adapter wiring, canonical Journal writer integration, structural opportunity identity, or statistical/tournament eligibility. The 2025 holdout remains sealed; no deployment or activation.
