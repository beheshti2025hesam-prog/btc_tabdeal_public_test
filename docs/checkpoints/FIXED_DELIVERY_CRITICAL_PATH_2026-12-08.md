# HES Trade Agent — Fixed Delivery Critical Path
## 2026-12-08

## Immutable delivery constraint

The user explicitly states that the application delivery date must not be changed again. Treat the agreed date as immutable; do not silently reset, extend, or replace it.

**Date integrity warning:** The latest retrievable approved delivery date is **2026-11-26** (accepted 2026-11-19). Current date is 2026-12-08, so that date has already elapsed. No later approved delivery date was found in the accessible project/personal context. Do not invent a replacement date or claim that 2026-11-26 is still achievable. The project is overdue against the last recorded date; this must be escalated transparently while execution continues at maximum safe priority.

## Accepted delivery scope (preserve)

Delivery is a usable application, not a demo:
1. Tested dashboard/application.
2. Verified connection to the HES agent brain.
3. Validated charts and live market data.
4. Security and access-control checks.
5. Usable mobile experience.

Quality, security, and real tests must not be sacrificed to create the appearance of meeting the date.

## Infrastructure constraints

- Existing single VPS only; no second VPS.
- 40 GB HDD is the intended disk capacity baseline. Latest measured host was 80 GiB, so do not claim a resize has occurred.
- Canonical HES project/runtime target <10 GB; retain at least 8 GB operational reserve under a 40 GB budget.
- Gate.io public data remains the analysis source; exchange APIs remain execution-only.
- No live orders, leverage changes, deployment, merge, disk resize/reinstall, deletion, or backup policy bypass without explicit authorization.

## Delivery-first work ordering

### P0 — Make the existing product usable and verifiable
1. Establish exact current app entrypoint, deployment/release pointer, frontend build status, and actual user-facing route on the existing VPS using read-only inspection.
2. Prove the app connects to the persisted Mother runtime, not a mock/observer/report-only path.
3. Prove live Gate.io market snapshot → chart/API/UI with freshness, gap/staleness and error states visible; do not derive analysis from execution venue candles.
4. Validate authentication, access control, secrets handling, and safe default behavior. Dashboard must remain read-only unless explicitly authorized.
5. Run mobile viewport/browser checks on the actual app.
6. Build a single end-to-end release acceptance report with reproducible commands, commit IDs, screenshots/artifact references, and pass/fail results.

### P1 — Close critical correctness gates needed for safe delivery
1. Isolate a clean source branch; do not edit the materially dirty VPS checkout.
2. Complete PR #598/#599 authority and Mother runtime/Journaling/Replay validation; obtain independent review of exact code head.
3. Implement immutable source-artifact capture and source-to-decision Replay from PR #600 contract only if it is on the critical path to trustworthy app behavior; reuse canonical readers and avoid parallel infrastructure.
4. Fail closed on missing/stale market data, unverified replay evidence, unknown regime, unresolved confirmation, and Risk Gate veto.
5. Validate Paper path only. No live order activation.

### P2 — Necessary operational safeguards
1. Confirm backup timers and Dropbox recovery state without enabling/changing schedules without approval.
2. Prove independent recovery on a separate environment before any destructive storage work.
3. Complete byte-accurate scope-aware disk inventory and 40 GB budget simulation.
4. Reduce footprint only through reviewed retention/cleanup of proven reproducible artifacts; never delete unknown data to improve a metric.

### Defer until after usable app acceptance unless a blocker is demonstrated
- New strategy families/features, additional indicators, broad market expansion, cosmetic redesign, new integrations/providers, and noncritical training experiments.
- Do not chase >90% Paper win-rate or three-signal daily target by relaxing gates, cherry-picking samples, or altering statistics. These are evaluation goals, not a reason to block the core app shell or falsify delivery status.

## Current known blockers / evidence gaps (2026-12-08)

- Root VPS checkout is materially dirty; no tests or changes should be made there.
- PR #598/#599/#600 remain Draft/HOLD and unmerged.
- PR #599 code path has strong CI evidence, but no independent review; actual VPS snapshot emitted zero Trend candidates, so live Trend source binding is not proven.
- Immutable raw source artifact capture and full source-to-decision Replay remain unimplemented.
- Dropbox independent replacement-host/key restore is not proven; backup timers were observed inactive/disabled.
- HES raw directory was measured at approximately 11.5 GB, above the <10 GB target; some paths were inaccessible to the inspection identity.
- User-facing app delivery acceptance has not been demonstrated by this audit; do not claim the app is delivered.

## Execution policy

- Prioritize P0 before P1/P2 when work is independent and safe.
- Every change must have a narrow scope, isolated branch, tests, exact-head evidence, and rollback plan.
- Keep production VPS state unchanged until the release candidate is proven and deployment is explicitly authorized.
- Report blockers plainly; never hide overdue date status or manufacture a new deadline.
