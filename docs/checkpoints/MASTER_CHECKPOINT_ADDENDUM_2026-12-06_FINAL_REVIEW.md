# HES Trade Agent — Final Review Checkpoint
## 2026-12-06

Status: technical review, isolated audit-harness correction, and CI verification. No strategy-policy code, Range thresholds, preregistered holdout rules, runtime release, service state, Paper/Live authorization, or orders were changed.

## 1. PR #592 — Range observer snapshot binding

- Exact head: `7d686fb135206333f2b8bdcf17418b001005476d`.
- State: Draft / open / unmerged.
- Exact-head CI: 3/3 workflows successful.
- Review: no blocking defect found in the changed snapshot-binding path. The observer and Paper-lane adapter independently recompute the bounded 15m/1h/4h OHLCV hashes from Mother's loaded snapshot and require exact hash/count equality. The added negative tests cover self-consistent but mismatched hashes.
- No formal independent GitHub reviewer approval is recorded. Keep the PR Draft and do not merge automatically.

## 2. PR #593 — Mother structural evidence and v3 research policy

- Exact head at final verification: `f89e750f278782fa51530f667d8057ab38067f93`.
- Base: PR #592 head `7d686fb135206333f2b8bdcf17418b001005476d`.
- State: Draft / open / unmerged.
- Exact-head CI: 3/3 workflows successful; full repository suite: **1,834 passed, 84 subtests passed**.
- The fail-closed checks for malformed event kinds/directions and timestamps remain in place. No independent reviewer approval is recorded.

### Historical replay/audit harness — corrected and regression-tested

The audit previously built all structure events once using the final dataset timestamp, then reused those events for earlier snapshots. This conflicted with the v3 policy's future-event validation.

Correction committed on the PR branch:
- Each historical snapshot now slices only swings confirmed by that snapshot.
- Structure events are rebuilt with that snapshot's own `observed_at`.
- The audit explicitly guards against any directional event whose observed timestamp differs from the current snapshot.
- Added regression coverage for per-snapshot event timestamps and exclusion of not-yet-confirmed swings.

The first CI run caught a small test contract mismatch (list versus tuple); it was corrected by making the helper return immutable tuple evidence. The latest exact-head full repository run passes: **1,834 passed, 84 subtests passed**. The other two workflow checks also pass.

This resolves the identified historical replay timestamp defect in the audit harness. It does not validate or accept policy v3, authorize strategy candidates, or change any registered holdout rule.

### Holdout preregistration mismatch

- Forward holdout preregistration freezes implementation commit `8d8621b150bf4027f34b8f0a6c890c47db206b19`.
- Current PR #593 head `f89e750f278782fa51530f667d8057ab38067f93` is later than that frozen implementation and includes subsequent policy/test and audit-harness changes.
- The preregistration explicitly says a required code change invalidates that holdout and requires a new preregistration before replacement collection.
- The frozen commit predates the later event-collection hardening; the current head cannot silently replace it. Do not start the registered holdout with either version until the protocol/code pairing is reconciled through a new, explicit preregistration. Keep all existing rule values unchanged unless the owner explicitly approves a new protocol.

## 3. Forward Range collector readiness

- The 15m, 1h and 4h Gate.io feed services were active at the latest VPS check.
- The existing `hes-range-strategy-v2-shadow.timer` runs the v2 shadow runner every 15 minutes. The Mother journal writer also has its own 15-minute timer.
- No dedicated v3 forward-holdout collector service/timer or v3 capture job was found.
- The warm-up archive remains intact. Its manifest SHA-256 was independently verified as `25d6d73c111a02244d4e86fe5e87e01748c68071f7384d186925734bde9462c2`. A temporary restore drill copied all six warm-up/REST files and verified every size and SHA-256; all matched. The source archive was unchanged.
- This restore drill validates the holdout warm-up archive only; it does not authorize deleting other project files.

## 4. Candidate → Mother → Journal

- The Trend path has an earlier real E2E proof: a historical Trend SHORT candidate flowed through Mother, News/Confirmation/Risk failed closed, Mother returned NO_TRADE, and the witnessed journal writer appended and read back one verified Mother decision.
- Range is not yet a real strategy-family candidate path. The current family lane deliberately excludes the legacy indicator Range variant from its candidate list. The accepted Range v2 path remains a non-authorizing research observation/Confirmation-Risk diagnostic; the journal can retain that observation, but it is not a Range candidate selected by Mother.
- Therefore, the requested Range Candidate → Mother → Journal proof remains open. Do not grant Range candidate authority as a shortcut.

## 5. Learning provenance and A/B evidence

- The existing Blackbox Experience Memory v1 ledger is append-only and must not be rewritten. A versioned v2 projection is still required to separate Mother-trace provenance from execution/outcome provenance and to normalize family identity. In the existing v1 collector, some decision/family records derive `family_id` from `policy_version`; this must be corrected in the new projection, not by mutating v1 history.
- The latest recorded learning report has 137 candidate/outcome matches: 0 gate-approved and 137 gate-rejected. The prior audit identifies 96 complete-provenance pairs and 41 incomplete-provenance pairs; the 41 remain research-only.
- The latest paired A/B used identical frozen market and News inputs at 2026-12-06 14:26:30 UTC. Both active release A and PR #587 B returned NO_TRADE and zero selected candidates. B's Range path returned `NO_CANDIDATE_ON_SHARED_SNAPSHOT / BOUNDARY_TOUCHES_NOT_PERSISTENT`.
- Fees/slippage remain unverified; there are zero verified eligible outcomes. The A/B is evidence-integrity/behavior comparison, not profitability proof. A new performance comparison must wait for eligible candidates, complete provenance and verified costs.

## 6. Storage and recovery boundary

- Latest exact project inventory recorded approximately 11.70 GB, about 1.70 GB above the 10 GB design target. Host disk capacity is not currently critical.
- Largest buckets remain worktrees, candidate copies, releases, archives and staging. Many worktrees are dirty; active PR worktrees, releases, rollback targets, archives, data, evidence and quarantine records are protected.
- No project data, worktree, candidate copy, release or archive was deleted. The holdout archive restore drill above is not a substitute for per-item manifest/bundle/restore verification before any future deletion.

## Next actions

1. Keep #592 and #593 Draft/unmerged. Obtain a genuine independent review before merge consideration.
2. Historical replay timestamp defect in #593's audit harness is corrected and the full repository suite is green. Next reconcile the preregistered implementation and collector under a new preregistration before forward holdout capture. Preserve the existing classification rules.
3. Build/verify the v3 collector only under the reconciled protocol; capture raw source evidence, hashes, daily coverage, causal event availability and skipped intervals.
4. Prove Range and Trend candidate-to-Mother-to-Journal paths separately without granting live authority.
5. Version Learning provenance as a v2 projection while retaining v1 history unchanged.
6. Repeat paired A/B only on identical frozen inputs and report fees, slippage, missed opportunities and decision quality separately. Do not claim performance while costs/outcomes remain unverified.
7. Reduce storage only after a manifest/bundle and successful restore test for each exact removal target.

Safety: no merge, deployment, release-pointer change, service restart, Paper/Live activation, policy mutation, or order placement.
