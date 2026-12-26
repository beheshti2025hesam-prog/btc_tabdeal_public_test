# SDD ledger — plan: docs/superpowers/plans/2026-12-23-sde-blackbox-shared-replay-bridge-v2-plan.md

## Setup
- Execution branch: `research/sde-strategy-research-evolution-v1-20261223` (existing isolated Draft PR #750 branch).
- Base for this continuation: `eee1507b2a2a29b20883702eec8fac95f589955d`.
- Production HES worktree is dirty and has many untracked files; it is not being edited or used as the implementation workspace.
- Verification runs use a fresh temporary clone of the exact PR branch on the HES VPS and are removed after completion.
- No shared interfaces conflict: canonical replay report is the producer; `preview_sde_replay_experiences` is the consumer; the existing Blackbox append API remains unchanged.

## Task 1 — Bind dataset identity to immutable replay reports
- Status: COMPLETE; RED → GREEN verified.
- Test commit: `4f47b149069aa60808d8cacf3448cfe3d61ec28e`; implementation commit: `1e88d34fbee075d467e12d0ff2fa9b7fbe99145c`.
- The report binds venue/market/symbol/timeframe/timeframe_seconds into immutable run material, deterministic run ID and report hash.

## Task 2 — Extend existing bridge to Range
- Status: COMPLETE; Range 15m/1h/4h and Wave02 4h use the same verified bridge and existing explicit idempotent append path.
- Only `sde_wave02_v2` and `blackbox_range_v2` are allowlisted; no parallel Journal or automatic append.

## Task 3 — Persisted-memory audit and documentation
- Status: COMPLETE; research-only persisted-memory audit, provenance/authority validation and documentation completed. No production Blackbox append.

## Rulings
- None.


## Execution update — 2026-12-23

### Task 1 — Dataset identity
- Status: implementation complete; RED → GREEN verified.
- RED confirmed on exact test commit `4f47b149069aa60808d8cacf3448cfe3d61ec28e`: `KeyError: dataset_identity`.
- Implementation commit: `1e88d34fbee075d467e12d0ff2fa9b7fbe99145c`.
- `dataset_identity` now carries venue/market/symbol/timeframe/timeframe_seconds inside immutable run material and therefore the deterministic run ID and report hash.
- Focused verification on final bridge test head: 29 passed (includes the historical replay dataset-identity tests).

### Task 2 — Shared Blackbox bridge for Range
- Status: implementation complete; focused tests green.
- Bridge commits: `f5650811d8f85f48a64ed1947d92fffc34674197`, `6dbb72b5e4a94c0a09e4859b8c6a4c43afaa476d`, `c8c54bee18c6dec9192ff65b2c1981be6458be28`, `7dece1848b242915e0db2d34fe9f363ccdd4beb1`, `82ea4dccde9f5eb4723d49bc5c75b982c3823606`.
- Range adapter accepts 15m/1h/4h with exact timeframe_seconds; Wave02 remains 4h only. Only `sde_wave02_v2` and `blackbox_range_v2` are allowlisted.
- The bridge verifies canonical run ID ↔ dataset identity binding, report hash, event hash chain, adapter, venue/market/symbol/timeframe, split roles/bounds, event-to-split membership, and 2021–2024 event timestamps.
- Every imported row remains `FAMILY_RESEARCH`, with original event type, explicit split role + split ID, source/report/manifest/hypothesis/event hashes and research dataset identity. NO_TRADE/REJECTED/DATA_EXCLUDED map to NO_TRADE.
- Persisted-memory audit now requires adapter, dataset identity, split identity, provenance and all false authority/eligibility fields.
- Test fixture commit: `9034259aecb8bb896ccab8b538776e6df52e92fc`; additional fail-closed tests commit: `c8d68ad9242249c926075d7f963c9e8e418b42c3`; persisted audit escalation test commit: `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`.
- Focused verification on exact HEAD `c2d2bb09b691aead5d201741bd7c0d2ccde4e1c6`: 30 passed in 0.48s.

### Task 3 — Persisted audit and docs
- Status: complete for this isolated research-only bridge implementation; no production append or activation.
- No production Blackbox memory append was performed. Tests used temporary directories only.
- No production services, scheduler, worker, trading authority, Mother, Confirmation or Risk Gate were changed.
- No 2025 data was read; tests use synthetic timestamps and stop at the 2025 boundary.

### Full regression
- Passed on a temporary source snapshot of exact code/test HEAD `c8d68ad9242249c926075d7f963c9e8e418b42c3`: **2,389 passed, 1 skipped, 113 subtests passed** in 49.02s.
- Focused replay + Blackbox suite on the same exact HEAD: **29 passed** in 0.42s.
- A subsequent documentation/progress-only commit records these results; no code/test changed after the verified code/test HEAD.


## Latest continuation and anti-rework status — 2026-12-23

- The exact-head TDD RED run on `4f47b149069aa60808d8cacf3448cfe3d61ec28e` failed only because `dataset_identity` was absent, as expected. The implementation is already present in the current branch; no duplicate implementation was added.
- Focused replay + Blackbox writer tests on exact PR #750 HEAD `53e6fdfb76bfa3078db569a88a2b6a8ef387bb3b`: **30 passed in 0.42s**.
- Fresh-clone full repository regression on that exact HEAD completed successfully: **2,390 passed, 1 skipped, 113 subtests passed** in 54.53s (SentinelX job `job_3797ccf7a3fd`). The temporary clone was removed; the production worktree/services were untouched.
- Independent Wave02 anti-overfitting audit is complete in PR #745: 42/42 integrity checks passed, all six cohorts remain NOT_ACCEPTED, 2025 remains sealed.
- The duplicate historical Gate archive cost prototype was removed from PR #750 after the reuse audit. Cost evidence remains in the canonical PR #746/#747 workstream; no second estimator or collector was created.
- PR #750 remains Draft/Open/Unmerged. No production Blackbox append, scheduler/worker activation, deployment, strategy authority change, Paper/Live activation, orders or 2025 access.


- Current exact-head verification is complete. Subsequent commits on this branch after `53e6fdfb76bfa3078db569a88a2b6a8ef387bb3b` changed documentation only; no implementation or test source changed after the full regression.
- One-off read-only Tabdeal FAPI public-depth probe (2026-12-23 20:47 UTC) confirmed endpoint access without credentials. For 100/500/1,000 USDT quote notionals, observed spread was 0.1691 bps and depth-walk slippage was approximately 0.0845 bps per side. The existing 11 bps/side fee stress remains unverified; this single snapshot is not a historical distribution or verified execution cost and was not persisted as a production evidence record.


## Tabdeal private-account boundary — still blocked

- Only public, unauthenticated, non-mutating Tabdeal depth was probed.
- Signed private FAPI reads (`userTrades`, `income`, account, balance, positions and force orders) remain `BLOCKED_FAIL_CLOSED`. No explicit user authorization for those private endpoints or for deploying/activating the one-shot systemd snapshot service is recorded.
- Do not run `scripts/run_tabdeal_private_readonly_snapshot_v1.py` or `hes-tabdeal-private-readonly-snapshot.service`. The existing code is not deployed or activated by this work.
- Account-specific realized fee/funding evidence therefore remains unavailable until the user supplies a masked export or explicitly authorizes a narrowly scoped private read. No credential was read, copied, printed or used.


## Tabdeal income-history schema boundary

The official [Tabdeal API Postman collection](https://github.com/Tabdeal-Exchange/tabdeal-api-postman/blob/master/Tabdeal-API-Postman.postman_collection.json) documents the FAPI Income History \`incomeType\` values as \`Transfer\`, \`TakerCommission\`, \`MakerCommission\`, \`TradePNL\`, \`AdlPNL\`, \`Liquidation\`, and \`InsuranceFund\`. The existing offline fee parser's allowlist matches this documented set. No funding-fee type is listed there; do not invent or silently accept a \`FundingFee\` value. Funding cashflows remain unverified until a separate official source or user-supplied export establishes them.


## Ledger reconciliation — 2026-12-24

The earlier top-level Task 3 `not started` marker was stale and contradicted the completed implementation record below it. It is corrected here: all three shared SDE→Blackbox bridge tasks are COMPLETE.

Latest evidence refresh on the separate canonical cost-evidence workstream (PR #747):
- 23 focused collector / regime-context / attribution tests passed on exact PR #747 HEAD.
- Atomic scheduled audit snapshot: PASS; 2,578 valid observations / 80,640 (3.1969%); 2,630 scheduled slots (3.2614%).
- Existing report-only attribution Journal now contains 1,170 events, with 1,169 attributed spread samples: BULL 277, BEAR 245, RANGE 647.
- 119 valid Spot observations remain unattributed due to missing prior-closed regime evidence.
- A second batch run appended 0 events and preserved the exact Journal hash (idempotency verified).
- Original collector PID 1958227 remains running; no restart/duplicate.
- These Gate.io Spot spread summaries remain descriptive only and cannot satisfy Tabdeal Perpetual Futures execution-cost evidence.

**Next work after this refresh:** keep the existing 28-day collector running; do not create another collector or estimator. Continue only with non-duplicative, read-only validation and research work until the 2027-01-20 09:34 UTC coverage window closes. Private Tabdeal account evidence remains blocked pending explicit authorization or a masked export.


## Continuation — Wave02 loop evidence preservation and Journal v2 MANY validation — 2026-12-25

- Corrected the Journal v2 MANY test fixture: inserted rows now reseal the terminal RUN_COMPLETED timestamp monotonically, and MANY fixtures represent actual observed PASS evaluations rather than duplicating a proof-backed NOT_EVALUATED absence row.
- Connected the existing Wave02 replay adapter to the already implemented source loop-control trace sinks. The actual compression/range signal functions now receive `control_trace_out`, and their source-emitted `control_flow_trace` is preserved on the matching decision event. No loop indexes/counts are inferred; trace remains opt-in.
- Exact code/test HEAD: `d0dc994586a37e6fdd3c7524cee26bd7eea92a0e`. All four required workflows passed: Full Repository Regression **2,450 passed, 1 skipped, 113 subtests passed**; Universal Indicator Engine V1 **27 focused tests passed** plus the full suite; Dashboard Single Path **136 passed, 19 subtests passed**; Browser Render Smoke passed.
- This is a narrow source-evidence preservation slice, not reconciler readiness. The current frozen Range/Wave02 manifests still lack required branch-controller metadata; Wave02 still needs a globally ordered source-event envelope and actual branch witnesses; Range still needs source direction/branch evidence. Journal v2 Writer integration, real-output end-to-end fixtures, exhaustive hostile branch matrix and independent review remain blocked.
- PR #750 remains Draft/Open/Unmerged. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Continuation — Wave02 regime branch witness instrumentation — 2026-12-25

- The existing causal regime labeler now has an optional, research-only `control_trace_out` sink. At the actual short-circuit decision points it records `BRANCH_DECIDED` evidence for `WARMUP_PASSED`, `BULL_CLASSIFIER_FAILED`, `BEAR_CLASSIFIER_FAILED`, and `RANGE_CLASSIFIER_FAILED`, including the exact controller identity/result, selected flag, decision index, source version, event ID and evidence digest.
- The Wave02 Blackbox adapter passes that sink through the existing labeler call, groups branch witnesses by source decision index, and preserves them alongside the already-wired compression/range loop-boundary evidence. Trace remains opt-in; label outputs and normal replay behavior are unchanged.
- Added adversarial path coverage for BULL, BEAR, RANGE and TRANSITION short-circuit paths, plus adapter pass-through assertions.
- Code/test commits: `43638162a8de1d0947ef8b638ea08fe5a050fad1` and `a9d6ab4e260e7cd1e77bcc63e50b786e7d0c08d3`.
- **Verification pending:** no Actions run was returned for the exact latest code/test head at checkpoint time. Do not treat this slice as CI-green until exact-head tests execute.
- These are still source-local witnesses, not reconciler-ready global events. The occurrence/candle/evaluation envelope, globally monotonic source-event ordinal/time, manifest controller bindings, Range direction witnesses, and Journal v2 Writer integration remain open.


## Continuation — Wave02 candidate direction evidence — 2026-12-25

- The existing candidate_for source function now emits opt-in SIGNAL_DIRECTION_IS_LONG and SIGNAL_DIRECTION_IS_SHORT predicate rows at the actual direction-selection point, before the existing LONG/else geometry branch. The candidate builder also emits a source-local BRANCH_DECIDED witness bound to the selected direction predicate, decision index, source version and evidence digest.
- The existing Wave02 replay adapter passes its already-used control_flow_trace sink into candidate_for; no parallel trace channel was introduced.
- The frozen Wave02 manifest now includes both direction predicate identities and explicit branch-controller mappings for the LONG/SHORT risk branches. The mappings bind PASS/FAIL to selected/not-selected, and the direction predicates are themselves conditioned on the already observed NEXT_OPEN_CONTIGUOUS controller.
- Focused tests were extended for LONG and SHORT selection, exact controller identity/result, evidence digest, and trace-on/trace-off output parity.
- Code/test commits: 41e4aa569edfe4973fe46b971cb17153592f3dd5, 8eb198b6183cc0c273d9739e4703adf0db296e76, cf84304336371294a5551b299ad091dbd2bc8daf, edfc00d914fa30b3276b86adeddd71ae260712d0, 885207d2c9a0c2a3d178291adddcd36786f1912e.
- Verification pending: GitHub returned no workflow runs and no commit status checks for the exact latest code/test head 885207d2c9a0c2a3d178291adddcd36786f1912e. Do not treat this slice as CI-green.
- This remains source-local evidence. The existing pure reconciler is already implemented, but these events still lack its required globally ordered occurrence/candle/evaluation envelope and interleaved source-event ordinals. Manifest controller metadata is partial and source-to-reconciler real-output fixtures remain open. Range source direction/branch evidence remains open. Do not feed these source-local traces directly to the reconciler or Journal.
- PR #750 remains Draft/Open/Unmerged. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Exact-head verification — Wave02 candidate direction evidence — 2026-12-25

Code/test HEAD: da01466039455c723d9cbb003df1dcc5b94ebbac.

The first exact-head CI attempt exposed one test expectation omission: the newly added SIGNAL_DIRECTION_VALID predicate was present in the trace but not included in the expected predicate sequence. The implementation was retained; the assertion was corrected to include the validity predicate and its PASS result, and to verify the SHORT sequence as PASS/FAIL/PASS. The follow-up exact-head run passed all four required workflows:
- Full Repository Regression: 2,451 passed, 1 skipped, 113 subtests passed.
- Universal Indicator Engine V1: 27 focused tests passed; full regression and browser acceptance passed.
- Native OHLCV Dashboard Single Path v1: passed.
- Native OHLCV Browser Render Smoke v1: passed.

This confirms the source-local Wave02 candidate direction predicates/witness and associated tests at this exact code/test head. It does not certify source-to-reconciler readiness: the global occurrence/candle/evaluation envelope and interleaved source-event ordinal/time are still missing; production manifest controller coverage is partial; Range source direction/branch evidence and real-output end-to-end reconciliation remain open. The existing reconciler is reused; no parallel reconciler is to be created. Shared Writer, Scorecard and Semantic Admission remain OFF. PR #750 stays Draft/Open/Unmerged; no merge/deployment/runtime activation/production append/2025 access/Paper/Live/orders/capital changes.


## Exact-head verification — Wave02 + Range source direction branches — 2026-12-25

Verified code/test HEAD: d264606a105399942cd43cd5c9463e25473cb71e.

Implemented in existing source paths, with no change to valid signal selection or trade geometry:
- Wave02 candidate_for emits both LONG_SIGNAL and SHORT_SIGNAL BRANCH_DECIDED witnesses. Each witness is bound to its exact source predicate and records PASS/FAIL plus selected true/false, so the unselected side is explicit rather than inferred. Invalid direction inputs fail closed; control traces require their predicate trace.
- Range engine emits a branch witness for the actual UNAMBIGUOUS_SWEEP_RECLAIM short-circuit, then emits both LONG_SETUP_SELECTED and SHORT_SETUP_SELECTED predicate/witness pairs when the direction selector is reached. The existing Range replay adapter passes through control_flow_trace; early exits preserve absence without fabricating a direction decision.
- Frozen manifests add explicit controller mappings for these Wave02 and Range direction branches. Focused tests cover LONG, SHORT, unselected branches, invalid direction, sink pairing, source evidence digests, and trace-on/trace-off output parity.

Exact-head CI passed all four required workflows:
- Full Repository Regression: 2,451 passed, 1 skipped, 113 subtests passed.
- Universal Indicator Engine V1: 27 focused tests passed; full regression/browser acceptance passed.
- Native OHLCV Dashboard Single Path v1: success.
- Native OHLCV Browser Render Smoke v1: success.

**Remaining blocker — not yet reconciler-ready:** the source traces are still local streams. They do not yet carry the reconciler's globally monotonic interleaved source_event_ordinal/time and full occurrence_key / decision_candle_id / evaluation_ordinal envelope. Manifest branch_controller coverage remains partial across the full Wave02 and Range manifests. Do not feed these local traces directly into the existing pure reconciler or Journal. Next work: complete source-to-envelope normalization using one shared event ordering, finish controller/applicability metadata from actual source conditions, then run real-output fixtures through the existing reconciler and Journal v2 validator. Do not create another reconciler.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Source-to-reconciler readiness audit — 2026-12-25

Audited the current PR #750 tree (documentation HEAD `32fb12fd4bb9750f8edb1cd84c45cdc81192aeef`; latest code/test HEAD `d264606a105399942cd43cd5c9463e25473cb71e`) against the existing `research/sde_replay_gate_reconciler_v1.py` contract.

### Confirmed source facts
- The SDE and Range adapters still keep predicate rows and control-flow rows in separate per-occurrence lists. Their source helpers assign only list-local `evaluation_order`; neither adapter nor source engine emits `source_event_ordinal` or `source_event_time_s`.
- Wave02 loop-boundary evidence is emitted by `trace_loop_boundary` into the control-flow sink, while predicates are emitted by `trace_predicate` into a different sink. Their local list positions cannot establish the true interleaved order.
- Range engine and Range diagnostic trace helpers likewise emit predicate-only local rows. Range engine/diagnostic do not yet emit the reconciler's canonical loop-boundary event envelope.
- The adapters create decision identity at the replay layer (decision candle and evaluation ordinal, plus a candidate occurrence key when replay context exists), but that identity is not yet attached to each source trace row using the reconciler's exact `occurrence_key` field contract.
- The reconciler itself requires strict event-level occurrence/candle/evaluation identity, monotonically increasing global source ordinal/time, stable event IDs and evidence digests, and source/trace identity. It must not be fed the current local arrays directly.
- Manifest controller metadata remains incomplete for conditional entries; the source-grounded controller matrix must be completed from actual predicates and branch witnesses, including ordered multi-controller cascade cases. No missing controller may be guessed from final regime, candidate, or disposition.

### Implementation gate — no shortcut
1. Introduce one opt-in, evaluation-scoped ordering sink shared by every predicate, branch and loop emitter in that evaluation; allocate ordinals at the actual emission point, not by sorting or concatenating finished arrays.
2. Thread that same sink through the existing Wave02 and Range source call graphs, including adapter, labeler, signal, candidate, diagnostic and loop-boundary emitters. Preserve trace-off behavior and trace-on/trace-off return parity.
3. Normalize emitted observations into the reconciler's canonical event types and attach the complete occurrence/candle/evaluation envelope, deterministic event identity, actual source time and original evidence digest. Reject missing/duplicate ordinals, timestamps or identity rather than repairing them.
4. Emit exact loop ID, START/END marker, declared iteration count and actual iteration indexes from source execution. Do not derive loop counts from manifest constants.
5. Complete every conditional manifest controller/applicability mapping from source-level evidence, then test positive and hostile branch/loop cases.
6. Only after these gates pass, send real adapter output through the existing reconciler and Journal v2 validator in memory. Do not build another reconciler or activate any writer.

This audit is a source/contract inspection only: no historical replay, dataset read, runtime execution, Journal append or strategy decision change was performed. No source code was changed in this audit because the current connector session cannot execute the repository test suite locally; shipping an untested event-ordering refactor would create avoidable regression risk. The next code change must be one cohesive shared-ordering implementation with exact-head CI, not a second trace collector or adapter-side inferred ordering.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Shared source-event ordering and envelope — exact-head CI passed — 2026-12-25

Code/test HEAD: `594854b91f2aeaed43509568aae465f913dcae3c`.

Implemented one reusable `research/sde_source_event_order_v1.py` helper and threaded it through the existing Wave02 and Range adapter trace paths:
- Predicate and control-flow sinks now share one evaluation-scoped ordinal allocator. Ordinals are assigned by the list-compatible sink at the actual source `append` point, not inferred from timestamps or from concatenating local arrays.
- Wave02 regime-label traces use isolated per-decision counters; the adapter resumes that same decision's counter for signal, candidate and adapter checks. Range engine, diagnostic and adapter checks share one counter for each occurrence.
- Each emitted trace row carries its actual `source_event_ordinal` and `source_event_time_s`. The adapter normalizer merges the two streams by the assigned ordinal and emits canonical `PREDICATE_EVALUATED`, `BRANCH_DECIDED` and `LOOP_BOUNDARY` source events with `occurrence_key`, `decision_candle_id`, `evaluation_ordinal`, source identity/version, trace contract, evidence digest and deterministic event ID.
- Loop boundaries preserve the source loop ID, START/END marker, declared iteration count and actual iteration indexes. Missing timestamps, preassigned ordinals, duplicate/non-increasing ordinals, non-monotonic event times, missing provenance and incomplete occurrence identity fail closed. No synthetic applicability event is created.
- Trace-off behavior and strategy decision/output parity remain covered by the existing adapter tests; new helper tests cover interleaving, per-occurrence isolation, invalid ordering/time and loop envelope preservation.

Exact-head CI passed all four workflows:
- Full Repository Regression: **2,456 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: **27 focused tests passed**, full regression/browser acceptance successful.
- Native OHLCV Dashboard Single Path v1: success.
- Native OHLCV Browser Render Smoke v1: success.

**Remaining gate — still not reconciler-ready:** this milestone supplies globally ordered source observations and the complete event envelope, but full manifest branch-controller/applicability coverage is still incomplete. Some conditional source branches still lack explicit source-emitted branch witnesses; do not infer them from predicate rows or final outcomes. Therefore the normalized source events are not yet passed into the existing Reconciler, and no Journal v2 end-to-end certification is claimed. Next: complete controller/applicability witnesses from actual source control-flow, validate all frozen manifests, then run real adapter output through the existing `research/sde_replay_gate_reconciler_v1.py` and Journal v2 validator in memory. Do not build a parallel reconciler.

No replay or historical dataset access was performed for this change. No production Journal append, writer activation, runtime/worker activation, or strategy decision/geometry change occurred. PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge/deploy, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Source branch/applicability coverage audit — 2026-12-25

See `docs/research/SDE_SOURCE_BRANCH_APPLICABILITY_COVERAGE_AUDIT_2026-12-25.md` for the source-grounded blocker matrix and implementation sequence.

The current manifests cannot yet pass the existing Reconciler's manifest validator: several conditional entries lack `branch_controller` metadata. Wave02's declared cascade branches `BULL_AND_BEAR_FAILED` and `BULL_BEAR_RANGE_FAILED` do not yet have exact matching source-emitted multi-controller witnesses. Range diagnostic's `NOT_EVALUATED` trace rows cannot be treated as executed predicates; the source must emit explicit applicability evidence, and the canonical normalizer must support `APPLICABILITY_DECIDED` rather than misclassifying it as a predicate.

The next implementation is limited to source-grounded controller/applicability instrumentation, canonical normalization, manifest validation, adversarial tests, and real adapter-output → existing Reconciler → Journal v2 validator in-memory certification. No new reconciler or writer. Shared Writer, Scorecard and Semantic Admission stay OFF until the end-to-end gates pass.
