# Pinned shared historical outcome evaluator

`research/historical_candidate_eval_v1.py` is an exact, byte-for-byte vendored copy of the shared HES historical outcome evaluator.

- SHA-256: `d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c`
- Upstream source: `/opt/hes-trade-agent/data/research/historical_candidate_evaluation_2023_2025_validation_v1/source/historical_candidate_eval_v1.py`
- Contract: outcome resolution, STOP_FIRST OHLC handling, explicit cost accounting, and chronological non-overlap.
- This copy is pinned for reproducible isolated research and shared by Wave 01/02. Do not fork or edit its semantics; any change requires a new version, hash, and independent validation.
