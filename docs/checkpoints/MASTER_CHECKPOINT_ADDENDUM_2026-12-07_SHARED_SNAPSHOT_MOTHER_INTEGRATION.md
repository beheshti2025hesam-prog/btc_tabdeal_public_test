# Master Checkpoint Addendum — Shared-Snapshot Range/Mother Integration

**Date:** 2026-12-07
**Status:** ISOLATED INTEGRATION VERIFIED / DRAFT / NOT MERGED / NOT DEPLOYED
**Branch:** integration/range-mother-holdout-20261207
**Base:** PR #585 head 493cf4fda9f67e709f81c207e0e45869aecdcedc

## Integrated scope and conflict decisions

This isolated integration combines:
- PR #587: direct Range v2 evaluation from the same validated market snapshot as Trend; persisted Observer output is not an input to family evaluation; family evaluation matrix and direct-engine journal projection.
- PR #592/#593: observer provenance hardening retained for legacy compatibility, plus independent Mother structure evidence replay and fail-closed Range Confirmation.
- PR #594: read-only, fail-closed Range Structure v3 forward-holdout collector.

Five overlapping files conflicted during the integration. Resolution preserved the newer direct same-snapshot Range engine path from #587 and layered #593's independent Mother-structure check onto it. Legacy observer snapshot validation remains available for compatibility but is no longer a prerequisite for the shared-snapshot family lane. The old persisted-observer-only tests were not carried forward; direct-engine and same-snapshot tests from #587 were retained. PR #586's separate Trend-only test branch was not duplicated because #587's updated no-mock behavioral coverage includes those assertions and the family matrix.

No production strategy thresholds, Range v2 rules, routing authority, or execution policy were relaxed.

## Validation

- Focused integration suite: **66 passed**.
- Full repository regression on this integrated tree: **1,872 passed, 84 subtests passed** in 38.43s.
- An initial full run executed as root produced one permission-semantics failure in test_read_only_jsonl_uses_read_only_source_lock_fallback because root bypasses the test's read-only directory permissions. Re-running the exact suite as the non-root sentinelx user passed completely. This was an execution-context issue, not a code change.
- All changed Python/test paths passed whitespace checks. Existing imported Markdown documents contain intentional trailing spaces for line-break formatting; they were not mass-normalized.

## Read-only VPS live validation

The integrated code was exercised against the existing VPS Gate.io closed-candle ledgers; no production files were written.

A witnessed Mother runtime evaluation at 2026-12-07T11:10:11Z produced:
- Mother status BLOCKED_RISK_VETO; decision NO_TRADE.
- Independent audit witness: verified; News context: READY.
- Stage trace: Data Quality PASS; Market Structure PASS; Signal PASS with no confirmed 20-bar breakout and price not aligned with EMA50/VWAP; Confirmation UNCONFIRMED; Risk REJECTED (CONFIRMATION_NOT_VALID); Decision NO_TRADE; Evaluation OBSERVED.
- Trend candidate count: **0**.
- Direct Range v2 evaluation: NO_CANDIDATE, first reason RANGE_CLASSIFIER_NOT_CONFIRMED.
- Family matrix snapshot hash: f7d611f67bae94f0cb4a6d181d9f5fed31b96d3e7f2ac7f08c3a6b7f1ae9dc37.

A multi-failure Range v2 diagnostic on the 2026-12-07 11:00 UTC 15m close found the current market was not a valid Range setup:
- Choppiness 14: **45.58**, below the frozen 58 minimum.
- ADX: 15m **36.64**, 1h **27.86**, 4h **47.70**; the 15m and 4h readings exceed the frozen trend-strength limits.
- No unambiguous sweep/reclaim reversal.
- Range width, persistence, two-sided boundary touches, touch separation, and HTF EMA slope checks passed.
No thresholds were changed. The current NO_TRADE result is supported by market evidence; it is not evidence that the engine should force a trade.

## End-to-end Mother Journal reconstruction

A real witnessed Mother payload from read_mother_runtime_dashboard was passed to the existing journal writer, but the target was a temporary directory under /tmp.

- Temporary append: RECORDED.
- Read-only journal projection: VERIFIED, one decision event.
- Reconstructed decision: NO_TRADE, source gateio_public_spot.
- Reconstructed Range observation: DIRECT_ENGINE, NO_CANDIDATE, research_only=true, candidate_generation_authorized=false.
- The projected Range snapshot hash exactly matched the family matrix shared-snapshot hash.
- Production candle files, lock files, and data/forward/trade_journal_v2.jsonl size/mtime values were unchanged. The temporary directory was automatically removed.

This proves the current direct Range observation can be reconstructed from the same Mother journal event without a second feed or a production journal write.

## Research promotion boundary

Existing Range alternatives remain ineligible for Mother selection:
- H3-FA Range v3 (PR #588): only one underlying Train event across the frozen grid; negative net R at 15 bp; INSUFFICIENT_DEVELOPMENT_EVENTS.
- IMR-01 (PR #590): 7 resolved outcomes, negative mean net R at all tested costs.
- IMR-02 (PR #591): 43 resolved outcomes, negative mean net R at all tested costs.
- Alternative entry archetypes (PR #584): one raw H1 signal, below the frozen net-RR floor even at 5 bp; H2 produced zero signals.
These results are not merged into the Mother integration and do not justify relaxing filters or promoting any Range family.

## Safety and non-actions

- This is an isolated Git worktree only. No PR was merged to main; no release pointer or active VPS code changed.
- No service, timer, feed producer, or scheduler changed.
- The Range Structure v3 holdout collector remains unarmed and undeployed. No new registration or backfill was created.
- No Paper/Live authority, execution, order, leverage, transfer, production journal, or Learning ledger mutation occurred.
- No cleanup, pruning, deletion, or backup retention change was performed.

## Workspace state

- Original root checkout remains on feat/no-trade-counterfactual-maturity-v2, HEAD 30794d906e2a8ec4ea401c967c32bee1b1c08164, with its existing 32 tracked modifications untouched.
- The new integration worktree is isolated and approximately 75 MB before generated-cache cleanup.
- .worktrees remains approximately 4.0 GB; filesystem approximately 42 GB used / 34 GB available (56%). The sub-5 GB application-footprint goal remains unproven.

## Next acceptance gates

1. Independent review of consolidated PR #595; it remains OPEN/DRAFT with no independent review yet.
2. Exact-head GitHub Actions passed 3/3 on commit 6c4ecf6533e7bd21eb35e7868ed8fb2484cf6f46: full repository regression 1,872 passed plus 84 subtests (14.54s), Native OHLCV Dashboard Single Path success, and Native OHLCV Browser Render Smoke success. Any later commit must be revalidated.
3. Keep the current NO_TRADE behavior; develop a genuinely distinct Range hypothesis only with a new frozen preregistration and sufficient independent evidence.
4. Keep the holdout collector unarmed until its independent protocol review and all frozen evidence gates pass.
5. Do not merge to main, deploy, activate Paper/Live authority, or place orders during this phase.


## Consolidated review artifact

PR #595: https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/pull/595
Current branch: integration/range-mother-holdout-20261207
Current state: OPEN / DRAFT / UNMERGED / NOT DEPLOYED. The PR is mergeable against the PR #585 integration base but remains on HOLD pending independent review.
