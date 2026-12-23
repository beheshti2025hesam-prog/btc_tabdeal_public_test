# Gate.io Cost Evidence Runtime Checkpoint — 2026-12-23

**Status:** bounded 28-day collection RUNNING; research-only
**Run ID:** f207a906e163895c8fb321c5567b1307a4b859a4c0c378758bac3aff4abce913
**Window:** 2026-12-23 09:34:00 UTC → 2027-01-20 09:34:00 UTC
**Cadence:** 60 seconds
**Expected:** 40,320 slots per product; 80,640 total

## Current VPS audit snapshot

The latest independent audit returned status=PASS, coverage_status=IN_PROGRESS, with no chain, raw-response, report-archive, execution-flag or duplicate-slot errors.

| Metric | Spot | USDT perpetual |
|---|---:|---:|
| Scheduled slots recorded | 10 | 10 |
| Valid timestamped book observations | 3 | 3 |
| Explicit missed slots | 7 | 7 |
| Expected slots | 40,320 | 40,320 |

- Total scheduled events: 20.
- Manual smoke events: 4 (2 per product); excluded from both numerator and denominator.
- Overall valid-observation coverage at this snapshot: 6 / 80,640 = 0.0074%.
- Coverage is intentionally IN_PROGRESS; this is an early runtime checkpoint, not a completed coverage claim.
- Missed slots caused by the initial manifest/audit corrections are retained as explicit missed events. They are not backfilled or hidden.

## Regime-source capture

The collector now archives the exact HES strategy-evaluator report for eligible Spot samples and stores its SHA-256 reference plus the compact 15m regime snapshot inside the cost event before the event is hash-chained.

- One actual sample has a valid prior closed 15m RANGE snapshot.
- One Futures sample is correctly marked ANALYSIS_SCOPE_MISMATCH; Futures book evidence is not assigned the Spot strategy regime.
- Earlier observations captured before the regime-source feature was added remain without a regime snapshot; they are not retroactively relabelled.
- BULL and BEAR mappings are covered by unit tests, but no real BULL or BEAR samples have yet been observed.
- Regime age is measured from the closed 15m candle timestamp, not from report generation time. Reports generated after the book timestamp, future candle closes, and reports/candles older than 15 minutes are rejected.
- Mapping remains UPTREND → BULL, DOWNTREND → BEAR, RANGE → RANGE. No family rules or Mother/Confirmation/Risk authority changes.

## Manifest correction and integrity

The first startup exposed a filename collision: the scheduled run metadata and evidence inventory both targeted manifest.json. The run manifest was preserved as scheduled_run_manifest.json, and the evidence inventory was reconstructed with an explicit recovery note. The code now keeps these files separate and has a regression test preventing recurrence.

- Evidence manifest SHA-256: 628c3b1f7f6dfbea98644c1d7320a1ccd3ceac0f886e653145e0e81ba6d9368e
- Scheduled run manifest SHA-256: 95e29afc9e2e8abaf55b5b3df40e1319332402ec29c1dfef571ddb138c216c49
- Scheduled journal SHA-256: d9904336a7726d20450d43c97805d24e5f17bea2ee088de53917b0b5b4e0bfd5
- Bootstrap journal SHA-256: 5c91c553e69dc6da86c44f2844b067fbe5ca9494b8e5ef2fa0660077406bf378
- Regime attribution journal SHA-256: f550bd073bbe83b9cece8d642acb7e8eda20b30ccecd8f23c35be2524a8f442c

All evidence-root files and journals use mode 0600; evidence root uses mode 0700. Raw response and archived regime-report hashes are checked by the independent audit.

## Validation

- Focused collector + regime tests: 19 passed.
- Full repository regression: 2,123 passed, 113 subtests passed.
- GitHub PR #747 workflows on code head 980847b4287611685ffa3f38135d5f0a81b60ec9: full repository regression, native dashboard path and browser render smoke all passed.
- PR #746 exact-head GitHub workflows: all three passed.
- The collector runs from an isolated PR worktree. No active HES release pointer was changed; no systemd service/timer was installed or enabled.
- Execution and order placement remain false. No authenticated account endpoint or private account data was used.

## Remaining completion gate

The runtime section is implemented and the bounded collection is running. Final cost distributions and final time-coverage acceptance cannot be claimed until the fixed window ends and the independent audit verifies the 95% overall and 90% per-product valid-observation thresholds. Personal fees, matched-fill realized slippage, and realized funding cashflows remain unverified. Gate.io evidence remains ineligible to satisfy the documented Tabdeal Perpetual Futures execution-cost scope.
