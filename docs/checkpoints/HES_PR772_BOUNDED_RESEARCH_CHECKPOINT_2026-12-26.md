# HES PR #772 bounded research checkpoint — 2026-12-26

## Execution attempt 1: stopped as incomplete

- Scope requested: Gate.io BTC_USDT closed candles, bounded to the authorized 2021–2023 prefix; minimum support 20; Range stride 4.
- The SDE Journal v2 file began growing, but throughput was dominated by an fsync after every individual JSONL record. The process repeatedly waited in the filesystem journal commit path (jbd2_log_wait_commit, process state D).
- At stop, the SDE journal contained approximately 119k records / 183 MB and only early development-period events. No completed run seal, report reconciliation, or Range completion was produced.
- The process was stopped deliberately. The partial journal is retained at /tmp/hes-shared-replay-75isl09t/outputs/sde/journal_v2/ as diagnostic evidence only. It is incomplete, must not be resumed, and must not be treated as a research result.

## Corrective change

Journal v2 now appends all rows for one reconciled occurrence and performs one file fsync at the occurrence boundary. The completed-run seal remains independently fsynced. A crash before an occurrence checkpoint leaves an unsealed, non-resumable run; independent read-back still rejects incomplete runs. Existing v1 writer durability behavior is unchanged.

A regression test asserts one fsync per occurrence and a second fsync for the completion seal. This change addresses the measured I/O bottleneck without weakening the fail-closed incomplete-run contract.

## Next action

1. Complete the full tests/research suite.
2. Commit and push the durability optimization to PR #772; require exact-head CI green.
3. Re-run the bounded 2021–2023 research on the updated PR head.
4. Only after successful completion, independently validate SDE and Range Journal v2 read-back, report-to-journal roots, occurrence/gate coverage, and candidate lifecycle coverage.
5. Keep economic/cost and out-of-sample validation separate. No profitability or strategy-readiness claim is permitted at this stage.

No merge, deployment, Paper/Live activation, live orders, or protected 2025 data access occurred.
