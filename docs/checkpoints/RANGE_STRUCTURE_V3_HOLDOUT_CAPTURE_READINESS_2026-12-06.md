# Range Structure v3 — Holdout Capture Readiness

**Audit time:** 2026-12-06T09:23:57Z  
**Holdout:** 2026-12-07T00:00:00Z to 2027-01-06T00:00:00Z (end exclusive)  
**Source:** Gate.io Public Spot BTC_USDT  
**Status:** Warm-up baseline frozen; holdout has not started

## 1. Live feed health

The single registered VPS is `HES-Trade-Agent-VPS`. The three relevant systemd feed services were all `active (running)` at inspection:
- `hes-global-market-data-gateio.service` (15m)
- `hes-global-market-data-gateio-1h.service` (1h)
- `hes-global-market-data-gateio-4h.service` (4h)

The current runtime uses the immutable release at `/opt/hes-trade-agent/releases/6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`, release HEAD `30794d906e2a8ec4ea401c967c32bee1b1c08164`. PR #592/#593 are not deployed. The mutable checkout has substantial pre-existing dirty/untracked content; it was not touched.

The current collector uses the shared `GateioSpotKlineSource` REST adapter as the persisted candle authority. WebSocket messages are wake-up notifications; persisted rows are REST-derived. The adapter validates the Gate.io eight-field schema and detects timestamp gaps.

## 2. Pre-start warm-up audit

At capture, the three live JSONL streams passed full-file checks for identity, closed-candle status, timestamp alignment, strict ordering, duplicates and gaps:

| Timeframe | Rows | First open UTC | Last close UTC | Gaps | Duplicates |
|---|---:|---|---|---:|---:|
| 15m | 3,373 | 2026-11-01 06:00 | 2026-12-06 09:15 | 0 | 0 |
| 1h | 1,529 | 2026-10-03 16:00 | 2026-12-06 09:00 | 0 | 0 |
| 4h | 757 | 2026-08-02 04:00 | 2026-12-06 08:00 | 0 | 0 |

All rows precede the fixed holdout start. Every timeframe exceeds the 220-candle minimum. No interpolation, repair, or backfill was used in this baseline capture.

## 3. Independent REST cross-check

The latest REST page for each timeframe was fetched using the same native adapter. Gate.io returned 499 closed candles per timeframe (the currently open candle is excluded). Results:
- 15m: 499/499 local overlaps; zero semantic differences; zero REST gaps.
- 1h: 499/499 local overlaps; zero semantic differences; zero REST gaps.
- 4h: 499/499 local overlaps; zero semantic differences; zero REST gaps.

The exact raw REST response bodies are preserved in the baseline archive. Their SHA-256 values are in the manifest.

## 4. Frozen baseline archive

Archive directory on the VPS:

`/opt/hes-trade-agent/evidence/research/range_structure_v3_forward_holdout_20261207_20270106`

Contents:
- `warmup/15m_closed_candles.jsonl` — 3,373 rows
- `warmup/1h_closed_candles.jsonl` — 1,529 rows
- `warmup/4h_closed_candles.jsonl` — 757 rows
- `rest_probes/{15m,1h,4h}_gateio_rest_raw.json` — exact raw REST responses
- `manifest.json`

All six data files have mode `0600`. Their hashes were independently recomputed after archive creation and matched the manifest.

Manifest SHA-256:
`25d6d73c111a02244d4e86fe5e87e01748c68071f7384d186925734bde9462c2`

Warm-up SHA-256:
- 15m: `97d1eca14a911f3716dcbf2a0985eb9b15cf4973c478a8f4e0782b9e19f74430`
- 1h: `56c14f9925e1ccc35bd8304f8e85d57282480d75d9d61bef8d417139623c0ccf`
- 4h: `85624b7f3c7e67e26a3d5fd1eb9d7113ff812c1aeadaf7e4d03fa1d0eaaec78a`

Raw REST response SHA-256:
- 15m: `ab733ddebf88ca5100f351d1661a9b79481605d71e79446694153989d1fbff1d`
- 1h: `0ecd1b237cf907499f3b44664f1271dc815dac883052b8791857ee821ab6e56a`
- 4h: `13b13240f9fdef4bdc1a7b6b6ad3adf1e32a39c91c6bfadb7bddce7cdebf278e`

The live source files were not modified. No service was restarted. No code was deployed. No orders were placed; Paper/Live remain disabled.

## 5. Residual recovery limit and monitoring rule

The current 15m/1h/4h collector recovery request is bounded to 500 candles per timeframe. Approximate maximum single-window recovery coverage:
- 15m: 5.2 days
- 1h: 20.8 days
- 4h: 83.3 days

A longer outage can exceed the automatic recovery window, especially for 15m. During the holdout:
1. Audit all three files for contiguous timestamps, duplicates, malformed rows and closed status.
2. Any gap makes the affected interval ineligible until independently recovered from Gate.io REST with paginated raw-response evidence.
3. Never interpolate, fabricate, or silently skip a gap.
4. Preserve every raw REST page and its SHA-256; fail closed on API gaps or conflicts.
5. Do not change the frozen v3 classifier, thresholds, features, event semantics or policy version.

The journal was not readable through the current SentinelX permissions, so this readiness record does not claim a clean journal/log audit. Service status and the independent REST/local data comparison are the evidence available.

## 6. Frozen protocol boundary

This is data-capture readiness only. The holdout remains classifier-behavior observation, not profitability validation. Minimum sufficiency remains 1,000 eligible snapshots and 30 distinct contraction episodes. No parameter tuning, Mother integration, candidate authority, routing change, Paper/Live activation, deployment, service restart or order placement is permitted during the holdout. Any classifier code change invalidates the preregistered holdout.
