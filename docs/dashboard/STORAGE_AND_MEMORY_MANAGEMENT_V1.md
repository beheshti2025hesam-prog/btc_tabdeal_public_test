# HES Dashboard — Smart Memory & Storage Management

**Policy version:** 1.2 — 2026-12-05
**Current acceptance target:** application/runtime strictly below **10,000,000,000 bytes (10 decimal GB)** and aggregate HES service memory strictly below **5,000,000,000 bytes (5 decimal GB)**.
**Current state:** application/runtime disk OVER BUDGET; RAM sample below target but representative soak NOT_PROVEN. The historical 5 GB complete-footprint figure is a separate legacy diagnostic.

## 1. Scope and baseline

The application/runtime acceptance budget includes /opt/hes-trade-agent plus HES-owned runtime state/logs only. Independent /srv/hes-evidence, local backup/offsite-staging roots, and HES temporary/restore artifacts are reported as separate subtotals and are not subtracted from application/runtime size. Ubuntu and SentinelX platform files are reported separately. The historical 5 GB complete-local-footprint figure is a legacy diagnostic, not the current application/runtime acceptance gate. Do not conflate either metric with the Dropbox Basic 400,000,000-byte folder cap.

Latest exact IDLM + dependency-aware Smart Cleanup + Smart Storage candidate snapshot (2026-12-05 09:01 UTC):

| Component | Unique physical bytes |
|---|---:|
| Project checkout, releases, candidates, worktrees | 10,365,517,824 |
| HES runtime state/logs | 319,365,120 |
| **Application/runtime** | **10,684,882,944 (10.685 GB) — FAIL** |
| Independent evidence store (separate) | 1,158,864,896 |
| Local backups and offsite staging (separate) | 18,153,435,136 |
| HES temporary/restore artifacts (separate) | 2,368,729,088 |
| **Complete local HES footprint, including backups** | **32,365,912,064 (32.366 GB)** |
| Application/runtime target | **strictly below 10,000,000,000 bytes** |

Application/runtime exceeds the strict limit by **684,882,945 bytes** above the maximum allowed value (9,999,999,999). IDLM inventoried 592 items with zero scan errors and zero unclassified temporary items. Smart Cleanup: 487 KEEP, 105 REVIEW_ONLY, 310 live-referenced, zero dependency-unknown, zero deletion authorization. Disk free: 44.56%. Full-snapshot restore and replacement-host/key recovery remain NOT_PROVEN.

## 2. Automated safe maintenance

Daily pipeline: IDLM inventory → exact-snapshot Smart Cleanup dependency analysis → Smart Storage budget/compression/Dropbox report → narrowly scoped safe cache maintenance.

Automatic maintenance is limited to:
- Direct-child `/tmp/pip-*` temporary build/install/unpack directories older than 24 hours, only if no active pip/build process and no open file handle are observed; exact path/type/age are revalidated before removal.
- APT download cache (`apt-get clean`); installed packages and package database are untouched.
- systemd journal retention via journald policy: 256 MiB cap, keep at least 1 GiB free, 30-day maximum age, compression enabled.

A first cleanup on 2026-11-20 removed 77 stale pip temporary directories (848,449,536 bytes). APT archives cache was reduced to ~68 KiB. Journal usage is ~232.6 MiB. Root filesystem after maintenance: ~36 GB used of 50 GB, ~12 GB available (77%).

## 3. Protected data / no-touch rules

Never automatically delete, move, truncate, compress in place, or prune:
- Active or rollback releases, deployment pointers, release manifests.
- Registered or dirty Git worktrees, unmerged branches, unverified candidate branches.
- Gate.io canonical market data, trades/candles, strategy journals, evaluation evidence and audit records.
- Hoshyar/local inference models or binaries referenced by systemd/runtime configuration.
- Encrypted local backups, Restic repository, Dropbox staging archives, unique historical backups, recovery manifests or keys.
- Unknown paths, incomplete scans, open files, process/service/scheduled-job references, dependency errors.

Unknown or uncertain means KEEP. No full-restore proof means no backup-retention change. The 400,000,000-byte Dropbox cap remains a separate hard guard.

## 4. Next controlled compaction gates

1. Build a release registry: active/rollback symlinks, deployment records, service/process references, manifests and commit provenance.
2. For each unreferenced release/candidate/worktree, prove clean Git state or preserve dirty patch/untracked content; verify commit is available in the remote GitHub repository and can be reconstructed; verify manifest and selective restore before proposing removal.
3. Preserve current release and rollback set; retain a bounded number of proven restorable releases, with evidence for every retired item.
4. Consolidate only redundant candidate copies after branch/PR status and remote commit verification. Do not delete registered worktrees by age.
5. Keep backup retention unchanged until full local archive restore, remote Dropbox restore and replacement-host recovery are proven.
6. Re-run IDLM and Smart Storage after every approved batch; stop if any dependency/scan error appears or the disk healthcheck degrades.

## 5. Acceptance criteria

- Application/runtime is strictly below 10,000,000,000 unique allocated bytes, independently calculated from the exact IDLM snapshot with global inode deduplication.
- Aggregate HES service-cgroup memory remains strictly below 5,000,000,000 bytes during a representative soak; point-in-time readings are displayed separately from soak acceptance.
- The legacy complete-local-footprint 5 GB diagnostic is reported separately and cannot substitute for application/runtime acceptance.
- Active and rollback deployment pointers still resolve; required services pass health checks.
- Git branches/commits and all retained evidence remain recoverable.
- Gate.io data continuity, journals and model service are unchanged.
- Full backup restore, remote recovery and independent replacement-host/key evidence pass before backup archive pruning or migration.
- Daily maintenance timer succeeds; each cleanup has a machine-readable manifest and exact byte accounting.

**Status:** safe temporary/cache/log maintenance is active; 5 GB budget is not yet met. Release/worktree/candidate compaction and full backup recovery are separate blocked gates, not authorized by this report.

## 6. Verified compaction update — 2026-11-20 13:35 UTC

- 18 unreferenced release snapshots retired after manifest or exact Git-tree byte-for-byte verification, GitHub commit availability, and no active symlink/deployment/systemd/process/open-file references: 1,383,575,552 bytes.
- Two exact-Git-tree candidate snapshots with no live references retired: 148,008,960 bytes.
- 77 stale `/tmp/pip-*` build/install/unpack directories retired: 848,449,536 bytes.
- Total verified HES temporary/release/candidate reclamation: 2,380,034,048 bytes, plus APT cache and journald retention reductions.
- Latest measured complete HES footprint: **17,970,057,216 bytes (17.97 GB)**; over the 5 GB target by **12,970,057,216 bytes**. Project checkout: 12,204,572,672 bytes; evidence: 442,011,648; local backups/staging: 5,469,429,760.
- Root filesystem: 74% used, 13 GB free; HES operational healthcheck HEALTHY.
- All current/rollback pointers and newest-five release snapshots remain; deployment-record references retained. Dirty/registered worktrees, active models, Gate.io data, journals, evidence and backup archives untouched.
- Full 43-root Restic restore drill from exact Nov20 snapshot is in progress in isolated `/var/tmp`; remote Dropbox restore and replacement-host recovery are still separate gates.

The 5 GB objective is not yet met. Remaining footprint is not disposable cache; any further reduction needs a reviewed cold-storage/recovery plan for protected candidates, worktrees, runtime/model assets and backups.

## 7. Recovery validation update — 2026-11-20 13:50 UTC

- Local full Restic recovery: `restic check --read-data` passed (205/205 packs, zero errors); full 43-root snapshot restored in isolation (65,047 files/directories, 9.089 GiB), 12/12 required roots and four static configuration hashes passed. Test tree removed.
- Dropbox compact core remote recovery: exact remote object copied back, SHA-256/size matched its sidecar (`f4702fff3275f828706e081c4f4b3e4dc937058b958bd54f8dbefa599e3d01ec`, 398,216,865 bytes); GPG, Zstandard and safe tar listing passed (8,897 entries); full extraction passed; active release 620/620 and rollback release 582/582 manifest files verified; main Git object connectivity passed. Test tree and downloaded object removed.
- Remote restore evidence is stored at `.../2026-11-20T1323Z/dropbox-core-remote-restore.json`; local full restore evidence is stored at `.../2026-11-20T1323Z/full-restore-drill.json`.
- The Smart Storage Manager now reports local and remote restore independently. Replacement-host boot/recovery remains NOT_PROVEN; no backup pruning or destructive cleanup is authorized.

## Dashboard contract update — 2026-11-23

### Current application/runtime and memory budget
- Application/runtime target: strictly below **10,000,000,000 allocated bytes (decimal 10 GB)**; scope is /opt/hes-trade-agent plus HES-owned runtime state/logs.
- RAM target: aggregate HES service-cgroup memory strictly below **5,000,000,000 bytes (decimal 5 GB)** during a representative soak.
- The historical 5 GB complete-local-footprint metric is a legacy diagnostic only. Evidence, backups/offsite staging and temporary/restore artifacts are separate subtotals and are not part of the application/runtime numerator.
- Use the exact IDLM snapshot and global (st_dev, st_ino) deduplication. Show logical path bytes, unique physical allocated bytes and shared-inode path bytes separately.
- Show the current and soak memory readings, HES cgroup count, scan errors, missing roots, unclassified temporary paths and the last successful audit.

### Status semantics
- WITHIN_BUDGET: complete/error-free scope and physical total below the target.
- OVER_BUDGET: complete/error-free scope but physical total exceeds the target.
- SCOPE_INCOMPLETE: unknown temp ownership or incomplete scope; no compliance claim.
- SCOPE_INCOMPLETE_OVER_BUDGET: scope is incomplete and the known/conservative total already exceeds the target.
- Display scan errors, missing roots, unclassified temp item count/bytes, and last successful daily audit. Do not show a green/pass state unless scope_complete=true, application_runtime.within_target=true, and the representative HES memory soak is below its strict limit.

### Safety and operations
- The daily hes-smart-storage-maintenance.timer runs the existing IDLM → Smart Cleanup → Smart Storage chain.
- Automatic cleanup is cache-only and bounded. Release/worktree, model, dataset, evidence, and backup deletion/pruning remain disabled.
- Preserve active/rollback releases and every dirty, unpushed, open, referenced, or unverified path.
- Backup pruning stays blocked until remote restore, replacement-host recovery, and external key escrow are proven.
- The application/runtime 10 GB objective is currently **NOT MET**; RAM is below target in the current sample but soak acceptance is **NOT_PROVEN**. The historical 5 GB full-footprint figure remains a separate diagnostic.

### Worktree reference semantics — 2026-11-23

The dashboard must distinguish the primary repository root from child worktrees. The primary repo root itself must not make every project directory appear referenced. A child worktree path and any parent container that would remove that worktree remain blocked; unrelated sibling paths can proceed to dependency-aware review. The correction is covered by regression tests.



### VPS migration prerequisites — 2026-12-05

1. Reduce application/runtime below 10 GB before transfer; preserve dirty/untracked work, active/rollback releases, canonical market data, journals, evidence and backups.
2. Validate aggregate HES service memory below 5 GB during a representative soak; do not change cgroup limits or restart services just to improve the metric.
3. Keep the 2026-12-04 same-VPS isolated portability result (PASS_WITH_EXCEPTIONS) scoped to application portability only; it is not independent replacement-host or full OS recovery proof. Current LXD inventory has no configured storage pool or instance, so reconcile the recovery-lab inventory before another drill.
4. Confirm a replacement provider outside Iran at no more than 10 USDT/month, verify exact disk/RAM specifications, and assume resources may be similar to or lower than the current VPS. Keep exactly one VPS active; do not provision a parallel server in advance. Calculate restore peak plus a safe root-disk reserve. Do not reduce the current VPS HDD before the target disk size and post-reduction budget are proven.
5. Prove exact-current-snapshot full restore, remote recovery, independent replacement-host recovery and key escrow before migration or backup pruning.

Current measured HES cgroup sample (2026-12-05): 9 service cgroups, 1,270,185,984 bytes aggregate current memory; 1,466,376,192 bytes sum of per-service peaks (upper bound, not simultaneous). This is below 5 GB at sample time; representative soak remains pending.

### Temporary-path safety classification — 2026-11-23

The dashboard must separate:
- KEEP_UNREGISTERED_GIT_WORKSPACE: temporary path contains .git metadata; retain until clean/dirty/ignored state and remote provenance are verified.
- KEEP_TEMP_EVIDENCE: archive, backup, restore, recovery, model/data, candidate/release, test/soak/smoke, audit/review, Restic or similar evidence artifact.
- REVIEW_STALE_TEMP / REVIEW_TEMP: generic temporary paths only; review status is not deletion authorization.

Show counts and allocated bytes for each class. No automated deletion of Git workspaces, archives, recovery data, model/data snapshots or test evidence.


## Blackbox experience-memory hot-tail sealing

The canonical `blackbox_experience_memory_v1.jsonl` ledger supports the existing sealed-JSONL reader/writer contract. When the operator explicitly runs the memory builder with `--append`, the runner now seals the hot tail only when it reaches the configured threshold (default **8 MiB**, override with `HES_BLACKBOX_MEMORY_MAX_HOT_BYTES` or `--max-hot-bytes`).

- Sealing uses the existing Zstandard level-9 segment format and the shared journal lock.
- The segment manifest records source/compressed SHA-256, record count, first/last event IDs and timestamps.
- Decompression is verified byte-for-byte before the manifest is committed; readers continue to return the same logical records across sealed segments and the hot tail.
- Read-only preview does not seal or mutate anything. Hypothesis journals are deliberately excluded until their separate writer/reader contract supports sealed segments.
- This is compression only: no retention expiry, pruning, deletion, relabeling, or training-eligibility changes.

A temporary copy of the current 35,174-record experience ledger was tested on 2026-12-14: 31,723,572 logical bytes became a 3,443,095-byte Zstandard segment (**89.15% storage saving**); logical SHA-256 and all records were preserved, and an exact replay appended zero duplicate records. The production ledger was not changed.
