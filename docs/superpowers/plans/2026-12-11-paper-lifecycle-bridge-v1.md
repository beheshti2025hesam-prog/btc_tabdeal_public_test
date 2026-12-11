# Paper Lifecycle Bridge V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add a restart-safe, single-writer Paper lifecycle bridge that turns only post-activation, risk-approved candidates into next-bar fills, evaluates the entry candle immediately, closes positions from contiguous closed candles, and emits fail-closed portfolio evidence usable by RiskGate.

**Architecture:** Keep the existing evaluator and live/production decision path untouched. Add a separate orchestration layer over the already implemented `PaperNextBarFillEngineV1` and `PaperPositionLedgerV1`; derive idempotency from the append-only ledger rather than a second state file. Provide one adapter that converts a verified portfolio snapshot into the existing `RiskCheck("portfolio_exposure")` contract. A missing, corrupt, stale, or discontinuous lifecycle must never produce PASS.

**Tech Stack:** Existing Python modules, Decimal arithmetic, append-only JSONL ledger, existing `RiskGateV1` / `RiskPolicyV1`, pytest. No new dependency.

**Spec:** This plan is the approved-by-opt-out implementation brief for the HES Paper lifecycle vertical slice; it follows PR #613 → #614 → #615 and the current Paper-only safety contract.

## Global Constraints
- Paper-only; `execution_enabled=False`; `orders_placed=False`; no live order, capital movement, production/VPS/service/timer change, merge, or deployment.
- No candidate reference price may be treated as a fill; fill only at the contiguous next closed 15m candle open with adverse slippage.
- Evaluate the entry candle immediately after fill; if stop and target both touch, use the existing conservative stop-first rule.
- Single-writer only; maximum one open Paper position; no concurrency or multi-position enablement.
- No retroactive activation: candidates older than the explicit activation watermark are rejected.
- Require candidates to match the configured source, symbol, and timeframe scope; require chronological, contiguous, closed 15m bars with matching symbol; data gaps or corrupt ledgers fail closed.
- Reuse existing fill engine, ledger, sizing, Decimal, and RiskGate contracts; do not create a second journal or duplicate policy.
- Keep legacy theoretical candidate/outcome cohorts untouched and separate from actual-fill lifecycle outcomes.
- Keep all PRs Draft/HOLD and unmerged.

## Review Focus
- Candidate replay after restart: no duplicate open/close events and no second fill.
- Candidate ID collision or already-closed position: must not mutate the ledger.
- Entry-candle stop/target touch and adverse stop gap: immediate conservative close with modeled costs.
- Missing, corrupt, stale, or discontinuous bars/ledger: lifecycle status BLOCKED and portfolio RiskCheck UNKNOWN/FAIL, never PASS.
- Symbol/timeframe mismatch, pre-watermark candidate, and out-of-order bars: reject before mutation.

---

### Task 1: Specify lifecycle and RiskGate adapter with failing tests

**Files:**
- Create: `tests/strategy/test_paper_lifecycle_bridge_v1.py`

**Interfaces:**
- Consumes existing `PaperPositionLedgerV1`, `PaperNextBarFillEngineV1`, `RiskCheck`, and `RiskGateV1`.
- Produces the expected API for Task 2: `PaperLifecycleBridgeV1(ledger, engine, *, initial_equity, activation_watermark, max_hold_seconds=86400)`; `process_candidate(candidate, bars)`; `build_portfolio_exposure_check(snapshot, *, observed_at, market_data_observed_at=None, lifecycle_status="VERIFIED", max_age_seconds=900, max_total_risk_fraction="0.005", max_gross_exposure_fraction="1")`.

- [x] Write tests for new-candidate next-bar fill, immediate same-bar stop/target evaluation, multi-bar close, deterministic replay after restart, duplicate suppression, pre-activation rejection, symbol/timeframe candle-gap rejection, closed-candidate replay without bars, candidate-ID collision, symlinked lifecycle lock, and fail-closed/freshness-aware RiskGate adapter.
- [x] Run the focused tests and verify they fail because the bridge API does not exist.

### Task 2: Implement the Paper lifecycle bridge

**Files:**
- Create: `forward/paper_lifecycle_bridge_v1.py`
- Test: `tests/strategy/test_paper_lifecycle_bridge_v1.py`

**Interfaces:**
- `PaperLifecycleResult`: immutable result with `status`, `reason_codes`, `candidate_event_id`, `position_id`, `fill_price`, `exit_price`, `processed_bars`, and optional verified `snapshot`.
- `PaperLifecycleBridgeV1.process_candidate(candidate: Mapping[str, Any], bars: Sequence[Mapping[str, Any]]) -> PaperLifecycleResult`.
- Bridge uses the append-only ledger as sole lifecycle state; existing open/closed events keyed by `source_event_id` make replay idempotent.
- Bridge validates activation watermark, symbol, 15m timeframe, candle closure/OHLC, chronology and 900-second bar spacing before any new fill. A dedicated sidecar lock serializes bridge read/validate/append operations across processes; direct ledger writes must not race the bridge. A post-entry data gap returns BLOCKED and cannot emit a passing portfolio check.
- A new fill is followed immediately by `close_on_bar` on that same entry candle, then each subsequent contiguous closed candle until close or last available bar.
- An already-open position is resumed from its ledger event; an already-closed candidate returns ALREADY_RESOLVED without writing.
- No separate cursor/state journal; the caller supplies the complete contiguous bar suffix from the candidate's next bar so restart replay remains deterministic.

- [x] Implement only the behavior required by Task 1 tests.
- [x] Run focused tests and verify green.

### Task 3: Add fail-closed portfolio RiskCheck adapter

**Files:**
- Modify: `forward/paper_lifecycle_bridge_v1.py`
- Test: `tests/strategy/test_paper_lifecycle_bridge_v1.py`

**Interfaces:**
- `build_portfolio_exposure_check` returns the repository's existing `RiskCheck(name="portfolio_exposure", ...)`.
- PASS only for VERIFIED snapshots with positive equity, current lifecycle status, and open stop-risk/gross exposure within configured fractions.
- UNKNOWN for missing/corrupt/stale/future/gapped/invalid snapshots; FAIL for verified snapshots exceeding a policy cap. A market-data timestamp is required and must be no older than 900 seconds by default.
- Evidence reference contains only non-secret ledger status/event-count and validation reason codes.

- [x] Test the adapter with all other seven required RiskChecks and the existing `RiskGateV1(RiskPolicyV1())`: verified ledger allows risk evidence to pass; corrupt/missing/stale ledger forces RISK_REJECTED.
- [x] Run focused tests and verify green.

### Task 4: Document boundary, run full regression, and checkpoint

**Files:**
- Create: `docs/checkpoints/HES_PAPER_LIFECYCLE_BRIDGE_2026-12-11.md`
- Modify: `forward/paper_risk_context_v1.json` only to describe the bridge as an isolated candidate; do not mark it active or wired.
- Test: complete repository CI.

- [x] Record exact interfaces, replay/idempotency contract, activation watermark, single-writer boundary, risk evidence mapping, and remaining evaluator integration gate.
- [x] Run the full repository regression and all existing dashboard/browser workflows on the exact final head.
- [x] Perform a separate whole-branch self-review; keep Draft/HOLD and unmerged.

## Completion evidence
- Final exact branch head: `e177f1ab9af70da32c9dc901c726d797edee37a5`.
- Exact-head full repository regression: **1,868 passed, 106 subtests passed**.
- Exact-head Dashboard Single Path and Browser Render Smoke: success.
- Final state remains isolated and Draft/HOLD; no active evaluator wiring, merge, or deployment.
