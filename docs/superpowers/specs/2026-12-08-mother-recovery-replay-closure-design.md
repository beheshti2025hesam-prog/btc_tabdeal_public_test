# Mother Recovery Closure and Full Decision Replay — Design

**Date:** 2026-12-08  
**Status:** implementation design for PR #605 continuation; no production authorization  
**Parent:** PR #605 head `5da1023469c891b7eb37e7d930b3af65d9a4caa6`

## Intent

Close the existing P0 gap without creating another artifact store, journal, recovery verifier, or specialist framework. Make a Mother decision replayable from immutable, self-contained evidence and the exact code/policy revisions that produced it.

## What already exists (reuse; do not rebuild)

- `forward/source_artifact_store_v1.py`: content-addressed, typed, immutable byte store with safe descriptor-relative filesystem access.
- `forward/mother_raw_source_capture_v1.py`: captures Gate.io 15m/1h/4h, 1m precision, News, segmented JSONL packages, prior Evaluation journal input, and the recovery evidence JSON.
- `core/paper/strategy_v2_execution_gate.py::verify_gateio_1m_recovery_evidence`: already revalidates the 24h recovery bundle's sample ledger, 1m candle ledger, collector log, soak wrapper, candidate collector manifest, release manifest provenance, and release-bound reader/collector/soak code hashes. This is not to be rewritten.
- `scripts/ops/build_gateio_1m_recovery_evidence_v1.py`: defines the canonical recovery artifact paths and copies the five artifacts into a read-only recovery directory.
- `core/orchestration/mother_decision_replay_v1.py`: validates the immutable Journal event and Mother authority rules; raw-source verifier currently reruns Evaluation only.
- Existing runtime specialists and the shared family evaluation path are the execution targets. No parallel evaluator implementations.

## Gap clarified

The recovery verifier already validates all five local recovery components and their release-bound relationships. The missing property is **portable immutable dependency closure**: PR #605 currently stores the recovery JSON bytes, but does not bind every referenced component and release/code dependency as separate content-addressed refs in the Mother event. Consequently, a replay still depends on a separately mounted recovery directory and release tree. This must be corrected without duplicating the existing validator.

The second gap is behavioral: full replay currently re-runs Evaluation, while Market Structure, Signal/Proposal, Confirmation, Risk, Decision, and Range/Trend family results are only validated as stored stage evidence. Those existing production evaluators must be rerun from restored inputs.

## Goals

1. Capture exact bytes for the five recovery artifacts already named by the evidence payload:
   - sample ledger (`soak.jsonl`)
   - candidate 1m candle ledger (`candles_1m.jsonl`)
   - collector log (`collector_1m.log`)
   - soak wrapper (`soak_wrapper.py`)
   - candidate collector manifest (`candidate_collector_manifest.json`)
2. Capture exact release-bound dependencies already checked by the existing verifier:
   - `HES_RELEASE_MANIFEST_v1.json` and `.sha256` sidecar
   - `scripts/soak_gateio_feed_24h_v2.py`
   - `forward/global_market_data_reader_v1.py`
   - `scripts/run_global_market_data_gateio_service.py`
   - `forward/global_market_data_gateio_v1.py`
3. Bind all component refs, hashes, byte lengths, evidence run ID, candidate head, and manifest digest into the raw-source evidence envelope and therefore into the existing Journal evidence/event hashes.
4. During replay, resolve every component from the artifact store into an isolated temporary recovery root; validate the reconstructed bundle with the existing `verify_gateio_1m_recovery_evidence` logic. Do not copy from the live VPS tree during replay.
5. Rerun existing Mother evaluators in their original dependency order, using one restored shared snapshot, the original observation time, exact News snapshot, prior Journal state, policy/config inputs, and exact evaluator code versions.
6. Compare stable stage projections: agent name/version, state, decision/proposal/candidate outputs, reason codes, evidence refs, input snapshot hashes, policy/config hashes, and output hashes.
7. Preserve fail-closed behavior, idempotent Journal semantics, and disabled execution.

## Non-goals

- No new artifact store, journal format, Mother orchestration framework, or duplicate specialist implementations.
- No changes to trading thresholds, strategy logic, ranking, or outcome labels.
- No interpretation of opaque exchange sequence values.
- No merge, deployment, VPS mutation, Paper/Live authority increase, or orders.
- No synthetic assertion that a stored report proves a recomputed result.

## Approaches considered

1. **Rebuild the recovery verifier and replay engine.** Rejected: duplicates validated logic and creates drift.
2. **Store only the recovery JSON and rely on live VPS paths.** Rejected: not portable, not independently recoverable.
3. **Extend PR #605's existing artifact capture and replay path.** Selected: minimal change, reuse existing store, recovery validator, Journal, and specialists; bind all dependencies as refs and replay in an isolated restored root.

## Acceptance criteria

- Every recovery artifact and release dependency has a content-addressed reference, exact byte length and SHA-256 in the same Mother event.
- A replay with only the artifact store and Journal event (no original VPS recovery/release directories) can restore and revalidate the recovery bundle.
- Missing, altered, swapped, wrong-scope, or wrong-version components return UNVERIFIABLE and never authorize execution.
- A valid recovery bundle returns the same 24h gate result using the original event clock and exact candidate/release identity.
- Existing Mother specialists and Range/Trend evaluators are called, not mocked or reimplemented; each output is compared with the Journal stage evidence.
- All stages consume the same restored snapshot identity.
- Replaying the same event twice is deterministic and does not append duplicate Journal rows.
- No orders, no execution authority, no production writes.

## Implementation decisions

- Continue on the existing PR #605 branch; do not create a parallel PR or re-open completed PR #604 work.
- Add tests before implementation and verify the expected RED failure.
- Keep changes confined to the existing raw-source capture/replay modules and focused tests, plus this checkpoint/design documentation.
- Run exact-head CI after each logical slice. A documentation-only commit does not inherit prior CI evidence.
