# SDE-02 — Gate.io reported trade-side data contract

**Status: aggressor/taker semantics unverified; reported-side-only research may proceed after full data audit.**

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

### 2023-04–2024-12 extension: blocked by duplicate IDs

The new archive extension was downloaded into isolated scratch storage. A complete audit of all 21 monthly files (2023-04 through 2024-12) found 239 repeated deal IDs across four months: 2023-07 (1), 2023-12 (3), 2024-04 (215), and 2024-05 (20). Classification found 238 byte-identical repeated rows and one opposite-side same-trade pair in 2023-07 (same timestamp/price/amount, but side codes 1 and 2). All IDs were monotonic within each file, all repeated-ID groups were adjacent, and there were no malformed rows or non-monotonic ID sequences. The shared aggregator counts repeated rows twice. In a 2024-04-19 10:00–11:00 UTC sample, 7,951 rows contained 215 exact duplicates; four 15m bars exceeded canonical Gate base volume by approximately 0.09–4.32 BTC (up to 3.40%) despite exact OHLC match. Removing the exact repeats made those four sample volumes match canonical Gate candles exactly. The 2023-07 opposite-side pair is retained as one base-volume execution but marked side-ambiguous; its 15m signal bar must be excluded. The deterministic dedupe pipeline has removed the 238 exact repeats and recorded the one opposite-side trade (0.27 BTC) as ambiguous. The 2024-04 sample's four base-volume bars now reconcile exactly after dedupe. The first 15 rebuilt months contain 43,872 bars: 569 deal-derived open/close values differ from canonical candles (high/low match), so the research join will use canonical Gate 15m OHLC exclusively; seven bars also have base-volume reconciliation differences and will be marked `NO_TRADE_SIDE_VOLUME_RECONCILIATION_FAILED`. One bar is marked `NO_TRADE_SIDE_AMBIGUOUS` for the 0.27 BTC trade. The remaining 2024-07–2024-12 aggregation and final combined audit are still pending.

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

1. Audit all 21 monthly 2023-04 through 2024-12 archives for duplicate IDs and non-monotonic ID order; deduplicate deterministically by unique deal ID and reconcile 15m volumes against canonical Gate candles. Keep 2025/2026 historical data locked.
2. If no authoritative role field is available, preregister the reported-side feature as an empirical proxy only. Any continuation and inverse-direction hypotheses must be separate, frozen tests under the existing multiple-testing budget; do not choose a sign after seeing outcomes.
3. Use the shared PR #708 outcome resolver, exact next-open entries, non-overlap rules, full candidate/NO_TRADE journal, 20/30/32/40/50 bps round-trip cost scenarios, and the locked 10,000-resample month-block bootstrap.
4. Do not claim true OFI or absorption unless a separate order-book event contract and reconstruction are validated.
5. No outcome scoring until the exact hypothesis rules, data manifest, cost assumptions, evaluator hash, and statistical policy are frozen.

Research-only. No Mother authority, production changes, Paper activation, execution, or orders.
