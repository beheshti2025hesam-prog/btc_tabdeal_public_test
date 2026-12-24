# SDE Autonomous Strategy Discovery & Evolution Engine v1

**Recorded:** 2026-12-23  
**Status:** architecture contract / research-only / implementation not yet complete  
**Target base:** shared SDE + Blackbox replay PR #739, isolated branch  
**Purpose:** close the gap between discovering an idea and producing reproducible, independently credible strategy evidence.

## 1. Owner requirement

SDE must become a continuously operating research engine with two equal intake paths:

1. **Automatic discovery:** regularly discover recent strategy mechanisms from approved public research sources and discover new causal patterns from HES's own market-feature/event evidence.
2. **Manual submission:** allow the project owner to submit a strategy idea, rule set, parameterized definition, or source reference for the same evaluation pipeline.

Every accepted intake must be normalized, novelty-reviewed, frozen/preregistered, queued, replayed against authorized historical data, diagnosed, and either rejected, marked inconclusive, or advanced. The engine should search for useful improvements to a strategy while preserving every tested version and the reason for each change. Promising evidence and failure lessons must flow into Blackbox with source hashes and strict evidence-class labels. Blackbox-generated hypotheses must also be able to return to the same SDE queue.

A registry entry, memory append, discovery report, or green CI alone is not a completed experiment. `DISCOVERED_UNTESTED` is an explicit outstanding state.

## 2. Reuse-first baseline — do not rebuild

The implementation must compose existing HES work:

| Existing component | Reuse contract | Gap to close |
|---|---|---|
| SDE-01 charter/registry (PR #715) | Existing study inventory, research scope and hypothesis records | Canonical intake API/schema for automatic and manual submissions |
| Novelty/multiple-testing control (PR #724) | Novelty review, frozen family size, one slot per exact rule/variant | Connect every discovery/optimizer trial to the same accounting; never reset the family by renaming variants |
| Frozen BULL/BEAR/RANGE hypotheses and SDE-01 scoring (PR #725) | Preserve results and rejection reasons; no retuning old results | New versions must be distinct preregistrations and consume new test budget |
| Order-flow research (PRs #726/#727) | Reuse validated provenance and quarantine decisions | Do not use order-flow features whose archive semantics are unresolved |
| SDE-04/05/06 research (PRs #730–#732) | Reuse funding, CUSUM, seasonality and data-quality study evidence | Keep descriptive findings separate from directional alpha and trade performance |
| SDE Wave02 (PRs #741, #743–#745) | Reuse six immutable journals, funnel diagnostics, proposal identity and outcome-quality reviews | Preserve the Wave02 2025 sealed boundary and existing event history |
| SDE → Blackbox bridge (PR #737) | Reuse idempotent research-only FAMILY_RESEARCH references | Add structured replay-result and mutation-lineage references; do not mark them training/performance eligible |
| Range feature discovery (PR #738) | Reuse causal feature snapshots and canonical discovery reader | Generalize discovery intake beyond Range motifs without duplicating engine features |
| Shared historical replay (PR #739) | Reuse dataset manifests, frozen hypotheses, chronological splits, adapters, deterministic runner and hash-chained events | Add general queue/orchestration, generic adapter contract, optimization loop and complete operational intake |
| Blackbox five-minute learning/tournament cycle | Reuse as the lightweight integration/reporting point after approval | Heavy replay/optimization must run as bounded queued research jobs, not on every five-minute learning tick |

All referenced PRs are currently Draft/open/unmerged in the inspected repository state. This specification does not claim that their code is present in the active release.

## 3. Target architecture

### 3.1 Intake layer — automatic + manual

**Automatic sources**
- Approved source registry for recent public papers, research notes, reputable technical publications and license-compatible open-source strategy descriptions.
- HES-native discovery feeds: Range feature snapshots, SDE regime/feature studies, validated order-flow evidence when available, Blackbox motif/hypothesis events, and recurring NO_TRADE/rejection diagnostics.
- Each source record stores canonical URL or internal artifact reference, publisher/author, publication/update time, retrieval time, license/usage status, source content hash, extracted mechanism summary and discovery-run ID.
- Deduplicate by normalized mechanism fingerprint and novelty review against the legacy registry, existing hypotheses, prior variants and known strategy families.
- External code is never executed directly. Copyrighted/proprietary logic is not copied; only permitted descriptions or independently derived, provenance-linked hypotheses enter research.

**Manual source**
- A dedicated owner submission path accepts natural-language idea, exact rule specification, parameter ranges, uploaded/source artifact reference, or an existing strategy to reproduce.
- Manual and automatic submissions converge on the same canonical schema, validation, novelty, preregistration, queue, replay, optimizer and Blackbox feedback path. Manual submission does not bypass any gate.
- If a submission cannot be represented by an existing approved adapter, mark `UNSUPPORTED_ADAPTER` and request/plan a reviewed adapter; never approximate the user's rules silently.

### 3.2 Canonical hypothesis and strategy-version registry

Every hypothesis version is immutable and content-addressed. Required fields include:
- stable hypothesis ID, semantic version, parent hypothesis/version and change/ablation reason;
- discovery mode (`AUTO_EXTERNAL`, `AUTO_MARKET`, `BLACKBOX_RETURN`, `MANUAL`), source references and hashes;
- market/venue/symbol/timeframe and authorized dataset requirements;
- causal feature definitions, regime scope, entry trigger, next-bar execution rule, direction, stop/target/time exit, overlap/cooldown and invalidation rules;
- exact parameter search space and allowed mutations (if optimization is enabled);
- cost model with explicit `VERIFIED` or `ASSUMPTION_ONLY` provenance;
- preregistration, split plan, test-family ID/slot and code/adapter version hashes;
- authority flags fixed to research-only.

Suggested lifecycle:
`DISCOVERED → NOVELTY_REVIEW → READY_TO_FREEZE → FROZEN → QUEUED → RUNNING → SCREENED → OPTIMIZATION_ELIGIBLE → OPTIMIZING → INDEPENDENT_VALIDATION_PENDING → ACCEPTED | REJECTED | INCONCLUSIVE | DEFERRED`.

A newly received idea that has not reached replay remains visible as `DISCOVERED_UNTESTED`, with age, blocker and next action. Rejected hypotheses are retained; they are not silently deleted or resurrected under a new ID.

### 3.3 Research queue and scheduler

- One durable, append-only, idempotent queue shared by automatic discovery, manual submissions and Blackbox returns.
- Deterministic job identity binds hypothesis hash, dataset manifest, split plan, adapter/code hashes, cost scenarios and optimizer configuration.
- Priority: owner-submitted experiments can be promoted in queue order; overdue `DISCOVERED_UNTESTED` items and Blackbox-returned hypotheses remain visible and cannot disappear behind new discoveries.
- Bounded worker concurrency, per-run CPU/time/memory limits, resumable checkpoints, lock/lease expiry, cancellation and explicit `FAILED_RETRYABLE` / `FAILED_TERMINAL` states.
- Cheap deterministic screening runs first for every eligible hypothesis. Expensive bootstrap, parameter search and robustness analysis run only for survivors and within the frozen compute/test budget.
- Cadence is configuration, not an unreviewed new daemon: source discovery may run daily/weekly; lightweight queue/report reconciliation may reuse the existing learning-cycle integration; long replay/optimization runs execute as isolated jobs. Do not install or activate a timer/service until its resource budget and operational approval are separately validated.

### 3.4 Historical replay and diagnosis

Use the shared replay core in PR #739 and the validated Journal writer/validator path rather than creating a second simulator. Every run must preserve:
- exact dataset prefix and manifest hashes, access class, source provenance, candle quality and excluded rows;
- frozen hypothesis/preregistration and adapter/code hashes;
- chronological split selection, purge/embargo, split reset, next-bar execution and the already-approved Option A exit-candle boundary contract;
- every evaluation window, NO_TRADE, rejection, gate/failure reason, proposal, candidate, entry, exit, overlap exclusion, censor and data exclusion;
- raw and deduplicated opportunity counts, resolved sample count, direction/regime/time-period breakdown and all cost scenarios;
- replay journal hash chain, deterministic run ID and idempotent exact replay behavior.

No future candle, outcome label, or post-decision feature may enter the signal. Dataset authorization is per manifest; the engine must not assume that every file in an archive is authorized.

### 3.5 Controlled improvement / optimizer

The optimizer proposes new immutable child versions; it never edits a frozen hypothesis in place.

- Search only preregistered parameter ranges and explicitly allowed rule mutations/ablations.
- Every materially different rule or parameter variant is a separate hypothesis/test and consumes the predeclared multiple-testing budget.
- Use deterministic, bounded coarse-to-fine search (grid/random or a lightweight evolutionary search) with a frozen seed, maximum trials and compute budget. Prefer existing standard-library infrastructure; no large optimization framework is required for v1.
- Tune only on development folds using nested chronological walk-forward validation. The exploratory/validation/final holdout is not an optimizer feedback channel.
- Record each mutation: parent hash, changed fields, reason derived from prior diagnostics, trial slot, seed, objective components, and whether the change improved or degraded each metric.
- Keep an untouched independent validation set. If a validation set has been inspected for selection/tuning, it is consumed and must be relabeled; it cannot later be called pristine OOS.
- Preserve failed variants and negative ablations as Blackbox learning evidence; do not cherry-pick only winners.

### 3.6 Objective: high win rate without metric gaming

The long-term owner objective of greater than 90% win rate is retained as an aspiration and a strict evidence claim only when statistically supported. The optimizer must not maximize raw win rate alone.

**Hard qualification constraints** (versioned and preregistered):
- minimum resolved sample support (existing project gate: at least 100 resolved positions for a strategy acceptance claim; higher sample sizes may be required by confidence/uncertainty);
- if claiming >90% win rate, observed net win rate >90% and Wilson 95% lower confidence bound >90% on untouched independent validation;
- positive net expectancy, net profit factor >1, and all predeclared drawdown/tail-risk/turnover limits;
- stability across chronological periods and relevant BULL/BEAR/RANGE/transition regimes, with enough samples to support each claim;
- realistic cost treatment. Assumed costs may be used for conservative screening but cannot qualify net performance; exact target-venue fee, slippage and funding evidence must be verified for final qualification;
- family-wise/multiple-testing correction and complete provenance.

**Ranking among qualified candidates** is multi-objective/Pareto-based: net win rate and its lower confidence bound, net expectancy, net PF, drawdown, tail loss, cost sensitivity, trade frequency and regime/period robustness. A strategy with a high win rate but negative expectancy, poor PF or unacceptable tail loss is rejected. No target is reached by changing the denominator, dropping losses, hiding NO_TRADEs, or reusing a holdout.

### 3.7 Two-way Blackbox feedback

**SDE → Blackbox**
- Send compact, immutable references to hypothesis versions, replay reports, mutation lineage, failure diagnostics and positive/negative findings.
- Preserve `FAMILY_RESEARCH` / historical-research evidence classes. Historical simulations are not Paper fills, verified OOS outcomes, canonical training labels or live-performance evidence.
- Blackbox may use research references to prioritize what to investigate; it cannot turn them into training eligibility, performance qualification or decision authority.

**Blackbox → SDE**
- Blackbox may emit a hypothesis proposal with source experience IDs, reason, regime, mechanism fingerprint and evidence hashes.
- SDE validates novelty, provenance, authority, preregistration and test budget before queueing it. No direct mutation of an active strategy or Mother policy.
- Feedback is idempotent and bidirectional; the source and destination journals link to one another without cyclicly promoting unvalidated claims.

## 4. Data and evidence boundaries

- Wave02 baseline: Gate.io Public Spot BTC_USDT 4h, 8,766 closed rows from 2021–2024; 2021–2023 development, 2024 exploratory and already inspected. 2024 is not an untouched final holdout.
- Wave02 2025 remains sealed, unread and unauthorized. Do not access it without separate explicit owner authorization and revised preregistration.
- Other historical archives/timeframes must be independently inventoried for integrity, provenance, venue semantics, timeframe continuity and access class before use.
- SDE research, Blackbox `FAMILY_RESEARCH`, historical replay, verified Paper outcomes and independent OOS performance remain separate evidence classes.
- Gate.io public data or assumed fee/slippage cannot stand in for exact-scope Tabdeal execution costs. Unverified cost evidence blocks performance qualification.
- Order-flow features remain quarantined where historical depth reconstruction/semantics are unresolved (including the known 2024 Gate.io depth compatibility issue).

## 5. Dashboard / operator visibility

Expose concise research-lab metrics without replacing existing dashboard sections:
- auto discoveries, manual submissions, Blackbox returns and novelty duplicates;
- counts and age of `DISCOVERED_UNTESTED`, queued, running, failed, rejected, inconclusive and validation-pending items;
- experiments/trials consumed versus preregistered multiple-testing budget;
- per-version win rate + Wilson interval, resolved sample count, net expectancy, PF, drawdown/tail risk, cost status and regime/period stability;
- mutation lineage and exact reason for improvement/regression;
- Blackbox append/replay status, source hashes and evidence class;
- top NO_TRADE/rejection bottlenecks and unsupported adapter/data blockers.

Do not present a single “best win rate” without sample count, uncertainty, costs and independent-evidence status.

## 6. Phased implementation plan

**P0 — Reuse audit and contract closure**
1. Reconcile PR #715/#724–#727/#730–#732/#737–#745 and the existing five-minute Blackbox learning/tournament loop against this target.
2. Close PR #739 source-contract gaps and integrate the append-only Journal writer/validator only after exact-head CI and independent review.
3. Freeze canonical intake, hypothesis-version, queue/job, optimizer-trial and SDE↔Blackbox feedback schemas.

**P1 — Manual intake + durable queue**
1. Accept a manual idea/specification and create an immutable registry record.
2. Validate schema/adapter support/novelty/preregistration and queue it.
3. Replay the first manually submitted hypothesis through the shared historical runner, including complete event journal and report.

**P2 — Automatic discovery**
1. Add allowlisted external source registry and publication-aware discovery scanner.
2. Add HES-native feature/motif and Blackbox-return discovery connectors.
3. Deduplicate/novelty-review and enqueue every eligible discovery; publish `DISCOVERED_UNTESTED` backlog metrics.

**P3 — Controlled optimizer**
1. Add deterministic bounded child-version generator and ablation/parameter search.
2. Bind every trial to preregistration and multiple-testing budget.
3. Run nested development-only walk-forward screening and retain all failures.

**P4 — Blackbox loop + operational cadence**
1. Add bidirectional, idempotent research-reference exchange.
2. Integrate lightweight status into the existing learning cycle; isolate long jobs.
3. Only after operational review, configure recurring discovery/replay cadence and dashboard visibility.

## 7. Definition of done

- Both automatic and manual intake paths work end-to-end through the same pipeline.
- Every eligible discovery is either replayed or visibly blocked with a stable reason; no silent backlog.
- A strategy's tested version is immutable; every optimization change creates a child with reproducible lineage.
- Replay outputs are deterministic, complete, idempotent and independently verifiable.
- Statistical, cost, sample-size, holdout and multiple-testing rules cannot be bypassed by the optimizer or Blackbox.
- Positive and negative findings flow to Blackbox as research-only evidence, and Blackbox proposals can return to SDE.
- Existing Mother, Confirmation, Risk Gate and strategy-family decision rules remain unchanged.
- No Paper/Live activation, deployment, order routing or capital mutation is granted by research success.

## 8. Immediate next engineering task

Start with a read-only source-to-contract audit of the existing SDE discovery registry, novelty controller, Blackbox five-minute learning cycle, PR #737 bridge, PR #738 Range snapshots, PR #739 replay runner, PR #740 Journal writer, and current SDE Wave02/order-flow studies. Produce a gap matrix and frozen schemas before implementing intake or optimizer code. This avoids creating duplicate queues, duplicate journals, another scheduler, or a second backtester.


## 9. Regime-specialist family qualification — owner objective clarified (2026-12-24)

The long-term >90% net win-rate objective is a **per-regime** requirement, not a pooled family average. BULL, BEAR and RANGE specialists must each independently satisfy at least 100 deduplicated resolved events, at least 90 days of untouched prospective evidence, observed net WR >90%, Wilson 95% lower bound >90%, positive net expectancy, net PF >1, bounded drawdown/tail risk, period robustness and verified target-venue costs. Pooled success cannot conceal a failed regime.

TRANSITION/HIGH_VOL/UNKNOWN is a defensive state: default NO_TRADE and measured safe abstention; it must not force a trade to manufacture coverage. A separate transition-trading mechanism may be evaluated only under its own preregistered hypothesis and the same statistical/cost gates.

A versioned regime contract must align historical SDE labels, Range research diagnostics and Mother multi-timeframe routing before family × regime metrics are compared. Every candidate/outcome must carry regime policy/source-window provenance. Every strategy family requires an independent adapter and complete Journal funnel; absent adapters or unavailable historical News remain explicitly unsupported, not approximated.

See:
- `docs/research/REGIME_SPECIALIST_STRATEGY_FAMILY_90_PERCENT_ACCEPTANCE_CONTRACT_V1_2026-12-24.md`
- `docs/research/REGIME_STRATEGY_FAMILY_SOURCE_TO_CONTRACT_GAP_AUDIT_V1_2026-12-24.md`

The read-only source audit found material gaps: shared replay currently allows SDE Wave02, Blackbox Range and Blackbox Indicator adapters only; it has no distinct Trend Breakout or Combined-with-Indicator adapter; its report exposes total event counts but not a full per-regime performance scorecard; the Mother family adapter uses the 15m snapshot regime while SDE Wave02 uses a separate 55-bar 4h regime policy; and the Indicator Trend Confirmation/Momentum variants share 939 identical candidate timestamps. Existing results do not meet the >90% target. The next engineering slice is regime-policy parity, followed by family adapter completeness and a Journal-backed per-regime scorecard. No threshold tuning or authority change is authorized by this clarification.
