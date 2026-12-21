# SDE-05 Cost Feasibility Audit V1 — 2026-12-21

This is a descriptive data-resolution check only; it does not inspect strategy outcomes, candidates, or any 2025–2026 rows. Source slice is Gate.io BTC_USDT USDT perpetual, 2023-01-01 through 2024-12-31, using completed 5m futures candles aggregated to 15m/1h/4h. ATR is the same Wilder-style recursive ATR used by the shared HES-R3 simulator (alpha=1/14).

| Signal timeframe | Bars | Median ATR / price | 32 bps cost / median ATR | 32 bps cost / 1.25 ATR target |
|---|---:|---:|---:|---:|
| 15m | 70,169 | 0.3090% | 1.036x | 0.828x |
| 1h | 17,538 | 0.6460% | 0.495x | 0.396x |
| 4h | 4,380 | 1.3610% | 0.235x | 0.188x |

The 15m geometry is structurally cost-dominated at the 32 bps stress assumption: the round-trip cost is slightly larger than median 1 ATR. The 1h geometry still allocates about 40% of a 1.25 ATR target to assumed cost. On 4h, the same cost is about 19% of a 1.25 ATR target. This is the reason SDE-05 is frozen on 4h; it is not a result-driven strategy optimization.

This is not evidence that the CUSUM strategy has an edge. It only avoids choosing a signal resolution where the assumed round-trip cost consumes most of the proposed target. Actual Tabdeal costs remain UNVERIFIED, and all results remain research-only.
