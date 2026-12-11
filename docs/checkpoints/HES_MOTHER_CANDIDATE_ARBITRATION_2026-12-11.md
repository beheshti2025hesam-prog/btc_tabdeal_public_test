# HES Mother Candidate Arbitration V1 — 2026-12-11

## Objective
Resolve the remaining PR #617 blocker: when the Strategy Family Paper Lane produces more than one candidate, allow Mother to select one only if exactly one candidate passes every existing eligibility gate. Do not add a score, priority, strategy engine, or specialist.

## Reuse-first decision rule
A candidate is fully eligible only when the existing lane output already reports:
- `CONFIRMED_RISK_APPROVED_PAPER_ONLY`;
- a confirmed LONG/SHORT confirmation state;
- `RISK_APPROVED`;
- 1m precision entry ready;
- no news veto flags;
- Paper candidate generation authorized;
- decision authority, live execution, and order flags all false.

Selection:
1. Exactly one fully eligible candidate → select it and record `UNIQUE_FULLY_GATED_CANDIDATE`.
2. More than one fully eligible candidate → select none; return `MULTIPLE_ELIGIBLE_CANDIDATES_REVIEW_REQUIRED`.
3. One candidate total but not fully eligible → preserve it as diagnostic-only, not as an approved signal.
4. Multiple candidates with no unique fully eligible candidate → select none.

No ordering by variant name, input/list order, arbitrary tie-break, or uncalibrated quality score. The existing quality score remains unavailable/None.

## Scope and safety
- Reuses existing `strategy_family_paper_lane_v1`, router, confirmation, risk, news, and precision-entry evidence.
- No new specialist, agent, model, journal, cursor, framework, or paid service.
- Mother specialists continue to consume the lane's selected candidate; no change to RiskGate or execution authority.
- Paper-only candidate authority remains separate from decision authority and live execution.
- No activation of PR #617 Paper runtime, no live orders, no real capital, no VPS/service/timer changes, no merge or deployment.

## Validation
- Added tests for a two-candidate case with exactly one fully gated candidate (unique selection) and a two-candidate case where both pass (fail-closed ambiguity).
- Exact-head full regression and dashboard/browser workflows are required before considering this PR complete.

## Exact-head validation and live read-only observation
- Validated implementation head: `96ace22cbc631484a3644a4e1d9d7035dde38419`.
- Full repository regression: **1,892 passed; 106 subtests passed**.
- Dashboard Single Path: success.
- Browser Render Smoke: success.
- Read-only VPS sample (last 300 raw rows of `data/forward/trade_journal_v2.jsonl`): 135 Mother decision events; one two-candidate lane event. Both candidates were blocked by `NEWS_SOURCE_COVERAGE_INCOMPLETE`, so neither was eligible. This confirms that ambiguity must not be resolved by arbitrary ranking and that the news-coverage veto remains a separate blocker.
- PR #619 remains OPEN/DRAFT/HOLD, unmerged and undeployed; PR #617 runtime remains disabled.
