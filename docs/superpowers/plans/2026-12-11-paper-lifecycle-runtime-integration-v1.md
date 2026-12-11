# Paper Lifecycle Runtime Integration V1 Implementation Plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Connect the existing evaluator candidate stream and canonical Gate.io closed 15m bars to the Paper Lifecycle Bridge, and feed a verified ledger-derived portfolio exposure check into the existing RiskGate without changing legacy theoretical outcomes.

**Architecture:** Add a small opt-in runtime adapter that reads the existing candidate JSONL and composes the existing Paper bridge, ledger, and RiskCheck adapter. The active evaluator calls it before gate evaluation; when disabled (the default), existing behavior is unchanged. When enabled, missing/corrupt/stale/gapped evidence produces UNKNOWN and therefore NO TRADE.

**Tech Stack:** Existing Python modules, Decimal, JSONL, pytest; no new dependencies.

**Spec:** docs/superpowers/specs/2026-12-11-paper-lifecycle-runtime-integration-design.md

## Global Constraints
- Paper-only; execution_enabled=False; orders_placed=False; no live orders, real capital, merge, deploy, production/VPS/service/timer changes.
- Reuse PaperLifecycleBridgeV1, PaperNextBarFillEngineV1, PaperPositionLedgerV1, RiskCheck, RiskGateV1, and RiskPolicyV1; no second lifecycle journal or cursor.
- Integration is disabled by default and requires explicit enabled=true plus positive operator-supplied exclusive activation watermark; candidates at or before it are rejected.
- No retroactive fills: a new candidate is eligible only against its immediate next closed 15m bar.
- Existing theoretical candidate/outcome journals and official acceptance cohort remain unchanged.
- Missing, corrupt, stale, future, symlinked, gapped, or unverified lifecycle evidence must never yield PASS.
- Preserve max one open Paper position; one new candidate per closed 15m candle; multiple eligible candidates for one candle block UNKNOWN rather than receiving an arbitrary priority. A position that occupied the candle open prevents same-candle re-entry even after restart.
- Enforce a hard maximum of three Paper entries per UTC day; never raise it through config.
- Use current UTC wall-clock time as the freshness reference, separate from candle observation time. Bound candidate journal reads to 2,048 records; missing open-candidate identity blocks UNKNOWN.
- Keep PR Draft/HOLD; no merge/deploy or production activation.

## Review Focus
- Missing, empty, symlinked, or corrupt ledger: missing/corrupt/symlinked must be UNKNOWN; only a pre-initialized regular empty file may represent a verified empty ledger.
- Candidate replay after restart: only an already-open position resumes; closed positions do not reopen; delayed unfilled candidates are never backfilled.
- Multiple eligible candidates on one candle: block UNKNOWN; never choose an arbitrary candidate.
- Same-candle restart after an earlier position exits: ledger history must still block a second entry at the already-consumed candle open.
- UTC daily cap: three actual Paper entries maximum; a fourth candidate is blocked and the cap cannot be configured above three.
- Wall-clock freshness: candle observation time and current UTC freshness reference remain distinct.
- Candidate identity absent for an open ledger position: lifecycle blocks and RiskGate rejects.
- Stale/future latest candle or a post-entry bar gap: RiskCheck UNKNOWN and NO TRADE.

---

### Task 1: Add runtime adapter tests first

**Files:**
- Create: tests/strategy/test_paper_lifecycle_runtime_v1.py

**Interfaces:**
- Expected runtime API: run_paper_lifecycle_runtime(*, candidates_path, ledger_path, config_path, bars, observed_at, freshness_reference_at=None) -> PaperLifecycleRuntimeResult.
- Result fields: status, reason_codes, processed_candidate_ids, lifecycle_results, snapshot, and optional portfolio_check.
- Disabled config returns DISABLED with no filesystem mutation and no check.
- Enabled config with missing/invalid watermark or ledger returns BLOCKED with RiskCheck(name="portfolio_exposure", state="UNKNOWN").

- [ ] Write tests for disabled no-op, enabled first-next-bar fill, delayed candidate rejection/no backfill, open-position restart resume, multiple eligible candidates on one bar (UNKNOWN), same-candle restart/no-reentry, three-entry UTC daily cap and hard ceiling, missing/corrupt/symlinked ledger, missing candidate identity for an open position, stale/future wall-clock market-data timestamp, exclusive watermark equality, bounded candidate journal replay, and candidate authority/RiskGate-bypass flags.
- [ ] Run the focused tests and confirm the expected missing API failures.

### Task 2: Implement the isolated runtime adapter

**Files:**
- Create: forward/paper_lifecycle_runtime_v1.py
- Test: tests/strategy/test_paper_lifecycle_runtime_v1.py

**Interfaces:**
- run_paper_lifecycle_runtime(*, candidates_path: Path, ledger_path: Path, config_path: Path, bars: Sequence[Mapping[str, Any]], observed_at: datetime | int) -> PaperLifecycleRuntimeResult.
- Read existing candidate rows with bounded read_jsonl_records(limit=2048) / has_sealed_segments; do not create another journal. Missing open-candidate identity within the bounded window blocks UNKNOWN.
- Instantiate existing ledger, fill engine, and bridge from the existing Paper risk config.
- Process only preapproval-eligible, safety-disabled, in-scope candidates strictly after the explicit watermark; reject decision_authority/risk_gate_bypass flags.
- A new fill is considered only when candidate_time == latest_closed_bar.close_time - 900; multiple eligible candidates on that bar block UNKNOWN. Existing open candidates resume from the ledger's source_event_id. Ledger event history blocks re-entry if a position occupied that bar's open, even after same-bar exit and restart.
- Do not create a missing ledger; require a regular, non-symlink ledger file. A verified empty ledger is an explicitly pre-initialized zero-byte regular file.
- Return exactly one existing portfolio_exposure RiskCheck from build_portfolio_exposure_check; missing/corrupt/stale/future/gapped evidence is UNKNOWN, while verified exposure, max-open-position, or daily-cap breaches are FAIL. Enforce three entries per UTC day as a hard ceiling.
- Never arbitrate multiple candidates by identifier/order; block UNKNOWN. A position that occupied the current bar open blocks same-candle re-entry across restarts.

- [ ] Implement the minimal adapter after the tests fail for the missing API.
- [ ] Run focused runtime tests and verify green.

### Task 3: Connect the existing RiskGate contract

**Files:**
- Modify: forward/strategy_gate_pipeline_v1.py
- Test: tests/strategy/test_strategy_gate_pipeline_v1.py

**Interfaces:**
- Add optional paper_portfolio_check: RiskCheck | None = None to evaluate_risk_evidence and evaluate_gate_evidence.
- When provided, use it as the sole portfolio_exposure check; preserve the current isolated fallback when None.
- Extend the existing portfolio adapter only as needed to reject a full max-open-position capacity; do not add a second check name or modify RiskPolicyV1.REQUIRED.

- [ ] Test that an UNKNOWN runtime check forces RISK_REJECTED and final NO_TRADE.
- [ ] Test that a verified fresh PASS is passed through unchanged; a verified FAIL remains a risk failure (not UNKNOWN); UNKNOWN forces NO_TRADE; the required check set remains unique.
- [ ] Run the focused pipeline and runtime tests.

### Task 4: Wire the active evaluator behind the explicit opt-in flag

**Files:**
- Modify: scripts/run_strategy_policy_v2_forward_eval.py
- Modify: forward/paper_risk_context_v1.json
- Test: tests/strategy/test_paper_lifecycle_runtime_v1.py and existing evaluator contract tests.

**Interfaces:**
- Invoke the isolated evaluator helper using the existing CAND path, BASE/'paper_positions.jsonl', the code-root risk config, and already-loaded frames['15m']; pass current UTC wall-clock time separately for freshness.
- Pass the returned portfolio check to evaluate_gate_evidence only when runtime integration is enabled.
- Keep config default enabled=false and activation_watermark_epoch=null; no implicit activation.
- Keep legacy st['active'], OUT, theoretical outcomes, and official acceptance calculations unchanged.
- Add a compact runtime status to the existing evaluator report; do not add another durable journal.

- [ ] Test the evaluator's disabled no-op and enabled fail-closed wiring without starting the infinite evaluator loop.
- [ ] Run focused evaluator, pipeline, runtime, ledger, fill-engine, and bridge tests.

### Task 5: Checkpoint and exact-head validation

**Files:**
- Create: docs/checkpoints/HES_PAPER_LIFECYCLE_RUNTIME_2026-12-11.md
- Modify: docs/superpowers/plans/2026-12-11-paper-lifecycle-runtime-integration-v1.md to record exact completion evidence.
- Modify: .github/workflows/regression-suite.yml only to add the feature branch to the existing push trigger, so the existing canonical full-regression command runs on this isolated branch.

- [ ] Run bash scripts/run_regression_suite.sh on the exact final head.
- [ ] Run Dashboard Single Path and Browser Render Smoke on the exact final head.
- [ ] Review the full diff for accidental changes to legacy outcomes, live execution, or production/runtime behavior.
- [ ] Keep the new PR Draft/HOLD and unmerged; record all evidence and blockers.
