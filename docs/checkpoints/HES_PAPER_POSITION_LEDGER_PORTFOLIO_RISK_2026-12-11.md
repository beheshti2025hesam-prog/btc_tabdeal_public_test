# HES Paper Position Ledger & Portfolio Risk Aggregator — 2026-12-11

## Status
Isolated implementation candidate; not connected to the active decision/Risk Gate path; no merge, deployment, VPS mutation, or live execution. Base is the verified strategy-arithmetic PR #613 head `f3e96369e1a6c52fdf99ffe3ba4a4bb9323f551f`.

## Reused capabilities
- `ForwardJournalV1.append_event` is reused for append-only, event-ID-idempotent writes and its existing lock, regular-file/symlink checks, size bound, fsync, and segmented JSONL support.
- `read_jsonl_entries` is reused for verified logical replay across sealed segments and hot tail.
- `core.risk.decimal_math.as_finite_decimal` is reused for finite Decimal parsing.
- The forward-observation journal is not repurposed as a position ledger.

## New isolated contract
- Explicit event types: `PAPER_POSITION_OPENED` and `PAPER_POSITION_CLOSED`.
- Open event records position ID, source candidate ID, symbol/timeframe, side, quantity, entry/stop/target, entry fee, estimated exit cost, and timezone-aware open time.
- Close event records position ID, exit price, actual exit fee, reason, and timezone-aware close time.
- Replaying events reconstructs open positions, realized PnL, unrealized PnL, equity, gross exposure, and aggregate stop risk. LONG and SHORT use directional PnL and geometry.
- Market marks are supplied by symbol. Missing mark, corrupt schema/history, duplicate IDs/position IDs, invalid geometry, invalid time, or invalid numeric input blocks the snapshot.
- Capacity aggregator checks maximum concurrent positions, aggregate risk-to-stop (including entry fee and estimated exit cost) as a fraction of equity, and gross exposure as a fraction of equity. Defaults preserve one open Paper position, 0.5% aggregate stop-risk budget, and 100% gross exposure.
- A mark at or through the active stop blocks the portfolio snapshot; the ledger does not silently assume a stop fill.
- Event values are Decimal strings; this is a Paper accounting model, not venue tick/lot quantization or a verified exchange fill ledger.

## Next-bar Paper fill simulation candidate
- Added `PaperNextBarFillEngineV1` as a separate, isolated simulation component. It requires a preapproval-Paper-eligible candidate with direction-matching confirmation and `RISK_APPROVED`, plus an explicitly isolated fill-model config and a contiguous closed 15m candle (899/900-second duration) whose open time matches the candidate candle close (allowing one-second timestamp convention difference).
- Simulated entry is the next candle open with adverse entry slippage; no fill is inferred from the candidate's reference price.
- It revalidates post-fill LONG/SHORT geometry and net RR after fees and exit slippage, then recalculates quantity using the existing shared `size_position` function and checks the verified portfolio capacity before appending a Paper open event.
- Exit simulation uses closed OHLC candles, adverse exit slippage, actual modeled exit fee, conservative stop-first handling when stop and target both touch in one candle (including the entry candle, which must be passed to the close evaluator immediately after the open event), and a 24-hour timeout.
- This engine remains isolated and is not yet wired into the long-running evaluator; config marks it `ISOLATED_CANDIDATE_NOT_CONNECTED_TO_ACTIVE_EVALUATOR`.

## Safety boundary
- The module only records explicit Paper lifecycle events. It never promotes a strategy candidate into a fill, never submits an order, and never changes capital.
- Config declares `ISOLATED_NOT_CONNECTED_TO_ACTIVE_DECISION_PATH`. Do not claim active Risk Gate portfolio protection until a deterministic Paper execution/fill source writes open/close events and the Risk Gate consumes a verified snapshot.
- Multi-position remains disabled. The configured cap is one.
- No changes to live execution, production checkout, active release pointer, services, timers, or existing candidate/outcome journals.

## Validation required before acceptance
1. Run focused new tests and full repository regression on the exact PR head.
2. Add adversarial tests for malformed event history, duplicate IDs, symlink/oversize paths, missing/invalid marks, long/short PnL, fees, close lifecycle, and capacity boundaries.
3. Independently review the Decimal accounting model and concurrent writer assumptions.
4. Integrate only at the existing Paper execution/fill lifecycle, not at candidate generation; reconcile candidate IDs to immutable open/close events.
5. Connect portfolio snapshot to Risk Gate and prove missing/corrupt ledger causes NO TRADE.
6. Verify journal replay and restart recovery from both hot JSONL and sealed segments.
7. Keep max open positions = 1 until multi-position Paper evidence and independent approval.

## Known limitations / not yet proven
- The current `run_strategy_policy_v2_forward_eval.py` still adds candidate proposals directly to an `active` list and resolves them from later OHLC stop/target touches; its candidate entry is a 15m reference, not a fill. The new next-bar fill engine is separate and must be independently reviewed before it replaces this shortcut in the evaluator.
- The Risk Gate still uses the explicit single-position proxy config until integration is completed.
- CI and test counts are pending for this branch.
