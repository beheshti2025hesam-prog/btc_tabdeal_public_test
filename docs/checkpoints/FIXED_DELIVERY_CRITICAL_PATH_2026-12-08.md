# HES Trade Agent — Fixed Delivery Critical Path
## Canonical plan revision — 2026-12-08

## Immutable delivery date — source of truth

**FINAL USER-APPROVED APPLICATION DELIVERY: 1 Bahman 1405 / Thursday 21 January 2027.**

This date is immutable. It replaces obsolete dates including 19 November 2026, 26 November 2026 and any other conflicting old schedule. Never ask the user to repeat or reconfirm it. Every task, status, risk and priority must be measured against 2027-01-21. Do not silently extend, replace, or renegotiate it.

As of 2026-12-08, there are 44 calendar days remaining. The user explicitly states that no further date change is possible.

## Approved reverse plan (45-day plan established 2026-12-07)

| Dates | Milestone | Delivery gate |
|---|---|---|
| 7–10 Dec 2026 | Scope/status lock | Freeze delivery scope, verify actual product status, blockers and dependencies |
| 11–15 Dec | Recovery and security | Backup/recovery evidence, access control, secrets, safe failure modes |
| 16–22 Dec | Core and Mother integration | Real Mother runtime connection, strategy/risk/confirmation boundaries, Journal/Replay |
| 23–29 Dec | Application and UI | Dashboard, Command Center, charts, Gate.io live data, mobile UX |
| 30 Dec–5 Jan 2027 | Testing and training | Integration/regression, paper-only validation, training workflow |
| 6–12 Jan | Intelligence validation | Regime/strategy/news/risk evidence and statistical validation |
| 13–17 Jan | Release Candidate | Feature freeze, exact-head build, security and rollback checks |
| 18–20 Jan | Final acceptance | End-to-end user acceptance, production readiness, documented go/no-go |
| **21 Jan 2027** | **DELIVERY** | **Application handoff** |

The initial 7–10 December scope/status-lock window is in progress/partially elapsed; close its remaining inventory and blocker work immediately, but do not move any later milestone or delivery date. Overlap independent safe work where needed; do not hide schedule risk.

## Delivery scope (minimum acceptable usable product)

1. Working dashboard/application, not a mock/demo.
2. Verified connection from authenticated Command Center to the intended persisted Mother runtime.
3. Live Gate.io market data flowing to chart/API/UI with freshness, gap, stale and error states.
4. Security/access-control and secret-handling checks.
5. Usable mobile experience.
6. Paper-only trading decision path and auditable Journal; execution disabled by default.
7. Reproducible release build, rollback evidence, and acceptance report.

Quality, security, and truthful test evidence are mandatory. Never manufacture a pass or relax a gate to meet the date.

## Infrastructure invariants

- Existing single VPS only; no second VPS.
- 40 GB HDD is the intended disk capacity baseline. Last measured host was 80 GiB; do not claim a resize has occurred.
- Canonical HES project/runtime target <10 GB; retain at least 8 GB operational reserve under a 40 GB budget.
- Gate.io public data remains the analysis source; exchange APIs remain execution-only.
- No live orders, leverage changes, deployment, merge, disk resize/reinstall, deletion, or backup policy bypass without explicit authorization.

## Priority order against the fixed date

### P0 — Release blockers (work first)
1. Stabilize the deployed dashboard and actual registered APIs; investigate observed transient HTTP 503 and News age/freshness inconsistency.
2. Prove authenticated Command Center → Mother request → response/history end-to-end using secure test auth, without exposing credentials or placing orders.
3. Prove live Gate.io snapshot → chart/API/UI, including freshness, gap detection and fail-closed behavior.
4. Validate actual public hostname/routing and browser/mobile rendering.
5. Prove the deployed dashboard is wired to the intended persisted Mother runtime, not a mock, stale observer, or report-only path.
6. Produce reproducible release acceptance evidence.

### P1 — Critical correctness/security
1. Isolate a clean source branch; do not edit the materially dirty VPS checkout.
2. Complete PR #598/#599 authority, Mother runtime/Journaling/Replay validation and independent review of exact code head.
3. Implement immutable source-artifact capture and source-to-decision Replay from PR #600 contract if needed for trustworthy app behavior; reuse canonical readers.
4. Fail closed on missing/stale market data, unknown regime, unresolved confirmation, unverified replay evidence and Risk Gate veto.
5. Validate Paper path only. No live order activation.

### P2 — Operational safety, parallel where independent
1. Confirm backup timers and Dropbox recovery state without enabling/changing schedules without approval.
2. Prove independent recovery before destructive storage work.
3. Complete byte-accurate disk inventory and 40 GB budget simulation.
4. Reduce footprint only through reviewed retention/cleanup of proven reproducible artifacts; never delete unknown data.

### Deferred until after release acceptance unless a blocker is demonstrated
- New strategy families/features, additional indicators, broad market expansion, cosmetic redesign, new integrations/providers, and noncritical training experiments.
- Do not chase >90% Paper win-rate or three-signal daily target by relaxing gates, cherry-picking samples, or altering statistics. These are evaluation goals, not a reason to block the core usable application.

## Current known blockers / evidence gaps (2026-12-08)

- Root VPS checkout is materially dirty; do not run tests or make code changes there.
- PR #598/#599/#600 remain Draft/HOLD and unmerged.
- PR #599 has strong CI evidence, but no independent review; actual VPS snapshot emitted zero Trend candidates, so live Trend source binding is not proven.
- Immutable raw source artifact capture and full source-to-decision Replay remain unimplemented.
- Dropbox independent restore on a separate environment is not proven; backup timers were observed inactive/disabled.
- HES raw directory was measured at approximately 11.5 GB, above the <10 GB target; some paths were inaccessible to the inspection identity.
- Dashboard service is active at 127.0.0.1:8765 and GET / plus assets returned 200 in read-only audit.
- Command Center history returned 401 without a session; authenticated end-to-end interaction remains unverified.
- Public routing has not been validated against the actual configured hostname.
- News finding age was ~4,095 minutes but labeled recent; investigate before News can influence directional decisions.
- A sequential smoke run observed one 503 response; reproduce and identify exact endpoint/error.
- Mobile meta/UI exists, but real browser/device acceptance is outstanding.
- App is not declared delivered until every release gate passes.

## Execution and reporting policy

- P0 delivery blockers before noncritical development; overlap only independent safe work.
- Every change needs narrow scope, isolated branch, tests, exact-head evidence, and rollback plan.
- Keep production VPS state unchanged until the release candidate is proven and deployment explicitly authorized.
- Report schedule risk and blockers plainly. Never hide, invent, or move the 1 Bahman deadline.
- At each work session, begin by calculating remaining calendar days to 2027-01-21 and selecting the highest-impact unblocked P0.
