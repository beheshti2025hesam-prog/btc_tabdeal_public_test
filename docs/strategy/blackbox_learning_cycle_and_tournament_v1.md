# Blackbox Learning-Cycle Integration & Continuous Tournament V1

**Status:** implemented in the stacked development branch; shadow/research-only; not deployed to the active release.

## 1. Reuse the existing five-minute learning loop

The existing `hes-strategy-learning-loop.service` is the single integration point. Each successful cycle now:

1. Refreshes the existing decision, NO_TRADE and indicator-family learning projections.
2. Reads the canonical journals and appends compact source references to `blackbox_experience_memory_v1.jsonl`.
3. Discovers regime-conditioned motifs from the existing indicator shadow journal and appends immutable `DISCOVERED` events to `blackbox_hypothesis_events_v1.jsonl`.
4. Audits the existing Trend Breakout and Range Mean Reversion family journals.
5. Runs the paired OOS tournament only for hypotheses that have been explicitly preregistered and moved to `TESTING`.
6. Adds hashes and a fail-closed Blackbox status to the existing learning-loop report.

Memory and hypothesis writes use file locks, stable event identities and exact-replay suppression. A repeated cycle must not duplicate a source event. Full source rows remain in their canonical journals.

## 2. Evidence intake and eligibility

The continuous family audit snapshots the canonical family report and each journal SHA. It cross-checks family IDs, candidate linkage, event counts and outcome counts. It records rejected evidence with explicit reasons.

An outcome can enter the paired tournament only when all relevant evidence is present:

- Gate-approved candidate and resolved outcome linkage
- Verified, finite net-R and a matched baseline net-R for OOS, with a baseline source hash
- Explicit verified cost-model status plus separate fee-schedule and slippage-evidence hashes
- Explicitly verified costs (not a fixed fee/slippage assumption)
- Complete source and run provenance
- Frozen preregistration and source-manifest hashes
- Explicit TRAIN/OOS role
- Independent, chronological, purged OOS evidence
- At least two OOS regimes
- Independently validated short economics for SHORT hypotheses

Existing family outcomes with `performance_eligible=false`, `costs_verified=false`, or no paired net-R are retained as research evidence but excluded from training and tournament statistics.

## 3. Continuous competition

Each learning cycle scans the family journals for event-level evidence carrying a hypothesis ID and the frozen evidence metadata. It aggregates paired TRAIN and OOS net-R arrays, then calls the existing exact paired sign-test evaluator with Holm correction per multiple-testing family.

- `DISCOVERED` is not automatically preregistered.
- Only `TESTING` hypotheses with complete evidence are evaluated.
- Statistically significant paired underperformance becomes `REJECTED`.
- Acceptance requires all data, cost, provenance, regime and statistical gates.
- Missing or weak evidence remains `INCONCLUSIVE`.
- A new evidence hash is required before an inconclusive hypothesis is re-opened.
- Status transitions are append-only and evidence-hashed.

The report is written to `blackbox_continuous_tournament_v1_report.json`. The one-shot entry point is `scripts/run_blackbox_tournament_cycle_v1.py`; the combined memory + tournament entry point is `scripts/run_blackbox_learning_cycle_v1.py`.

## 4. Current live-source findings (2026-11-18)

The active Gate.io strategy evaluator is producing paper outcomes, but the current sample is not admissible tournament evidence:

- 29 strategy outcomes exist; the inspected recent rows have `final_gate_decision=NO_TRADE` and `performance_eligible=false`.
- Their risk context explicitly labels fee/slippage assumptions as unverified.
- The independent 1m precision journal has 2 paper outcomes; both label the cost model `ASSUMPTION_BASED_NOT_VERIFIED`.
- Trend Breakout and Range Mean Reversion family journals have 15 and 14 outcomes respectively; both report zero performance-eligible resolved outcomes.
- No current family outcome contains a verified matched net-R baseline or independent purged OOS metadata.

Therefore the runtime correctly reports `WAITING_FOR_VERIFIED_FAMILY_EVIDENCE` and `WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE`. It does not promote, rank, train, tune thresholds, issue signals, or execute orders.

## 5. Validation

- Live-source read-only dry-run indexed **9,205** canonical experience references, including 30 Trend Breakout journal events and 28 Range Mean Reversion journal events.
- The memory ledger appended all 9,205 references once; replay appended zero and recognized 9,205 exact replays.
- Discovery produced 35 motifs; hypothesis-ledger replay appended zero duplicates and recognized all 35 exact replays.
- Training-eligible labels: **0**.
- Family audit verified both journal SHA-256 hashes and exact candidate/outcome counts (Trend Breakout 15/15; Range Mean Reversion 14/14). Verified eligible outcomes: **0** for both.
- The current family records are rejected for missing gate approval, verified fee/slippage provenance, net-R and matched baseline, TRAIN/OOS split, preregistration, and (for SHORT) independent short economics. The runner reports waiting states instead of ranking or accepting.
- One-shot integration against a temporary copy of live evidence completed successfully; no production journal or service was written.
- Focused Blackbox tests: **16 passed**. Combined existing strategy suite plus Blackbox tests: **226 passed, 7 subtests passed**. Python compilation passed.

## 6. Release boundary

This branch adds code and tests only. The production `/opt/hes-trade-agent` checkout is dirty and is not modified. The active immutable release and running services remain untouched. Deployment into the five-minute learning loop requires the normal release approval and exact-head CI/review gate. Until then, the current forward-paper observers continue collecting their existing research records; no claims of verified performance are made.


## 7. Range feature discovery intake (2026-12-21)

The discovery loop now has a second, independent source adapter for the Range v2
shadow replay. The Range replay writes a deterministic JSONL sidecar
`blackbox_range_feature_snapshots_v1.jsonl` containing every window whose independent
multi-failure diagnostic is COMPLETE. Each row is bound to the exact closed 15m/1h/4h
input-window hashes, observation time, family/policy version and a descriptive regime
label: RANGE only when the Range classifier, trend-strength and higher-timeframe
pressure checks pass; otherwise NO_TRADE. It contains no outcome or net-R label.

The Blackbox discovery reader validates the row schema, unique event IDs, timestamp,
source scope, all three input hashes, numeric feature values, and all research/authority
flags before using the snapshots. The file is rebuilt atomically from the read-only
candle replay; the active strategy policy, Mother routing, Confirmation, Risk Gate,
Paper/Live state and order path are not changed. The new motifs remain DISCOVERED
research hypotheses only and still require frozen preregistration plus independent
chronological purged OOS evidence, verified costs and the existing tournament gates.



## 8. Mandatory historical replay of discoveries — 2026-12-21

Blackbox discovery is not complete when it emits a DISCOVERED motif. Every new hypothesis must enter a separate research-only historical replay queue and receive deterministic simulation against the suitable authorized historical datasets already held by HES. Store the replay's full funnel, including NO_TRADE/rejected windows and reasons, candidate lifecycle, cost scenarios, uncertainty, regime/time-period breakdown and provenance hashes. A hypothesis not replayed is DISCOVERED_UNTESTED.

The historical replay experiment ledger is separate from canonical experience memory and verified Paper/OOS performance cohorts. SDE research references and FAMILY_RESEARCH events are not historical replay outcomes, Paper fills, or independent OOS evidence. Replay outputs may support reject/inconclusive/advance decisions, but acceptance still requires frozen preregistration, independent chronological purged OOS evidence, verified costs and all existing tournament gates. Historical simulation never grants candidate, Mother, Confirmation, Risk, training, Paper/Live or execution authority.

Use two-stage compute: screen all discoveries cheaply and deterministically; run full bootstrap/statistical tests only for survivors. Never tune on a holdout or weaken evidence thresholds to save time. Current SDE Wave 02 history covers 2021–2024 (2021–2023 development, 2024 exploratory); 2025 remains sealed/unread/unauthorized. See the canonical protocol linked above.
