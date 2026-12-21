# SDE-03 depth data audit — result summary

**Decision: PARTIAL VALIDATION; not approved for OFI scoring.**

| UTC sample | Event rows | Snapshot rows | Sampled top-20 exact | Price levels exact | Price + quantity exact | Status |
|---|---:|---:|---:|---:|---:|---|
| 2021-08-01 00:00 | 497,333 | 3,496 | 130/130 | 100.00% | 100.00% | Pass sample |
| 2022-04-01 00:00 | 270,630 | 3,486 | 129/130 | 100.00% | 99.98% | Partial; 1 quantity mismatch |
| 2024-12-01 00:00 | 623,285 | 3,274 | 2/130 | 52.98% | 50.17% | Fail; compatibility blocker |
| 2024-12-01 01:00 | 692,246 | 3,265 | 4/130 | 60.87% | 58.33% | Fail; adjacent hour confirms blocker |

- Source data was fetched from Gate.io's public historical Spot archive; four one-hour samples only, including two adjacent 2024 hours. No full-history download.
- 2021 and 2022 use epoch-second snapshot timestamps; 2024 uses epoch-millisecond snapshot timestamps. Event timestamps remain epoch seconds in these samples.
- Snapshot `current`, `update`, and `id` contain duplicates/backsteps; they must not be blindly treated as a monotonic event cursor.
- Strong reconstruction for 2021/2022 required ordering by snapshot/event IDs, using terminal event ID `begin-id + merged - 1`, and applying `make`/`take` on the same side (1=sell/asks, 2=buy/bids). This is consistent with Gate's documented side field.
- 2024 is materially inconsistent: the event file's initial `set` book and corresponding first depth snapshot disagree, and ID/timestamp behaviour changes. The root cause is not yet established. Do not paper over this by averaging results or silently switching conventions.
- Reusable read-only audit: `scripts/audit_gateio_orderbook_depth_v1.py`; deterministic contract tests: `tests/strategy/test_sde03_depth_audit_contract_v1.py`.
- Machine-readable metrics, source filenames and SHA-256 hashes: `reports/research/SDE_03_GATEIO_DEPTH_AUDIT_V1_2026-12-21.json` and adjacent `.sha256`.

## Next safe dependency

Before any feature construction, investigate the 2024 schema/semantic break: compare first `set` records against the first snapshot; determine whether the `id` is a base snapshot ID, whether a second schema version exists, and whether event and snapshot endpoints use aligned snapshots. Then validate adjacent-hour continuity and a second 2024 date. If the archive cannot be reconciled, quarantine the affected period and do not claim full-period OFI coverage.

No OFI/CVD/absorption scoring, strategy promotion, Mother integration, Paper activation, service/timer changes, deployment, merge to main, or exchange orders were performed.

## 2024 compatibility follow-up — second date and semantics sensitivity

A second date (2024-12-15) was downloaded as two adjacent one-hour samples. The original 2024-12-01 adjacent pair was re-audited with the same frozen 130-snapshot baseline. Results:

| UTC sample | Event rows | Snapshot rows | Exact top-20 | Price levels | Price + quantity |
|---|---:|---:|---:|---:|---:|
| 2024-12-01 00:00 | 623,285 | 3,274 | 2/130 | 52.98% | 50.17% |
| 2024-12-01 01:00 | 692,246 | 3,265 | 4/130 | 60.87% | 58.33% |
| 2024-12-15 00:00 | 353,451 | 3,266 | 1/130 | 16.29% | 13.12% |
| 2024-12-15 01:00 | 407,287 | 3,263 | 0/130 | 15.19% | 11.62% |

- Initial `set` versus first `orderbooks_slice` top-20 comparison was also inconsistent: 2024-12-01 matched only 15/40 price levels (14/40 price+quantity); 2024-12-15 matched 3/40 (1/40) in both sampled hours.
- Snapshot `id` continued to show duplicates and backsteps: 2024-12-15 had 221/54 and 208/51 respectively in the two hours. Snapshot `current`/`update` were milliseconds while event timestamps were seconds.
- A 30-snapshot sensitivity check tested event-ID, `current`, and `update` alignment, each with same-side and opposite-side `take`. Same-side/event-ID was best among these tested variants; opposite-side `take` was substantially worse. Timestamp alignment did not reconcile the streams. This is diagnostic only, not a new selected convention.
- **Root cause remains unresolved.** The 2024 archive is quarantined for order-flow features; no OFI/CVD/absorption scoring or strategy use is approved.
- Reproduction: `scripts/diagnose_gateio_depth_2024_compat_v1.py`; machine-readable results and source hashes: `reports/research/SDE_03_GATEIO_2024_COMPAT_DIAGNOSTIC_V1_2026-12-21.json` plus SHA-256 sidecar.
- Priority note: this is a bounded data-integrity finding, not a reason to expand strategy research or displace the P0 release critical path in Master Checkpoint #672.
