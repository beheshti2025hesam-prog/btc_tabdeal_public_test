# IMR-02 Journal Artifact

Full deterministic JSONL journal retained on VPS: `/opt/hes-trade-agent/.worktrees/imr-01-research-20261206/research/imr_02/imr_02_decision_journal.jsonl`

- Records: 2880
- SHA-256: `bc868de65f91b8fedb14babd4d44da1be84bf0182a2caf8c465bfa46afdd25be`
- Idempotency: second run appended 0 and matched all 2,880 event IDs.
- Rebuild: `python scripts/run_imr_02_research.py` from the IMR research worktree, using the frozen dataset at the path recorded in the manifest.
