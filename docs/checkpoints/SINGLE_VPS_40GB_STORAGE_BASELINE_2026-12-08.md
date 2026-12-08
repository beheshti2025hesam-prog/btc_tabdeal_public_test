# HES Trade Agent — Single-VPS 40 GB Disk Operating Baseline
## 2026-12-08

## User-confirmed infrastructure decision

- HES will remain on the **existing single VPS** for now.
- The intended HDD/disk capacity baseline is **40 GB**.
- Do not plan, provision, migrate to, or budget a second VPS unless the user explicitly changes this decision.
- Keep Gate.io as the global market-data source and the selected exchange solely as execution venue, consistent with the existing architecture.
- This is a storage-capacity constraint, not permission to wipe, repartition, resize, reinstall, or migrate the current host.

## Important distinction from today's measurement

A read-only check on 2026-12-08 measured the currently mounted root filesystem at **84,423,864,320 bytes (approximately 80 GiB)**, with approximately 35.9 GB decimal available at that instant. The underlying `vda` block device exposed **85,899,345,920 bytes (80 GiB)**. Therefore the currently inspected host does **not** presently appear to be a 40 GB disk. The 40 GB figure is recorded as the user's intended/target disk baseline; confirm whether/when the provider changes the disk before treating the host as physically resized.

## Proposed 40 GB capacity budget (planning guardrails, not yet deployed)

| Scope | Planning ceiling |
|---|---:|
| OS, packages, SentinelX, base runtime | 8 GB |
| HES application, releases, worktrees, candidates, required evidence | 10 GB |
| Operational data, bounded journals, training and evaluation datasets | 6 GB |
| Encrypted local backup staging / temporary restore workspace | 4 GB |
| Free operational reserve | 8 GB |
| Growth / emergency margin | 4 GB |
| **Total** | **40 GB** |

Hard rules:
- Preserve at least 8 GB of free space under normal operation; alert earlier at 10 GB remaining and apply a hard stop to nonessential writes at 8 GB remaining.
- Keep the canonical HES project/runtime footprint below 10 GB; this remains a strict design target, not a reason to delete unknown files.
- Never store an unbounded second copy of the full Dropbox backup on the VPS. Stage only one bounded encrypted archive at a time; verify upload and recovery evidence before removing a temporary copy under an approved retention policy.
- Keep backups off-host in Dropbox; local staging is temporary, bounded, and must not be the only recovery copy.
- Bound logs, caches, worktrees, candidate artifacts, historical candles, model datasets and replay artifacts by explicit retention and reproducibility policies.
- Use deduplication/content-addressed storage for immutable evidence; avoid storing repeated raw payloads in the Journal.
- Preserve rollback-capable release assets and verified evidence; no blind cleanup by directory size.
- All size accounting must use byte-accurate scope-aware reports that distinguish active runtime, reproducible cache, retained evidence, rollback assets, temporary staging, and unknown/permission-denied content.

## Current blockers and safe next actions

1. The root checkout on the VPS remains heavily dirty and contains permission-restricted paths. Do not run destructive cleanup, reset, or unreviewed migrations there.
2. First create an inventory from an isolated, read-only view; classify every large directory by owner, reproducibility, retention, and recovery proof.
3. Reuse the existing storage manager and backup policy; do not build a parallel cleanup subsystem.
4. Test the 40 GB budget with a simulated capacity report before any provider disk change or reinstallation.
5. Before any disk shrink/repartition/reinstall, require verified off-host encrypted backup, independent restore on a separate environment, filesystem integrity checks, and explicit user approval.
6. No resizing, disk shrink, reinstall, migration, deletion, timer change, service mutation, merge, or deployment is authorized by this planning note.

## Latest measured state

- Project directory raw size: **11,495,701,132 bytes** (approximately 11.50 GB), with some paths inaccessible to the SentinelX identity; this is not a complete permission-independent physical usage report.
- Root filesystem total: **84,423,864,320 bytes**.
- Root filesystem available: **35,866,972,160 bytes**.
- `vda` block size: **85,899,345,920 bytes**.
- Existing checkout: branch `feat/no-trade-counterfactual-maturity-v2`, HEAD `30794d906e2a8ec4ea401c967c32bee1b1c08164`, materially dirty.
- No production code, data, service, timer, disk layout, or backup was modified during this inspection.
