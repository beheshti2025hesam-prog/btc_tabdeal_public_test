# SDE-05 Novelty Review V1 — CUSUM Drift Event + Funding Crowding Veto

## Proposed mechanism

A sequential CUSUM change-point detector on completed 4h futures returns identifies a directional drift event. A volatility-scaled triple barrier manages the position. The most recently available executed funding rate is used only as a lagged crowding veto against trading into the crowded side; funding does not create the entry signal.

## Comparison with completed/registered HES research

| Existing research | Tested mechanism | SDE-05 distinction |
|---|---|---|
| INDICATOR trend/momentum | EMA/indicator confirmation and breakout | No EMA, RSI, MACD, or indicator stack; sequential cumulative-return change point |
| LSP-01 / MSR-01 | EMA or structural pullback continuation | No pullback/reclaim trigger |
| DST-01 / FBR-01 | Donchian swing breakout / failed breakout reversal | No channel high/low breakout or failed-breakout reversal |
| VCE_BULL_01 / BULL/BEAR_VOLATILITY-01 | Compression-to-expansion breakout | No compression phase or expansion-candle trigger |
| RANGE_V2 / BMR-01 / LSR-01 / RCL_RANGE_01 | Range re-entry, Bollinger re-entry, wick sweep, close-location rejection | No range-edge or sweep/reclaim trigger |
| RANGE-VOLUME-PROFILE-01 | Value-area rotation | No volume profile/value-area input |
| SDE-04 Funding Crowding Reversal | Funding z-score plus prior-hour directional move directly creates contrarian entry | Funding is only a lagged same-side veto; CUSUM independently creates direction |

## Novelty decision

**CONDITIONALLY DISTINCT — eligible for one preregistered discovery test.** CUSUM is an event trigger based on sequential cumulative drift, not a price-channel breakout, moving-average reclaim, compression/expansion, or range rejection. The triple barrier is an outcome/risk geometry, not an additional entry indicator.

Reject as a duplicate if implementation adds EMA/Donchian breakout, compression/expansion, wick sweep, value-area, or range-edge entry conditions. Do not introduce post-result indicator stacks or parameter variants.

## Important terminology correction

Funding is a positioning/crowding signal, not a direct measure of realized volatility. SDE-05 therefore uses prior-only realized return dispersion to normalize CUSUM and uses funding only as a crowding context/veto. This avoids repeating SDE-04's failed direct funding-entry hypothesis.

## Holdout and multiplicity

The 2023–2024 Gate.io perpetual dataset is discovery-only and has been inspected by prior research. 2025–2026 historical rows are not to be scored or used for SDE-05 selection. Prospective validation begins 2026-12-22; the final untouched period begins 2027-07-01. This exact rule consumes one hypothesis test under the fixed SDE multiple-testing family of 30; no parameter variants are permitted.
