# HES Replay Source-to-Contract Mapping v1
**Recorded:** 2026-12-22  
**Target:** Draft PR #739 — shared historical hypothesis replay  
**Source head inspected:** `eb655b7ab3477c412905c2e5c6a78f984f27a1d2`  
**Status:** SOURCE INVENTORY COMPLETE FOR THE INSPECTED REPLAY PATHS; CONTRACT GAPS EXPLICITLY UNRESOLVED  
**Authority:** Read-only research mapping. This document does not authorize adapter, strategy, policy, threshold, artifact, Paper, Live, or execution changes.

## 1. Scope and evidence rule

This mapping traces the current implementation, not intended future behavior. A source branch is called a gate only where the code actually branches or rejects. Diagnostic sidecar checks are recorded separately and are not promoted into an executed gate manifest. No missing evidence is inferred.

Inspected implementation:
- `research/historical_hypothesis_replay_v1.py` — shared dataset, hypothesis, split, run, event-chain and persistence controls.
- `research/blackbox_range_replay_adapter_v1.py` — Range adapter and replay event emission.
- `forward/range_strategy_engine_v2.py` — canonical Range v2 evaluation.
- `forward/range_strategy_diagnostics_v1.py` — independent multi-failure diagnostic sidecar.
- `research/sde_blackbox_replay_adapter_v1.py` — SDE adapter and replay event emission.
- `research/sde_wave02_evaluator_v2.py` — frozen SDE signal, candidate and outcome functions.
- `research/sde_causal_regime_labeler_v2.py` — causal 55-bar 4h regime labeler.
- `docs/research/HISTORICAL_HYPOTHESIS_REPLAY_SIMULATION_PROTOCOL_V1_2026-12-21.md` — accepted research/replay boundaries.

## 2. Shared runner: source-to-contract map

| Contract concern | Actual source behavior | Current evidence / emitted representation | Mapping result |
|---|---|---|---|
| Hypothesis freeze | Frozen hypothesis is schema-checked, adapter allowlisted, definition/source hashes content-addressed. | Frozen hypothesis payload and hash in run manifest. | MAPPED |
| Dataset authorization | Manifest access class must be allowlisted; manifest row count is checked against supplied rows. | Dataset manifest/hash and access classification. | MAPPED; exact field coverage remains schema-dependent |
| Dataset order | Supplied rows must be strictly chronological. | Run-level exception on non-increasing timestamps. | MAPPED |
| Split order/purge | Splits must be chronological, unique, valid, and separated using prior split purge seconds. | Split IDs, roles, start/end and purge. | MAPPED |
| Adapter selection | Only the explicit adapter allowlist and supplied adapter callback are accepted. | Adapter ID/version in frozen hypothesis/run provenance. | MAPPED |
| Event vocabulary | Runner accepts the legacy coarse vocabulary: WINDOW_EVALUATED, NO_TRADE, REJECTED, CANDIDATE, ENTRY, RESOLVED, CENSORED, DATA_EXCLUDED. | One event row per emitted event; no per-gate rows. | MAPPED; insufficient for Journal v1 gate-complete contract |
| Event time/reason | Event time must be integer seconds; NO_TRADE/REJECTED/DATA_EXCLUDED require a non-empty reason code. | `event_time`, `reason_code`. | MAPPED; unit differs from Journal v1 UTC milliseconds |
| Authority | Research-only authority flags are defaulted and any attempted escalation is rejected. | Authority fields on each event. | MAPPED |
| Integrity | Runner assigns sequence/event IDs and previous-event hash; verifies sequence, previous hash and canonical event hash. | Hash-chained event ledger and final hash. | MAPPED; integrity envelope differs from Journal v1 proposal |
| Candidate reconciliation | Current vocabulary does not require one final disposition or terminal lifecycle state per candidate. | Event sequence only. | GAP |
| Gate manifest | Runner does not freeze an ordered per-run gate manifest and does not require one row per gate/candidate. | No `GATE_EVALUATED` records. | GAP |
| Decision finalization | No explicit `DECISION_FINALIZED` record exists. | Inferred only from coarse terminal event/reason. | GAP |
| Run completion | Existing run/report summary is not the Journal v1 `RUN_COMPLETED` contract with per-record/per-terminal reconciliation. | Existing report/ledger metadata. | PARTIAL |

## 3. Blackbox Range path: exact observed sequence

### 3.1 Input and causal window admission

| Order | Source | Actual check / branch | Current output |
|---:|---|---|---|
| 1 | adapter `_bars` | Timeframe must be 15m/1h/4h; integer timestamp; closed candle; source exactly `gateio_public_spot`; symbol `BTC_USDT`; declared timeframe match; exact cadence/no gap. OHLCV values are converted to float. | Adapter construction raises stable `RANGE_REPLAY_*` errors. |
| 2 | adapter callback | Adapter ID must be `blackbox_range_v2`; definition mapping valid; stride integer 1..4; family either absent or `range_mean_reversion`. | Exception on invalid hypothesis/definition. |
| 3 | adapter loop | Decision time is 15m candle open + 900s; observations at/after split end are skipped. | No event is emitted for these skipped timestamps. |
| 4 | adapter loop | Causal warmup: at least 220 15m, 1h and 4h bars available by the decision close. | `NO_TRADE / INSUFFICIENT_CAUSAL_WARMUP`. |
| 5 | adapter window builder | Uses trailing 240-bar windows (up to current closed 15m bar; HTF rows closed by decision time); computes per-timeframe window hashes. | Hashes on emitted rows when available. |
| 6 | engine `_valid_series` | Each series has minimum length; typed closed bars; normalized unique bars; exact timeframe cadence; last bar is closed at observation time; volume and quote-volume fields exist. | Engine `NO_CANDIDATE` first reason; adapter currently exposes it as `NO_TRADE`. |
| 7 | engine observation binding | Current 15m bar close instant must equal observation instant. | `OBSERVATION_NOT_BOUND_TO_LAST_15M_CLOSE`. |
| 8 | engine feature readiness | ATR, ADX, CHOP, ER, RSI/current+previous, MFI/current+previous, HTF ADX and HTF EMA50 slope must all be available; ATR positive. | `CORE_RANGE_FEATURE_UNAVAILABLE`. |

### 3.2 Canonical Range engine gates (first-failure order)

The engine returns on the first failed condition. These are the actual ordered policy branches, not the later diagnostic sidecar's independent-failure order.

| Ordinal | Gate ID proposed for mapping only | Source predicate | Failure reason |
|---:|---|---|---|
| 1 | RANGE_WIDTH | width/ATR within inclusive [3.0, 14.0] | `RANGE_WIDTH_OUT_OF_BOUNDS` |
| 2 | RANGE_PERSISTENCE | in-range close persistence >= 0.80 | `RANGE_PERSISTENCE_TOO_LOW` |
| 3 | TWO_SIDED_BOUNDARY_TOUCHES | at least 2 lower and 2 upper touches | `INSUFFICIENT_TWO_SIDED_BOUNDARY_INTERACTION` |
| 4 | BOUNDARY_TOUCH_SEPARATION | lower and upper touch spans each >= 12 bars | `BOUNDARY_TOUCHES_NOT_PERSISTENT` |
| 5 | RANGE_CLASSIFIER | CHOP(14) >= 58 and ER(20) <= 0.25 | `RANGE_CLASSIFIER_NOT_CONFIRMED` |
| 6 | TREND_STRENGTH | ADX 15m < 23; ADX 1h/4h < 28 | `TREND_STRENGTH_TOO_HIGH` |
| 7 | HTF_DIRECTIONAL_PRESSURE | absolute EMA50 slope/ATR 1h and 4h <= 0.60 | `HTF_DIRECTIONAL_PRESSURE` |
| 8 | SWEEP_RECLAIM_REVERSAL | exactly one direction; sweep/reclaim, wick/body and RSI/MFI confirmation predicates | `NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL` |
| 9 | DIRECTIONAL_GEOMETRY | LONG: stop < entry < target; SHORT: target < entry < stop; all prices positive | `INVALID_LONG_RANGE_GEOMETRY` / `INVALID_SHORT_RANGE_GEOMETRY` |
| 10 | COST_ADJUSTED_GEOMETRY | net reward positive and net RR >= 1.20 under supplied cost model | `COST_ADJUSTED_NET_RR_BELOW_RESEARCH_FLOOR` |
 
Other engine preconditions/rejections before this ordered policy list: source/symbol/timeframe scope, timezone-aware observation, cost model validity, per-timeframe series validity, observation-to-close binding and feature availability. They are source admission/readiness checks, not additional Range signal predicates.

### 3.3 Diagnostic sidecar (non-authoritative)

`diagnose_range_candidate` independently recomputes feature/window consistency and reports multi-failure checks: range width, persistence, two-sided interaction, lower/upper touch separation, boundary persistence, classifier, trend strength, HTF directional pressure, sweep/reclaim, direction-specific geometry, and cost-adjusted geometry. It reports COMPLETE/INCONSISTENT and engine-first-failure parity. It explicitly does not alter candidate state or engine decisions.

The replay adapter treats a non-COMPLETE diagnostic as `DATA_EXCLUDED`; otherwise the diagnostic's computed regime is RANGE only when classifier, trend-strength and HTF directional-pressure checks pass, else NO_TRADE. Diagnostic check names are evidence fields, not an authorized replacement gate manifest.

### 3.4 Adapter post-engine gates and lifecycle

| Order | Actual source branch | Current event / evidence |
|---:|---|---|
| 1 | Diagnostic must be COMPLETE | `DATA_EXCLUDED` with first diagnostic reason; window hashes and stride |
| 2 | Frozen motif predicate must match regime/feature/operator/bucket | `NO_TRADE / DISCOVERED_MOTIF_NOT_SATISFIED` |
| 3 | Engine candidate state must equal RESEARCH_CANDIDATE | `NO_TRADE` with engine reason or `ENGINE_NO_CANDIDATE` |
| 4 | Direction must be LONG; Spot SHORT economics are not authorized | `REJECTED / SPOT_SHORT_ECONOMICS_NOT_AUTHORIZED` |
| 5 | Next 15m open exists, is contiguous, and lies inside split | `REJECTED / NEXT_OPEN_NOT_CONTIGUOUS_OR_OUTSIDE_SPLIT` |
| 6 | Adapter overlap lock: current index must not be below `busy_until` | `REJECTED / OVERLAP_EXCLUDED` |
| 7 | Next-open LONG geometry: entry > stop and target > entry | `REJECTED / NEXT_OPEN_INVALIDATES_LONG_GEOMETRY` |
| 8 | Outcome resolution | stop-first, then target, then TIME at max 96 bars; otherwise CENSORED for insufficient future bars |
| 9 | Event emission | CANDIDATE, ENTRY, then RESOLVED or CENSORED; outcome hash and assumed cost sensitivity |

Range `candidate_event_id` is currently derived from `hypothesis_id + observed_at + input_window_sha256`. It is hypothesis/window dependent and is not a structural opportunity ID. The adapter emits no typed structural anchors and no stable independent source event key for pre-candidate outcomes.

## 4. SDE Wave02 path: exact observed sequence

### 4.1 Context admission and regime

| Order | Source | Actual check / branch | Current output |
|---:|---|---|---|
| 1 | adapter factory | Context non-empty and <= 8,766 rows. | `SDE_REPLAY_CONTEXT_*` exception |
| 2 | adapter factory | Every row timestamp in [2021-01-01, 2025-01-01); closed; exact 4h cadence/order. | Out-of-scope/closed/gap exception |
| 3 | adapter factory | Cost scenarios are finite, non-negative numeric values. | Cost-scenario exception |
| 4 | regime labeler | 55-bar trailing closed 4h window; OHLC geometry, positive prices, sorted unique timestamps and exact 4h cadence. | Label `INSUFFICIENT_DATA` or raises on invalid input |
| 5 | adapter callback | Hypothesis ID exists in frozen SDE registry; adapter ID is `sde_wave02_v2`; selected split rows are within context, before 2025 boundary and byte/value-equal to context rows. | Exception on mismatch or 2025 row |
| 6 | adapter loop | Signal close must be strictly before split exclusive end. | Timestamp skipped without event when outside split |
| 7 | regime gate | `INSUFFICIENT_DATA` label blocks signal evaluation. | `NO_TRADE / REGIME_WARMUP_INSUFFICIENT_55_BARS` |
| 8 | hypothesis regime gate | Range hypothesis requires RANGE; other hypotheses require their preregistered regime. | `NO_TRADE / REGIME_NOT_MATCHED:<label>` |
| 9 | signal warmup | Range signal requires t>=58 and ATR; compression requires t>=63 and ATR. | `NO_TRADE / SIGNAL_WARMUP_OR_ATR_UNAVAILABLE` |
 
### 4.2 Signal-specific gates

**SDE Range Volume Profile (4h):**
1. 55-bar value-area window must be available and valid (positive low/high, positive total quote volume).
2. 20-bin quote-volume profile and 70% value area are constructed; POC/VAL/VAH derived deterministically.
3. A recent close must cross outside a boundary in t-3..t-1; prior close remains outside; current close re-enters and remains within value area.
4. Directional setup must satisfy the exact frozen LONG or SHORT re-entry condition; otherwise `NO_VALUE_AREA_REENTRY`.
5. Signal stop/target is passed to candidate construction.

**SDE compression/breakout (4h):**
1. Eight-bar compression range is compared against trailing reference eight-bar ranges; current range must be at/below the 20th percentile.
2. Current quote volume must be >= 1.5 times the median quote volume of the preceding 20 bars.
3. BULL requires close above compression high (LONG); BEAR requires close below compression low (SHORT).
4. Otherwise reasons include `COMPRESSION_NOT_LOW`, `QUOTE_VOLUME_NOT_CONFIRMED`, `NO_BREAKOUT`, or `NO_BREAKDOWN`.

### 4.3 Candidate, overlap, entry and outcome

| Order | Actual source branch | Current event / evidence |
|---:|---|---|
| 1 | `candidate_for`: next entry index must be inside split and timestamp contiguous | `REJECTED / NEXT_OPEN_OUTSIDE_SPLIT` or `NEXT_OPEN_NOT_CONTIGUOUS` |
| 2 | `candidate_for`: next-open entry must not gap through stop/target; positive risk and valid target geometry | `REJECTED / ENTRY_GAP_THROUGH_STOP` or `ENTRY_GAP_THROUGH_TARGET` |
| 3 | Adapter overlap lock: t must be >= busy_until | `REJECTED / OVERLAP_EXCLUDED` |
| 4 | Adapter rechecks risk distance > 0 | `REJECTED / NEXT_OPEN_INVALIDATES_RISK_GEOMETRY` |
| 5 | Entry is next 4h open; future window is capped by split end and frozen hypothesis horizon | CANDIDATE then ENTRY |
| 6 | Outcome scan is stop-first then target; if no barrier hit and full horizon exists, TIME exit at final close | RESOLVED with exit reason/time/price and outcome hash |
| 7 | If full horizon is unavailable before split/data end | CENSORED / `SPLIT_OR_DATA_END_BEFORE_RESOLUTION`; cause is currently conflated |

SDE `candidate_event_id` is produced by `candidate_for` from hypothesis ID, entry timestamp and direction. This is an adapter occurrence key, not a structural opportunity identity. SDE event payload includes decision-window and outcome-window hashes but no common typed structural-anchor payload.

## 5. Source-to-contract coverage and explicit gaps

| Journal v1 requirement | Current source evidence | Status |
|---|---|---|
| RUN_STARTED with immutable dataset/split/code/policy manifests | Shared runner manifest/run construction | PARTIAL — map exact emitted field names before validator enforcement |
| CANDIDATE_OBSERVED | Candidate event only after adapter eligibility gates | GAP — pre-candidate rejections have no candidate identity/observation record |
| One GATE_EVALUATED row for every manifest gate per candidate | No gate manifest or gate rows in either adapter | GAP |
| DECISION_FINALIZED with one disposition | Coarse NO_TRADE/REJECTED/CANDIDATE events | GAP |
| ENTRY_SCHEDULED distinct from ENTRY_RECORDED | Only ENTRY event | GAP |
| Cooldown transition records | Only adapter-local `busy_until` and OVERLAP_EXCLUDED reason; no transition evidence | GAP |
| EXIT_RESOLVED | RESOLVED event (Range/SDE) | PARTIAL — rename/mapping and full lifecycle reconciliation needed |
| Censor reason split vs physical data exhaustion | Range insufficient future bars; SDE combined SPLIT_OR_DATA_END reason | GAP |
| market_structure_id and structural_opportunity_id | No typed anchor schema in adapter events | GAP / UNRESOLVED |
| candidate_event_id source key/ordinal | Existing IDs are hypothesis-dependent | PARTIAL — preserve as legacy provenance; do not reinterpret |
| Gate evidence references | Window hashes and some feature snapshots; no complete per-gate evidence refs | PARTIAL |
| Decimal canonicalization | Inputs are converted to binary float in Range `_bars` and SDE evaluator | GAP — exact raw source representation not retained in these adapter objects |
| Time unit normalization | Replay events use integer epoch seconds; Journal v1 proposes UTC milliseconds | GAP — conversion contract must be explicit and lossless |
| Split boundary semantics | Split object uses exclusive end; adapter skips decisions at/after end; exact historical artifact conventions still need per-manifest verification | PARTIAL |
| Cross-adapter comparable structure taxonomy | No shared typed taxonomy/anchor extraction | UNRESOLVED |
| Lifecycle state cardinality and malformed-identity handling | Not emitted by current adapters | GAP |

## 6. Frozen non-changes and validator boundary

The mapping is observational. A future validator may validate only fields and invariants that are frozen in the Journal schema and this mapping. For unresolved source semantics it must return an explicit UNRESOLVED/NOT_CERTIFIABLE result, never infer values or silently pass.

The following remain out of scope and unchanged:
- Range/SDE signal logic, thresholds, classifiers, regime labels, stop/target rules, costs, outcome rules and cooldown behavior.
- Adapter outputs and historical artifacts.
- 2025 data: sealed, unread and unauthorized.
- Mother, Confirmation, Risk Gate, Paper/Live, execution, deployment and production runtime.
- Any merge or release decision.

## 7. Required resolution before validator is normative

1. Freeze exact per-run gate IDs/order/version from the adapter source above; keep diagnostic-only checks separately typed.
2. Decide stable occurrence identity for pre-candidate observations and prove ordering invariance; retain existing candidate IDs as legacy provenance.
3. Freeze typed causal anchor sets separately for Range and each SDE structure family; no anchor inference.
4. Define cross-adapter structure equivalence explicitly.
5. Freeze decimal lexical canonicalization and missing/null semantics; preserve raw exact input strings where available.
6. Freeze lossless timestamp conversion and event/decision/entry/exit instant conventions, including source precision and timeframe boundaries.
7. Verify split interval convention against each authorized artifact manifest.
8. Map every legacy event/reason to disposition and terminal lifecycle without inventing outcomes.
9. Define per-gate evidence minimums and explicit unavailable states.
10. Define identity-status cardinality and malformed-candidate behavior.

**Conclusion:** Source inspection is complete for the current shared runner, Range adapter/engine/diagnostic path, and SDE adapter/evaluator/regime path at the stated SHA. The mapping records actual behavior and gaps; it is not evidence that the Journal v1 contract is fully implementable without resolving the ten items above.


## 8. Contract resolution ledger — follow-up pass (2026-12-22)

This ledger separates what source inspection can safely freeze from decisions that require additional source evidence or a new journal-only schema contract. "Resolved" means a journal representation can be specified without changing the current strategy behavior; it does not mean the existing adapters already emit that representation.

| # | Previously open item | Current disposition | Safe contract / remaining evidence |
|---:|---|---|---|
| 1 | Per-run gate IDs/order | PARTIALLY RESOLVED | Range engine first-failure order and adapter post-engine order are mapped in §3. SDE regime/signal/candidate/overlap/outcome branches are mapped in §4. These are source inventories, not yet a frozen executable manifest: preconditions, diagnostic-only checks, and policy gates must remain distinct. No manifest is emitted by either adapter. |
| 2 | Pre-candidate occurrence identity | DESIGN RESOLVED; SOURCE IMPLEMENTATION GAP | Use a run-scoped occurrence key derived from `run_id + adapter_id/version + decision candle identity + evaluation ordinal`. Range decision candle identity is the 15m source candle; SDE decision candle identity is the 4h source candle. The source row order is strictly chronological and unique in the shared runner, so the ordinal can be the zero-based index in the selected split rows. This key is an occurrence ID only; it is not a structural opportunity ID. Adapters currently omit candidate_event_id on most NO_TRADE/REJECTED/DATA_EXCLUDED events, so journal emission still needs a research-only adapter wrapper or event normalization layer. |
| 3 | Structural anchor sets per family | UNRESOLVED | Neither adapter emits typed, role-labelled structural anchors sufficient to construct `market_structure_id`. Feature snapshots/window hashes are not substitutes for typed anchors. Keep identity status UNRESOLVED; do not mint partial IDs. |
| 4 | Cross-adapter structure equivalence | UNRESOLVED | No canonical structure taxonomy or anchor equivalence rule exists across Range and SDE. Identical timestamps/symbols are not evidence of the same market structure. |
| 5 | Decimal canonicalization/raw source preservation | UNRESOLVED | Range adapter converts OHLCV to binary float; SDE evaluator also consumes float values. No lossless original numeric lexeme is retained in these paths. Validator may validate decimal strings when a schema field explicitly declares one, but must not stringify floats or invent raw precision. |
| 6 | Timestamp normalization | PARTIALLY RESOLVED | Source adapters use integer epoch seconds. Multiplication by 1,000 is lossless for these integer-second values; preserve original seconds and source-unit metadata beside UTC epoch milliseconds. This does not settle source precision beyond seconds or split boundary interpretation. |
| 7 | Split interval convention | PARTIALLY RESOLVED | Shared runner and SDE adapter use an exclusive split end for their internal comparisons; Range compares its decision-close instant against the split end. Existing artifact manifests and Range open-time/close-time boundary compatibility still require fixture-level verification. Do not generalize half-open semantics to every historical artifact yet. |
| 8 | Legacy event to Journal disposition/lifecycle | UNRESOLVED | Legacy `NO_TRADE`, `REJECTED`, `CANDIDATE`, `ENTRY`, `RESOLVED`, `CENSORED`, and `DATA_EXCLUDED` do not carry enough information in all branches to infer the complete decision/lifecycle state. The wrapper must emit explicit decision and terminal records; never map from reason text alone. |
| 9 | Per-gate evidence minimums | PARTIALLY RESOLVED | Every gate row must carry stable reason-code and evidence-reference arrays; `NOT_EVALUATED` requires a non-empty `not_evaluated_reason`; `NOT_APPLICABLE` requires a stable reason code. Source-level evidence sufficiency is still gate-specific and not certifiable from the current adapter events alone. |
| 10 | Identity cardinality/malformed identity | PARTIALLY RESOLVED | The independent validator now requires one unresolved-identity record for an observed candidate marked UNRESOLVED, rejects partial structural IDs, and enforces one decision and one terminal lifecycle record. Resolved-ID canonical payload equality, digest recomputation and collision checks remain pending until anchor payload schemas are frozen. |

### 8.1 Occurrence-key contract (journal-only; not strategy identity)

For each source evaluation row, define:

`source_occurrence_key = SHA256(canonical_json({run_id, adapter_id, adapter_version, decision_candle_id, evaluation_ordinal}))`

- `decision_candle_id` is `(venue, market_type, symbol, timeframe, open_time_ms)` using the actual source candle identity.
- `evaluation_ordinal` is the zero-based position of that row in the strictly chronological selected split rows.
- `candidate_event_id` is version-prefixed and derived from this occurrence key.
- The occurrence key is assigned before motif, signal, diagnostic, geometry, overlap or outcome branches so rejected and NO_TRADE observations remain countable.
- It must not contain hypothesis outcome, stop/target result, exit time, PnL, or future candles.
- It is scoped to one run; it is not a cross-run or cross-adapter deduplication key.

This is a journal identity convention only. It does not alter which rows are evaluated, any gate predicate, or the emitted trading decision.

### 8.2 Time representation rule

Where the source is integer epoch seconds, `event_time_ms = source_epoch_seconds * 1000` is exact and reversible. Journal provenance must retain `source_timestamp_value`, `source_timestamp_unit=epoch_seconds`, source timeframe, and the specific candle open/close convention used by that event. No sub-second precision may be inferred.

### 8.3 Validator implementation boundary

The validator may enforce only frozen structural rules: envelope shape, sequence and record-time monotonicity, hash-chain integrity, gate-manifest coverage/order/version, identity status cardinality, decision/entry/terminal cardinality, and RUN_COMPLETED reconciliation. It must not re-run signal functions, derive structural anchors, infer missing gate outcomes, or certify data quality from hashes alone.

The schema clarification in `HES_REPLAY_JOURNAL_SCHEMA_V1_2026-12-22.md` makes pre-entry censoring terminal but explicitly non-entered; `entered_count` is derived from `ENTRY_RECORDED`, not from a CENSORED terminal.


## 8.4 RUN_STARTED manifest binding — implemented (2026-12-22)

The independent validator now requires the first `RUN_STARTED` record to carry a `gate_manifest` list and binds it to the supplied `run_manifest.gate_manifest` using canonical JSON byte equality. The `RUN_STARTED.payload.run_id` must also equal the run manifest's `run_id`. Missing manifest, manifest mismatch (including order/version/extra-field differences), and run-ID mismatch fail closed with distinct validation codes.

This is a structural consistency check, not proof that the declared gates actually execute in the source adapter. The source-to-contract inventory still does not freeze a production gate manifest for Range or SDE; this change only prevents a journal from declaring one manifest at run start and validating against another. No adapter, strategy, gate predicate, or runtime behavior was changed.

Implementation commit: `7c476ec8053c79071c19c1af4c197b256b5fe960`; focused test update: `66654035df9f3db1561f1cf6cf02543bb3f3cf1b`. Four additional deterministic cases cover missing manifest, exact manifest mismatch, run-ID mismatch, and the valid bound fixture. CI status for the latest test commit must be checked before treating this slice as verified.


## 8.5 Terminal-state count reconciliation — implemented, CI pending (2026-12-22)

The independent validator derives six mutually exclusive terminal buckets from candidate lifecycle rows: EXIT_RESOLVED, pre-entry/post-entry CENSORED, CLOSED_NO_ENTRY, and pre-entry/post-entry ERROR. It requires exact equality with RUN_COMPLETED.payload.terminal_counts and verifies that the bucket sum equals finalized candidate count. Entry count remains derived only from ENTRY_RECORDED. Synthetic tests cover incorrect aggregate declarations and separate censor/error timing.

This is a reporting/integrity contract. It does not infer adapter semantics, modify strategy logic, or emit new events. The run manifest and source mapping remain research-only; CI must pass on the exact final commit before this slice is considered verified.


## 8.6 Candidate occurrence-key helper — implemented as a pure utility (2026-12-22)

`candidate_occurrence_key_v1` now computes SHA-256 over canonical JSON containing exactly: `run_id`, `adapter_id`, `adapter_version`, `decision_candle_id`, and zero-based `evaluation_ordinal`. It rejects blank/whitespace-padded string components, negative ordinals, and booleans masquerading as integers. The API has no hypothesis, motif, signal, entry, outcome, PnL, or future-candle parameters by design.

The intended source contract remains: Range decision candle ID is the source 15m candle; SDE Wave02 decision candle ID is the source 4h candle; ordinal is the zero-based position in the selected chronological split rows. The caller must assign it before any motif/signal/diagnostic/outcome branch can discard the observation. The helper does not itself enumerate source rows and is not yet wired into either adapter. It creates occurrence identity only, never market_structure_id or structural_opportunity_id. CI must pass before the helper is accepted.

## 8.7 Adapter call-site audit for occurrence identity — source facts confirmed, wiring deferred (2026-12-22)

A read-only source audit of the current adapters confirms the helper's input mapping and identifies why the existing event IDs cannot be reused:

- **Range v2**: the runner supplies split-selected rows; the adapter applies evaluation_stride_bars to build selected_indices. For each selected evaluation index i, the decision candle identity is the 15m source candle open timestamp b15[i].timestamp (epoch seconds); the decision/observation time is candle close, timestamp + 900. The stable ordinal must be the zero-based position in the post-stride selected_indices sequence, assigned before warmup, motif, direction, next-open, overlap, or geometry branches.
- **SDE Wave02**: selected_indices maps the runner's chronological split rows into the authorized 4h context without changing their order. The decision candle identity is sde.ts(context[t]) (source 4h candle open timestamp, epoch seconds); the decision time is open timestamp plus TF_SECONDS. The stable ordinal is the zero-based position in selected_indices, assigned before regime, signal, candidate, or overlap branches.
- Existing Range candidate_event_id is minted only after a valid candidate and outcome resolution and hashes hypothesis_id, observed time, and input-window hashes. Existing SDE candidate ID is minted by candidate_for from hypothesis ID, signal time, and direction, and only after entry geometry checks. Neither is an occurrence key; neither covers all NO_TRADE/REJECTED observations; both are hypothesis-dependent.
- The pure helper therefore remains separate and correct as a contract utility, but adapter integration is still prohibited in this stage. No adapter or strategy files were changed.

Source locations inspected: research/blackbox_range_replay_adapter_v1.py (selected_indices and decision loop; candidate ID construction), research/sde_blackbox_replay_adapter_v1.py (selected_indices and signal loop), and research/sde_wave02_evaluator_v2.py (ts and candidate_for). This audit confirms the input semantics but does not certify ordinal stability across future source-row insertion or changed split manifests; that requires a frozen row-manifest contract.


## 8.8 CI acceptance — utility and structural validator (2026-12-22)

The code/test commit containing terminal reconciliation and candidate_occurrence_key_v1 passed the independent validator workflow (28 tests), shared replay contract workflow, full repository regression (2,260 passed, 1 skipped, 113 subtests passed), dashboard single-path workflow, and browser render smoke. The subsequent source-audit/checkpoint commits changed documentation only; no code or tests changed after the validated code/test commit. This accepts the pure helper and structural terminal-count checks as tested utilities only. Adapter wiring, source-row manifest freezing, and strategy/runtime changes remain deferred.


## 8. Frozen evaluation-selection manifest v1 — implemented as a pure contract

**Implementation:** `research/historical_replay_journal_validator_v1.py` provides `build_evaluation_selection_manifest_v1` and `evaluation_ordinal_map_v1`. These are pure validation/identity helpers; neither adapter nor runner calls them yet.

The manifest content-addresses: the existing dataset-manifest SHA-256; split ID and explicit half-open bounds; timeframe and seconds; the complete selection policy (including stride and ordering); selected row count; and SHA-256 of the ordered decision-candle-ID list. Duplicate or malformed decision-candle IDs, empty selections, invalid digest, invalid timeframe and invalid split bounds fail closed. The ordinal map assigns zero-based ordinals over the complete selected sequence, before strategy/diagnostic/outcome filtering.

Source mapping confirmed from the current adapter code:
- Range: runner supplies split-selected 15m rows; adapter applies stride to that sequence. The ordinal sequence is the post-stride selected rows. Decision candle ID is the 15m source open timestamp; decision time is open + 900 seconds. A row at/after the exclusive split end is skipped by the adapter, so the final implementation must define whether such rows are excluded from the frozen selection before ordinal assignment. Do not silently include then skip them.
- SDE Wave02: runner supplies chronological split rows mapped into the authorized 4h context. Decision candle ID is the 4h source open timestamp; decision time is open + 14,400 seconds. The adapter skips decisions whose close is at/after the exclusive split end. The frozen selection must apply the same boundary before ordinal assignment.

**Important limitation:** this contract proves repeatability only for an identical dataset manifest, split, selection policy and ordered selected-candle list. It does not prove ordinal stability when source rows, split bounds, timeframe, stride, or selection ordering change. The helper is not wired into adapters, does not mint structural IDs, and does not alter strategy behavior. Adapter wiring remains a separate reviewed step after boundary semantics and source-row manifest construction are frozen.

Tests added for deterministic manifests, digest sensitivity to dataset/split/timeframe/stride/order/row-count changes, ordinal assignment before downstream filtering, duplicate-ID rejection and fail-closed missing inputs. No adapter, runner, strategy, execution or market-data code was changed.


### 8.1 Decision-close / exclusive split boundary fixture contract

Added `validate_split_decision_rows_v1` as a pure helper. A selected decision row must open at/after the inclusive split start and its decision candle close must be strictly before the exclusive split end. This matches the current Range check `observed_epoch >= split.end_open_time_exclusive: continue` and SDE check `signal_time >= split.end_open_time_exclusive: continue`. Range applies stride before constructing the selected sequence; SDE preserves chronological split rows. The helper rejects duplicate/non-increasing timestamps, invalid timestamp types, cadence misalignment, and any decision close at or beyond the split end. It returns ordinals only after validation.

Synthetic fixtures cover both 15m Range (900s) and 4h SDE (14,400s), including the exact-close-equals-exclusive-end rejection. This is a contract fixture, not a production adapter integration; adapter selection and ordinal wiring remain untouched.


## 8.2 Split exit-close ownership — Option A (approved 2026-12-22)

Keep the **decision** and **exit** boundary rules distinct:

- Decision candle close exactly at `split_end_open_time_exclusive` remains excluded from the preceding split. Its decision belongs to the next split.
- Exit candle ownership is based on the exit candle's **open** timestamp. If the exit candle opens before the exclusive split end, its close may equal the boundary and the outcome remains resolved in the preceding split.
- Exit close strictly after the boundary is forbidden; no candle from the next split may be consumed.

Range 15m and SDE Wave02 4h adapters now expose exit candle open as `event_time` and close as `exit_time`. The shared replay runner freezes `ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1` in run material and checks that exit close equals event time plus the manifest timeframe and is no later than split end.

The independent Journal validator now supports an optional `split_exit_close_policy` in the external run manifest. It validates the exact policy ID, timeframe, split IDs and half-open bounds; every `EXIT_RESOLVED` must identify its split, have an exit candle open inside that split on timeframe cadence, and declare close = open + timeframe with close <= split end. `RUN_STARTED` must bind the exact same policy. Deterministic Journal fixtures cover equality acceptance, after-boundary rejection, manifest mismatch and unknown policy. Full Journal writer/operational integration remains unimplemented; this is validator-level enforcement only.

Latest Journal-validator fixture initially exposed a shared-reference defect in the test setup (not production logic); the fixture was corrected to deep-copy the run-start policy so exact manifest binding is actually tested. The exact code/test revision `35d33627a05b6115d72c542574503876c5d8374c` passed the Journal validator, shared replay contract, full repository regression, Dashboard Single Path and Browser Render Smoke. Later commits in this documentation sequence changed only docs.


## 8.3 SDE Wave02 evaluation-selection manifest and occurrence identity — wired into the shared Blackbox replay path (2026-12-22)

The pure selection/identity helpers are now wired into the **SDE Wave02 adapter and shared replay runner**:

- The SDE adapter freezes the exact chronological 4h decision sequence after applying the existing rule that a decision candle must close strictly before the split end. The final candle whose close equals split end is excluded from decision selection.
- It assigns zero-based ordinals before regime, signal, candidate, overlap, entry-geometry, and outcome branches. Decision candle identity is the source 4h candle open timestamp in epoch seconds.
- Every event produced for a selected decision — NO_TRADE, REJECTED, CANDIDATE, ENTRY, CENSORED and RESOLVED — carries the same `decision_candle_id`, `evaluation_ordinal`, run-scoped `candidate_occurrence_key`, and `evaluation_selection_manifest_sha256`. Candidate lifecycle events share their originating decision occurrence key.
- The shared runner supplies run ID, dataset-manifest digest and frozen selection policy; it binds the selection policy into run identity, enforces 4h/14,400-second SDE data, checks complete ordered decision coverage, contiguous ordinals, occurrence-key uniqueness and one consistent selection-manifest hash per split. The report records per-split selection-manifest hashes and selected-row counts.
- Standalone adapter fixtures without runner context remain supported for isolated unit tests. The production shared-runner path requires and validates occurrence metadata.
- CI on code/test head `8b582efd6b7067d2cf78760bd5bc3dae94208934`: shared replay contract **51 passed**; independent Journal validator **47 passed**; full repository regression **2,294 passed, 1 skipped, 113 subtests passed**; Dashboard Single Path PASS; Browser Render Smoke PASS.

**Scope boundary:** this wiring is complete for SDE Wave02. The Range adapter has not yet been wired to this occurrence manifest/ordinal contract. The occurrence key is not a market-structure ID or structural-opportunity ID. The Journal validator is not a Journal writer; the shared replay event ledger remains the current experiment ledger. No strategy gates, Blackbox tournament eligibility, Paper/Live authority, production runtime or execution behavior changed. 2025 remains sealed.


## 8.9 Append-only Journal Writer v1 — isolated implementation and CI acceptance (2026-12-22)

A separate research-only Writer implementation is now available in Draft PR #740:

- Module: `research/historical_replay_journal_writer_v1.py`.
- It creates each JSONL run with exclusive-create semantics (existing paths are never overwritten), writes sealed records in append-only order, flushes/fsyncs each record, and closes the descriptor without manufacturing a completion record for interrupted runs.
- It binds RUN_STARTED to the exact gate manifest and optional approved split-exit policy; every candidate lifecycle receives one explicit observation, identity status, ordered gate rows, final disposition, optional scheduled/recorded entry, and exactly one terminal state.
- RUN_COMPLETED is constructed in memory and persisted only after the independent Validator accepts the complete record/hash chain and derived candidate/entry/gate/terminal counters.
- NOT_EVALUATED gates require explicit reasons; unresolved identity cannot carry partial structural IDs. Legacy source candidate IDs remain available in source provenance and are not repurposed as occurrence identity.
- Deterministic Writer tests cover NO_TRADE → CLOSED_NO_ENTRY, explicit NOT_EVALUATED, ENTRY → EXIT_RESOLVED, exclusive file creation, incomplete lifecycle refusal, and partial-identity rejection.

Exact code/test head: `23473ca37c2596de6d37a804b4240230e8139220`.

Exact-head CI acceptance:
- Independent Validator + Writer: **53 passed**.
- Shared historical replay contract: **51 passed**.
- Full repository regression: **2,300 passed, 1 skipped, 113 subtests passed**.
- Dashboard Single Path: PASS.
- Browser Render Smoke: PASS.

This accepts the Writer's isolated serialization/durability/structural-validation slice only. **It does not accept SDE-to-Writer integration.** The current SDE source emits legacy events and has no frozen executable Journal gate manifest or complete per-decision structured gate trace. Do not infer gate outcomes from reason strings or classify every NO_TRADE reason as a particular gate. Next: freeze an evidence-backed SDE gate trace at the source branch sites, add a deterministic legacy-event-to-lifecycle bridge preserving the source occurrence key and legacy candidate ID separately, and test the full selected-decision coverage and terminal reconciliation. Only then connect the Writer to SDE. Range remains later.

PR #740 remains OPEN / DRAFT / UNMERGED. No merge, deployment, production/VPS writes, Paper/Live activation, orders, capital mutation, or 2025 access.


## 8.10 SDE Wave02 source-site gate trace and Journal run bridge — exact-head acceptance (2026-12-22)

The SDE-to-Writer integration slice is now implemented and tested on isolated Draft PR #740:

- `research/sde_blackbox_replay_adapter_v1.py` emits one ordered seven-row gate trace for every selected 4h decision. The trace is captured at the actual source branch sites and is carried unchanged across all legacy events for that occurrence.
- Frozen per-decision gate order: `REGIME_DATA_READY`, `HYPOTHESIS_REGIME_MATCH`, `SIGNAL_WARMUP_READY`, `SIGNAL_GENERATED`, `ENTRY_CANDIDATE_VALID`, `OVERLAP_ELIGIBLE`, `ENTRY_RISK_GEOMETRY`. Each row includes version, ordinal, status, reason and the decision-window hash evidence reference. Downstream gates are explicitly `NOT_EVALUATED` with the upstream failed gate named.
- `ENTRY_CANDIDATE_VALID` is intentionally an aggregate for the existing frozen `candidate_for` function; its internal checks are not falsely promoted into separate gates. Context/candle authorization is run-level precondition, not a per-decision gate. This manifest does not include Mother, Confirmation or Risk Gate authority.
- `research/sde_replay_journal_bridge_v1.py` groups all legacy events by run-scoped occurrence key, recomputes that key from run ID + adapter/version + decision candle + ordinal, verifies selection-manifest equality, split identity, gate-trace consistency and contiguous full ordinal coverage, then writes exactly one Journal lifecycle per selected decision.
- Journal `candidate_event_id` is the run-scoped occurrence key. The old SDE strategy candidate ID remains separate in `source_ref.legacy_candidate_event_id`; it is never reused as occurrence or structural identity.
- `NO_TRADE` and pre-entry `REJECTED` map to `DECISION_FINALIZED` plus `CLOSED_NO_ENTRY`. Candidate/Entry/Resolved map to `ENTRY_AUTHORIZED`, `ENTRY_SCHEDULED`, `ENTRY_RECORDED`, and `EXIT_RESOLVED`. Post-entry censoring remains terminal and is counted separately.
- SDE's current censor reason `SPLIT_OR_DATA_END_BEFORE_RESOLUTION` does not distinguish split exhaustion from physical data exhaustion. The bridge records Journal reason `OTHER` and preserves the exact legacy reason plus `SPLIT_OR_DATA_END_CONFLATED`; it does not invent a cause.
- Exit ownership is bound to the approved Option A split policy. The bridge requires the run manifest's exact Option A policy and split identity. The writer validates the complete hash chain and terminal reconciliation before persisting RUN_COMPLETED.
- `research/sde_journal_replay_run_v1.py` composes the authorized-context SDE adapter, split selection manifest, Writer, bridge and Validator for one supplied split. It accepts caller-supplied rows only, requires the frozen dataset digest, refuses 2025 rows through the adapter, creates a new file exclusively and leaves interrupted runs incomplete.
- Raw decimal lexemes are still unavailable from the current float-based SDE evaluator. The bridge preserves numeric source values as floats and marks that exact decimal lexical input is unavailable; it does not fabricate decimal strings. Structural anchors remain UNRESOLVED; no market-structure or structural-opportunity ID is minted.

**Exact code/test head:** `47e8f2fed09188fa9c3cf97861cc4c5d8d88ce97`.

Exact-head CI:
- Independent Validator + Writer + SDE bridge/orchestrator: **59 passed**.
- Shared historical replay contract (including SDE gate-trace tests): **52 passed**.
- Full repository regression: **2,307 passed, 1 skipped, 113 subtests passed**.
- Dashboard Single Path: PASS.
- Browser Render Smoke: PASS.

This is acceptance of the SDE adapter-to-Journal integration contract on deterministic fixtures. It is **not yet a claim that the full authorized historical development dataset has been run through the new Journal**, nor a performance/strategy acceptance. Next: execute one authorized SDE development split through the orchestrator, reconcile every selected occurrence and all terminal counters against the existing replay report/ledger, inspect the persisted JSONL independently, and only then consider a broader SDE run. Range integration remains after this SDE evidence review.

PR #740 remains OPEN / DRAFT / UNMERGED; PR #739 remains separately OPEN / DRAFT / UNMERGED. No merge, VPS/production deployment or writes, Paper/Live activation, orders, capital mutation, or 2025 access.
