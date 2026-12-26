# Canonical Replay Journal v2 — Occurrence and Gate Coverage Contract

Status: **FROZEN DESIGN CONTRACT / NOT IMPLEMENTED**  
Date: 2026-12-24  
Target: PR #750, research-only. This contract supersedes no v1 artifact and grants no operational authority.

## 1. Decision and compatibility boundary

The canonical bridge will use a new, explicitly versioned **Journal v2** schema. It will not weaken or reinterpret `hes.replay_journal.v1`, and it will not bolt on an unbound sidecar coverage file. V1 remains immutable and continues to validate only its existing candidate lifecycle.

V2 is the first schema allowed to represent every selected evaluation occurrence, including rows that terminate before a candidate exists. Occurrence coverage and gate evidence are part of the same append-only, hash-chained Journal so that no second ledger, detached reconciliation path, or independently mutable coverage stream is introduced.

The implementation order is mandatory:

1. Freeze this schema and the source-to-schema mapping.
2. Implement the pure v2 structural validator and adversarial contract tests.
3. Validate real Range and Wave02 adapter fixtures against the contract, including trace-on/off equivalence.
4. Only then implement one shared Range/Wave02 Journal writer.
5. Only after that writer passes exact-head structural and real-output tests may semantic admission be designed/implemented. Scorecard remains disabled until semantic admission is separately validated.

No writer implementation is authorized by this document alone.

## 2. Schema identity and run binding

- Journal schema: `hes.replay_journal.v2`.
- Validator identity: `hes.replay_journal_validator.v2`.
- Every run manifest must declare the exact schema, validator contract version, run ID, adapter ID/version, adapter configuration digest, ordered selected-row manifest digest, source timestamp contract, and one ordered gate manifest.
- `RUN_STARTED` binds the canonical hash of the complete run manifest. `RUN_COMPLETED` reconciles occurrence, candidate, gate, entry, terminal and integrity-root counts.
- The Journal is append-only. No silent repair, deduplication, truncation, compaction, or mutation of source events is allowed.
- V1 readers reject v2 records and v2 readers reject v1 records. No implicit upgrade/downgrade.

## 3. Occurrence lifecycle — coverage exists before strategy branches

V2 adds two first-class record types:

### 3.1 `OCCURRENCE_OBSERVED`

Exactly one record for every row in the frozen selected-decision-row sequence, assigned **before** strategy, diagnostic, candidate, overlap, or outcome branches can discard it.

Required fields:
- `occurrence_key`: deterministic run-scoped key derived only from run ID, adapter ID/version, decision-candle ID and zero-based ordinal from the immutable selected-row manifest.
- `evaluation_ordinal`: exact zero-based position in that manifest.
- `decision_candle_id` and decision candle close timestamp.
- `selection_manifest_sha256`, source dataset/manifest digest, split ID/role, and adapter/configuration identity.
- Snapshot/window evidence references actually supplied to the adapter; do not label a source-window digest as a canonical cross-family Snapshot ID unless the Snapshot contract independently proves it.
- `candidate_event_id`: null until a candidate genuinely exists. A fake candidate ID is forbidden.

The occurrence key is a coverage/linkage identity only. It is never a market-structure ID, structural-opportunity ID, or cross-hypothesis opportunity identity.

### 3.2 `OCCURRENCE_FINALIZED`

Exactly one terminal occurrence disposition, linked by `occurrence_key`, after all source checks that actually execute:

- `NO_TRADE`
- `REJECTED`
- `DATA_EXCLUDED`
- `CANDIDATE_EMITTED`
- `CENSORED`
- `ERROR`

The record includes the original source event type/reason, phase, and explicit decision authority. For the current replay adapters, authority is exactly `ADAPTER_REPLAY_SIMULATION`; Mother state is exactly `NOT_PRESENT`. It must not be described as a Mother decision or exchange fill.

Every selected occurrence must reconcile to one and only one finalization. Pre-candidate NO_TRADE/REJECTED/DATA_EXCLUDED rows remain first-class coverage and do not require a fabricated candidate lifecycle. A `CANDIDATE_EMITTED` occurrence must link to exactly one real candidate event; all other dispositions must not link to a candidate unless the source adapter's frozen mapping explicitly permits it.

## 4. Gate manifest and trace semantics

The run manifest declares one ordered gate/check manifest for the exact adapter ID, adapter version and configuration digest. Range and Wave02 have separate manifests. Do not combine their check vocabularies or invent shared Mother/Confirmation/News/Risk gates.

Each manifest entry freezes:
- stable `check_id`, `check_version`, ordinal;
- provenance namespace: `STRATEGY_LOCAL_CHECK` or `ADAPTER_EXECUTION_CHECK`;
- source function and source version;
- expected trace contract/version and evidence-input digest rules;
- whether the check is unconditional or branch-conditional, with the branch predicate identifier where conditional.

Every occurrence must reconcile against every manifest entry in manifest order. A check row is one of:

- `PASS` or `FAIL`: only when the source trace proves that exact check executed and supplies the corresponding result.
- `NOT_EVALUATED`: only when the source execution path proves the check was skipped. It requires a stable reason, such as `SHORT_CIRCUITED_BY:<check_id>` or `BRANCH_NOT_ENTERED:<branch_id>`, plus a source trace reference proving the path.
- `NOT_APPLICABLE`: only for a manifest entry explicitly declared conditional and when its frozen branch predicate proves it was inapplicable. This is not a synonym for missing trace.
- `ERROR`: only when the source check actually raised/returned an error and the source trace records it.

No final candidate/disposition may be used to infer PASS. Missing trace, unknown check ID/version, duplicate check row, reordered check row, unsupported status, or unexplained NOT_EVALUATED blocks validation. Trace short-circuit order is preserved; no later check may be represented as evaluated when source execution stopped earlier.

Gate/check rows are keyed by `occurrence_key`, not candidate ID, so pre-candidate occurrences receive complete gate coverage too. Candidate lifecycle rows may link to the same occurrence but do not own a second copy of the gate trace.

## 5. Candidate and simulated-entry linkage

- `CANDIDATE_OBSERVED` exists only when the adapter genuinely emits a candidate and must link to exactly one `OCCURRENCE_OBSERVED` by occurrence key.
- Existing candidate IDs remain adapter-local IDs. They are not promoted to structural opportunity IDs.
- Existing replay `ENTRY` is a simulation event. V2 maps it only to explicitly simulated lifecycle records with `decision_authority=ADAPTER_REPLAY_SIMULATION`, `mother_decision=NOT_PRESENT`, and `exchange_fill=NOT_PRESENT`.
- No Mother `DECISION_FINALIZED`, Confirmation approval, News veto, central Risk Gate result, exchange authorization, or exchange fill may be synthesized.
- A candidate may have zero or one simulated entry according to the source adapter's frozen lifecycle. A resolved outcome is not score-admissible merely because the structural chain is valid.

## 6. Censor vocabulary and timestamp contract

### 6.1 Censor reasons

V2 preserves both:
- `canonical_censor_class`: `SPLIT_BOUNDARY`, `DATA_END`, `INVALID_FUTURE_DATA`, or `OTHER`;
- `source_censor_reason`: exact original adapter reason, source namespace/version, and source evidence reference.

A combined or ambiguous source reason (including `SPLIT_OR_DATA_END_BEFORE_RESOLUTION`) maps only to `OTHER` unless authoritative source evidence resolves the distinction. The original reason must remain losslessly attached. Any unresolved censor reason is excluded from resolved-outcome admission. No scorecard may infer split-vs-data-end from timestamps after the fact.

### 6.2 Timestamp units and precision

The current Range/Wave02 replay event contract supplies integer Unix epoch **seconds**. The v2 source timestamp contract must declare this exact unit and precision per adapter/version.

- Source event time conversion is permitted only as exact integer multiplication by 1000; no float conversion, rounding, wall-clock substitution, or inferred sub-second precision.
- Converted event times must be multiples of 1000 and preserve the original source seconds in provenance.
- `recorded_at_ms` is the actual append-time UTC clock value captured by the writer; it is not a substitute for source event time. The writer must use an injectable clock in tests and enforce nondecreasing append times.
- If source timestamps are absent, mixed-unit, non-integer, or inconsistent with the declared contract, the occurrence is rejected/excluded with an explicit error; the writer must not guess.

## 7. Identity and provenance rules

- The occurrence key is run-scoped and stable only within the exact selection manifest and adapter version.
- Structural market/opportunity anchors remain `UNRESOLVED` unless an independent versioned anchor resolver supplies evidence. Never infer them from occurrence key, candidate ID, window hash, outcome, or filename.
- Family, regime/policy, hypothesis/variant, multiple-testing family, dataset, split, source and adapter provenance must be copied from verified immutable manifests. Missing or conflicting values remain UNKNOWN/UNRESOLVED and block the affected partition.
- A source window digest is not automatically a canonical Snapshot ID.
- No caller-supplied boolean can certify semantic gate approval, verified costs, Mother authority, or exchange execution.

## 8. Required structural reconciliation

The v2 validator must fail closed unless all of the following reconcile:

1. Exactly one `RUN_STARTED` first and one `RUN_COMPLETED` last; exact manifest hash binding.
2. Occurrence keys are unique; ordinals are contiguous and match the frozen ordered selection manifest; one observation and one finalization per selected row; no missing, extra, duplicate or reordered occurrence.
3. Every gate manifest entry has exactly one status row per occurrence, in exact order and version; each NOT_EVALUATED/NOT_APPLICABLE status has source-backed justification.
4. Candidate events link one-to-one to real candidate-emitted occurrences; no candidate ID is required for pre-candidate occurrences.
5. Candidate/entry/terminal cardinality and chronology reconcile independently of occurrence coverage.
6. Simulated entry authority is explicit and cannot be mistaken for Mother or exchange authority.
7. Censor source reason is preserved losslessly and timestamp conversion matches the declared source unit/precision.
8. All record payloads, manifest bindings and provenance references are hash-bound; sequence and hash chain are deterministic and idempotent.
9. Completion counts reconcile to actual occurrence, candidate, gate, simulated-entry, censor, error and terminal records.

The validator reports scope `STRUCTURAL_JOURNAL_V2_ONLY` and an explicit `not_certified` list. It does not certify semantic gate evidence, anchor equivalence, cost verification, statistical eligibility, or strategy performance.

## 9. Adversarial acceptance suite — mandatory before Writer

The following hostile cases are release-blocking tests for the v2 validator/contract. Tests must mutate a valid sealed fixture, reseal it where necessary, and prove the intended invariant rejects the artifact with a stable reason code. A hash failure alone is not sufficient when the test is intended to exercise a semantic/structural invariant.

| Area | Adversarial mutation | Required result |
|---|---|---|
| Coverage | Remove a pre-candidate NO_TRADE occurrence | Reject missing occurrence |
| Coverage | Duplicate an occurrence key with a different candidate ID | Reject duplicate occurrence |
| Coverage | Skip or reorder an evaluation ordinal | Reject selection/ordinal mismatch |
| Coverage | Add an occurrence not in selected-row manifest | Reject extra occurrence |
| Candidate | Mint a candidate ID for a pre-candidate NO_TRADE | Reject false candidate linkage |
| Candidate | Candidate references another occurrence | Reject cross-occurrence linkage |
| Gate manifest | Remove one gate row from one occurrence | Reject incomplete gate coverage |
| Gate manifest | Duplicate, reorder, or change check version | Reject gate identity/order/version mismatch |
| Gate trace | Claim PASS for a check absent from source trace | Reject fabricated PASS |
| Gate trace | Mark skipped check PASS after short circuit | Reject impossible evaluated status |
| Gate trace | Mark NOT_EVALUATED without source-backed short-circuit reason | Reject unsupported skip |
| Gate trace | Use NOT_APPLICABLE for unconditional check | Reject invalid applicability |
| Gate trace | Inject unknown namespace/check ID | Reject unknown gate provenance |
| Authority | Convert adapter ENTRY to Mother authorization | Reject authority escalation |
| Authority | Claim exchange fill for replay-only event | Reject simulated/fill conflation |
| Censor | Map combined split/data-end reason to SPLIT_BOUNDARY without evidence | Reject lossy censor mapping |
| Timestamp | Multiply milliseconds as seconds or seconds as milliseconds | Reject unit mismatch |
| Timestamp | Use float, fractional second, negative or wall-clock event time | Reject timestamp contract violation |
| Identity | Promote occurrence key/candidate ID to structural opportunity ID | Reject identity promotion |
| Provenance | Swap dataset/split/adapter manifest after event generation | Reject provenance/hash mismatch |
| Integrity | Tamper payload, previous hash, sequence, or manifest digest | Reject chain/binding failure |
| Replay | Replay identical source trace twice | Idempotent result; no duplicate occurrence/gate rows |
| Differential | Enable trace and change adapter disposition/output | Reject trace-on/off behavioral mismatch |
| Isolation | Add synthetic Mother/Confirmation/News/Risk records | Reject unsupported source authority |

The suite must also include property/parameterized coverage for every Range and Wave02 manifest entry and every real short-circuit branch observed in source fixtures. Do not claim "all gates covered" from a hand-picked subset.

## 10. Explicit non-goals and activation locks

This contract does not implement the writer, semantic admission, scorecard, scheduler, or any production process. It does not alter strategy thresholds, candidate behavior, Mother, Confirmation, News, Risk Gate, costs, or execution policy.

Until the shared Writer is implemented and independently validated:
- Semantic Admission: **OFF**
- Scorecard: **OFF**
- Scheduler/worker: **OFF**
- Production Journal append: **OFF**

No merge, deployment, VPS change, Paper/Live activation, orders, capital mutation, or 2025 dataset access is authorized. PR #750 remains Draft/Open/Unmerged.
