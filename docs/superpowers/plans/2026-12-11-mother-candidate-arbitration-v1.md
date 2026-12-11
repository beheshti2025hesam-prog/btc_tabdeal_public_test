# Mother Candidate Arbitration V1 — Implementation Plan

## Goal
Allow the existing Mother Strategy Family Paper Lane to emit one selected candidate only when the existing evidence proves that exactly one candidate is fully eligible.

## Tasks
- [x] Inspect current lane, router, confirmation, risk, news, precision, Mother Signal/Confirmation/Risk/Decision specialists, and existing Paper projection.
- [x] Reuse the existing status and evidence fields; do not introduce candidate scores or variant priorities.
- [x] Select a candidate only when exactly one row passes all current lane gates.
- [x] Return explicit ambiguity when two or more candidates pass all gates.
- [x] Preserve one-candidate diagnostic behavior without treating blocked evidence as approval.
- [x] Keep blocked/empty lane result schema consistent.
- [x] Add deterministic tests for unique selection and multi-eligible ambiguity.
- [x] Run exact-head full repository regression: 1,892 passed + 106 subtests; Dashboard Single Path and Browser Render Smoke passed.
- [x] Independent review against PR #617 runtime fail-closed conditions; ambiguity still produces no candidate and no runtime fill.

## Acceptance
- Exactly one fully eligible candidate → Mother receives that candidate.
- Multiple fully eligible candidates → no selected candidate; UNKNOWN/review-required, no arbitrary winner.
- No eligible candidate → no Paper candidate promotion.
- No changes to live execution authority, risk veto, Paper activation, or legacy theoretical outcomes.
