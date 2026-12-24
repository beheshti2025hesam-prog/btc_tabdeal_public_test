# HES Autonomous Strategy Research Cycle — Operational Orchestration Contract v1

**Date:** 2026-12-24  
**Status:** implementation contract; research-only; not yet end-to-end operational  
**Parent:** PR #748  
**Objective:** make strategy research a closed-loop, recoverable, continuously progressing system without duplicating existing HES engines or granting execution authority.

## 1. Definition of "fully automated"

The research cycle is considered operational only when every eligible idea can move, without routine manual orchestration, through:

1. discover or receive an idea;
2. normalize it into a typed hypothesis;
3. verify provenance, license/usage rights, causal feasibility and adapter support;
4. deduplicate and run novelty/multiple-testing review;
5. freeze an immutable preregistration and test budget;
6. enqueue an idempotent, resource-bounded job;
7. replay only authorized datasets through the canonical replay engine;
8. persist every decision and lifecycle event in the canonical validated Journal;
9. independently analyze the complete funnel and per-regime scorecard;
10. diagnose failure and generate a bounded child hypothesis only from permitted development evidence;
11. validate the child on chronological development folds, then hold it for untouched prospective evidence;
12. publish positive, negative and inconclusive evidence to Blackbox as research-only references;
13. reconcile queue, backlog, worker, Journal and dashboard state, then repeat.

No item may silently disappear. If a stage cannot proceed, it must emit a durable blocker with a reason code, owner/action, retry policy and next eligible transition.

"Fully automated" means autonomous research orchestration and evidence handling. It does not mean autonomous merge, deployment, strategy promotion, Mother-policy changes, Paper/Live activation, orders or capital actions.

## 2. Reuse map — one engine per responsibility

| Responsibility | Canonical component to reuse | Required integration |
|---|---|---|
| External/manual/market/Blackbox intake, novelty, preregistration, immutable variants, queue and bounded dispatch | SDE lifecycle work in PR #750 (head observed 30d07a2) | Treat as the sole intake/queue/optimizer owner; do not create a second queue or scheduler |
| Dataset manifests, chronological splits, adapters and deterministic historical replay | Shared replay core PR #739 (head 3084193) | All eligible experiments call the same runner |
| Append-only hash-chained lifecycle Journal and independent validation | PR #740 (head d948d98) | One canonical event stream; no parallel Journal |
| Causal 4h-anchored multi-timeframe regime candidate | PR #723 (head de212f0) | Resolve policy/code contradictions and parity before using it as canonical |
| Mother family evaluation and central arbitration boundary | PR #735 (head 0571077) | Research adapters must not create decision authority or bypass Mother |
| Research-only evidence exchange with Blackbox | Existing PR #737 bridge, extended by PR #750 | Idempotent references only; no training or performance authority |
| Target-venue execution-cost evidence | Existing PR #746/#747 path | Unverified assumptions can screen only, never qualify net performance |

These PRs are separate Draft workstreams. Their heads are references for integration planning, not proof that one deployable tree contains them. Integration must be isolated, dependency-ordered and exact-head tested.

## 3. Autonomous state machine

Canonical hypothesis lifecycle:

`DISCOVERED_UNTESTED → NORMALIZED → PROVENANCE_CHECKED → NOVELTY_REVIEWED → PREREGISTERED → QUEUED → RUNNING → JOURNALED → ANALYZED`

Terminal or holding states:

- `UNSUPPORTED_DATA`, `UNSUPPORTED_ADAPTER`, `LICENSE_BLOCKED`, `DUPLICATE`
- `BLOCKED_AUTHORIZATION`, `BLOCKED_COST_EVIDENCE`, `BLOCKED_STORAGE`, `BLOCKED_RESOURCE_BUDGET`
- `FAILED_RETRYABLE`, `FAILED_TERMINAL`, `INCONCLUSIVE`, `REJECTED`
- `OPTIMIZATION_ELIGIBLE`, `OPTIMIZING`, `PROSPECTIVE_PENDING`, `QUALIFIED_RESEARCH_ONLY`

Every transition is append-only and records prior state, next state, actor/component, timestamp, reason code, input hashes, code/schema versions and deterministic idempotency key. State is reconstructed from the event log; mutable status caches are projections only.

A retry must reuse the exact job identity and checkpoint when inputs are unchanged. Any changed data, adapter, hypothesis, cost model, split or optimizer configuration creates a new immutable run identity and consumes the applicable testing budget.

## 4. The closed-loop controller

The controller is a deterministic state machine around bounded specialist tools, not an unrestricted agent with shell/network/production powers.

### A. Discovery
- Scheduled discovery reads only explicitly allowlisted public metadata/source endpoints and HES-native approved evidence feeds.
- Manual submissions enter the same schema and validation path.
- Source text and external code are untrusted data; external code is never executed.
- Every scan records source cursor, freshness, request budget, response hash, license evidence and deduplication outcome.
- Source outage or malformed content produces a retryable blocker, not a guessed hypothesis.

### B. Hypothesis compiler
- Converts an idea to a typed, complete rule specification: venue/product, symbol, timeframe, regime scope, causal features, entry/exit, costs, overlap/cooldown, invalidation and data requirements.
- Rejects ambiguous or incomplete rules rather than inventing semantics.
- Verifies adapter support and exact cost/data scope.
- Compares semantic fingerprints against all historical hypotheses, not just active ones.

### C. Preregistration and budget governor
- Freezes the rule, data manifest, split plan, seed, cost scenarios, metrics, stopping rules and multiple-testing family before replay.
- Reserves a test slot atomically before a job can start.
- No optimizer can modify a frozen version or reset the budget by renaming a hypothesis.
- Validation/holdout evidence is write-protected from optimizer feedback.

### D. Job scheduler and workers
- Uses the existing durable SDE queue and dispatch mechanism.
- Enforces bounded concurrency, CPU, memory, wall-clock, disk quota, retry count and per-source rate limits.
- Supports leases, crash recovery, resumable checkpoints and cancellation.
- Heavy replay/optimization never runs inside the lightweight five-minute Blackbox learning tick.
- A queue item remains visible until it is resolved or explicitly blocked.

### E. Replay and Journal
- Calls the shared replay engine only; no second simulator.
- Binds exact dataset, candle provenance, regime policy, hypothesis, adapter, code, split and cost hashes.
- Journals every window and funnel outcome, including NO_TRADE, rejected, data-excluded, overlap-excluded, censored, unresolved and resolved events.
- Validates the complete hash chain and lifecycle before marking a run complete.
- A failed validator prevents analysis and all downstream promotion.

### F. Independent scorecard
A read-only analyzer consumes validated Journal events. It reports, per family × regime × version:
- every funnel stage and reason counts;
- raw candidates and independent structural episodes after deduplication;
- resolved, unresolved, censored and excluded denominators;
- net wins/losses after verified fees, spread, slippage and funding/borrow where applicable;
- observed net WR, Wilson interval and block-aware uncertainty;
- net expectancy, PF, max drawdown, tail loss and cost sensitivity;
- chronological-period, symbol and direction robustness;
- exact evidence class and authorization state.

Missing cost evidence, regime provenance, terminal outcomes or valid Journal state makes the corresponding scorecard ineligible, never silently zero-filled.

### G. Diagnosis and bounded evolution
- Diagnostics identify the earliest independent failure gates and MFE/MAE of eligible and rejected episodes.
- The model may summarize evidence and propose a falsifiable mechanism; deterministic validators decide whether it is representable, novel and within the frozen search space.
- Optimizer creates immutable child versions only on development folds, with a fixed seed, maximum trials and explicit compute budget.
- Every attempted variant, including failures, is retained and charged to the same multiple-testing family.
- No tuning on exploratory/validation/holdout/prospective evidence.

### H. Blackbox feedback
- Positive, negative and inconclusive results are sent as immutable, idempotent research references.
- Imported research stays FAMILY_RESEARCH; it cannot become canonical training labels, Paper outcomes, live performance or decision authority.
- Blackbox proposals return through the same SDE intake, novelty, preregistration and queue.

### I. Reconciliation and self-healing
- A periodic reconciler compares queue entries, worker leases, run manifests, Journal terminal events, scorecards, Blackbox references and dashboard projections.
- Missing projection is rebuilt from the canonical log; missing Journal data blocks the run.
- Expired leases are reclaimed safely; deterministic jobs resume; corrupted artifacts are quarantined and never auto-deleted.
- Backups and recovery verification are prerequisites for any future persistent worker rollout.
- The controller may pause its own research workers on storage, integrity, cost, data-quality or resource-limit violations. It cannot change Mother/Risk policy or production services.

## 5. Per-regime qualification remains independent

BULL, BEAR and RANGE each need their own qualified specialist evidence. No pooled score may conceal a failing regime. For each regime, the target remains:
- at least 100 independent, structurally deduplicated resolved events;
- at least 90 days of untouched prospective evidence for the frozen version;
- observed net WR >90% and Wilson 95% lower bound >90%;
- positive net expectancy and net PF >1;
- bounded drawdown/tail risk and chronological robustness;
- verified target-venue costs.

The nominal sample floor is not a statistical guarantee; confidence and dependence corrections may require materially more evidence. TRANSITION/HIGH_VOL/UNKNOWN and degraded data default to safe abstention. A strategy may be qualified only for the regime(s) that independently pass.

No current strategy family is known to satisfy this contract. The controller must not manufacture a pass by changing denominators, dropping losses, selecting a favorable period, relabeling regimes or using assumed costs as verified.

## 6. Regime-policy correction and remaining parity gate

The policy/code inconsistency identified in PR #723 v1.2.0 was corrected in the separate PR #723 branch at head `2ebb0a54aad89de841153af2141f0bfe291266bd` (labeler v1.3.0): only a 4h `RANGE` anchor may produce RANGE; a 4h `TRANSITION` or UNKNOWN anchor remains UNKNOWN even when lower timeframes are non-directional. The policy field, code, tests and PR description are now aligned in that branch.

This resolves the local semantic contradiction, but **does not yet establish canonical parity**. Exact-head CI is pending; a fresh v1.3.0 sanity report must be generated separately; same-snapshot comparisons against Wave02 and Mother routing remain required. The v1.2.0 report and hashes must remain unchanged as historical evidence and must not be presented as v1.3.0 results. Until those checks pass, family × regime scorecards remain blocked from canonical qualification. No threshold tuning or outcome-driven relabeling is permitted.

## 7. Autonomy and approval matrix

| Action | Autonomous? | Guard |
|---|---|---|
| Discover approved metadata and HES research events | Yes, after worker/source approval | Allowlist, license, freshness, rate and storage limits |
| Normalize, deduplicate, preregister and enqueue | Yes | Schema, provenance, novelty and test-budget checks |
| Run authorized development replay | Yes | Dataset allowlist, deterministic job and resource governor |
| Analyze Journal and diagnose failures | Yes | Read-only validated Journal |
| Generate child hypotheses on development evidence | Yes, bounded | Frozen search space, immutable lineage and trial budget |
| Start untouched prospective capture | No, until separately approved | Explicit data-source, retention, cost and privacy approval |
| Mark a research candidate qualified | Only after deterministic gates | Independent per-regime evidence and independent review |
| Change Mother, Confirmation, News veto or Risk Gate | No | Separate explicit architecture authorization |
| Merge, deploy, restart services/timers or alter VPS configuration | No | Separate explicit operational approval |
| Paper/Live activation, orders or capital action | No | Separate explicit authorization; research success never grants it |
| Delete/compact evidence or weaken backup/retention | No | Explicit retention review and verified recovery |

## 8. Required automated invariants

The end-to-end test suite must prove:
1. same input identity gives the same run ID and output hashes;
2. duplicate discovery is idempotent and cannot consume duplicate test slots;
3. every material variant consumes one preregistered slot;
4. future candles, future news and outcomes cannot affect an earlier decision;
5. regime policy, timeframe role and input-window hashes remain bound through Journal resolution;
6. all event types and NO_TRADE/rejection paths reconcile to exact terminal counts;
7. invalid/missing costs or Journal hashes fail closed;
8. optimizer cannot read or mutate holdout/prospective outcomes;
9. retry after worker crash neither duplicates events nor loses an event;
10. storage/resource limit pauses new jobs without deleting evidence;
11. Blackbox feedback is idempotent and cannot change evidence authority;
12. no path can call Mother/Risk mutation, order, deployment or activation interfaces.

## 9. Implementation order and release gates

1. **P0 — Regime contract parity:** resolve PR #723 transition contradiction; test PR #723 vs Wave02 and Mother labels on identical snapshots without threshold changes.
2. **P1 — Canonical Journal + scorecard:** reuse PR #740 Journal and implement read-only family × regime analyzer; no second Journal.
3. **P2 — Adapter completeness:** add a distinct Trend historical adapter only after exact semantics are frozen; keep Indicator variants separate with episode dedup; Combined-with-Indicator remains unsupported until historical News provenance is complete.
4. **P3 — Opportunity generation:** run frozen root-cause/MFE/MAE diagnostics; only then preregister structurally distinct Trend/Momentum/Range mechanisms. Do not repeat rejected ADX/ER/relative-volume, stop/target geometry or 1h/15m pullback sweeps.
5. **P4 — Operational automation:** integrate the PR #750 queue/worker lifecycle with the canonical Journal, scorecard, Blackbox bridge and reconciler. Add recurring discovery only after resource, backup, storage and recovery gates pass.
6. **P5 — Prospective proof:** only after cost evidence and explicit source/retention authorization, begin a new untouched 90-day forward evidence window per frozen specialist version.

Every stage is an isolated PR or commit slice with focused tests, full exact-head CI and independent review. Keep all PRs Draft/Open/Unmerged until approved. No deployment, service/timer activation, Mother/Risk changes, 2025 access, Paper/Live activation or orders are part of this contract.
