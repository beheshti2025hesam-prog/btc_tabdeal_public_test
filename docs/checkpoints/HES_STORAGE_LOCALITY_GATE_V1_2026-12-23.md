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

## Follow-up — MEGA egress diagnosis and safe workspace reduction (2026-12-23)

- Confirmed the configured rclone remote is hesmega: and the protected config file exists at /root/.config/rclone/hes-mega.conf (mode 0600). The previous claim that MEGA was not configured was incorrect.
- Read-only rclone about and remote listing hang. Direct TLS tests against all six resolved g.api.mega.co.nz IPv4 endpoints time out during TLS handshake; mega.nz, www.mega.nz, eu.api.mega.co.nz, and a Gate.io HTTPS endpoint also fail from this VPS. This indicates a MEGA-endpoint-specific filtering/routing or remote-side block, not missing MEGA credentials. HTTPS control tests to GitHub and Google succeeded. No upload or delete was attempted.
- Local Restic repository is /var/backups/hes-trade-agent/restic-production-v1/repo (about 18 GB); full backup tree is about 24 GB. A separate encrypted recovery archive exists at /var/tmp/hes-old-remote-hash-check/hes-offsite-latest.tar.zst.gpg (about 1.37 GB). Both are retained because independent MEGA readback/restore cannot currently be proven.
- Root Used at the latest measurement: 65,493,827,584 bytes (~65.49 GB); target gap to 40 GB remains ~25.49 GB.
- Safely removed 19 clean, inactive Git worktrees after checking clean status, preserved each corresponding branch ref, and verified zero open file descriptors. Worktree count reduced from 93 to 75; approximately 1.56 GB reclaimed. No dirty worktree, branch ref, active service, live dataset, backup, or release was deleted.
- A 924 MB Playwright Chromium browser cache in dashboard staging was identified but retained: it is not used by current processes, yet outbound network failure would prevent reliable regeneration and it may be needed for dashboard validation.
- apt-get clean ran; package archive cache was only about 68 KB, so it did not materially change usage.
- Current blocker to reaching <40 GB is offsite backup transfer: MEGA is configured but unreachable over TLS from the VPS. Do not remove Restic, encrypted recovery archives, research datasets, release snapshots, or dirty worktrees until MEGA connectivity is restored and remote hashes + a restore drill pass.

- Connectivity qualification: HTTPS to GitHub and Google succeeds from the VPS, while MEGA domains/API endpoints consistently stall after TCP connect at TLS ClientHello, including forced TLS 1.2/1.3 and HTTP/1.1 attempts. This is MEGA-endpoint-specific filtering/routing or a remote-side block, not a blanket HTTPS outage. The Gate.io HTTPS probe also timed out in this test window. No credentials were changed.

## Follow-up — second pass and alternate destination audit (2026-12-23)

- Fresh root usage after safe workspace reduction: 65,494,364,160 bytes (~65.49 GB), still about 25.49 GB above the <40 GB target.
- Retested configured rclone remotes read-only. `hesmega:` still times out during API/TLS negotiation. `hesdropbox:` is reachable but has only 548.224 MiB free, which is insufficient for the approximately 18.42 GB Restic repository. `hesbox:` is configured with an empty token and cannot be used until its authorization is reconnected. No remote writes were attempted.
- Tailscale is online, but no exit node is configured or advertised by peers; it therefore provides no alternate egress route for the MEGA connection. No route or VPN setting was changed.
- Rechecked temporary storage candidates. Research flow datasets, dedupe outputs/manifests, dirty worktrees, soak diagnostics, the Playwright browser executable, and the 1.37 GB encrypted recovery archive were retained. No safe additional large deletion was identified.
- One attempted read-only Git object ancestry check exceeded its 90-second limit; it made no changes and its result is inconclusive.
- The storage target remains blocked on a verified independent backup destination. No Restic prune, backup deletion, remote upload, Box reconnect, service/timer change, route change, deployment, filesystem resize, or merge was performed.

## Follow-up — third pass: disk reconciliation and MEGA endpoint isolation (2026-12-23)

- Fresh `df -B1 -T /`: 65,494,708,224 bytes used and 14,617,690,112 bytes available. This is still approximately 25.49 GB above the <40 GB target.
- A privileged, same-filesystem `du -x` totals 65,469,583,360 bytes, reconciling with `df` to within about 25 MB. The earlier unprivileged `du` undercounted because it could not read protected directories; no 25 GB hidden-file discrepancy exists.
- Largest root consumers: `/var` 31.07 GB, `/opt` 23.26 GB, `/tmp` 2.76 GB, `/usr` 3.79 GB, and `/srv` 1.57 GB.
- `/var/backups/hes-trade-agent` occupies 25.12 GB: local Restic repository 18.42 GB plus offsite staging, recovery metadata, Dropbox safety mirror and predeploy checkpoints. These remain protected; deleting this tree would make the disk target appear met by sacrificing recovery evidence.
- `/var/lib/sentinelx/uploads/.sentinelx_uploads` occupies about 1.51 GB. Inspection found multiple SDE research-journal JSONL outputs from separate attempts; their SHA-256 hashes differ. They are distinct research evidence, not disposable script scratch, and were retained. No active process held those files open during the check.
- Other large temporary/research trees and the encrypted recovery archive were retained. The deleted-open-file audit found only small system executables/PID files, not a multi-GB reclaim opportunity.
- MEGA API DNS currently resolves to six IPv4 endpoints (66.203.125.11–.16); every endpoint was tested directly with HTTPS and timed out before TLS establishment. Both resolved mega.nz IPv4 endpoints (31.216.144.5 and 31.216.145.5) failed identically. GitHub, Google and drop.pensa.ar HTTPS control probes succeeded. TCP traceroute showed the MEGA and GitHub paths diverging after shared early hops, but does not identify a definitive fault location. The `traceroute` binary is not installed; no package was installed.
- No safe additional large deletion was found. No backup, research journal, release, dataset, route, firewall, service, timer, or remote configuration was changed. No remote upload, restore, prune, filesystem resize, deployment, or merge occurred.
- Required next external dependency: VPS provider/network operator must investigate outbound TCP/443 TLS handshake failures to MEGA API and web endpoints (including 66.203.125.11–.16 and 31.216.144.5 / 31.216.145.5). After egress is fixed, perform remote upload, independent readback/hash/file-count/byte-count verification, and replacement-host restore before reclaiming local backup bytes.
