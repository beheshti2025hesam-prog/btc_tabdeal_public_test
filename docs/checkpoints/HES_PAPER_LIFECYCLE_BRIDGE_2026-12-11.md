# HES Paper Lifecycle Bridge V1 — 2026-12-11

## Purpose
Deliver an isolated, restart-safe Paper lifecycle vertical slice over the existing next-bar fill engine and append-only Paper position ledger. The bridge is deliberately not wired into the active evaluator or active RiskGate decision path.

## Reused components
- `PaperNextBarFillEngineV1`: existing candidate eligibility, next 15m bar open fill, adverse entry slippage, net-RR and sizing checks, conservative exit costs, stop-first OHLC handling, and deterministic open/close event IDs.
- `PaperPositionLedgerV1`: append-only explicit Paper open/close events and deterministic replay.
- `RiskCheck`, `RiskGateV1`, and `RiskPolicyV1`: existing eight-check contract; the bridge supplies only the `portfolio_exposure` check.

## Lifecycle contract
1. Candidate source, symbol, and timeframe must exactly match the configured Paper risk scope. Candidate time must be at/after an explicit activation watermark; older candidates are rejected and never backfilled.
2. Only closed, identity-matching 15m bars are accepted. The first bar must open at candidate close time (0–1 second convention); subsequent bars must be in chronological order with 900-second open-time spacing and 899/900-second inclusive/exclusive duration.
3. The fill engine creates a position only at the next bar open with adverse entry slippage. The same entry candle is immediately evaluated for stop/target/timeout; same-candle stop+target uses conservative stop-first handling.
4. Later contiguous closed candles are evaluated until a deterministic close event or the latest available candle.
5. The complete contiguous bar suffix from the entry candle is replayed on restart. Existing open events resume; existing close events return `ALREADY_RESOLVED`; event IDs and source candidate IDs prevent duplicate lifecycle writes.
6. Reused candidate IDs are checked against original symbol, timeframe, direction, stop, target, and activation-time geometry. Mismatches are blocked as `CANDIDATE_ID_COLLISION`.
7. Bridge operations are serialized across processes by the dedicated sidecar lock `paper_positions.jsonl.lifecycle.lock`. Direct ledger writers must not race the bridge. The ledger's own lock remains separate for atomic append operations.
8. Data gaps after a fill leave the position explicitly open and return `BLOCKED`; they cannot be presented as current passing portfolio evidence.

## RiskGate evidence
`build_portfolio_exposure_check` maps a verified `PaperPortfolioSnapshot` into `RiskCheck(name="portfolio_exposure")`:
- `PASS`: snapshot is VERIFIED, lifecycle is current, market-data timestamp is present and no more than 900 seconds old (and not future), equity is positive, and stop-risk/gross exposure remain within configured caps.
- `FAIL`: verified snapshot exceeds a configured portfolio cap.
- `UNKNOWN`: missing/corrupt snapshot, missing/future/stale timestamp, blocked/gapped lifecycle, or invalid evidence.

The resulting check is consumed by the existing RiskGate/RiskPolicy contract. This proves the adapter path in tests; it does not mean the active evaluator currently supplies the snapshot.

## Safety and non-goals
- Paper simulation only. Live execution and order placement remain disabled.
- Maximum one open Paper position remains the configured policy.
- No exchange account balance, real account equity, or live fee tier is inferred.
- Existing theoretical candidate/outcome records are not converted or relabeled as actual fills.
- No active evaluator wiring, production checkout, release pointer, VPS service/timer, merge, or deployment is changed.
- PR chain remains #613 → #614 → #615 → #616, all Draft/HOLD and unmerged.

## Validation
- TDD: the bridge API was first exercised by a failing exact-head full-repository run because the module did not exist. Additional failing tests exposed missing market-data freshness enforcement, closed-candidate replay behavior, and closed candidate-ID collision handling; each was corrected with targeted regression coverage.
- Exact-head full-suite and Dashboard/Browser workflow results are recorded in PR #616 after the final candidate head completes.
- Remaining release gate: independent review and controlled integration into the active evaluator/RiskGate, with a non-retroactive activation watermark and actual-fill-only performance metrics.

## Final exact-head validation
- Branch head: `e177f1ab9af70da32c9dc901c726d797edee37a5`.
- Full repository regression: **1,868 passed, 106 subtests passed**.
- Dashboard Single Path: success.
- Browser Render Smoke: success.
- Pull request: #616, OPEN/DRAFT/HOLD, unmerged. Dependency chain remains #613 → #614 → #615 → #616.
