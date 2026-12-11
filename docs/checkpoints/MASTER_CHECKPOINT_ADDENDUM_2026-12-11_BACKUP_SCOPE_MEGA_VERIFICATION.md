# HES Backup Scope and MEGA Verification — 2026-12-11

**Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`  
**Branch:** `docs/backup-scope-mega-verification-20261211`  
**Mode:** read-only operational audit plus bounded, disposable connectivity probes; production HOLD.

## MEGA live verification

- The existing dedicated binary `/opt/hes-tools/rclone-v1.76.0/rclone` is present and reports v1.76.0. The system `/usr/bin/rclone` remains v1.60.1-DEV and was not replaced.
- The authenticated remote `hesmega:` is present in the root-only config `/root/.config/rclone/hes-mega.conf` (root:root, mode 0600). Only remote name and option names were inspected; no credential values were read or displayed.
- Live MEGA quota: 21,474,836,480 bytes total; 6,888,075,201 bytes reported used; 14,586,761,279 bytes free.
- Visible remote inventory: `HES Trade Agent Backups` = 1,172,148,615 bytes / 79 objects; `HES Trade Agent Backup Staging` = 5,707,308,331 bytes / 353 objects.
- 32 KiB and 8 MiB temporary probes both uploaded, downloaded and SHA-256-verified. The 8 MiB probe measured approximately 2.08 MiB/s upload and 2.31 MiB/s download in this short test. This is not a sustained multi-gigabyte transfer/allowance guarantee.
- The exact test objects were removed from the probe folder; the folder is empty. However, account quota usage remained about 8,618,255 bytes above the visible remote-object sum. Local rclone help confirms MEGA's default delete moves objects to Trash (`--mega-hard-delete` defaults false). The probes may therefore still occupy Trash quota. No global Trash cleanup was run because it could affect unrelated user data. Future disposable probes should use exact-path hard-delete at deletion time, after reviewing the command.
- This verifies current authenticated connectivity, remote listing, storage quota, and small read/write/hash round trips. It does not prove sustained throughput or full recovery.

## Exact Restic scope reconciliation evidence

- Deployed local backup script `/usr/local/sbin/hes-restic-incremental-backup` declares 61 root arguments.
- One release target is duplicated: active and precision currently resolve to the same immutable release. Therefore the effective unique path set is 60.
- Latest live Restic snapshot: `ec1e3f3d1a842e48cc1c559702cf55b49d71b583402027e838f71a9ff0908391`, timestamp `2026-12-10T06:38:58.60432992Z`. Its `paths` array has 61 entries, 60 unique paths, with the same single duplicate.
- The existing candidate contract in `scripts/ops/hes_restic_retention_plan_v1.py` defines 57 base required paths plus dynamic release targets, yielding 60 unique required paths. Its set exactly matches the latest snapshot: zero missing paths and zero extra unique paths.
- In the existing isolated candidate worktree `hes-smart-cleanup-restore-gate-v2-20261204`, the candidate Smart Cleanup selector imports that shared required-path contract and selects the exact latest snapshot above. Targeted candidate tests: **86 passed**.
- The deployed Dropbox sync validator still hardcodes `len(paths) == 45`; the deployed Smart Cleanup Manager still requires exactly 43 unique paths. Older recovery documentation also contains 43/45-root descriptions. These are stale validators/documentation, not the current full-scope contract.
- The candidate worktree contains uncommitted changes and untracked tests; it is not merged or deployed. The 86 passing tests are candidate evidence only. The 61/45/43 reconciliation is not complete until the backup producer, Dropbox validator, Smart Cleanup/retention selectors, and recovery docs all consume or describe the same reviewed 60-unique-path contract.

## Capacity and safety state

- Local Restic repository: 5,158,794,849 bytes.
- Root filesystem: 84,423,864,320 bytes total; 24,642,297,856 bytes available; 70% used at audit time.
- MEGA has sufficient current storage headroom for one 5.16 GB repository copy in raw capacity terms, but sustained transfer allowance, append/update strategy, integrity verification of the complete repository, and independent restore remain unproven.
- The only available VPS is not an independent replacement host. A same-host restore, even if successful, cannot satisfy the replacement-host recovery gate.
- Backup/sync timers checked in this audit remain disabled and inactive: `hes-restic-incremental-backup.timer`, `hes-restic-production-dropbox-sync.timer`, `hes-encrypted-local-backup.timer`, and `hes-dropbox-offsite.timer`.

## Next actions — ordered and gated

1. Reuse the existing 60-path required-scope module as the single contract; do not create another backup manager or duplicate root list.
2. In an isolated candidate, make the backup producer, Dropbox sync validator, Smart Cleanup/retention selectors consume the same contract. Add exact live-snapshot, missing-required-root, stale-43/45-snapshot, duplicate-path, and future-snapshot tests.
3. Update the recovery documentation to distinguish 61 logical arguments / 60 unique required paths and preserve older 43/45 snapshots as historical records only.
4. Recheck Dropbox's global 400,000,000-byte HES cap and MEGA quota before any bulk transfer. Do not use Dropbox for the full Restic repository.
5. Design a bounded, encrypted/Restic-native MEGA copy and verify every object/hash. Do not overwrite or prune existing recovery generations.
6. Obtain a genuinely independent replacement-host restore environment and attestation. The current single VPS cannot provide this proof.
7. Only after all gates pass, propose timer/retention activation.

## Explicit no-change record

- No production backup/sync script, config, service, timer, repository, release pointer, or trading setting was changed.
- No Dropbox object/revision was uploaded, overwritten, moved, restored, or deleted.
- No MEGA backup generation was uploaded or overwritten. Only two small temporary connectivity probes were uploaded and removed from their remote folder; possible Trash quota impact is disclosed above.
- No timer was enabled; no retention, pruning, global Trash cleanup, or deletion of existing recovery copies was performed.
- No credentials or secret values were exposed.
