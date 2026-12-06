# IMR-02 Development Result — 2026-12-06

**Status:** `INSUFFICIENT_DEVELOPMENT_EVENTS` — no Validation authorized or run.

## Frozen hypothesis

Short-horizon serial-correlation fade: prior-only negative lag-1 return autocorrelation and low prior directional efficiency, followed by a three-candle one-sided impulse. Fade the impulse at the next contiguous 1h open. This is distinct from IMR-01's robust-centre excursion/re-entry and Range v2's boundary sweep/reclaim.

## Dataset

- Gate.io official Spot archive, BTC_USDT, 1h.
- Interval: 2026-01-01 00:00 UTC through 2026-05-01 00:00 UTC (exclusive).
- 2,880 closed candles; zero gaps and duplicates.
- Normalized dataset SHA-256: `ad8d42e398753dab11ec4223e8c242024680d8d0cd4d4ecf0de8ad538f822165`.
- Dataset manifest SHA-256: `72397b9b98938f9b548d17fbf22872272573cb5551f1581a06c6f552ceeb1d4a`.
- Strictly non-overlapping with IMR-01's 2026-05-01 to 2026-08-27 development interval.
- OHLC-only signals and replay; base volume, quote volume, and VWAP not used.

## Frozen replay results

- Candidate events: 43
- NO_TRADE events: 2837
- Resolved events at 15 bp: 43 (minimum required: 100)
- Mean net R at 5 bp: `-0.15508178`
- Mean net R at 10 bp: `-0.20725795`
- Mean net R at 15 bp: `-0.25263425`
- Mean net R at 30 bp: `-0.36002862`
- At 15 bp, win rate `32.5581%`, profit factor `0.53578106`, max drawdown `12.66220011R`.

The sample is below the preregistered 100 resolved-event floor and mean net R is negative at every tested cost assumption. No edge is demonstrated. Do not tune thresholds or lower the sample floor.

## Journal integrity

- 2880 deterministic events: 43 Candidate and 2,837 NO_TRADE.
- First write: 2,880 appended, zero duplicates.
- Second identical run: zero appended, 2,880 duplicates.
- Journal SHA-256: `bc868de65f91b8fedb14babd4d44da1be84bf0182a2caf8c465bfa46afdd25be`.

## Reproducibility fingerprints

- Engine SHA-256: `41e0b4971870a860558a004fbab51918baf5d64a88f89d4cc750c91b9949e16b`
- Journal writer SHA-256: `f62a4f443ea1e64b68dad2ef21660382bdcff8fde9830fd8667d7a4b9a0a8581`
- Runner SHA-256: `fce9f68246ccf80620e2c38f79581a394a4ca3e6e4ab8cbb4fa33c1d88d5509d`
- Frozen config SHA-256: `92a49eb99b70fded91da5924d83adf83ef5b87bc4a7ea99e0670e72f4b885695`

## Decision

IMR-02 does **not** pass its development gate. Keep it research-only and preserve the negative/insufficient result. No Validation, parameter tuning, Mother selection, Confirmation/Risk approval, Paper/Live activation, deployment, or orders. A further hypothesis requires a new preregistration and an untouched development interval.
