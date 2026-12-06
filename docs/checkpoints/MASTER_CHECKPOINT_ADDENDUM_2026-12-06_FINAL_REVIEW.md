# HES Trade Agent — Final Review Checkpoint
## 2026-12-06

Status: technical review and read-only verification only. No strategy-policy code, Range thresholds, holdout rules, runtime release, service state, Paper/Live authorization, or orders were changed.

## 1. PR #592 — Range observer snapshot binding

- Exact head: `7d686fb135206333f2b8bdcf17418b001005476d`.
- State: Draft / open / unmerged.
- Exact-head CI: 3/3 workflows successful.
- Review: no blocking defect found in the changed snapshot-binding path. The observer and Paper-lane adapter independently recompute the bounded 15m/1h/4h OHLCV hashes from Mother's loaded snapshot and require exact hash/count equality. The added negative tests cover self-consistent but mismatched hashes.
- No formal independent GitHub reviewer approval is recorded. Keep the PR Draft and do not merge automatically.

## 2. PR #593 — Mother structural evidence and v3 research policy

- Exact head at review: `8877ec8495c15f6c251dcc9dd859c386dd3e2e3f`.
- Base: PR #592 head `7d686fb135206333f2b8bdcf17418b001005476d`.
- State: Draft / open / unmerged.
- Exact-head CI: 3/3 workflows successful.
- The earlier fail-closed finding about malformed event kinds/directions and timestamps was addressed in the current head. That correction is not an independent reviewer approval.

### New review blocker: historical replay/audit harness

`scripts/audit_range_mother_structure_alignment_v1.py` builds all structure events once with `build_structure_events_v1(all_swings, observed_at=latest)`, then reuses subsets of those events for earlier historical snapshots. The current v3 policy validates every event's `observed_at` against each snapshot's `observed_at` and rejects future-dated events. Therefore, for any earlier snapshot that receives a directional event, the replay now raises `STRUCTURE_V3_FUTURE_EVENT_OBSERVED_AT`. The current unit tests do not execute the full historical audit script, so green CI does not prove that replay path works.

Required correction is in the audit/collector harness: construct evidence with the correct per-snapshot availability timestamp (or an equivalent causal per-snapshot event set), add a full replay regression, and verify deterministic results. Do not weaken the classifier's fail-closed validation to hide this mismatch.

### Holdout preregistration mismatch

- Forward holdout preregistration freezes implementation commit `8d8621b150bf4027f34b8f0a6c890c47db206b19`.
- Current PR #593 head `8877ec8495c15f6c251dcc9dd859c386dd3e2e3f` is 8 commits ahead of that frozen commit and includes subsequent policy/test changes.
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
2. Fix and fully replay-test the #593 historical audit harness; then reconcile the preregistered implementation and collector under a new preregistration if any code change is required. Preserve the existing classification rules.
3. Build/verify the v3 collector only under the reconciled protocol; capture raw source evidence, hashes, daily coverage, causal event availability and skipped intervals.
4. Prove Range and Trend candidate-to-Mother-to-Journal paths separately without granting live authority.
5. Version Learning provenance as a v2 projection while retaining v1 history unchanged.
6. Repeat paired A/B only on identical frozen inputs and report fees, slippage, missed opportunities and decision quality separately. Do not claim performance while costs/outcomes remain unverified.
7. Reduce storage only after a manifest/bundle and successful restore test for each exact removal target.

Safety: no merge, deployment, release-pointer change, service restart, Paper/Live activation, policy mutation, or order placement.
