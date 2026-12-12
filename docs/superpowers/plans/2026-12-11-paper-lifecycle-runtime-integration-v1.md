# Paper Lifecycle Runtime Integration V1 Implementation Plan

> Implementation checklist and exact evidence for PR #617. This plan preserves the Paper-only boundary and does not authorize activation, merge, or deployment.

**Goal:** Connect the existing evaluator candidate stream and canonical Gate.io public Spot BTC_USDT closed 15m bars to the Paper Lifecycle Bridge, and feed verified ledger-derived portfolio evidence into the existing RiskGate without changing legacy theoretical outcomes.

**Architecture:** The opt-in runtime adapter reuses the existing candidate JSONL, Paper bridge, next-bar fill engine, append-only position ledger, and RiskCheck adapter. The active evaluator calls it before gate evaluation. Default config remains disabled; explicit operator activation is required.

**Tech Stack:** Existing Python modules, Decimal, JSONL, pytest; no new dependencies.

**Spec:** docs/superpowers/specs/2026-12-11-paper-lifecycle-runtime-integration-design.md

## Global constraints
- Paper-only; execution_enabled=False; orders_placed=False; no live orders, real capital, merge, deploy, production/VPS/service/timer changes.
- Reuse PaperLifecycleBridgeV1, PaperNextBarFillEngineV1, PaperPositionLedgerV1, RiskCheck, RiskGateV1, and RiskPolicyV1; no second lifecycle journal or cursor.
- Integration is disabled by default. Activation requires enabled=true and a positive exclusive watermark; candidates at or before it are rejected.
- New fills are permitted only against the immediate next closed 15m bar. Delayed candidates are never backfilled.
- Preserve the existing theoretical candidate/outcome journals and official acceptance cohort unchanged.
- Missing, corrupt, stale, future, symlinked, gapped, or unverified lifecycle evidence must never yield PASS.
- Maximum one open Paper position. Multiple eligible candidates for one candle block UNKNOWN rather than receiving an arbitrary priority.
- Ledger history blocks a second entry at a candle open already occupied by a position, even if that position exits later in the same candle and the process restarts.
- Maximum three actual Paper entries per UTC day; this is a hard ceiling and cannot be configured higher.
- Market freshness is checked against current UTC wall-clock time, separately from candle observation time; hard maximum age is 900 seconds.
- Candidate journal reads are bounded to 2,048 rows. If an open candidate identity is outside the verified window, block UNKNOWN.
- Keep PR #617 Draft/HOLD; no merge, deployment, production activation, or VPS changes.

## Review focus
- Missing/corrupt/symlinked ledger and symlinked candidate journal fail closed.
- Only a pre-initialized regular empty ledger can represent a verified empty portfolio.
- Restart resumes an already-open candidate only; closed candidates never reopen.
- Multiple eligible candidates for one candle block UNKNOWN.
- Same-candle exit plus restart cannot create a second entry at that candle's open.
- A fourth UTC-day entry is blocked; config cannot raise the three-entry ceiling.
- Freshness cannot be relaxed above 900 seconds and uses a separate current UTC reference.
- Candidate identity missing from the bounded journal window blocks UNKNOWN.
- Candidate authority/RiskGate-bypass flags or live-execution flags are rejected at both runtime and bridge boundaries.
- A verified portfolio/daily-cap breach is FAIL; missing or untrusted evidence is UNKNOWN.

---

### Task 1: Runtime contract tests

**Files**
- tests/strategy/test_paper_lifecycle_runtime_v1.py
- tests/strategy/test_paper_lifecycle_bridge_v1.py

- [x] Cover disabled no-op, immediate next-bar fill, delayed/pre-activation rejection, exclusive watermark equality, restart resume, same-candle no-reentry, multiple-candidate UNKNOWN, three-entry UTC cap and hard ceiling, max-age hard ceiling, bounded journal replay, missing/corrupt/symlinked ledger, symlinked candidate journal, missing open-candidate identity, stale/future wall-clock freshness, authority/bypass flags, and evaluator call boundary.
- [x] Run exact-head regression; final code head e06609ee14d3e55d950484233583dca3f789b134 passed 1,890 tests and 106 subtests.

### Task 2: Isolated runtime adapter

**Files**
- forward/paper_lifecycle_runtime_v1.py
- tests/strategy/test_paper_lifecycle_runtime_v1.py

- [x] Implement run_paper_lifecycle_runtime(*, candidates_path, ledger_path, config_path, bars, observed_at, freshness_reference_at=None).
- [x] Reuse bounded read_jsonl_records(limit=2048), has_sealed_segments, existing Paper bridge, fill engine, and ledger.
- [x] Require explicit exclusive watermark, immediate next bar, regular non-symlink ledger, candidate preapproval, disabled execution flags, and no authority/RiskGate bypass.
- [x] Resume open positions idempotently; derive candle occupancy and daily entry count from the same append-only ledger.
- [x] Enforce max one open position, one eligible candidate per candle (otherwise UNKNOWN), three UTC-day entries, and 900-second freshness hard ceiling.
- [x] Return one portfolio_exposure RiskCheck. Verified cap breaches are FAIL; missing/corrupt/stale/future/gapped evidence is UNKNOWN.

### Task 3: Existing RiskGate contract

**Files**
- forward/strategy_gate_pipeline_v1.py
- tests/strategy/test_strategy_gate_pipeline_v1.py

- [x] Add optional paper_portfolio_check to evaluate_risk_evidence and evaluate_gate_evidence.
- [x] Reuse the single existing portfolio_exposure check; do not add a duplicate check or alter RiskPolicyV1.REQUIRED.
- [x] Preserve verified FAIL as a risk failure (not UNKNOWN); UNKNOWN forces RISK_REJECTED and final NO_TRADE.
- [x] Verify required check names remain unique.

### Task 4: Active evaluator opt-in wiring

**Files**
- scripts/run_strategy_policy_v2_forward_eval.py
- forward/paper_risk_context_v1.json
- tests/strategy/test_paper_lifecycle_runtime_v1.py

- [x] Add a small evaluator helper that passes the existing CAND path, BASE/paper_positions.jsonl, code-root risk config, and already-loaded canonical bars.
- [x] Pass current UTC wall-clock freshness separately from candle observation time.
- [x] Keep config enabled=false and activation_watermark_epoch=null; no implicit activation.
- [x] Keep legacy state, theoretical outcomes, candidate reference prices, and acceptance calculations unchanged.
- [x] Add a compact runtime summary to the existing evaluator report without creating another journal.
- [x] Test the evaluator call boundary without starting its infinite loop.

### Task 5: Checkpoint and validation

**Files**
- docs/checkpoints/HES_PAPER_LIFECYCLE_RUNTIME_2026-12-11.md
- docs/superpowers/plans/2026-12-11-paper-lifecycle-runtime-integration-v1.md
- .github/workflows/regression-suite.yml

- [x] Add the feature branch to the existing regression workflow push trigger; no workflow command or action pin was changed.
- [x] Review diff for legacy-outcome mutation, live execution, production runtime, duplicate journals, and bypass paths.
- [x] Keep PR #617 OPEN/DRAFT/HOLD, based on PR #616 branch, unmerged and undeployed.
- [x] Exact implementation-head evidence: HES Full Regression Gate success; 1,890 passed + 106 subtests; Gate.io Dashboard Full Repository Regression success; Dashboard Single Path success; Browser Render Smoke success.
- [x] Checkpoint documentation head 816ec9ad85d44803522997f0fb20047f500c13c3 also passed exact-head HES Full Regression, full repository pytest, Dashboard Single Path, and Browser Render Smoke; 1,890 tests +106 subtests.

## Remaining work after this PR
1. Upstream Mother arbitration must produce one eligible candidate per candle; multiple candidates currently fail closed.
2. Add the Paper positions and portfolio-risk view to the dashboard.
3. Independent review of the complete #613 → #617 dependency chain.
4. Only after explicit approval: set the activation watermark and enable Paper runtime. Never enable live execution through this path.
