# Implementation Plan — Mother Recovery Closure and Full Decision Replay

**Branch:** `feat/mother-raw-source-journal-replay-v1-20261208`  
**Base:** `5da1023469c891b7eb37e7d930b3af65d9a4caa6`  
**Parent PR:** #605 (keep Draft/unmerged)

## Task 1 — Characterize the existing recovery validator (no production edits)

- Read `verify_gateio_1m_recovery_evidence`, `build_gateio_1m_recovery_evidence_v1.py`, artifact store, and current raw-source tests.
- Preserve the existing five-artifact contract and release-file paths exactly.
- Add a regression test showing current Mother raw-source evidence lacks portable refs for each recovery component and release dependency.
- Verify RED: fail because refs are absent, not because of fixture/import errors.

## Task 2 — Capture immutable recovery dependency closure

- Extend the existing source-capture module; use `store_source_artifact` for exact original bytes.
- Validate each path is confined to the expected recovery directory or exact candidate release root; reject symlinks, missing files, non-regular files, and unexpected paths.
- Verify each recovery component against the SHA-256 already declared by the recovery evidence payload before storing it.
- Store the release manifest and sidecar, and each code file whose hash is checked by the existing recovery verifier.
- Bind a deterministic manifest of refs, kinds, byte lengths, digests, run ID, candidate head, and release-manifest digest into the Mother raw-source envelope.
- Do not widen artifact-store kinds unless a test demonstrates that current `recovery_evidence` kind cannot represent these bytes safely.

## Task 3 — Replay recovery from artifact store only

- Add a test that removes/hides the original recovery directory and release tree after capture.
- Restore all referenced bytes into a temporary isolated root with safe path handling.
- Reconstruct the existing recovery layout and run the existing `verify_gateio_1m_recovery_evidence` against it at the original event time.
- Compare status, run ID, evidence digest, candidate head, duration/sample/candle counts, and all artifact digests.
- Add tamper, missing component, path traversal, wrong candidate head, wrong release manifest, and wrong event-clock tests.
- Ensure all failures return UNVERIFIABLE and keep execution disabled.

## Task 4 — Define deterministic stage replay seam

- Inspect the existing runtime orchestration entry point and specialist constructors; do not invent a second orchestrator.
- Add a replay-only entry point or narrowly scoped helper that accepts restored market/news/prior-journal inputs, original observation time, and exact runtime policy/config.
- Call the existing Data Quality, Market Structure, Signal, Confirmation, Risk, Decision, Evaluation, and Range/Trend family evaluators in the same order and with the same shared snapshot contract used by production.
- No network, exchange, order, or external LLM calls during replay.
- Add a no-mock test asserting actual evaluator calls and same-snapshot hashes.

## Task 5 — Compare stage-by-stage outputs

- Compare exact stable projections: agent/version/state, candidate/proposal/consensus, reason codes, evidence refs, input hashes, policy/config hashes, output hashes.
- Keep timestamps and volatile telemetry in a separate explicitly normalized projection; never silently drop decision-relevant fields.
- Fail closed on missing stage, duplicate stage, unknown version, incomplete policy, changed shared snapshot, or output mismatch.
- Preserve valid NO_TRADE outcomes as first-class successful decisions.

## Task 6 — Integrated acceptance and checkpoint

- Run focused new tests first, then all existing raw-source, Journal, Mother, recovery-gate, Range/Trend and regression suites.
- Run the full repository suite and exact-head GitHub Actions checks.
- Verify dashboard-native and browser-render checks on the exact final commit.
- Confirm repeated replay is deterministic and Journal append remains idempotent.
- Update this Master Checkpoint with exact commit SHA, CI run IDs/results, files changed, and explicit remaining gaps.
- Keep PR #605 Draft and unmerged; do not merge PR #604/#605, deploy, mutate VPS, or enable execution.

## Stop conditions

Stop and report a blocker rather than guessing if the exact recovery paths, runtime policy inputs, or evaluator entry points cannot be resolved from repository code. Never replace unavailable evidence with fabricated fixtures and never claim full replay based on stored-stage comparison alone.
