# SDE-02 — Gate.io reported trade-side data contract

**Status: aggressor/taker semantics remain unverified; the reported-side-only data audit and preregistered discovery experiment are complete. Both hypotheses were rejected.**

## 1. Source contract

Gate's historical SPOT deals archive defines each row as `timestamp, dealid, price, amount, side`, with `side=1` sell and `side=2` buy. It does not define the maker/taker role for that side field. Source: https://www.gate.com/help/annlist/others/21688/Gate.io-Makes-all-Historical-Data-Downloads-Available-Transactions-Depth-Contract-Snapshots-for-Quantitative-Backtesting

Gate's current public `/spot/trades` schema exposes `side` (buy/sell) separately from `role` (maker/taker), and explicitly says `role` is not returned in public endpoints. Therefore public `side` alone cannot be assumed to identify the aggressor/taker. Source: https://www.gate.com/docs/developers/apiv4/en/spot/ (GET `/spot/trades`, Trade response schema).

Consequences:

- Treat the archive field as **reported buy/sell side**, not verified aggressor direction.
- Existing derived names `taker_buy_base_volume` and `taker_sell_base_volume` are not source-proven. Preserve their numeric values but do not use the names as evidence of taker semantics.
- Do not call these features true order-flow imbalance (OFI), cumulative aggressor delta, or absorption evidence.
- Do not invert the sign based on a tick-rule diagnostic; tick rule is not ground truth.
- PR #708 has a source-contract review comment requesting explicit `role_semantics=UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE` and reported-side naming.

## 2. Read-only validation completed

### Existing Gate.io deal-derived 15m candles

- Source window: 2021-01 through 2023-03 (27 contiguous monthly archives).
- 78,720 15m bars; 385,028,799 trade rows recorded by the monthly manifests.
- All 27 raw compressed file hashes and all 27 derived candle hashes matched their manifests.
- Every month had its complete expected 15m bar count.
- Buy-side volume + sell-side volume equaled total base volume within the source rounding tolerance on every bar.
- Every bar's OHLC and base volume matched the canonical Gate.io 15m candle dataset exactly for the overlapping timestamps.
- No source files or production datasets were modified.

### 2023-04–2024-12 extension: audit completed

The complete audit of all 21 monthly files (2023-04 through 2024-12) found 239 repeated deal IDs across four months: 238 byte-identical duplicate rows and one opposite-side same-trade pair in 2023-07. The deterministic dedupe pipeline removed all 238 exact repeats and retained the 0.27 BTC opposite-side execution as side-ambiguous. Across the 21-month extension (61,536 bars), seven bars failed side-volume reconciliation and one bar was marked `NO_TRADE_SIDE_AMBIGUOUS`; these eight bars were excluded from side-feature scoring. There were 569 deal-archive open/close differences against canonical candles and zero high/low differences. Canonical Gate.io 15m OHLC was used exclusively as the price source. The complete 48-month manifest covers 140,256 bars, with 134,584 eligible bars in the 2021-03–2024-12 discovery window. The committed copy is `reports/research/SDE_02_REPORTED_SIDE_DATA_MANIFEST_V1_2026-12-21.json`; manifest SHA-256: `e69e2847e3e0f7874a423534521b233776d1e8b99ee485bedc1882939f61151d`.

### Diagnostics that do not establish aggressor direction

A tick-rule comparison on 100,000 sampled trades in each of 2021-04, 2022-06 and 2023-03 found same-sign agreement of 25.54%, 33.79% and 18.86%. Tick rule is not ground truth; this is a warning that the side field must not be casually relabelled, not proof of the inverse mapping.

A one-hour 2022-04-01 orderbook archive was also inspected. Deal-side records align with same-side `take` events at matching 100ms bucket/price, but Gate's public historical description does not define whether the `take` event's side is the incoming order side or the resting side being removed. This observation is therefore not sufficient to determine maker/taker role.

## 3. Literature constraints

The literature synthesis stored alongside this document finds:

- Best-bid/ask order-book OFI has stronger and more stable short-horizon price-impact evidence than raw trade-volume imbalance (Cont et al., 2013).
- Trade-volume imbalance is noisier and less robust than book-event OFI.
- Crypto studies report useful order-flow feature families, but results are venue/product specific and do not establish a >90% win-rate strategy for Gate.io spot.
- Absorption/passive-liquidity claims require order-book context; trade tapes alone cannot establish hidden resting liquidity or queue behavior.
- Costs, latency, adverse selection, wash trading, and temporal selection bias must be treated explicitly.

Full peer-reviewed evidence synthesis and references: `Conduct a focused peer-reviewed literature synthesis to inform a new….md`.

## 4. Allowed next research path

1. Data audit and deterministic deduplication are complete; the combined 48-month manifest is frozen.
2. The two separate continuation/inverse hypotheses were preregistered before scoring and both were tested using the shared historical candidate evaluator.
3. The full candidate/NO_TRADE journal and all five cost-scenario outcome/exclusion journals are preserved; the 10,000-resample month-block bootstrap and Bonferroni threshold were applied.
4. Both hypotheses failed: at 40 bps round trip, continuation net win 22.04%, mean net -0.5693R, PF 0.0855; inverse net win 25.47%, mean net -0.5328R, PF 0.1085. Both month-block p-values were 1.0. Neither is promoted.
5. Do not tune thresholds or add rescue filters to this sample. Do not claim true OFI or absorption without a separate validated order-book event contract.

Research-only. No Mother authority, production changes, Paper activation, execution, or orders.


## Discovery result

See `reports/research/SDE_02_REPORTED_SIDE_DISCOVERY_SUMMARY_V1_2026-12-21.md` and the machine-readable result plus compressed journals. Both hypotheses are archived as rejected; no post-result tuning was performed.
