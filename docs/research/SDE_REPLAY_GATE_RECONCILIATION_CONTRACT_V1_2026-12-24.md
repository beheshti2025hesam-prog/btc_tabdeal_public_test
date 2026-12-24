# SDE Replay Gate Reconciliation Contract v1 — 2026-12-24

Status: **DESIGN FROZEN; PARTIAL ISOLATED IMPLEMENTATION; NOT INTEGRATED OR CERTIFIED**

Scope: research-only reconciliation of source predicate traces from `blackbox_range_v2` and `sde_wave02_v2` into Journal v2 gate rows. This contract does not create a Writer, grant semantic admission, or alter Mother, Confirmation, Risk, execution, or capital authority.

## 0. Implementation checkpoint — 2026-12-24

A first isolated implementation now exists in `research/sde_replay_gate_reconciler_v1.py`. It is a pure in-memory reconciler for a strict v1 source-event envelope and returns Journal-shaped gate rows without writing or mutating a Journal. Its contract-level tests are in `tests/research/test_sde_replay_gate_reconciler_v1.py`.

The isolated implementation covers:
- source/manifest/occurrence binding and evidence digest checks;
- source-ordered predicate events and exact branch-controller/result mapping;
- proof-backed `NOT_EVALUATED` for unselected branches;
- `MANY` loop START/END boundaries, exact count/index coverage, and zero-iteration proof;
- hostile checks for missing/forged branch evidence, controller-result mismatch, and loop count/index tampering.

**Boundary:** this module is not yet wired to Range or Wave02 source instrumentation. The current frozen production manifests do not yet carry the required branch-controller and loop metadata. The Journal v2 validator still uses one-row-per-manifest-entry coverage and has not adopted `ONE`/`MANY` reconciliation. Therefore this is a tested contract component, not a source-to-Journal end-to-end capability. No Writer, Scorecard, or Semantic Admission is enabled.

## 1. Why the current contract is insufficient

The current manifest records source identity, source/check versions, provenance namespace, `ONE`/`MANY` cardinality, branch label and flow order. Its trace validator checks observed rows only. Journal v2 currently requires exactly one `GATE_EVALUATED` row for each manifest entry and occurrence. Those two behaviors cannot faithfully represent repeated loop evaluations or prove why a conditional check is absent.

A final `NO_TRADE`, `REJECTED`, `CANDIDATE`, return value, or later gate failure is never evidence that an earlier branch did or did not execute.

## 2. Versioned envelope

The reconciler must require all of the following to match the frozen run manifest:

- `reconciliation_contract`: `hes.replay_gate_reconciliation.v1`
- adapter id and adapter version;
- source manifest schema, manifest version and canonical SHA-256;
- trace contract version, source function and source version for every trace event;
- occurrence key, decision candle id and evaluation ordinal;
- source event time in integer Unix seconds, converted exactly to Journal milliseconds.

Unknown fields that can affect branch, loop, ordering, status, or provenance must fail closed. No default branch, inferred controller, synthetic evaluation index, or implicit zero-iteration assumption is permitted.

## 3. Evidence event types

The source instrumentation must emit an append-only ordered event stream. Every event carries source function/version, trace contract version, occurrence key, monotonically increasing source event ordinal, integer source timestamp, and a SHA-256 digest of the canonical input evidence.

### 3.1 PREDICATE_EVALUATED

Required fields: manifest check identity (namespace, function, check id, check version), result (`PASS`/`FAIL`), reason code (null only for PASS), and for `MANY` checks a non-negative source loop index. A `ONE` check may occur exactly once. A `MANY` check may occur zero or more times only when its loop boundary is also proven.

### 3.2 BRANCH_DECIDED

Required fields: exact manifest `branch_id`, controller check identity, controller result, selected boolean, and evidence digest. The branch decision must be emitted at the source branch point, after the controller predicate and before any check whose reachability it controls. The manifest must freeze the allowed controller identity and the result-to-selection mapping; a free-form reason string is not proof.

A branch is proven not entered only when a matching `BRANCH_DECIDED(selected=false)` exists, its controller predicate exists earlier in the same occurrence, the controller result matches the frozen mapping, and the branch decision precedes the skipped check's flow position. Missing or contradictory branch evidence invalidates the occurrence.

### 3.3 LOOP_BOUNDARY

Required fields: manifest check identity, loop id, loop start/end marker, declared iteration count, and ordered source iteration indexes. The declared count must equal the number of corresponding predicate events. A zero-iteration `MANY` check is valid only with an explicit start/end boundary declaring count zero and an empty index list. Nonzero loops require unique indexes and exact one-to-one coverage; missing, duplicate, reordered, or fabricated indexes fail closed.

### 3.4 APPLICABILITY_DECIDED

`NOT_APPLICABLE` is permitted only where the frozen manifest explicitly declares an applicability controller and its allowed outcomes. A matching source event must identify that controller and evidence digest. Conditional branch absence is represented as `NOT_EVALUATED`, not `NOT_APPLICABLE`.

## 4. Deterministic reconciliation algorithm

For each occurrence:

1. Validate the complete source event stream against the frozen manifest and source/trace versions.
2. Validate strictly increasing event ordinals and nondecreasing source event times; reject duplicate event identities.
3. Validate every observed predicate, branch decision, loop boundary and applicability decision.
4. For each `ONE` entry:
   - one predicate event → one Journal `GATE_EVALUATED`;
   - no predicate event → emit `NOT_EVALUATED` only with a valid negative branch witness for that exact entry, otherwise reject;
   - more than one predicate event → reject.
5. For each `MANY` entry:
   - emit one Journal gate row per actual predicate evaluation, preserving source loop index and order;
   - zero rows are accepted only with a valid zero-iteration loop boundary or a valid negative branch witness proving the loop itself was not entered;
   - do not collapse multiple evaluations into one row.
6. Emit `NOT_APPLICABLE` only from a valid explicit applicability witness.
7. Preserve every source event reference, evidence digest, source ordinal, loop index and branch witness reference in the Journal payload. No source event is silently dropped.
8. Compare emitted Journal rows to the complete expected occurrence trace. Any unexplained absence, extra event, duplicate, chronology conflict, or source/manifest mismatch rejects the whole occurrence.

The reconciler must be pure and deterministic. It must not write, append, retry, repair, compact, or mutate any Journal.

## 5. Journal v2 cardinality extension

The run manifest gate entry must freeze:
- `cardinality`: `ONE` or `MANY`;
- `branch_id` and `conditional`;
- source function/version and trace contract version;
- controller identity and allowed result mapping for conditional entries;
- loop id and index semantics for `MANY` entries;
- applicability controller only where `NOT_APPLICABLE` is allowed.

Journal v2 validation must reconcile rows by (occurrence key, manifest check identity, source evaluation ordinal), not by positional `zip(rows, gates)`. For `ONE`, exactly one row is required after reconciliation. For `MANY`, zero or more rows are accepted only when the associated loop/branch proof validates. Completion `gate_record_count` counts actual emitted gate rows, including every loop evaluation and every proof-backed absence row.

Each Journal gate row must preserve `source_evaluation_ordinal`, `source_trace_ref`, `input_evidence_sha256`, and, where applicable, `source_loop_index`, `branch_witness_ref`, `loop_boundary_ref`, or `applicability_witness_ref`.

## 6. Hostile test matrix — mandatory before Writer

- Unknown/forged check, controller, branch id, loop id, source function/version, trace version, namespace or manifest digest.
- Missing branch witness; witness after the skipped gate; wrong occurrence; wrong controller result; flipped selected boolean; fabricated reason text.
- Branch witness without its controller predicate; controller predicate without a branch witness; conflicting witnesses for the same branch.
- `ONE` duplicated, missing unconditional `ONE`, conditional `ONE` absent without proof.
- `MANY` duplicate index, missing index, reordered index, count mismatch, false zero-iteration claim, empty loop with nonempty index list, nonempty loop with no predicate rows.
- Nested branches, mutually exclusive long/short branches, both branches falsely selected, neither branch selected without proof.
- `NOT_APPLICABLE` on an unconditional entry, unknown applicability controller, contradictory applicability evidence.
- Timestamp mismatch, non-monotonic source ordinal, duplicate event id, tampered evidence digest, event after occurrence finalization.
- Journal row count tampering, source reference substitution, proof reference substitution, gate order manipulation, candidate/finalization chronology manipulation.
- Real-output fixtures for every Range engine, Range diagnostic, Range adapter, Wave02 classifier, both Wave02 signal paths, candidate construction and adapter execution path.

Tests must include positive fixtures for each legitimate branch and loop state, plus one-variable-at-a-time hostile mutations. A fabricated PASS or an absence inferred from final disposition is an unconditional failure.

## 6.1 Source-grounded controller hazards found during implementation review

The current source code contains branch structures that cannot safely be mapped to a single binary controller without adding explicit source evidence or extending the controller expression contract:

- **Range engine LONG/SHORT geometry:** `UNAMBIGUOUS_SWEEP_RECLAIM` proves only that exactly one of `long_setup` and `short_setup` is true. Its PASS result does not identify which direction was selected. Do not map the same PASS outcome to both branch IDs. Instrument distinct observation-only `LONG_SETUP_SELECTED` and `SHORT_SETUP_SELECTED` controller predicates (or freeze an equally explicit typed outcome) before reconciling `LONG_RANGE_GEOMETRY` and `SHORT_RANGE_GEOMETRY`.
- **Wave02 causal regime cascade:** Bull, Bear, Range and Transition are an ordered classifier cascade. The Range branch requires both Bull and Bear classifier predicates to have failed; Transition requires Bull, Bear and Range to have failed. A single-controller mapping is insufficient. The isolated reconciler now supports a frozen ordered `ALL` multi-controller conjunction (identity + observed result for each controller) and rejects controller-order reversal. Production manifest metadata and source-emitted multi-controller witnesses are still absent.
- **Wave02 candidate direction:** `candidate_for` selects LONG versus SHORT from the signal's direction field. Candidate geometry branch proof must bind to an explicit source-emitted direction selector, not infer direction from a final candidate or disposition.
- **Loop boundaries:** Compression reference-window and Range value-area cross scans must preserve their actual source iteration indexes and exact boundary counts. The observed current loop bounds may be deterministic, but the reconciler must consume emitted boundaries rather than hard-code expected counts.

These are implementation constraints discovered from the current source, not permissions to change strategy decisions. Branch/controller instrumentation remains observation-only and must preserve the current return values and decisions.

## 7. Release gates

This design document does **not** close the implementation gate. The following remain blocked until code and exact-head CI prove them:

1. Add frozen controller/loop/applicability metadata to source manifests.
2. Instrument source branch and loop boundary events without changing strategy decisions or returned values.
3. Implement pure reconciler and Journal v2 `ONE`/`MANY` validator support.
4. Build exhaustive real-output and hostile branch matrix.
5. Run focused tests and all required repository CI on the exact final HEAD.
6. Independent review of evidence provenance and no-fabrication guarantees.

Only after all six pass may the single shared Range/Wave02 Writer be considered. Scorecard and Semantic Admission remain OFF until that Writer and its validation are complete.

## 8. Operational locks

PR remains Draft/Open/Unmerged. No merge, deployment, VPS mutation, scheduler/worker activation, production Journal append, 2025 dataset access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## 6.2 Exact-source wiring audit — 2026-12-24

The current branch source was re-read at PR HEAD `1b8c1cecb113481a68d4d492f1e1ba030c5b1222`. This audit is source inspection only; no strategy replay, historical data read, or runtime activation was performed.

### Range path

- `blackbox_range_v2` already creates an optional `predicate_trace` when `trace_enabled` is true and passes that sink into the existing `evaluate_range_strategy(..., trace_out=...)` and `diagnose_range_candidate(..., trace_out=...)` calls.
- The current engine and diagnostic traces are predicate rows, not the reconciler's source-event envelope. They do not yet emit `BRANCH_DECIDED`, `LOOP_BOUNDARY`, or explicit applicability events with occurrence identity, source-event ordinal, and source-event references.
- The engine's `UNAMBIGUOUS_SWEEP_RECLAIM` remains an XOR predicate. It does not distinguish LONG from SHORT; no branch witness may be inferred from its PASS result.
- The diagnostic's repeated boundary scans need source-emitted loop START/END and exact iteration indexes. Existing per-check trace order is not a substitute for loop boundary proof.

### Wave02 path

- `research/sde_wave02_evaluator_v2.py` has optional `trace_out` parameters on `compression_signal`, `range_signal`, and `candidate_for`, and a predicate-only `trace_predicate` helper.
- The current `main()` evaluation call sites invoke those functions without `trace_out`. Therefore the existing Wave02 trace hooks are not connected to the evaluator's actual run path.
- Even when directly supplied a sink, the legacy Wave02 rows use fields such as `evaluation_order`, `evaluated_at`, `decision_index`, and `evaluation_index`; they do not satisfy the reconciler event envelope and do not emit ordered classifier-cascade witnesses or loop boundary events.
- The Range signal loop over reference windows and the compression loop need exact emitted boundaries/indexes. Candidate LONG/SHORT geometry needs a source selector witness tied to the actual signal direction.

### Integration decision

Do not add an adapter shim that fabricates the missing source events from legacy predicate rows or final regime/candidate values. The next code slice must instrument the actual source branch points and loop boundaries in optional trace mode, thread the sink through the Wave02 evaluator's real call graph, and prove trace-on/off return-value parity with real fixtures. Only then should production manifest controller/loop metadata be frozen and Journal v2 cardinality integration begin.

This finding narrows the next implementation task and prevents duplicate trace collectors or a false claim of end-to-end reconciliation. The shared Writer remains blocked; Scorecard and Semantic Admission remain OFF.


## 6.3 Wave02 evaluator trace-path connection — 2026-12-24

The Wave02 evaluator's real `main()` call path now threads one optional predicate trace sink through the existing signal dispatch and candidate builder:

- `evaluate_hypothesis_signal(..., trace_out=...)` dispatches Range hypotheses to `range_signal` and Bull/Bear hypotheses to `compression_signal` without changing their strategy logic.
- `evaluate_hypothesis_candidate(..., trace_out=...)` forwards the same sink to `candidate_for`.
- The CLI flag `--predicate-trace` is opt-in. With the flag absent, the sink remains `None`, preserving the existing default behavior and avoiding trace payload growth. When enabled, the existing predicate observations are attached to each per-candle decision event. The current report does not yet include a run-level trace-mode marker; do not infer trace mode from an empty or missing per-event list.
- Focused tests cover the same dispatch helpers used by `main()`, including Range and compression early exits, candidate construction, shared sink ordering, and trace-on/trace-off return parity.

**Verification:** all four PR workflows passed on code/test commit `2466cd6bfee8a079e65465a76bfb83e56871500c`; full repository regression: **2,443 passed, 1 skipped, 113 subtests passed**. A follow-up report-header metadata experiment was reverted rather than retaining untested code. Subsequent commits restore the exact CI-verified source content and update documentation/checkpoint only.

**Boundary:** this connects legacy predicate observations to the actual Wave02 evaluator call graph; it does not yet emit the reconciliation contract's source event envelope. In particular, it does not add source-bound `BRANCH_DECIDED` events for the Bull → Bear → Range → Transition cascade, explicit direction-selector witnesses, or `LOOP_BOUNDARY` events with exact source iteration indexes. The existing `MANY` checks remain legacy predicate rows. Do not treat this as reconciler-ready or Journal v2 integration.

No replay was run, no historical dataset was read, and no production output or Journal was written. Default execution remains trace-off. Range source instrumentation remains unchanged. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF.


## 6.4 Wave02 source loop-boundary instrumentation — 2026-12-24

The Wave02 signal functions now emit optional source-control-flow boundary observations alongside the existing predicate sink:

- `compression_signal`: `COMPRESSION_REFERENCE_WINDOWS` START/END, with the exact descending indexes actually executed for `REFERENCE_WINDOW_COMPLETE` (55 iterations in the fully warmed normal path; shorter evidence is recorded if the source loop exits early).
- `range_signal`: `VALUE_AREA_CROSS_SCAN` START/END, separately bound to `VALUE_AREA_UPPER_CROSS` and `VALUE_AREA_LOWER_CROSS`, with the exact ascending indexes actually executed. Both checks share the same source loop and therefore share the same flow-order position in the frozen manifest.
- The CLI's existing `--predicate-trace` opt-in now attaches the separate `control_flow_trace` list to each corresponding decision event. Default execution remains trace-off. Predicate rows remain unchanged and no control-flow row is represented as a PASS/FAIL gate.
- The Wave02 manifest freezes the two loop identities and index directions. The source control records bind each boundary to its exact check identity and use the existing Wave02 source/trace versions.
- Focused tests assert exact indexes/counts and trace-on/trace-off return parity using synthetic candles only.

**Verification note:** the first full CI attempt exposed one hostile test assertion: upper/lower loop START event IDs collided because the check identity was not part of the digest. The source evidence digest was corrected to include the check identity. The next run then exposed an incorrect assertion in the new test (it inspected an END-only field on a START record); the assertion was corrected to inspect the matching END records. No strategy behavior was changed. Source commit: `5337c6de91bb3a6d6945b991d4bc52848bdca340`; test correction: `ab8cc257ecf9374efea0d266ed9f9d0f68e6823e`. Exact-head CI is pending and must pass before this slice is considered verified.

**Important limitation:** these are source-local control-flow records, not yet complete reconciler events. They do not yet include occurrence/candle/evaluation envelope binding or one globally monotonic source-event ordinal shared with predicate rows. The current reconciler therefore must not consume them directly. The next step is a single source event stream that preserves predicate/control-flow interleaving and occurrence identity, then actual branch-controller witnesses for the Wave02 regime cascade and candidate direction. Journal v2 integration remains blocked.

No replay or historical dataset was read. No production Journal was written. Shared Writer remains blocked; Scorecard and Semantic Admission remain OFF.


### Exact-head verification closure for section 6.4 — 2026-12-24

All four PR workflows completed successfully on PR head `8a67346ab1a466f2ac0da594f51ae3b8729b99e5`:

- Full repository regression: **2,447 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: passed.
- Native OHLCV Dashboard Single Path v1: passed.
- Native OHLCV Browser Render Smoke v1: passed.

This closes the CI gate for the current source-local loop-boundary instrumentation and its tests only. It does not close the source-event envelope, branch-controller, reconciler integration, or Journal v2 gates described above.
