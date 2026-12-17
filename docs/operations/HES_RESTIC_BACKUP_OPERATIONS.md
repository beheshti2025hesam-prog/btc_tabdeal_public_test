# HES Trade Agent — encrypted incremental backup and offsite recovery

## Recovery layout

- Local full-scope Restic repository: `/var/backups/hes-trade-agent/restic-production-v1/repo`.
- The 43-root set explicitly includes the operational healthcheck and both backup runner scripts, so a restored system can re-establish its own backup automation.
- Dropbox Restic repository: `hesdropbox:HES Trade Agent Backups/restic-production-v1`.
- Independent compact recovery archive: `hesdropbox:HES Trade Agent Backups/hes-recovery-core-latest.tar.zst.gpg`, with adjacent `.sha256` and `.manifest.json` files.
- Restic repository encryption and compact-archive GPG AES-256 use the recovery passphrase stored in the owner's Bitwarden Secure Note (owner-confirmed 2026-11-16). The secret is not embedded in the repository, archive, Dropbox, or source control. A root-only working copy exists on the VPS for unattended jobs and is excluded from all backup roots.

The former 1.37 GB daily full-archive Dropbox job is retired. The full-scope Restic repository and the independently encrypted compact recovery archive provide separate offsite recovery paths. The temporary compact-only Restic repository was retired after the full-scope repository passed remote verification.

## Automation

| Job | Schedule | Behavior |
|---|---|---|
| `hes-encrypted-local-backup.timer` | Daily 02:30 UTC, up to 20 min random delay | Incremental Restic backup of 43 recovery roots; health and free-space gates; exact full-scope verification; scope-aware retention; partial read-data integrity check |
| `hes-restic-production-dropbox-sync.timer` | Daily 03:30 UTC, up to 5 min random delay | Quota-guarded `rclone sync`, 128 MiB reserve, then bidirectional `rclone check` |

The legacy `hes-dropbox-offsite.timer` and temporary compact-only `hes-restic-dropbox-sync.timer` are disabled. The full-scope production sync timer is enabled.

## Dashboard release restore-verification compatibility

The isolated Restic restore verifier accepts a named dashboard release only when
its sidecar-verified `HES_RELEASE_MANIFEST_v1.json` is self-identifying with
schema `hes_dashboard_release_manifest_v1`, its `release_id` matches the
directory alias, and the protected baseline binds the exact manifest SHA-256.
For the 2026-12-13 visual-first dashboard, the authoritative protected baseline
is `docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json`.
A shortened source-commit field is accepted only when the restored Git object
store resolves it unambiguously to a full commit object. Manifest artifacts are
verified separately and excluded from the protected-file tree inventory.
Any missing, mismatched, ambiguous, or unbound identity remains fail-closed.

## Retention safety

Restic retention is 7 daily, 4 weekly, 6 monthly, and 2 yearly snapshots, grouped explicitly by `host,paths`. Full 43-root snapshots and evidence-only snapshots therefore belong to separate groups. An evidence-only snapshot cannot replace or cause deletion of the full-system recovery group. Future-dated snapshots are rejected by the full-scope selector.

## Recovery

1. Copy `hesdropbox:HES Trade Agent Backups/restic-production-v1` to an isolated recovery host using `rclone copy`.
2. Retrieve the passphrase from the owner's Bitwarden Secure Note and supply it through a root-only file outside the restored backup tree.
3. Set `RESTIC_REPOSITORY` to the copied repository and `RESTIC_PASSWORD_FILE` to that secret file; run `restic snapshots` and `restic check --read-data`.
4. Select a snapshot with host `hes-vps-recovery-v1`, tag `hes-full-recovery-v1`, and all 43 required roots. Do not rely on the unqualified `latest` alias because partial evidence-only snapshots may exist.
5. Restore to an isolated target first; never overwrite a running production root.

The compact archive can independently be verified and listed with GPG and Zstandard before extraction. Its JSON manifest identifies active/rollback releases, included recovery scope, and exclusions.

## Guardrails

- Dropbox upload is blocked unless current free capacity plus any existing remote repository size can accommodate the complete local repository and a 128 MiB reserve.
- Remote repository sync is checked after transfer; mismatch fails the job.
- Local backup stops if disk free space falls below 512 MiB or operational health is not healthy.
- Cache exclusions are scoped strictly to /opt/hes-trade-agent; /srv/hes-evidence is never excluded by cache name and is backed up verbatim, including cache-named evidence artifacts.
- Backup jobs do not modify trading execution, strategies, market-data sources, release pointers, or order settings.

## Compact Dropbox archive ceiling — 2026-11-16

The encrypted compact recovery-core archive is capped at 400 MiB (419,430,400
bytes), equal to 19.53% of Dropbox Basic's 2 GiB free tier. The current
hes-recovery-core-latest.tar.zst.gpg object is 398,216,865 bytes (about 380 MiB,
18.55% of the 2 GiB tier), so it is within the object-level cap. The builder
fails closed if a future compact archive exceeds 400 MiB.

The full-scope Restic repository is a separate second recovery layer. Current
combined HES Dropbox objects occupy 1,378,284,311 bytes (64.18% of the tier),
with 769,199,337 bytes free; the production 128 MiB reserve guard passes.
The 400 MiB ceiling applies to the compact archive object, not to the sum of
both recovery layers. Do not delete either independent recovery object without
a verified replacement and explicit approval.


## Verified offsite status — 2026-11-20

- The local full-scope Restic repository contains 218 files and is approximately 3.408 GB.
- The Dropbox Restic mirror contains 72 files (981,413,452 bytes). A read-only rclone check found 72 matching files, 146 local-only files, and no remote-only files. The remote is therefore an incomplete strict subset of the local repository; it is not a proven full offsite restore source.
- Dropbox Basic reports 2 GiB total, 1,743,885,121 bytes used, and 403,598,527 bytes free. The quota gate correctly blocks the missing Restic payload plus the 128 MiB reserve. No Dropbox upload, overwrite, prune, or deletion was performed.
- The existing Dropbox compact recovery archive is 398,216,865 bytes and dates from 2026-11-16. It predates the 2026-11-20 dashboard release and must not be treated as a current recovery image.
- The compact archive builder now discovers the current core, dashboard, precision, and verified rollback release trees from live symlinks and the latest healthy dashboard deployment record. It verifies that every discovered release tree is present in the archive.
- The encrypted archive size ceiling is enforced during streaming at 400 MiB. An oversized candidate is rejected and its temporary build is cleaned up.
- The Restic Dropbox mirror uses append-only rclone copy; remote-only objects are never deleted automatically. Quota and integrity gates remain fail-closed.
- The daily local Restic backup remains enabled. The Dropbox sync timer remains enabled but will continue to stop at the quota gate until a sufficiently large free offsite destination is authorized and verified.

A separate free-tier offsite destination with sufficient available quota is still required for the complete Restic mirror. No second provider is configured by this change. Do not delete or replace existing Dropbox recovery objects until a newer candidate has passed integrity checks and an isolated restore drill.


## Restore-space and replacement-host retention gates (2026-11-23)

- The isolated restore drill estimates the full Restic snapshot restore size with `restic stats --mode restore-size` before creating a temporary restore directory. It requires the estimate plus the greater of 1 GiB or 10% safety margin.
- If free space is below that threshold, the drill exits with code `75` and `DEFERRED_INSUFFICIENT_SPACE`; it does not create a partial restore or write a PASS marker. The backup runner then performs a Restic read-data subset integrity check and marks retention as skipped. Backup creation can therefore continue without risking a full disk.
- Retention pruning is blocked until a fresh, independently signed replacement-host restore attestation is supplied. Same-host restore success is necessary but not sufficient.
- The replacement host must restore the exact latest full-scope snapshot, verify all snapshot roots, release manifests/files, Git strategy ref, host configuration, journals/evidence, and a boot/service smoke test. Its JSON attestation must be signed with an Ed25519 private key kept on the replacement host. The source VPS stores only the pinned public key at `/etc/hes-trade-agent/recovery-attestation.pub`.
- Expected source-side attestation files are `/var/lib/hes-operational-health/replacement-host-restore-attestation.json` and `.sig`. Missing, stale, unsigned, same-host, wrong-snapshot, or incomplete attestations block pruning. Backups and integrity checks continue; no snapshot is forgotten or pruned.

### Replacement-host signing outline

Generate the Ed25519 key pair on the independent recovery host, not on the source VPS. Transfer only the public key to `/etc/hes-trade-agent/recovery-attestation.pub` on the source VPS. After a successful full-scope restore and boot smoke test, create the JSON attestation using schema `hes_replacement_host_restore_attestation_v1`, sign the exact JSON bytes with `openssl pkeyutl -sign -inkey recovery-attestation.key -rawin -in attestation.json -out attestation.sig`, and transfer the JSON plus signature to the source-side paths above. Keep the private key on the replacement host/offline escrow.

### Empty optional passive-cost journal

The restored helper verifier permits an empty JSONL file only for
`/var/lib/hes-tabdeal-readonly/passive_cost_observations_v1.jsonl`, and only
when the same restored snapshot contains a valid observer state proving
`last_trade_poll_status=OK`, `retained_fill_rows_after_prune=0`, and a
timestamped poll-evidence object. Every other empty JSONL journal remains a
restore failure. This is not cost-model evidence or permission to qualify
trades; it records the valid no-retained-fill state without fabricating rows.
The empty-journal exception additionally requires the evidence object's
`kind` to equal `poll_marker`, `returned_rows` to be a nonnegative integer,
and `trade_poll_at_ms` to exactly match the positive integer
`last_trade_poll_ms`. Missing, malformed, symlinked, or mismatched state
evidence fails closed.