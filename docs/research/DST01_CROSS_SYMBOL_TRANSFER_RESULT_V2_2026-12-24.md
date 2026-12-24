# DST-01 Cross-Symbol Transfer — Corrected Result V2

**Result class:** Historical cross-sectional research simulation; not strategy acceptance.  
**Hypothesis:** `DST01-XFER-14ALT-2023-2024-V1`  
**PR:** #764, Draft/Open/Unmerged.  
**Code head:** `3f0a80bf90733403645529b266032417491577f3`.

## Evidence identity

- Original DST-01 preregistration SHA-256: `0f38c35ee21ce3217d83a38a471b0a6a6255f0c89bf72a8c6e635d4248587e45`.
- Transfer preregistration SHA-256: `4abff1bbe3936a876f8865c911ae12bdb88f0e90d922efdb0b3729506d075709`.
- Dataset manifest SHA-256: `da2aadb650885f91c4fe952cd873e0f6175ec4de2ba1f1f44b5e0c7c30a2c804`.
- 14-symbol source-subset SHA-256: `7e13afb526e09d706116efc4996f1201e31ed9d414459bcd619978e966d49595`.
- Corrected aggregate report: `/opt/hes-trade-agent/data/research/dst01_cross_symbol_transfer_v1/cross_symbol_transfer_report_v2.json`.
- Corrected aggregate report SHA-256: `9ba6040eea3afa653f150984ea2e5b66558bf1a6e93feea99b82212ec80c97d5`.
- Monthly diagnostic SHA-256: `361b134cbf6f2917e2040515099ba9772ad3aabff326b15499af73386d864cb8`.

## Replay integrity

- 14 symbols; 61,404 closed 4h rows; 336 compressed monthly source files verified.
- 14/14 per-symbol event ledgers independently verified against their event-chain digest and replay report hash.
- Total ledger events: 61,954.
- Resolved trades: 898 (2023 Development 434; 2024 Exploratory 464).
- Direction count: 507 LONG / 391 SHORT.
- Corrected aggregation reused all 14 existing ledgers idempotently. No replay events or per-symbol ledgers were rewritten.
- The first aggregate V1 report had an all-scope cohort-selection bug (it filtered for a non-existent `ALL_2023_2024` split ID). It remains preserved, hash-valid, and explicitly superseded. V2 binds its `supersedes_report_sha256` to V1; the source event ledgers are unchanged.

## Primary result — assumed 32 bps round-trip cost

| Scope | N | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|
| 2023 Development | 434 | +0.1690 | 1.2170 | [-0.4266, +0.8658] |
| 2024 Exploratory | 464 | +0.3216 | 1.4656 | [-0.2973, +1.2704] |
| Pooled 2023–2024 | 898 | +0.2478 | 1.3379 | [-0.2154, +0.8323] |

Pooled net win rate is 25.06%; the Wilson 95% interval is [22.33%, 27.99%]. Worst resolved net trade: -1.4122 R. The R-series drawdown diagnostic is not a sized portfolio drawdown.

## Cross-symbol breadth (32 bps)

| Symbol | N | Mean net R | Net PF |
|---|---:|---:|---:|
| ADA_USDT | 70 | +0.3790 | 1.4923 |
| ATOM_USDT | 66 | +0.0969 | 1.1306 |
| AVAX_USDT | 62 | +0.7958 | 2.3885 |
| BCH_USDT | 60 | +0.8907 | 2.2485 |
| BNB_USDT | 64 | -0.0786 | 0.9024 |
| DOGE_USDT | 65 | -0.1264 | 0.8410 |
| DOT_USDT | 73 | -0.1581 | 0.7820 |
| ETC_USDT | 63 | -0.1200 | 0.8500 |
| ETH_USDT | 61 | +0.2657 | 1.3831 |
| LINK_USDT | 70 | +0.1830 | 1.2543 |
| LTC_USDT | 65 | -0.3401 | 0.5305 |
| SOL_USDT | 58 | +0.4205 | 1.6740 |
| TRX_USDT | 65 | +0.4753 | 1.6179 |
| XRP_USDT | 56 | +1.0180 | 2.2714 |

All 14 symbols meet the preregistered minimum of 10 resolved trades; 9 have positive mean net R and 5 negative. No symbol was removed.

## Why this is not accepted

All preregistered count/breadth gates pass, and both calendar-year splits have positive mean net R and PF above one. The decisive statistical gate fails: the pooled 95% calendar-month block-bootstrap interval crosses zero. The month diagnostic shows only 8 of 24 months positive and 16 negative; median monthly mean net R is -0.2694 R. The positive pooled mean is therefore not stable enough across calendar-month blocks to establish a robust edge.

This is not a pristine temporal OOS result: 2023 is Development and 2024 Exploratory. Gate.io Spot is a price proxy, simulated shorts are not executable Spot shorts, and 20/32/40/50 bps are unverified stress assumptions. Funding, borrow, futures basis and contract effects are not verified. Even a statistical screen pass would not establish Tabdeal execution economics.

**Decision:** `INSUFFICIENT_EVIDENCE_OR_REJECT`. Do not promote DST-01, do not tune parameters against this sample, do not select only positive symbols/months, and do not activate Paper or Live execution. The next valid evidence step is a separately preregistered, temporally fresh forward window with independently measured execution costs; until then DST-01 remains research-only.

## Safety attestation

No 2025 file, candle, row, hash or statistic was accessed. No BTC source rows were loaded for this transfer screen. No Mother, Confirmation, Risk Gate, production strategy, Collector, Paper or Live execution path was changed. No deployment, merge to main, order activation or live order occurred.

## Fresh temporal-data availability

A read-only inventory found no existing 14-symbol 4h 2026 dataset suitable for the next temporal validation. The current recovery artifact is BTC_USDT 1m only for 24 hours (1,440 new closed candles from 2026-12-20 to 2026-12-21); this is not enough for a 4h multi-symbol OOS screen. It was not extended or modified, and no duplicate Collector was created. A fresh forward validation therefore remains blocked on a separately approved 14-symbol 4h data-capture path and a sufficient future observation window.
