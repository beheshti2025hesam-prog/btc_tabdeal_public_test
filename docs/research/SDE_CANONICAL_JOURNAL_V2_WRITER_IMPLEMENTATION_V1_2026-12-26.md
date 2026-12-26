# SDE Canonical Replay Journal v2 Writer — implementation note

Date: 2026-12-26  
Status: Draft implementation on stacked PR #772, based on PR #750.  
Scope: research-only persistence; no Mother or trading authority.

## Reuse and compatibility

The existing append-only `ReplayJournalWriterV1` implementation from PR #740 is retained in its existing module and its v1 API/tests remain unchanged. The same module now adds `ReplayJournalWriterV2`, using shared JSONL append/fsync and parent-directory fsync primitives. This avoids a second writer module and keeps the established v1 writer available to its current callers.

## Branch integration boundary

PR #772 is based on the SDE research branch (PR #750), while PR #740 is based on an older sibling integration branch. To avoid a second writer module, this branch carries the existing `ReplayJournalWriterV1` API in the same module path and extends that module with `ReplayJournalWriterV2`. The v1 class/API is retained; the only durability hardening to its shared file-creation path is parent-directory fsync. Do not integrate the two PRs as independent writer additions: if PR #740's non-writer changes are later retained, reconcile its writer file against this single combined module rather than adding a second implementation.

## v2 input contract

The v2 writer is now wired into `run_historical_replay` for the SDE Wave02 and Blackbox Range adapters when `write_journal_v2=True`. The shared research replay script explicitly enables source tracing and this persistence path for each SDE and Range run. Each chronological split gets its own immutable Journal v2 file because the selection-manifest digest is split-specific. The v2 writer requires a frozen run manifest containing the exact ordered selected-occurrence list, adapter identity, selection-manifest digest, and ordered Journal v2 gate manifest. For each occurrence it receives the adapter event, the actual source trace events, and the adapter's source gate manifest.

Before writing any occurrence records, the writer:
- binds the occurrence key to run ID, adapter ID/version, decision candle ID and evaluation ordinal;
- confirms the occurrence and selection digest are declared by the frozen run manifest;
- re-runs `reconcile_source_events` against the supplied source events and source gate manifest;
- compares the reconciled gate manifest to the frozen Journal v2 gate manifest, including MANY loop identity/order;
- rejects unsupported source dispositions and incomplete candidate/censor metadata before appending occurrence records.

The persisted lifecycle is `OCCURRENCE_OBSERVED`, every reconciled `GATE_EVALUATED` row (including source-backed `NOT_EVALUATED` / `NOT_APPLICABLE`), optional `CANDIDATE_OBSERVED`, and `OCCURRENCE_FINALIZED`. Candidate lifecycles additionally persist `ENTRY_SIMULATED` and exactly one `EXIT_RESOLVED` or `CENSORED` terminal source event. Censor records require an explicit adapter-supplied canonical censor class and source reason. Every gate record retains source trace references, source evaluation ordinals, evidence digests, source timestamps, and provenance.

## Bounded-run preflight correction (SDE manifest v22)

The first authorized 2021-2023 execution exposed a real source-evidence gap at the initial regime warmup: REGIME_BEAR_CLASSIFIER was correctly not called before REGIME_WINDOW_WARMUP passed, but the trace had no explicit absence proof for that skipped classifier. The reconciler therefore failed closed with RECONCILIATION_BRANCH_WITNESS_MISSING before any occurrence was persisted. Manifest v22 now binds that gate to the actual warmup predicate as an applicability controller, and the labeler emits an evidence-digested APPLICABILITY_DECIDED witness on warmup failure. The warmed-up BULL_CLASSIFIER_FAILED branch remains unchanged. A regression now reconciles the complete regime source trace and verifies the expected NOT_EVALUATED / NOT_APPLICABLE statuses.

The independent Journal v2 validator also requires every CANDIDATE_EMITTED occurrence to contain exactly one ENTRY_SIMULATED record and exactly one terminal EXIT_RESOLVED or CENSORED record. Missing lifecycle rows are rejected even if the remaining hash chain is internally recomputed; non-candidate occurrences must not carry lifecycle rows.

Journal v2 durability is checkpointed once per complete occurrence rather than once per individual gate row: all rows for the occurrence are appended in sequence and then the file descriptor is fsynced. The completed-run seal is independently fsynced. If a crash interrupts an occurrence before its checkpoint, the unsealed run is not resumable and read-back rejects it; previously checkpointed occurrences remain durable. This avoids a filesystem journal commit for every gate row while retaining fail-closed crash semantics.

Independent read-back uses a disk-backed JSONL record sequence: a compact list of byte offsets plus lazy one-record decoding for iteration, first/last access and validator slices. It does not retain a second decoded copy of the complete Journal. Independent read-back streams JSONL records line by line rather than holding a full raw-file byte buffer and a second split-lines copy. After the writer has sealed and validated the in-memory chain, the replay integration releases its in-memory record objects before the independent on-disk read-back. This controls peak memory on multi-hundred-megabyte journals without weakening full-record/hash validation. The replay now also completes the event-chain serialization and releases the produced/occurrence/lifecycle event graph before starting Journal read-back; only the serialized event-ledger bytes and compact validation descriptors remain live.

SDE Wave02 manifest v23 also closes the BULL/BEAR compression short-circuit evidence gap: when the compression reference loop is incomplete, downstream hypothesis-selection, quote-volume, breakout and breakdown gates receive explicit applicability proof controlled by the source REFERENCE_WINDOWS_COMPLETE=FAIL witness. The adapter emits this proof only after that predicate, preserving the manifest's source-flow chronology.

## Durability and completion

- New run files use exclusive creation, no-follow where supported, and restrictive file permissions.
- The containing directory is fsynced after file creation.
- Each complete JSONL record is written with a short-write loop and fsynced before the writer advances its in-memory sequence.
- Each record is linked to the prior record by SHA-256; payload and record hashes use the Journal v2 canonical JSON contract.
- `RUN_COMPLETED` is sealed and checked by the independent `validate_journal_v2` before it is appended.
- `read_back_validate` reads the persisted bytes and validates the stored records independently; a missing final newline or malformed JSON is rejected.
- An interrupted run remains incomplete. The writer does not synthesize a completion record, overwrite an existing path, or automatically resume a partially written run. A previously completed split file may be reused only after independent read-back validation against the exact reconstructed run manifest; an incomplete or mismatched file fails closed.

## Explicit non-authority

The finalization records identify the source disposition as `ADAPTER_REPLAY_SIMULATION` and `mother_decision=NOT_PRESENT`. This writer does not call Mother, Confirmation, News, Risk, Paper, Live, exchange, or order APIs. It does not promote research evidence into canonical performance memory.

## Current limitations

This implementation persists occurrence/gate evidence and source candidate lifecycle facts (simulated entry and resolved/censored terminal event). It does not independently certify entry/exit price semantics, structural opportunity equivalence, target-market costs, outcome validity, statistical eligibility, or strategy performance. Those remain separate acceptance gates. Censored events require an explicit source reason and canonical censor class; the writer does not infer either.

## Verification required

The stacked PR must pass exact-head full-repository CI, the new writer v2 tests, independent persisted read-back validation, tamper rejection, incomplete-run detection, and the existing v1 writer regression tests. No merge to main, deployment, Paper/Live activation, orders, or access to protected 2025 data is authorized by this implementation.
