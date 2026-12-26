# SDE Journal v2 applicability semantics correction — 2026-12-25

## Root cause

The full Wave02 adapter -> Reconciler -> Journal v2 probe reached the Journal validator, but Journal v2 rejected source-backed NOT_APPLICABLE rows for three Range signal gates (EXPECTED_RANGE_REGIME, VALUE_AREA_CROSS_SCAN_COMPLETE, and LONG_REENTRY_PATH_SELECTED). These checks are unconditional inside range_signal, but the Wave02 adapter may legitimately not dispatch the Range signal function for a non-Range hypothesis/regime. The adapter already emits a source-bound APPLICABILITY_DECIDED proof for that exact path.

The manifest incorrectly defined conditional solely as branch_id != ALWAYS. That conflated source-local branch selection with cross-function applicability. Journal v2 uses conditional to decide whether a source-proven NOT_APPLICABLE result is structurally permitted.

## Correction

conditional now means that a gate can be either branch-conditional (branch_id != ALWAYS) or source-applicability-conditional (applicability_controller is declared). An ALWAYS source-local gate with an applicability controller remains unconditional within its own function, but is Journal-conditional across the complete adapter occurrence. The existing Reconciler still requires the exact source identity, a prior controller predicate, and a valid APPLICABILITY_DECIDED proof; absence is never inferred.

The manifest version advances to SDE-WAVE02-GATE-MANIFEST-v19, changing its digest. No signal calculation, candidate acceptance, strategy threshold, risk decision, or trading authority changes.

## Regression corrections

- Regression proves an ALWAYS gate with a valid applicability controller reconciles to NOT_APPLICABLE.
- Regression proves an ALWAYS gate without an applicability controller cannot be marked conditional.
- Source-only manifest projections explicitly drop upstream applicability authority when the upstream controller is intentionally excluded.
- The in-memory Journal fixture now includes the required CANDIDATE_OBSERVED record for a candidate disposition; Journal validation itself was not weakened.

## Validation

The exact full Wave02 adapter -> existing Reconciler -> in-memory Journal v2 probe, source-only Range/Wave02 tests, hostile-evidence tests, and full repository suite must all pass on the final exact head. Earlier green results do not certify a later head.

## Safety

Research-only. No Journal writer, Scorecard, Semantic Admission, worker, scheduler, Mother, Confirmation, News, Risk, Paper, Live, execution, order, production dataset or capital state is activated or changed. The 2025 archive remains sealed.



## Family selection versus engine readiness — 2026-12-26

The Range → Reconciler → Journal v2 proof exposed a second absence boundary: selecting a strategy family/regime does not prove that the signal engine actually ran. The adapter can select the family but short-circuit before the engine because its closed-candle warmup or ATR prerequisite is not ready.

The manifest now distinguishes two levels:

- `RANGE_SIGNAL_WARMUP_APPLICABLE` / `SIGNAL_WARMUP_APPLICABLE`: family-and-regime selection for the adapter-level warmup gate itself.
- `RANGE_ENGINE_APPLICABLE` / `COMPRESSION_ENGINE_APPLICABLE`: actual downstream signal-engine readiness, including the relevant warmup and ATR prerequisite.

Every downstream Range or Compression signal gate is controlled by its engine-readiness witness. Therefore, a failed adapter warmup is recorded as a failed adapter predicate while downstream signal-function gates become source-backed `NOT_APPLICABLE`; they are not mislabeled as failed or silently omitted.

The Compression breakout gates retain both valid non-applicability paths using versioned `ANY` applicability: the adapter may not dispatch the Compression engine, or the Compression engine may execute and reject its compression-range prerequisite. The Reconciler accepts exactly one matching, source-bound witness for this `ANY` expression and still rejects ambiguous or fabricated evidence.

The Wave02 gate manifest advanced from `SDE-WAVE02-GATE-MANIFEST-v19` to `SDE-WAVE02-GATE-MANIFEST-v20` for engine-readiness controllers, then to `SDE-WAVE02-GATE-MANIFEST-v21` for explicit signal-availability control over candidate construction and all downstream candidate gates. The v21 contract ensures that a selected family with no emitted signal does not create unproven absences in candidate geometry, direction, entry, or outcome checks. Adapter short-circuits now emit source-bound applicability witnesses; downstream candidate gates are recorded as NOT_APPLICABLE when no signal reaches the candidate engine. Candidate and outcome-evaluation short-circuits also retain explicit blockers for candidate-construction, overlap, and next-open risk checks. The manifest digest changes accordingly.

This is evidence-contract-only. Signal formulas, regime labels, candidate geometry, costs, risk policy, strategy authority and execution permissions are unchanged.
