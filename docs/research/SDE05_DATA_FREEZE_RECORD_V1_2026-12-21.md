# SDE-05 Data Freeze Record V1 — 2026-12-21

- Frozen preregistration SHA-256: d03b5a8ed1c58fe37be7c091810e0d5b88b1ce7340ae7b670371f06c3bafa0ac
- The preregistration was clarified before any scoring to define simultaneous two-sided CUSUM crossings as NO_TRADE and freeze the 0.25% minimum-stop guard; the earlier committed draft hash was superseded before scoring.
- Development normalized-data manifest SHA-256: bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a
- Data period: 2023-01-01 through 2024-12-31 UTC only.
- Official raw archive files verified and copied: 73.
- Normalized files: 210,527 futures 5m rows; 210,517 mark 5m rows; 2,193 executed funding events.
- Common execution/mark rows: 210,517; complete 15m bars: 70,169.
- No 2025 or 2026 historical candle/funding rows are present in the frozen development dataset.
- Raw monthly archives remain outside Git; committed archive manifests bind their SHA-256 hashes.
- No interpolation, forward-fill, or reconstructed 5m rows.
- The inherited SDE-04 audit writer hard-coded the full source period end date; the SDE-05 collector wrapper corrected the slice audit metadata to 2024-12-31 before freezing this manifest. Normalized CSV bytes were not modified by this metadata correction.

This freeze record and its manifest are committed before the SDE-05 development scoring run. No outcomes or candidate counts are included in this data freeze.
