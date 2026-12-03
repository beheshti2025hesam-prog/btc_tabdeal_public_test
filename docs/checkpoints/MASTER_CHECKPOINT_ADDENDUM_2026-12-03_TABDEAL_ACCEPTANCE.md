# HES Trade Agent — Tabdeal Final Acceptance Recheck
**Recorded:** 2026-12-03 12:25 UTC
**Priority:** Tabdeal (تبدیل) P0; Wallex (والکس) P1 only after Tabdeal acceptance
**Status:** TABDEAL_ACCEPTANCE_NOT_MET / PAPER-ONLY / EXECUTION_DISABLED

## Current live read-only evidence
- Fresh signed-GET-only snapshot completed successfully at 2026-12-03T12:21:46Z.
- Account, all-symbol position-risk and balance reads returned OK. This does not prove the exchange-side API key permission scope is read-only.
- Exact symbol BTC_USDT leverage GET returned current leverage 100. Compact alias BTCUSDT failed with API code 1208. The observed 100 is the current setting, not a maximum-leverage guarantee and not approval to trade. User's requested 15x–20x band is not satisfied by this observation. No leverage mutation was sent.
- Public exchangeInfo confirms BTC_USDT is TRADING, BTC/USDT, pricePrecision=1 and quantityPrecision=5. No tickSize, stepSize, minimum quantity or minimum notional filters were present in the returned contract object; these remain UNKNOWN.
- Historical fee observation: 6 fills (1 maker, 5 taker), weighted historical commission 10 bps; 9 income rows. This is not a prospective fee schedule or verified account tier. fromId is currently unused by the endpoint.
- startTime + endTime userTrades/income probes produced HTTP 500 / API code 1000 in both 30-day and 1-day tests. The snapshot runner was reverted to its prior endTime-only capped query; history completeness remains UNKNOWN. No speculative pagination is used.
- Endpoint alias behavior remains endpoint-specific. No automatic BTCUSDT/BTC_USDT rewrite is enabled.

## Safe instrumentation change
- The existing one-shot snapshot runner now stores only an allowlist of non-secret leverage fields (symbol, leverage, and selected contract metadata). It never persists the raw private leverage response.
- Snapshot file: /var/lib/hes-tabdeal-readonly/tabdeal_private_readonly_snapshot.json, mode 0600, owned by hes-tabdeal-reader.
- Snapshot SHA-256: 2f9d07e7332a9b15ec03246ff90ee4954d445e14a3e682664658eabdc0458590.
- Runner SHA-256: 61d086c7412ba7aabf22b66f5ead3bdc31c8013514b5f9722977729b73301c6b.
- Raw balance amounts, raw fills, raw income and credentials are not persisted. No write endpoint was called.

## Validation
- Focused working-checkout regression: 111 passed.
- Focused active immutable release regression: 111 passed.
- git diff --check: PASS.
- PR #570 exact head 8f54568f77268ecc84a13459e510d9edc2845e7d: 33/33 GitHub Actions workflows successful.
- PR #570 remains Draft, open and mergeable; no independent review is recorded. Do not mark accepted or merge on test success alone.

## Acceptance blockers still open
1. Exchange-side API key permission scope: UNKNOWN.
2. Current leverage observed at 100; requested 15x–20x not verified. Maximum leverage/brackets/maintenance tiers remain UNKNOWN.
3. Tick size, quantity step, minimum quantity and minimum notional: UNKNOWN.
4. Margin mode and position mode semantics: UNKNOWN.
5. Mark-price rules, maintenance margin and liquidation formula: UNKNOWN.
6. Funding schedule/history and prospective fee schedule/tier: UNKNOWN.
7. SL/TP trigger persistence, working type and stop failure semantics: UNKNOWN.
8. Complete order/fill/position lifecycle and recovery reconciliation: not proven.
9. Independent human review for PR #570: outstanding.

## Venue ordering and safety
- Tabdeal remains the primary execution venue; Wallex remains secondary and is NOT to begin until Tabdeal acceptance gates pass.
- Gate.io public Spot BTC_USDT remains the sole authoritative market-analysis/candle/chart source.
- Execution remains disabled; no real orders, cancellations, leverage changes, transfers, SL/TP changes or position closes occurred.
- Preserve all current settings. Do not change the observed 100x leverage to 15x–20x without separate explicit owner authorization.
- Do not infer event identity, ordering, contiguity or gap detection from Tabdeal trade.sequence; it remains opaque metadata under the supplied exchange-sequence contract.

## Next acceptance work
Obtain authoritative Tabdeal evidence for permission scope, leverage maximum/brackets, instrument filters, margin/position modes, funding, mark/liquidation and SL/TP semantics; then complete paper-only order lifecycle/reconciliation fixtures and independent review. Keep Wallex gated behind the Tabdeal acceptance result.
