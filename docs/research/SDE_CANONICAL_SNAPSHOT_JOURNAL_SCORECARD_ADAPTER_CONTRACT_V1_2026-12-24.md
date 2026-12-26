# SDE Canonical Snapshot, Journal Scorecard and Adapter Contract v1

Status: design contract only; research-only; not an activation approval.
Target workstream: PR #750, dependent on PR #723 v1.3.0 and the existing shared replay / Journal / cost-evidence contracts.

## 1. Canonical snapshot identity

A snapshot is a content-addressed, immutable input package, not a regime label. It must bind:
- venue, market, instrument/symbol and source identity;
- one UTC decision timestamp and the exact closed-candle cutoff;
- exact 15m, 1h and 4h candle windows, ordered by open time;
- per-timeframe candle counts, first/last open and close times, gap/closure checks and SHA-256 digests;
- source manifest hash, normalization version, indicator-engine version and regime-policy hashes;
- explicit data-access class and provenance references.

SDE v1.3.0, Wave02 and Mother must receive the same snapshot_id, decision timestamp and source-window digests. An adapter may calculate a family-specific view, but it may not silently substitute another dataset, timestamp, window, or policy. Every output must preserve both snapshot_id and its own policy/version identity.

**Important compatibility boundary:** Wave02 currently uses its frozen 55-bar 4h-only CausalRegimeLabelerV2; SDE v1.3.0 uses the Universal Indicator Engine over 240-bar 15m/1h/4h windows with a 4h consensus anchor; Mother family routing currently accepts its own 15m regime vocabulary. These policies are not interchangeable. The first parity milestone proves identical source snapshot consumption and records each policy output side-by-side. It does not rewrite Wave02 or imply label equality. Any future policy migration requires a separately versioned decision, frozen mapping, adversarial tests and independent review. Missing, stale, conflicting or unmappable regime evidence remains UNKNOWN and fails closed.

## 2. Independent Journal scorecard input

The analyzer consumes only an immutable replay ledger after the independent Journal validator has verified the run manifest, record sequence, event hashes, source hashes, split membership and occurrence identity.

A scored observation must have exactly one valid candidate occurrence and a linked RESOLVED outcome. NO_TRADE, REJECTED, CENSORED, DATA_EXCLUDED, duplicate, unmatched or unresolved records remain visible in coverage/exclusion counts but never enter the resolved-trade denominator. Duplicate occurrence keys, missing family/regime identity, broken candidate-entry-outcome links, or invalid chronology block the affected scorecard rather than being silently deduplicated.

Partition independently by family/version, regime/policy version, hypothesis/variant and multiple-testing family, dataset/run/split/sample role, and cost-evidence status. No family or regime pooling may hide a weak subgroup. A pooled overview, if ever shown, is diagnostic only and cannot satisfy subgroup acceptance.

## 3. Verified net-economics eligibility

A net_R value is eligible for the verified-net scorecard only when the independent cost-evidence verifier confirms the exact execution venue, market/instrument, fee schedule, matched-fill slippage evidence, applicable funding cashflows, timestamp alignment and source hashes for that observation/run.

Caller-supplied booleans, arbitrary hashes, assumed basis-point scenarios, public-book snapshots, or a different venue/market are not proof of verified costs. Until the verifier accepts the evidence, verified net metrics are BLOCKED_COST_EVIDENCE; gross-R and assumed-cost sensitivity may be reported in separate clearly labelled diagnostic sections.

Current Wave02 cost-sensitivity rows explicitly carry costs_verified=false. Gate.io public-book collection does not establish actual Tabdeal Perpetual Futures personal fees, matched-fill realized slippage or realized funding. Do not relabel these observations as verified net results.

## 4. Frozen metric definitions

For each family × regime × version × sample-role partition, use only eligible resolved observations with finite verified net_R:
- Net win rate: count(net_R > 0) / count(all eligible resolved outcomes). Zero-R outcomes are reported as flats and remain in the denominator; negative outcomes are non-wins.
- Wilson interval: two-sided 95% Wilson score interval for the Bernoulli event net_R > 0, with fixed z = 1.959963984540054. Report both bounds and denominator.
- Expectancy: arithmetic mean of verified net_R per resolved outcome.
- Profit Factor: sum of positive verified net_R divided by the absolute sum of negative verified net_R. If there are no negative outcomes, report UNDEFINED_NO_LOSSES, not infinity.
- Risk: chronological cumulative-R maximum drawdown, worst single-outcome net_R, downside deviation and empirical 5% expected shortfall. State the sample convention and report insufficient-sample status rather than inventing a value.

All metrics include sample count, wins, losses, flats, excluded/censored counts, data/cost coverage, provenance hashes and a reproducible analyzer version. Empty or insufficient partitions return explicit INSUFFICIENT_SAMPLE; they never inherit another family's metrics.

The >90% objective is a fixed external research target, not an optimizer parameter. The analyzer, model, and optimizer cannot alter the metric definitions, confidence level, sample-role boundaries, acceptance rules or target to obtain a pass. Minimum sample requirements and any promotion thresholds must be frozen by the independent acceptance contract before the relevant evaluation begins.

## 5. Trend and Combined historical adapters

Do not treat the family router, a live/shadow candidate projection, or Indicator's forward-only family engine as a historical replay adapter.

Before implementing a Trend or Combined adapter, map and independently freeze its actual historical signal predicates, required feature windows, entry timing, stop/target geometry, same-bar conflict policy, costs, max holding period, overlap/cooldown behavior and outcome resolution. Use only source data and closed candles available at each decision timestamp. The adapter must emit the shared replay event contract and preserve family/version, hypothesis, snapshot, decision-candle, occurrence and split provenance.

Combined must identify the exact constituent Indicator/Trend rules and combination semantics; it must not be a new strategy invented by the adapter. Missing historical News evidence is UNAVAILABLE/UNKNOWN; no synthetic News events, labels or vetoes may be fabricated.

## 6. Bounded self-correction and scheduler gate

Models may propose hypotheses and explain failures. Deterministic validators alone decide whether an experiment is admissible. Every proposal is immutable, preregistered, bounded, adapter-consumed and linked to its parent and source hashes. A failed validator rejects the proposal with a reason code; no automatic retry may mutate the acceptance contract.

The research scheduler remains disabled until all of the following are independently attested: exact-head CI, snapshot parity contract, source/license validity, target-market cost evidence, storage quotas and free-space reserve, immutable evidence integrity, same-host and replacement-host recovery, rollback and safe-stop behavior. No automatic cleanup or compaction of immutable evidence is allowed.

## 7. Non-authority invariants

This design grants no Mother decision authority, Confirmation approval, Risk approval, Risk Gate bypass, training/performance eligibility, Paper/Live activation, deployment, scheduler activation or order permission. The 2025 dataset remains sealed. Historical discovery and exploratory periods remain explicitly labelled and cannot be rebranded as untouched OOS.

## 8. Structural validator is necessary, not sufficient

The current `research/historical_replay_journal_validator_v1.py` returns `valid=true` with scope `STRUCTURAL_JOURNAL_ONLY` and an explicit `not_certified` list. In particular, it does not certify source-specific gate semantics/evidence sufficiency, opportunity-anchor equivalence, decimal/raw-source semantics, adapter event-to-disposition mapping, timestamp precision compatibility, or artifact-specific split conventions.

Therefore, no scorecard may interpret structural `valid=true` as proof that a trade is eligible, that a gate passed semantically, or that a candidate/outcome pair is economically valid. Before the scorecard implementation, add a separate deterministic semantic-admission layer with its own versioned contract and adversarial tests. It must:

- require the exact validator result and run-manifest hashes, and reject any non-empty `not_certified` item relevant to the requested metric;
- define an explicit mapping from each Journal record type and disposition to candidate lifecycle states, including NO_TRADE, REJECTED, ENTRY_NOT_ELIGIBLE, EXIT_RESOLVED, CENSORED and ERROR;
- prove one-to-one linkage among candidate occurrence, entry and terminal outcome, with no silent deduplication or repair;
- bind family/version, regime/policy version, hypothesis/variant, split/sample role, source snapshot and cost-evidence identity from validated provenance rather than caller labels;
- independently verify the exact target-market cost evidence before any verified-net metric is admitted;
- emit a machine-readable admission report with accepted/excluded counts and stable reason codes, without modifying the source Journal.

This semantic-admission layer is a prerequisite, not a feature to infer inside the statistical analyzer. Keep the analyzer pure: it consumes only admitted immutable observations and computes the frozen metrics in Section 4. Until this layer exists and is tested, scorecards remain blocked; diagnostic gross/assumed-cost summaries must be separately labelled and cannot satisfy acceptance.

**Implementation order correction:** (1) freeze the Journal event-to-disposition and semantic-admission contract; (2) implement and adversarially test that admission validator; (3) implement the pure statistical analyzer; (4) connect the canonical Snapshot identity and family adapters. Do not shortcut these dependencies by treating the existing structural validator as a semantic or economic validator.

## 9. Frozen Journal event-to-disposition map v1

This section freezes the *structural lifecycle interpretation* of the existing `hes.replay_journal.v1` record vocabulary. It does not certify source-specific gate meaning, anchor validity, or economic outcome semantics. A record's presence or a disposition string is never sufficient by itself to admit a scored observation.

### 9.1 Run-level records

| Record type | Frozen meaning | Score treatment |
|---|---|---|
| `RUN_STARTED` | Opens one immutable run and binds the declared gate manifest and run identity. | Run metadata only; never a trade. |
| `RUN_COMPLETED` | Closes the run and reconciles candidate, entry, gate, terminal and integrity-root counts. | Run metadata only; never a trade. |

### 9.2 Candidate lifecycle records

| Record type / disposition | Frozen meaning | Score treatment |
|---|---|---|
| `CANDIDATE_OBSERVED` | Exactly one observed occurrence for a candidate event ID. | Denominator/coverage metadata only; not a trade or win. |
| `IDENTITY_UNRESOLVED` | Candidate market-structure/opportunity identity could not be resolved under the recorded identity state. | Candidate is not score-admissible; retain as an explicit exclusion. |
| `GATE_EVALUATED` | One ordered gate observation bound to the run's declared gate manifest. | Evidence/coverage only. PASS is not semantic approval until the gate-specific verifier and evidence contract pass. FAIL/VETO/NOT_EVALUATED/ERROR never become a trade outcome. |
| `DECISION_FINALIZED: NO_TRADE` | Mother/adapter finalized no entry for this occurrence. | No trade; retain reason and coverage. |
| `DECISION_FINALIZED: REJECTED` | Candidate was rejected before entry. | No trade; retain reason and coverage. |
| `DECISION_FINALIZED: ENTRY_NOT_ELIGIBLE` | Candidate did not qualify for entry under the recorded lifecycle. | No trade; retain reason and coverage. A pre-entry `CENSORED` terminal may close this state, but it is never scored. |
| `DECISION_FINALIZED: ENTRY_AUTHORIZED` | Lifecycle authorization to schedule/record an entry; not proof that the entry was actually filled or semantically safe. | Not scored until exactly one subsequent `ENTRY_SCHEDULED`, exactly one `ENTRY_RECORDED`, and exactly one valid terminal record are linked to the same candidate and pass all semantic checks. |
| `DECISION_FINALIZED: ERROR` | Decision processing ended in error. | Excluded; never scored. |
| `ENTRY_SCHEDULED` | One planned entry event after `ENTRY_AUTHORIZED`. | Lifecycle evidence only; not proof of fill. |
| `ENTRY_RECORDED` | One recorded entry after the scheduled entry. | Entry evidence only; still not a resolved outcome. |
| `COOLDOWN_STARTED` / `COOLDOWN_BLOCKED` / `COOLDOWN_RELEASED` | Cooldown state transitions or diagnostics. | Coverage/diagnostic only; never an entry, exit, or independent trade. |
| `EXIT_RESOLVED` | Terminal resolution of an authorized and recorded entry. | The only potentially score-bearing terminal type. Admission still requires semantic linkage, identity, provenance, chronology, split and cost gates. |
| `CENSORED` | Outcome could not be resolved within the admissible observation boundary. | Excluded from resolved-outcome denominator; retain pre-entry/post-entry censor reason and counts. |
| `CLOSED_NO_ENTRY` | Candidate lifecycle ended without an entry. | No trade; retain coverage and reason. |
| `ERROR` | Candidate lifecycle ended in error, before or after entry. | Excluded from resolved-outcome denominator; retain phase and reason. |

### 9.3 Cardinality and order invariants

For each candidate occurrence, the existing structural validator requires exactly one `CANDIDATE_OBSERVED`, exactly one `DECISION_FINALIZED`, and exactly one terminal record. For `ENTRY_AUTHORIZED`, it requires exactly one `ENTRY_SCHEDULED` and exactly one `ENTRY_RECORDED`, ordered strictly between decision and terminal. Every other disposition forbids scheduled/recorded entry. Gate rows must exactly match the frozen run gate manifest in order and version. These are structural invariants; the semantic-admission implementation must independently re-check the subset it relies on and must not silently repair, deduplicate, or reinterpret a broken chain.

### 9.4 Admission boundary and required evidence

A candidate can enter a resolved-outcome scorecard only when all of the following are independently verified from immutable source records and versioned manifests:

1. The exact Journal bytes, run manifest and structural validation result match their canonical hashes; structural validator scope is exactly `STRUCTURAL_JOURNAL_ONLY` and the validator identity/version is allowlisted.
2. The candidate has one unique run-scoped occurrence identity and one-to-one candidate → scheduled entry → recorded entry → `EXIT_RESOLVED` linkage. Duplicate, missing, ambiguous or cross-candidate links block the run/partition; they are not discarded as if harmless.
3. Candidate identity is `RESOLVED`; required market-structure and structural-opportunity anchors are present and validated by the versioned anchor resolver. A non-empty string or caller-provided identity flag is not proof of anchor equivalence.
4. Family ID/version, regime label/policy version, hypothesis ID/version, variant ID, multiple-testing family, dataset ID/hash, split ID/role, decision candle/time and canonical Snapshot ID/window digests are bound to the exact candidate by validated adapter provenance. Missing or conflicting partition identity blocks that partition; it must not be inferred from filenames, caller labels or neighboring records.
5. Every gate used by the adapter has a versioned semantic verifier. Gate `PASS` without verifier-approved evidence is not admissible. A gate `VETO`, `FAIL`, `NOT_EVALUATED` or `ERROR` cannot be overridden by downstream scorecard code.
6. The outcome is within the frozen split and has valid event/close chronology; the adapter's same-bar conflict, stop/target, holding-period and outcome rules are independently identified and versioned. Structural Journal validation alone does not certify these source-specific rules.
7. Verified-net admission additionally requires the independent target-market cost verifier and an observation-linked evidence identity for fee schedule, matched-fill slippage and applicable realized funding. A caller boolean such as `costs_verified` is never accepted as evidence.

If any item is missing, unresolved or unverifiable, emit an exclusion/block reason and preserve the original event in coverage. Do not silently downgrade an invalid resolved candidate into a valid NO_TRADE, and do not silently drop it from coverage. Gross/assumed-cost diagnostics may be generated only in a separate non-acceptance report with their unverified status explicit.

### 9.5 Deliberately unsupported by this mapping

This map does not define or certify: source-specific gate evidence semantics; structural-opportunity anchor equivalence; raw OHLCV/source timestamp correctness; adapter-specific exit price/fill assumptions; target-market fees/slippage/funding; or family/regime identity when the adapter has not emitted the required provenance. Those require independent, versioned validators and tests. The current structural Journal fixture containing `IDENTITY_UNRESOLVED` is valid as a structural fixture but is explicitly not a score-admissible trade.

## 10. Adapter-to-Journal compatibility gate — no synthetic lifecycle records

A review of the upstream replay source-to-contract mapping identifies a dependency that must be completed before semantic-admission code can be meaningfully exercised against real adapter output:

- The current shared replay runner emits the coarser event vocabulary `WINDOW_EVALUATED`, `NO_TRADE`, `REJECTED`, `CANDIDATE`, `ENTRY`, `RESOLVED`, `CENSORED` and `DATA_EXCLUDED`. It does not emit Journal v1's per-gate `GATE_EVALUATED` records or `DECISION_FINALIZED` records. Its event chain is not the gate-complete Journal contract.
- Range's legacy `candidate_event_id` is hypothesis/window-dependent. It must not be reinterpreted as a cross-hypothesis opportunity identity. SDE's adapter-produced candidate ID also cannot be promoted to a canonical structural identity without tracing its generator and stability.
- Both adapters have pre-candidate branches (warmup, no signal, regime mismatch, data exclusion, overlap and invalid next-open geometry) that may occur before a candidate ID exists. A canonical occurrence identity must be assigned from the frozen selected decision-row sequence *before* any such strategy or outcome branch filters the row.
- The current SDE combined censor reason `SPLIT_OR_DATA_END_BEFORE_RESOLUTION` cannot be split into `SPLIT_BOUNDARY` versus `DATA_END` by guesswork. The adapter must emit the distinction from authoritative split/data-boundary evidence or retain an explicit unresolved censor code that is never scored.
- Range and SDE window hashes are useful input/output provenance but do not by themselves prove canonical Snapshot identity, structural anchors, family/regime policy identity, or semantic gate evidence.

**Required order correction:**

1. Keep Section 9 as the frozen interpretation of Journal v1 records; do not map legacy event names directly to Journal record names by string substitution.
2. Implement the canonical Journal writer/adapter bridge from the actual shared replay event stream. It must assign pre-branch occurrence IDs, preserve every pre-candidate NO_TRADE/REJECTED/DATA_EXCLUDED observation in coverage, and bind immutable run/dataset/split/source-window provenance.
3. Emit `GATE_EVALUATED` and `DECISION_FINALIZED` only when the corresponding real gate/decision inputs exist and are recorded. Never manufacture per-gate rows or infer Mother decisions from a coarse adapter event.
4. Resolve and version candidate identity/anchor semantics and distinguish split-boundary censor from data-end censor using authoritative evidence. Unresolved identity/censor states remain explicit and score-ineligible.
5. Add real-output contract fixtures for both Wave02 and Range, then implement the semantic-admission validator against those fixtures and the existing structural validator.
6. Only after semantic admission is independently tested should the pure statistical analyzer be implemented.

This means the semantic-admission validator is **not implementation-ready against live adapter output yet**. Implementing it against synthetic Journal fixtures alone would certify the test fixture rather than the research pipeline and would create rework. The next code slice is the canonical Journal writer/adapter bridge and its real-output contract tests; the frozen Journal event map remains unchanged.

## 11. Range occurrence identity bridge — implemented and exact-head verified

The existing occurrence-key helper and selection-manifest contract have now been reused for `blackbox_range_v2`; no second identity implementation was introduced.

- The frozen Range selection policy binds 15m decision timeframe, the hypothesis's bounded `evaluation_stride_bars`, chronological ordinal scope, source candle-open identity and the strict decision-close-before-split-end rule into immutable run material/run ID.
- The Range adapter assigns the run-scoped occurrence key and selection-manifest hash before warmup, diagnostic, motif, candidate, next-open geometry, overlap or outcome branches. Every emitted event for a selected decision row carries the same decision candle ID, ordinal, occurrence key and manifest hash, including pre-candidate `NO_TRADE`, `REJECTED` and `DATA_EXCLUDED` events and candidate/entry/resolved/censored lifecycle events.
- The shared runner now independently reconstructs the expected selected decision rows, selection manifest hash and occurrence key. It checks full ordered coverage, contiguous ordinals, key/hash equality and collision/conflict conditions; a missing row or forged key/hash fails before immutable ledger output is written.
- The existing SDE Wave02 occurrence identity path remains intact. Its previously wired selection policy is still 4h-only and unchanged.
- Adversarial fixtures cover Range pre-branch identity, stride selection, runner-side recomputation, forged occurrence key, forged selection-manifest hash and missing-row rejection.

**Exact code/test head:** `73f208fefad80a1e036cc7d1aab31253c5c5888c`. All four PR workflows passed on this exact head:
- Universal Indicator Engine V1: focused tests **27 passed**; full suite **2,394 passed, 1 skipped, 113 subtests passed**.
- Gate.io Dashboard Full Repository Regression: **2,394 passed, 1 skipped, 113 subtests passed**.
- Native OHLCV Dashboard Single Path: PASS.
- Native OHLCV Browser Render Smoke: PASS.

**Scope boundary:** this is a source-row occurrence/provenance improvement, not the canonical multi-timeframe Snapshot bridge and not Journal v1 writer integration. It does not create per-gate `GATE_EVALUATED` rows, infer `DECISION_FINALIZED`, mint structural-opportunity IDs, resolve cross-family anchor equivalence, or certify semantic/economic outcomes. Do not feed the legacy replay event ledger directly into scorecards. The semantic-admission validator and statistical analyzer remain blocked until the actual Journal writer/adapter bridge and its real-output contract tests exist. No signal, regime, entry/exit, cost, cooldown or strategy behavior changed; no Mother/Confirmation/Risk changes; no 2025 access, scheduler, merge, deployment, Paper/Live activation or orders.


## 12. Source-branch trace contract — Range v2 and SDE Wave02

This section records the actual adapter control-flow branches inspected at the PR #750 source head. It is a source mapping, not a claim that the branches are already emitted as Journal gate records.

### 12.1 Range v2 (research/blackbox_range_replay_adapter_v1.py)

For each selected 15m decision occurrence, the adapter currently reaches these observable terminal branches in order:

| Source branch | Existing emitted event | What is genuinely known | Journal bridge treatment |
|---|---|---|---|
| Causal 15m/1h/4h warmup unavailable | NO_TRADE: INSUFFICIENT_CAUSAL_WARMUP | Required history is insufficient. | Preserve as pre-candidate disposition; do not invent individual gate rows. |
| Range diagnostic incomplete | DATA_EXCLUDED with diagnostic reason | Diagnostic did not complete; diagnostic reason codes are available. | Preserve exact diagnostic reason/evidence. A diagnostic failure is not automatically a strategy veto. |
| Discovered motif does not match | NO_TRADE: DISCOVERED_MOTIF_NOT_SATISFIED | Frozen motif predicate returned false. | May become a source-specific gate observation only if the predicate result and its exact inputs/version are exposed by the evaluator. |
| Candidate state is not RESEARCH_CANDIDATE | NO_TRADE with engine reason | Engine candidate state/reason codes are available. | Preserve state and full reason list; do not collapse multiple reasons to a guessed gate. |
| Direction is not LONG | REJECTED: SPOT_SHORT_ECONOMICS_NOT_AUTHORIZED | Spot adapter does not authorize short economics. | Record the actual direction and explicit policy rejection. |
| Next open is non-contiguous/outside split | REJECTED: NEXT_OPEN_NOT_CONTIGUOUS_OR_OUTSIDE_SPLIT | Entry timing/data-boundary condition failed. | Record exact next-open timestamps and split evidence. |
| Existing position lock overlaps | REJECTED: OVERLAP_EXCLUDED | Adapter-local overlap state blocked this occurrence. | Record lock interval/source occurrence; do not call it a Mother/Risk veto. |
| Entry/stop/target geometry invalid | REJECTED: NEXT_OPEN_INVALIDATES_LONG_GEOMETRY | Recomputed next-open risk geometry is invalid. | Preserve raw geometry and exact predicate result. |
| All pre-entry checks pass | CANDIDATE, then ENTRY | Adapter created a candidate and recorded its simulated entry. | Preserve the two lifecycle events; this is not Mother authorization or an exchange fill. |
| Outcome boundary/horizon | CENSORED or RESOLVED | Existing resolver provides terminal outcome and outcome-window evidence. | Preserve exact terminal result; do not infer missing gate rows from a resolved outcome. |

Range's evaluate_range_strategy returns a candidate object plus a separate diagnostic and derived regime. The adapter does not currently receive a canonical, ordered per-check trace from that engine. Therefore the writer must not manufacture a list of PASS gates from candidate.state, reason_codes, or the final event type. The next implementation should add a versioned, read-only evaluation trace at the point where each real predicate is evaluated, without changing predicate order, thresholds, or candidate behavior. Tests must prove trace values equal the actual predicate outcomes and that disabling trace collection leaves the candidate result byte-for-byte equivalent.

### 12.2 SDE Wave02 (research/sde_blackbox_replay_adapter_v1.py)

The current source path exposes these real branch outcomes:

| Source branch | Existing emitted event | What is genuinely known | Journal bridge treatment |
|---|---|---|---|
| Regime labeler warmup insufficient | NO_TRADE with regime warmup reason | Frozen labeler cannot yet produce the required regime. | Preserve as regime-evidence unavailable, not a market veto. |
| Hypothesis expected regime does not match | NO_TRADE: REGIME_NOT_MATCHED:<regime> | Actual label and expected hypothesis regime are known. | Preserve both labels and policy versions. |
| Signal-specific warmup/ATR unavailable | NO_TRADE: SIGNAL_WARMUP_OR_ATR_UNAVAILABLE | Required signal history/ATR is unavailable. | Preserve exact warmup and ATR availability facts. |
| Signal function returns no signal | NO_TRADE with the signal function's reason | Signal function result and reason are available. | Preserve returned result/reason; do not invent lower-level checks hidden inside the signal function. |
| Candidate construction fails | REJECTED with candidate rejection reason | candidate_for returned no candidate and a reason. | Preserve the returned reason and its source; do not label it as a Mother gate. |
| Existing position lock overlaps | REJECTED: OVERLAP_EXCLUDED | Adapter-local overlap state blocked the occurrence. | Preserve overlap interval and identity. |
| Risk geometry invalid | REJECTED: NEXT_OPEN_INVALIDATES_RISK_GEOMETRY | Entry/stop/direction geometry failed the actual risk-positive predicate. | Preserve raw values and predicate outcome; this is not evidence of the central Risk Gate. |
| Candidate construction succeeds | CANDIDATE, then ENTRY | Candidate and simulated entry records are emitted. | Preserve lifecycle and timing; do not promote to Mother authorization or fill. |
| Outcome resolution | CENSORED or RESOLVED | Existing resolver determines terminal outcome. | Preserve terminal record and exact outcome-window hash. |

The SDE adapter's signal functions and candidate_for may contain multiple internal predicates not represented by the adapter's coarse event. Until those functions return a versioned trace generated alongside their real predicate evaluations, the bridge can preserve only the observable result/reason as a source event. It cannot truthfully expand one reason string into multiple GATE_EVALUATED rows.

### 12.3 Shared writer rules and implementation boundary

1. **Occurrence first:** retain the already-verified Range/SDE occurrence key and selection-manifest hash before any branch. Every source trace and Journal row must reference that same occurrence.
2. **Source events are not Mother gates:** Range diagnostic/motif/geometry/overlap and SDE regime/signal/candidate/geometry/overlap checks are adapter/strategy-local evidence. They must never be renamed as Confirmation, News, Risk Gate or Mother decisions.
3. **Trace at predicate origin:** a gate row may be emitted only from a typed trace item created where the predicate actually executes. Required fields: stable check ID, check version, evaluation order, result enum, reason code, evaluated-at timestamp, input/evidence digest and source function/version. Missing evidence is NOT_EVALUATED/UNKNOWN, not PASS.
4. **No behavior drift:** trace collection is observational only. It must not reorder, short-circuit, mutate, or replace existing predicates. Differential tests compare candidate state, reason codes, candidate ID, entry/exit and outcome hashes with tracing on/off.
5. **Explicit provenance layers:** distinguish STRATEGY_LOCAL_CHECK, ADAPTER_EXECUTION_CHECK, MOTHER_GATE and RISK_GATE namespaces. The first two may be available from these adapters; the latter two cannot be claimed unless actual Mother/Risk execution is wired into the same replay decision and supplies its own evidence.
6. **Decision finalization:** the bridge may derive a coarse adapter disposition from a complete, validated source event (e.g. NO_TRADE/REJECTED/CANDIDATE lifecycle), but it must not emit DECISION_FINALIZED as a Mother decision. A separate authority field must identify the actual decision-maker. Until Mother is genuinely invoked and its result is recorded, Mother decision is NOT_PRESENT.
7. **Real-output tests:** fixtures must be captured from actual Range and Wave02 adapter outputs for every branch above, including the trace object from predicate origin. Assert one occurrence per selected row, no missing/duplicate branch observations, stable event ordering, correct provenance namespace, and unchanged strategy outputs with tracing enabled/disabled.
8. **Scope:** this work does not add a Trend or Combined adapter, create News evidence, certify target-market costs, validate semantic anchors, or authorize Paper/Live/scheduler/execution.

**Implementation sequence:** add the observational trace return contract to the existing predicate owners (Range evaluator/diagnostic and SDE labeler/signal/candidate functions); add trace-on/off equivalence tests; add actual-output adapter fixtures; then build the single Journal writer that preserves source events and emits only supported Journal records. Do not start the semantic-admission validator or scorecard before this bridge passes its real-output contract tests.


## 13. Wave02 predicate trace — implemented and exact-head verified

The existing Wave02 source owners now expose optional trace collection:

- The causal regime labeler records the actual warmup and ordered BULL / BEAR / RANGE / TRANSITION classification branches.
- Wave02 compression and range signal functions record their evaluated regime, warmup, compression, volume, breakout/breakdown, value-area and re-entry predicates.
- Candidate construction records next-open split/contiguity and directional risk/target geometry.
- The adapter records its own regime/warmup, overlap-lock and next-open risk checks as ADAPTER_EXECUTION_CHECK. Strategy and regime predicates remain STRATEGY_LOCAL_CHECK.

Trace rows are versioned and include stable check IDs, check versions, evaluation order, PASS/FAIL, failure reason, candle-close evaluation time, source function/version, provenance and an evidence-input digest. Short-circuited checks are not emitted. The adapter exposes tracing as an opt-in flag; its default remains trace-off, preserving the existing output shape. Focused tests compare trace-on/off label, signal, candidate and adapter outputs.

This remains source/adapter evidence only. It does not create Journal v1 gate rows, Mother DECISION_FINALIZED, central Risk Gate events, semantic admission or scorecards. The 2025 holdout remains sealed.

**Exact code/test head:** `c87dd1c686356ca847697de23a44136cc35a74bf`. All four PR workflows passed on this exact head: Universal Indicator Engine V1 (**27 focused tests passed; full suite 2,401 passed, 1 skipped, 113 subtests passed**), Gate.io Dashboard Full Repository Regression (**2,401 passed, 1 skipped, 113 subtests passed**), Native OHLCV Dashboard Single Path (**PASS**) and Native OHLCV Browser Render Smoke (**PASS**). Trace-on/off parity is covered for the labeler, compression/range signal paths, candidate construction and the adapter event stream. No semantic Journal admission or scorecard authority is granted.


## 14. Range v2 adapter trace — implemented and exact-head verified

Range v2 now carries the engine's optional source-predicate trace through the existing Blackbox replay adapter:

- evaluate_range_strategy emits a versioned source trace with check ID/version, execution order, PASS/FAIL, failure reason, observation timestamp, source function/version and a digest over the supplied multitimeframe input snapshot.
- build_blackbox_range_v2_adapter(trace_enabled=True) appends adapter-owned checks for causal warmup, diagnostic completeness, discovered motif match, research-candidate state, Spot direction boundary, next-open split/contiguity, overlap lock and next-open geometry.
- The primary disposition event carries the combined trace beside its existing occurrence identity. ENTRY/RESOLVED lifecycle rows are not duplicated with the same decision trace.
- Tracing is opt-in. The default adapter preserves its legacy evaluator call signature and event shape. Trace mode bypasses cached evaluator results so it can observe actual predicate execution; existing discovery output is not duplicated on cache hits.

A real-engine adapter fixture now compares trace-off and trace-on event outputs after excluding the trace field, confirms source and adapter provenance, validates per-occurrence order/timestamps/evidence digests, and binds the trace to the existing evaluation occurrence key. The fixture uses pre-2025 synthetic closed-candle data and does not read the sealed 2025 holdout.

**Exact code/test head:** b08888a5dc1e4c0ddb66b05344447dbe68a5cff3. All four PR workflows passed on this exact head: Universal Indicator Engine (27 focused tests; full suite 2,402 passed, 1 skipped, 113 subtests passed), Full Repository Regression (2,402 passed, 1 skipped, 113 subtests passed), Native OHLCV Dashboard Single Path and Native OHLCV Browser Render Smoke.

This completes source-predicate tracing and actual adapter-output trace fixtures for Range v2 and SDE Wave02. It still does not create the shared canonical Journal writer, Mother DECISION_FINALIZED, semantic admission or Scorecard. The next permitted stage is the shared Journal writer contract and actual adapter-output fixture bridge; no semantic admission until that writer is validated.


## 15. Journal v1 bridge compatibility audit — implementation blockers

This section records a source/validator compatibility audit at branch HEAD `165c9f1ce1e256b15cc1f9e780e10194005157e4`. It is a fail-closed implementation boundary, not a claim that the Journal writer exists.

### 15.1 Pre-candidate occurrence coverage is not representable as a validated lifecycle

The replay adapters assign `candidate_occurrence_key` before strategy branches, but emit `NO_TRADE`, `REJECTED` and `DATA_EXCLUDED` events before a candidate may exist. Journal v1 currently has no occurrence-level record type for these rows. The validator requires a non-null `candidate_event_id` for every `CANDIDATE_OBSERVED`, and candidate lifecycle reconciliation is driven only by records with a candidate ID. A run-level row with a null candidate ID would not be included in candidate, disposition or terminal coverage counts.

**Do not** mint a fake candidate ID, silently omit these occurrences, or relabel them as candidate observations. The next schema decision must either (a) add a versioned occurrence-level lifecycle record and validator reconciliation, or (b) define a separately hashed, append-only occurrence coverage stream that is cryptographically bound to the Journal run manifest and validated alongside it. The selected design must retain one row for every selected decision occurrence, including pre-candidate branches.

### 15.2 Gate manifest cardinality conflicts with short-circuit traces unless frozen explicitly

The validator requires every candidate to carry the exact same ordered gate IDs and versions declared in `run_manifest.gate_manifest`. Actual Range and Wave02 traces intentionally omit predicates that were never evaluated after a short-circuit. A direct trace-to-gate conversion would therefore fail manifest coverage or, worse, tempt the writer to invent PASS rows.

Before writer implementation, freeze a distinct ordered gate manifest per adapter/version (and per genuinely different adapter configuration only where required). For each declared check, the bridge may emit `NOT_EVALUATED` only when the source execution path proves that the check was skipped; it must carry a stable reason such as `SHORT_CIRCUITED_BY:<check_id>`. It must never infer PASS from a final candidate or disposition. The trace's provenance namespace, source function/version, evaluation order, timestamp and input digest must be preserved in the gate payload and evidence references. A trace item can be mapped only when its check ID/version is in that frozen manifest.

### 15.3 Simulated adapter entry must not acquire Mother or exchange authority

The shared replay runner's `ENTRY` event is an adapter-level simulated entry. Journal v1's `ENTRY_AUTHORIZED` disposition causes the structural validator to require `ENTRY_SCHEDULED` and `ENTRY_RECORDED`; those rows can represent replay lifecycle only if the decision authority is explicit and independently checked. The bridge must record an authority such as `ADAPTER_REPLAY_SIMULATION` in the decision/provenance reference, keep Mother decision as `NOT_PRESENT`, and state that no exchange fill occurred. The structural validator currently does not validate this authority distinction, so it cannot be treated as certified until a separate semantic bridge validator checks it. No Mother `DECISION_FINALIZED`, Confirmation approval, News veto or central Risk Gate result may be synthesized.

### 15.4 Censor reason vocabulary and timestamp precision are not yet lossless

Journal v1 currently accepts only `SPLIT_BOUNDARY`, `DATA_END`, `INVALID_FUTURE_DATA` and `OTHER` as censor reasons. Wave02 can emit the combined `SPLIT_OR_DATA_END_BEFORE_RESOLUTION`; Range can emit its own horizon/future-data reason. Mapping either to a more specific reason without authoritative evidence is forbidden. Preserve the exact source reason as an unresolved censor reason in a versioned extension, or retain it in a bound source-event record while marking the Journal censor classification `OTHER` only if the original reason remains losslessly attached and semantic admission excludes unresolved censor causes. Do not score censored observations.

The replay event stream uses epoch-second timestamps in its current adapter contract, while Journal requires integer milliseconds for both event and recorded times. Conversion is permitted only by an explicit source timestamp contract proving the source unit and precision; no guessed multiplication or wall-clock substitution is allowed.

### 15.5 Candidate identity and source provenance remain non-semantic

The run-scoped occurrence key is not a structural opportunity identity. A replay candidate ID may depend on hypothesis/window identity. The bridge may use the occurrence key only as a run-scoped occurrence/candidate linkage token after an explicit schema mapping; it must keep market-structure and structural-opportunity anchors `UNRESOLVED` unless an independent anchor resolver supplies validated evidence. The source window digest is not a canonical shared Snapshot ID. Family, regime, hypothesis, variant, split, dataset and source-policy provenance must be copied from verified run/adapter manifests, never inferred from filenames or final outcomes.

### 15.6 Implementation gate and next action

Before writing production bridge code, add adversarial tests proving: complete pre-candidate occurrence coverage; exact per-adapter gate-manifest reconciliation under every short-circuit; no fabricated gate PASS; adapter-simulation authority cannot be read as Mother authorization or exchange fill; lossless censor reasons; timestamp-unit validation; occurrence-key stability and non-promotion to structural identity; and hash-chain determinism/idempotency.

If these tests require a Journal schema/validator revision, version it explicitly rather than weakening v1 checks. Only after the bridge passes real-output fixtures and structural validation may the independent semantic-admission layer begin. Scorecards, verified-net metrics, scheduler, Paper/Live, deployment and orders remain blocked.
