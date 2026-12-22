# HES Replay Journal & Structural Identity — Design Review

**Date:** 2026-12-22  
**Review type:** Second-pass adversarial design review by the implementation assistant; NOT an independent external sign-off  
**Scope:** Journal Schema v1 and the four-level identity model  
**Reviewed baseline:** 22d326f3ba763c11ab1e48ba57d7beeaaacec802  
**Status:** DESIGN CONDITIONALLY ACCEPTABLE; IMPLEMENTATION HOLD

## Executive result

The revised Journal contract is internally more coherent after separating decision disposition from lifecycle terminal state and defining NOT_APPLICABLE as a gate status. The design is suitable to proceed to a standalone schema/validator design spike only after the unresolved contract inputs below are frozen. It is not approval to modify adapters, strategy logic, thresholds, historical artifacts, or execution paths.

This review is not represented as an independent reviewer sign-off. An independent reviewer remains required before any adapter-facing implementation or historical comparison.

## Findings

### Resolved in the Journal Schema v1 revision

1. **Decision/lifecycle conflation:** ENTRY_RECORDED was incorrectly listed as a final disposition despite an entry requiring a later terminal outcome. The contract now distinguishes DECISION_FINALIZED.disposition=ENTRY_AUTHORIZED from the ENTRY_RECORDED event and eventual lifecycle terminal state.
2. **Gate applicability ambiguity:** NOT_APPLICABLE was described as a reason but omitted from the status enum. It is now an explicit gate status, separate from NOT_EVALUATED.
3. **Silent gate omissions:** Every gate in the frozen per-run manifest must have a row for every candidate, including upstream-blocked and non-applicable states.
4. **Identity conflation:** Market structure, structural opportunity, candidate occurrence, and replay run remain four separate identity layers.
5. **Censor ambiguity:** Split boundary and physical data exhaustion are separate reason codes and counts.

### Open contract questions — must resolve before validator is treated as normative

1. **Run gate manifest source:** Extract exact ordered gate IDs and versions from each existing adapter/replay path. The illustrative gate-family list in the schema must not be mistaken for gates that currently execute.
2. **Candidate occurrence determinism:** Confirm whether each adapter can supply a stable source event key. If not, define a deterministic ordinal based on stable source row ordering and candidate emission order; prove it does not change with irrelevant iteration order.
3. **Structure anchor taxonomy:** Define typed, versioned anchor sets separately for Range Value-Area/Re-entry and SDE Compression/Breakout. Every anchor needs causal source candle lineage. Do not infer missing anchors.
4. **Cross-adapter comparability:** Define which structure kinds are genuinely equivalent across adapters. Different structure kinds must not collapse merely because prices/times match.
5. **Decimal canonicalization:** Freeze decimal serialization (sign, exponent, trailing zeros, negative zero) and missing-value rules. Tick-size normalization remains forbidden unless historical effective-time metadata and execution semantics justify it.
6. **Time contract compatibility:** Reconcile UTC millisecond representation and close/entry instants with the already-frozen adapter contracts, including source seconds precision and timeframe calendar rules.
7. **Split contract compatibility:** Verify half-open interval semantics against the exact authorized 2023/2024 artifact manifests. Do not silently impose this rule on artifacts that declare another convention.
8. **Lifecycle mapping:** Map each existing adapter event/reason to exactly one decision disposition and lifecycle terminal transition. Preserve current behavior as observed; schema design must not invent a new trade outcome.
9. **Gate evidence availability:** For every gate, identify the minimum reconstructable evidence fields actually emitted today versus missing. Missing evidence must be marked unavailable, not fabricated.
10. **Identity status cardinality:** Define behavior when market_structure_id resolves but structural_opportunity_id does not, and when candidate facts are malformed. Candidate occurrence journaling must remain possible even when either structural ID is unresolved.

## Required validator design properties

- Pure functions; no network, exchange access, filesystem mutation, or strategy imports.
- Separate canonical payload builders for market_structure_id and structural_opportunity_id.
- Versioned canonical JSON rules and stable SHA-256 digest.
- Persist canonical payload alongside digest and compare payloads after digest matches.
- Explicit RESOLVED / UNRESOLVED state; never mint partial IDs.
- Decimal-only canonical price handling; reject floats unless converted from an explicitly preserved exact source representation.
- Gate manifest completeness and ordered gate rows per candidate.
- Exactly one decision disposition and exactly one lifecycle terminal state, with state-transition validation.
- Sequence monotonicity, duplicate record detection, and previous-record hash verification.
- Deterministic fixtures for each invariant and negative cases.

## Safe next steps

1. Complete source inspection for exact gate manifests, event mappings, source event keys, and anchor availability.
2. Freeze the unresolved contract decisions in a short addendum.
3. Obtain independent review of the design.
4. Only then implement the standalone validator and synthetic fixtures, without adapter changes.
5. After validator/fixtures pass, seek separate explicit approval for authorized 2023/2024 artifact comparison.
6. Any adapter modification remains a later, separately authorized step.

## Hard boundaries

- PR #739 remains Draft/Open/Unmerged.
- No merge to main, deployment, order activation, Paper or Live execution.
- 2025 remains sealed and untouched; no ER64 rerun.
- Thresholds, strategy rules, cooldown behavior, adapter outputs and historical artifacts remain unchanged.
- 2023/2024 comparisons are not run under this design-review step.
