# Paper Portfolio Dashboard V1 — Implementation Plan

## Tasks
- [x] Reuse the existing Strategy V2 evaluator report as the single dashboard source.
- [x] Extend the existing runtime report serialization with PnL, open positions, and UTC daily entry count/cap.
- [x] Add bounded, symlink-safe, scope-checked, freshness-checked report reader.
- [x] Add read-only Mother dashboard panel for Paper portfolio and RiskGate state.
- [x] Add runtime serialization, stale/unsafe report, and UI wiring tests.
- [ ] Run exact-head full repository regression.
- [ ] Run Dashboard Single Path and Browser Render Smoke.
- [ ] Independent review; leave Draft/HOLD until accepted.

## Acceptance
- No second ledger/journal or market-data fetch.
- Missing/stale/unsafe report never appears as a verified empty portfolio.
- Runtime/order flags must be false.
- Stale data is labelled stale; disabled runtime is labelled disabled.
- Dashboard never submits or authorizes trades.
