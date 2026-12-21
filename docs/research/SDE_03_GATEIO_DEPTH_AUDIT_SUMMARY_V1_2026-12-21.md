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
