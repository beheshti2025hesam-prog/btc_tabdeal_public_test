# Dropbox capacity correction — 2026-12-02

**Status: correction prepared; no Dropbox mutation performed.** The current Dropbox retention and offsite-cycle scripts are not safe to run for a new upload/prune until the retained-version cap gate is satisfied.

## Verified current footprint

The approved HES cap is **400,000,000 bytes total**, including both HES roots and every retained historical revision.

| Measure | Bytes | Approx. |
|---|---:|---:|
| HES Trade Agent Backups current files (21) | 345,841,190 | 345.84 MB |
| HES Trade Agent Backup Staging current files (7) | 357,101,008 | 357.10 MB |
| **Both roots, current files (28)** | **702,942,198** | **702.94 MB** |
| All retained file revisions (83) | 2,650,232,054 | 2.65 GB |
| Historical revisions beyond latest versions (55) | 1,947,289,856 | 1.95 GB |

Current files alone exceed the 400 MB cap by **302,942,198 bytes**. Counting every revision, the retained-version footprint exceeds the cap by **2,250,232,054 bytes** (about 6.63× the cap). The inventory was obtained by listing revisions for all 28 current files in both HES roots; its totals match the existing 83-record revision metadata summary.

The canonical core currently occupies 314,339,289 bytes and has 7 retained revisions totalling 2,162,986,703 bytes. The staging generation 20261126T220354Z contains a 343,053,692-byte core plus a 14,035,225-byte candidate archive.

See evidence/dropbox/retained_versions_snapshot_2026-12-02.json for the file-by-file revision count and byte totals.

## Root cause in the existing automation

1. hes_dropbox_smart_retention_v1.py builds its main retention plan from current files in HES Trade Agent Backups; historical revisions are emitted separately and are explicitly excluded from the cap calculation.
2. Its global audit sees both HES roots, but apply_prune previously checked only current-file bytes and did not enforce retained revision bytes.
3. hes-dropbox-offsite-cycle.sh performed its pre-build capacity projection against the canonical root only. It omitted HES Trade Agent Backup Staging and all retained revisions. A new staged generation could therefore be uploaded while the global footprint was already over cap.
4. The current revision inventory file is marked partial and lacks per-file revision paths/sizes and payload hashes. It is not a sufficient machine-readable manifest for authorizing pruning.

## Prepared correction

- Added a standalone fail-closed retained-footprint gate. A passing inventory must map every current file to its complete revision list, verify the current revision size against the current listing, and count every revision without deduplication.
- The smart-retention manager now exposes --assert-write-cap and --reserve-bytes; the prune path checks the same global retained-footprint gate before any delete.
- The offsite cycle now runs the gate before building or uploading anything and reserves 380,010,000 bytes for the worst-case staged generation plus sidecars.
- Incomplete revision metadata, a current-file overage, a retained-version overage, or insufficient reserved headroom blocks the cycle.
- Tests cover complete/incomplete inventories, exact path coverage, latest-version consistency, revision counting, cap/reserve checks, and prune fail-closed behavior.

## Current write/prune gate result

The prepared candidate gate was run read-only against the live Dropbox inventories. It returned exit code 30 and write_permitted=false with:

- CURRENT_FILES_OVER_CAP
- REVISION_INVENTORY_INCOMPLETE_OR_UNSUPPORTED_SCHEMA
- KNOWN_REVISION_BYTES_ALREADY_OVER_CAP

The report is saved on the VPS at /srv/hes-evidence/operations/storage-lifecycle/dropbox/hes-dropbox-retained-footprint-preflight-2026-12-02.json.

## What remains blocked

- The original VPS restore marker is PASS, but the independent replacement-host restore attestation JSON/signature are absent. The existing retention service requires that independent proof before pruning.
- The Dropbox connector provides revision listing, but no revision-deletion/restore action was used. No attempt was made to delete a file and re-upload it as a way to reset revision history.
- The metadata inventory needs a complete, path-bound v2 manifest before any revision-retention action can be authorized.
- The staging generation and current canonical core must remain untouched until the independent restore proof, rollback plan, and a verified replacement core are in place.

**No Dropbox upload, move, delete, revision prune, restore, or replacement was performed.**
