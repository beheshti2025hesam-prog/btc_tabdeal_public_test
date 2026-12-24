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


## Latest runtime refresh — 2026-12-23 20:30 UTC

The original 28-day foreground collector is still running in its isolated worktree. No restart or second collector was created.

### Scheduled public-book coverage

A read-only audit passed, then the approved `--audit --audit-snapshot` path atomically refreshed the point-in-time audit file and evidence-manifest counters. The batch attribution processor then verified the same scheduled-journal hash and refreshed the report-only regime summary.

- Run ID: `f207a906e163895c8fb321c5567b1307a4b859a4c0c378758bac3aff4abce913`.
- Window: 2026-12-23 09:34 UTC to 2027-01-20 09:34 UTC; 60-second cadence; 40,320 expected slots per product.
- Audit snapshot: 1,318 journal events = 1,314 scheduled product-slot events + 4 manual smoke events (smoke rows excluded from coverage).
- Spot: 657 recorded slots; 630 valid timestamped observations; 13 fetch failures; 11 missed slots; 3 stale timestamps; zero invalid payloads/future timestamps.
- USDT Futures: 657 recorded slots; 638 valid timestamped observations; 8 fetch failures; 11 missed slots; zero stale/invalid/future observations.
- Overall valid coverage: 1,268 / 80,640 = **1.5724%**. Scheduled-slot coverage: 1,314 / 80,640 = **1.6295%**. State remains `IN_PROGRESS` / `INSUFFICIENT_EVIDENCE`; required 95% overall and 90% per-product thresholds are not met.
- Scheduled journal SHA-256: `6e037819401d0d5c50b4ed658038af3328b1216890640c6fa1a58620325faf52`.
- Canonical audit snapshot SHA-256: `c9cd32e58e1e62c74b69f00da176d6b5aff68ba5f9574647d6d0e3e4bbb38e6d`.
- Raw snapshot-file SHA-256: `b13d267ff97f865f0b55bc047839ed6568cf08639ddb8c75aa50681e7c2c9b3d`.
- Evidence manifest raw SHA-256 after refresh and attribution pointer update: `83e702779d699077acaff87b40f7b7ed5ae59ab24ae051da6997236ca9385970`.

### Report-only regime attribution refresh

The existing idempotent batch processor appended **468** new report-only attribution events; total attribution events are now **578**. It deduplicates by source cost-event hash and preserves the single existing attribution journal.

| Regime | Attributed Spot snapshots | Spread P50 | Spread P95 |
|---|---:|---:|---:|
| BEAR | 215 | 0.021169 bps | 0.021338 bps |
| RANGE | 362 | 0.021319 bps | 0.129420 bps |
| BULL | 0 | — | — |

- 56 valid Spot observations have no matching closed-regime snapshot and remain unattributed; no regime is guessed or backfilled.
- Regime attribution journal SHA-256: `b549ebe3a9d09fadd3c4cd985db589e8d969eb1967ad1d3ea3f9d53130a12df6`.
- Regime summary raw SHA-256: `7caed0c273d41d9e99bdd260a48e23fc7ec217b388f1ec89b509350762e1e59c`.
- Regime summary canonical SHA-256: `3b10444a99ae001aa614e63ac998dfd86ab1f477aaf89f1da6990b0aa8e4b4c5`.
- Summary source scheduled-journal SHA-256 matches the audit snapshot journal SHA above.

These are Gate.io Spot public-book spread snapshots, not realized fills, not Tabdeal Perpetual Futures costs, and not net-performance evidence. Execution-scope match remains false; candidate effect is NONE; no strategy rules changed.

### Current blockers remain

- The 28-day coverage window is still in progress and far below required coverage.
- Personal account fee rates, matched-fill realized slippage and realized funding cashflows remain unverified.
- Futures depth sweep remains disabled pending independent contract-multiplier conversion validation.
- Gate.io Spot/Futures evidence cannot satisfy the current Tabdeal Perpetual Futures execution-cost scope.


## Latest read-only runtime audit — 2026-12-23 20:49:07 UTC

The original collector process remains alive (PID \`1958227\`, original isolated worktree, \`--run-28d\`). A plain \`--audit\` was run with the shared journal lock; this was read-only and did not update the manifest, write an audit snapshot, restart the collector, or create another process.

- Audit: \`status=PASS\`, \`coverage_status=IN_PROGRESS\`, \`errors=[]\`.
- Journal events: **1,356**; latest event SHA-256: \`ff7cca1df28e1c319c3739dded6efbf666e0a61656705127664f1924b9ea0fd4\`.
- Scheduled slots recorded: **1,352 / 80,640** (1.6766%).
- Valid timestamped observations: **1,306 / 80,640** (1.6195%).

| Metric | Spot | USDT perpetual |
|---|---:|---:|
| Recorded scheduled slots | 676 | 676 |
| Valid timestamped observations | 649 | 657 |
| Valid coverage | 1.6096% | 1.6295% |
| Fetch failures | 13 | 8 |
| Missed process slots | 11 | 11 |
| Stale timestamps | 3 | 0 |
| Future timestamps | 0 | 0 |
| Invalid payloads | 0 | 0 |

Coverage remains far below the required 95% overall / 90% per-product thresholds. This is a live read-only audit point, not a canonical manifest snapshot; the prior 20:30 atomic audit snapshot remains the persisted point-in-time record. The collector continues unchanged until 2027-01-20 09:34 UTC.


## Follow-up live audit — 2026-12-24

A further read-only \`--audit\` confirms the same original collector PID \`1958227\` is still running in its original worktree with \`--run-28d\`. No restart or second collector was created.

- Audit status: \`PASS\`; \`coverage_status=IN_PROGRESS\`; errors: none.
- Journal events: **2,626**; valid timestamped observations: **2,570 / 80,640** (**3.1870%**); scheduled slots: **2,622 / 80,640** (**3.2515%**).
- Spot: 1,281 / 40,320 valid (**3.1771%**); 3 stale timestamps, 16 fetch failures, 11 missed slots.
- USDT perpetual: 1,289 / 40,320 valid (**3.1969%**); 11 fetch failures, 11 missed slots.
- No future timestamps or invalid source payloads.
- Latest event SHA-256: \`5b78a5f80ea8507b5999d40fd46f78e4bdc79712ddf6ceaea1c71dcf596b6d79\`.

The required thresholds (95% overall / 90% per product) remain unmet. This is only a read-only live audit, not a persisted audit snapshot or evidence-completion decision.


## 2026-12-24 continued collection and report-only attribution refresh

**Exact source:** PR #747 HEAD \`e1557921158a6e16ccee124c24917d51509bbf1d\`.  
**Focused tests:** collector, batch attribution and regime-context suites: **23 passed**.

### Atomic audit snapshot

At 2026-12-24 07:28:06 UTC, the existing \`--audit --audit-snapshot\` path completed with \`status=PASS\`, \`coverage_status=IN_PROGRESS\`, and no errors.

- Run ID: \`f207a906e163895c8fb321c5567b1307a4b859a4c0c378758bac3aff4abce913\`.
- Scheduled journal events: 2,630; valid timestamped observations: **2,578 / 80,640 = 3.1969%**.
- Recorded scheduled slots: **2,630 / 80,640 = 3.2614%**.
- Spot: 1,285 / 40,320 valid (**3.1875%**); 16 fetch failures, 11 missed slots, 3 stale timestamps.
- USDT perpetual: 1,293 / 40,320 valid (**3.2068%**); 11 fetch failures, 11 missed slots, no stale timestamps.
- No invalid payloads or future timestamps.
- Scheduled journal SHA-256: \`99712e9c8229c3b4fd45643ec7e243482a7043821858cc66e92ac123084cc4d5\`.
- Atomic audit snapshot canonical SHA-256: \`e97bced311f596564d2da1bef244e8446c5f12b4bf3b43090f6197636cb8478c\`.

### Existing report-only BULL/BEAR/RANGE attribution refreshed

The already-existing idempotent batch processor appended **592** new attribution events to the same append-only attribution journal. Total events are now **1,170**; the summary's valid attributed spread samples are 1,169 (one earlier source-snapshot reconfirmation event is not a spread sample).

| Regime | Attributed Spot snapshots | Spread P50 | Spread P95 |
|---|---:|---:|---:|
| BULL | 277 | 0.021175 bps | 0.021313 bps |
| BEAR | 245 | 0.021173 bps | 0.021332 bps |
| RANGE | 647 | 0.021259 bps | 0.021586 bps |

- 119 valid Spot observations have no matching closed-regime snapshot and remain unattributed; no regime was inferred or backfilled.
- Attribution journal SHA-256: \`185de74682c794b9fbccbaf30ea1c03ac9d529583fdaeac901386b542f164e21\`.
- Summary canonical SHA-256: \`24bfc8818ce6fee0a2a32c6a94761f7546c2e5aa815d9621552334215be24af7\`.
- Summary source scheduled-journal SHA-256 exactly matches the atomic audit snapshot's journal SHA above.
- Immediate second batch run appended **0** events and returned the identical attribution journal SHA, proving idempotency.
- A final read-only collector audit passed with no errors and the same journal hash.
- Original collector PID \`1958227\` remained alive in its original worktree with \`--run-28d\`; no restart or duplicate process was created.

These remain descriptive Gate.io Spot public-book spread snapshots. They are not realized fills, not Tabdeal Perpetual Futures costs, not net-performance evidence, and have no candidate effect. All execution/performance eligibility flags remain false. Required 95% overall / 90% per-product coverage remains unmet; the 28-day collection continues to 2027-01-20 09:34 UTC.
