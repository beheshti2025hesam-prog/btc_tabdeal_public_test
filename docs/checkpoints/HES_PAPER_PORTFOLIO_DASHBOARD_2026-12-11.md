# HES Paper Portfolio Dashboard V1 — 2026-12-11

## Objective
Expose the existing Paper lifecycle runtime state in the Mother dashboard as a read-only panel, without introducing another journal, ledger, market-data fetch, scheduler, or execution path.

## Source of truth
- Read only the existing `data/forward/strategy_policy_v2_eval_report.json` produced by the Strategy V2 evaluator.
- The evaluator's `paper_lifecycle_runtime` report is the sole dashboard data source for Paper state.
- The runtime report now serializes realized/unrealized PnL, equity, gross exposure, open stop-risk, open Paper positions, daily entry count/cap, and portfolio RiskCheck state.
- The dashboard never reads or writes the Paper ledger directly.

## Freshness and safety
- Report path rejects symlinks/non-regular files; report size is bounded to 2 MB before reading.
- Source/symbol scope must be Gate.io Public Spot BTC_USDT.
- Report timestamp must be timezone-aware and not materially future-dated.
- Reports older than 900 seconds are labelled STALE; stale values are explicitly not current.
- Missing, malformed, unsafe, future-dated, inconsistent position counts, or unsafe execution flags return UNKNOWN.
- Runtime execution/order flags must remain false.
- Disabled runtime is shown as DISABLED, not as an empty/verified portfolio.
- Existing live Mother witness and decision path remain separate; Paper summary is not an execution authorization.

## UI
- Adds a read-only Paper portfolio panel under Mother.
- Shows runtime/freshness, portfolio RiskGate state, equity, realized/unrealized PnL, gross exposure, open stop-risk, open positions, UTC daily entries/cap, and latest lifecycle statuses.
- Uses text-only rendering; no HTML injection or controls that could submit orders.

## Scope boundaries
- No ledger mutation, order API, real capital, Paper activation, service/VPS/timer changes, or production deployment.
- No new data source or duplicate position journal.
- The panel is informative only; RiskGate remains the veto authority.

## Validation
- Runtime serialization tests verify PnL, position details, and daily cap fields.
- Dashboard tests cover fresh/stale/disabled/missing/future/unsafe reports, symlinks, position-count mismatch, and UI wiring.
- Exact-head full repository regression and dashboard/browser smoke are required before completion.
