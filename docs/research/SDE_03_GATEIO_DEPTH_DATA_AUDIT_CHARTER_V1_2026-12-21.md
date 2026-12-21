# SDE-03 — Gate.io Spot BTC_USDT depth-data audit (research only)

## Purpose

Determine whether Gate.io historical `spot/orderbooks` event logs and `spot/orderbooks_slice` snapshots can support a reproducible depth/OFI research dataset. This phase is data-contract validation only: no alpha hypothesis, signal scoring, threshold selection, strategy tuning, Paper activation, Mother integration, or execution authority.

## Officially documented contract

Gate's historical-data documentation states that Spot order-book files are hourly, begin with a full-depth `set` snapshot, and then contain updates merged in 100 ms. Fields are `timestamp, side, action, price, amount, begin-id, merged=count`; side 1=sell and 2=buy; action is `set`, `take`, or `make`. Depth snapshots are separately downloadable hourly. The official page says the archive starts in August 2021. These facts do not fully specify how `take` maps to the resting side, how `begin-id` and `merged` delimit sequence ranges, or how snapshot `id/current/update` fields relate to event IDs.

## Frozen audit protocol

- Audit one representative BTC_USDT UTC hour in August 2021 and April 2022, plus two adjacent hours in December 2024; no full-history download.
- Preserve source bytes and SHA-256; parse exact source fields and report malformed rows, action/side counts, amount sign anomalies, timestamp unit, duplicate/backstep rates for snapshot fields.
- Replay the documented side convention as resting-book side: `make` adds and `take` subtracts at the same side/price; compare the reconstructed top-20 asks/bids with snapshots.
- Use event `begin-id` and `merged` to derive an event's terminal ID (`begin-id + merged - 1`) and compare to snapshot IDs only where the data supports that interpretation. The replay implementation is deliberately explicit and test-covered; do not silently infer semantics from timestamps.
- Sample at most 130 evenly spaced snapshots per hour for this audit. Report exact full-top-20 matches and per-level price/quantity agreement separately.
- Timestamp normalization: epoch seconds vs milliseconds is determined by magnitude only; preserve raw values and never mix normalized and raw units.

## Preliminary evidence / current gate

- 2021-08 sample: 3,496 snapshots; 130/130 sampled top-20 snapshots reconstructed exactly under same-side `make`/`take` semantics and event-ID alignment.
- 2022-04 sample: 3,486 snapshots; 129/130 exact; all 2,600 top-20 price levels matched and 99.98% of price/quantity levels matched. One sample has a quantity mismatch and requires investigation; do not claim perfect reconstruction.
- 2024-12 sample: 3,274 snapshots; only 2/130 exact; top-20 price-level agreement 52.98% and price/quantity agreement 50.17%, with major initial `set` versus first snapshot quantity/level differences. Snapshot `current/update` are milliseconds, while earlier samples are seconds. The 2024 mismatch is a hard compatibility blocker, not a result to average away.
- Snapshot IDs and update timestamps can repeat or step backward; deduplication and ordering must be explicit and source-preserving.

## Decision

**Partial validation only.** A compact, reproducible depth research dataset is not yet approved. Exact sampled replay results and source hashes are in `reports/research/SDE_03_GATEIO_DEPTH_AUDIT_V1_2026-12-21.json`. The 2021/2022 samples support the documented side-as-resting-book interpretation when ordered by event IDs, but 2024 format/semantic compatibility is unresolved. No OFI/CVD/absorption scoring is authorized until the 2024 mismatch is diagnosed, multi-hour continuity is tested, and a versioned normalizer/reconstructor passes deterministic tests.

## Safety boundaries

Research only. No service/timer changes, no live feed changes, no Paper or Mother activation, no deployment, no merge to main, no exchange orders, and no bulk download. Preserve the existing dashboard baseline and all production workspaces untouched.

## 2024 compatibility follow-up gate

The second-date and adjacent-hour audit is recorded in `reports/research/SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1_2026-12-21.json`. Across 2024-12-01 and 2024-12-15, the event/snapshot replay remains materially inconsistent; initial `set` versus first snapshot top-20 levels also disagree. A limited sensitivity check of event-ID/current/update alignment and same-side/opposite-side `take` did not reconcile the data. The root cause is **unresolved**. Quarantine the 2024 depth archive for OFI/CVD/absorption research until a versioned, independently verified compatibility explanation is established. This follow-up does not authorize strategy scoring or change any production authority.
