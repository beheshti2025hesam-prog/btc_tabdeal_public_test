# SDE-06A Data Freeze Record V1 — 2026-12-21

- Final audit preregistration SHA-256: 0da4e11f33a2c456502931a2d7b23789163178689c39876773e0b0774172787b.
- Normalized-data manifest SHA-256: bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a.
- Primary futures 5m file SHA-256: 782e7c8a42370f835213069d0e190a227adaf432350fb470c7809fec9ab781c7.
- Rows: 210,527. First timestamp: 2023-01-01 00:00:00 UTC. Last timestamp: 2024-12-31 23:55:00 UTC.
- The analysis reads only futures_5m.csv. It does not read mark-price data, funding events, SDE-05 trade outcomes, or any 2025–2026 historical rows.
- The source manifest binds the 2023–2024 data slice. Raw monthly archives and normalized CSVs remain outside Git.
- The preflight verified hashes, row count, timestamp boundaries, 5-minute grid alignment and the frozen 2023–2024 period. No activity/volatility profiles were computed before the audit code and preregistration are committed.
- This is a descriptive market-structure audit, not a strategy hypothesis test; no SDE confirmatory hypothesis slot is consumed.
