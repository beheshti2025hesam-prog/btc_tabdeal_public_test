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
