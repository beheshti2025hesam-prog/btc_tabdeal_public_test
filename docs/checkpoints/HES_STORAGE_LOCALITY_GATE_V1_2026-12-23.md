# HES Storage Locality Gate v1 — 2026-12-23

Status: isolated development branch; tests pass; not merged or deployed.

## Why this change exists
A Restic repository on the same VPS consumes the same root filesystem. A successful restore from that repository proves a same-host restore path only; it does not prove offsite recovery and does not reclaim local disk space.

## Live evidence from the VPS (2026-12-23)
- Root filesystem: 66,916,573,184 bytes used; target is below 40,000,000,000 bytes.
- Restic local repository: 18,415,664,595 logical bytes; 18,418,208,768 allocated bytes; 1,145 files.
- Restic: 32 snapshots; 17.142 GiB raw repository data; 272.102 GiB restore-size across snapshots.
- Current backup-scope manifest: schema `hes_restic_backup_scope_v1`, 60 unique roots, three release targets. The current full snapshot has 60 unique roots; an older manager hard-coded 43 and therefore missed the current snapshot.
- Current exact-scope full snapshot: `a3bd1b5ded057a48bf6a83dac0f78db7792ce1352815567d11f7035daacdb116`, captured 2026-12-23T14:47:15Z.
- Restic remote subdirectory in Dropbox: zero files / zero bytes.
- Entire HES Dropbox backup folder: 364,211,075 bytes used against the 400,000,000-byte policy cap.
- Uploading the missing Restic repository would project 18,779,875,670 bytes in that folder; the existing sync script correctly blocks before upload.
- Dropbox account free space was 574,854,350 bytes; the account quota is also below the full-repository transfer requirement.
- A same-host restore marker exists and reports PASS, but it refers to snapshot `eac3a9c71382b14c94ebe49f3739c331a95e40760d932b38189f66dc9b79cccb` from 2026-12-17, not the current 2026-12-23 full snapshot. It is stale for the current snapshot. Replacement-host restore remains NOT_PROVEN.

## Implemented in this branch
1. Read the current Restic backup-scope manifest and validate schema, host, tag, root count, required project/evidence roots and release-target membership.
2. Select the latest non-future full snapshot by exact manifest path-set equality instead of a hard-coded 43-root count.
3. Explicitly classify the local repository as SAME_VPS. A same-host repository never counts as offsite and never counts as local bytes reclaimed.
4. Only populate `offsite_latest` after remote hash verification and exact file-count/byte-count match. A missing remote remains `REMOTE_MISSING`.
5. Add global HES Dropbox folder-cap enforcement (400,000,000 bytes), in addition to account free-space reserve. The guard reports projected folder bytes and fails closed before any upload.
6. Report logical repository bytes separately from allocated bytes, counting unique inodes for physical allocation.
7. Prefer the current restore-verification marker and require its snapshot ID to match the latest exact-scope full snapshot before treating the restore evidence as current.

## Verification
- Baseline before changes: 40 tests passed.
- Updated Smart Cleanup Manager tests: 47 passed.
- Combined Smart Cleanup Manager + Smart Storage Manager: 74 passed.
- Storage / backup / Restic / lifecycle / dedupe regression group: 163 passed.
- Live read-only manager evaluation: scope manifest PASS (60 roots); local integrity subset PASS; offsite REMOTE_MISSING; Dropbox folder cap BLOCKED; same-host restore marker PASS but stale for latest snapshot; replacement-host restore NOT_PROVEN.
- `git diff --check`: PASS.
- No Restic snapshot was pruned; no upload or remote mutation occurred; no service/timer was started or modified; no deployment or merge occurred.

## Remaining blocker to the <40 GB target
The current 400 MB Dropbox policy cannot hold the 18.42 GB Restic repository. The local repository must remain protected until a truly independent destination and replacement-host restore are proven, or the user explicitly changes the backup-capacity/retention constraints. Do not solve the disk target by weakening recovery gates or deleting protected backup generations.

## Follow-up — Smart Growth Governor integration (isolated branch only)

- Added scripts/ops/hes_storage_growth_governor_v1.py and focused tests. It uses a median pairwise growth slope over up to 30 recent Smart Storage reports, forecasts 24-hour growth, and applies a 10 GB available-space reserve plus a default 500 MB scratch allowance.
- Integrated the governor into the existing Smart Storage Manager report and CLI. Historical measurements are discovered from prior dated evidence reports; callers may provide an explicit history file and expected run-growth estimate.
- Admission decisions are BLOCK / THROTTLE / ALLOW_WITH_CAP. Incomplete inventory, scan errors, or reserve violations block heavy runs; the report never starts/stops a job.
- Compression candidates require compatible readers, roundtrip/hash, atomic-write, manifest, no-consumer/no-open-handle and rollback evidence. Cache eligibility is limited to the exact direct-child /tmp/pip-* allowlist with all live rechecks. Neither candidate type is executed by the governor.
- Corrected root used-byte accounting to match df's Used column: f_bfree determines actual used bytes; f_bavail is reserved for user-available headroom. The reserved-block difference is now reported separately.
- IDLM exact-path ownership map now recognizes eight verified Chromium/browser runtime assets staged in /tmp by the remote desktop platform account as KEEP_PLATFORM_TEMP. This is a narrow exact-name mapping; similar-looking unknown paths remain UNCLASSIFIED_TEMP/KEEP.
- Fresh live branch audit: 939 inventory items, zero scan errors, zero missing roots, zero unclassified temporary items/bytes; global inode accounting PASS and complete scope PASS.
- Fresh live capacity: df-compatible root Used 67,049,783,296 bytes (67.05 GB), user-available 13,062,615,040 bytes, target gap 27,049,783,296 bytes. The reserved-block accounting discrepancy was corrected and separately reported.
- Live 24-hour median-pairwise growth forecast: 1,932,711,642 bytes from 30 recent valid reports. With 10 GB restore reserve and 500 MB default scratch allowance, admission is THROTTLE with one heavy run at a time; the forecast is included in required headroom.
- Live resize gate remains BLOCKED: used bytes exceed 40 GB and replacement-host restore, independent key escrow, remote readback/hash/manifest/restore, and human approval are not proven. No deletion, compression, Restic prune, backup-retention change, move, service/timer change, or filesystem resize is authorized.
- Production services, timers, backup data, dashboard, releases and trading remain untouched. Only temporary read-only reports were written under /var/tmp.
- Latest focused regression group after fail-closed forecast and regular-file compression gates: 152 tests PASS; py_compile and git diff --check PASS.

- Additional safety hardening: missing/invalid growth history now forces THROTTLE (one heavy run maximum); compression canaries must identify a regular file, not a directory. Live forecast remains PASS and the live admission remains THROTTLE.
