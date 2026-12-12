# HES Trade Agent — Recovery Lab & Portability Master Checkpoint

**As of:** 2026-12-04 (Tehran time)  
**Checkpoint:** SAME_VPS_RECOVERY_LAB_AND_PORTABILITY  
**Disposition:** SAME_HOST_CANDIDATE_INTEGRATION_PASS / INDEPENDENT_HOST_RESTORE_NOT_PROVEN / RETENTION_BLOCKED

## Decision

Reuse the existing private GitHub [HES Recovery Lab](https://github.com/beheshti2025hesam-prog/hes-recovery-lab). Do not create a parallel lab, another VPS, a paid storage destination, or a duplicate backup/restore stack.

The current topology is one production VPS plus a root-owned staging directory and an LXD directory-backed storage pool/profile on that same VPS. This is logical separation only. No separate physical recovery disk exists.

## Changes completed in this checkpoint

- Created /srv/hes-recovery-lab (root:root, mode 0700) with incoming, restore-root, reports, tmp, manifests and lxd-pool.
- Created LXD directory-backed storage pool hes-recovery-lab at /srv/hes-recovery-lab/lxd-pool.
- Created offline-only profile hes-recovery-lab-offline: 2 vCPU, 2 GiB RAM, root disk on the Recovery Lab pool, no NIC device.
- Live LXD inventory (read-only, 2026-12-04): daemon active, version 5.21.10 LTS; two containers exist and both are STOPPED, autostart=false, and attached to the offline-only profile with no NIC device: `hes-restic-clean-restore-20261204` and `hes-restic-recovery-target-final-20261204`. The latter's rootfs contains pre-existing secret copies and remains quarantined; no secret values were read. Running instance count is zero.
- The dir pool uses /dev/vda1 ext4 and has no hard disk quota. Both current containers share the VPS kernel and root filesystem; they are same-host application recovery targets only. No container was started or mutated during this inspection.
- Updated the Notion DNA/roadmap, Master Checkpoint, Dashboard backup/recovery documentation and Operations runbook.
- Updated the separate Recovery Lab GitHub README, operating contract and live VPS preflight report.

## Capacity snapshot

- Root filesystem: /dev/vda1, ext4.
- Total bytes: 84,423,864,320.
- Available after staging directory creation: 35,295,404,032 bytes.
- Latest available after LXD pool/profile setup: 34,571,321,344 bytes.
- Free inodes: 4,798,074.
- Complete HES footprint: 30,927,888,384 bytes (30.928 GB) against strict <5,000,000,000-byte target; NOT ACHIEVED.
- Do not stage a full second HES tree or Restic repository. Free filesystem capacity is not proof of HES footprint compliance.

## Recovery evidence

### Same-host core + sidecar integration — PASS

- Temporary candidate archive: 352,815,077 bytes; SHA-256 d7fa0079434492a889705f192179df3ba840117f058cc9fedec870e1f24be6ac.
- Current full-core restore drill passed; 3,143 release files verified.
- Parent-index sidecar: 529,203,200 raw bytes; 168 changed paths; zero parent-reused objects; zero tombstones; 5,031 target paths.
- Sidecar reader applied the delta to a new copy: PASS; 5,031 final path entries; parent tree untouched.
- Reader tests: 26/26 PASS.
- Temporary candidate archive, extraction, delta, package and restore destination were removed after evidence capture. Original parent archive unchanged.

This is same-host candidate validation, not an independent replacement-host restore and not a production backup.

### Historical LXD application restore — 2026-11-23

- Ubuntu 24.04.5 LTS, 2 vCPU / 2 GiB RAM, no NIC/routes.
- 1,645 tests + 84 subtests passed; active-release smoke passed.
- 26 HES service units and 11 timer units passed static validation.
- Read-only dashboard returned HTTP 200 on loopback.
- The fixture was left STOPPED with autostart disabled at that time. The 2026-11-23 fixture is absent; current live inventory has two separate stopped 2026-12-04 containers (see current inventory above). Do not describe the historical fixture as currently present.
- Overall application recovery: PASS_WITH_EXCEPTIONS. LXD shared the source VPS kernel and did not prove independent-host recovery.

## Open blockers and hard safety gates

- Full-scope Restic replacement-host restore: NOT PROVEN.
- Restic replacement-host public trust key and signed attestation artifacts: NOT AVAILABLE in the recorded audit.
- Independent-host recovery must use a distinct host/kernel and exact full-scope snapshot/root reconciliation, followed by a valid signed attestation.
- Directory-backed LXD pool has no hard disk quota. Before creating an instance, establish a fail-closed peak-space ceiling and verify production free-space reserve, inode headroom and exact artifact size.
- Complete HES footprint remains over the <5 GB target.
- cleanup_authorized=false. No backup prune, Restic forget/prune, Dropbox revision deletion, candidate/worktree/release retirement or broad cleanup.
- No production service restart, deployment, release-pointer change, exchange authentication, live trade or order placement.

## Next actions

1. Review the existing LXD dir pool and choose a safe hard capacity guard or a measured fail-closed peak-space budget.
2. Recheck filesystem/inode headroom and HES footprint immediately before any image download or restore.
3. Create a fresh offline-only LXD instance using the prepared profile only after capacity and network-isolation checks pass.
4. Reuse existing restore scripts and verify source hash, manifest, decryption/integrity, safe extraction, rollback pointers, data/journal/evidence coverage, service units, dashboard smoke and regression.
5. Record a fresh report and hashes in the Recovery Lab repository and Master Checkpoint.
6. Separately provision the Restic public trust key through the documented independent operator-device ceremony and complete a genuine independent-host full-scope restore.
7. Only after independent-host attestation and explicit owner approval may a retention/cleanup plan be considered.

## Canonical references

- [HES Recovery Lab repository](https://github.com/beheshti2025hesam-prog/hes-recovery-lab)
- [Recovery Lab operating contract](https://github.com/beheshti2025hesam-prog/hes-recovery-lab/blob/main/docs/SAME_VPS_RECOVERY_LAB_OPERATING_MODEL_2026-12-04.md)
- [Live VPS preflight report](https://github.com/beheshti2025hesam-prog/hes-recovery-lab/blob/main/docs/VPS_PREFLIGHT_2026-12-04.md)
- [HES Operations backup/restore runbook](https://app.notion.com/p/41d0a937939181358ad7d909c4e2b7bc)
