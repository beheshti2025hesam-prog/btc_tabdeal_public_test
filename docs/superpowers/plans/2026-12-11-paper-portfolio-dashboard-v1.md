# Paper Portfolio Dashboard V1 — Implementation Plan

## Tasks
- [x] Reuse the existing Strategy V2 evaluator report as the single dashboard source.
- [x] Extend the existing runtime report serialization with PnL, open positions, and UTC daily entry count/cap.
- [x] Add bounded, symlink-safe, scope-checked, freshness-checked report reader.
- [x] Add read-only Mother dashboard panel for Paper portfolio and RiskGate state.
- [x] Add runtime serialization, stale/unsafe report, and UI wiring tests.
- [x] Run exact-head full repository regression: 1,902 passed + 106 subtests.
- [x] Dashboard Single Path: 135 passed + 19 subtests; Browser Render Smoke: success, no console/browser errors.
- [x] Independent review: no ledger read/write, no execution path, and stale/unsafe reports fail closed; leave Draft/HOLD.

## Acceptance
- No second ledger/journal or market-data fetch.
- Missing/stale/unsafe report never appears as a verified empty portfolio.
- Runtime/order flags must be false.
- Stale data is labelled stale; disabled runtime is labelled disabled.
- Dashboard never submits or authorizes trades.
