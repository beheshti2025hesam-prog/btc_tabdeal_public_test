# HES Trade Agent — DNA / Roadmap: Canonical Repository Identity

**Recorded:** 2026-10-25 (UTC)
**Status:** Identity finding is final for the currently accessible surfaces; production frontend repository remains unresolved.

## Verified repository identity

- **Repository:** `beheshti2025hesam-prog/btc_tabdeal_public_test`
- **URL:** https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test
- **Local VPS checkout:** `/opt/hes-trade-agent`
- **Branch / observed HEAD:** `feat/gateio-global-market-data-v1` / `b2466bc118217dcc6446498effe38181589ed2db` (volatile; re-check before code changes)
- **Purpose proven by its README:** first Tabdeal BTC/USDT futures public market-data collector for the HES Trade Agent Data Foundation phase; README explicitly says it does not access private balances, place orders, or trade.
- **Conclusion:** this is a real HES-related repository, but the evidence does **not** establish it as the production frontend/UI repository.

## Frontend repository resolution — canonical outcome

- **Production frontend repository:** `NOT FOUND / NOT VERIFIED`.
- **Frontend entrypoint/path:** `NOT FOUND / NOT VERIFIED`.
- **Evidence searched on 2026-10-25:** all repositories visible to the connected GitHub account (one repo returned); installed-repository searches for HES; searches for HES Trade Agent/frontend; and local directories `/opt`, `/srv`, `/var/www`, `/home` for Git repositories and common web entry markers (`package.json`, `index.html`, Vite/Next config). Local Git repos found were `/opt/hes-trade-agent`, `/opt/sentinelx-cloud-core`, and `/srv/hes-evidence/isolated-pr320-final-acceptance`; no production web-app entrypoint was found.
- The GitHub repo README was fetched and confirms the collector/data-foundation scope.
- Public global search results for similarly named trading apps are unrelated and are not evidence of project ownership; do not adopt them.

## Anti-rediscovery rule

1. Treat this document as the canonical record of the completed search. Do not restart generic searches for the same known repo.
2. Re-open this search only when new authoritative evidence arrives: a new GitHub installation/repository permission, a user-provided URL, an app deployment manifest/domain mapping, or a frontend checkout path.
3. Do not create a parallel frontend or claim the collector is the frontend as a workaround.
4. When authoritative evidence arrives, verify repository owner/name, default branch, exact frontend entrypoint, build command, runtime/deployment target, and commit SHA; then update this record and the master checkpoint in the same change.
5. Until then, keep frontend integration/release gate explicitly BLOCKED; do not delay unrelated backend/data/security work, and do not enable live trading.

## Roadmap consequence

- **Closed:** repository discovery attempt across currently connected GitHub and the sole VPS; canonical known repo identity documented.
- **Blocked on external evidence:** production frontend repository and entrypoint identification.
- **Next actionable step:** continue existing global market-data → analysis/runtime integration and deployment/security gates. Ask for access/URL only if no new connected evidence becomes available; do not fabricate a repo.
- **Delivery target:** 2026-11-19.

## Product ambition and non-negotiable evidence standard — 2026-10-27

The user's enduring product vision is that **HES Trade Agent should aim to become materially smarter, more efficient, more profitable, and more user-friendly than the strongest comparable systems used by major global financial institutions**. This is an aspirational north star, not a claim of current superiority or guaranteed returns. It must guide prioritization and remain explicit in future project checkpoints.

Translate the ambition into evidence-backed acceptance gates:

1. **Intelligence:** multi-agent reasoning with independent specialist evidence, calibrated uncertainty, regime awareness, and gate-by-gate attribution; never treat unconfirmed market movement as proof that a trade should have been taken.
2. **Efficiency:** one canonical market-data path, deterministic/reproducible runs, bounded compute/API cost, deduplicated events, reliable recovery, and no parallel duplicate product implementations.
3. **Profitability discipline:** net-of-fees/slippage/funding evaluation on untouched out-of-sample data, baseline comparisons, drawdown/tail-risk controls, sample-size and confidence reporting, and no profit/win-rate promises without verified evidence.
4. **Risk and governance:** fail-closed risk veto, NO_TRADE as a valid outcome, immutable run lineage (data/config/code hashes), paper-first promotion gates, and no live execution or automatic policy mutation before explicit approvals and all evidence gates pass.
5. **User experience:** discoverable status, clear explanations of why a decision was made/rejected, actionable blockers, responsive accessible UI, and honest freshness/uncertainty indicators. Do not fabricate or build a parallel frontend while the production frontend repo remains unverified.
6. **Transferability:** universal core independent of exchange, venue, asset class, country, symbol, timeframe, or strategy; venue-specific behavior stays behind adapters/profiles.
7. **Continuous learning:** learn from both accepted and rejected decisions with forward outcomes, counterfactuals labelled as such, source hashes, complete horizon checks, and no leakage from future data into past decisions.

**Permanent project rule:** compare HES against relevant institutional-grade baselines with reproducible evidence. If superiority is not measured, say “not yet demonstrated”; never imply that aspiration itself proves performance. Keep this north star in the DNA and master checkpoints, not only in chat.


## 2026-11-03 Precision Entry Engine checkpoint

See `docs/checkpoints/MASTER_CHECKPOINT_PRECISION_ENTRY_2026-11-03.md`. The isolated candidate is `candidates/precision-entry-engine-20261103/`; production `current` remains unchanged and live execution remains OFF.


## Intelligent Data Lifecycle Manager (IDLM) — accepted DNA / roadmap decision — 2026-11-08

**Status:** Architecture accepted. Phase A read-only inventory and policy design are in progress. No automatic deletion, archive mutation, production cleanup, or new service activation is authorized until the corresponding acceptance gate passes.

### Purpose

HES must manage storage as a permanent, market-agnostic core capability. It must prevent uncontrolled disk growth, detect stale or regenerable data, forecast capacity pressure, and preserve all information required for market-data integrity, trade/NO_TRADE evaluation, learning, audit, reproducibility, security, rollback, and recovery.

### Core capabilities

1. **Data Inventory & Classification:** identify path/service owner, purpose, sensitivity, source, dependencies, reproducibility, size, age, retention class, and recovery value.
2. **Retention Policy Engine:** versioned policy with explicit KEEP / ARCHIVE / REVIEW / DELETE eligibility; unknown means KEEP.
3. **Storage Optimizer:** compression and proven deduplication only; preserve original hashes, schema, timestamps, and lineage.
4. **Cleanup Executor:** dry-run first, candidate manifest, reason codes, bounded batches, locks, quarantine/atomic operations, fail-closed behavior, and kill switch.
5. **Disk & Inode Guard:** monitor free bytes, inode availability, growth rate, per-service budgets, and forecast time-to-capacity; alert and apply backpressure before exhaustion.
6. **Audit & Recovery:** append-only action records, checksums, archive manifests, tested restore procedures, and rollback references.

### Permanent protected data classes

- Trade journals, outcomes, rejected-signal records, NO_TRADE decisions, and counterfactual evaluation evidence.
- Canonical market candles, raw market/trade payloads, source identity, connection/session epochs, receive and venue timestamps, schema fingerprints, registry revisions, and source hashes.
- Model/policy/config versions, code/run hashes, provenance, decision attribution, and reproducibility fixtures.
- Security/audit logs, recovery manifests, backup evidence, current and rollback release pointers, and any data with unknown ownership or dependencies.

**Sequence-semantics protection:** a field named `sequence` or `id` has no generic meaning. For Tabdeal FAPI/Margin `trade.sequence`, current reviewed public evidence does not establish unique identity, ordering, contiguity, or gap detection. Never deduplicate or delete events based on this opaque field. Preserve full raw payload and its source/session/timestamp/hash/registry lineage. Exact-payload replay handling is distinct from event-ID deduplication. Adapter-specific capabilities and evidence govern any such operation.

### Retention classes

- **KEEP:** canonical data, evidence, journals, provenance, security records, backups, rollback assets, unknown items.
- **ARCHIVE:** immutable cold data only after policy review, hash/manifest verification, and restore proof.
- **REVIEW:** stale temporary workspaces, duplicate same-day backups, caches, and old build artifacts; review is not deletion permission.
- **DELETE:** only explicitly allowlisted regenerable/disposable items after dependency scans, retention expiry, verified recovery where required, and an audited dry-run manifest.

### Non-negotiable safety invariants

- No deletion based only on age, filename, size, last access, or a repeated sequence-like value.
- No in-place mutation of canonical market data, journals, evidence, model state, or active runtime files.
- Dry-run is the rollout default; uncertainty means KEEP.
- Verify checksums and restore paths before source deletion.
- Never remove active release, rollback release, worktree, dirty/untracked project file, running-service data, or backup without proven dependencies and recovery coverage.
- Reuse existing operational health checks, journald/logrotate, backup, and recovery controls; do not create duplicate monitors or parallel implementations.
- No trading/execution authority is granted to IDLM.

### Roadmap gates

- **A — Read-only discovery:** inventory filesystem, active writers/readers, data classes, backup schedule, retention mechanisms, disk/inode use, and growth baseline.
- **B — Policy mapping:** assign owner, retention class, replay/audit value, dependency and restore requirements to each discovered data class.
- **C — Dry-run implementation:** candidate manifest, reason codes, disk/inode forecast, audit output, and deterministic tests. No production deletion.
- **D — Safety validation:** unknown files, symlinks/path traversal, concurrent writers, open descriptors, interrupted archives, checksum mismatch, disk-full/inode exhaustion, stale manifests, rollback, and restore tests.
- **E — Canary:** only allowlisted regenerable cache/temp data, low batch limits, monitoring, and immediate kill switch.
- **F — Production acceptance:** exact-SHA tests, independent review, verified backup/restore, measured disk reduction, zero protected-data loss, clean audit, and soak.

### Verified VPS baseline — 2026-11-08 (read-only)

- Sole VPS root filesystem: 50G; about 40G used; 7.4G available; 85% displayed use; inode use about 14%.
- `/var/backups/hes-trade-agent`: about 18G; encrypted-local backup tier about 15G; 11 encrypted full backups were found and all 11 sidecar SHA-256 checks passed.
- Existing daily backup timer runs around 02:30 UTC. Its script verifies the newly created encrypted archive before retention, then keeps every backup younger than 7 days, Sunday backups under 28 days, and first-of-month backups under 180 days. It does not cap multiple same-day backups; duplicate same-day snapshots are therefore review candidates, not deletion-authorized.
- No full restore drill has yet been completed for the encrypted-local tier. Keep every backup until recovery/offsite coverage is proven.
- `/tmp`: about 5.4G, containing many dated test/replay workspaces and a roughly 924M Playwright browser cache. These are review candidates only; age and cache naming do not independently authorize deletion.
- `/opt`: about 6.4G; `/home`: about 2.5G; `/var`: about 20G, largely explained by backups.
- Existing HES runtime health checks already monitor disk pressure (15% free warning / 10% critical in runtime check, and 85% used critical in host check). Current recorded issue is `disk-free:14.8%`. Extend this monitor with inode/growth/forecast signals rather than creating a duplicate service.
- Generic logrotate timer is enabled. No HES-specific logrotate rule was found in the inspected configuration. systemd tmpfiles currently gives `/tmp` a 30-day cleanup age; do not rely on that as HES retention policy.
- The current checkout remains dirty with many untracked files. Preserve all local changes, worktrees, candidate/release trees, evidence, and active service data.

**Current disposition:** read-only monitoring and discovery only. No files have been deleted, moved, compressed, rotated, or pruned; no service was restarted; no production retention setting was changed. The next implementation step is a tested read-only IDLM audit/candidate-manifest tool and an isolated review of backup retention improvements.


### IDLM implementation hardening update — 2026-11-08

- The read-only IDLM scanner now reads the Git worktree registry and protects exact registered worktree paths. If the registry cannot be verified, temporary paths fail closed as KEEP_UNKNOWN. This prevents a registered worktree from being misclassified as a stale temporary directory.
- Actual VPS scan v5 inventoried 702 entries with zero scan errors; 11 existing scanned paths were recognized as registered worktrees and protected. The report remains read-only with automatic_action=NONE.
- Draft PR #485 passed 32/32 GitHub Actions workflow runs; the HES Full Regression Gate reported 1,195 passed and 82 subtests passed, with live execution OFF. The PR remains unmerged and undeployed.
- A synthetic test exposed a backup-retention edge case: future-dated archive filenames were treated as expired because age was negative. The live backup script now fails closed for age<0, logs RETENTION_KEEP_FUTURE_DATED, and preserves the archive and sidecar. Original script is backed up at /root/hes-encrypted-local-backup.pre-idlm-20261108; original and patched SHA-256 values are recorded in the Notion Master Checkpoint. bash -n and the synthetic retention regression passed.
- No backup run was triggered, no service was restarted, no backup or evidence was deleted, and the existing retention policy was not otherwise changed.


### Backup recovery and offsite status — 2026-11-08

- Selective encrypted-backup restore drill passed: archive SHA-256 verified, decryption and 42,753-member tar listing succeeded, and three selected critical files (systemd unit, operational health wrapper, immutable release healthcheck) were extracted to an isolated scratch directory and matched live SHA-256 byte-for-byte (11,457 bytes total). This is not a full-system restore. Manifest: /root/hes-restore-drill-20261108/restore-drill-manifest.json.
- Dropbox folder /HES Trade Agent Backups exists but is empty; VPS dropbox-staging is also empty. Offsite backup coverage is not verified. Do not transfer ciphertext to Dropbox without explicit user authorization; never transfer the passphrase/key file.
- Full restore and offsite recovery remain acceptance gates; no backup pruning or production cleanup is authorized by this selective restore.


### Capacity monitoring extension — 2026-11-08

- The IDLM PR extends the existing HES runtime/operational health monitor; no duplicate service is added. Runtime checks now include inode availability (10% free WARN, 5% free CRITICAL).
- The existing five-minute operational monitor records one compact disk-capacity sample per hour in /var/lib/hes-operational-health/capacity-trend-v1.json using an atomic mode-0600 update. It uses EWMA growth, requires six samples before forecasting, resets after a filesystem-size change or a sample gap over 48 hours, warns below 72 hours to full, and becomes critical below 24 hours. Corrupt state/backward clock is WARN and preserved.
- The existing service already has StateDirectory=hes-operational-health and ReadWritePaths=/var/lib/hes-operational-health; no new service or permission expansion is needed. This change is in the isolated PR only and is not deployed.
- Isolated VPS validation of the latest PR head: 20 tests passed and four Python modules compiled. Tests ran in a temporary directory that was removed; no production state or service was touched.
- Current VPS snapshot: root filesystem 84% used, 7.5G available, inode use 13%; the existing last-issues state is empty.


### Offsite staging correction — 2026-11-08

- VPS /var/backups/hes-trade-agent/dropbox-staging contains a 69,266,627-byte GPG encrypted archive (hes-agent-offsite-20261107T165625Z.tar.gz.gpg) and a 112-byte SHA-256 sidecar. The sidecar passes.
- The remote Dropbox folder HES Trade Agent Backups is still empty. No offsite uploader service/timer/cron, rclone installation/configuration, or offsite key file was found in inspected paths. The local staging file is not an offsite copy.
- GPG packet metadata identifies symmetric AES-256/SHA-512 encryption; decryption with the current full-backup key file fails with Bad session key. Key provenance remains unknown; do not guess keys or delete this protected artifact.
- IDLM scanner v6 explicitly inventories this staging path and classifies its directory/archive/sidecar as KEEP_BACKUP_STAGING. The refreshed scan reports 706 entries, zero scan errors, and automatic_action=NONE.


### Dry-run backup retention planner — 2026-11-08

- IDLM scanner now mirrors the current local backup retention policy without executing it: daily under 7 UTC date-days; Sunday weekly anchor under 28 days; first-of-month monthly anchor under 180 days.
- Future-dated and unparseable backup filenames fail closed as KEEP. Expired items are REVIEW_RETENTION_EXPIRED with retention_action=NONE. The report records sidecar presence but does not claim checksum verification; full restore/offsite status remains NOT_CHECKED_BY_SCANNER and deletion_authorized=false.
- Scanner v7: 704 entries, zero scan errors, 11 encrypted full archives across 7 UTC dates, four same-day additional snapshots, all 11 inside the daily window, zero expired candidates, one unparsed local staging archive. All 11 full-archive sidecars are present.
- Same-day additional snapshots remain review-only, not proven byte-identical, and are not deleted.
- Latest isolated VPS validation: 22 tests passed; four Python modules compiled; no production service/state was touched.


### Evidence-store coverage — 2026-11-08

- Root inventory identified /srv/hes-evidence as an immutable project evidence store: approximately 411,423,488 allocated bytes across 3,744 files. It was not an explicit IDLM scanner root in v7.
- Scanner v8 explicitly inventories /srv/hes-evidence and classifies its descendants KEEP_EVIDENCE, regardless of age.
- Scanner v8: 806 entries, zero scan errors; 102 top-level evidence entries protected; 11 registered worktrees KEEP; 3 backup-staging entries KEEP; 4 same-day backup extras REVIEW; 22 caches REVIEW; 172 stale temp REVIEW; 297 other temp REVIEW; 156 unknown KEEP. Disk 15.23% free; inodes 87.05% free.
- Dry-run retention: 11 encrypted full backups in the daily window, one unparsed local staging archive, zero expired candidates, deletion_authorized=false.
- Latest isolated VPS validation: 23 tests passed and four Python modules compiled; no production state/service touched.


### IDLM PR validation milestone — 2026-11-08

- PR #485 (feat/hes-intelligent-data-lifecycle-audit-v1) is ready for review, open, mergeable, and unmerged/undeployed.
- Latest head fc46bb521cd5c896f9e5f7a24038906a672e26f4 passed 32/32 GitHub Actions workflows. HES Full Regression Gate: 1,209 passed and 82 subtests passed; LIVE_EXECUTION=OFF.
- Latest isolated VPS validation: 23 tests passed; four Python modules compiled.
- Production cleanup remains disabled. Full-system restore and independent offsite backup remain open gates; the Dropbox remote folder is empty and the local staging archive key provenance is unknown.


## Multi-regime strategy coverage — Range & Correction Intelligence (2026-11-19)

**Architecture decision:** add a dedicated Range Strategy family as a modular specialist under the existing Mother Orchestrator and strategy-family router. Do not create a parallel trading stack, market-data pipeline, precision-entry engine, journal, or risk engine.

### Strategy-family map
- **Trend:** preserve the existing trend/breakout contract and behavior unchanged.
- **Range:** research-first mean-reversion family for well-formed persistent ranges; evaluate LONG near validated lower boundaries and SHORT near validated upper boundaries only with reversal/structure confirmation and viable net-of-cost geometry.
- **Correction / Pullback:** separate research family for counter-trend corrections and trend resumption; do not conflate corrections with stable ranges.
- **Breakout / Transition:** detect range invalidation and confirmed volatility expansion; stop Range candidate generation when the range ceases to be valid.
- **Unknown / mixed / low-quality:** no family; fail closed to NO_TRADE.

### Shared evidence and controls
- Reuse canonical Gate.io readers, closed 15m setup authority, 1m precision-entry refinement, Market Regime Engine, strategy-family router/context, Confirmation/Consensus, Risk Gate, journal, Blackbox and Learning Loop.
- Regime/family routing is not a signal approval. Confirmation and Risk Gate remain independent and fail-closed.
- Candidate evidence may include dynamic support/resistance, range width/persistence, ADX/CHOP/efficiency ratio, RSI/MFI, Bollinger position/width, VWAP, volume, liquidity sweeps, BOS/CHOCH, Order Blocks and FVG. No individual indicator is a sufficient trigger.
- Require data freshness/quality, valid boundaries, reversal confirmation, sufficient remaining range, conservative stop/target geometry and positive expected value after verified fees, spread, slippage and applicable funding.
- Record family ID/version, regime evidence, candidate/rejection reason, gate attribution, code/config/data lineage and matured outcomes.

### Roadmap and acceptance
1. Inventory and reuse existing regime, family-router, context, journal and dashboard contracts; verify exact active release and source.
2. Freeze a versioned Range contract for eligibility, boundary/persistence, LONG/SHORT symmetry, reversal confirmation, invalidation, geometry, costs and NO_TRADE.
3. Add deterministic unit/contract and replay tests; prove Trend behavior unchanged.
4. Evaluate preregistered research/paper-shadow hypotheses on timestamp-aligned closed Gate.io candles; no look-ahead or same-sample retuning.
5. Require at least 100 resolved eligible observations, strict project paper-quality target (>90% win rate), positive net expectancy after verified costs, acceptable drawdown/tail risk, chronological walk-forward and independent OOS evidence. These are acceptance gates, not guarantees or trade-frequency quotas.
6. Wire only after contract/evidence gates pass. Production activation/execution still requires explicit human approval and all existing release/risk/execution gates.

### Evidence status at decision time
Existing Range research is **RESEARCH_ONLY_NOT_ACTIVE / EDGE_NOT_PROVEN**. Earlier prototypes did not establish positive net edge and costs materially affected outcomes. The existing router classifies RANGE to range_mean_reversion for research only; candidate generation remains unauthorized. This DNA entry formalizes architecture and does not claim a newly implemented, accepted, deployed or active engine. Keep RANGE/uncertain → NO_TRADE until fresh exact-release evidence passes. No threshold loosening to manufacture frequency; daily signal limit is a cap, not a quota. Do not destabilize the fixed delivery work; implementation must use a separately verified isolated worktree and preserve all dirty/untracked state.

## Dashboard documentation cross-link

See `docs/dashboard/STRATEGY_REGIME_AND_RANGE_FAMILY_V1.md` for the operator-facing strategy-regime and Range-family display contract.


## Range Strategy Engine v2 — implementation and evidence update (2026-11-19)

- Implemented a standalone research-only Range mean-reversion engine in isolated branch `feat/range-strategy-research-v1-20261119`, based exactly on active release `09f660d625df3f8964ba8ddd20c9a9cf8a400f19`.
- Engine v2 uses prior-only dynamic 64-bar boundaries, two-sided touch/persistence, CHOP/ER/ADX regime filters, 1h/4h EMA50 pressure, closed-candle sweep/reclaim, RSI/MFI reversal, and cost-adjusted midpoint geometry. It binds research candidates to the shared strategy-family context envelope.
- Range family/router/context versions are now `hes-range-mean-reversion-v2.0.0-research`, router v1.1.0 and context v1.1.0. Trend profile and its 3R/gate contract remain unchanged.
- 90-day historical replay: 8,639 closed 15m candles, zero source gaps, 646 boundary sweep/reclaim prefilter bars, **zero eligible Range candidates** across assumed 5/10/15/30 bp round-trip cost scenarios.
- Recent VPS shadow replay: 1,733 15m, 1,119 1h, 654 4h and 19,985 1m closed Gate.io candles; all four feeds passed uniqueness/contiguity checks. Actual 1h/4h files were used. **Zero eligible Range candidates**.
- Therefore no win rate, expectancy or edge has been measured. This is insufficient candidate frequency under the frozen hypothesis, not a 0% win rate and not proof that all Range strategies fail. Do not loosen thresholds on these same samples.
- Full repository regression after integration: 1,610 passed, 84 subtests passed. All candidate authority, confirmation, risk, execution and order flags remain false.
- The engine is not deployed, not connected to live Strategy V2 approval, not activated in the dashboard, and cannot place orders. Continue RANGE/unknown → NO_TRADE unless a separately preregistered future hypothesis earns acceptance.

## Permanent Smart HDD / local footprint contract — 2026-11-23

- Hard ceiling: the complete local HES footprint must be strictly below **5,000,000,000 allocated bytes (decimal 5 GB)**. The ceiling covers the project checkout (including releases, candidates and registered worktrees), independent evidence, local backups/offsite staging, HES-owned temporary/restore artifacts, and HES runtime state/logs.
- Reuse the existing chain only: **IDLM → dependency-aware Smart Cleanup Manager → Smart Storage Manager**. No parallel storage scanner or cleanup manager.
- Physical accounting is global and inode-aware: count each (st_dev, st_ino) once across the exact IDLM scan; report logical path bytes, unique physical allocated bytes, and shared-inode path bytes separately. allocated_bytes remains the backward-compatible logical path sum; unique_allocated_bytes is the physical budget value.
- Include HES-owned /tmp and /var/tmp artifacts plus /var/lib/hes-*, /var/log/hes-*, and /var/cache/hes-*. Platform-private temporary paths are excluded. Unknown temporary ownership is counted conservatively and blocks acceptance.
- Acceptance requires a fresh, complete, error-free scan, zero unclassified temporary paths, a healthy daily guard, and total unique physical HES allocation below 5 decimal GB. A scan, proposed saving, or same-host restore alone is not acceptance evidence.
- Unknown, permission-denied, open, active, referenced, dirty, unpushed, or unverified data remains KEEP. Never delete raw market data, trade/decision journals, rejection evidence, model artifacts, secrets, Git history, user changes, or the last known-good active/rollback release.
- No automatic deletion of releases, candidates, worktrees, datasets, models, evidence, or backups. Automatic maintenance remains limited to proven regenerable caches and bounded APT/journald retention.
- Backup retention reduction remains blocked until remote recovery, replacement-host recovery, and external encryption-key escrow are proven.

### Smart HDD roadmap gates
1. **Accounting correctness:** global inode-aware physical inventory, HES temp/runtime scope, unknown-scope fail-closed status, and exact-snapshot provenance.
2. **Safe compaction:** path-by-path release/worktree manifest; preserve branch refs and dirty/untracked changes; remove only verified duplicate/reproducible working copies.
3. **Recovery proof:** complete remote restore and clean replacement-host recovery, including key escrow, before backup-generation reduction.
4. **Backup redesign:** incremental, deduplicated, encrypted, quota-preflighted archives with legacy restore compatibility.
5. **Acceptance:** fresh complete-scope unique physical allocation below 5 GB, daily maintenance guard healthy, no protected-data loss.

Current state: the 5 GB objective is **NOT MET**. The Smart Storage accounting correction is being validated in this draft branch; do not claim compliance until the acceptance gate passes.

### Dependency-scan correctness correction — 2026-11-23

The primary checkout root recorded in Git worktree metadata is not a child worktree. Smart Cleanup must exclude worktree_registry.repo_root when evaluating registered-worktree references. Only a real child worktree and its containing/contained paths block cleanup review. This prevents the primary checkout root from falsely marking every project directory as referenced while still protecting .worktrees and any parent that contains a real child worktree.

### Temporary-workspace preservation rule — 2026-11-23

- Any temporary directory containing its own .git metadata is KEEP_UNREGISTERED_GIT_WORKSPACE until dirty/untracked/ignored state, upstream status, exact commit and remote provenance are verified.
- Temporary archives and paths that identify backup, restore, recovery, archive, evidence, journal, model, dataset, candidate, release, rollback, snapshot, fulltest, soak, smoke, hash-check, security, review, audit, training, lineage, lab, differential, preview, Restic or strace artifacts are KEEP_TEMP_EVIDENCE.
- Only generic, unmarked temporary paths may enter REVIEW_STALE_TEMP/REVIEW_TEMP. These labels never authorize deletion.
- This rule prevents a stale-age heuristic from treating dirty Git clones, recovery archives, model/data snapshots, test evidence or audit artifacts as disposable.

## Mother strategy-family paper lane — 2026-11-22

The Mother Signal specialist now consumes a dedicated paper-shadow family lane built from the existing canonical Gate.io BTC_USDT closed-candle snapshot. Trend-family candidates (`trend_confirmation`, `momentum_breakout`) are passed through the independent structure/opportunity Confirmation and Risk gates; 1m remains precision-only. The dashboard exposes candidate family/variant, direction, regime, 3R geometry, confirmation, risk, News Radar veto and live activation state.

`PAPER_SHADOW_ACTIVE` authorizes only shadow-candidate generation. It does not grant live decision authority, policy/ruleset activation, risk bypass, order routing, execution or capital mutation. The legacy indicator-family Range variant is excluded from Mother candidates; Range v2 remains `RESEARCH_ONLY_NOT_PROMOTED` until its own engine/evidence gates authorize promotion. A Range route label is not candidate-generation approval.

The 2026-11-22 live observation found a bearish trend-family SHORT candidate, but the active high-impact news veto correctly blocked confirmation and risk. Final decision remains `NO_TRADE`; paper-execution policy/ruleset gates remain separate and blocked. This is expected fail-closed behavior, not a missing strategy family.

### Dashboard deployment evidence — 2026-11-22

- Deployed immutable dashboard release: `7e06c9c73eb26a7ade12d7c14e90466bdca5c6da`.
- Release manifest SHA-256: `9b489cced6d8f0ceeb17ea79243182945474e01840c280cf1099d13e19046dae`; manifest status PASS, 791 tracked files checked.
- `/opt/hes-trade-agent/dashboard-current` points to the new release. `/opt/hes-trade-agent/current` remains on `4c9a0f30c9aac67c6d711fe3699f55820a9b1322`; market-data and evaluator services were not changed.
- `hes-readonly-dashboard.service` restarted and is active. `/api/mother`, dashboard panel, JavaScript, and official HES emblem/footer logo asset smoke checks passed.
- Live API remains `BLOCKED_RISK_VETO / NO_TRADE`: News Radar is READY but has partial coverage and `HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION`; current family lane has zero qualifying Trend candidates. Range is explicitly `RESEARCH_ONLY_NOT_PROMOTED`. Audit witness verified; execution, orders and capital mutation remain false.
- Deployment-branch regression: 1,626 passed, 84 subtests passed. This is not a live-policy activation or trading authorization.



## Historical hypothesis replay is mandatory — accepted owner decision — 2026-12-21

SDE and Blackbox must actively test and simulate every newly discovered hypothesis on the suitable authorized historical market datasets already held by HES, as early as practical. Discovery, registry insertion, or Blackbox memory ingestion alone is not progress toward validation. A hypothesis not yet replayed is DISCOVERED_UNTESTED.

The canonical process is: discover → freeze/preregister → deterministic historical replay → full NO_TRADE/rejection funnel → cost-stressed and uncertainty-aware analysis → reject/inconclusive/advance → independent chronological validation → existing tournament and approval gates. Use cheap screening for all discoveries, then spend bootstrap/statistical compute on survivors. Preserve every attempt and rejection so the system learns where opportunity generation is too strict or where hypotheses are weak.

Known SDE Wave 02 baseline: Gate.io Public Spot BTC_USDT 4h, 8,766 closed rows covering 2021–2024; 2021–2023 development and 2024 exploratory. No Wave 02 hypothesis was accepted; sample sizes were insufficient and fee/slippage costs remain unverified. 2025 remains sealed, unread and unauthorized. Do not access it without a separate explicit authorization and revised preregistration. Other historical archives/timeframes must be integrity-inventoried before use.

Historical simulation is research evidence, not Paper/live performance. Keep SDE research, Blackbox FAMILY_RESEARCH, historical replay outcomes, verified Paper outcomes and independent OOS evidence in distinct evidence classes. No outcome leakage, future data, holdout reuse, cost assumption masquerading as verified economics, Risk/Mother bypass, training eligibility, activation, deployment or orders. Full protocol: `docs/research/HISTORICAL_HYPOTHESIS_REPLAY_SIMULATION_PROTOCOL_V1_2026-12-21.md`.

**Roadmap P0:** implement a shared research-only SDE/Blackbox historical replay queue and runner with manifest-backed dataset inventory, frozen hypotheses, chronological purged splits, full event ledger, idempotent outputs, cost sensitivity and evidence routing. This replaces passive waiting with fast historical screening without weakening acceptance gates.


## Replay Source-to-Contract Mapping + independent Validator checkpoint — 2026-12-22

The read-only Source-to-Contract Mapping and first independent Journal validator are now implemented on PR #739's isolated integration branch. Exact source branch inventory covers the shared replay runner, Blackbox Range adapter/engine/diagnostic sidecar, and SDE Wave02 adapter/evaluator/regime labeler. The mapping explicitly separates actual engine branches, adapter post-engine branches, diagnostic-only checks, and missing Journal events. Ten contract topics are tracked as resolved, partially resolved, or unresolved; no source gap is silently promoted into a passing gate.

The independent pure validator checks Journal envelope/schema, ordered gate-manifest coverage and versions, candidate/identity cardinality, decision-entry-terminal ordering, record-time monotonicity, and hash-chain integrity. Lifecycle clarification: pre-entry CENSORED is terminal but not entered; entered_count derives only from ENTRY_RECORDED. CLOSED_NO_ENTRY is now explicit. Synthetic validator suite: 9 passed. Exact-head full repository regression: 2,241 passed, 1 skipped, 113 subtests passed. Replay-contract, validator, Native OHLCV smoke, Dashboard single-path and full repository regression checks passed at head `c3034f54c26a2d29f87f2d89f140c137a806e076`.

Hard boundary: this is journal-contract/research instrumentation only. No strategy logic, thresholds, adapters, historical artifacts, cooldown policy, Mother, Confirmation, Risk Gate, or execution behavior changed. PR #739 remains Draft/Open/Unmerged. No merge, deployment, order activation, Paper/Live execution, or capital mutation. 2025 remains sealed/unread/unauthorized.

Next priority: close source-specific gate-manifest and legacy-event mapping with evidence; validate the proposed run-scoped occurrence-key contract; keep structural anchors/cross-adapter equivalence unresolved until typed causal anchors exist; then extend validator tests for manifest binding, terminal reconciliation and malformed identity. Do not add shadow adapter emission until these contracts receive independent review and separate approval.


## 2026-12-22 — RUN_STARTED manifest binding

The independent Replay Journal validator now binds `RUN_STARTED.payload.gate_manifest` to the supplied run manifest by canonical JSON equality and verifies the embedded run ID. Missing/mismatched declarations fail closed. Four new deterministic cases cover missing manifest, changed manifest, changed run ID, and the valid binding. This is structural journal validation only; it does not certify that adapter gates are correctly declared or executed.

Implementation commits: `7c476ec8053c79071c19c1af4c197b256b5fe960` (validator) and `66654035df9f3db1561f1cf6cf02543bb3f3cf1b` (tests). Await exact-head CI before marking the slice green. Keep PR #739 Draft/Open/Unmerged and preserve all existing no-merge/no-deploy/no-order/no-Paper-or-Live boundaries.


## 2026-12-22 — Replay terminal-state reconciliation

The independent validator now derives a six-bucket terminal-state count map from each candidate lifecycle and requires exact equality with RUN_COMPLETED. Pre-entry and post-entry censoring/errors remain separate; entered_count is still derived only from ENTRY_RECORDED. Synthetic coverage now includes count mismatch and lifecycle timing distinctions. No adapter, strategy, execution, or market-data behavior changes. Await exact-head CI. 


## 2026-12-22 — deterministic occurrence-key utility

A pure `candidate_occurrence_key_v1` helper has been added to the independent research validator. It hashes exactly run ID, adapter ID/version, decision-candle ID, and zero-based evaluation ordinal. Range's source candle is 15m; SDE Wave02's is 4h; the ordinal must come from the selected chronological split rows before filtering branches. This is occurrence identity only—not structural opportunity identity. It is not wired into adapters, and no source/strategy behavior changes. Exact CI is pending.


## 2026-12-22 — CI acceptance update

The terminal-count reconciliation and deterministic candidate occurrence-key utility passed CI: 28 independent Validator tests; shared replay contract; full repository regression with 2,260 passed, 1 skipped, 113 subtests passed; dashboard single path; and browser render smoke. Adapter wiring is still deferred pending a frozen source-row manifest and explicit authorization. No strategy or runtime logic was changed.


### 2026-12-22 — Evaluation selection manifest contract
- Added pure, research-only `build_evaluation_selection_manifest_v1` and `evaluation_ordinal_map_v1` helpers to the independent Journal validator module.
- Manifest binds dataset-manifest digest, split ID and half-open boundaries, timeframe/cadence, full selection policy, selected row count, and ordered decision-candle-ID digest. Ordinals are zero-based over the full selected sequence before downstream filtering; duplicate IDs and missing/invalid source selection fail closed.
- Range ordinal domain is post-stride split rows; SDE ordinal domain is chronological split rows. Both adapters currently skip decisions at/after the exclusive split end, so boundary filtering must be frozen before any future wiring.
- Tests cover deterministic output, digest sensitivity to dataset/split/timeframe/stride/order/count, duplicate-ID rejection, pre-filter ordinal assignment, and missing-input rejection.
- Not wired into adapters or runner; no strategy/runtime behavior changed. Exact-manifest repeatability only; no claim of stability across changed data/splits/policies. PR #739 remains Draft/Open/Unmerged; no deployment, activation, orders, or Paper/Live. 2025 remains sealed.

- Follow-up boundary hardening: `validate_split_decision_rows_v1` now validates selected decision-candle open times before ordinal assignment. Decision candle close must be strictly before the exclusive split end; duplicate/non-increasing timestamps, invalid timestamp types and cadence misalignment fail closed. Fixtures explicitly cover Range 15m and SDE 4h rows whose close equals the split end. Still not wired into adapters; no runtime/strategy changes.


## 2026-12-22 — Range replay cooldown impact (research-only)

The historical 96-bar Range cooldown defect was measured retrospectively against the existing full-resolution 2023 development and 2024 exploratory baseline scans. Two LONG positions exited on their first future 15m candle. The old lock would unnecessarily cover 95 later decision timestamps after each exit, but the complete six-event baseline candidate set contains no other unique candidate in either interval. Therefore measured baseline opportunity suppression is zero (six candidates, four Spot-short rejections, two LONG entries, two resolved -1R outcomes remain unchanged). The next 2024 candidate is 4,700 15m bars after the LONG decision. This result is limited to the small baseline sample and does not establish zero impact elsewhere.

The current Draft PR contains an isolated actual-exit correction with deterministic fixtures; retain it unmerged pending independent review. No strategy threshold or policy change is justified. No fresh replay was run for this audit, ER64 was not rerun, 2025 remains sealed, and no VPS write/deployment, Paper/Live activation, orders or capital mutation is authorized. Detailed evidence: `docs/checkpoints/RANGE_96_BAR_COOLDOWN_HISTORICAL_IMPACT_2026-12-22.md`.


## 2026-12-22 — Cooldown audit and unresolved split-close convention

Independent review found both Range and SDE cooldown guards release at the actual exit candle index, making a decision at that candle's close eligible. Censored positions retain the lock to the split boundary. Added an SDE Wave02 TIME-exit fixture (12-bar horizon) that asserts the next decision at the exact exit close is eligible; commit: `e87d883ea4599180189da8a304a9917f396a48df`.

A separate boundary ambiguity remains intentionally unresolved: the runner validates event_time < split end, while adapter exit_time is the exit candle close. Thus a final candle may open before the split end and close exactly at it, producing event_time < end but exit_time == end. The project must explicitly choose whether this final close belongs to the preceding split or is CENSORED. Do not silently change behavior; require paired Range 15m and SDE 4h STOP/TARGET/TIME equality fixtures and consistent enforcement. Detailed audit: `docs/checkpoints/COOLDOWN_AND_SPLIT_BOUNDARY_INDEPENDENT_REVIEW_2026-12-22.md`.

Latest test commit has no associated pull_request/push workflow run, so the new test is not CI-verified. PR #739 stays Draft/Open/Unmerged; no merge, VPS write/deploy, Paper/Live, orders, capital mutation, 2025 access, or ER64 rerun.


## 2026-12-22 — Approved Option A: split-boundary exit-close ownership

The user approved Option A for historical replay splits. Split membership is determined by candle open time: a final in-split candle may resolve a position even when its close timestamp equals `split.end_open_time_exclusive`; its open must remain strictly before the boundary and its close must never exceed it. No candle opening at/after the split end may be used. If no in-split candle resolves the position, the outcome remains CENSORED.

The replay runner enforces `exit_time == event_time + timeframe_seconds` and `exit_time <= split.end_open_time_exclusive` for RESOLVED events. Run identity/report freezes `ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1`; the append-only ledger hashes the exit time. Range 15m and SDE 4h fixtures cover STOP/TARGET/TIME equality, plus runner acceptance at equality and rejection beyond. Full protocol: `docs/research/HISTORICAL_HYPOTHESIS_REPLAY_SIMULATION_PROTOCOL_V1_2026-12-21.md`. Independent review: `docs/checkpoints/COOLDOWN_AND_SPLIT_BOUNDARY_INDEPENDENT_REVIEW_2026-12-22.md`.

Keep PR #739 Draft/Open/Unmerged until CI and independent review pass. No merge, VPS deployment/write, Paper/Live activation, orders, capital mutation, 2025 access, or ER64 rerun.


## 2026-12-22 — Option A enforced in Journal validation

The approved split ownership rule is now represented in the shared replay runner and in the independent HES Journal validator. For Option A, the exit candle belongs to a split by its open timestamp; the close may equal the exclusive split end but may not exceed it. The validator's optional frozen manifest binds policy ID, timeframe, split IDs and half-open bounds, and validates each EXIT_RESOLVED candle open/close pair. RUN_STARTED must match the externally supplied policy exactly. Tests cover equality, after-boundary rejection, manifest mismatch and unknown policy. The complete Journal writer and operational integration remain unimplemented; do not imply otherwise. CI for this latest validator change is pending. PR #739 remains Draft/Open/Unmerged; no deployment or activation, 2025 sealed, ER64 untouched.


### Option A Journal validator CI evidence (2026-12-22)

The code/test revision `35d33627a05b6115d72c542574503876c5d8374c` passed the independent Journal validator (**47 tests**), shared historical replay contract (**50 tests**), full repository regression (**2,293 passed, 1 skipped, 113 subtests passed**) and Dashboard Single Path. Native OHLCV Browser Render Smoke was still running when the checkpoint was recorded. A subsequent documentation-only source-to-contract mapping commit does not alter the validated code/tests. Do not mark the browser smoke green until its exact run completes. PR #739 remains Draft/Open/Unmerged; no merge/deployment or activation; 2025 sealed.


### Final Option A CI closure — 2026-12-22

All five workflows for code/test head `35d33627a05b6115d72c542574503876c5d8374c` passed: Journal validator 47 tests; shared replay contract 50 tests; full repository regression 2,293 passed / 1 skipped / 113 subtests; Dashboard Single Path; Native OHLCV Browser Render Smoke (including desktop/mobile, 15m/1m and Mother locale checks). Later commits changed documentation only. This validates the boundary contract fixtures and structural validator, not trading performance or promotion. PR #739 stays Draft/Open/Unmerged; no merge/deployment/activation, and 2025 remains sealed.


### SDE-to-Blackbox shared replay identity — implemented and CI-verified (2026-12-22)

The SDE Wave02 adapter and shared research runner now bind the exact eligible 4h decision selection to a content-addressed evaluation manifest and run-scoped occurrence IDs. Ordinals are assigned before downstream signal/regime/candidate/outcome filtering. Every emitted event for a decision carries its candle ID, ordinal, occurrence key and selection-manifest hash. The runner enforces full ordered coverage, 4h timeframe, contiguous ordinals, unique keys and a single manifest hash per split; report stores the manifest hash and selected-row count. Exact code/test head `8b582efd6b7067d2cf78760bd5bc3dae94208934` passed 51 replay-contract tests, 47 Journal validator tests, full repository (2,294 passed / 1 skipped / 113 subtests), Dashboard Single Path and Browser Render Smoke.

This completes the SDE-specific selection/occurrence-identity slice only. Range wiring, canonical Journal writer integration, structural opportunity IDs and later statistical/tournament stages remain separate work. PR #739 remains Draft/Open/Unmerged; no deployment/activation; 2025 remains sealed.


### Permanent architecture rule — bounded storage, evidence preservation and dashboard visibility (2026-12-23)

**Priority: P1 operational safety / storage governance.** This rule applies to SDE and, where relevant, all HES research workers and evidence-producing subsystems.

- SDE append-only queue limits: 64 MiB total, 100,000 events, 256 KiB/event. Refuse new writes below 512 MiB filesystem-free reserve.
- Historical replay dispatch must not start a new run below 2 GiB free disk. Replay output root maximum: 1 GiB. Maximum emitted events per replay: 250,000.
- All limits fail closed with explicit, observable reason codes. Never silently truncate, compact, overwrite or automatically delete immutable research evidence, journals, replay outputs or provenance.
- Avoid storage multiplication: do not persist duplicate raw market datasets, unnecessary downloaded archives, per-run Python environments, copied source trees or redundant result payloads. Prefer references, hashes and compact summaries where sufficient; preserve the authoritative evidence and reproducibility contract.
- Dashboard requirements: expose filesystem capacity/free bytes and utilization; SDE queue bytes/event count; replay-output bytes/run count; growth rate and recent trend; active quota thresholds; last quota-stop timestamp/reason; and clear warning/critical states. Distinguish host-wide disk pressure from SDE-owned consumption. Do not imply the dashboard widget is implemented until separately built and tested.
- Archive/cleanup is a separate governed operation: require explicit operator approval, verified content hashes, an auditable manifest and a recoverability check. No automatic retention expiry for immutable evidence.
- Roadmap sequence: (1) enforce quotas in writers/dispatchers, (2) add dashboard telemetry/alerts, (3) validate behavior under low-disk and quota-exhaustion tests, (4) only then enable recurring workers. Storage pressure must pause research safely, never compromise capital controls or delete evidence.

This policy is a permanent anti-regression constraint and must be carried forward into future SDE, Blackbox, Range/IMR, dashboard and worker changes.


## SDE strategy research evolution — verified milestone and next priority (2026-12-23)

PR #750 exact head `9f382a5307c3bf18abd3ef3d7a8fce8b62d3bc56` passed the manual and PR Universal Indicator Engine workflows plus Full Repository Regression, Dashboard Single Path and Browser Render Smoke. SDE variant generation is now fail-closed against adapter-consumed parameters: Range axes are validated and behaviorally exercised; SDE Wave02 currently exposes no optimizer tunables; Indicator remains excluded from SDE replay until an independent replay adapter exists. The next roadmap priority is the trusted external source registry and provenance-first discovery contract, not an unattended worker. See `docs/research/SDE_TRUSTED_EXTERNAL_SOURCE_DISCOVERY_CHARTER_V1_2026-12-23.md`. All existing data, Mother, Confirmation, Risk Gate, storage, no-merge/no-deploy and no-trading boundaries remain unchanged.


## Trusted external source intake — first bounded implementation slice (2026-12-23)

Implemented on the current research branch, pending exact-head CI:
- Added `research/sde_trusted_source_registry_v1.py` with pure validation only; it performs no network access or source retrieval.
- Requires an explicit caller-supplied enabled source registry record, exact host/path scope, approval reference, trust tier, retrieval method, approved license class, attribution, freshness policy and bounded response cap. No production source records/domains have been pre-approved or embedded.
- Enforces HTTPS, rejects credentials, IP/private/local hosts, out-of-scope redirects and paths, encoded traversal/separators, sensitive or duplicate query keys, unsupported content types, oversized/mismatched bodies, stale timestamps and missing extractor identity.
- Binds raw-content, normalized-text, registry and canonical-URL SHA-256 values into compact immutable provenance. Full source bodies are not copied into the SDE queue.
- Added `ingest_external_discovery_batch`: validates and freezes the whole batch before the first append; exact hypothesis enqueue remains idempotent and uses the existing append-only hash-chain queue.
- Closed the legacy bypass: generic internal discovery ingestion rejects `AUTO_EXTERNAL`; `freeze_intake` accepts external records only when called through the private validator token path and the provenance hashes match. Non-external hypotheses omit the optional provenance field to preserve their prior content hashes.
- Added adversarial tests for URL scope, private hosts, token leakage, encoded traversal, stale/unlicensed sources, forged provenance, batch atomicity and provenance persistence.

**Not implemented / not authorized:** no actual approved external domains, no HTTP client/fetcher, no web crawler, no scheduled worker, no automatic source retrieval, no recurring schedule. The fixture domain `research.example` exists only inside tests. Current code head `7ea98d0e0ac1c84eb6e043db3be98543ccec8336` has not yet passed CI; the earlier exact-head CI pass at `9f382a5...` does not validate these newer changes. Re-run the Universal Indicator Engine V1 workflow and full regression on this new head before treating this slice as accepted.


## Exact-head CI closure for trusted external-source validation — 2026-12-23

**Verified code/test head:** `a6388d0469ba08f3ac910fd0bfd405a2b0d31c41`. The syntax error observed on the preceding candidate was corrected in the URL canonicalizer before this revision. The following four exact-PR-revision GitHub Actions workflows all completed successfully:
- Universal Indicator Engine V1 run #386 (`51408674542`): focused Indicator tests **27 passed**; full repository suite **2,346 passed, 1 skipped, 113 subtests passed**; Python compile; DOM/localization/fail-closed; desktop/Persian RTL/mobile browser acceptance; JavaScript syntax; artifact upload — all successful.
- Gate.io Dashboard Full Repository Regression run #3348 (`51408674728`): **2,346 passed, 1 skipped, 113 subtests passed**.
- Native OHLCV Browser Render Smoke run #3733 (`51408674582`): successful.
- Native OHLCV Dashboard Single Path run #3601 (`51408674755`): successful.

This verifies the new provenance-gated external-source intake code and its tests on this exact code/test revision. It does not authorize or imply that any real external source is approved, that network retrieval exists, or that a recurring worker is active. The only domain in fixtures is `research.example`; the production source registry remains empty/unapproved. No merge/deploy, scheduler, dataset expansion, Mother/Risk changes, promotion, Paper/Live activation or orders.


## License-specific source hardening and candidate-source review — 2026-12-23

A second review tightened the external-source contract so that generic `OPEN_ACCESS` or free-to-read status can never be treated as permission to reuse content. The validator now requires a per-item license status and an HTTPS license-evidence URL inside the allowlisted source host/path scope. Accepted classes are limited to `CC0`, `PUBLIC_DOMAIN`, `CC_BY_4_0`, and `PERMISSION_GRANTED` with recorded evidence. Unknown licenses, generic OA, NC/ND, and unapproved publisher-specific terms fail closed. Exact code/test head `c4a67b27741f3d9996569354aed9c25801e7b7c1` passed Universal Indicator Engine V1, Full Repository Regression, Dashboard Single Path and Browser Render Smoke: 27 focused tests; full suite 2,348 passed, 1 skipped, 113 subtests passed.

External candidate review: `docs/research/SDE_EXTERNAL_RESEARCH_SOURCE_CANDIDATE_REVIEW_2026-12-23.md`. OpenAlex is recommended first for CC0 bibliographic metadata only; Crossref second for metadata/DOI enrichment only; abstracts and full text remain excluded unless the exact item has explicit reusable license evidence. arXiv is deferred pending commercial terms and per-item license review. No real source is enabled or allowlisted yet; `research.example` remains test-fixture-only. No network fetcher, full-text download, crawler or scheduler is active.


## User-approved OpenAlex + Crossref metadata-only allowlist — 2026-12-23

User explicitly authorized enabling OpenAlex and Crossref for bibliographic metadata only. Added `research/sde_external_metadata_sources_v1.py` and tests. The code-level allowlist contains exactly `api.openalex.org/works` and `api.crossref.org/works`, both HTTPS-only, 1 request/second, concurrency 1, max 25 records/batch and 256 KiB response. URL host/path/query scope is checked; credentials, fragments, duplicate query keys and unapproved query parameters are rejected. Normalization recursively rejects abstracts, abstract inverted indexes, snippets, descriptions, PDFs/PDF URLs, raw content and full text. It stores compact CC0 bibliographic metadata only, with response and metadata SHA-256, retrieval time, license/terms references; `metadata_only=true`, `full_text_ingested=false`. Core AUTO_EXTERNAL intake admits this separate metadata provenance schema only with CC0 + explicit metadata-only/no-full-text flags and matching hashes. Resulting hypotheses retain research-only/no-training/no-performance/no-execution/no-risk-bypass authority flags.

This authorizes and enables the source registry entries, **not an active network fetcher**: no HTTP calls have been made by HES and no scheduler/worker exists yet. The caller must provide a bounded response plus byte count/hash and retrieval timestamp. A separately gated fetcher/worker is still required. arXiv remains deferred. 2025 stays sealed; Mother/Confirmation/Risk Gate untouched; no merge/deploy/orders/Paper/Live.

Implementation details: `docs/research/SDE_EXTERNAL_METADATA_CONNECTOR_V1_2026-12-23.md`. CI for exact head is running; acceptance is pending green checks.


## SDE metadata integrity review — 2026-12-23 (latest follow-up)

Latest previously verified CI head `8f70f9fb23622b6352bfefd9a85265fd2ea891bc`: all four workflows passed; full suite `2363 passed, 1 skipped, 113 subtests passed`; Universal Indicator focused tests `27 passed`. This green result predates the following follow-up commits and must not be attributed to them.

Follow-up hardening on the same isolated PR branch: canonical DOI normalization/validation; explicit normalized metadata/source/license/hash revalidation at freeze boundary; response byte-count and SHA-256 verification against exact bounded response bytes; OpenAlex select projection narrowed to omit primary_location (avoids incidental PDF/landing-page metadata); official OpenAlex CC0 evidence URI corrected. Added tests for DOI normalization, tampered metadata/license/source, response hash mismatch and byte-size mismatch. Full regression workflow now supports `workflow_dispatch` for exact branch verification.

**Current acceptance status:** code review improvements committed, exact latest HEAD CI not yet run. Do not mark the new tests green based on prior HEAD. Next action: run `.github/workflows/gateio-dashboard-full-suite.yml` manually with branch `research/sde-strategy-research-evolution-v1-20261223`; fix only failures from that run, then record the exact tested SHA. No external API retrieval, recurring worker, scheduler or production activation has occurred. OpenAlex/Crossref remain code-allowlisted metadata-only, but automated retrieval is still absent. 2025 sealed; Mother/Confirmation/Risk Gate untouched; no merge/deploy/orders/Paper/Live.


## SDE → Blackbox continuation checkpoint — 2026-12-25

Latest verified code/test head on PR #750: `d0dc994586a37e6fdd3c7524cee26bd7eea92a0e`. All four CI workflows passed: full regression **2,450 passed / 1 skipped / 113 subtests**; Universal Indicator Engine **27 focused tests**; Dashboard Single Path **136 passed / 19 subtests**; Browser Render Smoke passed.

A narrow integration improvement now preserves Wave02's existing source-emitted loop boundaries/indexes through the shared Blackbox replay adapter. Journal v2 MANY fixtures were corrected to preserve monotonic timestamps and distinguish actual loop evaluations from singleton absence proofs.

Next priority remains source-faithful branch instrumentation and reconciliation, not enabling the Writer: add actual Wave02 regime-cascade and candidate-direction witnesses; add Range LONG/SHORT direction evidence; bind branch controllers into frozen manifests; create globally ordered source-event envelopes; then prove real Range/Wave02 output through the existing reconciler and Journal v2 validator.

Permanent safety boundaries: no inferred branch/loop evidence, no duplicate reconciler/writer, no bypass of Mother/Confirmation/Risk, no production append, no merge/deployment/worker activation, no 2025 access, no Paper/Live or orders. PR #750 remains Draft/Open/Unmerged; Scorecard and Semantic Admission remain OFF.


## SDE Wave02 actual regime branch evidence — 2026-12-25

Latest code/test head: `a9d6ab4e260e7cd1e77bcc63e50b786e7d0c08d3`. The real causal regime labeler now emits opt-in source-local branch witnesses at its actual warmup/Bull/Bear/Range short-circuit points; the replay adapter preserves them per decision. Tests cover BULL, BEAR, RANGE and TRANSITION paths and adapter pass-through. This does not yet create globally ordered reconciler events.

Exact-head CI has not yet been observed; do not mark this slice accepted until its tests run green. Next priority: exact-head CI, then actual candidate direction branch evidence (LONG/SHORT), Range branch/direction evidence, manifest controller binding, and complete source event envelopes before using the existing reconciler. Keep Writer, Scorecard and Semantic Admission OFF; PR #750 Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025 access/Paper/Live/orders/capital changes.


## SDE Wave02 candidate direction evidence — 2026-12-25

The existing Wave02 candidate builder now emits opt-in source-local LONG/SHORT direction predicates and a BRANCH_DECIDED witness tied to the selected predicate. The existing adapter preserves the witness through its current control-flow trace sink. The frozen manifest adds the direction identities and explicit controller mappings for LONG/SHORT risk branches. Focused LONG/SHORT tests and trace parity assertions were added.

Latest code/test HEAD: 885207d2c9a0c2a3d178291adddcd36786f1912e. Exact-head CI is pending/unavailable (no Actions runs or commit statuses returned); do not claim green.

The existing pure reconciler is already implemented; do not rebuild it. Remaining blockers are the globally ordered occurrence/candle/evaluation envelope, complete production manifest controller metadata, Range source direction/branch evidence, and real-output end-to-end reconciliation. Source-local trace rows must not be sent directly to the reconciler or Journal. Shared Writer, Scorecard and Semantic Admission stay OFF; PR #750 stays Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025 access/Paper/Live/orders/capital changes.


## SDE Wave02 candidate direction — exact-head CI passed — 2026-12-25

Code/test HEAD da01466039455c723d9cbb003df1dcc5b94ebbac passed all four PR workflows: Full Repository Regression 2,451 passed / 1 skipped / 113 subtests; Universal Indicator Engine V1 27 focused tests plus full regression/browser acceptance; Dashboard Single Path success; Browser Render Smoke success. The initial CI attempt exposed a test-only expected-sequence omission for SIGNAL_DIRECTION_VALID; the corrected follow-up exact-head run is green.

The existing Wave02 candidate builder now emits opt-in source-local LONG/SHORT direction predicates and a branch witness tied to the selected predicate; the existing adapter preserves the witness. This remains short of reconciler readiness: global occurrence/candle/evaluation envelope and source-event ordering are missing; full manifest controller coverage, Range direction/branch evidence, and real-output end-to-end reconciliation remain open. Reuse the existing pure reconciler; do not build another. Shared Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged, with all merge/deploy/activation/production append/2025/Paper/Live/orders/capital safety locks unchanged.


## Wave02 + Range direction branch evidence — 2026-12-25

Latest verified code/test HEAD: d264606a105399942cd43cd5c9463e25473cb71e.

Both existing research source paths now emit evidence for selected and unselected direction branches. Wave02 records LONG/SHORT candidate selection; Range records the sweep/reclaim short-circuit and LONG/SHORT setup selection. The Range adapter preserves the existing control-flow trace. Direction evidence is bound to actual source predicates, with explicit controller mappings in the frozen manifests. Tests cover branch absence, invalid Wave02 direction, trace sink pairing, evidence digests and unchanged valid candidate outputs.

Exact-head CI: Full Repository Regression 2,451 passed / 1 skipped / 113 subtests; Universal Indicator Engine V1 27 focused tests plus full regression/browser acceptance; Dashboard Single Path success; Browser Render Smoke success.

Still research-only and not reconciler-ready. The source streams still need a globally monotonic interleaved source event ordinal/time and the occurrence/candle/evaluation envelope. Full manifest controller/applicability metadata and real-output end-to-end reconciliation remain open. Reuse the existing pure reconciler; do not build a parallel one. Shared Writer, Scorecard and Semantic Admission remain OFF. PR #750 remains Draft/Open/Unmerged; no merge/deploy/runtime activation/production append/2025/Paper/Live/orders/capital changes.


## Source-to-reconciler readiness audit — 2026-12-25

Audited the current PR #750 tree (documentation HEAD `32fb12fd4bb9750f8edb1cd84c45cdc81192aeef`; latest code/test HEAD `d264606a105399942cd43cd5c9463e25473cb71e`) against the existing `research/sde_replay_gate_reconciler_v1.py` contract.

### Confirmed source facts
- The SDE and Range adapters still keep predicate rows and control-flow rows in separate per-occurrence lists. Their source helpers assign only list-local `evaluation_order`; neither adapter nor source engine emits `source_event_ordinal` or `source_event_time_s`.
- Wave02 loop-boundary evidence is emitted by `trace_loop_boundary` into the control-flow sink, while predicates are emitted by `trace_predicate` into a different sink. Their local list positions cannot establish the true interleaved order.
- Range engine and Range diagnostic trace helpers likewise emit predicate-only local rows. Range engine/diagnostic do not yet emit the reconciler's canonical loop-boundary event envelope.
- The adapters create decision identity at the replay layer (decision candle and evaluation ordinal, plus a candidate occurrence key when replay context exists), but that identity is not yet attached to each source trace row using the reconciler's exact `occurrence_key` field contract.
- The reconciler itself requires strict event-level occurrence/candle/evaluation identity, monotonically increasing global source ordinal/time, stable event IDs and evidence digests, and source/trace identity. It must not be fed the current local arrays directly.
- Manifest controller metadata remains incomplete for conditional entries; the source-grounded controller matrix must be completed from actual predicates and branch witnesses, including ordered multi-controller cascade cases. No missing controller may be guessed from final regime, candidate, or disposition.

### Implementation gate — no shortcut
1. Introduce one opt-in, evaluation-scoped ordering sink shared by every predicate, branch and loop emitter in that evaluation; allocate ordinals at the actual emission point, not by sorting or concatenating finished arrays.
2. Thread that same sink through the existing Wave02 and Range source call graphs, including adapter, labeler, signal, candidate, diagnostic and loop-boundary emitters. Preserve trace-off behavior and trace-on/trace-off return parity.
3. Normalize emitted observations into the reconciler's canonical event types and attach the complete occurrence/candle/evaluation envelope, deterministic event identity, actual source time and original evidence digest. Reject missing/duplicate ordinals, timestamps or identity rather than repairing them.
4. Emit exact loop ID, START/END marker, declared iteration count and actual iteration indexes from source execution. Do not derive loop counts from manifest constants.
5. Complete every conditional manifest controller/applicability mapping from source-level evidence, then test positive and hostile branch/loop cases.
6. Only after these gates pass, send real adapter output through the existing reconciler and Journal v2 validator in memory. Do not build another reconciler or activate any writer.

This audit is a source/contract inspection only: no historical replay, dataset read, runtime execution, Journal append or strategy decision change was performed. No source code was changed in this audit because the current connector session cannot execute the repository test suite locally; shipping an untested event-ordering refactor would create avoidable regression risk. The next code change must be one cohesive shared-ordering implementation with exact-head CI, not a second trace collector or adapter-side inferred ordering.

PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge, deployment, runtime/worker activation, production Journal append, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## Shared source-event ordering and envelope — exact-head CI passed — 2026-12-25

Code/test HEAD: `594854b91f2aeaed43509568aae465f913dcae3c`.

Implemented one reusable `research/sde_source_event_order_v1.py` helper and threaded it through the existing Wave02 and Range adapter trace paths:
- Predicate and control-flow sinks now share one evaluation-scoped ordinal allocator. Ordinals are assigned by the list-compatible sink at the actual source `append` point, not inferred from timestamps or from concatenating local arrays.
- Wave02 regime-label traces use isolated per-decision counters; the adapter resumes that same decision's counter for signal, candidate and adapter checks. Range engine, diagnostic and adapter checks share one counter for each occurrence.
- Each emitted trace row carries its actual `source_event_ordinal` and `source_event_time_s`. The adapter normalizer merges the two streams by the assigned ordinal and emits canonical `PREDICATE_EVALUATED`, `BRANCH_DECIDED` and `LOOP_BOUNDARY` source events with `occurrence_key`, `decision_candle_id`, `evaluation_ordinal`, source identity/version, trace contract, evidence digest and deterministic event ID.
- Loop boundaries preserve the source loop ID, START/END marker, declared iteration count and actual iteration indexes. Missing timestamps, preassigned ordinals, duplicate/non-increasing ordinals, non-monotonic event times, missing provenance and incomplete occurrence identity fail closed. No synthetic applicability event is created.
- Trace-off behavior and strategy decision/output parity remain covered by the existing adapter tests; new helper tests cover interleaving, per-occurrence isolation, invalid ordering/time and loop envelope preservation.

Exact-head CI passed all four workflows:
- Full Repository Regression: **2,456 passed, 1 skipped, 113 subtests passed**.
- Universal Indicator Engine V1: **27 focused tests passed**, full regression/browser acceptance successful.
- Native OHLCV Dashboard Single Path v1: success.
- Native OHLCV Browser Render Smoke v1: success.

**Remaining gate — still not reconciler-ready:** this milestone supplies globally ordered source observations and the complete event envelope, but full manifest branch-controller/applicability coverage is still incomplete. Some conditional source branches still lack explicit source-emitted branch witnesses; do not infer them from predicate rows or final outcomes. Therefore the normalized source events are not yet passed into the existing Reconciler, and no Journal v2 end-to-end certification is claimed. Next: complete controller/applicability witnesses from actual source control-flow, validate all frozen manifests, then run real adapter output through the existing `research/sde_replay_gate_reconciler_v1.py` and Journal v2 validator in memory. Do not build a parallel reconciler.

No replay or historical dataset access was performed for this change. No production Journal append, writer activation, runtime/worker activation, or strategy decision/geometry change occurred. PR #750 remains Draft/Open/Unmerged. Shared Writer, Scorecard and Semantic Admission remain OFF. No merge/deploy, 2025 access, Paper/Live activation, orders, capital mutation, or Mother/Confirmation/Risk changes.


## SDE source branch/applicability gate — 2026-12-25

The shared source-event ordering/envelope milestone is verified, but source-to-Journal reconciliation is still blocked. The existing Range/Wave02 manifests have conditional entries without complete source-grounded controller metadata; Wave02 cascade branch witnesses are incomplete; Range diagnostic `NOT_EVALUATED` rows require explicit applicability evidence; and the canonical normalizer must map `APPLICABILITY_DECIDED` explicitly. Full audit and exact next steps: `docs/research/SDE_SOURCE_BRANCH_APPLICABILITY_COVERAGE_AUDIT_2026-12-25.md`.

Priority: close this integration gap using the existing shared ordering sink, existing Reconciler and existing Journal v2 validator. No inferred branch evidence, no duplicate reconciler/writer, and no Shared Writer/Scorecard/Semantic Admission activation before real-output in-memory certification and hostile tests.


## Exchange sequence semantics — permanent safety and roadmap requirement (2027-01-01)

HES must treat sequence-like fields as opaque until an exact venue/product/endpoint/channel/message/field/protocol contract and evidence-backed registry capability proves otherwise. Identity, ordering, contiguity, book-range linkage, gap detection and cross-reconnect comparability are separate capabilities. Unknown grants none.

**Tabdeal hard boundary:** FAPI/Margin broadcast `trade.sequence` remains opaque. No deduplication, conflict rejection, ordering, gap inference or cross-reconnect comparison may rely on it. Spot depth, FAPI stream depth, aggregate-depth REST and broadcast trades remain separate contracts.

**Roadmap:** (P0) audit and reuse the existing sequence registry/adapter/collector/supervisor; enforce full scope and session epochs; distinguish exact-payload replay from event identity; fail closed to `NO_TRADE_ONLY`. (P1) prove venue-specific snapshot/reconnect/checksum recovery; extend adversarial/property tests; reuse existing drift-watch and freshness gates; obtain authoritative Tabdeal clarification. (P2) exact-head CI, bounded soak/alerts and rollback proof before any adapter promotion.

**Architecture rule:** no parallel registry, collector, supervisor or recovery subsystem. This requirement must be checked against the existing code before implementation so completed work is reused and only proven gaps are changed. Unknown or stale semantics remain non-authorizing. No Paper/Live, orders, deployment or capital changes follow from this documentation decision.

Canonical detailed acceptance criteria: `docs/checkpoints/EXCHANGE_SEQUENCE_SAFETY_UPGRADE_2027-01-01.md`.


## SDE → Blackbox data-source boundary — 2027-01-01

The exact Tabdeal Broadcast clarification is binding: `trade.sequence` is opaque metadata, every received trade is an independent event, numeric jumps do not prove gaps, equal values do not prove duplicates, and REST reconciliation is approximate rather than lossless. Tabdeal Broadcast remains separate from the Gate.io Public Spot historical replay dataset and is not admissible to SDE/Blackbox historical performance research while source completeness is unknown. Detailed source and admission gates: `docs/checkpoints/SDE_BLACKBOX_TABDEAL_SOURCE_BOUNDARY_2027-01-01.md`. Reuse the existing Gate.io SDE replay → Reconciler → Journal v2 Validator → Blackbox bridge; do not add a parallel data or memory path.
