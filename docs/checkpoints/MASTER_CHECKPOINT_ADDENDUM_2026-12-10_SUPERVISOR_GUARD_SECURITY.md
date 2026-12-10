# Master Checkpoint Addendum — Supervisor File/Path Security and Guard Integration
Date: 2026-12-10
Status: CI-verified on the exact PR heads; both PRs remain DRAFT / unmerged.

## Scope
Complete the security hardening of PR #247 and repeat the lab-only Guard × Supervisor integration in PR #611. This addendum records code and CI evidence only; it does not authorize merge, deployment, collector activation, or trading.

## Final implementation
- Walk every storage-root path component from `/` using descriptor-relative `openat` and `O_NOFOLLOW`; fail closed if secure no-follow/dir-fd support is unavailable.
- Reject `/` as a storage root. Validate the final storage directory is owned by the effective runtime user and has no group/world permissions.
- Open journal and writer-lock files relative to the pinned directory descriptor. Use `O_NOFOLLOW` and nonblocking open; require regular files, exactly one hard link, runtime-user ownership, and no group/world permissions.
- Bound the append-only journal to 8 MiB and 50,000 events. Validate complete newline-terminated records, schema, sequence numbers, hash chain, lifecycle, boot identity and monotonic ordering; append via descriptor-based writes and fsync.
- Serialize public ledger operations with a process-local re-entrant lock as well as the process-held advisory writer lock. Closing the writer lease invalidates the in-memory session so that the same object cannot write after releasing the lock.
- Keep the Supervisor ledger separate from raw Guard payloads and exchange `trade.sequence`; the Guard retains unknown sequence semantics as opaque evidence and never authorizes execution.

## Hostile and concurrency coverage
Regression tests cover symlinked root ancestors, journal symlinks, hard-linked journal and lock files, FIFO journal and lock paths, oversized journals, event-count limits, group/world-readable and writable paths, filesystem-root rejection, repeated path-component names, unavailable secure-open primitives, post-close writes, and concurrent heartbeat serialization.

## Exact-head CI evidence
- PR #247 head: `24886fc9d780f3b3b9c39578143da04dacf79958`.
  - Dedicated Supervisor workflow run: `48639712559`.
  - **61 tests passed**; static boundary guardrails passed; `NETWORK_COLLECTION=OFF`; `EXECUTION=OFF`.
- PR #611 head: `d6118840f7e8cfd76a067c396b4286b9b46338de`.
  - Supervisor source is byte-for-byte identical to PR #247; blob SHA-256 object ID: `64138c1c5d85c74bfe71d47896b371b280e51ff4`.
  - Forward Integration Verification run `48640097932`: **207 passed**; `FORWARD_INTEGRATION_SCOPE=PASS`; `EXECUTION_EXPECTED=OFF`; `COLLECTOR_START=FORBIDDEN`; `EXECUTION_START=FORBIDDEN`.
  - HES Full Regression Gate run `48640098322`: **1,806 passed + 84 subtests passed**; `HES_REGRESSION_GATE=PASS`.
  - Actions Execution Canary run `48640097685`: success; this is a CI runner/action integrity check, not trading execution.

## Review and release boundary
- A second-pass internal source review was completed, including checks of path traversal, file types/link counts, privacy permissions, size/event bounds, descriptor lifetime, writer-lock release, process-local concurrency, and Guard/Supervisor separation.
- No GitHub review submissions or third-party security audit are recorded. Do not describe this as an external audit.
- Both PRs remain OPEN / DRAFT / unmerged. No VPS changes, deployment, collector start, order submission, or live execution occurred.
- Next acceptance gate: owner review of this evidence and explicit promotion decision. Any external security audit, if required, must be performed by an actual independent reviewer; it cannot be inferred from these internal checks or green CI.


## Current branch-head refresh — 2026-12-10

- The PR branch was rebased onto current `main` (`ff90f64d6f0b57c5c812bc30e6f5a7ec5ea18ed9`) so it no longer carries the stale base that caused unrelated full-repository CI failures.
- Current exact PR #247 head: `44fbf78a77f4d465352fb566df05605910af38eb`.
- Exact-head Actions status: **33/33 workflows successful**, including the dedicated Supervisor workflow.
- Dedicated Supervisor workflow `48640504268`: **61 passed**; static boundary guardrails passed; `NETWORK_COLLECTION=OFF`; `EXECUTION=OFF`.
- Exact-head full repository pytest: **1,939 passed + 84 subtests passed**. HES Full Regression Gate: **1,832 passed + 84 subtests passed**.
- The branch remains OPEN / DRAFT / unmerged. GitHub review submissions remain absent; this is internal source review plus CI evidence, not an external security audit. No VPS changes, service activation, collection, order submission, or deployment occurred.
