# Precision Entry — Independent Forward OOS Preregistration v1

Status: **PREPARATION ONLY / NOT STARTED / RESEARCH-ONLY / NO PAPER ACTIVATION / NO LIVE EXECUTION**

This is a Precision-specific preregistration. It is not a performance report and does not authorize activation, deployment, or trading.

## 1. Why a separate lock is required

The existing `research/forward_oos_lock_v1.md` locks a different population and unit: `data/trades.csv`, an 800/400/400 rolling protocol, eight folds, and a gross threshold of 14 bps. It must not be relabelled or repurposed as Precision Entry OOS.

Precision Entry acceptance is a separate cohort: `PRECISION_ENTRY_PAPER_ELIGIBLE`. Its acceptance contract currently requires at least 100 valid resolved closed trades, verified costs, and independent OOS evidence. Candle count is not trade count and cannot satisfy the 100-trade requirement.

## 2. Source inventory already checked (metadata only)

Authoritative market-analysis source remains Gate.io public Spot `BTC_USDT`, 1m closed candles. The inventory below is a capacity/continuity check only; no signals or outcomes were evaluated.

- Sealed segment: 27,272 rows, 2026-11-05 10:10 UTC through 2026-11-24 08:41 UTC; source SHA-256 `b46cc60396646817d49ba8982c6cfe399eba4ff9558a5c32cd6ff204943d0611`.
- Active JSONL: 26,206 rows, 2026-11-24 08:42 UTC through 2026-12-12 13:27 UTC; content SHA-256 `15156d873f41ec0c2f3984a406b704978aeffaddbee473601286edac0def332c`.
- Combined inventory: 53,478 unique 1m timestamps, strictly increasing after chronological ordering, with no duplicate timestamps and no interval other than 60 seconds across the boundary.

These records predate this preregistration. They are historical development/monitoring data, **not** independent OOS for a strategy frozen now. They must not be counted toward future OOS outcomes.

## 3. Freeze prerequisites — all required before the OOS clock starts

1. Freeze the exact strategy implementation commit, runtime release identity, parameters, indicator definitions, regime rules, entry/exit rules, risk limits, daily signal cap, and decision-gate semantics.
2. Freeze the immutable 15m setup contract and exact 1m candidate-to-setup linkage rules. Any missing, ambiguous, digest-mismatched, or unverifiable link is excluded from the eligible cohort and reported separately; it is never repaired by inference.
3. Freeze the execution venue, product (Spot or derivatives), symbol, account fee tier, maker/taker assumptions, order type, and position/notional assumptions.
4. Freeze a verified cost model. It must distinguish entry and exit fees, maker/taker treatment, quote/base/third-asset commissions, and slippage. For derivatives, include applicable funding/financing and other product-specific charges; do not apply them to Spot. If any material cost is unknown, status remains `MISSING` and the OOS clock does not start.
5. Freeze the fill convention. A closed signal candle is not an execution fill. The selected next-bar/market-fill model, price source, spread/impact treatment, and timestamp semantics must be explicit and tested.
6. Hash all frozen inputs and store a signed/immutable manifest before the first eligible OOS event.

The existing Tabdeal Futures fee parser at `core/paper/tabdeal_fapi_fee_reconciliation_v1.py` is a historical-observation tool only. Its own output says it cannot verify future fee tiers; it does not establish a Spot fee schedule and does not measure slippage. Its passing unit tests do not make a fee model verified.

## 4. OOS boundary

- Boundary timestamp: **NOT SET**.
- The boundary is assigned only after prerequisites 1–6 pass and the complete freeze manifest is committed.
- Eligible observations must have event timestamps strictly greater than the recorded boundary.
- No candle, candidate, setup, event, or outcome at or before the boundary may enter the OOS cohort.
- The current historical candle inventory above must not be reused as OOS.
- If the code, parameters, cost assumptions, or fill model change after the boundary, the current OOS cohort is invalidated for that new version. Do not silently roll the boundary forward or splice cohorts.

## 5. Eligible observation and outcome definition

One eligible observation is one unique actionable Precision candidate with:

- a valid immutable 15m setup context;
- exact, unambiguous candidate/event/setup identifiers and hashes;
- causal 1m inputs available at decision time;
- a valid risk-gate result;
- a fill determined only by the frozen fill convention after the decision;
- a fully resolved closed outcome with complete gross PnL and itemized costs.

NO TRADE decisions remain in the decision journal and are evaluated separately for avoided-loss/missed-opportunity analysis. They are not silently converted into trades or removed from the decision-quality record.

The minimum acceptance sample remains **100 valid resolved closed trades**, inherited from the existing Precision acceptance contract. This is a minimum evidence floor, not a promise of statistical certainty or a pass condition by itself.

## 6. Blind evaluation procedure

1. Collect post-boundary observations using the frozen code/config only. No outcome-driven strategy changes.
2. Preserve raw source payloads, event/receive timestamps, collector identity, source hashes, and append-only journal lineage.
3. Validate source continuity, uniqueness, ordering, single-writer lineage, candle closure, no look-ahead, and all candidate/setup/outcome links.
4. Reconcile every fee and cost row against the frozen cost model. Missing/unpriced commissions or unmeasured material slippage make the affected outcome ineligible and remain visible in exclusions.
5. Before opening aggregate outcomes, freeze and hash the complete OOS input bundle and evaluator version.
6. Run the independent evaluator once against the frozen bundle. Publish all eligible and excluded counts, exclusion reasons, gross/net results, fees, slippage, drawdown, expectancy, profit factor, direction/regime splits, and concentration diagnostics.
7. Keep the full decision journal, including NO TRADE decisions, so avoided losses and missed opportunities can be audited independently.

No tuning, winner reselection, threshold changes, selective deletion, backfilling, manual outcome edits, or post-hoc cohort changes are allowed.

## 7. Fail-closed rules

OOS remains `NOT_STARTED` if any freeze prerequisite is missing. The evaluator must return `NOT_MET` or `INSUFFICIENT_EVIDENCE` for incomplete, ambiguous, or unpriced evidence. A candle count, a backtest, an in-sample result, the generic 8-fold OOS lock, or a historical fee parser report cannot substitute for independent Precision outcomes.

This lock does not authorize Paper lifecycle activation, order placement, live execution, or production release changes.

## 8. Current blockers

- Execution product and fee tier are not yet frozen.
- Verified fee schedule and slippage measurement are missing.
- Precision's historical candidate/setup mismatch remains fail-closed.
- The current Precision ledger has four gross-loss outcomes but zero valid resolved closed trades under the acceptance contract.
- No post-freeze OOS boundary or eligible outcomes exist yet.

**Current verdict: PREPARATION ONLY — OOS NOT STARTED — ACCEPTANCE NOT MET.**

## 9. Exact fields required by the existing Precision acceptance reader

The evaluator already enforces the following OOS report contract; the future independent evaluator must emit these fields rather than inventing a parallel schema:

- `evaluation_window_utc.start` and `evaluation_window_utc.end`, both timezone-aware and end strictly after start;
- integer `wins`, `losses`, `breakevens`, and `timeouts`, with wins + losses + breakevens equal to `resolved_closed_trade_count`;
- non-empty `long_short_split` and `regime_split`;
- finite `net_expectancy_after_costs`, `profit_factor_after_costs`, and `maximum_drawdown`;
- `fee_and_slippage_model.status = VERIFIED`, with its `evidence_sha256` exactly matching the verified cost model;
- `out_of_sample_results.status = PASS`, and its resolved count and win rate consistent with the top-level report;
- a canonical `report_sha256` that validates after excluding the hash field itself, plus a valid `evidence_sha256`.

The acceptance reader also rejects a profit factor at or below 1, non-positive net expectancy, incomplete provenance, or inconsistent metrics. These are existing acceptance checks, not new thresholds introduced by this preregistration.
