# HES Trade Agent DNA — Execution Venue Priority
**User-approved and binding — 2026-12-02**

## Venue order (must not be reversed)
1. **Tabdeal (تبدیل): PRIMARY execution venue.**
2. **Wallex (والکس): SECONDARY execution venue.**

Tabdeal receives first priority in adapter implementation, exchange/account/product contract verification, fees and financing, precision, order lifecycle, fill/position reconciliation, paper-execution integration, acceptance and eventual controlled-execution readiness. Wallex follows after Tabdeal acceptance gates, except for isolated shared-core work that does not delay Tabdeal.

## Separation of concerns
- **Gate.io public Spot BTC_USDT** remains the sole authoritative market-analysis source for candles, chart, indicators and market structure.
- **Tabdeal first, Wallex second** is the execution-venue order only. It does not change Gate.io's analysis-data authority.
- Both exchanges implement the same universal HES execution interface and reuse the Mother brain, strategy/risk gates, journals and learning architecture. Never create venue-specific copies of those systems.

## Safety and governance
- Read-only / paper-only until API/account/product semantics, costs, precision, order lifecycle, position semantics, risk controls, reconciliation and recovery evidence pass.
- No real orders, live activation, leverage changes or production promotion are authorized by this priority decision.
- The 2026-10-17 Wallex-first selection remains in historical records and is superseded for current planning; do not delete the old record.
- All future DNA, roadmap, status, adapter, paper-trading and deployment documents must state Tabdeal first and Wallex second.
