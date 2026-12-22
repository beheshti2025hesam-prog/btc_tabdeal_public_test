# HES Historical Replay — Journal Schema v1

**Date:** 2026-12-22  
**Status:** DESIGN CONTRACT / RESEARCH ONLY / NOT IMPLEMENTED  
**Target:** PR #739 (Draft, unmerged)  
**Baseline reviewed:** 5747578dbf0f7b93124dc817621f7b5b3100a4c2

## 1. Purpose and non-goals

This contract defines a reconstructable, append-only journal for historical hypothesis replay. It must explain every candidate, rejection, veto, censoring decision, entry, exit and unresolved state without relying on logs or recomputing hidden state.

It does not change strategy logic, thresholds, cooldown policy, adapters, data access, split membership, outcome rules or promotion authority. It is not an execution journal and cannot authorize Paper or Live orders.

## 2. Identity model — four distinct identities

| Identity | Meaning | Includes | Must exclude |
|---|---|---|---|
| `market_structure_id` | A causal market-structure instance | venue, market type, symbol, timeframe, decision close time, versioned structure kind, canonical structural anchors | hypothesis, motif, adapter, split, outcome, future data |
| `structural_opportunity_id` | A tradable proposal on that structure | market_structure_id, direction, entry time/price, stop, target, execution geometry schema | hypothesis, motif, adapter, split, outcome |
| `candidate_event_id` | One occurrence emitted by an adapter in one replay run | run_id, source adapter event key/ordinal, causal event time | outcome-derived values |
| `run_id` | One reproducible experiment execution | hypothesis hash, adapter/version, dataset manifest, split manifest, code revision, replay contract version | mutable post-run annotations |

IDs are version-prefixed and derived from canonical serialized payloads with SHA-256. The canonical payload must be persisted beside the digest. Hash equality is not accepted without canonical-payload equality. If required anchors are absent or ambiguous, set identity status to `UNRESOLVED`; do not generate a misleading partial structural ID.

Candidate event identity is occurrence identity, not cross-adapter opportunity identity. Two adapters can emit different candidate_event_ids while linking to the same structural_opportunity_id.

## 3. Canonicalization and time contract

- All event timestamps are UTC epoch milliseconds; source timestamps and original units are retained in provenance.
- `decision_time` is the close instant of the last fully closed decision candle.
- `entry_time` is the open instant of the permitted entry candle under the frozen replay contract (normally the next candle); never infer entry from a candle that was not available at decision time.
- `exit_time` is the timestamp of the exit event under the adapter's frozen resolution convention. It is outcome-only and excluded from structural IDs.
- Candle identity is `(venue, market_type, symbol, timeframe, open_time_ms)`. Close time is derived from the declared timeframe/calendar convention and recorded explicitly.
- Prices are parsed from source decimal strings or exact decimal representations. No binary-float formatting or arbitrary rounding is allowed in canonical identity.
- Tick size, price precision and instrument metadata are versioned provenance. Do not quantize identity prices to a tick unless the instrument metadata for that historical instant is authoritative and the execution contract explicitly defines tick normalization.
- Reject NaN, infinity, missing required prices, invalid direction, non-positive risk distance, and malformed timestamps. Preserve the raw rejected payload in a bounded diagnostic record.
- Structural anchors are typed, ordered, and include source timeframe, source candle identity, price, and anchor role. Anchor extraction must be causal and use only rows at or before decision_time.
- A schema/version change that changes canonical meaning increments the relevant identity schema version. Do not silently re-key old artifacts.

## 4. Journal record envelope

Every record is append-only and contains:

- `journal_schema_version`
- `record_id` (unique within run; deterministic sequence or UUID with persisted ordering)
- `run_id`
- `candidate_event_id` when a candidate exists; null for run-level records
- `record_type`
- `event_time_ms` and `recorded_at_ms`
- `sequence_no` (strictly increasing within run)
- `market_ref` (venue, market_type, symbol, timeframe)
- `identity_refs` (market_structure_id, structural_opportunity_id, identity_status)
- `source_ref` (adapter_id/version, source event key, source candle IDs)
- `decision_ref` (decision_time_ms, entry_time_ms where applicable)
- `payload` (record-type-specific immutable fields)
- `provenance` (dataset manifest/hash, code revision, config/policy hashes, source row/window hashes)
- `integrity` (canonical payload hash, previous record hash, record hash)

The chain hash is an integrity aid, not a substitute for durable storage, signatures or independent artifact checksums. Corrections are new superseding records; prior records are never edited or deleted.

## 5. Required record types and lifecycle

1. `RUN_STARTED`: immutable run manifest, authorized dataset and split manifest, code and contract versions.
2. `CANDIDATE_OBSERVED`: raw causal candidate facts and identity resolution result.
3. `GATE_EVALUATED`: one record per gate, in execution order, with result and evidence.
4. `DECISION_FINALIZED`: final Mother/replay disposition after all applicable gates.
5. `ENTRY_SCHEDULED` and `ENTRY_RECORDED`: distinct planned versus actually replayed entry; include next-open reference and fill model.
6. `COOLDOWN_STARTED`, `COOLDOWN_BLOCKED`, `COOLDOWN_RELEASED`: preserve family-specific policy and exact inclusive/exclusive boundary.
7. `EXIT_RESOLVED`: exit timestamp, price, reason and outcome calculation provenance.
8. `CENSORED`: unresolved because split boundary or data exhaustion prevents a valid outcome. These causes must be distinct: `SPLIT_BOUNDARY`, `DATA_END`, `INVALID_FUTURE_DATA`, `OTHER`.
9. `IDENTITY_UNRESOLVED`: required structural anchors missing/ambiguous; candidate remains countable as an observed event but not as a deduplicated structural opportunity.
10. `CLOSED_NO_ENTRY`: terminal lifecycle record for a candidate that did not enter and was not censored; includes the final no-entry reason and decision reference.
11. `RUN_COMPLETED`: counts by record type, terminal-state counts, integrity root and run status.

Separate decision disposition from lifecycle terminal state. `DECISION_FINALIZED.disposition` is exactly one of `REJECTED`, `NO_TRADE`, `ENTRY_AUTHORIZED`, `ENTRY_NOT_ELIGIBLE`, or `ERROR`. `ENTRY_RECORDED` is a lifecycle event, not a decision disposition. A candidate reaches exactly one lifecycle terminal record. A normal non-entry disposition (`REJECTED`, `NO_TRADE`, or `ENTRY_NOT_ELIGIBLE`) uses `CLOSED_NO_ENTRY`; an unrecoverable processing failure uses `ERROR`. A candidate with an entry uses `EXIT_RESOLVED`, `CENSORED`, or `ERROR`. A censor before entry uses `ENTRY_NOT_ELIGIBLE` plus `CENSORED`; it is terminal but is **not** counted as entered. A censor after entry retains the earlier `ENTRY_AUTHORIZED` decision and terminates the lifecycle as `CENSORED`. `RUN_COMPLETED.entered_count` counts candidates with `ENTRY_RECORDED`, not all candidates with a `CENSORED` terminal. Separate terminal-state counts distinguish pre-entry and post-entry censoring. No silent loop skip is permitted.

## 6. Gate result contract

Each applicable gate gets a separate `GATE_EVALUATED` record. Required fields:

- `gate_id`, `gate_version`, `ordinal`
- `status`: `PASS`, `FAIL`, `VETO`, `NOT_APPLICABLE`, `NOT_EVALUATED`, or `ERROR`
- `reason_codes[]` (stable machine codes; never only free text)
- `evidence_refs[]` (input fields, source candle IDs, diagnostic artifact references)
- `evaluated_at_ms`
- `blocking` and `terminal`
- `not_evaluated_reason` when status is NOT_EVALUATED

Required invariant: every gate in the frozen run gate manifest is represented for every candidate. Gates after a blocking failure are explicitly recorded as `NOT_EVALUATED` with `not_evaluated_reason=UPSTREAM_BLOCKED`; gates not applicable by declared policy use `status=NOT_APPLICABLE` with a stable explanatory reason code. These states remain distinguishable from missing records. Gate order and manifest are frozen in RUN_STARTED.

Gate families include, where present in the run manifest: data integrity/closed-candle, warmup/readiness, market regime/classifier, structural evidence/confirmation, strategy eligibility, direction/spot-side constraints, entry geometry, stop/target/risk geometry, costs/economics, overlap/cooldown, news veto, risk veto, Mother authorization, split/data-boundary eligibility. The manifest is authoritative; this list does not add new gates to an adapter.

A gate's FAIL is not automatically a global VETO. VETO is reserved for explicit veto authority (for example Risk or News policy). The final decision record states which gate controlled the disposition.

## 7. Split, censor and leakage invariants

- Split intervals are half-open: `[start_open_time_ms, end_open_time_ms)`, unless an existing frozen artifact explicitly declares another convention.
- Decision and entry eligibility must be evaluated against the declared split contract. An entry at or beyond the exclusive end is not eligible.
- Outcome resolution may read only rows authorized by that split's future horizon. It must never borrow rows from the next split.
- Split-boundary censoring and physical data exhaustion are separate reason codes and separate counts.
- A decision that cannot be evaluated because its required entry candle lies outside the split must emit an explicit non-entry disposition; it must not disappear silently.
- Future/outcome fields, exit data, later candles and post-decision diagnostics must not enter either structural identity.
- Context rows used for warmup are separately declared and hashed; they do not become outcome-eligible rows.

## 8. Cooldown journal invariants

Cooldown remains adapter/family-policy-specific; this schema does not impose a universal duration or inclusive/exclusive rule.

For every cooldown transition record: policy ID/version, family/scope key, trigger candidate_event_id, trigger event time, exit time if early exit releases the lock, busy_until boundary, comparison operator (`<`, `<=`, etc.), observed decision time, and result. The journal must make it possible to explain why each otherwise eligible candidate was blocked or allowed. Fixture tests remain the executable authority for each frozen policy boundary.

## 9. Required metrics and reconciliation

RUN_COMPLETED must reconcile:

- observed candidates = final dispositions, with no unclassified remainder;
- each candidate's gate rows = frozen gate manifest (including NOT_EVALUATED);
- entered candidates (those with `ENTRY_RECORDED`) reconcile to `EXIT_RESOLVED`, post-entry `CENSORED`, or `ERROR`; non-entered candidates reconcile to `CLOSED_NO_ENTRY`, pre-entry `CENSORED`, or `ERROR`; pre-entry censoring is never included in `entered_count`;
- unique resolved opportunities count only candidates with resolved structural_opportunity_id;
- unresolved identities are reported separately and never silently deduplicated;
- counts split by year/split, adapter, hypothesis, family, direction, gate, reason code, and terminal state;
- candidate-event count and unique-opportunity count are never presented as the same metric.

All counts must be derivable from journal rows, not separately hand-maintained counters.

## 10. Independent design review corrections

The first draft conflated decision disposition with lifecycle terminal state by listing `ENTRY_RECORDED` as a final disposition while also requiring a later exit/censor terminal state. These are now separate dimensions: the decision is `ENTRY_AUTHORIZED`, while `ENTRY_RECORDED` is an event and the candidate later terminates as resolved/censored/error. The first draft also described `NOT_APPLICABLE` as a reason code without defining it in the gate status enum; it is now an explicit status. This prevents a validator from treating a valid non-applicable gate as missing or not evaluated.

Remaining items requiring independent review before implementation: precise per-adapter gate manifest extraction; canonical anchor taxonomy and source lineage; deterministic candidate occurrence ordinal guarantees; historical instrument metadata effective-time lookup; whether the existing split contract uses the half-open interval for every artifact; and stable mapping of current adapter outcomes to the lifecycle state machine. These are not assumed resolved by this document.

## 11. Minimum acceptance tests before implementation

1. One candidate emits a row for every gate, including NOT_EVALUATED after an upstream block and NOT_APPLICABLE where declared.
2. No candidate silently vanishes at split-end decision/entry boundaries.
3. Split-boundary and data-end censoring are distinguishable.
4. A candidate cannot resolve using rows from the next split.
5. Early-exit and full-horizon cooldown transitions are reconstructable, with exact boundary semantics.
6. Two hypotheses/adapters can share a structural opportunity ID but have distinct candidate_event_ids and run_ids.
7. Hypothesis, motif, adapter, split and outcome changes do not change structural identity.
8. Direction, entry timing/price, stop, target or causal structural anchor changes do change structural opportunity identity.
9. Missing anchors produce UNRESOLVED, never a partial-ID collision.
10. Reordering JSON keys does not change canonical IDs; changing canonical values does.
11. Duplicate canonical payloads with different hash labels are detected by payload comparison.
12. Journal hash-chain tampering, missing sequence numbers, conflicting decision dispositions and duplicate lifecycle terminal states are detected.
13. Replay results are deterministic from the same frozen manifest and source artifacts.

## 12. Migration and rollout boundary

This is a design contract only. Do not alter adapters, evaluators, thresholds, cooldowns, historical artifacts, data manifests, or execution paths under this checkpoint.

After independent review:
1. implement a standalone schema/validator and pure canonicalization functions;
2. test them using synthetic fixtures only;
3. add shadow journal emission behind an explicit research-only switch;
4. compare old and new replay outputs on authorized 2023/2024 artifacts;
5. inspect all diffs and identity unresolved/collision counts;
6. request explicit approval before any adapter changes;
7. do not merge, deploy, enable orders, or access sealed 2025 data.

## 13. Explicitly deferred

- Final structure taxonomy and anchor extraction rules for each family.
- Historical instrument tick-size source and effective-time lookup.
- Whether candidate_event_id uses deterministic source ordinal or UUID; deterministic source ordinal is preferred if stable source ordering is guaranteed.
- Storage backend and retention policy.
- Independent reviewer sign-off and exact authorized artifact manifest for 2023/2024 replay.


## 14. Clarification addendum — lifecycle terminal cardinality (2026-12-22)

The v1 wording previously left the pre-entry censor case ambiguous: it allowed a pre-entry `CENSORED` record while the metric bullet could be read as counting every censor as an entered candidate. This addendum resolves that ambiguity without changing adapter behavior or outcome policy:

- Exactly one terminal lifecycle record per observed candidate.
- `CLOSED_NO_ENTRY` is an explicit terminal record type for ordinary non-entry dispositions.
- Pre-entry `CENSORED` is terminal but is not an entry; disposition must be `ENTRY_NOT_ELIGIBLE`.
- Post-entry `CENSORED` requires a preceding `ENTRY_RECORDED` and retains `ENTRY_AUTHORIZED`.
- `entered_count` is derived from the presence of exactly one `ENTRY_RECORDED` record, never from terminal type alone.
- Terminal counts distinguish pre-entry and post-entry censoring using the presence/absence of `ENTRY_RECORDED`.

This is a journal accounting clarification only. It does not change split boundaries, candidate eligibility, cooldown, signals, entries, exits, or strategy decisions.


## 15. Executable terminal-count reconciliation (2026-12-22)

`RUN_COMPLETED.payload.terminal_counts` is a required derived count map with exactly these keys:

- `EXIT_RESOLVED`
- `CENSORED_PRE_ENTRY`
- `CENSORED_POST_ENTRY`
- `CLOSED_NO_ENTRY`
- `ERROR_PRE_ENTRY`
- `ERROR_POST_ENTRY`

Each candidate contributes exactly one count. Censor and error timing is classified by the presence of `ENTRY_RECORDED`, not by a free-form reason. The independent validator derives this map from lifecycle records and requires exact equality with RUN_COMPLETED; the sum must equal observed/finalized candidate count. `entered_count` remains derived exclusively from ENTRY_RECORDED. This is accounting validation only and does not change strategy or adapter behavior.


## 16. Candidate occurrence-key canonicalization helper (2026-12-22)

The research-only helper `candidate_occurrence_key_v1` hashes canonical JSON of exactly `{run_id, adapter_id, adapter_version, decision_candle_id, evaluation_ordinal}`. All four string fields must be nonempty, trimmed strings; evaluation_ordinal must be a nonnegative integer (boolean is invalid). The source caller owns deterministic chronological enumeration and must assign the zero-based ordinal before any branch can suppress the candidate observation. Range uses its source 15m decision candle; SDE Wave02 uses its source 4h decision candle.

This helper is an occurrence key only. It does not identify a market structure or opportunity and is not connected to adapter emission in this stage. Hypothesis/motif/signal/outcome/PnL/future data is deliberately absent from the API. 


## 12. Split-boundary exit-close ownership — Option A (approved 2026-12-22)

The split is half-open by **exit candle open time**. The exit candle belongs to a split when:

`split.start_open_time_inclusive <= exit_candle.open_time < split.end_open_time_exclusive`

If that candle resolves the position, its close may equal the exclusive split boundary and the outcome remains `EXIT_RESOLVED` in the preceding split. A close after the boundary is invalid; no candle from the next split may be consumed.

For the Journal representation:
- `EXIT_RESOLVED.event_time_ms` is the exit candle's **open** timestamp.
- `EXIT_RESOLVED.payload.exit_close_time_ms` is the exit candle's **close** timestamp.
- `EXIT_RESOLVED.payload.split_id` identifies the owning split.
- `RUN_STARTED.payload.split_exit_close_policy` must exactly match the externally supplied run manifest policy.
- The frozen policy ID is `ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1`; the manifest also binds timeframe seconds and every split's inclusive start / exclusive end in milliseconds.

The independent validator accepts equality (`exit_close_time_ms == split.end_open_time_exclusive_ms`) and rejects any later close. It also checks that the exit candle open belongs to the declared split and that the close equals open plus the frozen timeframe. Journals without this optional policy remain under their prior structural-only validation; new Option A journals must include it.

This Journal schema remains a design contract and does not by itself mean the full journal writer or operational replay integration is implemented.


## Writer v1 implementation note — 2026-12-22

The schema is now implemented by the isolated research-only `ReplayJournalWriterV1` module. Each run file is created exclusively, records are appended in sequence with canonical payload hashes and previous-record hashes, each write is flushed/fsynced, and an existing path is never overwritten. RUN_COMPLETED is validated in memory against the independent Validator before the completion record is persisted. An interrupted run remains explicitly incomplete; the writer does not synthesize a terminal record.

The SDE Wave02 bridge maps each selected decision occurrence to exactly one candidate lifecycle, includes every row in the frozen seven-gate manifest, and requires explicit NOT_EVALUATED reasons. It retains legacy strategy candidate IDs only in source provenance. The writer remains research-only and does not authorize Mother decisions, Confirmation, Risk, Paper/Live, execution or orders. Exact implementation/test head and CI evidence are recorded in the Master Checkpoint and Source-to-Contract mapping. Structural anchors and exact decimal lexical recovery remain unresolved.
