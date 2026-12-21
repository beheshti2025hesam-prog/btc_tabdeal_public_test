# SDE-04 Reproduction Guide V1

## Scope and safety

This is an isolated, read-only research experiment for Gate.io USDT perpetual BTC_USDT. It does not connect to a private account, place orders, activate Paper, alter Mother/Risk Gate, or authorize deployment. Raw market archives stay outside Git.

## 1. Collect and normalize the frozen dataset

From the repository root, run:

    python3 scripts/collect_sde04_funding_data_v1.py --root /tmp/hes-sde04-funding-data-v1 --start-month 202301 --end-month 202611 --crosscheck-file evidence/sde04_funding_crowding_v1_20261221/funding_archive_crosscheck.csv

For a previously downloaded dataset, add --reuse-existing. The collector stores official monthly raw archives in raw/, writes SHA-256 manifests, aggregates official mark-price ticks to 5m OHLC, and writes normalized files to normalized/. The five 1m gap-month archives are diagnostic only. The collector does not interpolate, forward-fill, or reconstruct missing 5m prices.

Expected normalized inputs:

- futures_5m.csv
- mark_5m.csv
- funding_applies.csv

Expected compact provenance:

- raw_manifest.json
- mark_manifest.json
- gap_repair_manifest.json
- data_audit.json

## 2. Install research-only dependencies

    python3 -m pip install -r requirements-research-sde04.txt

No project-wide or production dependency is changed.

## 3. Run focused tests

    python3 -m pytest -q tests/research/test_sde04_funding_crowding_v1.py

## 4. Run the preregistered evaluation

Only after the preregistration document is committed and its SHA-256 is frozen:

    python3 scripts/run_sde04_funding_crowding_v1.py --data-dir /tmp/hes-sde04-funding-data-v1/normalized --raw-dir /tmp/hes-sde04-funding-data-v1

The runner verifies all raw archive hashes before scoring, refuses to overwrite an existing output directory, evaluates TRAIN/VALIDATION/OOS once at the three frozen cost sensitivities, and writes hash-chained decision/outcome journals plus a report. A fresh output directory is required for every new preregistered experiment; never reuse an existing OOS result as development data.

## 5. Frozen rules

The exact entry, funding z-score, price-return, ATR, stop/target, holding period, cost assumptions, split boundaries, censoring, and acceptance criteria are defined only by:

docs/research/SDE04_FUNDING_CROWDING_PREREGISTRATION_V1_2026-12-21.md

Do not tune or relax them after seeing validation or OOS results.
