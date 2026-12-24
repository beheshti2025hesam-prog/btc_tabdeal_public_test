# HES Dropbox Smart Backup Policy V1 — 2026-11-20

## Hard limits

- Maximum combined current HES backup footprint in `HES Trade Agent Backups`: **400,000,000 bytes (400 decimal MB)**.
- Maximum size of any single backup archive: **400,000,000 bytes**.
- Target size for the primary recovery core: **≤380,000,000 bytes** with the current strategy branch ref and commit embedded in the core Git object store.
- Unknown Dropbox objects count toward the cap and are always retained; no wildcard cleanup.

## Backup layout

1. One canonical rolling recovery archive: `hes-recovery-core-latest.tar.zst.gpg`.
2. Keep its checksum, manifest and restore runbook sidecars.
3. The replacement core must contain the latest strategy branch ref `refs/heads/feat/strategy-opportunity-diagnostic-v1` at commit `57acbee273465de22d16711b848a438cf1037d32`. The three separate strategy archives become redundant only after the isolated restore proves that ref and commit are present in the replacement core.
4. Full Restic remains the local full-system backup on the VPS. Dropbox's 400 MB tier is the compact offsite recovery core, not a mirror of the multi-gigabyte local Restic repository.
5. New core versions replace the same canonical Dropbox path only after checksum, AES-256 decryption, Zstandard integrity, isolated full extraction, path-safety and critical-file-hash checks pass. Dropbox revision history is not explicitly deleted by this manager.

## Retention safety

- Default inventory and plan are read-only.
- Unknown or unclassified objects are `KEEP_UNKNOWN`.
- Pruning known old artifacts is blocked unless a restore-verification marker matches the exact live core SHA-256, records all required restore checks as PASS, explicitly approves this policy, and confirms the latest research bundle is verified offsite.
- The manager never deletes local source files, local Restic snapshots, local staging files, or the canonical recovery core.
- The old full-bundle cycle is retired because it removed older local generations and used a separate stable Dropbox object. Its replacement is a bounded, single-core workflow.
- The existing Restic Dropbox sync now fails closed if the whole HES Dropbox folder or its projected post-upload size exceeds 400,000,000 bytes.

## Current measured state (2026-11-20)

- Dropbox HES folder: 2,004,006,371 bytes across 100 files.
- Hard cap: 400,000,000 bytes; current excess: 1,604,006,371 bytes.
- Current compact recovery core: 398,216,865 bytes; previously passed isolated restore on 2026-11-16, but is not a current 2026-11-20 core.
- Latest strategy research archive: 121,466,277 bytes; remote SHA, GPG decrypt and Zstandard integrity passed. A standalone Git-bundle restore failed because the bundle requires prerequisite Git objects; the replacement core must include the matching main Git object store and branch ref. A combined restore using the Nov-16 core plus the latest bundle also failed because the old core Git object store lacks the bundle prerequisites. The new core must capture the current live `.git` object store and branch ref directly.
- Read-only plan preserving the existing core, sidecars, latest research archive and unknown files cannot fit under 400 MB. The current core plus unknown status/audit documents is 398,250,231 bytes after the known-artifact cleanup plan. The replacement core must stay at or below 380,000,000 bytes to leave a safe margin; the research branch must be verified inside it before any research archive is pruned.
- The local full Restic repository is 3,408,166,405 bytes and contains the 2026-11-20 full 43-root snapshot. Its Dropbox copy is incomplete and cannot fit the new cap.

## Implemented

- `scripts/ops/hes_dropbox_smart_retention_v1.py`: read-only inventory/retention planner by default; exact-path deletion is guarded by a restore-verification marker and explicit policy token.
- `tests/ops/test_hes_dropbox_smart_retention_v1.py`: six tests pass.
- `/usr/local/sbin/hes-restic-production-dropbox-sync`: now checks the entire Dropbox HES folder and projected size against the 400 MB hard cap before any upload; DRY_RUN proved the guard blocks the current 2 GB folder without mutation.
- Legacy `hes-dropbox-offsite-cycle.sh` is retired with a fail-closed exit; pre-change copies are preserved.
- Daily read-only Dropbox capacity audit and marker-gated retention timer are installed.

## Remaining gate

A fresh compact core has not yet been built. The normal backup healthcheck blocks at 85% disk usage. Five old generated restore-test directories under `/var/tmp` use about 4.4 GB; they have not been deleted. Explicit approval is still required before removing those five test-only directories to clear the disk gate. No local source files or Dropbox objects have been deleted as part of this policy rollout.

## Restore-test workspace cleanup (2026-11-20)

A fresh pre-delete audit confirmed no open file handles, active processes, or systemd/cron/script references to the five `/var/tmp` candidates. The production Restic repository was rechecked immediately before cleanup: six full snapshots (43 roots each), newest snapshot `6518cb4854b9253a7b14730d60ab04d8db09881ff31742a37cc5cfc15ef14c68` from 2026-11-20 02:49:47 UTC; `restic check` reported no errors.

Deleted four proven disposable artifacts:
- `/var/tmp/hes-restic-compact-restore-latest-20261116` — 924,696,576 bytes; extracted restore tree, reproducible from verified production Restic snapshots.
- `/var/tmp/hes-restic-remote-restore-20261116` — 897,191,936 bytes; second extracted restore tree; no active use or references.
- `/var/tmp/hes-restic-profile-e2e-20261116` — 812,310,528 bytes; isolated E2E test repository with one `offsite-profile` test snapshot, not the production repository.
- `/var/tmp/hes-existing-core-remote-check` — 398,225,408 bytes; its 398,216,865-byte archive SHA-256 exactly matched the canonical Dropbox recovery core (`f4702fff3275f828706e081c4f4b3e4dc937058b958bd54f8dbefa599e3d01ec`), and an identical local staging copy also exists.

Retained `/var/tmp/hes-old-remote-hash-check/hes-offsite-latest.tar.zst.gpg` (1,369,944,609 bytes). GPG decryption and Zstandard integrity passed; its tar content includes historical HES source/docs. It was not proven redundant against the Nov20 full snapshot, so it was deliberately preserved pending a complete content-coverage comparison.

All four deletions completed and absence checks passed. Root disk usage fell from 85% to 80% (available bytes rose from 7,643,955,200 to 10,276,990,976). `/usr/local/sbin/hes-operational-healthcheck` now reports `HEALTHY` (exit 0). No production source, local full Restic repository, Dropbox object, or retained legacy archive was deleted. Evidence manifest: `/srv/hes-evidence/operations/storage-lifecycle/dropbox/temp-restore-artifact-cleanup-2026-11-20.json`.

---

## Supersession notice — 2026-11-22

This 2026-11-20 checkpoint is historical and is superseded by docs/operations/HES_INTELLIGENT_MULTI_LAYER_BACKUP_COMPRESSION_V1.md and the 2026-11-22 recovery runbook. Do not apply its 270 MB target or separate strategy-branch archive assumptions. Current design uses a compact core target below 380,000,000 bytes, a 400,000,000-byte total Dropbox folder ceiling, a shared nested-repository bundle with verified depth-1 restore boundaries, hash-verified live-data snapshots, archive safety scanning, local-only Restic, and an independent GPG key-escrow gate. The previous known-good remote core must not be replaced and remote history must not be pruned until the new core is restored and key escrow is confirmed.


## 2026-11-27 — Dropbox revision-history accounting gate

The 400,000,000-byte limit is defined to include all versions, not only the latest visible object sizes. Audit of the canonical core found 7 Dropbox revisions totaling 2,162,986,703 logical bytes (1,594,479,733 bytes across unique revision content hashes). The current folder's latest-object total is 345,841,190 bytes; replacing the core with the latest locally restored archive would project 374,555,593 latest-object bytes, but would increase the logical all-revisions total to 2,506,040,395 bytes.

The existing manager's current-object audit does not include Dropbox revision history. Never report the all-versions cap as met based only on rclone's current-object inventory. Preserve all Dropbox revisions; do not overwrite the canonical object, delete revisions, or publish a new core while the all-versions ceiling is exceeded. A policy clarification or explicitly approved non-destructive archival boundary is required before remote publication. See `MASTER_CHECKPOINT_ADDENDUM_2026-11-27_BACKUP_RESTORE_DRILL.md`.


## 2026-11-27 — staging restore and disk-health gate

The new 343,053,692-byte encrypted core was uploaded only to the separate top-level HES Trade Agent Backup Staging folder and fully restored from Dropbox successfully. The staging generation contains 7 objects and totals 357,101,008 bytes. The canonical HES Trade Agent Backups folder was not changed; it remains 345,841,190 current-object bytes. If the 400 MB cap includes both top-level folders, the combined current-object total is 702,942,198 bytes and fails. Keep the offsite timer disabled until the owner confirms the cap scope and canonical promotion policy.

The local Restic incremental-backup service was manually tested but correctly failed closed before creating a snapshot because root disk usage was 94% and free space 5.78%, below the 85%-used / 15%-free operational gate. Smart-storage maintenance completed with cleanup_authorized=0 and removed nothing. Keep the local Restic timer disabled until an approved non-destructive storage optimization pass restores the health threshold.


## Owner-confirmed global Dropbox storage ceiling — 2026-11-27

The 400,000,000-byte HES Dropbox ceiling applies globally to every HES Dropbox folder and every historical revision. There are no exclusions for staging, sidecars, Restic repository data, manifests, or prior versions. A fresh recursive audit of both HES root folders found 28 files, 702,942,198 current bytes, and 83 Dropbox revisions totaling 2,650,232,054 logical revision bytes. This is a hard FAIL.

Do not promote the staged recovery core, upload another backup, overwrite or move historical objects, delete any revisions, or enable the offsite timer while the global cap is exceeded. Existing revisions and the staged restore generation remain preserved. The connector can list revisions but does not expose a safe individual revision export/delete operation. The 400 MB target cannot be met while all 2.65 GB of measured revisions remain in Dropbox. Resolve only through a verified external cold-archive and an explicitly owner-approved retirement procedure; never infer deletion authorization from the cap decision.


## Dropbox API capability check — 2026-11-27

Official Dropbox API documentation confirms that a specific revision can be referenced for download using a `rev:` identifier (File Access guide and Files/Download route). This could support a controlled read-only export of historical revisions if a separately authorized API integration is configured. The connected Dropbox tools in this workspace do not expose revision-specific download; their download-link action accepts current file identifiers only.

The official `files/permanently_delete` endpoint is documented as available only to Dropbox Business apps and permanently deletes an entire file or folder; it is not an individual-revision deletion endpoint. The connected Dropbox app exposes only recoverable file/folder delete, not permanent deletion. Therefore do not claim that the historical revisions can be individually pruned, and do not use a whole-file permanent delete as a substitute without a separately approved, verified archival and retirement plan.

Official references:
- https://docs.dropboxapi.com/riviera/docs/guides/file-access
- https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/files/download
- https://docs.dropboxapi.com/dropbox-api/api-reference/user-endpoints/files/permanently-delete


## Owner approval — external archive and revision retirement (2026-11-27)

The owner has explicitly approved this sequence: first export every HES Dropbox file revision to an independent archive outside Dropbox; verify archive integrity and a complete restore; only then permanently retire archived legacy Dropbox files/revision history as required to meet the owner-confirmed global 400,000,000-byte cap. This approval does not authorize deletion before independent archive verification, nor deletion of local evidence, manifests, release history, or source backups.

Execution remains BLOCKED until an independent destination with sufficient verified free capacity and a secure, supported Dropbox revision-export credential path are available. Google Drive is disabled by administrator policy in ChatGPT; SharePoint is discoverable but not connected; Box is excluded by the owner's project decision. The VPS has no standard root rclone configuration and only 4.6 GB free (91% disk use), so it is not an acceptable sole independent archive destination. MEGA is a candidate only: current product information advertises a free 20 GB tier, and rclone documents a MEGA backend, but actual account quota/transfer allowance must be verified and credentials must be configured securely. No MEGA account or credentials are connected.

The connected Dropbox actions cannot download a specified historical revision directly or permanently delete one revision. A supported OAuth Dropbox API export path must be configured with the required scopes before revision bytes can be exported. No Dropbox files or revisions have been deleted, moved, overwritten, or newly promoted; no backup timer was re-enabled. Next steps: secure and test an external archive destination; provision a least-privilege Dropbox API app with revision-list/read/download scopes; export all 83 audited revisions; verify hashes and full restore; produce an exact retirement manifest; then perform only supported permanent whole-file retirement operations, re-audit the global cap, and finally re-evaluate backup scheduling.


## External archive destination update — 2026-11-27

The owner confirms that they already have a MEGA account and authorizes proceeding with MEGA as the candidate independent archive destination for the Dropbox revision migration. Account existence is confirmed; connectivity, available quota, transfer limits, rclone backend authentication, encryption-at-rest strategy, and a complete round-trip restore are NOT yet verified. Do not request or store the owner's MEGA password in chat. Configure credentials directly and securely on the VPS (interactive/secret input), with restrictive config permissions, then test a small encrypted test object and readback before exporting any Dropbox revisions. The VPS remains at 91% disk use, so the VPS must not be the sole archive destination or a staging cache for the full multi-GB export. All archive-first preconditions remain in force; no Dropbox retirement or backup timer reactivation yet.


## MEGA connection preparation — 2026-11-27

- The VPS system rclone is v1.60.1 (Ubuntu package) and does not include the MEGA backend. The system binary and existing Dropbox/Box remotes were left untouched.
- Downloaded the official rclone v1.76.0 Linux AMD64 release from the official GitHub release assets and verified SHA-256 against the release SHA256SUMS: `b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7` (PASS).
- Installed the verified binary separately at `/opt/hes-tools/rclone-v1.76.0/rclone`; its version reports v1.76.0 and its backend list includes Mega. This is isolated and does not replace `/usr/bin/rclone` or alter production backup jobs.
- Created a root-only interactive config launcher at `/usr/local/sbin/hes-mega-config` (mode 0700). It opens rclone's interactive config against a dedicated file `/root/.config/rclone/hes-mega.conf`, with restrictive umask; no MEGA credentials are present or stored yet. User must run it from an interactive SSH terminal and enter credentials directly there; never send password/2FA in chat.
- Before configuring, owner should sign in to the MEGA website once in a browser so MEGA account encryption keys have been initialized, as required by rclone's MEGA backend documentation. Then create remote `hesmega` of type `mega`, enter email/password/2FA locally, and test listing. Only after connection should we inspect actual account quota and transfer allowance.
- MEGA is not a fully mature/low-risk automation target: current rclone support-tier page classifies Mega as Tier 2 with flaky integration tests; its backend documentation warns about rate limiting/blocking and duplicate filenames. Use slow, bounded transfers and verify each object independently; do not use `sync` or deletion commands.
- Current root filesystem remains 91% used with 4.6 GB free. Do not stage the full revision archive on this VPS; prefer a streaming/per-revision transfer with a small bounded temporary spool after destination and revision export path are proven.
- Connection and account quota are NOT yet verified. No MEGA credentials have been entered, no Dropbox revision has been exported, and no Dropbox file/revision has been retired. All archive-first preconditions remain active.


## MEGA archive execution update — 2026-11-27

- Preserve the existing Smart Backup / Smart Storage Manager / Smart Cleanup Manager architecture. MEGA is an additional offsite archive target through the existing dedicated rclone transfer layer; no parallel manager, scheduler, agent, or retention engine is permitted.
- Verified manual current-content mirrors now exist for both Dropbox HES roots: main folder 21/21 files, 345,841,190 bytes; staging generation 7/7 files, 357,101,008 bytes. Both `rclone check --one-way --download` runs passed with zero differences. No Dropbox source was changed. These mirrors are not yet part of the scheduled production backup service.
- Live revision inventory: 76 revisions across 21 main-folder files plus 7 staging revisions = 83 revision records. Dropbox `content_hash` deduplication identifies 70 unique payloads and 13 duplicate records. Logical revision bytes are 2,650,232,054; unique-content bytes by metadata hash are 2,067,633,510; duplicate savings are 582,598,544 bytes. Keep every original path/revision mapping in the manifest, including duplicate records. This is metadata dedup evidence only; payload SHA-256 and MEGA readback are still mandatory.
- The dedicated read-only Dropbox OAuth credential is now configured at `/root/.config/hes-dropbox-revision-export/token.json` with mode 0600. Confirmed metadata: offline OAuth, PKCE S256, scopes limited to `files.metadata.read` and `files.content.read`; helper self-test PASS. Do not display or copy credential values.
- Remaining hard gates: supported revision-specific download/export streaming to MEGA; per-unique-object SHA-256, Dropbox content-hash and MEGA readback verification; encrypted mapping manifest; independent restore on a separate host; complete restore attestation. Current VPS free disk is insufficient for the 9.75 GB Restic restore-size, so do not claim independent disaster recovery.
- The owner-approved archive-first rule remains absolute: no Dropbox file/revision is deleted, moved, overwritten, or retired until every required payload is archived and verified and the independent restore passes. No production timer is enabled or changed by this update.


## Revision archive progress — 2026-11-27 10:23 UTC

- Built a root-only local revision metadata inventory at `/var/lib/hes-backup-archive/dropbox-revision-inventory.partial.json` (mode 0600). It contains all **83** original path/revision records, each with revision ID, server/client timestamps, size, Dropbox content hash, and pending SHA-256/export status; it maps the 83 records to **70** unique content objects. Summary: 2,650,232,054 logical bytes; 2,067,633,510 unique-content bytes; 582,598,544 duplicate bytes avoided.
- Encrypted the inventory with GPG symmetric AES-256 using the existing protected recovery key. Uploaded encrypted inventory and SHA-256 sidecar to `hesmega:HES Trade Agent Backups/Dropbox-revision-archive-20261127/manifest/`. Both objects passed MEGA readback/checksum verification. Encrypted manifest SHA-256: `fa4647d77b14f4639d5368e3e9c21c3b5b4260186923802a1c44621b22fafaed`. The word `partial` is intentional: payload SHA-256 fields remain pending until revision bytes are exported.
- MEGA staging core stream was read back and checked: SHA-256 `397ac5d52405b7e4ce3843e4a196dcac677d20a209b5b0b01ebfff0dc2482428` exactly matches the staged core manifest. Streaming GPG decryption and Zstandard integrity test (`--long=29`) from the MEGA object passed. This is a cryptographic/integrity check on the MEGA copy, not a separate-host full restore.
- Main current mirror: 21/21 files, 345,841,190 bytes, zero differences. Staging mirror: 7/7 files, 357,101,008 bytes, zero differences. No Dropbox source object or revision was mutated.
- Remaining: export the 70 unique historical revision payloads through the revision-specific Dropbox download API; compute and verify SHA-256 per object against Dropbox content hashes; update and re-encrypt the manifest with object hashes and verified MEGA locations; then restore from MEGA on a separate host with the recovery key. The revision-specific API download call is not currently executable through the connected tool path. Do not substitute Dropbox restore-to-path because that writes to Dropbox.
- No deletion, move, overwrite, promotion, or timer change occurred. Overall recovery remains NOT READY.


## Architecture correction — MEGA freeze and single-cloud policy (2026-11-27)

**Authoritative operational correction; no remote data deletion is authorized.** The permanent HES off-site backup target remains Dropbox only, within the owner-approved global 400,000,000-byte HES Dropbox ceiling. This project ceiling is distinct from Dropbox Basic's account-wide 2 GB quota. Reuse the existing Smart Backup, Smart Storage Manager, Smart Cleanup Manager, encryption, audit, and restore-runbook components. Do not add a second cloud target, backup manager, scheduler, daemon, or retention engine.

MEGA is **not** an approved permanent HES backup destination and must not be added to production backup jobs, timers, dashboard readiness logic, or future architecture diagrams as an operational target. Freeze further MEGA uploads, synchronization, migration, and automation. Treat existing MEGA objects as temporary holding/mirror copies only. Preserve them unchanged for now: this decision does not authorize deleting MEGA objects, credentials/configuration, local manifests, Dropbox objects, or Dropbox revision history. Do not run `sync --delete`, remote cleanup, Dropbox restore-to-path, or destructive migration.

Earlier MEGA mirror and manifest checks are historical evidence only. They do not establish a complete revision archive or independent disaster recovery. Historical Dropbox revision payload export was not completed; the metadata inventory remains partial with payload hashes pending; independent full restore of the 9.75 GB Restic recovery set was not completed. Disaster recovery therefore remains **NOT READY**.

The 400,000,000-byte ceiling includes all HES Dropbox folders and historical revisions. Recorded audit (28 current files / 702,942,198 current bytes; 83 revision records / 2,650,232,054 logical revision bytes) is a FAIL. Do not resolve this by declaring MEGA permanent. Do not overwrite, move, prune, or delete Dropbox history. Before any retirement action, establish a supported, independently restorable recovery archive and a precise retirement plan, then obtain fresh explicit owner approval for the exact destructive operations. Respect the current Dropbox workflow limitation on revision-specific download/deletion; do not substitute whole-file deletion.

**Next safe sequence:** (1) preserve all copies and freeze MEGA activity; (2) audit the active Dropbox-only backup path and timer/health gates without enabling or changing timers; (3) determine a supported non-destructive path to satisfy the global Dropbox cap while preserving recovery; (4) run an independent restore on a separate host with adequate capacity; (5) only after evidence and explicit approval, retire temporary MEGA material/configuration if no longer needed. Until then, MEGA remains frozen, Dropbox remains the sole approved operational cloud destination, and no source/history is deleted.


## Live safety controls and Dropbox audit limitations — 2026-11-27

- The automatic `hes-dropbox-smart-retention-apply.timer` was **disabled and stopped** as a precaution because its service contains an explicit remote-delete path (`--apply-prune` with `DELETE_REDUNDANT_HES_DROPBOX_BACKUPS`) and a restore-verification marker already exists. This prevents unattended Dropbox pruning while the owner-approved all-revisions/global-cap policy is unresolved. No deletion was performed by this change.
- The read-only `hes-dropbox-smart-audit.timer` remains enabled and active. The HES operational health-check timer also remains active; do not disable either. The daily Smart Storage maintenance timer remains active.
- Latest read-only audit report (2026-11-27 04:03 UTC) reports 345,841,190 bytes for only `hesdropbox:HES Trade Agent Backups`, with 7 KEEP and 14 KEEP_UNKNOWN objects, 0 prune candidates, and `NOT_RUN_READ_ONLY`. Its own policy explicitly says Dropbox core revisions are not targeted. It does **not** prove compliance with the global all-folders/all-revisions 400,000,000-byte ceiling and does not include the separate staging folder.
- The previously audited staging folder contains 357,101,008 current bytes; combined with the canonical folder's 345,841,190 bytes, the two current-folder totals are 702,942,198 bytes before counting historical revisions. The 83-revision / 2,650,232,054 logical-byte audit remains the relevant historical inventory. Global cap status is therefore still **FAIL / unresolved**, notwithstanding the canonical-folder-only audit result.
- Live system inspection confirms the dedicated MEGA rclone config and `hesmega` remote still exist, but no active HES systemd backup unit references MEGA. The MEGA config and remote data were intentionally left untouched. No MEGA transfer or automation was started.
- Dropbox offsite timer and local Restic backup timer remain disabled. Local Restic backup service is currently blocked by the operational disk-health gate (91% disk use / about 4.4 GB free); this is not a reason to bypass the health gate. Data-health monitoring remains enabled.


## Global Dropbox audit correction and fail-closed retention guard — 2026-11-27

The existing read-only Dropbox audit was corrected in place (with a pre-change backup of the script) to report both approved HES Dropbox roots: "HES Trade Agent Backups" and "HES Trade Agent Backup Staging". It separately reports historical revision metadata and does not double-count historical revisions as current files. The retention apply path now refuses canonical-folder-only pruning whenever the combined current HES Dropbox folders exceed the 400,000,000-byte cap. This is an additional fail-closed guard; it does not delete or move anything.

Verified read-only report at 2026-11-27 10:35 UTC:
- Canonical folder: 21 current files, 345,841,190 bytes.
- Staging folder: 7 current files, 357,101,008 bytes.
- Combined current HES Dropbox files: 702,942,198 bytes; over cap by 302,942,198 bytes; global status **FAIL**.
- Historical version metadata: 83 revision records, 70 unique content objects, 2,650,232,054 logical revision bytes, 2,067,633,510 unique-content bytes, 13 duplicate revision records. Payload export remains incomplete; zero revision payload SHA-256 hashes are verified.
- The canonical-only audit's old under-cap status was a scope error and must not be used as proof of compliance. The new report explicitly marks global cap failure and global-scope pruning unauthorized.
- The pruning timer remains disabled; read-only audit, operational health, and Smart Storage maintenance timers remain enabled. No Dropbox or MEGA content was modified.

The new staged recovery core's Dropbox manifest identifies a 343,053,692-byte archive created 2026-11-26 21:55:13 UTC, SHA-256 397ac5d52405b7e4ce3843e4a196dcac677d20a209b5b0b01ebfff0dc2482428, active release 6f03a3fd42adfec6ab2e425f6709ef456ede8ea8, and rollback release 737d0555f9348f1e2584714a988d0751bb4448d4. The staging copy is newer than the currently canonical 314,339,289-byte core, so it must not be discarded or overwritten until direct remote integrity checks and an isolated restore are complete. The existing VPS has insufficient free disk for the full isolated restore (about 4.4 GB free); replacement-host restore attestation is still outstanding. Therefore no promotion or pruning is authorized yet.



## Staging recovery-core full isolated restore — PASS (2026-11-27)

The newer staging core at Dropbox path /HES Trade Agent Backup Staging/20261126T220354Z/hes-recovery-core-latest.tar.zst.gpg was downloaded directly to a temporary isolated workspace on the existing VPS and fully restored/validated using the project's production restore-drill verifier. This was a full isolated extraction and content validation, not merely a stream-integrity test.

Evidence:
- Archive size: 343,053,692 bytes.
- SHA-256: 397ac5d52405b7e4ce3843e4a196dcac677d20a209b5b0b01ebfff0dc2482428 (matches Dropbox stream and staging manifest).
- 22,100 archive members; unsafe paths: 0.
- Full isolated extract, GPG decrypt, Zstandard integrity, path safety, critical file hashes, live-data snapshot, opaque workspace overlay, historical-archive Restic coverage, Hoshyar runtime Restic coverage, and forward-root inventory: all PASS.
- 3,143 release files verified across active, rollback, dashboard, and precision release targets.
- The temporary downloaded archive and isolated extraction directory were removed after successful verification. The Dropbox staging source was not changed.
- Evidence report: /srv/hes-evidence/operations/storage-lifecycle/dropbox/staging-core-restore-verification-2026-11-27.json
- Evidence report SHA-256: c69eaed6b8f9c4bb7a05180a4e1a0a783d4bfeb35062e8a4830be973c7876c28

**Scope limitation:** This restore ran on the existing source VPS. It is not an independent replacement-host restore and does not satisfy the replacement-host attestation gate for Dropbox history pruning. The canonical Dropbox core remains unchanged; the newer verified archive remains in staging. No promotion, overwrite, move, or deletion was performed. The Dropbox global current-file cap remains FAIL (702,942,198 bytes across both HES roots), and historical revision payload export remains incomplete. The next promotion/retention step must wait for a separately attested replacement-host recovery and explicit approval of any Dropbox overwrite/history-retirement action.



## Storage baseline and legacy-audit mismatches — 2026-11-27

Read-only physical inventory:
- Project checkout including releases, candidates and worktrees: 11,107,893,248 bytes (about 11.11 GB).
- Local backups and offsite staging: 16,440,545,280 bytes (about 16.44 GB).
- Independent evidence store: 609,259,520 bytes (about 0.61 GB).
- Root filesystem: 50 GB total, about 43 GB used, 4.2 GB free (92% used).
- The Smart Storage Manager's full local HES footprint was 35,650,195,456 physical bytes. Its current 5 GB target applies to the entire local footprint including backups/evidence; this is not the user's accepted application/runtime target. The approved target is <10 GB for application/runtime, with backup generations, restore staging and independent evidence accounted separately. Do not use the current 5 GB full-footprint status as the application/runtime acceptance metric. Split and correct this reporting before using it for migration sign-off.
- Smart Cleanup inventory contained 1,489 items: 659 KEEP, 830 REVIEW_ONLY, 332 live-referenced, and zero deletion authorized. Large HES candidate/worktree/release/backup areas remain protected. Large REVIEW_REGENERABLE_CACHE entries belong to SentinelX/platform paths, not HES; do not remove them as HES cleanup.

Legacy backup-audit mismatch:
- The installed Smart Cleanup Manager still expects a full Restic mirror at Dropbox path HES Trade Agent Backups/restic-production-v1 and reports 271 files missing. This is a legacy architecture expectation; the approved HES design is local Restic plus one compact encrypted Dropbox recovery core, not a full multi-GB Restic mirror. Do not enable or restart hes-restic-production-dropbox-sync.service.
- Its selected remote-restore evidence is dated 2026-11-20 and refers to archive SHA-256 f4702fff3275f828706e081c4f4b3e4dc937058b958bd54f8dbefa599e3d01ec, not the current canonical core or the newer staging core. Do not use that old PASS as proof for the current archive. The current staging core has its own 2026-11-27 full isolated restore report.
- Correct the Smart Cleanup/Smart Storage reporting to validate the approved compact-core workflow and to distinguish same-host restore from replacement-host attestation. No data deletion, Restic pruning, service enabling, or Dropbox mirror sync is authorized by this note.



## Application/runtime footprint measurement correction — 2026-11-27

The accepted resource target is **application/runtime under 10,000,000,000 decimal bytes**, not a 5 GB ceiling on the entire HES operational footprint. Keep separate, non-overlapping accounting for:
1. Application checkout/runtime: /opt/hes-trade-agent plus HES-owned runtime state/logs.
2. Independent evidence store: /srv/hes-evidence.
3. Local backups and offsite staging: /var/backups/hes-trade-agent.
4. Temporary and restore-staging artifacts: HES-owned /tmp and /var/tmp.
5. Host/platform paths, which must not be misattributed to HES.

Do not delete backups, evidence, release/worktree candidates, or unknown paths to make the application/runtime number look smaller. Preserve global inode deduplication and report both physical unique bytes and logical path bytes. The old Smart Storage Manager --target-gb 5 full-footprint result is not an acceptance test for the approved application/runtime target; retain it only as a legacy diagnostic until its schema is corrected. No parallel manager or scheduler is to be introduced.

The next measurement is a fresh read-only IDLM + existing Smart Cleanup inventory, followed by an explicit application/runtime subtotal and separate evidence/backup/temp subtotals. The measurement is not a deletion authorization. Keep the Dropbox 400,000,000-byte global HES cap as a separate offsite constraint, and keep replacement-host restore as a separate gate.



## Fresh application/runtime footprint audit — 2026-11-27 10:54 UTC

A fresh read-only IDLM + existing Smart Cleanup inventory completed successfully (1,487 items; 0 scan errors; 0 unclassified temporary items; global inode deduplication enabled). No deletion was authorized.

- Project checkout physical unique bytes: 11,107,696,640.
- HES runtime state/logs: 317,812,736 bytes.
- Application/runtime subtotal under the approved definition: 11,425,509,376 bytes = 11.426 decimal GB; FAIL against the <10,000,000,000-byte target by 1,425,509,376 bytes (about 1.426 GB).
- HES temporary/restore artifacts: 5,418,209,280 bytes (separate from application/runtime target; preserve until each path is independently classified and approved).
- Independent evidence: 609,259,520 bytes.
- Local backups/offsite staging: 16,439,836,672 bytes.
- Smart Cleanup: 656 KEEP, 831 REVIEW_ONLY, 327 live-referenced, 0 dependency-unknown, 0 deletion-authorized.

Largest project paths are protected or unresolved: candidates 3.167 GB (registered worktree reference), .worktrees 2.538 GB (registered worktrees), releases 1.845 GB (active/rollback references), archive 0.827 GB (protected), staging 0.814 GB (unknown), and forward 0.683 GB (unknown). Do not delete or prune these based only on size. Current active pointer is release 6f03a3fd42adfec6ab2e425f6709ef456ede8ea8; dashboard pointer is dashboard-brand-polish-20261126-v1. A large portion of the remaining size is multiple registered Git worktrees/candidate checkouts; worktree-level dirty-state and merge-ancestry audit is the next prerequisite before proposing any consolidation.

Evidence reports: /srv/hes-evidence/operations/storage-lifecycle/manual-readonly-2026-11-27T105206Z/idlm.json and smart-cleanup.json.
