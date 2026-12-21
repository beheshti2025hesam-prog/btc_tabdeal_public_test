# SDE-05 Reproduction Guide V1

## Scope

Research-only 4h CUSUM drift event with a lagged executed-funding crowding veto and volatility-scaled triple barrier. This guide reproduces the 2023–2024 discovery dataset and one-time discovery screen only. It does not activate Mother, Paper, or execution.

## Frozen identities

- Preregistration SHA-256: d03b5a8ed1c58fe37be7c091810e0d5b88b1ce7340ae7b670371f06c3bafa0ac
- Development normalized-data manifest SHA-256: bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a
- Data period: 2023-01-01 through 2024-12-31 UTC only.
- Historical 2025–2026 data must not be used by SDE-05.

## 1. Build the 2023–2024-only data slice

The source root must contain the already-verified SDE-04 Gate.io raw archives and their manifests. The SDE-05 collector copies only the 24 months from 2023-01 through 2024-12, verifies every source and copied archive SHA-256, includes only the applicable 1m gap-diagnostic archives, and invokes the shared normalizer.

    python3 scripts/collect_sde05_development_data_v1.py

The default source is /tmp/hes-sde04-funding-data-v1 and output is /tmp/hes-sde05-development-data-v1. Existing non-empty output roots are refused; use a fresh path for a new collection.

The frozen evidence is under evidence/sde05_development_2023_2024/. Raw archives and normalized CSVs remain outside Git. The runner verifies exactly 73 raw archive files, the committed raw/mark/gap manifests, the normalized manifest, row counts, file boundaries, and the 2023–2024-only time range.

## 2. Research-only dependencies and tests

    python3 -m pip install -r requirements-research-sde04.txt
    python3 -m pytest -q tests/research/test_sde05_cusum_funding_context_v1.py

## 3. One-time development screen

Only after the preregistration, data-freeze record, strategy module, and runner are committed:

    python3 scripts/run_sde05_cusum_funding_context_v1.py --data-dir /tmp/hes-sde05-development-data-v1/normalized --raw-dir /tmp/hes-sde05-development-data-v1

The runner refuses to overwrite an existing report directory. It verifies the frozen preregistration and data manifest before scoring, uses the shared HES-R3 simulator at 1x research leverage, runs 19/32/40 bps sensitivities, and writes hash-chained decision/outcome journals.

## 4. Holdout rules

The runner reads only the 2023–2024 development slice. Historical 2025–2026 is not scored. Prospective validation begins 2026-12-22; final untouched OOS begins 2027-07-01. The prospective periods cannot be shifted or extended after outcomes are observed. A development pass is only permission to collect prospective shadow evidence, never strategy acceptance.

Exact Tabdeal costs remain UNVERIFIED. Stress assumptions alone cannot produce a net-performance eligibility claim.
