# IMR-01 Journal Artifact

The complete deterministic JSONL decision journal is persisted on the HES VPS at:

`/opt/hes-trade-agent/.worktrees/imr-01-research-20261206/research/imr_01/imr_01_decision_journal.jsonl`

- Records: 2,832 (one per 1h candle; Candidate and NO_TRADE both represented)
- SHA-256: `f7d458c98cc0d8512a2c13f5ca6b38fe2bb35fb84fbae343b24cdae70de73599`
- Idempotency check: second run appended 0 records and recognized all 2,832 as duplicates.
- Rebuild command: `python scripts/run_imr_01_research.py` from the IMR-01 research worktree, with the frozen development dataset available at the path recorded in the dataset manifest.

The journal itself is retained as a VPS research artifact and is not copied into this source branch; the runner, event schema, frozen config, dataset manifest, report, and journal checksum are versioned here.
