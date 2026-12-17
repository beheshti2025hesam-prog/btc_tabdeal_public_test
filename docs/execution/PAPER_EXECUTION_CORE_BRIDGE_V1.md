# Paper execution-core bridge v1

**Status:** implemented in an isolated worktree; not deployed or enabled in the active release.

## What is connected

- ExecutionRequest and ExecutionAdapter remain the venue-neutral execution boundary.
- ExecutionMode.PAPER is an explicit mode, separate from DISABLED and SHADOW.
- PaperExecutionAdapter is the only concrete adapter. It accepts local Paper intents and reuses the existing IdempotencyRegistry and OrderStateMachine.
- PaperNextBarFillEngineV1 submits an entry intent after its structure, confirmation, Risk Gate, sizing, cost, and next-bar checks have passed, immediately before the durable Paper open event is written.
- The same adapter receives the simulated close intent after stop/target/timeout and exit-cost calculations, immediately before the durable Paper close event is written.
- PaperLifecycleRuntime can receive an adapter for tests or controlled composition; otherwise the Paper fill engine creates the local adapter itself.

## Boundaries

- The adapter only accepts ExecutionMode.PAPER. DISABLED and SHADOW requests are rejected.
- It supports the existing LONG/SHORT entry and close action vocabulary.
- It has no network client, API credentials, exchange endpoint, live order method, capital mutation, or leverage mutation.
- The adapter's duplicate registry is process-local. The existing append-only Paper position ledger remains the durable lifecycle and duplicate-prevention authority across restarts.
- Simulated fill price, quantity, fees, slippage, stop/target handling, and portfolio accounting remain owned by the existing Paper fill engine and ledger. They were not reimplemented.
- A core-adapter rejection blocks the Paper ledger mutation. A rejected close leaves the existing Paper position open and the lifecycle reports BLOCKED.

## Data and activation

- Paper market data remains scoped by the existing configuration to gateio_public_spot, BTC_USDT, 15m.
- The existing runtime remains opt-in and disabled by default. Its activation watermark, closed-bar freshness, Risk Gate, portfolio limits, single-writer lock, and restart-safe ledger rules are unchanged.
- execution_enabled=false and orders_placed=false remain invariant.

## Validation

The focused execution, Paper runtime, Paper lifecycle, and Paper simulation suites cover mode rejection, request validation, idempotency conflicts, entry and close routing, and fail-closed behavior on adapter rejection.

This change does not authorize deployment, Paper service activation, authenticated Tabdeal calls, real order submission, or leverage changes.
