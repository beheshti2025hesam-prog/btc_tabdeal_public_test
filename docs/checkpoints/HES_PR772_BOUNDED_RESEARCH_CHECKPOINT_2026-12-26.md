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

## SDE Wave02 manifest v23 correction

The sealed BEAR-VOLATILITY SDE Journal v22 passed independent read-back (411,705 records; 6,569 occurrences; 398,520 gate rows; 15 candidates; 15 resolved lifecycle pairs). Its recovered report bound the exact same integrity root. During the next BULL-VOLATILITY recovery, a real source trace exposed two additional short-circuit cases: (1) regime matched but signal warmup/ATR was not yet ready, so EXPECTED_REGIME needed an explicit applicability witness; (2) compression reference windows were incomplete, so downstream BULL/BEAR hypothesis, quote-volume, breakout and breakdown gates needed explicit NOT_APPLICABLE proof from REFERENCE_WINDOWS_COMPLETE=FAIL.

Manifest v23 now binds those downstream gates to the reference-window completion controller through versioned ANY applicability expressions. The adapter emits the source applicability witness after the reference-loop failure, preserving source flow chronology. The earlier centralization experiment was rejected because it placed late compression-gate witnesses before earlier adapter predicates; the final fix keeps witnesses at the exact source branch boundary. A real 9-occurrence BULL fixture now reconciles all occurrences, including both warmup and incomplete-reference-loop paths. Focused source/manifest/reconciler tests: 45 passed.

The v22 BEAR report and partial BULL v22 journal are retained as historical diagnostics. They are not the final v23 bounded research result. A fresh complete 2021–2023 run must be generated on the v23 head, with SDE and Range reports and Journal roots independently reconciled.

## Read-back peak-memory follow-up

A fresh v23 SDE attempt sealed its first 6,569-occurrence Journal (398,520 gate rows; 15 candidates), but read-back still peaked around 3.2 GB because the adapter's produced event graph remained referenced while the parsed Journal was resident. The process was stopped before the existing HES learning service was put at risk; the sealed Journal remains diagnostic, without an accepted report. The replay now defers all Journal read-back until after it has built the event ledger chain, cleared the produced/occurrence/lifecycle collections, and released the event graph. It retains only the serialized ledger bytes and small manifest descriptors during read-back. The full research suite passes after this control-flow change.

## Read-back memory correction (v23)

The v23 SDE run sealed a complete Journal (411,704 records; 6,569 occurrences; 398,520 gate rows; 15 candidates), but independent validation still peaked near 3.1 GB because read_back_validate decoded the entire JSONL into a Python list before the validator built its occurrence/gate indexes. The process was stopped before the existing learning service was harmed; the sealed artifact is diagnostic only and no report was accepted.

The read-back path now uses _JsonlRecordSequence: it indexes newline byte offsets and lazily decodes one record for each iteration/access. The validator's repeatable iteration and slice contract is preserved without a second in-memory decoded Journal. A dedicated regression verifies lazy offset-backed access. Full research tests passed before that additional regression was added; full repository CI remains the gate before another bounded run.

## First successful v23 bounded SDE result

With the disk-backed lazy-offset read-back, the isolated BEAR Wave02 run completed and its report was written. Independent read-back succeeded, and the report's Journal root exactly matched the persisted RUN_COMPLETED seal:
- hypothesis: SDE-WAVE02-BEAR-VOLATILITY-01
- Journal: 411,705 records; 6,569 occurrences; 398,520 gate rows; 15 candidates
- integrity root: 724c043e7deb564315aa9e8fbe666cf4ea49442cb5a6fe4730f96e2668333deb
- event ledger: 6,599 events (6,554 NO_TRADE, 15 CANDIDATE, 15 ENTRY, 15 RESOLVED)
- costs_verified=false; performance_eligible=false; Mother decision remains NOT_PRESENT.

The combined wrapper was then stopped as its next SDE hypothesis started and available memory fell below 500 MiB. The BEAR report and complete Journal are valid structural research artifacts; the next hypothesis' partial Journal is diagnostic only. To prevent cumulative memory retention across hypothesis families, the runner now supports isolated --mode sde --sde-hypothesis invocations and --mode range; SDE-only mode inventories only the 4h authorized prefix. These runner changes must pass exact-head CI before the isolated BULL/RANGE and Range-only runs.

## Next action

1. Complete the full tests/research suite with the linear-time validator.
2. Commit and push both performance corrections to PR #772; require exact-head CI green.
3. Re-run the bounded 2021–2023 research on the updated PR head.
4. Only after successful completion, independently validate SDE and Range Journal v2 read-back, report-to-journal roots, occurrence/gate coverage, and candidate lifecycle coverage.
5. Keep economic/cost and out-of-sample validation separate. No profitability or strategy-readiness claim is permitted at this stage.

No merge, deployment, Paper/Live activation, live orders, or protected 2025 data access occurred.
