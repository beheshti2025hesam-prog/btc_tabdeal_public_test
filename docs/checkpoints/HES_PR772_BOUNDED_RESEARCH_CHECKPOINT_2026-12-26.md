# HES PR #772 bounded research checkpoint — 2026-12-26

## Execution attempt 1: stopped as incomplete

- Scope requested: Gate.io BTC_USDT closed candles, bounded to the authorized 2021–2023 prefix; minimum support 20; Range stride 4.
- The SDE Journal v2 file began growing, but throughput was dominated by an fsync after every individual JSONL record. The process repeatedly waited in the filesystem journal commit path (jbd2_log_wait_commit, process state D).
- At stop, the SDE journal contained approximately 119k records / 183 MB and only early development-period events. No completed run seal, report reconciliation, or Range completion was produced.
- The process was stopped deliberately. The partial journal is retained at /tmp/hes-shared-replay-75isl09t/outputs/sde/journal_v2/ as diagnostic evidence only. It is incomplete, must not be resumed, and must not be treated as a research result.

## Corrective change

Journal v2 now appends all rows for one reconciled occurrence and performs one file fsync at the occurrence boundary. The completed-run seal remains independently fsynced. A crash before an occurrence checkpoint leaves an unsealed, non-resumable run; independent read-back still rejects incomplete runs. Existing v1 writer durability behavior is unchanged.

A regression test asserts one fsync per occurrence and a second fsync for the completion seal. This change addresses the measured I/O bottleneck without weakening the fail-closed incomplete-run contract.

## Execution attempt 2: stopped before completion

The occurrence-fsync improvement removed the per-row filesystem commit bottleneck and generated the full SDE journal prefix through 2023-12-31 (approximately 633 MB / 411k records). Before accepting the run, a source audit of the independent validator found repeated full-journal scans inside the per-occurrence loop (including observed/finalized/gate/candidate/lifecycle lookups), making validation quadratic in occurrence count. The process was stopped before the completion seal and before Range output; this journal is also incomplete diagnostic evidence, not a result.

## Second corrective change

The validator now builds occurrence-indexed positions and row groups in one pass, then checks each occurrence using those indexes. This removes repeated whole-journal scans while preserving all chronology, gate, candidate, lifecycle, hash-chain and manifest checks. A 1,200-occurrence regression fixture now validates in approximately 1.6 seconds locally (33 focused writer/validator tests pass).

## Read-back memory correction

The third attempt successfully wrote a sealed SDE Journal v2 for all 6,569 selected 4h occurrences (398,520 gate rows; 15 candidates), but the process exited during independent read-back while the in-memory writer rows and a bulk raw-file/split-lines copy were simultaneously retained. The completed Journal is preserved as an artifact, but no report binding or end-to-end run completion is claimed yet. The independent read-back now streams JSONL lines, and the replay integration releases writer row objects after sealing and before read-back. A regression forbids bulk read_bytes() in read-back.

## Next action

1. Complete the full tests/research suite with the linear-time validator.
2. Commit and push both performance corrections to PR #772; require exact-head CI green.
3. Re-run the bounded 2021–2023 research on the updated PR head.
4. Only after successful completion, independently validate SDE and Range Journal v2 read-back, report-to-journal roots, occurrence/gate coverage, and candidate lifecycle coverage.
5. Keep economic/cost and out-of-sample validation separate. No profitability or strategy-readiness claim is permitted at this stage.

No merge, deployment, Paper/Live activation, live orders, or protected 2025 data access occurred.
