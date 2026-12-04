# Smart Cleanup Restore Gate v2 — 2026-12-04

Status: **isolated candidate; not deployed; cleanup authorization remains false**.

## Root cause and correction

The installed Smart Cleanup Manager used a fixed 43-root selector and legacy restore-evidence paths. The current production Retention Planner defines the authoritative `EXPECTED_HOST`, `EXPECTED_TAG`, and `REQUIRED_FULL_PATHS` contract (60 required roots at this checkpoint). The current Restic snapshot has 61 path entries / 60 unique roots and satisfies that contract.

The candidate reuses the shared Retention Planner contract rather than a path-count heuristic. Snapshot selection now fails closed for missing IDs, malformed or timezone-naive timestamps, and any future-dated snapshot. Active and rollback release pointers include `current`, `current-before-4329a3df`, `dashboard-current`, and `precision-current`.

Restore evidence is classified by scope:

- `hes_restic_restore_verification_v1` can prove only a selected-root restore, and only when its snapshot ID matches the selected current full-scope snapshot.
- Full-snapshot restore requires a separate `hes_restic_full_snapshot_restore_v1` record with explicit full-snapshot and temporary-target-cleanup PASS fields, matching the exact snapshot ID.
- Legacy PASS-shaped evidence cannot be promoted to full-snapshot proof.
- Replacement-host restore and independent key recovery remain separate, unproven gates.

The backup-integrity gate requires local/offsite coverage, local and remote integrity checks, matching byte sizes and file counts, and a passing quota guard. A matching size alone is insufficient.

## Current read-only runtime evidence

Fresh IDLM input was generated in `READ_ONLY_DRY_RUN` mode. The candidate ran only in `READ_ONLY_DEPENDENCY_AWARE_DRY_RUN` mode.

- Inventory: 582 items; 483 KEEP, 308 live-referenced, 99 REVIEW_ONLY, 0 dependency-unknown; `delete_authorized=0`.
- Source-audit gate: PASS; no scan errors; no missing roots.
- Root disk: WARN, approximately 13.05% free.
- Local Restic repository: integrity check PASS; latest selected snapshot `f83e4c528908430b0057d0f5ae915fdc22082f76a9ea43bcea8d1ed9d7acf520`; 325 files; 60 required roots; 4,699,487,463 bytes.
- Configured Dropbox Restic destination `HES Trade Agent Backups/restic-production-v1`: 0 files / 0 bytes at inspection; remote comparison found 325 local files missing. Dropbox had 1,444,541,450 bytes free, below the 4,699,487,463-byte local repository size. Remote hash and quota gates therefore FAIL/BLOCKED; no upload or sync was attempted.
- Selected-root restore: PASS for the exact current snapshot. Full-snapshot restore: NOT_PROVEN. Replacement-host restore: NOT_PROVEN. Cleanup authorization: FALSE.

This finding applies to the configured Restic destination only; it is not a claim that every other Dropbox folder or backup artifact is empty.

## Validation and safety

- 178 relevant backup, Restic, retention, storage, Smart Cleanup and precision-retention regression tests PASS.
- Candidate modules pass `py_compile`; `git diff --check` passes.
- Static review found no delete, move, truncate, compression, rotation, Restic prune, remote delete, or service-mutation operation in the candidate manager.
- The production installed manager and planner were not modified. No service restart, timer change, release-pointer change, backup upload/overwrite/prune, data deletion, or trade was performed.
- Candidate is based on GitHub `main` at `ff90f64d6f0b57c5c812bc30e6f5a7ec5ea18ed9`, not the dirty primary checkout's unrelated local branch history.

## Remaining gates

1. Resolve the configured Dropbox Restic mirror/capacity discrepancy through a separately approved backup plan; do not force-sync or delete remote history.
2. Prove a full-snapshot restore and independent replacement-host/key recovery.
3. Obtain independent code review and exact-head GitHub Actions results.
4. Request separate explicit approval before deployment. Cleanup remains disabled until all recovery and retention gates pass.
