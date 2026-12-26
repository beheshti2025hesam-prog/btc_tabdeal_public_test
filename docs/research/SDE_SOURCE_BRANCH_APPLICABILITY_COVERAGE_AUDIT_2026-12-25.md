# SDE source branch/applicability coverage audit — 2026-12-25

Status: **SOURCE-CONTRACT AUDIT / NO JOURNAL CERTIFICATION**
Target: PR #750, research-only.
Audited documentation HEAD: `c55540dcf55454df4b6cc43f3937c0e9dd72d60a`.
Latest verified code/test HEAD: `594854b91f2aeaed43509568aae465f913dcae3c`.

## Executive result

The global source-event ordering/envelope milestone is present and the four required CI workflows are green on the latest documentation HEAD. The existing reconciler and Journal v2 validator are also present. However, the current Range and Wave02 manifests are **not yet admissible to the reconciler**: conditional manifest entries remain without the required source controller contract, and source traces do not yet emit every matching branch/applicability witness. No real adapter output was passed to the reconciler or Journal v2 validator in this audit.

This is a concrete implementation blocker, not a reason to create another reconciler or writer.

## Confirmed blockers

### 1. Manifest validation is currently fail-closed

`research/sde_replay_gate_reconciler_v1.py::_validate_manifest` requires every entry with `branch_id != "ALWAYS"` to carry a valid `branch_controller` whose controller identity exists in the same manifest. A conditional entry without it raises `RECONCILIATION_BRANCH_CONTROLLER_REQUIRED`.

- Range: source-direction entries already have controller mappings, but conditional diagnostic checks and `RANGE_REGIME_CLASSIFICATION` still lack controller mappings. The first uncovered diagnostic branch prevents the complete Range manifest from validating.
- Wave02: several regime, adapter, signal, and candidate conditional entries still lack controller mappings. The first uncovered classifier branch prevents the complete Wave02 manifest from validating.
- Do not fill these fields from a final regime, candidate, NO_TRADE/REJECTED disposition, or a nearby predicate unless the source control-flow actually proves that mapping.

### 2. Source branch witnesses do not yet cover the frozen branch vocabulary

- Wave02 regime labeling emits individual witnesses such as `WARMUP_PASSED`, `BULL_CLASSIFIER_FAILED`, `BEAR_CLASSIFIER_FAILED`, and `RANGE_CLASSIFIER_FAILED`.
- The manifest also declares cascade branches such as `BULL_AND_BEAR_FAILED` and `BULL_BEAR_RANGE_FAILED`. The current source does not emit a single witness for each exact frozen branch. The first requires ordered evidence from both Bull and Bear classifier results; the second requires the full Bull/Bear/Range cascade. These must be emitted at the actual source branch point, using the reconciler's ordered multi-controller witness form.
- Wave02 adapter/hypothesis/signal paths have additional conditional branches whose applicability/selection evidence must be emitted where those branches are actually taken.
- Range engine emits actual witnesses for sweep/reclaim and long/short selection. Range diagnostic and adapter conditional branches are not yet equivalently covered.

### 3. Applicability is not interchangeable with a missing predicate

- Range diagnostic currently emits `NOT_EVALUATED` values as predicate-trace rows for lower/upper touch separation. The reconciler accepts only executed predicate results `PASS`/`FAIL`; a `NOT_EVALUATED` pseudo-predicate is not a valid proof row.
- Those branches need explicit source-emitted applicability evidence, using `APPLICABILITY_DECIDED` with a frozen `applicability_controller` mapping and source evidence. The decision must be recorded where the source knows whether the required touch-count branch exists.
- `normalize_source_trace_events` currently canonicalizes predicates, branch decisions, and loop boundaries, but does not have a dedicated `APPLICABILITY_DECIDED` mapping. An applicability event must not fall through and be mislabeled as a predicate.

### 4. Existing MANY support must remain lossless

The Journal v2 validator's current contract consumes `source_evaluation_ordinal`, `source_loop_index`, and `input_evidence_sha256`. Executed MANY rows must retain their exact source order and loop indexes. A proof-backed absence for a MANY gate is one proof row without a loop index; it is not an executed iteration. Do not synthesize, renumber, sort, aggregate, or discard source rows.

## Required implementation order

1. Complete a source-to-manifest matrix for every conditional Range and Wave02 entry. Each row must name the exact source predicate/controller identity, result-to-selected mapping, source branch location, and whether it is a branch or applicability proof.
2. Add only the missing branch/applicability witnesses at the actual Range/Wave02 source control-flow points. Reuse the current shared `SourceEventOrder` sink; preserve trace-off behavior and trace-on/trace-off output parity.
3. Extend `normalize_source_trace_events` to map `APPLICABILITY_DECIDED` explicitly, preserving its controller identity/result, applicable flag, evidence digest, source identity, and original event order. Reject malformed or incomplete evidence.
4. Freeze the resulting controller/applicability metadata in the two existing manifests. Validate each complete manifest with the existing reconciler's contract.
5. Add adversarial tests for absent/contradictory witnesses, cascade controller ordering, false applicability, missing applicability, wrong branch IDs, and MANY zero-iteration proof.
6. Only then run genuine trace-enabled Range and Wave02 adapter fixtures through the existing reconciler, map its lossless rows into the existing Journal v2 validator in memory, and verify exact occurrence/gate coverage plus trace-on/off parity.
7. Update the checkpoint with exact code/test HEAD and exact CI results. Do not implement the shared Journal writer until these gates pass.

## Verification and safety

On documentation HEAD `c55540dcf55454df4b6cc43f3937c0e9dd72d60a`, all four workflows completed successfully:
- Full Repository Regression: run #3653 — success.
- Universal Indicator Engine V1: run #621 — success.
- Native OHLCV Dashboard Single Path v1: run #3906 — success.
- Native OHLCV Browser Render Smoke v1: run #4038 — success.

These workflows certify the committed branch state under their configured jobs; they do **not** certify source-branch completeness or Journal v2 end-to-end reconciliation.

This audit used source/contract inspection only. No historical replay, dataset read, runtime execution, production Journal append, or strategy decision change was performed.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/News/Risk changes. Shared Writer, Scorecard and Semantic Admission remain OFF.


## Applicability event normalization — exact-head CI passed — 2026-12-25

Code/test HEAD: `a5ecaa81b0329b54387aa691c0c0eb2d03befe77`.

Implemented in the existing `research/sde_source_event_order_v1.py` normalizer:
- `APPLICABILITY_DECIDED` is now mapped explicitly to its own canonical event type; it can no longer fall through and be mislabeled as `PREDICATE_EVALUATED`.
- The normalized event preserves the exact gate identity, controller identity/result, `applicable=false`, source event ordinal/time, occurrence envelope, source/trace versions and original evidence digest.
- The normalizer rejects a positive applicability claim, invalid controller identity, unsupported controller result, unknown event type, or incomplete provenance.
- Added focused tests for valid applicability normalization and hostile mutations.

Exact-head CI on `a5ecaa81b0329b54387aa691c0c0eb2d03befe77` passed all four workflows:
- Full Repository Regression run #3659 (`51758856806`): success.
- Universal Indicator Engine V1 run #626 (`51758856861`): success.
- Native OHLCV Dashboard Single Path run #3912 (`51758856837`): success.
- Native OHLCV Browser Render Smoke run #4044 (`51758856842`): success.

**Scope of closure:** only the normalization gap is closed. No production Range diagnostic or Wave02 source path yet emits a complete set of applicability witnesses, and the complete conditional branch-controller metadata is still absent from both manifests. Neither full manifest is certified against the existing reconciler, and no real adapter output has yet passed through Reconciler → Journal v2 Validator.

Next priority remains: complete the source-to-manifest controller/applicability matrix; instrument exact source branch points; freeze and validate both manifests; then execute real trace-enabled Range and Wave02 adapter fixtures through the existing reconciler and Journal v2 validator in memory. Do not build another reconciler or activate Writer, Scorecard, or Semantic Admission.


## Source-to-manifest matrix inspection — 2026-12-25 (static source audit)

Inspection target: PR #750 branch source at the verified checkpoint commit `71e2528d1fa24799c09bf1ebcee9a6b0dd64141b`. This is a static source/contract inspection only; no replay, dataset read, or runtime invocation was performed.

### Range v2 — exact source/controller relationships

| Manifest entry | Actual source fact | Evidence classification / required correction |
|---|---|---|
| `LONG_SETUP_SELECTED`, `SHORT_SETUP_SELECTED` | `evaluate_range_strategy` evaluates each boolean after the unique sweep/reclaim gate and emits branch decisions controlled by the corresponding selection predicate. | Existing direct controller mapping is source-grounded; retain. |
| `LONG_RANGE_GEOMETRY`, `SHORT_RANGE_GEOMETRY` | Engine evaluates only the selected direction's geometry. | Existing controller mapping to the respective `*_SETUP_SELECTED` predicate is source-grounded; retain. |
| `DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION` | Diagnostic computes `lower_span`; when fewer than two lower touches exist, it emits a predicate row marked `NOT_EVALUATED` with `LOWER_TOUCH_COUNT_BELOW_TWO`. | Not a predicate result accepted by Reconciler. Add an explicit per-side touch-count controller predicate and a negative applicability event at this source point. Do not use the combined two-sided interaction check: it cannot prove the lower-side count independently. |
| `DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION` | Same logic for `upper_span`. | Same correction, independently controlled by upper-side touch count. |
| `DIAG_LONG_ENTRY_STOP_TARGET_GEOMETRY`, `DIAG_SHORT_ENTRY_STOP_TARGET_GEOMETRY` | Diagnostic evaluates geometry only under `if long_setup` / `elif short_setup`; the engine already emits direction-selection branch events. | Add explicit manifest controller mappings to the corresponding engine selection identities and ensure the adapter preserves those witnesses. |
| `DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY` | Diagnostic evaluates only when `net_rr` is non-null; otherwise emits `NOT_EVALUATED` with `NET_RR_UNAVAILABLE`. | Add a dedicated source predicate for net-RR availability and a negative applicability event when absent. A null result or final candidate state is not a controller witness. |
| `RANGE_REGIME_CLASSIFICATION` | Adapter executes this check only after `RANGE_DIAGNOSTIC_COMPLETE` passes; incomplete diagnostics take an earlier `continue`. | Record this as explicit applicability controlled by the diagnostic-complete predicate, not as an unconditional observed check or inferred final regime. |

Range's shared `SourceEventOrder` is already passed to the engine's predicate/control sinks. Diagnostic and adapter source points still need to emit the missing control evidence into those same sinks; do not create a second ordering mechanism.

### Wave02 — exact source/controller relationships

| Manifest entry / group | Actual source fact | Evidence classification / required correction |
|---|---|---|
| `REGIME_BULL_CLASSIFIER` | Executed only after `REGIME_WINDOW_WARMUP` passes; source emits `WARMUP_PASSED`. | Controller relation is source-grounded. |
| `REGIME_BEAR_CLASSIFIER` | Executed only after Bull fails; source emits `BULL_CLASSIFIER_FAILED`. | Controller relation is source-grounded. |
| `REGIME_RANGE_CLASSIFIER` | Executed only after both Bull and Bear fail. Source emits separate Bull-failed and Bear-failed witnesses, not the manifest's single `BULL_AND_BEAR_FAILED` witness. | Manifest needs an ordered ALL-controller witness over both exact identities, or source must emit a dedicated combined witness at that branch point. |
| `REGIME_TRANSITION_FALLBACK` | Reached only after Bull, Bear and Range all fail; source currently emits the three classifier results but no dedicated combined cascade witness. | Add ordered ALL-controller evidence including Range failure; do not infer from the final TRANSITION label. |
| Adapter/hypothesis/signal branches (`REGIME_LABEL_AVAILABLE`, `RANGE_REGIME_MATCH`, `EXPECTED_REGIME_MATCH`, warmup and signal-path entries) | Existing evaluation loop calls the classifier and hypothesis dispatch, but the inspected main loop does not pass trace sinks into the labeler and does not emit a complete adapter branch-event stream. | Instrument the actual adapter call sites and preserve source identity/order. Do not backfill from `market_regime`, NO_TRADE or REJECTED. |
| Compression and Range signal branches | Leaf functions emit executed predicates and loop boundaries; early returns are real short-circuits. The current manifest has conditional labels without complete branch-controller evidence. | Map each branch to the exact preceding source predicate(s), using ordered ALL witnesses where more than one condition controls entry. Keep MANY loop boundaries and executed indexes lossless. |
| `SIGNAL_DIRECTION_VALID`, `SIGNAL_DIRECTION_IS_LONG`, `SIGNAL_DIRECTION_IS_SHORT` | These checks are all evaluated after `NEXT_OPEN_CONTIGUOUS` passes; the two direction checks are both evaluated, one PASS and one FAIL. | Their conditional relation to next-open continuity is valid; do not misclassify one direction as a skipped check. |
| `LONG_RISK_POSITIVE`, `SHORT_RISK_POSITIVE` | Candidate builder evaluates only the selected direction and emits corresponding `LONG_SIGNAL` / `SHORT_SIGNAL` branch events controlled by the direction predicate. | Existing direct direction-controller mappings are source-grounded; retain. |

### Reconciler boundary confirmed

The existing Reconciler requires every conditional manifest entry to have a controller identity present in that same manifest. It supports ordered `branch_controller: {mode: "ALL", controllers: [...]}` witnesses and a distinct `applicability_controller` mapping. Its event schema accepts `APPLICABILITY_DECIDED`, but only when the source provides a real negative applicability decision and controller evidence. The Journal v2 validator remains downstream and cannot repair missing source evidence.

### Current stop conditions

- No Range or Wave02 manifest is certified yet.
- No real adapter trace has been reconciled or passed into Journal v2 Validator.
- No code changes are made in this matrix-only step; it deliberately avoids speculative branch mappings.
- Next implementation slice: add the per-side Range touch-count / net-RR availability witnesses, then exact Wave02 cascade and adapter branch witnesses, all through existing shared ordering sinks; update manifests and adversarial tests in the same code slice before attempting real-path reconciliation.
- Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged; no merge, deployment, runtime activation, production append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.


## Wave02 causal regime cascade implementation — 2026-12-25

Implementation slice completed on PR #750 branch; code head before documentation-only checkpoint: `b22630f1a9095611dff1994a41444ec921a1ebe7`.

### What changed

- The existing `CausalRegimeLabelerV2.label` now emits two explicit source predicates for every decision, including warmup-incomplete decisions:
  - `REGIME_RANGE_BRANCH_SELECTED`
  - `REGIME_TRANSITION_BRANCH_SELECTED`
- The source emits corresponding `BRANCH_DECIDED` events with the exact controller identity/result and selected flag. This proves both branch entry and non-entry, including short-circuit paths where Bear or Range classifiers were never evaluated.
- The previous attempt to express these short-circuit cascades as a fixed ALL-controller list was replaced by the two actual aggregate source predicates. This is necessary because the labeler deliberately short-circuits: Bear is absent when Bull passes, and Range is absent when Bull or Bear passes. The aggregate predicates preserve real source semantics without fabricating a skipped classifier result.
- The existing event normalizer preserves ordered `controller_witnesses` for genuine ALL-controller events and rejects malformed witness rows. No second normalizer or Reconciler was introduced.
- Wave02 manifest now binds all four causal-regime conditional checks to actual source controllers:
  - Bull classifier ← warmup passed
  - Bear classifier ← Bull classifier failed
  - Range classifier ← `REGIME_RANGE_BRANCH_SELECTED`
  - Transition fallback ← `REGIME_TRANSITION_BRANCH_SELECTED`
- Because the frozen inventory changed, the Wave02 manifest version was advanced to `SDE-WAVE02-GATE-MANIFEST-v2`; trace schema remains v1 because its row schema did not change.
- Tests cover Bull, Bear, Range, Transition, warmup rejection, exact controller mapping, multi-controller normalization and hostile witness rejection.

### Exact-head verification

All four workflows passed on code head `b22630f1a9095611dff1994a41444ec921a1ebe7`:
- Full Repository Regression #3674 — run `51760650529`: success.
- Universal Indicator Engine V1 #641 — run `51760650531`: success.
- Native OHLCV Dashboard Single Path #3927 — run `51760650550`: success.
- Native OHLCV Browser Render Smoke #4059 — run `51760650554`: success.

### Scope boundary — not yet complete

This closes only the causal-regime cascade evidence inside the labeler. It does **not** certify the complete Wave02 manifest or adapter:
- `sde_wave02_evaluator_v2.main` still calls the labeler without passing trace sinks; the actual adapter path must thread per-occurrence predicate/control sinks and preserve source ordering.
- Hypothesis/signal and adapter branches beyond the regime cascade still need source-grounded controllers and complete branch evidence.
- The complete Wave02 manifest has not yet passed `_validate_manifest` / existing Reconciler.
- Range diagnostic per-side touch-count and Net-RR applicability are still not instrumented; Range manifest remains incomplete.
- No real adapter trace has yet passed existing Reconciler → Journal v2 Validator.

Next implementation order: (1) Range lower/upper touch-count applicability and Net-RR availability through the existing shared source-order sinks; (2) Wave02 adapter-level trace threading and remaining branch controllers; (3) full manifest validation, hostile cases, trace-on/off parity; (4) real in-memory adapter → existing Reconciler → Journal v2 Validator.

All safety locks remain: Writer, Scorecard and Semantic Admission OFF; PR #750 Draft/Open/Unmerged; no merge, deployment, runtime activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.



## Range diagnostic applicability evidence — exact-head CI passed — 2026-12-25

**Verified code/test HEAD:** `c5dc7a2b4ec43b1ca229ccf17d04c7462efc4a08` on PR #750.

### Implemented

- Range diagnostic source version advanced to `hes-range-multi-failure-diagnostics-v1.1.0`; Range gate manifest advanced to `RANGE-GATE-MANIFEST-v2`.
- Lower and upper boundary touch counts now emit explicit source controller predicates using the canonical `MIN_TOUCHES_PER_SIDE` threshold.
- When a side does not meet its touch-count threshold, the diagnostic emits an `APPLICABILITY_DECIDED(applicable=false)` event for that side's separation check, bound to the exact controller identity and FAIL result. It does not emit a fake executed predicate or infer separation failure from a missing span.
- When the touch count is sufficient, the corresponding separation predicate is emitted normally.
- Net-RR availability is now an explicit predicate. If `net_rr_estimate` is absent, cost-adjusted research geometry is marked not applicable through a source applicability event; when present, the actual cost-adjusted geometry predicate is evaluated.
- The existing Range replay adapter passes its existing shared `SourceEventOrderList` control sink into the diagnostic. Applicability events therefore receive source ordinals at emission time and are preserved by the existing `normalize_source_trace_events`; no new ordering system, normalizer or Reconciler was added.
- Trace-on/trace-off diagnostic output parity is retained. Tests cover unavailable Net-RR, touch-count non-applicability, source ordering, adapter preservation and updated manifest inventory.

### Exact-head CI

All four workflows passed on the exact code/test HEAD above:
- Gate.io Dashboard Full Repository Regression #3684 — run `51761866944`: **2,464 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #653 — run `51761866914`: success.
- Native OHLCV Dashboard Single Path #3937 — run `51761866917`: success.
- Native OHLCV Browser Render Smoke #4069 — run `51761866913`: success.

### Remaining work — still not reconciler-certified

This closes the per-side Range touch-count and Net-RR applicability slice only. It does **not** certify either complete manifest or the end-to-end source-to-Journal path:
- Other Range conditional entries still need exact source-grounded branch controllers, including LONG/SHORT diagnostic geometry and the diagnostic-complete gate that controls regime classification.
- Wave02 adapter/hypothesis/signal branches still need complete source-emitted branch witnesses; the adapter main path must thread trace sinks into the regime labeler and preserve per-occurrence ordering/envelope.
- Both complete manifests must pass the existing Reconciler's manifest validator.
- Real trace-enabled Range and Wave02 adapter output must be reconciled in memory through the existing Reconciler and Journal v2 Validator, with hostile evidence and trace-on/off parity tests.

Next: finish remaining Range branch controllers, then Wave02 adapter trace threading and the remaining source-grounded controller matrix; only after that run full manifest validation and real in-memory adapter → existing Reconciler → Journal v2 Validator. No parallel reconciler or writer.

No historical replay or dataset read was performed. No strategy decision, Mother, Confirmation, News, Risk, production Journal, or runtime behavior changed. PR #750 remains Draft/Open/Unmerged; Shared Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production append, 2025 access, Paper/Live activation, orders or capital mutation.



## Wave02 per-occurrence regime-to-signal source trace threading — exact-head CI passed — 2026-12-25

**Verified code/test HEAD:** `a664993bcbe336ae0b8bf0ca2fda0dc2a5600327` on PR #750.

### Implemented

- Under the existing opt-in `--predicate-trace` mode, the Wave02 evaluator now runs the existing causal regime labeler with predicate and control sinks for each hypothesis occurrence.
- Regime trace rows are grouped by their actual `decision_index`; the existing `SourceEventOrderList(order_by_key=...)` allocates an independent source ordinal stream per decision.
- For each decision, the signal function and candidate builder receive predicate/control sinks sharing that same decision-scoped `SourceEventOrder`. Signal predicates, loop boundaries and candidate branch events carry the decision index needed to preserve the same source stream.
- The main path now passes the existing control sink into `evaluate_hypothesis_candidate`; previously only its predicate sink was passed.
- A deterministic occurrence key binds adapter identity/version, hypothesis, split, decision candle, split-relative evaluation ordinal, preregistration hash and dataset manifest hash.
- Existing `normalize_source_trace_events` produces canonical source events with the occurrence/candle/evaluation envelope, preserving actual emission ordinals and event time. No second normalizer, ordering allocator or Reconciler was created.
- The new test exercises regime → signal → candidate evidence through one decision-scoped order stream and verifies monotonic ordinals, time and envelope binding. Trace remains opt-in; the strategy calculations and decision results are unchanged.

### Exact-head CI

All four workflows passed on the exact code/test HEAD above:
- Gate.io Dashboard Full Repository Regression #3689 — run `51762597788`: **2,465 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #657 — run `51762597869`: success.
- Native OHLCV Dashboard Single Path #3942 — run `51762597806`: success.
- Native OHLCV Browser Render Smoke #4074 — run `51762597762`: success.

### Remaining work — still not reconciler-certified

This closes the per-occurrence source-order/envelope threading for the existing regime, signal and candidate trace sinks. It does **not** complete the Wave02 adapter branch matrix or certify the full manifest:
- Adapter-level predicates and exact branch witnesses for regime availability, hypothesis routing and warmup/match gates are still outstanding.
- Remaining conditional compression, Range-signal and candidate geometry entries still need source-grounded branch controllers, including the actual short-circuit and loop-completion witnesses.
- Complete Wave02 and Range manifests must pass the existing Reconciler's manifest validator.
- The real trace-enabled adapter output still needs to pass existing Reconciler → Journal v2 Validator in memory with hostile evidence and trace-on/off parity tests.

Next: instrument the actual Wave02 adapter hypothesis/regime/warmup branch points; finish remaining source-grounded signal/candidate branch controllers; then validate both manifests and run real in-memory adapter → existing Reconciler → Journal v2 Validator. No replay or dataset read was performed in this slice.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.



## Wave02 adapter hypothesis/regime branch witnesses — exact-head CI passed — 2026-12-25

**Verified code/test HEAD:** `36320f1b033a031ee38ae464a1d22b5d1cade366` on PR #750.

### Implemented

- Correctly bound the adapter-level evidence to the actual adapter source function `sde_wave02_adapter` in `research/sde_blackbox_replay_adapter_v1.py`; no duplicate adapter or dispatcher was added.
- Added always-evaluated adapter predicates `HYPOTHESIS_IS_RANGE`, `HYPOTHESIS_IS_BULL_OR_BEAR` and `REGIME_LABEL_AVAILABLE` in manifest flow order.
- The actual adapter now emits both `BRANCH_DECIDED` events for `RANGE_HYPOTHESIS` and `BULL_OR_BEAR_HYPOTHESIS`, including for unselected paths. Each event carries ordered ALL-controller witnesses: the matching hypothesis-family predicate plus regime-label availability. The selected value is derived from those exact PASS/FAIL results.
- Range regime-match/warmup and Bull/Bear expected-regime/warmup entries now use matching ALL-controller mappings in the existing manifest. The existing source-order sink assigns the branch events their real source ordinals.
- Range/Wave02 manifest version advanced to `SDE-WAVE02-GATE-MANIFEST-v3`. The source function and controller identities now match the actual adapter path.
- Added adapter-level assertions for branch IDs, controller witness identity/order and selected consistency; manifest tests verify the exact ALL-controller mappings. No signal calculation, gate result, reason code or candidate decision was changed.

### Exact-head CI

All four workflows passed on the exact code/test HEAD above:
- Gate.io Dashboard Full Repository Regression #3698 — run `51763937137`: **2,465 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #666 — run `51763937090`: success.
- Native OHLCV Dashboard Single Path #3951 — run `51763937092`: success.
- Native OHLCV Browser Render Smoke #4083 — run `51763937026`: success.

### Remaining work — still not reconciler-certified

This closes the adapter hypothesis-family/regime-availability branch slice only. Remaining:
- Signal-level compression and Range loop/short-circuit branches still need exact source-emitted branch/applicability controllers.
- Candidate geometry and adapter post-candidate/overlap/risk branches still need source-grounded controller witnesses.
- Complete Range and Wave02 manifests must pass the existing Reconciler's manifest validator.
- Real trace-enabled adapter output must pass the existing Reconciler → Journal v2 Validator in memory, including hostile evidence and trace-on/off parity.

Next: finish the signal-level compression/Range branch matrix, then candidate geometry/adapter gates; after that validate complete manifests and run real in-memory adapter → existing Reconciler → Journal v2 Validator. No replay or dataset read was performed in this slice.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.


## Wave02 compression and Range signal branch witnesses — CI verified before branch-label normalization — 2026-12-25

**Latest PR #750 code/test HEAD:** `945cd254d872059880ececf1edaa5276ad65c205`.

**Last CI-verified code/test HEAD:** `7e1586e9f13f429ffe3dedc6e1c3a14ae39de558`. The latest three commits only normalized the Range long-path branch label consistently in source, manifest and test; that exact final ref has not yet received a new CI run.

### Implemented in this slice

- Added one shared source-level branch-event helper; it preserves the existing decision-scoped `SourceEventOrderList` and does not change signal/candidate calculations.
- Compression path now emits source branch witnesses for regime match, warmup-to-reference-loop entry, reference-loop completion, compression-range pass, and Bull/Bear hypothesis selection. The manifest now includes explicit singleton controllers for loop completion and Bull/Bear routing, while reference windows remain `MANY` with descending source indexes.
- Range signal path now emits branch witnesses for regime match, warmup, value-area availability, cross-scan entry/completion, short re-entry/POC target and long re-entry selection. The cross scan remains `MANY` with its exact ascending indexes. The long-path branch ID is consistently `LONG_REENTRY_PATH_SELECTED`.
- Updated manifest entries and focused tests to bind these checks to the actual source functions and to keep loop-boundary assertions separate from branch events.

### CI evidence

On the last CI-verified head `7e1586e9f13f429ffe3dedc6e1c3a14ae39de558`, all four workflows succeeded:
- Full Repository Regression #3708 — **2,465 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #676 — success.
- Dashboard Single Path #3961 — success.
- Browser Render Smoke #4093 — success.

### Still blocked / next work

- This is signal-level branch instrumentation, **not** complete Applicability certification. Early short-circuit paths still need explicit, source-grounded applicability evidence for every downstream conditional entry.
- Candidate builder geometry, next-open/direction/risk branch coverage and adapter overlap/next-open-risk branches remain incomplete.
- Range engine/diagnostic/adapter branch and applicability coverage remains incomplete, including the diagnostic-complete → regime-classification transition.
- The full Range and Wave02 manifests have not yet passed `reconcile_source_events` manifest validation as complete source inventories.
- No real adapter output has yet passed the existing Reconciler → Journal v2 Validator in memory. No replay or dataset read was performed.

Next order: finish source-grounded Applicability across early exits; complete candidate and adapter gates; complete Range engine/diagnostic/adapter branches; validate both manifests with the existing Reconciler; then run real Range and Wave02 adapter outputs through Reconciler → Journal v2 Validator with hostile evidence and trace-on/off parity.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.



## Range diagnostic direction + adapter diagnostic-completion witnesses — exact-head CI passed — 2026-12-25

**Code/test HEAD:** `381344e087b882980cc4d7f7cd791ecb185949b2`.

### Completed in this slice

- `diagnose_range_candidate` now emits explicit `DIAG_LONG_SETUP_SELECTED` and `DIAG_SHORT_SETUP_SELECTED` predicates, then source-bound `BRANCH_DECIDED` witnesses for both directional paths. Each witness carries its controller identity/result and SHA-256 evidence digest.
- The diagnostic geometry manifest entries now bind to those exact local controller predicates; skipped long/short geometry is represented by a false branch witness, not a fabricated geometry predicate.
- The Range replay adapter now emits `DIAGNOSTIC_COMPLETE` branch evidence controlled by its actual `RANGE_DIAGNOSTIC_COMPLETE` predicate. `RANGE_REGIME_CLASSIFICATION` is bound to this branch, including the diagnostic-incomplete path.
- Added exact source-order, trace-on/off parity and branch-selection tests, plus a test proving the complete Range manifest is structurally admissible to the **existing** Reconciler `_validate_manifest`. No new Reconciler, writer, or ordering mechanism was added.

### Exact-head verification

All four required workflows passed on the exact code/test HEAD above:
- Gate.io Dashboard Full Repository Regression #3719 — **2,469 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #687 — success.
- Native OHLCV Dashboard Single Path #3972 — success.
- Native OHLCV Browser Render Smoke #4104 — success.

### Remaining boundary

This closes the identified Range diagnostic geometry and diagnostic-completion branch-controller gaps and proves **Range manifest structural admission only**. It does not certify complete per-occurrence source-event reconciliation: early short-circuit paths across Range engine/adapter still need complete source-emitted absence/applicability evidence. Wave02 still has outstanding conditional candidate/adapter controllers and branch witnesses. The complete Wave02 manifest has not yet passed existing Reconciler validation. No real Range or Wave02 adapter output has yet passed existing Reconciler → Journal v2 Validator in memory.

Next order: finish source-grounded early-exit applicability and remaining Wave02 candidate/adapter branch evidence; validate the full Wave02 manifest; then run genuine Range and Wave02 adapter outputs through existing Reconciler → Journal v2 Validator with hostile evidence and trace-on/off parity.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.



## Wave02 candidate next-open branch witnesses — exact-head CI passed — 2026-12-25

**Code/test HEAD:** `49611b28787b026e600ea9033f42b8fe9b5c3119`.

### Completed in this slice

- The existing `candidate_for` now emits a source-bound branch witness immediately after `NEXT_OPEN_WITHIN_SPLIT`, including a false witness before the existing early return when the next open is outside the split.
- It also emits a second branch witness after `NEXT_OPEN_CONTIGUOUS`, so downstream direction checks are explicitly NOT_EVALUATED when the next open is not contiguous.
- The Wave02 manifest now binds `NEXT_OPEN_CONTIGUOUS` to the exact `NEXT_OPEN_WITHIN_SPLIT` controller. Because this changes the frozen inventory contract, the manifest version advanced from v3 to **`SDE-WAVE02-GATE-MANIFEST-v4`**.
- Tests cover normal LONG/SHORT parity, split-boundary rejection, non-contiguous next-open rejection, controller identity/order and the versioned manifest mapping. Existing source-order sinks and branch-event helper are reused.

### Exact-head verification

All four required workflows passed on the exact code/test HEAD:
- Gate.io Dashboard Full Repository Regression #3725 — **2,470 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #693 — success.
- Native OHLCV Dashboard Single Path #3978 — success.
- Native OHLCV Browser Render Smoke #4110 — success.

### Remaining boundary

This closes only the Wave02 candidate builder's next-open split/continuity branch evidence. LONG/SHORT risk and target geometry short-circuit evidence, candidate-record construction, and adapter overlap/next-open-risk branches remain incomplete. The complete Wave02 manifest still has not passed the existing Reconciler's manifest validation. No real Range/Wave02 adapter output has yet passed existing Reconciler → Journal v2 Validator in memory.

Continue with the remaining candidate geometry and adapter gates, then validate the complete Wave02 manifest, then run real in-memory Range/Wave02 adapter outputs through the existing Reconciler and Journal v2 Validator with hostile evidence and trace-on/off parity.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk remain untouched.


## Wave02 candidate geometry and adapter branch evidence — 2026-12-25

**Verified code/test HEAD:** `6eb80ea4e30c9db36c8cb552632d83c29f901911`

- `candidate_for` now emits the source-bound `CANDIDATE_GEOMETRY_PASSED` predicate after the next-open gates on every reached geometry path. It records an explicit false result before returning on invalid direction, non-positive LONG/SHORT risk, or invalid LONG/SHORT target geometry; it records true only after all geometry checks pass.
- The corresponding `GEOMETRY_PASSED` branch witness is controlled by that exact predicate. `CANDIDATE_RECORD_CONSTRUCTED` is now conditional on the witnessed geometry branch, so failed geometry is not silently conflated with candidate construction.
- The Wave02 manifest is now `SDE-WAVE02-GATE-MANIFEST-v5`. It also binds the adapter's `CANDIDATE_CONSTRUCTION_ATTEMPTED` predicate to the `CANDIDATE_CONSTRUCTED` branch, `ADAPTER_OVERLAP_LOCK_CLEAR` to `OVERLAP_LOCK_CLEAR`, and `ADAPTER_NEXT_OPEN_RISK_POSITIVE` to the witnessed overlap-clear branch.
- The adapter emits branch evidence immediately after each actual predicate, before the corresponding early return/continuation. Predicate and branch evidence retain the shared per-decision `SourceEventOrder`; no trade, risk, or strategy semantics were changed.
- Focused assertions cover LONG and SHORT candidate paths, geometry rejection paths, manifest bindings, and adapter branch-to-predicate consistency. Trace-on/off output parity remains asserted.
- Exact-head CI: Gate.io Dashboard Full Repository Regression **2,471 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 **2,471 passed, 1 skipped, 113 subtests passed**; Native OHLCV Dashboard Single Path **success**; Native OHLCV Browser Render Smoke **success**.

**Still not certified:** full per-occurrence reconciliation of both Range and Wave02 traces through the existing Reconciler and Journal v2 Validator; hostile source-event ordering/applicability cases; complete real adapter-output validation in memory. The above CI does not waive these gates. Writer, Scorecard and Semantic Admission remain OFF.


## Wave02 manifest v7 and Reconciler structural admission — 2026-12-25

**Verified code/test HEAD:** `2bd545795a2587583533ca271d2b684294a489e9`

- Wave02 manifest advanced to `SDE-WAVE02-GATE-MANIFEST-v7`.
- `EXPECTED_REGIME` is now correctly unconditional within the `compression_signal` source function; the adapter's decision whether to dispatch that function is not misrepresented as a source-local branch.
- LONG/SHORT target geometry is bound to the exact direction selector (`SIGNAL_DIRECTION_IS_LONG` / `SIGNAL_DIRECTION_IS_SHORT`). If the corresponding risk predicate fails, `candidate_for` emits a source-bound `APPLICABILITY_DECIDED` event for the target check, with the exact risk predicate identity/result and evidence digest, before returning. This distinguishes a risk-failed, non-applicable target check from an unexplained missing predicate.
- The existing Reconciler's `_validate_manifest` now has an exact Wave02 v7 regression test. It validates every Wave02 manifest entry, branch controller and applicability-controller reference against the existing Reconciler contract. **Structural manifest admission passed.**
- Exact-head CI: Gate.io Dashboard Full Repository Regression **2,472 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 **2,472 passed, 1 skipped, 113 subtests passed**; Native OHLCV Dashboard Single Path **success**; Native OHLCV Browser Render Smoke **success**.

**Important boundary:** structural admission is not a successful per-occurrence `reconcile_source_events` run. Complete real Range/Wave02 source-event reconciliation and Journal v2 validation remain blocked pending a source-grounded treatment of nested short-circuit applicability and non-selected signal-family paths. Do not claim source-to-Journal PASS from the manifest test. Writer, Scorecard and Semantic Admission remain OFF.


## Wave02 v8 short-circuit completeness — 2026-12-25

**Verified code/test HEAD:** `9fc77b3daaf3f1c1663fd9b4c51664a26ca46a0c`

- Candidate next-open evidence now records both gates on every reached path. `NEXT_OPEN_CONTIGUOUS` is evaluated as the composite `within_split AND timestamp_contiguous`; short-circuiting the split gate does not inspect an out-of-split candle, but it does emit a truthful FAIL witness with `NEXT_OPEN_OUTSIDE_SPLIT` reason.
- `CANDIDATE_GEOMETRY_PASSED` is source-observed on split-boundary, non-contiguous, invalid-direction, risk-failure, target-failure and successful candidate paths. The downstream `CANDIDATE_RECORD_CONSTRUCTED` branch therefore has an explicit source witness rather than an unexplained absence.
- Invalid direction now still emits the two exact LONG/SHORT equality predicates and their branch witnesses before the geometry rejection. This closes the missing opposite-direction branch evidence without changing candidate acceptance.
- Adapter emits `APPLICABILITY_DECIDED` for `ADAPTER_NEXT_OPEN_RISK_POSITIVE` when candidate construction fails, controlled by the exact `CANDIDATE_CONSTRUCTION_ATTEMPTED=FAIL` witness. The v8 manifest makes this gate unconditional-with-applicability, preventing a missing candidate from being misclassified as a risk failure.
- Trace-on/off behavioral parity remains asserted; no signal, entry, stop, target, overlap, risk, or outcome decision semantics were intentionally changed.

**Exact-head CI at `9fc77b3`:**
- Gate.io Dashboard Full Repository Regression: **2,472 passed, 1 skipped, 113 subtests passed**
- Universal Indicator Engine V1: **2,472 passed, 1 skipped, 113 subtests passed**
- Native OHLCV Dashboard Single Path: **success**
- Native OHLCV Browser Render Smoke: **success**

**Still not certified:** full real per-occurrence source-event reconciliation of the combined Range/Wave02 adapter outputs through `reconcile_source_events`, followed by Journal v2 validation. Structural manifest admission and exact-head CI do not substitute for that end-to-end gate. Writer, Scorecard and Semantic Admission remain OFF.


## Actual candidate_for → existing Reconciler probe — blocker retained, 2026-12-25

**Code/test HEAD:** `29a3b37b169affac3ccead8572120598b3ad2300`

- Added an in-memory integration test using actual `candidate_for` predicate/control traces, normalized through the existing `normalize_source_trace_events`, then submitted to the existing `reconcile_source_events` with a scoped projection of the frozen Wave02 manifest.
- The probe is intentionally exercising success, split-boundary, non-contiguous, invalid-direction, risk-failure and target-failure paths; no Journal write or runtime side effect is involved.
- The first real probe exposed a genuine nested-short-circuit gap: on split-boundary rejection, downstream directional branch witnesses are not present, and the existing Reconciler correctly rejects the occurrence rather than inferring them. A subsequent v9 attempt to make next-open contiguity composite removed a branch witness required by downstream direction checks. This is **not a PASS**.
- Exact-head candidate/full-regression workflows at this head failed on the new integration assertions; Native OHLCV workflows passed. Do not quote the earlier 2,472-pass CI as validation of this later head.

**Next source fix:** make the candidate trace's direction selectors/long-short branch witnesses observable on every path without changing decision precedence; emit explicit risk/target applicability proofs when next-open eligibility prevents risk geometry evaluation; then rerun the six actual Reconciler scenarios. Only after those pass should the same scoped approach be extended to adapter and signal-function traces and then Journal v2.

Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged; no deployment, runtime activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation.

## Wave02 candidate_for actual source reconciliation — manifest v10 — exact-head CI green — 2026-12-25

Code/test HEAD: `a537e456450e6424e0e38bfeafd08d94c7fe44e5`.

The prior candidate_for integration blocker is closed for the scoped candidate-builder source function:

- Direction validity, LONG selector and SHORT selector predicates are now emitted before next-open checks on every path. Original rejection precedence is preserved: split-boundary and next-open continuity rejections still return before invalid-direction rejection.
- `LONG_SIGNAL` and `SHORT_SIGNAL` now use ordered ALL-controller witnesses: the matching direction selector plus the actual `NEXT_OPEN_CONTIGUOUS` predicate. This proves selected and non-selected paths, including split-boundary and non-contiguous short-circuits, without reading an out-of-split candle or inventing a risk result.
- LONG/SHORT risk and target checks are bound to those exact composite branch witnesses. Failed risk checks retain the explicit target applicability witness; candidate geometry remains explicitly false on rejection paths.
- Frozen Wave02 manifest advanced to `SDE-WAVE02-GATE-MANIFEST-v10`. Tests were updated for the source ordering and composite controller contract.
- Added/retained the actual six-scenario in-memory probe: success, split boundary, non-contiguous next open, invalid direction, LONG risk failure and LONG target failure. Each trace passes the existing source normalizer and existing Reconciler; candidate geometry and candidate-record gate rows are checked. No Journal write occurs.

Exact-head CI on code/test HEAD `a537e456450e6424e0e38bfeafd08d94c7fe44e5`:
- Full Repository Regression run #3752: **2,473 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 run #718: **2,473 passed, 1 skipped, 113 subtests passed**; focused indicator checks 27 passed.
- Native OHLCV Dashboard Single Path run #4005: SUCCESS.
- Native OHLCV Browser Render Smoke run #4137: SUCCESS.

**Scope of closure:** only the actual `candidate_for` source-event stream is now reconciled for these six scenarios. This does not certify the full Wave02 adapter stream, compression/Range signal streams, full manifest end-to-end coverage, or Journal v2 validation. Next: extend actual source reconciliation to the existing adapter and signal-function traces, then pass the reconciled in-memory rows through the existing Journal v2 Validator. Keep Writer, Scorecard and Semantic Admission OFF until those gates pass.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.

## Wave02 adapter + signal source reconciliation and Journal v2 slice — manifest v14 — exact-head CI green — 2026-12-25

Code/test HEAD: `6694530e22d5e16b00a605c14dff64a1042bcaf3`.

The previously queued adapter/signal/Journal-v2 slice now has source-grounded in-memory evidence:

- Frozen manifest advanced to `SDE-WAVE02-GATE-MANIFEST-v14`.
- Actual `sde_wave02_adapter` early regime/branch/warmup gates are normalized and reconciled with the existing Reconciler. The probe covers the adapter's no-trade funnel and a BULL-hypothesis/BEAR-regime veto.
- Added explicit `RANGE_SIGNAL_WARMUP_APPLICABLE` and `SIGNAL_WARMUP_APPLICABLE` source predicates. On a selected hypothesis whose regime does not match, the adapter emits the exact `APPLICABILITY_DECIDED` witness for the skipped warmup gate; an evaluated warmup failure remains a real FAIL, not NOT_APPLICABLE.
- The existing Reconciler now allows a source-backed applicability proof to resolve a conditional gate even when its branch witness is absent or unselected. A focused test covers the missing-branch case; the applicability controller must still be a declared source predicate and the exact event must reconcile.
- Actual `compression_signal` traces reconcile in memory for the normal loop path and for the compression-not-low short circuit. The short circuit emits applicability evidence for BULL_BREAKOUT and BEAR_BREAKDOWN; the manifest records those gates as NOT_APPLICABLE while retaining the loop and compression branch proofs. The compression branch witnesses were separated so selector and quote-volume flow order remains source-consistent.
- Actual `range_signal` traces, including cross-scan loop boundaries, reconcile in memory against their source-function scope. Manifest v12+ correction makes `EXPECTED_RANGE_REGIME` an unconditional predicate: the actual range function's own `RANGE_REGIME_MATCH` branch is controlled by that predicate; the adapter's `RANGE_HYPOTHESIS` selection remains a separate upstream branch.
- Existing six-scenario `candidate_for` Reconciler coverage remains in place.
- Reconciled adapter early-gate rows are passed to the existing Journal v2 Validator entirely in memory. Both a warmup/no-trade occurrence and a regime-veto occurrence are covered, including a source-backed NOT_APPLICABLE gate. No production Journal write occurs.

Exact-head CI at `6694530e22d5e16b00a605c14dff64a1042bcaf3`:
- Full Repository Regression #3781: **2,476 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #746: **2,476 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**.
- Native OHLCV Dashboard Single Path #4034: SUCCESS.
- Native OHLCV Browser Render Smoke #4166: SUCCESS.

**Scope boundary — do not overstate:** the adapter early-gate slice, compression signal source, range signal source, and candidate builder have each been reconciled using source-scoped manifest projections. Journal v2 has validated the reconciled adapter early-gate rows. This is not yet a single full-manifest per-occurrence reconciliation covering the complete regime → adapter → signal → candidate → outcome chain, nor a full Journal v2 run over every gate. The next acceptance step is to unify those real source streams for one occurrence, reconcile the complete frozen manifest, then validate the complete gate-row set with the existing Journal v2 Validator. Writer, Scorecard and Semantic Admission remain OFF.

PR #750 remains Draft/Open/Unmerged. No merge, VPS deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


## Full per-occurrence adapter → Reconciler → Journal v2 proof — 2026-12-25

**Verified code/test HEAD:** `f2d1d54980a399729ee9c505c536fb928179538f` on PR #750.

The two real adapters now each have an in-memory integration test that uses their complete frozen manifest and the existing shared Reconciler, then validates the complete reconciled gate-row set with the existing Journal v2 Validator:

- **Wave02:** one actual trace-enabled `sde_wave02_adapter` candidate occurrence. The source stream includes the actual causal-regime labeler, adapter routing/warmup, signal functions, and candidate builder events. The unprojected `SDE-WAVE02-GATE-MANIFEST-v19` is supplied to `reconcile_source_events`; the returned gate rows are passed to `validate_journal_v2` through the shared in-memory test fixture. The Journal result is valid with scope `STRUCTURAL_JOURNAL_V2_ONLY`.
- **Range:** one actual trace-enabled `blackbox_range_v2` LONG-candidate occurrence, using the real Range engine, diagnostic and adapter. The unprojected `RANGE-GATE-MANIFEST-v2` is supplied to the same existing Reconciler; the full manifest gate rows then pass the same Journal v2 Validator in memory. A hostile variant that removes the real `INPUT_SCOPE` source predicate is rejected by the Reconciler. No scoped manifest projection, second Reconciler, Journal writer or persistence path is used.
- The Journal v2 fixture builder was extracted into one shared test-support module and reused by both adapter tests; no duplicate test-side Journal implementation remains.
- A genuine Range source-order defect was found during the first end-to-end attempt: the diagnostic LONG branch witness was emitted before the SHORT selector predicate despite its frozen flow order. The witness is now emitted at the actual direction-decision point after both selector predicates and before the geometry branch. This changes trace ordering only; strategy calculations and decisions are unchanged.

**Important remaining boundary:** the Range no-direction/early-sweep-short-circuit fixture still verifies trace-on/off parity and source evidence, but it is not yet certified as a full-manifest Journal v2 occurrence; the Reconciler correctly rejects the unexplained absence of downstream checks with `RECONCILIATION_ONE_ABSENCE_UNPROVEN`. This was not bypassed or converted into a fabricated NOT_APPLICABLE result. Full-path PASS therefore applies to the actual Wave02 candidate occurrence and actual Range LONG-candidate occurrence above, not every possible short-circuit path. Additional source-grounded branch/applicability coverage is still required before claiming universal path coverage.

### Exact-head CI

All four workflows passed on code/test HEAD `f2d1d54980a399729ee9c505c536fb928179538f`:

- Gate.io Dashboard Full Repository Regression #3832: **2,478 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #789: **2,478 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**.
- Native OHLCV Dashboard Single Path #4085: **136 passed, 19 subtests passed**.
- Native OHLCV Browser Render Smoke #4217: success; **zero console errors and zero browser errors**.

Non-blocking toolchain warnings remain for Node.js 20 deprecation, `punycode`, and `url.parse()`. No test or workflow failed.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


### Range no-sweep short-circuit — full-manifest Journal v2 path closed — 2026-12-25

Code/test HEAD: `849befd6b7230b23bc10e85d678b57d80f379c49`.

- Added source-emitted `APPLICABILITY_DECIDED` witnesses at the actual Range engine return after `UNAMBIGUOUS_SWEEP_RECLAIM=FAIL`. Both direction selectors remain `NOT_EVALUATED` through the real sweep branch witness; downstream geometry/cost/finalization checks are explicitly `NOT_APPLICABLE` under that exact failed controller.
- Added adapter-level applicability witnesses when the real `ENGINE_RESEARCH_CANDIDATE=FAIL` return prevents spot-direction, next-open, overlap and next-open-geometry checks from running.
- Updated the existing Range manifest v2 with those exact source/controller identities. No new Reconciler, projected manifest, inferred gate result or Gate relaxation.
- Added a real-engine, trace-enabled no-sweep fixture. Its complete unprojected Range manifest now passes the existing Reconciler; the full gate-row set passes the shared in-memory Journal v2 Validator. The test asserts the truthful `NOT_EVALUATED` and `NOT_APPLICABLE` distinctions and confirms NO_TRADE disposition.
- Existing candidate-path hostile test still proves that removing the real `INPUT_SCOPE` predicate is rejected.

Exact-head GitHub CI on code/test HEAD above: all four workflows PASS:
- Full Repository Regression #3836: **2,479 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 #793: **2,479 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**.
- Dashboard Single Path #4089: **136 passed, 19 subtests passed**.
- Browser Render Smoke #4221: success; **zero browser errors**.

**Remaining coverage boundary:** this closes the actual no-sweep/no-direction short-circuit and adapter no-candidate return paths. It does not claim that every earlier Range engine validation failure, diagnostic short-circuit, split/warmup rejection, overlap rejection, geometry failure or outcome branch has full-manifest Journal v2 coverage. Continue one source-grounded path at a time; never infer or backfill missing events.


## Range sweep/no-sweep full-occurrence Journal v2 proof — exact-head CI green — 2026-12-25

**Code/test HEAD:** `849befd6b7230b23bc10e85d678b57d80f379c49`.

- Extended the real Range full-manifest integration test to cover both a real LONG candidate and a real NO_TRADE caused by no unambiguous sweep/reclaim. Both actual trace-enabled adapter occurrences are reconciled against the complete `RANGE-GATE-MANIFEST-v2` with the existing `reconcile_source_events`; every manifest gate row then passes the existing Journal v2 Validator in memory.
- The no-sweep occurrence carries the actual failed `UNAMBIGUOUS_SWEEP_RECLAIM` predicate and its false branch witness. Source-emitted applicability evidence accounts for both direction geometries, cost-adjusted geometry/floor and candidate finalization; adapter downstream gates are also represented as not applicable. Assertions verify `NOT_EVALUATED` for unselected direction checks and `NOT_APPLICABLE` for the downstream geometry/direction gates.
- Hostile removal of the real `INPUT_SCOPE` predicate remains rejected by the same Reconciler. Trace-on/off behavioral parity remains asserted. No fabricated predicate, inferred branch, alternate Reconciler or Journal writer was introduced.
- This closes the previously documented Range no-direction/early-sweep-short-circuit gap for the **no-sweep occurrence**. It does not establish universal coverage of every earlier engine rejection (for example input/series/feature/range-classifier early returns), every diagnostic failure, or all possible adapter paths. Those remain explicit future coverage work; do not generalize this proof beyond the two tested Range occurrences.

Exact-head CI on `849befd6b7230b23bc10e85d678b57d80f379c49` — all four workflows SUCCESS:
- Gate.io Dashboard Full Repository Regression run `51812033318`: **2,479 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1 run `51812033357`: **2,479 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**.
- Native OHLCV Dashboard Single Path run `51812033377`: **136 passed, 19 subtests passed**.
- Native OHLCV Browser Render Smoke run `51812033304`: **PASS**, browser errors empty; read-only/fail-closed, orders placed false.

The full-manifest Wave02 candidate proof on `f2d1d54980a399729ee9c505c536fb928179538f` remains valid; this Range change adds the no-sweep occurrence on the newer head. Structural Journal v2 validation is not performance validation or trading authorization.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


## Range diagnostic early-error source-prefix coverage — exact-head CI green — 2026-12-25

**Code/test HEAD:** `7b74d319bc0056a951280d65e348f032c627e2a0`.

- Added parametrized source-trace coverage for five actual early Diagnostic exits: invalid candidate type, incomplete feature snapshot/window, unclosed 15m diagnostic window, invalid ATR, and feature-snapshot/window mismatch.
- Each case asserts trace-on/off result parity, the exact source-observed final predicate/reason, strictly increasing shared source-event ordinals, and that no downstream Diagnostic predicates or control events are fabricated after the early return.
- The existing `normalize_source_trace_events` is used to bind each actual emitted prefix to an occurrence identity. No second normalizer or trace mechanism was introduced.
- Exact-head CI:
  - Full Repository Regression #3843: **2,484 passed, 1 skipped, 113 subtests passed**.
  - Universal Indicator Engine V1 #800: **2,484 passed, 1 skipped, 113 subtests passed**; focused indicator checks **27 passed**.
  - Native OHLCV Dashboard Single Path #4096: **success**.
  - Native OHLCV Browser Render Smoke #4228: **success**; browser/console errors empty.

**Important boundary:** these five new Diagnostic early-error cases currently prove source-observed trace prefixes and normalization only. They are **not** claimed as full-manifest Reconciler → Journal v2 Validator PASS cases. The frozen Range manifest presently has single-controller applicability declarations for selected gates; it does not yet encode every possible earlier Diagnostic failure as a valid controller for every later absent gate. Do not infer or fabricate downstream NOT_APPLICABLE rows. Next implementation must extend the existing manifest/Reconciler contract to express source-grounded alternative applicability controllers, then add real Diagnostic/Adapter occurrences that pass the complete unprojected Range manifest and existing Journal v2 Validator. Keep the existing Reconciler and Validator; do not introduce parallel implementations.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.



## Versioned alternative Applicability + Diagnostic early exits — implementation checkpoint — 2026-12-25

**Code/test HEAD before this documentation update:** `c55e66b8ea807418de3908eaf7cd22953df27df6`.

### What changed in the existing path

- The existing Reconciler now supports a v2 `ANY` Applicability expression as a set of alternative, source-bound proof controllers. Exactly one declared controller must be witnessed for an `ANY` event; its real prior predicate result must match, map to `applicable=false`, and be chronologically earlier. `ALL` still requires every ordered controller witness. Degenerate constant mappings remain rejected. Legacy single-controller manifests remain readable.
- Range Diagnostic now emits source-ordered `APPLICABILITY_DECIDED` evidence for every downstream Diagnostic gate skipped by each of its five real early exits: invalid candidate type, incomplete features/window, unclosed 15m window, invalid ATR, and feature/window mismatch. No downstream predicate is fabricated.
- Range manifest is versioned to `RANGE-GATE-MANIFEST-v5`. Each later Diagnostic gate declares the alternative early-failure controllers that can explain its absence; existing local touch-count and net-RR applicability causes remain separate alternatives rather than being overwritten.
- The Range adapter now emits source-backed applicability evidence for its downstream gates when Diagnostic is incomplete. Its downstream adapter manifest entries distinguish the Diagnostic-incomplete path from the completed-Diagnostic/no-engine-candidate path. The Diagnostic branch witness remains a separate branch proof.
- Added tests for v2 alternative selection, hostile/multiple alternative witnesses, degenerate mappings, frozen manifest shape, and five injected Diagnostic early-error paths through the complete unprojected Range manifest, existing Reconciler, and in-memory Journal v2 Validator. `DATA_EXCLUDED` is represented as its existing Journal v2 disposition in the shared test fixture; the production validator contract is unchanged.

### Evidence and verification boundary

- The candidate-path full-manifest Range → Reconciler → Journal v2 test remains in the same test and manifest.
- The five Diagnostic early-error variants are asserted to produce `DATA_EXCLUDED`, reconcile all manifest rows, and pass structural Journal v2 validation in memory. Trace evidence remains emitted through the existing shared source-order sinks.
- Adapter Split and next-open Geometry rejection are now also exercised against the complete Range manifest, existing Reconciler, and structural Journal v2 Validator. Split failure proves the later Overlap and Geometry gates are `NOT_APPLICABLE`; geometry failure records its actual predicate as `FAIL`.
- Warmup and Overlap have source-level trace tests: Warmup proves only its real adapter predicate is emitted before return; Overlap proves the real failed lock predicate and its exact downstream Geometry applicability witness. These two scenarios are **not yet full-manifest Journal v2 proofs** and remain explicit follow-up work.
- Exact code/test HEAD `c55e66b8ea807418de3908eaf7cd22953df27df6` passed all four GitHub Actions workflows: Full Repository Regression (run 3882: **2503 passed, 1 skipped, 113 subtests passed**), Universal Indicator Engine V1 (run 838: **PASS**), Native OHLCV Dashboard Single Path (run 4135: **PASS**), and Native OHLCV Browser Render Smoke (run 4267: **PASS**).
- This is structural provenance validation only; it is not strategy-performance evidence, trading approval, or permission to activate any writer or execution path.

PR #750 remains Draft/Open/Unmerged. No parallel Reconciler, Journal writer, Scorecard or Semantic Admission was introduced or activated. No merge, deployment, runtime/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.


### Warmup and Overlap — full-manifest Journal v2 coverage closed — 2026-12-25

**Exact code/test HEAD:** `a237f0037da058d320510f027b671a28e4e20309`.

- Range manifest advanced to `RANGE-GATE-MANIFEST-v7`. The real Adapter `CAUSAL_MULTITIMEFRAME_WARMUP=FAIL` is now an explicit `ANY` applicability controller for every later Range gate, including Engine and Diagnostic gates that never execute after this Adapter return.
- The Adapter emits one real Warmup predicate followed by manifest-bound applicability events in frozen flow order. Each target gate retains its own manifest source identity; each event points to the exact failed Warmup controller. No Engine/Diagnostic predicate was fabricated and no missing row is inferred by the Reconciler.
- Warmup early-return now reconciles the complete Range manifest and passes the existing structural Journal v2 Validator: Warmup is `FAIL`; every downstream gate is `NOT_APPLICABLE`.
- Overlap is now a real repeated-candidate scenario: the first actual Range candidate remains open; the second actual Engine candidate is rejected by the actual Adapter overlap lock. Both occurrences reconcile against the complete manifest and are validated together in one ordered Journal v2 run with selection ordinals 0 and 1.
- Existing full-manifest proofs remain green for candidate, no-sweep, five Diagnostic early-error variants, Split rejection and next-open Geometry rejection. No separate Reconciler or Journal implementation was added.
- Exact-head CI for the code/test head passed **4/4**: Full Repository Regression run 51818511710 (**2503 passed, 1 skipped, 113 subtests passed**); Universal Indicator Engine V1 run 51818511650 (**PASS**); Native OHLCV Dashboard Single Path run 51818511666 (**PASS**); Native OHLCV Browser Render Smoke run 51818511833 (**PASS**).

This remains structural evidence only, not profitability validation, trading approval, or permission to activate execution or writing paths. PR #750 remains Draft/Open/Unmerged; Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime activation, production Journal append, sealed 2025 data access, Paper/Live activation, orders or capital mutation.


## Wave02 real MANY loop → Reconciler → Journal v2 evidence — exact-head CI green — 2026-12-25

**Code/test HEAD:** `ad99e92e74d973eb18cd698def1919af7d7078bd`.

- Extended the existing full-manifest Wave02 candidate integration fixture; no new adapter, manifest, Reconciler or Journal implementation.
- The real `compression_signal` `REFERENCE_WINDOW_COMPLETE` MANY loop is now explicitly checked from source through the complete Reconciler output and Journal v2 validation.
- The fixture verifies descending source loop indexes are preserved exactly, the START/END boundaries bracket all real iterations, and END's declared count/index list exactly matches the emitted source rows.
- A hostile mutation of one actual normalized loop index is rejected by the same Reconciler with `LOOP_INDEX_COVERAGE_MISMATCH`; no sorting, renumbering or repair is allowed.
- Added trace-on/trace-off behavioral parity assertion on the exact same real Wave02 candidate input, excluding only trace payload fields.
- Exact-head CI passed **4/4**:
  - Full Repository Regression run 51822097969: **2503 passed, 1 skipped, 113 subtests passed**.
  - Universal Indicator Engine V1 run 51822097937: **PASS**.
  - Native OHLCV Dashboard Single Path run 51822097964: **PASS**.
  - Native OHLCV Browser Render Smoke run 51822097939: **PASS**.

**Coverage boundary:** this proves the compression reference-window MANY path in one real Wave02 candidate occurrence. The separate `range_signal` value-area cross-scan MANY path, including its zero-iteration/short-circuit proof where applicable, still needs its own real occurrence through the complete manifest and Journal v2. This does not certify every Wave02 source branch or strategy performance.

PR #750 remains Draft/Open/Unmerged. Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime activation, production Journal append, sealed 2025 access, Paper/Live activation, orders or capital mutation. Mother, Confirmation, News and Risk Gate remain untouched.
