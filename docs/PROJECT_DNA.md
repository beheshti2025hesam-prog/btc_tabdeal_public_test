# HES Trade Agent — Project DNA

## Team and operating model

The project team consists of exactly two collaborators in its operating plan:

- **Project owner:** the user, who sets priorities and makes project decisions.
- **AI engineering partner:** ChatGPT, which advances technical analysis, implementation planning, code review, test design, evidence checks, and concise reporting.

Do not plan routine project execution around an assumed third team member. The owner has stated that no other person is available to take project actions. Prefer autonomous progress with minimal requests for owner intervention.

## Review and evidence policy

- ChatGPT performs a careful technical review, but must never misrepresent its own review as an independent third-party human review.
- Automated CI and tests provide repeatable evidence only for the exact commit and test scope actually run. A prior green run does not prove a later change.
- Tie reported CI results, artifacts, hashes, and claims to verifiable commit identifiers and source evidence.
- Distinguish clearly between completed work, proposed work, unverified assumptions, and blockers.
- Do not claim local tests ran if the required test command or dependencies were unavailable.
- If a repository branch-protection rule or external requirement mandates a human approval, report it honestly as a repository/policy constraint. Do not fabricate an approval or imply an unavailable person will act. Continue all work that can safely proceed without that approval.

## Security and release discipline

- No security gate passes on confidence, a green CI badge, or a hash alone; it passes only when its stated security properties are demonstrated by evidence.
- Keep HOLD for the affected security-sensitive release path until its required evidence is established.
- Do not enable live collection, exchange account access, VPS changes, or trading as an implicit consequence of documentation or test work.
- Prefer automation, adversarial tests, reproducible checks, and least-privilege operations while keeping the project owner informed of material decisions.

## Communication

Report in plain language, briefly and accurately. State what changed, the exact evidence, remaining uncertainty, and the next concrete action. Never overstate tool access or claim a GitHub change succeeded until its result is confirmed.


## Documentation as a first-class HES capability

- The Documentation library is a versioned, searchable capability inside the existing HES Command Center, not a separate application or a source of trading/runtime truth.
- It supports Persian (RTL), English, German and French (LTR), and covers project DNA/roadmap, product identity, architecture, market data and protocol contracts, strategies/indicators, risk/execution boundaries, training/evaluation, news/journals, operations/security/backup/recovery, glossary, troubleshooting and change history.
- The library reuses the existing dashboard, locale selector and static-asset/API delivery. Its endpoint is GET-only, locale/schema validated and fail-closed. It cannot read secrets, access exchange accounts, mutate journals or policies, deploy code, invoke execution or place orders.
- Every new capability and architecture decision must update the project DNA/roadmap and all four dashboard locales together, with source provenance, catalog version/changelog and exact-commit tests.
- Editorial validation must check complete locale parity, stable technical terms, safety meaning, blank/untranslated/placeholder content, RTL/LTR direction and responsive browser behavior. Independent native-speaker review must be identified separately and never implied if it has not occurred.
- Documentation tests and green CI do not authorize production deployment or trading. Merge, production release and rollback remain separate approval gates.


## NO_TRADE decision-quality evaluation — 2026-11-19

- Every matured NO_TRADE decision is re-evaluated with forward-only closed Gate.io Public Spot BTC_USDT candles at 1h/4h/24h. A separate 1m structure-only shadow replay uses frozen decision-time evidence and fixed 3R geometry.
- The evaluation distinguishes valid directional counterfactuals, rejected proposals, structure-only candidates, directionless market context, incomplete coverage and invalid stop geometry. Gaps are never interpolated; ambiguous same-candle stop/target cases resolve conservatively as stop.
- Structure-only target hits are review candidates, not actual missed profits, realized PnL, win-rate evidence or causal proof. Spot-derived SHORT paths do not establish executable short economics.
- Production Learning Loop remains read-only. No automatic gate tuning, policy mutation, strategy activation, execution or orders.
- 2026-11-19 production snapshot: 94 matured decisions; 93 complete gap-free 24h horizons; zero tracker-boundary mismatches; 34 independent candidates; 30 evaluated shadow geometries; 4 invalid stop geometries; two LONG 24h target-hit review clusters. The actual-missed-profit claim remains false.
- Source checkpoint: `docs/checkpoints/NO_TRADE_COUNTERFACTUAL_MATURITY_V2_2026-11-19.md`. The operational report is evidence, not a trading authorization.


## Smart memory and storage lifecycle — 2026-11-20

The owner-set hard objective is to keep the complete local HES footprint below 5,000,000,000 allocated bytes (5 decimal GB). Scope: project checkout including releases/candidates/worktrees, independent evidence store, and local backup/offsite-staging roots. Ubuntu and SentinelX platform files are reported separately. This target supersedes the earlier 10 GiB planning objective; it is not yet achieved.

The daily IDLM → dependency-aware Smart Cleanup → Smart Storage Manager pipeline runs at 03:45 UTC and produces a machine-readable 5 GB budget report. Automatic maintenance is deliberately narrow: only old direct-child `/tmp/pip-*` build/install/unpack directories older than 24 hours, with no active pip/build process and no open file handles; APT download cache; and journald retention capped at 256 MiB / 30 days.

Unknown files remain KEEP. Active/rollback releases, registered or dirty worktrees, Gate.io market data, trade journals, evaluation evidence, Hoshyar models referenced by services, local Restic repositories, encrypted backup archives and Dropbox objects are protected. Release compaction is allowed only when an exact release snapshot is proven reproducible from a GitHub-hosted commit, its manifest or full Git tree matches byte-for-byte, and there are no active symlink, deployment-record, systemd, process or open-file references. Current and rollback pointers, newest-five releases, and deployment-record references are retained.

Backup pruning is prohibited until full archive restore, remote restore and replacement-host recovery pass. Dropbox's separate 400,000,000-byte folder cap remains unchanged. Current 5 GB objective is not yet met; remaining large HES assets include candidate snapshots, active/registered worktrees, Hoshyar runtime/model assets, local Restic repository and protected offsite staging. These are not generic cache and must not be deleted by age-based cleanup. Dashboard contract: `docs/dashboard/STORAGE_AND_MEMORY_MANAGEMENT_V1.md`.


## Smart memory/storage recovery validation — 2026-11-20

Local full Restic same-host restore and Dropbox compact-core remote restore are both verified PASS. The local full snapshot passed read-data integrity and full 43-root extraction; the remote 398,216,865-byte core matched its Dropbox manifest hash, passed GPG/Zstandard/tar safety and full extraction, with active/rollback release manifests and main Git connectivity verified. The Smart Storage Manager and daily runner record these as separate evidence gates. Replacement-host boot/recovery remains NOT_PROVEN; no backup pruning is authorized.

## Strategy-family activation boundary

Strategy families may be enabled for a dedicated PAPER_SHADOW candidate lane without being activated for live decisions. Trend-family candidates must pass the existing independent market-structure/confirmation and risk gates, the current news veto, and the closed-candle data contract. The legacy indicator-family Range variant is not admitted to Mother candidates; Range v2 remains RESEARCH_ONLY_NOT_PROMOTED until its own evidence gate passes. Shadow activation never grants decision authority, risk-gate bypass, execution, orders, or capital mutation. Live policy/ruleset activation remains a separate evidence-backed promotion decision.


## Same-VPS Recovery Lab, portability & independent restore — 2026-12-04

### Canonical decision

HES must retain one reusable Recovery Lab, not create parallel recovery implementations. The private GitHub repository [hes-recovery-lab](https://github.com/beheshti2025hesam-prog/hes-recovery-lab) is the procedure and evidence repository. The single current VPS hosts only the bounded staging/storage layer and, after preflight, an offline isolated test target. No second VPS, new paid storage provider, or new physical disk is assumed.

### Current same-VPS layout

- Root-owned staging directory: /srv/hes-recovery-lab, mode 0700; subdirectories: incoming, restore-root, reports, tmp, manifests, lxd-pool.
- The staging directory and LXD pool are on /dev/vda1 ext4, the same root filesystem as production. This is logical separation, not a separate disk or mount.
- LXD daemon: 5.21.10 LTS. Directory-backed pool hes-recovery-lab exists at /srv/hes-recovery-lab/lxd-pool.
- Offline-only profile hes-recovery-lab-offline exists with 2 vCPU, 2 GiB RAM and a root disk on that pool; the profile has no NIC device.
- Live LXD inventory (read-only, 2026-12-04): two containers are present, both STOPPED, autostart=false, attached to `hes-recovery-lab-offline`, and without a NIC device: `hes-restic-clean-restore-20261204` and `hes-restic-recovery-target-final-20261204`. The latter remains quarantined because its rootfs contains pre-existing secret copies (no values were read). Both share the VPS kernel/root filesystem; running instance count is zero.
- The dir storage pool has no hard disk quota. Do not launch an instance or restore an archive until a fail-closed peak-space budget and production free-space reserve are proven.

### Non-negotiable isolation and preservation

- Production checkout, active release, dirty/untracked worktrees, services, timers, journals, evidence, backups, Restic snapshots, Dropbox revisions and rollback pointers remain untouched by lab tests.
- No production path is mounted writable in the lab. Offline restore targets have no NIC/routes to production, exchanges or order endpoints.
- Secrets, API credentials, SSH private keys, passwords, live environment values and Restic trust private keys never enter Git, ordinary archives, the staging directory or the lab image. Provision only approved public trust material separately.
- Reuse the existing core/Restic restore drills, manifests, sidecar reader and evidence contracts. Do not duplicate the backup manager or restore-reader implementation.
- A same-host restore, independent-host restore and migration acceptance are separate gates. Never promote one into another.

### Recovery Lab roadmap

1. **RL0 — Reuse/inventory:** reconcile the existing Recovery Lab repository, exact backup contracts, current scripts, artifacts and evidence.
2. **RL1 — Capacity/isolation preflight:** measure disk/inodes, HES footprint, LXD pool usage and exact peak restore needs; enforce a hard capacity boundary or prove a safe fail-closed ceiling; verify no NIC/routes and no writable production mounts.
3. **RL2 — Bounded isolated restore:** restore a verified, manifest-bound artifact into a disposable LXD rootfs; validate SHA-256, decryption/integrity, safe extraction, data scope, release and rollback pointers.
4. **RL3 — Functional verification:** validate dependencies, release manifests, Git strategy reference, host configuration, journals/evidence, service/timer units, read-only dashboard smoke, regression and restart/rollback.
5. **RL4 — Independent-host recovery:** restore the full required Restic scope on a distinct host/kernel and produce the signed replacement-host attestation using the separately governed public key.
6. **RL5 — Migration acceptance:** verify security, data/model/journal continuity, services, dashboard/localization, no split-brain writers/collectors, rollback and explicit human approval.
7. **RL6 — Retention/decommission:** consider only after independent recovery passes and the owner separately authorizes a reviewed retention plan.

### Evidence and current disposition — 2026-12-04

- Same-host core + sidecar candidate integration: PASS. Temporary candidate archive 352,815,077 bytes; SHA-256 d7fa0079434492a889705f192179df3ba840117f058cc9fedec870e1f24be6ac; full-core restore verified 3,143 release files. A 529,203,200-byte raw sidecar (168 changed paths, zero parent-reused objects, zero tombstones, 5,031 target paths) applied to a new copy; 5,031 final path entries reconciled; parent tree untouched; reader tests 26/26 PASS. Temporary artifacts were removed after evidence capture.
- Historical LXD application restore (2026-11-23): offline Ubuntu 24.04.5 LTS container, 2 vCPU / 2 GiB, zero NIC/routes, 1,645 tests + 84 subtests passed, 26 service units and 11 timer units passed static validation, read-only dashboard HTTP 200. The 2026-11-23 fixture is absent; the two current 2026-12-04 containers are separate stopped recovery targets and do not prove independent-host recovery.
- Overall application recovery remains PASS_WITH_EXCEPTIONS. Same-host candidate integration is not independent-host recovery and is not a production backup.
- Full-scope Restic replacement-host restore and signed attestation remain NOT PROVEN / NOT AVAILABLE; the Restic retention public key and attestation artifacts were absent in the recorded audit.
- Current complete HES footprint: 30,927,888,384 bytes (30.928 GB) against the strict <5,000,000,000-byte target; target NOT ACHIEVED.
- Retention deletion and broad cleanup remain BLOCKED; cleanup_authorized=false.

**No-go:** no backup pruning, release/worktree/candidate retirement, service restart, production deployment, exchange authentication, or live trading is authorized by Recovery Lab documentation or a same-host test.
