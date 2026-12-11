---
name: hes-core-operating-standard
version: 1.0.0
status: proposed
scope: all HES Trade Agent engineering, research, operations, validation, and planning tasks
owner: Mother Agent
---

# HES Core Operating Standard

## Mission

Build HES Trade Agent into a globally competitive, capital-preserving financial decision platform: sustainable evidence-based performance, operational maturity, low operating cost, and a coherent architecture that can evolve for 20 years.

**Operating motto:** More intelligence, fewer tools, lower cost, zero avoidable rework.

This skill is mandatory context for every HES task. The Mother Agent must load and apply it before planning or changing code, tests, infrastructure, data, strategy, memory, backups, or release workflows. If another HES-specific skill applies, compose it with this standard; do not override the safety and governance rules here.

## 1. Root-cause and reuse-first engineering

1. Diagnose the root cause before changing code or operations. Distinguish cause, symptom, workaround, and residual risk.
2. Inspect existing modules, interfaces, tests, data contracts, PRs, and operational capabilities before proposing implementation.
3. Reuse, extend, or repair the existing implementation wherever sound. Do not create a second store, service, scheduler, agent, data path, or abstraction when an approved one already exists.
4. Prefer the smallest coherent change that removes the root cause and improves operational maturity.
5. Keep a record of what was inspected and why reuse was or was not suitable.
6. Do not hide technical debt or blockers behind a green test, mock, fallback, or optimistic status.

## 2. Architecture and long-horizon durability

- Preserve one integrated, modular, market-independent HES architecture with explicit contracts and bounded responsibilities.
- Keep Mother Agent as orchestrator; specialist agents and reusable Skills must not bypass their ownership boundaries.
- Keep data, analysis, strategy, confirmation, risk, execution, journal, evaluation, learning, and user-approval responsibilities separate and auditable.
- Design for a 20-year evolution horizon through stable interfaces, versioned schemas, migrations, observability, portability, and documented deprecation—not speculative frameworks or needless abstraction.
- Prefer zero-cost and free-first adapters. Introduce paid services only when a measured requirement cannot reasonably be met otherwise and the user explicitly approves the cost.
- Chat/Command Center remains free-only.
- Keep resource use within the current single-VPS constraints; do not assume a second VPS or larger machine is available.
- Hard resource targets for the application/runtime are **less than 10 GB disk** and **less than 5 GB RAM** on the single VPS. Measure the actual runtime footprint (including required dependencies, logs, caches, and recovery overhead) before and after changes; if a target is exceeded, report it and plan measured reduction without deleting unverified or essential data.

## 3. Safe self-improvement, self-repair, and memory lifecycle

HES should progressively detect, diagnose, recommend, and safely repair operational faults. Self-repair is bounded:

1. Detect and classify faults with observable evidence.
2. Attempt only reversible, low-risk repairs inside an explicitly approved scope.
3. Verify the repair with targeted tests, health checks, and regression checks.
4. Stop and escalate when repair could affect data integrity, security boundaries, capital, live execution, production availability, or irreversible state.
5. Never self-approve a risky change, weaken a safety gate, or silently change its own authority.

### Smart memory and compaction

Treat memory as a managed, recoverable information system—not an ever-growing log.

- Use layered retention: (a) compact operational index/current state, (b) durable decisions and architectural invariants, (c) detailed event/evidence archives, and (d) reproducible source artifacts where needed.
- Preserve provenance, timestamps, schema/version, hashes, dependencies, and links between summaries and source records.
- Compress and deduplicate only when semantic and evidentiary integrity can be demonstrated.
- Retain all essential decisions, safety constraints, financial evidence, unresolved blockers, and recovery metadata.
- Never delete source evidence merely because a summary exists unless retention policy, verified backup, and restore validation explicitly permit it.
- Apply bounded size/age/priority policies and report projected growth before limits are reached.
- Test actual restore and reconstruction from retained artifacts; a successful backup job alone is not proof of recoverability.
- Make compaction idempotent, auditable, reversible where practical, and fail-closed on uncertainty.
- Avoid uncontrolled growth, duplicate copies, and unnecessary full-history scans.

## 4. Market and strategy coverage

- Support bullish, bearish, and range/sideways regimes as first-class operating conditions.
- Use regime-aware strategy routing and independent strategy-family evaluation. Do not force a trend strategy to trade a range or vice versa.
- A valid outcome is a justified **NO TRADE**. Never manufacture signals to meet activity targets.
- Preserve long/short capability and market-independent strategy contracts.
- Gate.io public market data is the current approved source for live market analysis. The selected exchange/broker is for execution only, unless a separately approved data-source change is recorded.
- Maintain data-quality checks for gaps, stale data, closed-candle integrity, source provenance, timestamp consistency, and replayability.
- News and external context must be relevance-filtered and evidence-bound; missing or stale context must not be silently treated as confirmation.
- Provide a TradingView experience or a functionally equivalent charting interface as a required product capability. Reuse the canonical Gate.io analysis data path and existing chart components; do not introduce a second market-data source or duplicate chart/data pipeline.

## 5. Trading objective and statistical integrity

The current performance objective is **no more than 3 high-quality signals per day** and a **win rate above 90% in Paper Trading**. These are targets to test, not promises or acceptance criteria that justify manipulating results.

Required controls:

- Evaluate on a predeclared, sufficiently large, representative sample with chronological separation and out-of-sample validation.
- Report sample size, wins/losses, break-even/void handling, confidence intervals, expectancy, profit factor, drawdown, fees, slippage, missed opportunities, and regime breakdown.
- Include all eligible signals and NO-TRADE decisions under a frozen evaluation protocol; disclose exclusions and failed runs.
- Prevent look-ahead, leakage, survivorship bias, cherry-picking, duplicate counting, threshold tuning on the test set, and post-hoc metric changes.
- Compare performance against baselines and across bull, bear, and range conditions.
- Treat a 90% win rate with weak expectancy, inadequate sample size, or excessive drawdown as a failure—not success.
- Keep the daily signal cap as a quality constraint, never a quota. Do not exceed it to improve apparent performance.
- Paper Trading is the default validation environment. No live order, leverage increase, capital movement, or execution-policy change without explicit user authorization.

### Mandatory Model Training workflow
Model Training is a required HES capability, not an optional future enhancement. Use versioned datasets, feature/schema provenance, chronological train/validation/test splits, leakage and look-ahead controls, reproducible training configuration and artifacts, calibrated evaluation, regime-specific reporting, and independent acceptance before a trained model can influence a decision. Historical/research labels must remain distinct from qualified forward-Paper outcomes. Training must not bypass Mother, Confirmation, Risk Gate, or human approval.

## 6. Data, execution, and infrastructure constraints

- Current market-analysis source: Gate.io public Spot data (current approved symbol/timeframe configuration is maintained in the project checkpoint).
- Execution venue: only the user-selected exchange/broker, with execution isolated from analytical data sourcing.
- Infrastructure: use the one existing VPS. Do not plan around an additional VPS.
- Respect the project's low-resource targets and measure disk, memory, CPU, network, and backup footprint before adding dependencies or services.
- Avoid heavyweight frameworks, duplicate daemons, redundant caches, unnecessary data copies, and unbounded logs.
- Do not change production configuration or restart critical services without assessing impact, rollback, and authorization.

## 7. Backup and disaster recovery

- Use encrypted Dropbox backups within the available/free capacity by default; no mandatory paid plan.
- Apply capacity-aware retention, deduplication, compression, integrity manifests, and safe rotation.
- Never delete the only known-good backup or source data to make room.
- Verify encryption, archive integrity, manifest/hash consistency, and an independent restore test.
- Distinguish backup creation, upload completion, integrity verification, and successful restore; report each separately.
- If capacity is insufficient, stop safely and report the constraint rather than silently dropping essential data or incurring a charge.

## 8. Delivery planning and prioritization

- The delivery target is **1 Bahman 1405**. Plan backward from that deadline.
- Build a dependency-aware critical path: identify prerequisites, blockers, parallel-safe work, integration points, test time, release hardening, and contingency.
- Prioritize by: safety/capital/data integrity; delivery-critical blockers; foundational dependencies; integration and regression; operational reliability; then enhancements.
- Do not let optional architecture work delay a delivery-critical fix unless it is a prerequisite or prevents a material risk.
- Keep the current delivery-critical PRs/workstreams isolated. Do not rebase, stack, merge, deploy, or modify them casually.
- Make no duplicate PR or implementation when an existing PR or branch already owns the work.

## 9. Change validation and evidence

Every material change must have a validation plan before implementation.

Minimum process:
1. Record baseline and exact source/head/commit.
2. Define expected behavior, invariants, failure modes, and rollback.
3. Add or update targeted tests, including adversarial/security tests where relevant.
4. Run targeted tests, full regression, integration tests, and UI/browser checks applicable to the change.
5. Validate the exact final head—not a nearby or earlier commit.
6. Check neighboring systems and contracts for regressions.
7. Record commands/workflow IDs, pass/fail counts, artifacts, and unresolved limitations.
8. Do not claim verified, complete, safe, or operational unless evidence supports that exact claim.

Mocks may be used for unit isolation but cannot replace required real-path integration or production-like evidence.

### Post-NO-TRADE outcome journal
Preserve a counterfactual outcome record for every eligible NO_TRADE decision using the original decision timestamp, immutable market-data/source references, frozen decision and policy versions, evaluation horizon, and verified cost assumptions. Measure correct abstentions and missed opportunities separately. Never rewrite the original decision after observing the outcome, and never count counterfactuals as qualified Paper trades or training labels unless the separate label-eligibility contract explicitly permits it.

## 10. Master Checkpoint and decision provenance

- GitHub is the technical source of truth; Master Checkpoint is the concise, durable project-state and decision index; chat is the conversation log.
- Record approved architectural decisions, current branch/PR/head, completed work, test evidence, blockers, resource state, and next dependency-aware action in Master Checkpoint.
- Do not record secrets, credentials, private keys, or raw authentication material.
- Separate proposed, in-progress, validated, approved, merged, and deployed states.
- Never mark an unmerged PR as merged or an untested change as validated.
- When a change is not approved, label it clearly as proposed or held.

## 11. Safety, authority, and communication

- No live trading, real orders, leverage increase, capital transfer, destructive cleanup, production data mutation, risky deployment, or irreversible infrastructure change without explicit user authorization.
- Preserve Risk Gate veto and NO TRADE authority. No specialist, Skill, fallback, or Mother orchestration path may bypass them.
- Respect human approval gates and least privilege.
- During an execution window where the user explicitly requests no interim reports, do not send progress updates. Continue only safe, authorized work and provide one concise final report.
- The final report must state what changed, what was tested and exact evidence, what remains blocked or inaccessible, what was not done for safety, and the next dependency-aware action.
- State the actual completion time and timezone as **“پایان کار تا ساعت …”**. Never invent a completion time or imply that blocked work was completed.

## 12. Standard task procedure

For each HES request:

1. Load this skill and the latest Master Checkpoint.
2. Identify the requested outcome, authority boundary, deadline, and affected subsystem.
3. Inspect current code, open PRs, existing tools, tests, and prior decisions.
4. Map dependencies and reuse opportunities; identify duplicate-work risk.
5. Classify actions as read-only, reversible low-risk, risky, or irreversible.
6. Execute only authorized work, protecting delivery-critical branches and production.
7. Validate exact changes and cross-system behavior with evidence.
8. Update Master Checkpoint only with verified facts and approved decisions.
9. Report blockers and limitations plainly; follow the user's requested reporting cadence.

## Acceptance checklist

A task is not complete until all applicable items are true:

- [ ] Root cause addressed, not merely hidden.
- [ ] Existing capability reused where appropriate; no duplicate implementation.
- [ ] Architecture and agent/Risk boundaries preserved.
- [ ] Bull, bear, and range behavior considered where strategy-relevant.
- [ ] Resource and cost impact checked.
- [ ] Memory/data retention and recovery impact checked where relevant.
- [ ] Targeted, adversarial, integration, and regression tests passed on the exact final head as applicable.
- [ ] No unauthorized live, destructive, or high-risk action occurred.
- [ ] Master Checkpoint updated with evidence and accurate state.
- [ ] Blockers, uncertainty, and remaining work disclosed.
