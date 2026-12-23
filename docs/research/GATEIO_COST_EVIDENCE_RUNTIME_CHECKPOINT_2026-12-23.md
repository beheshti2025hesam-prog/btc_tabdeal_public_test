# Gate.io Cost Evidence Runtime Checkpoint — 2026-12-23

**Status:** bounded 28-day public-data collection RUNNING; research-only
**Run ID:** `f207a906e163895c8fb321c5567b1307a4b859a4c0c378758bac3aff4abce913`
**Window:** 2026-12-23 09:34:00 UTC → 2027-01-20 09:34:00 UTC
**Cadence:** 60 seconds
**Expected:** 40,320 slots per product; 80,640 total
**Collector PID:** `1958227` (detached process; no service or timer installed)

## Independent scheduled audit snapshot

Snapshot generated at **2026-12-23 11:38:37 UTC**. The audit returned `status=PASS`, `coverage_status=IN_PROGRESS`, with no journal-chain, raw-response, archived regime-report, execution-flag, duplicate-slot or manifest errors.

| Metric | Spot | USDT perpetual |
|---|---:|---:|
| Scheduled slots recorded | 125 | 125 |
| Valid timestamped book observations | 113 | 114 |
| Explicit missed slots | 11 | 11 |
| Stale exchange timestamps | 1 | 0 |
| Future exchange timestamps | 0 | 0 |
| Fetch failures / invalid payloads | 0 / 0 | 0 / 0 |
| Expected slots | 40,320 | 40,320 |
| Valid-observation coverage | 0.2803% | 0.2827% |

- Total scheduled slots recorded: 250 / 80,640 (0.3100% schedule coverage).
- Total valid timestamped observations: 227 / 80,640 (0.2815% valid coverage).
- Four manual smoke events are excluded from both the scheduled numerator and denominator.
- Audit events at this snapshot: 254 (250 scheduled product-slot events + 4 manual smoke events).
- The snapshot hash and the SHA-256 of the first 254 journal lines were independently matched. The live journal continues to append after each snapshot; a later journal tail does not invalidate the recorded point-in-time prefix hash.
- `manifest.json` now points to `scheduled_audit_latest.json` and carries the audited counters, timestamp and snapshot hash. The snapshot is a point-in-time record, not a claim that the live journal stops changing.

## BULL / BEAR / RANGE report-only cost context

The reusable batch processor has refreshed the append-only attribution journal and summary using only source observations carrying archived, prior-closed 15m Spot regime evidence.

| Regime | Attributed snapshots | Spread P50 | Spread P95 |
|---|---:|---:|---:|
| BULL | 0 | — | — |
| BEAR | 105 | 0.02117 bps | 0.02122 bps |
| RANGE | 3 | 0.02118 bps | 0.02119 bps |

- Attribution journal contains 108 `REPORT_ONLY_REGIME_COST_ATTRIBUTION` events plus one earlier source-snapshot reconfirmation event.
- Seven valid Spot observations have no attached regime snapshot and remain unattributed; they are not backfilled or guessed.
- Attribution journal SHA-256: `5a5da0667b18dbf64d7c8b0b1e118384df07edc12e9cb76e822f030fe5189049`.
- Summary file SHA-256: `4eb58b3c2ee2f4ecfd6b89dbb3955fb7c8be22a73b082b3b32f55ff36d4d797d`.
- Summary's source scheduled-journal SHA-256: `1c30960647e07ec4a906c4f922d7a9abaa884c2e17e090d84a031af5e4434d27`.
- The attribution chain was independently rechecked with no predecessor or event-hash errors.
- These are descriptive public-book spread snapshots, not realized execution costs, trade outcomes, or evidence of strategy profitability. No BULL sample has yet been observed.

## Hashes and evidence pointers

- Scheduled audit snapshot SHA-256: `59cb853831ab57d5e6560832402f1b3e7eef53d1f0dee7b076f51ab090515f20`.
- Scheduled journal SHA-256 at audit snapshot: `1c30960647e07ec4a906c4f922d7a9abaa884c2e17e090d84a031af5e4434d27`.
- Scheduled run manifest SHA-256: `95e29afc9e2e8abaf55b5b3df40e1319332402ec29c1dfef571ddb138c216c49`.
- Evidence manifest SHA-256 after audit + attribution pointer refresh: `09dcc6741b0128891db2b2db94e85ebcb1a7e971eeb87e6dd85b5c5a9e478c31`.
- Regime attribution journal SHA-256: `5a5da0667b18dbf64d7c8b0b1e118384df07edc12e9cb76e822f030fe5189049`.
- Regime summary SHA-256: `4eb58b3c2ee2f4ecfd6b89dbb3955fb7c8be22a73b082b3b32f55ff36d4d797d`.
- Bootstrap journal SHA-256 remains `5c91c553e69dc6da86c44f2844b067fbe5ca9494b8e5ef2fa0660077406bf378`.

Evidence root mode is `0700`; manifest, snapshot, journals and summary files use `0600`. The audit snapshot and summary each include hashes for their exact source journal versions.

## Audit consistency correction

The initial mismatch was caused by `manifest.json` retaining early-run counters while the live scheduled journal continued to grow. The collector's separate `scheduled_run_manifest.json` was already the authoritative fixed-window definition; the journal itself was not corrupt. The new `--audit-snapshot` path takes a shared journal lock, audits a consistent byte snapshot, writes `scheduled_audit_latest.json` atomically, and synchronizes the evidence-manifest counters and hash pointer. Plain `--audit` remains read-only. The BULL/BEAR/RANGE batch processor now verifies the scheduled journal audit and source hash before extending the attribution chain, deduplicates by source event hash, and writes an atomic descriptive summary.

## Validation and PR state

- Focused collector + regime-batch tests: **17 passed**.
- Full isolated repository regression: **2,127 passed, 113 subtests passed**.
- The running collector remains on its original isolated code-bearing commit; the audit snapshot and attribution refresh were performed from a separate isolated PR worktree. No collector restart was required.
- PR #746 and PR #747 remain OPEN / DRAFT / unmerged. No merge, deployment, release-pointer change, service/timer installation, or order activation occurred.
- No HES Mother, Confirmation Gate, Risk Gate, BULL, BEAR or RANGE strategy rule was changed.

## Remaining completion gates

- Continue the fixed 28-day sample until 2027-01-20 09:34 UTC; the current coverage is intentionally far below the required 95% overall / 90% per-product thresholds.
- Personal account fee tier, matched-fill realized slippage and realized funding cashflows remain unverified.
- Futures depth sweeps remain disabled pending independent validation of contract multiplier and quote-notional conversion.
- Gate.io public evidence remains ineligible to satisfy the documented Tabdeal Perpetual Futures execution-cost scope.
- Regime spread snapshots remain descriptive only and cannot qualify net performance or alter strategy decisions.
