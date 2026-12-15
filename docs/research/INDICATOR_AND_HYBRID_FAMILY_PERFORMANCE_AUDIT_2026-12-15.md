# Indicator and Hybrid Strategy Family Performance Audit — 2026-12-15

**Status: RESEARCH ONLY — no family is performance-accepted or authorized for live execution.**

## Executive result

The indicator family is running a forward-only hypothetical OHLC observer, but its current evidence does not establish an economic edge. The combined Strategy V2 family has a larger candidate/outcome journal, but its 185 attributed outcomes have **zero** verified performance-eligible results and **zero** independent OOS outcomes.

The two families must remain separate, and each indicator variant must remain separately attributable. Do not pool variants or mix historical replay, forward shadow, Strategy V2 preapproval, and performance-eligible Paper cohorts.

## 1. Evidence snapshot

Read-only VPS snapshot: **2026-12-15 13:11:45 UTC**.

- Active immutable release: a86d7a872296904c4ba66a73bcc86da5a2134be6
- Active checkout branch: feat/no-trade-counterfactual-maturity-v2
- Checkout HEAD: 30794d906e2a8ec4ea401c967c32bee1b1c08164
- Existing checkout had 1,141 dirty entries. It was not used for this work.
- hes-indicator-strategy-forward-paper.service: **active and enabled**. Preserve it; do not stop or restart it as part of this research task.
- No production files, service units, timers, journals, release pointers, or orders were changed during this audit.

### 1.1 Indicator family — current forward observer

Family: indicator_strategy, version hes-indicator-strategy-family-v1.0.0.

| Measure | Observed |
|---|---:|
| Decision records | 7,983 |
| Opened hypothetical positions | 50 |
| Resolved outcomes | 50 |
| Trend Confirmation outcomes | 31 |
| Momentum Breakout outcomes | 19 |
| Range Mean Reversion outcomes | 0 |
| LONG outcomes | 0 |
| SHORT outcomes | 50 |
| Stop losses | 37 |
| Take profits | 11 |
| Max-hold timeouts | 2 |
| Performance-eligible outcomes | 0 |
| Training-eligible labels | 0 |

All 50 resolved forward outcomes are SHORT. The observer explicitly labels them NOT_ECONOMICALLY_VALIDATED_FROM_SPOT. Gate.io Spot OHLC alone does not establish short-side borrow/margin/funding, executable fill, or venue-specific costs. The 20 bps round-trip cost in this observer is an **unverified assumption**, not measured fees and slippage.

The observer uses closed 15m setup candles, 1h/4h as-of context, the first 1m open after the 15m signal close, a 1.5 × ATR(14) stop, 3R target, stop-first same-candle resolution, and a 1,440-minute maximum hold. These are hypothetical OHLC fills, not exchange Paper fills.

The existing decision ledger has 7,983 rows and SHA-256:

e7acd84702ed0388c7cd1c6362f0f06d2d7a86f09815e824b4d0496bfdcafbb4

The outcome ledger has 50 rows and SHA-256:

4c0eeb0007653000e5a851a1e3ee122ce4448e0d4e154fa48f83b90aedd0c321

At this snapshot, those historical observer rows do not contain the new candidate/run/source/OOS identity contract; all 50 are classified as legacy-unprovenanced and cannot be retroactively assigned to a future preregistered OOS cohort. The new implementation adds these fields only to future records. It does not backfill or relabel history.

A read-only audit of the actual VPS ledgers and full sealed 1m source was run from the isolated development checkout at 13:11:45 UTC. It verified that the 1m source was readable and gap-free (**57,781** closed candles; first open 2026-11-05, latest close 2026-12-15 13:11 UTC; 45-second age at read), but found **50/50 legacy outcomes unprovenanced, 0 verified shadow-OOS observations, 0 indicator preregistrations, 0 indicator baseline events, and 0 indicator run manifests**. Its replay-evidence digest was:

a2951d0e7cdde9bfb3a4d7d001390a5177888306c7d8f47a89fa7743f31fc229

The audit was read-only; it did not append to the production Blackbox audit journal.

### 1.2 Indicator family — historical replay

Historical replay manifest SHA-256:

dcb978345a84cae88a06a422ee0c0df1ab79fe4787aba06d78eff29552100fb4

Dataset: 8,639 × 15m, 2,159 × 1h, and 539 × 4h rows. This is a previously inspected historical sample, **not** a fresh holdout.

| Variant | Candidate events | Resolved LONG trades | Wins | Losses | Win rate |
|---|---:|---:|---:|---:|---:|
| Trend Confirmation | 336 | 24 | 8 | 16 | 33.33% |
| Momentum Breakout | 65 | 19 | 6 | 13 | 31.58% |
| Range Mean Reversion | 0 | 0 | 0 | 0 | N/A |

Across the 401 historical candidate events: 231 SHORT outcomes were not economically testable from Spot, 126 were overlap-skipped, 43 were resolved LONG outcomes, and one remained pending. The 43 resolved LONG outcomes are the only scored subset in this replay.

#### Cost sensitivity — historical assumptions, not verified costs

| Variant | Round-trip assumption | Expectancy per trade | Profit factor | Compounded net return |
|---|---:|---:|---:|---:|
| Trend Confirmation | 10 bps | -0.004318% | 0.986246 | -0.166590% |
| Trend Confirmation | 20 bps | -0.104318% | 0.725936 | -2.535463% |
| Trend Confirmation | 30 bps | -0.204318% | 0.543220 | -4.850415% |
| Trend Confirmation | 50 bps | -0.404318% | 0.303662 | -9.323234% |
| Momentum Breakout | 10 bps | +0.008464% | 1.023576 | +0.093888% |
| Momentum Breakout | 20 bps | -0.091536% | 0.785844 | -1.790849% |
| Momentum Breakout | 30 bps | -0.191536% | 0.613720 | -3.641933% |
| Momentum Breakout | 50 bps | -0.391536% | 0.381157 | -7.245399% |

Momentum Breakout's 10 bps result is marginal and historical; it turns negative at 20 bps. Trend Confirmation is negative in every tested cost scenario. These results do **not** justify threshold tuning after inspection, promotion, or a profitability claim.

The learning report independently records 0 forward Paper labels eligible for training, a minimum of 100 resolved samples per variant, and TRAINING_BLOCKED_NO_ELIGIBLE_FORWARD_PAPER_LABELS. No model was trained from this evidence.

## 2. Combined Strategy V2 family

This is a distinct cohort from the indicator observer. It uses the combined Strategy V2 path, including multi-timeframe indicators, structure/confirmation, and risk controls.

The canonical Strategy V2 evaluation ledgers contain 186 outcome rows: 63 wins, 115 losses, and 8 timeouts. All are SHORT; 32 rows are marked preapproval-paper-eligible and 154 are blocked. Every row still has final_gate_decision=NO_TRADE and performance_eligible=false. This wider ledger contains unattributed rows and must not be added to the family-projection counts.

The explicit family projection contains:

| Family | Candidates | Outcomes | Wins | Losses | Timeouts | Preapproval-eligible outcomes | Performance-eligible outcomes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Trend Breakout v2.0.0 | 112 | 112 | 43 | 61 | 8 | 32 | 0 |
| Range Mean Reversion research v2.0.0 | 73 | 73 | 20 | 53 | 0 | 0 | 0 |

Range's 73-outcome projection includes 28 outcomes from legacy version hes-range-mean-reversion-research-v1.1 and 45 from hes-range-mean-reversion-v2.0.0-research. The current Blackbox audit reports 28 FAMILY_VERSION_MISMATCH rejections. Do not treat the combined 73 outcomes as one homogeneous v2.0.0 sample.

The current combined-family audit sees 185 attributed outcomes and qualifies **0**. Both families have zero verified TRAIN outcomes and zero verified independent OOS outcomes. Rejection reasons include missing gate approval, unverified execution costs/fee schedule/slippage, missing net R, missing preregistration and source-manifest hashes, incomplete provenance, unproven purged chronology, and unvalidated SHORT economics.

The live Blackbox report at 2026-12-15 13:10 UTC still contains only the two combined families (family_count 2): **185 outcomes seen, 185 rejected, 0 qualified**, with zero verified TRAIN and zero verified OOS outcomes. The tournament state is WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE; hypotheses tested: 0. The indicator audit described above is not deployed, so the live report does not yet include the third indicator-family snapshot. No family has passed performance acceptance.

## 3. Critical integration gap and implementation

The existing OOS preregistration contract and Blackbox family audit cover trend_breakout and range_mean_reversion, but not the separate indicator_strategy observer. Its three variants were not represented as independently preregistered hypotheses, and the forward observer did not emit immutable run identity, candidate-time, or OOS assignment fields.

This branch extends the existing infrastructure rather than creating a parallel journal or service:

1. OOS preregistration and matched-baseline events now support indicator_strategy with an exact strategy_variant_id. A registration for one variant cannot assign another variant.
2. The existing run-provenance helper now preserves legacy Strategy V2 v1 manifests and supports a versioned dynamic source map for the indicator observer.
3. Future indicator observer runs pin their immutable code release and append run provenance. Future opened candidates bind candidate_time, source hashes, exact variant, and the frozen TRAIN/OOS assignment.
4. The matched baseline for indicator variants is explicitly HES_NO_TRADE_ZERO_R_V1 (0R). A baseline event is appended only for a candidate assigned to OOS; it is not a trade.
5. The existing Blackbox audit reads the observer's current decision/outcome ledgers and reports each indicator variant separately. It validates run manifests, source hashes, candidate/outcome links, and chronological OOS assignment. It also reads the existing sealed Gate.io 1m candle feed, reconstructs the exact entry-to-exit candle path, recomputes its rolling hash, and independently replays stop-first OHLC exits. The existing 5,000-candle live-reader default is unchanged; full-history reading is opt-in for this audit only.
6. Indicator OHLC outcomes remain OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE. The new audit hard-codes zero performance-eligible outcomes and does not add indicator shadow observations to the Paper performance tournament or training labels.

The combined Strategy V2 family remains on the existing OOS pipeline. For a fair comparison, its preregistrations should use the same frozen zero-R no-trade benchmark source, exact family/version identity, and the same chronological window rules.

## 4. Acceptance boundaries

No strategy or variant is promoted by this change.

Before any performance claim or family promotion:

- Use a prospective, timestamped preregistration created before the TRAIN/OOS windows; never backfill historical records into OOS.
- Keep indicator hypotheses separate by strategy_variant_id; do not pool Trend Confirmation, Momentum Breakout, and Range Mean Reversion. Require at least 100 independent OOS outcomes **per variant**, both LONG and SHORT coverage, and a verified cost/economics model before considering that variant for promotion.
- Keep combined Strategy V2 families and versions separate; repair the legacy Range version attribution without rewriting historical ledgers.
- Verify venue-specific fees, spread, slippage, and (for SHORT) borrow/margin/funding economics. Spot-only short proxies cannot qualify.
- Require both-direction coverage, positive net expectancy after verified costs, controlled drawdown, robust regime coverage, exact source provenance, and independent review.
- Do not tune thresholds after seeing the frozen OOS sample. Any new hypothesis gets a new preregistration and a new holdout.
- Keep Confirmation and Risk Gate vetoes intact. NO_TRADE remains a valid result.

## 5. Safety and deployment status

This is an isolated development branch based on the existing OOS stack at PR #660. The active VPS checkout, its 1,141 dirty entries, the active release, the running indicator observer service, production journals, release pointers, timers, and execution permissions were not changed. No merge, deployment, service restart, Paper/Live authority increase, or order placement was performed.

The new indicator OOS audit becomes active only after the stacked code receives review, is merged through the project's controlled release process, and is explicitly deployed. Until then, the current live observer remains on its existing version and its existing data remains historical/research-only.
