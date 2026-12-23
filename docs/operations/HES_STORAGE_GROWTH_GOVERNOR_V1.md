# HES Storage Growth Governor v1

Status: isolated development; read-only; not deployed.

## Purpose
Connect the existing IDLM, Smart Cleanup Manager, and Smart Storage Manager to a conservative capacity admission controller. It forecasts near-term disk growth, protects restore reserve, and identifies only explicitly proven cache/compression candidates.

## Inputs
- Root filesystem total_bytes, used_bytes, free_bytes from one consistent statvfs measurement.
- IDLM global physical inventory and scope-completeness fields.
- Smart Cleanup classifications and dependency evidence.
- Optional timestamped disk history (at least two valid samples); when omitted, the manager automatically loads up to 30 recent valid Smart Storage reports from the evidence history.
- A conservative default 500 MB expected scratch/output budget when a run-specific estimate is not supplied.
- Expected scratch/output bytes for the proposed next research run.
- Separate replacement-host restore, key-escrow, and remote readback evidence.

## Decisions
- BLOCK: inventory incomplete, scan errors exist, or the next run would consume the configured 10 GB restore reserve.
- THROTTLE: headroom is close to the reserve; limit heavy parallelism.
- ALLOW_WITH_CAP: reserve remains intact; run with a bounded scratch budget.
- Growth forecast uses the median of all valid pairwise byte-growth slopes and clamps negative growth to zero. Missing/invalid history is reported as unknown, never guessed.

## Automatic-reduction boundary
- The governor itself performs no mutation.
- It may identify an exact /tmp/pip-* direct-child cache as eligible only when age, type, symlink, same-device, process, open-handle, unit/schedule, and immediate recheck evidence all pass. The existing bounded cache maintainer remains the only executor.
- Text compression is only proposed as a human-reviewed canary when reader compatibility, roundtrip, checksum, atomic write, manifest, no-consumer/no-open-handle, and rollback gates all pass.
- No journal, research source, evidence, backup, release, worktree, unknown temp path, or Restic pack is automatically removed or rewritten.

## 40 GB resize gate
A ready result requires root used bytes below 40,000,000,000, complete physical inventory, replacement-host restore PASS, independent key escrow PASS, remote readback/hash/manifest/restore PASS, and explicit human approval. A same-VPS Restic restore never counts as offsite recovery.

## Verification
Focused unit tests cover growth forecasting, incomplete inventory, reserve admission, exact cache allowlist, compression reader/rollback gates, same-host-vs-offsite distinction, and human resize approval. This module is not installed into the production runner and does not change timers or services.
