# HES Storage — Alternate Destination Audit (2026-12-23)

Status: read-only discovery only; no new remote configured, connected, uploaded to, or used for deletion.

## Findings

- MEGA remains configured on the VPS, but its API and website endpoints stall during TLS negotiation. All six API IPv4 endpoints and both resolved website IPv4 endpoints failed in direct HTTPS tests. GitHub, Google, and Microsoft identity/Graph HTTPS endpoints succeeded.
- Dropbox remains reachable but has only about 548 MiB free, insufficient for the approximately 18.42 GB Restic repository.
- The VPS rclone Box remote still has an empty token. Separately, the connected Box account API reports 10,737,418,240 bytes total and 494,060 bytes used (about 10 GiB available). The ChatGPT Box connector is authenticated, but its available upload methods are text-only or limited to user-attached files up to 50 MB; it is not currently a direct binary upload path from the VPS.
- Google Drive connector discovery returned DISABLED_BY_ADMIN / NOT_AVAILABLE, so it cannot be used from this workspace.
- Microsoft OneDrive is included in the installed rclone v1.76.0 binary. HTTPS to login.microsoftonline.com and graph.microsoft.com succeeds from the VPS. A SharePoint connector is available to connect but is not yet connected. This is the strongest alternate route identified so far, subject to confirming the user's Microsoft 365/SharePoint quota and authorization. No Microsoft remote was created and no OAuth flow was started.
- SentinelX account has only this one enrolled host; no second enrolled machine is available as a direct transfer destination.

## Duplicate-data investigation

- Nine monthly Gate.io raw .csv.gz files appear in both the base and retry research datasets; SHA-256 confirms exact byte equality, totaling 1,189,296,638 bytes.
- Four SDE flow raw .csv.gz files appear in both the raw and deduped temporary datasets; SHA-256 confirms exact byte equality, totaling 172,429,420 bytes.
- These files have different filesystem mtimes, so hard-linking would collapse distinct provenance metadata. The filesystem is ext4 and does not support reflink. No hard-link, symlink, overwrite, or deletion was performed.
- Thirteen temporary research/review workspaces contain copies of the same archive input files. Their content hashes match, but mtimes differ; most workspaces also have dirty Git state. They were retained. One clean temporary checkout is only about 78 MB and is not enough to materially change the disk target.
- Fifteen of 75 registered Git worktrees are clean, but most are active project branches with preserved refs; one status check timed out. No additional worktree was removed in this pass.

## Safety and next step

- No local backup, research data, journal, release, worktree, remote config, network route, firewall, service, timer, or trading state was modified.
- Root disk remains approximately 65.5 GB used, still about 25.5 GB above the target.
- Preferred next route: connect the available SharePoint connector or authorize an rclone OneDrive/SharePoint business remote using Microsoft's device-login flow, then verify actual quota and perform a small encrypted test upload/readback. Only after capacity is sufficient and a replacement-host restore is proven may local backup bytes be reclaimed.
- Keep the Restic repository and encrypted recovery archive protected. Do not treat same-VPS copies, a partial cloud upload, or an unverified remote as an offsite backup.