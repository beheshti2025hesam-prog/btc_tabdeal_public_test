# Implementation Plan — Indicator Family Shadow OOS Integration

Date: 2026-12-15
Priority: P0
Branch: feat/indicator-family-shadow-oos-v1-20261215
Base: PR #660 head 49878f48916f5fd0b233e704106fa2c7dba59efc

## Objective

Bring the existing indicator_strategy observer into the current immutable family OOS evidence pipeline, with variant-level identity and explicit observation-only status. Reuse the current OOS ledger, matched-baseline ledger, run-manifest ledger, and Blackbox evidence audit. Do not create another orchestrator, journal, service, timer, or performance path.

## Scope

- Support indicator_strategy in OOS preregistration and matched-baseline contracts.
- Bind every indicator registration and baseline event to one exact variant.
- Add a versioned dynamic source-map run manifest while retaining existing Strategy V2 v1 manifest compatibility.
- Make future indicator observer decisions/outcomes carry exact candidate time, run/release/source identity, and frozen OOS assignment.
- Use the explicit zero-R no-trade matched baseline for indicator variants.
- Audit existing indicator observer ledgers per variant as shadow OOS observations only.
- Keep all indicator observations excluded from performance eligibility, training labels, and tournament hypothesis qualification.

## Implementation steps

1. **Contract and compatibility**
   - Add the three known indicator variants to the OOS contract.
   - Require strategy_variant_id for indicator preregistrations and baseline events.
   - Match assignments and verification on family, version, and variant.
   - Add a validated preregistration-ledger loader.
   - Preserve legacy Trend/Range event hashes and existing v1 run manifests.

2. **Immutable run provenance**
   - Add a v2 run-manifest shape with a validated relative source-path map and run scope.
   - Verify every file against the exact immutable release directory.
   - Keep Strategy V2 v1 manifest creation and verification unchanged.

3. **Forward observer integration**
   - Create one immutable run manifest per indicator observer process.
   - Attach run/release/source identity and candidate timestamp to future opened candidates.
   - Assign TRAIN/OOS only from the frozen preregistration and exact variant.
   - Append the zero-R baseline event only for a candidate assigned to OOS.
   - Copy candidate provenance and assignment into the resolved outcome.
   - Mark the outcome as a hypothetical 1m OHLC research proxy, never a confirmed Paper fill.

4. **Blackbox evidence audit**
   - Consume the existing indicator decision and outcome ledgers.
   - Verify candidate/outcome identity, source-record hashes, input-window hashes, run manifest, release files, variant, OOS assignment, and baseline evidence.
   - Reconstruct the exact entry-to-exit path from the existing sealed Gate.io 1m feed, verify the rolling path hash, and independently replay stop-first OHLC exits.
   - Report TRAIN and OOS observations separately for each variant.
   - Hard-exclude all indicator shadow outcomes from eligible_outcomes, the tournament, and training.

5. **Evidence and documentation**
   - Preserve the 2026-12-15 read-only audit and its source hashes.
   - Record the distinction between historical replay, current forward shadow, and Strategy V2 family projections.
   - Keep the current active service and production state untouched.

## Verification

Baseline before edits:
- test_strategy_family_oos_preregistration_v1.py
- test_blackbox_tournament_runtime_v1.py
- test_strategy_v2_run_provenance_v1.py
- test_indicator_strategy_forward_paper_v1.py
- Baseline: 30 passed.

After implementation:
- Focused OOS/provenance/indicator/Blackbox + market-reader suite: 54 passed.
- Additional checks required before PR completion:
  - Full repository pytest regression.
  - python -m compileall on changed Python modules.
  - git diff --check.
  - Exact-head CI after the branch is pushed.
  - Confirm the active VPS checkout and service are unchanged.

## Hard boundaries

- No retrospective backfill or relabeling.
- No indicator threshold, candidate eligibility, Confirmation, Risk Gate, family activation, or execution policy changes.
- No merge, deployment, service restart, timer change, Paper/Live authority increase, or order placement.
- No performance claim from OHLC shadow observations.
- Do not count the new indicator shadow OOS observations toward the 100-outcome performance gate. A future variant-specific promotion gate must require at least 100 independent OOS outcomes per exact variant, verified costs, validated short economics, both-direction coverage, and independent review.


## 2026-12-15 correctness hardening

- OOS candidate-time assignment remains PENDING; it no longer appends a matched no-trade baseline at entry.
- The zero-R baseline is appended only after the candidate outcome resolves. Its evidence records the same outcome resolution timestamp and hold horizon.
- The indicator baseline constructor and validator require exactly baseline_net_R == 0.0; non-zero values are rejected even when the event digest is recomputed.
- OOS qualification now requires a validated append-only baseline ledger event. A caller-supplied inline 64-character digest is not accepted as provenance.
- Negative tests cover early/forged inline evidence, non-zero indicator baseline, and mismatched outcome horizon.
- These changes remain shadow/research-only. They do not authorize Paper/Live execution, OOS collection activation, service restart, merge, or deployment.
