# HES Trade Agent — 2026-12-07 Operational Priorities Checkpoint

**As of:** 2026-12-07 UTC  
**Purpose:** Record the five owner-prioritized workstreams without duplicating existing PRs or weakening safety gates.  
**Disposition:** SELF_REPAIR_CONTRACT_SYNCED_IN_DRAFT / TRADE_EVIDENCE_CHAIN_VALIDATED_FOR_NO_TRADE / CANDIDATE_STARVATION_ATTRIBUTED / MEMORY_V2_AND_STORAGE_REDUCTION_OPEN / FULL_SNAPSHOT_SAME_VPS_RESTORE_PASS / REPLACEMENT_HOST_AND_KEY_RECOVERY_NOT_PROVEN

## 1. Self-repair contract alignment — completed as a documentation correction

The deployed implementation and the contract had drifted:

- Active `current` pointer: `/opt/hes-trade-agent/releases/6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`.
- The five-minute `hes-operational-healthcheck.timer` is enabled and active.
- The service is a root-owned oneshot and is expected to show inactive/dead between timer invocations.
- A systemd drop-in pins the healthcheck executable to verifier release `63c5ef219f69d367a685db26fff8375ebaedd2bd`; the verifier checks the active `current` release. The healthcheck source hash is identical in the active and pinned releases.
- Latest inspected run at 2026-12-07 15:13:11 UTC (post-restore healthcheck) exited successfully; runtime health was `OK` with no reported issues.
- The deployed `REPAIR_ORDER` contains four workers, not the three previously listed in the contract: paper evaluator, learning loop, precision-entry journal, and indicator forward-paper worker. All four were enabled and active at inspection time.
- Focused tests from the pinned verifier release: **22 passed**.

The contract was corrected on branch `docs/self-repair-contract-runtime-sync-20261207`, commit `a6299ba73b055b542bed973a53907bb1eaf0f282`. It remains a documentation-only Draft candidate; no runtime, service, timer, release pointer, or recovery policy was changed.

## 2. Trade evidence chain and NO_TRADE causality — validated on the isolated integration candidate

Reuse the existing integration work; do not rebuild it.

PR #595 remains Draft/HOLD and unmerged. Its exact head is `20a335313e355845c421be5c5f0b345b99a90679`. Recorded validation:

- Focused integration suite: **66 passed**.
- Full repository regression: **1,872 passed, 84 subtests passed**.
- Exact-head GitHub Actions: **3/3 successful**.
- Real witnessed Mother runtime evaluation: News context READY with explicitly partial coverage; Trend candidate count 0; direct Range v2 returned `NO_CANDIDATE`; Mother returned `NO_TRADE`.
- Multi-failure diagnostics confirmed that the Range classifier, trend-strength, and sweep/reclaim predicates were not satisfied. No threshold was relaxed.
- A real witnessed Mother payload was appended only to a temporary journal. Read-back projection returned VERIFIED and reconstructed the same direct-engine Range observation and family-matrix snapshot hash. Production candle, lock, and journal files were unchanged.

This is strong evidence for the observed NO_TRADE path. It is not proof that all strategy families can yet produce a valid candidate and pass independent Confirmation, Risk, Mother selection, and Journal read-back. Range remains research-only; no Paper/Live authority or order path is enabled.

## 3. Weak Candidate performance — root causes attributed; no filter relaxation

Existing diagnostic work is reused:

- PR #577 adds per-variant, per-direction candidate-rejection reasons for Trend Confirmation, Momentum Breakout, and the legacy Range research variant. It is diagnostics-only, remains Draft, and its exact head `5bdd198ed441109bbe2cc1c41b23fb55835770cd` passed 32/32 GitHub Actions workflows.
- PR #580 adds overlapping multi-failure attribution for Range v2. Its 3,070-window replay had zero candidates and complete first-failure parity.
- The newer PR #587 / #595 replay evaluates 6,074 valid snapshots from 9,600 gap-free 15m candles and again produced zero Range candidates. First-failure attribution: classifier not confirmed 2,812; boundary touches not persistent 2,496; trend strength too high 376; width out of bounds 322; no unambiguous sweep/reclaim 68. These are first-failure counts, not independent/overlapping gate counts.
- Current live snapshot: Trend produced zero candidates with structure UNKNOWN; Range v2 was NO_CANDIDATE. This is a real gate outcome, not evidence that thresholds should be loosened.
- Research alternatives remain weak under frozen cost assumptions: H3-FA had one Train event and negative net R at 15 bp; IMR-01 had 7 resolved outcomes and negative mean net R across tested costs; IMR-02 had 43 resolved outcomes and negative mean net R across tested costs; the alternative entry archetypes produced one H1 signal that failed the frozen net-RR floor and zero H2 signals.

Decision: keep thresholds frozen. Continue to separate candidate starvation, candidate quality, cost failure, and downstream vetoes. Do not manufacture a signal to make the dashboard look active.

## 4. Self-managing memory and storage reduction — measured; not yet complete

A read-only Blackbox Experience Memory V1 preview on the current canonical VPS ledgers returned:

- **28,055** reference events across seven source ledgers.
- Four-state counts: BEARISH 3,418; BULLISH 2,795; RANGE 4,127; NO_TRADE 17,715.
- Experience types: NO_TRADE counterfactual 16,176; market context 9,390; family research 2,153; rejected proposals 152; trade outcomes 184.
- **0 training-eligible events**.
- Family tournament status: `WAITING_FOR_VERIFIED_FAMILY_EVIDENCE`; neither Trend nor Range has gate-approved resolved outcomes or verified paired net-R evidence. The active V1 preview's 82 Trend / 54 Range raw counts are pre-attribution and must not be used as family-performance evidence. Existing PR #573 corrects the attribution defect in an unmerged candidate: invalid precision setup rows 8 → 0; 31 valid Trend candidates / 31 outcomes; 0 valid Range candidates / 0 outcomes; 24 Trend + 44 Range route-only candidate/outcome pairs remain preserved but excluded from family attribution. Of the 31 Trend outcomes, 19 were preapproval-paper outcomes (5 wins / 14 losses); **0 are performance-eligible**. This is a provenance correction, not proof of edge.

PR #573 is the existing V1 family-attribution/provenance repair and must be reused rather than rebuilt; its current exact head `79537ee42f48cd58490e796897064eb2065f8c01` passed 32/32 GitHub Actions workflows. It remains unmerged and still requires independent review. The full self-managing Memory V2 projection remains open: preserve V1 history, separate Mother-trace provenance from execution/outcome provenance, normalize family identity, and make source/hash lineage explicit. No training label, policy mutation, or production-memory append is authorized by this preview.

Storage facts:

- The exact IDLM/Smart Storage scope measured project checkout at **11,703,218,176 unique allocated bytes** plus HES runtime state/logs at **319,627,264 bytes**, for **12,022,845,440 bytes** against the strict `<10,000,000,000` application/runtime target. This fails by **2,022,845,441 bytes** above the maximum permitted value. The IDLM scan covered 702 items, 43 registered worktrees, zero scan errors, zero missing roots and zero unclassified temporary items. Smart Cleanup classified 491 KEEP / 211 REVIEW_ONLY and `delete_authorized=0`. Largest checkout buckets by `du`: worktrees 4.1 GB, candidates 2.2 GB, releases 1.8 GB, archive 789 MB, staging 548 MB, and forward data 645 MB.
- The 702-item inventory's largest REVIEW_REGENERABLE_CACHE entry is `/opt/sentinelx-cloud-core/.cache` (1,123,938,304 bytes), outside the HES application/runtime numerator; it is not an authorized deletion target. Other temporary/log items remain REVIEW_ONLY pending exact ownership and dependency checks. No storage reduction is credited until a verified before/after measurement is produced.
- The latest daily Smart Storage report (2026-12-07 03:46 UTC) reported a complete HES footprint of **33.886 GB** against its legacy 5 GB complete-footprint diagnostic. This is not the current <10 GB application/runtime acceptance numerator; keep the scopes separate.
- Content-dedupe audited 470 candidate files and found **zero duplicate groups / zero saved bytes**.
- Smart Storage reported `cleanup_authorized=0`; no project data, worktree, candidate, release, evidence, backup, or archive was deleted.

The current <10 GB application/runtime target is not yet demonstrated. The worktree/candidate/release inventory contains dirty and unverified items; they remain protected. No wildcard cleanup or automatic retirement is allowed.

## 5. Backup restoration — full-snapshot same-VPS proof PASS; independent host remains open

Latest local Restic full-recovery snapshot currently available:

- Snapshot ID: `d8a650b7962d7f84aa6753c0935c068443f19f1b2395412c461aa4c36082290c`
- Snapshot time: 2026-12-05 05:42:56 UTC.
- A full `restic check --read-data` completed 2026-12-07 15:02:22 UTC: **18/18 snapshots and 309/309 data packs** read; no errors were found.

A fresh isolated selected-root restore was completed to temporary storage and removed after verification. A separate mode-scoped marker was written at `/var/lib/hes-operational-health/restic-selected-root-restore-20261207.json`:

- Status: PASS; scope explicitly `SELECTED_ROOTS_NOT_FULL_SNAPSHOT`.
- Four active/rollback/dashboard/precision release roles verified; **3,143 release files** passed manifest/hash checks.
- **15 immutable helper files** verified byte-for-byte.
- **655 JSONL files / 216,413 rows** in the selected mutable runtime-state roots parsed successfully.
- Git strategy ref and commit verified; host config present; SentinelX audit log restored; evidence sample SHA-256 matched.
- The dashboard protected-baseline file was explicitly included as a dependency of the dashboard release verifier.

A second, unfiltered full-snapshot restore then completed to a separate temporary root on the same VPS: **77,295 files/directories (8.858 GiB)** restored in 1m40s; **61/61 snapshot path roots** were present. The same independent verifier validated all four release roles (**3,143 release files**), Git strategy ref/commit, host config, SentinelX audit, evidence SHA, 15 immutable helper files, and 655 mutable JSONL files / 216,413 parsed rows. The temporary restore tree was removed after verification. A mode-0600 marker was written at `/var/lib/hes-operational-health/restic-full-snapshot-restore-20261207.json` with scope `FULL_SNAPSHOT_RESTORED_TO_ISOLATED_TEMP_ROOT_ON_SAME_VPS`.

A defect remains in the installed restore helper: it compares mutable append-only state (including the 1m integrity observations ledger) in an older restored snapshot against the live file as of today. The live file had legitimately grown from 4,876,213 to 5,238,637 bytes since the snapshot, so the helper's byte-for-byte comparison failed. That comparison is invalid for mutable runtime data. The independent selected-root and full-snapshot verifications therefore hash immutable release/helper code and validate restored mutable state structurally/JSONL-parseably, without comparing old snapshot state to today's live state.

The installed helper at `/usr/local/lib/hes-storage-v1/hes_restic_restore_drill_v1.py` is not identical in behavior to the simpler version-controlled main-branch source. This source/runtime parity gap and its tests remain to be corrected. **Do not relabel same-VPS proof as independent-host proof.** Full-snapshot restore on the same VPS is PASS; independent replacement-host/key recovery remains NOT_PROVEN. The latest local backup snapshot is from 2026-12-05; the Restic incremental backup timer is currently disabled. The latest storage audit reports the local Restic repository at **4,899,465,731 bytes / 339 files**, while the Dropbox Restic mirror has **0 files / 0 bytes** and Dropbox free capacity is **1,444,541,450 bytes**—insufficient for the full local repository. Therefore the successful restore proves local same-VPS recovery, not offsite recovery. No backup pruning or Dropbox retention change was performed.

## Safety and release boundary

- No merge to main, deployment, release-pointer change, service/timer/feed mutation, strategy-policy mutation, Paper/Live activation, leverage change, or order placement.
- No deletion, pruning, worktree removal, backup retention mutation, or production Journal/Learning ledger mutation.
- PR #595 and the new self-repair documentation PR must remain Draft/HOLD pending review.
- Preserve all append-only V1 evidence and existing recovery assets.

## Next actions

1. Obtain independent review of the self-repair contract correction and PR #595 before any merge decision.
2. Reconcile the installed Restic restore helper with version-controlled source; fix mutable-state verification semantics and add a regression test that restores an older valid append-only file.
3. Run a fresh full-snapshot restore only after the helper correction; separately pursue independent replacement-host/key attestation.
4. Build the Blackbox Memory V2 projection as an append-only, provenance-normalizing read-only view; keep training eligibility at zero until verified matured outcomes exist.
5. Use the existing IDLM/Smart Cleanup inventory to reconcile dirty/divergent worktrees and candidate/release dependencies before any explicitly approved compaction. Preserve every unresolved path.
6. Continue candidate diagnostics and real candidate-to-Mother-to-Journal proof without lowering frozen quality, cost, confirmation, or risk gates.


## 6. Follow-up execution — restore-helper correction and Memory V2 projection (2026-12-07 15:45 UTC)

### Restore helper correction candidate

The mutable-state comparison defect has now been corrected in the existing Smart Cleanup / Restic restore PR #575; no duplicate PR was created.

- Source file: `scripts/ops/hes_restic_restore_drill_v1.py`.
- The restore verifier now hashes and inventories helper code from the restored snapshot itself; it no longer compares an older snapshot's helper bytes with today's live helper bytes.
- Mutable runtime roots (Gate.io 1m integrity, Mother journal writer, News monitor, Pulse observation, and Tabdeal read-only state) are validated structurally. Every restored JSONL row is parsed; invalid JSONL fails closed.
- Host account state files are checked for restored presence/nonempty content, not compared to current live account databases.
- Four regression tests cover old valid append-only state, malformed JSONL, helper snapshot-local hashing, and separation of immutable code from mutable state.
- Exact-head CI initially surfaced one ResourceWarning from an unclosed host-account file handle (1,823 tests passed, 84 subtests passed; full gate failed only on that warning). The handle was corrected with a context manager. Current PR #575 head `b0c57141369fe4f16d757748e0ef46e291900775`: **33/33 GitHub Actions workflows PASS**; HES Full Regression Gate **1,824 passed + 84 subtests**, warnings treated as errors.

The correction is a Draft candidate only. It has not been installed on the VPS and no production restore helper, service, timer, or release pointer was changed. The previous full-snapshot same-VPS restore PASS remains valid; a fresh source-candidate restore drill is still required after exact-head CI.

### Blackbox Experience Memory V2

A separate Draft PR #597 was created because no existing PR owns the V2 provenance-normalizing projection. It is not a duplicate of PR #573: #573 fixes family candidate/outcome attribution in V1; #597 builds a separate read-only projection with distinct provenance fields.

- V2 resolves every V1 reference to its canonical source row and verifies the row payload SHA-256.
- It captures logical SHA-256 fingerprints for all seven canonical source ledgers before and after projection; any ledger movement rejects the build.
- It separates Mother-trace provenance from canonical Strategy V2 paper-outcome provenance.
- It preserves explicit family IDs, does not infer a family from policy version, and does not merge unverified aliases.
- Family-journal events remain blocked until the separate attribution-manifest gate is consumed.
- V2 default operation is read-only summary output. No append, training, policy mutation, or execution path exists; derived report output is mode 0600 and barred from the canonical data/forward directory.
- Isolated VPS tests: **8 passed**.
- Live read-only projection: **28,086 references** across seven source ledgers; stable ledger fingerprints; **1,624** Mother-trace-provenance-complete references; **0** complete Strategy V2 paper-outcome provenance records; **0** verified-cost records; **0** event-level training-eligible records.
- Exact-head PR #597 GitHub Actions: **33/33 workflows PASS**; focused V2 workflow **8/8 passed**; HES Full Regression Gate **1,779 passed + 84 subtests**. PR remains Draft/unmerged/undeployed.

### Offsite backup clarification

A read-only Dropbox listing confirms that compact HES recovery-core and release-overlay objects with sidecars are present remotely. This is distinct from the full Restic mirror, which remains empty/incomplete. The compact archive's existence does not prove a current independent replacement-host/key recovery, and no new upload, overwrite, prune, or Dropbox mutation was performed.

### Safety boundary

No VPS production files were changed, no restore helper was installed, no service/timer was enabled, no cleanup or backup pruning was run, no V1 memory/history was rewritten, no live trading was activated, and no orders were placed.


## 7. Exact-head validation refresh (2026-12-07 15:58 UTC)

- PR #575 exact head: **33/33 workflows PASS**. Its HES full regression run reports **1,824 passed, 84 subtests passed**, with warnings treated as errors. The exact source candidate restore drill also passed on the VPS: 3,143 release files, 12 recovery-helper files, five mutable roots, 655 JSONL files / 216,413 rows, and six host-account files. The temporary restore tree was removed.
- PR #597 exact head: **33/33 workflows PASS**. Focused Memory V2 workflow: **8/8 passed**; HES full regression: **1,779 passed, 84 subtests passed**. It remains Draft and read-only.
- Backup capsule builder follow-up: the current live VPS has a stale dashboard-deploy manifest whose recorded rollback release directory no longer exists. The existing PR #556 builder was corrected to skip dangling historical pointers without mutating them and to fall back only to an existing dashboard-rollback-before-* symlink. A fresh capsule build/isolated restore is currently in progress; no Dropbox upload has yet been performed. The live current pointer remains required and must resolve.


## 8. Dropbox capsule remote restore proof (2026-12-07 16:00 UTC)

The existing dual-tier backup PR #556 was reused; no duplicate backup implementation was created.

- A stale dashboard deployment manifest referenced retired release path `17c17c79c5de13a53fa75f4bd5363963e71dd451`. The candidate builder now records/skips that dangling historical target and falls back only to an existing dashboard rollback symlink. No production symlink or release was changed.
- Fresh encrypted capsule build: **18,369,148 bytes**, SHA-256 `8cf69926ae8951e2bfedc4ea37d9008648f9701d4b1d118b21c171ec40ac2bf1`; six release trees; local isolated extraction PASS.
- Immutable upload and remote read-back passed. Dropbox object: `HES Trade Agent Backups/recovery-capsules/hes-recovery-capsule-20261207T155315Z.tar.zst.gpg` plus SHA-256 and manifest sidecars.
- Separate remote-download isolated restore: **PASS**; six release trees, **4,653 files / 445,855,072 bytes**, seven symlink pointers, six critical config roots. Temp restore removed. Marker: `/var/lib/hes-operational-health/dropbox-capsule-remote-restore-20261207.json` (mode 0600).
- Dropbox after upload: 2 GiB total, **721,312,083 bytes used / 1,426,171,565 bytes free**; 128 MiB reserve still satisfied. No rotation, pruning, deletion or overwrite.
- This is a compact bootstrap capsule, not the full Restic mirror. The full Restic mirror remains empty/incomplete and is too large for current free capacity.
- The remote restore used the passphrase currently on the same VPS. **Independent key/passphrase escrow and replacement-host recovery remain NOT PROVEN.** Do not call this independent-host recovery.
- Capsule timer/service, Restic timers and Google Drive timers remain disabled/not installed; this was a one-time candidate build/upload/restore only. PR #556 latest branch head after pointer-fallback/docs changes is `5df0703bd2256936f7b44826e93feb042d7ee9ac6`; prior 32/32 CI was on an older head. Exact-head CI/review remains open.


## 9. Live candidate-quality root-cause refresh (2026-12-07 16:09 UTC)

### Trend / Mother indicator families

Reused existing PR #577 diagnostic code; no new diagnostic implementation was created.

- Current Gate.io Spot BTC_USDT closed candles: 15m **3,496**, 1h **1,560**, 4h **765**; regimes **BULLISH / TRANSITION / TRANSITION**.
- Evaluator: **0 candidates**. Trend Confirmation is blocked by HTF alignment; SHORT also fails 15m regime alignment. Momentum Breakout is blocked by HTF alignment and prior Donchian breakout; SHORT additionally lacks ROC and MACD histogram confirmation. Legacy Range Mean Reversion remains research-only and both directions fail multi-timeframe range confirmation.
- Source logical hashes for 15m/1h/4h were rechecked after the diagnostic and matched. Candidate/decision/execution authority remained false. No threshold or regime change.

### Dedicated Range v2

Reused existing PR #580 multi-failure diagnostics and ran them in a temporary workspace; the production latest-report file was not modified.

- **3,277/3,277** historical chronological windows feature-complete; **0** candidates; zero diagnostic integrity/parity errors.
- First-failure counts: RANGE_CLASSIFIER_NOT_CONFIRMED **1,576**; BOUNDARY_TOUCHES_NOT_PERSISTENT **1,275**; TREND_STRENGTH_TOO_HIGH **201**; RANGE_WIDTH_OUT_OF_BOUNDS **200**; NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL **25**.
- Overlapping independent failures (non-additive): NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL **3,242**; TREND_STRENGTH_TOO_HIGH **2,957**; RANGE_CLASSIFIER_NOT_CONFIRMED **2,897**; BOUNDARY_TOUCHES_NOT_PERSISTENT **1,343**; HTF_DIRECTIONAL_PRESSURE **916**; RANGE_WIDTH_OUT_OF_BOUNDS **200**.
- Distribution context: median choppiness **49.21** (p75 55.32); median ADX **24.39 on 15m** / **39.07 on 4h**; median efficiency ratio **0.193**; median width **5.72 ATR**; median persistence **0.953**. Boundary-touch separation failures: **879 lower / 647 upper**.
- Latest 16:00 UTC snapshot's canonical first reason was RANGE_CLASSIFIER_NOT_CONFIRMED (choppiness 44.76 below frozen floor 58); ADX15 32.79 and ADX4h 43.78 also exceed frozen trend caps. The multi-failure sidecar exposes these simultaneous blockers without changing the engine's first-failure decision.

These results explain the current zero-candidate behavior. They do **not** justify relaxing thresholds, promoting a family, or selecting a strategy. IMR-01, IMR-02 and H3-FA remain negative/insufficient development results; no prospective holdout or 100-outcome evidence gate has been passed.


## 10. End-of-session state and safe stopping point (2026-12-07 16:15 UTC)

### Live VPS invariants

- Active release pointer remains `/opt/hes-trade-agent/releases/6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`.
- Operational health timer is active; all four bounded paper workers are active.
- Filesystem: **34 GiB free**; no production service or release pointer changed during this session.
- Full same-VPS Restic snapshot restore marker: PASS, mode 0600.
- PR-source selected-root restore marker: PASS, mode 0600.
- Dropbox capsule remote isolated-restore marker: PASS, mode 0600.
- All temporary restore/diagnostic workspaces used in this session were removed.

### Storage decision

The current measured application/runtime remains **12,022,845,440 bytes**, over the strict <10,000,000,000-byte target by **2,022,845,441 bytes**. The protected buckets are worktrees 4.167 GB, candidates 2.342 GB, releases 1.925 GB unique, archive 827 MB, forward data 676 MB, and staging 574 MB. Git reports 45 registered worktrees: 29 dirty, 16 clean, six detached. Because many worktrees contain uncommitted code/evidence and candidates/releases/data are protected, no cleanup/deletion is authorized or claimed. REVIEW_TEMP/REVIEW_STALE_TEMP/REVIEW_REGENERABLE_CACHE are review classifications only. The 10 GB delivery gate remains open.

### Current PR boundaries

- #575 restore-helper correction: 33/33 Actions PASS; full regression 1,824 + 84 subtests; source candidate selected-root restore PASS. Not installed or merged.
- #597 Memory V2: 33/33 Actions PASS; focused 8/8; full regression 1,779 + 84 subtests; read-only only. Not merged/deployed.
- #577 Trend rejection diagnostics and #580 Range multi-failure diagnostics: existing implementations reused; live evidence appended to their PRs; no thresholds changed.
- #595 shared-snapshot Range/Mother integration: 3/3 Actions PASS; remains Draft/HOLD.
- #556 compact Dropbox capsule: current candidate built, immutably uploaded and remotely restored; current branch includes dangling-pointer fallback, but exact-head CI/review still needs refresh and PR is not mergeable. No capsule timer enabled.
- #596 checkpoint/self-repair contract docs: Draft; no merge.
- PR #573 family attribution correction remains the existing V1 repair; no duplicate implementation.

### Remaining owner/review gates

1. Store/verify the backup passphrase in an owner-controlled secure location outside this VPS. The Dropbox capsule remote restore used the same VPS key file; independent key escrow is not proven.
2. Complete path-by-path ownership/process/schedule/evidence review for >2 GB storage reduction; do not delete dirty worktrees, candidates, releases or journals to meet the target artificially.
3. Refresh exact-head CI and independent review for PR #556; review PR #575/#597 and the stacked Mother/Range integration before any merge.
4. Keep strategy selection and training closed until independent outcome provenance, verified costs, sufficient resolved events, and positive net expectancy pass. Current Trend/Range zero-candidate results are explainable and must not be “fixed” by threshold relaxation.

No production deploy, merge, live-trading activation, policy mutation, order placement, service/timer change, cleanup or Restic pruning occurred.
