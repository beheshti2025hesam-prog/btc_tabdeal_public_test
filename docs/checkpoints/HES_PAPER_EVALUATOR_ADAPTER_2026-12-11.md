# HES Paper Evaluator Adapter V1 — 2026-12-11

## Purpose
Provide a controlled, one-shot bridge from the existing Strategy V2 candidate journal to the Paper lifecycle. This is a separate runner, not an active-evaluator or service/timer modification.

## Existing components reused
- Strategy V2 append-only candidate journal: `strategy_policy_v2_eval_candidates.jsonl`.
- Gate.io public Spot closed 15m candles from `load_market_input`.
- `PaperEvaluatorAdapterV1`, `PaperLifecycleBridgeV1`, `PaperNextBarFillEngineV1`, and `PaperPositionLedgerV1`.
- Existing `RiskCheck`, `RiskGateV1`, and `RiskPolicyV1` eight-check contract.

## Activation and non-retroactivity
- The runner requires `--activation-watermark-epoch`; there is no default and no inferred activation time.
- Candidates older than the supplied watermark are ignored. The operator must reuse the same watermark for each invocation.
- Candidate rows must be explicitly `preapproval_paper_eligible=true`, scoped to Gate.io public Spot / BTC_USDT / 15m, and explicitly confirm `execution_enabled=false` and `orders_placed=false`.
- The runner only processes closed bars. A candidate waits until its next contiguous closed 15m bar exists.
- No scheduler, service, active evaluator, final operational decision, legacy theoretical outcome, or official performance metric is modified.

## Risk handling
- Before a new Paper fill, the adapter reconstructs the seven non-portfolio RiskChecks from the candidate's existing gate evidence and replaces the proxy `portfolio_exposure` check with a fresh replay-verified Paper ledger snapshot.
- The exact existing RiskPolicyV1 contract must return `RISK_APPROVED`; missing, malformed, UNKNOWN, stale, future, or failed evidence blocks the candidate.
- Existing open positions are advanced before new candidates, so stop/target handling is not held up by new-entry checks. Their management is not blocked if a later invocation uses a newer watermark; the watermark gates new fills only.
- Candidate risk evidence must be timezone-aware, not future-dated, and aligned to its own decision candle time within 60 seconds; misaligned/future evidence is blocked. The portfolio snapshot is separately checked against current market-data freshness.
- The fill engine independently enforces the one-open-position cap and post-fill geometry, net RR, sizing, costs, and adverse slippage.
- The append-only Paper position ledger is the only durable lifecycle state. No second candidate cursor or outcome journal is introduced.

## Manual invocation
From the project code root, use:
```bash
python scripts/run_paper_evaluator_adapter_v1.py --activation-watermark-epoch <EXPLICIT_UTC_EPOCH>
```
This is a one-shot command. No automated timer is created or modified. Until the operator supplies an activation watermark and explicitly invokes it, no Paper candidate is processed.

## Safety boundaries
- Paper simulation only; no exchange credentials, order API, real capital, or live execution path.
- No production/VPS/service/timer change, no active evaluator wiring, no merge, and no deployment.
- Existing theoretical 15m outcomes remain separate and are not relabeled as actual Paper fills.
- Official performance acceptance continues to use its separate 1m precision-entry ledger only.

## Validation
- New tests cover activation-watermark matching, post-watermark eligibility, pending next-bar behavior, actual portfolio RiskGate rejection on UNKNOWN evidence, and advancement/closure of an existing Paper position.
- Exact-head full regression and workflow results are recorded in the PR after CI completes.

## Current implementation snapshot
- PR #618: https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/618
- Branch: `feat/hes-paper-evaluator-adapter-v1-20261211`
- Current head: `3d53c532368fee9283cf59ac82a6ab560dd0e907`
- New files: `forward/paper_evaluator_adapter_v1.py`, `scripts/run_paper_evaluator_adapter_v1.py`, and `tests/strategy/test_paper_evaluator_adapter_v1.py`.
- Updated bridge guard: activation watermark blocks new pre-activation fills, but does not prevent management/replay of an already-open Paper position.
- Added regression cases for changed watermark while a position is open, stale risk evidence, UNKNOWN RiskGate evidence, next-bar wait, and stop closure.
- Exact validated implementation-head regression: **1,876 passed, 106 subtests passed**.
- Dashboard Single Path: success.
- Browser Render Smoke: success.
- All three workflows completed successfully on the validated implementation head. A documentation-only checkpoint update follows; final PR head will receive a fresh CI run.
- PR remains OPEN/DRAFT/HOLD and unmerged. No merge/deployment or live execution.
