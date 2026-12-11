# Paper Lifecycle Runtime Integration — Design

**Date:** 2026-12-11  
**Status:** Approved by the user's explicit “برو جلو” continuation of the already agreed next step; implementation remains Paper-only and Draft/HOLD.

## Intent

Connect the existing active Strategy V2 evaluator candidate journal and its canonical Gate.io public Spot closed 15m bars to the already implemented PaperLifecycleBridgeV1, then feed only a verified current Paper portfolio snapshot into the existing RiskGateV1 / RiskPolicyV1 portfolio_exposure check. This closes the current gap between a tested isolated bridge and the evaluator's active evidence path without turning legacy theoretical records into simulated fills.

## Current architecture and constraints

- The active evaluator is scripts/run_strategy_policy_v2_forward_eval.py. It loads the canonical gateio_public_spot / BTC_USDT 15m bars through load_market_input, appends candidates to the existing strategy_policy_v2_eval_candidates.jsonl, and separately maintains legacy theoretical candidate/outcome records.
- forward/paper_lifecycle_bridge_v1.py already composes PaperNextBarFillEngineV1 and PaperPositionLedgerV1; it requires an explicit positive activation watermark and contiguous closed 15m bars.
- forward/strategy_gate_pipeline_v1.py calls evaluate_risk_evidence; RiskPolicyV1.REQUIRED already includes exactly one portfolio_exposure check. Reuse that slot; do not add a second policy or a second check name.
- Current evaluator's legacy theoretical outcomes and candidate reference prices must remain unchanged and must never be relabeled as actual fills.
- No merge, deploy, live order, real capital, VPS/service/timer change, or production write. Keep PRs Draft/HOLD.

## Approaches considered

1. Directly embed ledger and bridge orchestration inside the evaluator loop. Rejected: it would couple persistence, replay, and policy decisions into a long-running script and make the lifecycle hard to test independently.
2. Add a second journal/cursor for Paper lifecycle. Rejected: duplicates durable state and risks divergence from the append-only Paper Position Ledger.
3. A small opt-in runtime adapter over existing artifacts and contracts. Recommended: a focused forward/paper_lifecycle_runtime_v1.py reads the existing candidate journal, consumes the already-loaded closed 15m bars, reuses the existing bridge/ledger, and returns one RiskCheck for the existing portfolio_exposure slot. The config defaults to disabled and has no activation watermark. When explicitly enabled, missing/corrupt/stale/gapped evidence becomes UNKNOWN and therefore NO TRADE.

## Behavior

- Default config remains disabled; no behavior change to current evaluator until explicit operator activation.
- Activation requires both enabled=true and a positive explicit activation_watermark_epoch. The watermark is exclusive: candidates at or before it are rejected. No automatic timestamp, backfill, or historical candidate replay.
- A new candidate can be filled only against its immediate next 15m bar, whose open_time equals the candidate close time and whose close_time is the latest closed candle time. This prevents delayed/restarted runtime from creating a retrospective fill.
- Existing open positions are resumed from the ledger and replayed against the complete contiguous closed-bar suffix. A missing candidate identity for an open ledger position, a data gap, or an invalid ledger blocks lifecycle evidence.
- At most one new candidate is considered per newly closed 15m candle; if multiple eligible candidates compete for the same candle, runtime blocks UNKNOWN instead of choosing arbitrarily. The existing max-one-open-position policy remains in force. Ledger event history also proves whether a position occupied the candle at its open, preventing a second entry after a same-candle exit and process restart.
- The active evaluator supplies a separate current UTC wall-clock freshness reference; freshness is not inferred from the candle's own close timestamp. The RiskCheck observation timestamp remains aligned with the evaluator's candle observation.
- The runtime does not create or silently repair a missing ledger file. Initial activation requires a pre-initialized regular empty ledger file; a missing file is UNKNOWN.
- Candidate journal reads are bounded to the newest 2,048 records. If an open candidate identity is outside that verified window, runtime blocks UNKNOWN rather than reconstructing an incomplete lifecycle.
- The runtime enforces a hard ceiling of three actual Paper entries per UTC day from OPENED events in the same append-only ledger. The cap cannot be configured higher, never creates a trade quota, and only blocks entries after the ceiling.
- The market-data freshness window has a hard ceiling of 900 seconds; config cannot relax it. Freshness is measured against current UTC wall-clock time supplied separately from the candle observation timestamp.
- Both the runtime adapter and the bridge boundary reject candidates that are not explicitly preapproval-paper-eligible, have live-execution flags enabled, or carry decision-authority/RiskGate-bypass flags.
- The current ledger snapshot is marked with the latest canonical Gate.io close and must be fresh (maximum age 900 seconds), verified, positive-equity, and within risk, gross-exposure, and open-position limits.
- The existing theoretical outcome journal, state file, and acceptance cohort remain untouched.

## Non-goals

- No live execution, order routing, exchange account balance, real equity, or fee-tier calibration.
- No multi-position authorization, strategy-family activation, performance-cohort migration, dashboard UI change, or service activation.
- No merge/deploy or production/VPS changes.

## Acceptance

1. Disabled-by-default behavior has no filesystem mutation and does not change current RiskGate evidence.
2. Enabled runtime processes only immediate next-bar candidates at/after the explicit watermark; old/delayed candidates are not filled.
3. Restart resumes only already-open positions from the ledger; no duplicate opens/closes.
4. Missing/corrupt/symlinked ledger or candidate journal, stale/future market timestamp, missing open-candidate identity, unsafe authority flags, or bar gap yields UNKNOWN/BLOCKED and RiskGate rejects.
5. The runtime supplies exactly one portfolio_exposure check to the existing RiskGate contract; no duplicate required checks. A verified exposure/daily-cap breach is FAIL; missing or untrusted evidence is UNKNOWN.
6. Tests cover the runtime adapter, pipeline integration, and active evaluator call boundary; exact-head full regression and dashboard/browser smoke pass.
