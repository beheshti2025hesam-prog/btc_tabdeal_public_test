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
