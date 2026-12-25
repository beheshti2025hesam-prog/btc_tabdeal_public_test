# Range / Wave02 source gate manifests v1 — 2026-12-24

Status: **FROZEN SOURCE INVENTORY / OBSERVED-TRACE VALIDATOR ONLY**  
Target: PR #750, research-only. This is not a Journal writer and does not authorize admission or scoring.

## 1. Why this manifest exists

The Range and Wave02 adapters already expose optional predicate-origin traces. A trace contains only checks that actually executed. It is therefore incorrect to equate a missing trace row with PASS, or to make a one-row-per-check assumption where the source evaluates a predicate repeatedly inside a loop.

The frozen source inventory lives in `research/sde_replay_gate_manifests_v1.py`:

- `RANGE_V2_GATE_MANIFEST`: adapter `blackbox_range_v2`, version `blackbox_range_v2`, 50 source-scoped check identities.
- `WAVE02_V2_GATE_MANIFEST`: adapter `sde_wave02_v2`, version `sde_wave02_v2`, 34 source-scoped check identities.

A check identity is the tuple (provenance namespace, source function, check ID), not check ID alone. Every entry freezes check version, source version, trace-contract version, namespace, cardinality, branch identifier and flow order.

## 2. Range v2 inventory

The 50 entries are separated by source owner:

1. 22 strategy-local checks from `evaluate_range_strategy`, source version `hes-range-mean-reversion-v2.0.0-research`, trace contract `RANGE-ENGINE-PREDICATE-TRACE-v1`.
2. 19 adapter-execution diagnostic checks from `diagnose_range_candidate`, source version `hes-range-multi-failure-diagnostics-v1.0.0`, trace contract `RANGE-DIAGNOSTIC-PREDICATE-TRACE-v1`.
3. 9 adapter-execution checks from `build_blackbox_range_v2_adapter`, source version `blackbox_range_v2`, trace contract `RANGE-ADAPTER-PREDICATE-TRACE-v1`.

The diagnostic trace is deliberately kept in `ADAPTER_EXECUTION_CHECK`. The diagnostic independently recomputes feature/window consistency and failure explanations; it is not substituted for the engine's predicate-origin trace and does not become a Mother or central Risk Gate result. It is traced because the adapter consumes its completion and checks when deriving its research regime classification.

The diagnostic trace is opt-in and side-effect-only. The returned diagnostic object is unchanged with tracing enabled or disabled. The adapter passes the existing per-occurrence trace sink and the decision close timestamp into the diagnostic only in trace mode.

## 3. Wave02 inventory

The 34 entries cover the current source path:

- Causal regime labeler: warmup and ordered BULL / BEAR / RANGE / TRANSITION classifier branches.
- Adapter: regime availability, hypothesis/regime match, signal warmup, explicit Range regime classification, overlap lock and next-open risk check.
- Compression signal: expected regime, warmup, reference-window checks, Q20 compression, quote-volume spike and directional breakout/breakdown.
- Range volume-profile signal: expected RANGE, warmup, value-area availability, upper/lower cross scan, short/long re-entry and short POC target.
- Candidate construction: next-open split/contiguity and directional risk/target geometry.

Three check identities have `MANY` cardinality because the source evaluates them in loops:

- `REFERENCE_WINDOW_COMPLETE` — compression reference-window scan; source evaluation indices descend.
- `VALUE_AREA_UPPER_CROSS` — Range value-area cross scan.
- `VALUE_AREA_LOWER_CROSS` — Range value-area cross scan.

Their source evaluation order is preserved. The manifest validator checks uniqueness of each loop index but does not sort or rewrite source order.

## 4. Trace validation and hostile tests

`validate_predicate_trace` validates observed rows only:

- Exact source function, check ID, namespace, check version, source version and trace-contract version.
- Stable PASS / FAIL / NOT_EVALUATED semantics and reason requirements.
- Contiguous per-occurrence trace order, valid event time and SHA-256 evidence digest.
- Singleton cardinality and unique loop evaluation indices.
- No unknown check IDs, source namespaces or fabricated Mother/Risk namespaces.

Tests bind actual Range engine, Range adapter, Range diagnostic and Wave02 adapter traces to their frozen manifests. Additional hostile tests mutate source identity/version, namespace, result/reason, duplicate singleton rows, order and repeated loop indices.

A successful manifest check has scope `OBSERVED_SOURCE_TRACE_TO_FROZEN_MANIFEST_ONLY`. It explicitly does **not** certify absent-check explanations, semantic correctness of predicate results, Journal occurrence/gate coverage, Mother/Risk authority, costs or statistical eligibility.

## 5. Remaining blockers — Writer is still prohibited

This source inventory is necessary but not sufficient for the Journal v2 bridge.

1. **Repeated checks:** the current Journal v2 structural validator still expects exactly one `GATE_EVALUATED` row per manifest entry and occurrence. It cannot yet represent all `MANY` source evaluations. Before Writer, extend the v2 contract/validator to preserve each loop evaluation with its source evaluation index and trace order, without aggregation or loss.
2. **Absent checks:** the manifest trace validator does not infer `NOT_EVALUATED` or `NOT_APPLICABLE`. A separate pure reconciliation contract must prove each absence from the actual source short-circuit predecessor or a frozen branch predicate. It must not infer status from the final NO_TRADE/CANDIDATE disposition.
3. **Branch matrix:** current real-output fixtures prove trace-on/off equivalence on representative Range and Wave02 paths. They do not yet constitute exhaustive hostile branch coverage for every Range engine, diagnostic, adapter, Wave02 classifier, signal, loop and candidate branch. Add explicit branch fixtures and prove the expected observed trace sequences and absence explanations.
4. **No fabricated PASS:** only observed source trace rows can map to PASS/FAIL. A missing row can never be repaired by guessing. If the branch cannot be proven from trace evidence, contract validation must fail closed.

The correct next step is therefore to finish the branch/absence reconciliation contract and hostile matrix, then extend the Journal v2 validator for `ONE` / `MANY` cardinality. Only after those pass may one shared Range/Wave02 Writer be implemented.

## 6. Operational locks

- Shared Journal Writer: **NOT IMPLEMENTED / BLOCKED**
- Semantic Admission: **OFF**
- Scorecard: **OFF**
- Scheduler / worker: **OFF**
- Production Journal append: **OFF**
- PR #750: **Draft / Open / Unmerged**
- No merge, deployment, VPS mutation, Paper/Live activation, orders, capital mutation, Mother/Confirmation/Risk changes or 2025 dataset access.


## Signal-level branch evidence update — 2026-12-25

The Wave02 manifest now binds the compression path's regime/warmup gates, reference-loop completion, compression-range gate, volume spike and Bull/Bear branch selection to explicit source predicates and branch witnesses. The Range signal manifest now binds regime/warmup, value-area availability, cross-scan completion, short re-entry/POC and long re-entry selection. The existing per-decision source-order stream and the existing Reconciler remain the only intended path.

This update is not a full manifest certification: early-exit Applicability, candidate geometry, adapter overlap/risk and Range engine/diagnostic/adapter branch evidence remain outstanding. Do not treat either manifest as reconciler-certified until `reconcile_source_events` accepts complete real source events. Writer, Scorecard and Semantic Admission stay OFF.
