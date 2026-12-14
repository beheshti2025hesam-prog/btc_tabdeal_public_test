# HES Trade Agent — Execution Venue Priority Lock
**Recorded:** 2026-12-02 (Tehran)
**Decision owner:** User

## Binding venue priority
1. **Primary execution venue: Tabdeal (تبدیل).** All execution-adapter readiness, account/product contract verification, paper-execution integration, order lifecycle reconciliation and eventual controlled execution preparation must prioritize Tabdeal first.
2. **Secondary execution venue: Wallex (والکس).** Develop and validate Wallex only after the Tabdeal path has reached its defined acceptance gates, or where a clearly isolated shared-core task benefits both venues without delaying Tabdeal.

## Architecture boundaries
- Gate.io public Spot BTC_USDT remains the single authoritative source for market analysis, candles, chart, indicators and market structure. This is separate from execution-venue priority.
- Tabdeal is the first-priority venue for order submission, order state, fills, positions and execution-cost reconciliation, subject to verified API/account/product capabilities.
- Wallex is second-priority for the same execution responsibilities through the common venue adapter contract.
- Both venues must reuse the universal HES execution core and shared adapter interface. Do not fork the Mother brain, strategy/risk logic, journals or market-data architecture per exchange.
- Keep the system paper-only / read-only until venue contract, fees, precision, position semantics, order lifecycle, risk controls, reconciliation and recovery evidence pass. No real orders or live activation are authorized by this priority decision.
- The previous 2026-10-17 “Wallex replaces Tabdeal” selection is superseded by this user decision. Preserve that historical record; do not delete it, but mark it superseded for current planning.

## Roadmap ordering
- P0: complete Tabdeal adapter and contract/cost/precision/order-state validation, with paper-only integration and reconciliation.
- P1: complete and validate Wallex adapter on the shared execution interface.
- Shared foundational work may proceed once and serve both venues, but must not reverse the venue order.
- Acceptance and promotion remain evidence-based and require explicit user approval; no leverage assumption or account capability may be hardcoded.

## Checkpoint rule
Every future HES plan, status report, candidate selection, adapter task, paper-trading test and deployment review must show **Tabdeal first, Wallex second**. Gate.io remains analysis-data authority and must not be confused with execution venue ranking.
