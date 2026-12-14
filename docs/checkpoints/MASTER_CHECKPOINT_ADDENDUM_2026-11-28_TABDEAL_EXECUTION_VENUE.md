# HES Trade Agent — Tabdeal execution venue clarification
**Recorded:** 2026-11-28
**Decision source:** User explicitly selected Tabdeal and requested Futures/leveraged trading at 15x–20x.

## Accepted configuration
- Intended execution venue: **Tabdeal (تبدیل)**.
- Requested product: Tabdeal FAPI / Futures-Margin product, exact account-facing product name still to be verified.
- Requested leverage band: **15x–20x**.
- Direction: LONG and SHORT.
- Analysis data: Gate.io public Spot BTC_USDT remains canonical and unchanged.
- Tabdeal is execution/order/position/accounting only; it does not replace Gate.io candles, chart, indicators or structure.

## Critical verification — leverage is not yet confirmed
The official Tabdeal FAPI contract audit dated 2026-11-04 records:
- FAPI public endpoints and BTC_USDT public symbol are documented and were successfully probed.
- Private leverage GET/POST and positionRisk are marked TRADE; the docs do not document a distinct read-only private scope.
- Leverage POST documents minimum 1 but does not publish a maximum.
- Per-symbol leverage brackets, maintenance-margin tiers and liquidation formula are not published in the reviewed FAPI documentation.
- Funding-rate endpoint/income type is not documented in the reviewed FAPI section.
- LIMIT/MARKET order types only; reduceOnly unsupported; position SL/TP trigger persistence and behavior are not guaranteed by the reviewed docs.
- Authenticated private symbol alias is unresolved.

Thus **15x–20x = USER REQUESTED / NOT VERIFIED**. Do not assume that 15x or 20x is available for BTC_USDT or this account; do not hardcode it or send a leverage-setting request.

## Cost and validation consequences
The real-cost model must separately verify:
1. Actual account maker/taker fee tier and fees on fills.
2. Financing/renewal/funding charge amount, schedule and account ledger representation.
3. Spread and slippage from execution-book / fill reconciliation.
4. Contract quantity precision, tick/step/min-notional and notional calculations.
5. Mark price, liquidation price, margin mode, maintenance margin and leverage bracket.
6. SHORT economics, borrow/financing/settlement and realized PnL.
7. SL/TP trigger behavior, persistence and safe close semantics.

Do not use Gate.io Spot fees or third-party fee tables as a substitute for Tabdeal FAPI execution costs. Missing values remain UNKNOWN and block net-performance eligibility and independent OOS acceptance.

## Safety / next steps
- Reuse the existing Tabdeal FAPI adapter, fee-reconciliation, book-cost and derivatives-simulator code/tests; no duplicate exchange implementation.
- Keep execution read-only / paper-only until the account/product contract and costs are evidenced.
- No private key creation, credential collection, leverage change, order placement, service restart or production release is authorized by this clarification.
- Position risk must be determined from stop-loss/account-risk budget. 15x–20x is a requested leverage band, not permission to increase risk or a default.
- Update the cost/reconciliation tests and paper simulator to consume actual Tabdeal fee/financing/precision/mark/liquidation evidence before any independent OOS cohort is declared valid.

## Source of truth
See `docs/research/TABDEAL_FAPI_CONTRACT_AUDIT_2026-11-04.md` for the detailed official-doc/SDK/API audit. Its findings remain subject to a fresh primary-source review before any execution integration.
