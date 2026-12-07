# Master Checkpoint Addendum — 2026-12-06 PR #587 Shared Snapshot / Mother Journal

## Scope and branch
- Repository: `beheshti2025hesam-prog/btc_tabdeal_public_test`.
- Draft PR: #587, `feat/shared-snapshot-independent-range-trend-v1-20261205`.
- Original PR head tested: `f50233c27ea4a3a092252bb13b407abc1784fc21`.
- Work performed in an isolated review worktree; no merge, production deployment, service restart, or order activation.

## Defect found and corrected
- PR #587 already removed the persisted Range Observer dependency and evaluated Range v2 directly from the same validated Gate.io market input used by Trend.
- Actual Mother runtime replay exposed a timestamp-binding defect: the lane passed wall-clock request time to `evaluate_range_strategy`, while Range v2 requires the observation time to equal the latest closed 15m candle close (`last_15m.timestamp + 900`). This produced `OBSERVATION_NOT_BOUND_TO_LAST_15M_CLOSE` and prevented valid Range diagnostics.
- Corrected the Range engine call to use the exact latest closed 15m `close_time` converted to UTC. The deterministic shared snapshot hash now uses that market close time rather than request wall-clock time.
- Bumped the lane contract to `hes-strategy-family-paper-lane-v1.2.0`.
- Added a regression test asserting the engine receives the last closed 15m timestamp, not wall-clock time. Updated synthetic HTF fixtures so 1h/4h bars are causal and closed no later than the 15m snapshot.

## Actual live-data Mother replay (isolated PR #587 code, read-only)
- `read_mother_runtime_dashboard(data_root=/opt/hes-trade-agent)` ran all seven specialists against the real current Gate.io Spot market files and digest-verified News Monitor snapshot.
- Mother witness verified successfully (`WITNESS_VERIFIED`).
- News context: `READY`, five findings, no veto flags; coverage is explicitly partial (`partial_official_macro_regulatory_central_bank_and_venue_announcements`).
- Latest 15m close used by Range: `2026-12-06T07:00:00Z`.
- Range direct-engine state: `NO_CANDIDATE`, reason `RANGE_CLASSIFIER_NOT_CONFIRMED`. The previous timestamp-binding error is gone.
- Trend family candidate count: 0. Market structure: `UNKNOWN`.
- Mother decision: `NO_TRADE`, status `BLOCKED_RISK_VETO`; reasons include `MARKET_STRUCTURE_NOT_OBSERVED_OR_REGIME_UNKNOWN`, `NO_VALID_CANDIDATE`, and `CONFIRMATION_NOT_VALID`.
- Range and family matrix shared snapshot SHA-256 both equal `66b11a52f773dbabd0839bfa94c9a95da5559620db84453616ef427b93541729`. Trend candidate hash comparison is vacuously true because there were no Trend candidates.
- Range remains research-only; `candidate_generation_authorized=false`, `mother_selection_eligible=false`, `execution_enabled=false`, `orders_placed=false`.

## Staging-only Mother Journal round-trip
- Used `build_mother_journal_record` and `run_once` with the real witnessed Mother payload, but targeted only:
  `staging/mother-range-shared-snapshot-20261206/trade_journal_v2.jsonl`.
- Writer result: `RECORDED`; event ID `hes-mother-ba1af1e78d006030c40833b03a366f534ed0e2f476a329e04fb4df94797ab4cc`; decision `NO_TRADE`.
- Rebuilding the record from the same Mother payload reproduced the exact event ID.
- Read-back via `read_decision_journal` returned `VERIFIED`, one decision event, `NO_TRADE`, and a sanitized `DIRECT_ENGINE` Range projection with `NO_CANDIDATE / RANGE_CLASSIFIER_NOT_CONFIRMED` and all authority flags false.
- The raw staged journal retained the complete `strategy_family_paper_lane` and `family_evaluation_matrix`, including the shared snapshot hash and both family evaluations.
- Production journal, News ledger, and active release files were not written or changed.

## Validation
- Full repository pytest on the corrected isolated PR #587 worktree: **1,815 passed, 84 subtests passed** in 36.90 seconds.
- Focused Range/Mother/Journal suite before the full run: **53 passed**.
- `git diff --check`: PASS.
- GitHub Actions on the original PR head `f50233c...` had 3/3 checks successful before this new fix. The corrected commit requires a fresh exact-head CI run; do not claim that CI has passed until those checks complete.

## Remaining acceptance gates
1. Current market snapshot legitimately produced neither a Range candidate nor a Trend candidate; `NO_TRADE` is correct for this snapshot. Do not lower filters to force a candidate.
2. Range cost model remains unverified (`ZERO_COST_SCREEN_UNVERIFIED`), so even a future research candidate cannot be confirmed or risk-approved until a verified cost model exists.
3. Range is still a non-authorizing research family and is excluded from Mother selection. This PR does not yet prove a snapshot where both families produce valid candidates and Mother independently arbitrates between them.
4. Extend Journal replay to a matured historical snapshot containing a genuine family candidate, and verify candidate → Confirmation → Risk → Mother → Journal round-trip.
5. Keep PR #587 Draft/HOLD; no merge to main, deployment, Paper/Live activation, or orders.

## Safety invariants
`execution_authorized=false`; `execution_enabled=false`; `orders_placed=false`; `outcomes_inferred=false`; `policy_mutation_enabled=false`. No production service restart, production Journal write, News ledger mutation, threshold change, or trade was performed.
