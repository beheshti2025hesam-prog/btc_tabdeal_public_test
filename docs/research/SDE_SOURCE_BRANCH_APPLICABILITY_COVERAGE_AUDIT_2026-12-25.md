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
