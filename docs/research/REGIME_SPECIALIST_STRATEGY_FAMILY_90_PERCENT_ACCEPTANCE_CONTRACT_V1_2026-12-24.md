# Regime-Specialist Strategy Family — 90% Net Win-Rate Acceptance Contract v1

**Recorded:** 2026-12-24  
**Status:** Research-only acceptance contract; no family or strategy is accepted by this document.  
**Parent architecture:** SDE Autonomous Strategy Discovery & Evolution v1 (PR #748).  
**Purpose:** Turn the owner's long-term >90% win-rate objective into a falsifiable, per-regime evidence gate without weakening capital protection or statistical integrity.

## 1. Product objective

Build one coordinated family of specialist strategies that can identify and exploit genuinely different market states:

- **BULL:** a long-biased trend/continuation specialist.
- **BEAR:** a short-biased trend/continuation specialist, but only on a venue/product where short execution is actually supported and costs are verified.
- **RANGE:** a mean-reversion / range-boundary specialist.
- **TRANSITION / HIGH_VOL / UNKNOWN:** a defensive state specialist. Its default action may be NO_TRADE; it must not force a directional trade merely to claim market coverage.

The family is coordinated by Mother. Specialist strategies may generate independent, evidence-backed candidates, but they do not choose their own final authority. Every candidate remains subject to central Mother arbitration, candidate-bound Confirmation, News veto, Risk Gate and human approval boundaries. No strategy, indicator, optimizer or Blackbox path may bypass these controls.

The goal is not to make every strategy trade in every regime. The goal is that every trade-eligible regime has at least one independently qualified specialist, while ambiguous or hostile states are handled safely and transparently.

## 2. Definition of the win-rate target

The target is **strictly greater than 90% net win rate in each independently evaluated trade-eligible regime**, not merely 90% pooled across the family.

For each specialist and regime, all of the following are required:

1. At least **100 independent, resolved opportunity events** after overlap/episode deduplication. Repeated stride windows, repeated entries from one underlying move, and correlated variants do not inflate the denominator.
2. At least **90 calendar days of prospective, untouched evidence** for the relevant strategy version and regime. Historical development/exploratory results do not substitute for this forward evidence.
3. Observed **net** win rate >90% after verified venue fees, spread, slippage and (where applicable) funding/borrow costs.
4. The **95% Wilson lower confidence bound is also >90%** on the untouched evaluation set.

   At exactly 100 independent resolved events, the ordinary two-sided 95% Wilson lower bound first exceeds 90% at **96 wins out of 100** (96%). The 100-event rule is only a minimum floor; family-wise correction, dependence-aware uncertainty or wider intervals may require materially more events.
5. Positive net expectancy, net profit factor >1, and all preregistered drawdown, tail-loss, turnover and exposure limits pass.
6. Results remain credible across chronological subperiods and are not dependent on one symbol, one month, one direction, one volatility pocket or one narrow parameter setting.
7. Multiple-testing/family-wise correction passes, with every hypothesis and material variant charged to the frozen test budget.
8. The result is independently reproducible from immutable source data, code, configuration, event Journal and cost evidence hashes.

A pooled family win rate cannot compensate for a failed BULL, BEAR or RANGE specialist. A strategy may not be promoted by excluding a losing regime after seeing its outcomes.

### Independence and denominator rules

- The denominator consists only of independently deduplicated, resolved, eligible trade events under a preregistered execution contract.
- Open, unresolved, censored, rejected, data-excluded, venue-ineligible and NO_TRADE records remain visible in their own categories; they are not silently dropped or reclassified as wins.
- Spot-only short simulations are not executable short outcomes. BEAR performance must use a supported short venue/product and its actual execution/cost semantics.
- Every candidate, rejection, NO_TRADE, gate decision, entry, exit, overlap exclusion and censor reason must be reconstructable in the canonical Journal.
- A win-rate target is not a substitute for expectancy or risk. Tiny wins paired with rare catastrophic losses fail the hard risk/expectancy gates even if raw WR is high.

## 3. Regime coverage and fallback policy

| Market state | Specialist responsibility | Qualification |
|---|---|---|
| BULL | Long trend/continuation and breakout structures | Full per-regime 90% net-WR evidence gate |
| BEAR | Executable short trend/continuation or defensive inverse structure | Full per-regime gate, with supported instrument and verified short costs |
| RANGE | Mean reversion, failed-breakout and boundary-reclaim structures | Full per-regime gate |
| TRANSITION / HIGH_VOL | Detect unstable hand-off, volatility shock and regime disagreement | No forced trade; demonstrate safe abstention and bounded false-positive rate |
| UNKNOWN / DATA_DEGRADED | Preserve capital and data integrity | Fail closed to NO_TRADE; never count as a strategy win |

A transition specialist may eventually trade only if a distinct, preregistered mechanism demonstrates independent edge and passes the same evidence bar. Until then, its measurable objective is correct abstention, not artificial win rate.

Regime labels must be causal and frozen at decision time using only data available at that timestamp. The regime classifier is evaluated separately from the specialist strategy. No outcome, future candle, exit result or post-trade feature may influence the regime label.

Regime uncertainty is recorded explicitly. If two classifiers disagree or confidence is below the preregistered floor, route to TRANSITION/UNKNOWN rather than silently selecting the more profitable label.

## 4. Family architecture and strategy roles

The family is a portfolio of independent specialist hypotheses, not a single strategy with a large pile of conditional filters.

- **Trend family:** trend continuation, pullback continuation and structurally confirmed breakout mechanisms. Evaluate LONG and SHORT separately; do not assume one side's edge transfers to the other.
- **Range family:** boundary rejection, failed breakout, reclaim and mean-reversion mechanisms. Keep independent candidate generation separate from Trend routing and indicator routing.
- **Indicator family:** indicators may form an independent hypothesis only when their own frozen predicates generate the candidate. A Trend router veto must not erase a valid independent Indicator candidate; contextual regime evidence is retained separately.
- **Combined-with-Indicator family:** combination must prove incremental value over each parent component using paired, preregistered ablations. It is not accepted merely because its pooled WR is higher on a small sample.
- **Future specialist families:** volatility expansion/contraction, liquidity/flow or other mechanisms may be added only after source semantics, venue compatibility and independent novelty review pass.

Each family must expose its own candidate funnel and evidence: eligible windows, NO_TRADE, gate rejections by reason, unique episodes, candidates, executable entries, resolved exits, costs, and regime labels. Family independence tests must prove that one specialist's failure does not suppress another specialist's candidate.

Mother alone arbitrates among candidates. Confirmation, News veto and Risk Gate remain central and non-bypassable. The optimizer cannot change Mother or risk policy.

## 5. Existing evidence inventory — do not overstate readiness

This is a status inventory, not a ranking and not permission to promote:

| Track | Current evidence | Current decision |
|---|---|---|
| SDE Wave02 BULL | Development result does not replicate in 2024 exploratory split; all six cohorts remain below 100 resolved outcomes | Not accepted |
| SDE Wave02 BEAR | 3/3 exploratory wins, but severely underpowered and below minimum sample | Not accepted |
| SDE Wave02 RANGE | Negative in both development and exploratory splits | Not accepted |
| Range v2 (15m) | Six unique candidates across 70,176 windows; four Spot-ineligible shorts; two eligible longs both stopped at -1R | Not accepted; funnel/gate root cause remains research |
| ER64-only Range hypothesis | Eight replayed long entries: six STOP, two TARGET; gross total -1.5391R | Rejected/not promoted; frozen policy unchanged |
| DST-01 cross-symbol transfer | 898 resolved events; assumed-32bp pooled mean net R +0.24783 and PF 1.33794, but month-block 95% CI [-0.21544,+0.83231] crosses zero | INSUFFICIENT_EVIDENCE_OR_REJECT |
| Indicator ADX/ER/RVOL filters | 2021–2023 / 2024 adequately sampled cohorts remained ~22.9%–30.3% net WR, negative net expectancy and PF <1; ADX≥30 development gain did not replicate | Rejected; no more threshold-only sweeps |
| Indicator exit geometry | Ten scenarios; best 2024 WR 47.5% Trend / 45.2% Momentum at 1R, but all adequately sampled scenarios remained net-negative with PF <1 | Rejected; no more isolated stop/target geometry sweeps |
| 1h Trend + 15m pullback/reclaim | 2023: N=1,518, 28.7% net WR, -0.252R, PF 0.701; 2024: N=450, 30.4%, -0.282R, PF 0.656 | Research candidate rejected for negative expectancy; no parameter tuning |
| Indicator / Combined Indicator | Independent routing defect was identified and a fix proposed in PR #735; Indicator Trend Confirmation and Momentum also share 939 identical candidate timestamps. Combined-with-Indicator lacks historical News-complete adapter/provenance. | Requires family-specific replay, episode deduplication and paired ablation; Combined stays blocked |
| Gate.io cost evidence | Public-book collector PR #747 remains IN_PROGRESS; latest recorded valid observation coverage ~3.20%; Gate.io public data is not the target Tabdeal Perpetual Futures execution evidence | Costs not verified |

No current strategy family is demonstrated to meet the per-regime >90% net-WR gate. This is the honest baseline. The objective remains a research target, not a performance promise.

## 6. Work sequence — evidence before tuning

### P0 — Make regime and family evidence comparable

1. Reuse the canonical SDE/Blackbox shared replay and append-only Journal. Do not build another backtester, queue, event ledger or scheduler.
2. Audit regime label parity, feature availability, warm-up, candle close boundaries and source hashes across the Trend, Range, Indicator and Combined-with-Indicator adapters.
3. Establish one canonical episode/opportunity identity so stride-1 windows, repeated triggers and correlated variants cannot multiply-count the same market move.
4. Require the complete funnel for every family and every regime, including all NO_TRADE and independent gate-rejection reasons.
5. Bind every outcome to the exact executable venue/product. Mark Spot-ineligible shorts as data/venue excluded, never as realized P&L.

### P1 — Diagnose opportunity generation without loosening thresholds

1. Trend: investigate failed entries and structural confirmation quality.
2. Momentum/breakout: investigate false breakouts and post-breakout adverse excursion.
3. Range: continue the preregistered CHOP/ER/ADX/Sweep-Reclaim root-cause analysis; do not promote ER64 or loosen frozen thresholds.
4. Indicator: prove independent candidate generation and candidate-bound confirmation; measure each indicator separately.
5. Combined-with-Indicator: run paired ablations against both parents, charging all variants to the multiple-testing budget.
6. For every eligible episode, record MFE/MAE, time-to-resolution, stop/target ambiguity and costs, including episodes that never become trades.

### P2 — Establish costs and independent evaluation

1. Complete target-venue/product-specific fee, spread, matched-fill slippage and funding evidence. Gate.io Spot/USDT-Futures public-book observations cannot stand in for Tabdeal Perpetual Futures account-specific costs.
2. Freeze the hypothesis, regime classifier, execution rules, cost model, data manifest and analysis plan before independent evaluation.
3. Use development folds for discovery only; use exploratory data only with its already-consumed label; keep the 2025 Wave02 dataset sealed and unread unless separately authorized.
4. Collect at least 90 days and 100 independent resolved events **per regime** prospectively before any >90% claim.
5. Report uncertainty, all losing periods, all symbols, all rejected events and all test-family corrections.

### P3 — Family qualification and Mother integration

1. Qualify BULL, BEAR and RANGE specialists separately. If one fails, the family is not fully qualified for that state.
2. Verify TRANSITION/UNKNOWN abstention and data-degraded fail-closed behavior.
3. Test simultaneous candidates from multiple families on the same frozen market snapshot; Mother must arbitrate centrally and the Risk Gate must remain authoritative.
4. Only after independent statistical and cost qualification may a separate owner-approved Paper evaluation be proposed. Research acceptance does not itself enable Paper or Live execution.

## 7. Non-negotiable safety constraints

- No threshold loosening, post-hoc regime relabeling, symbol/month cherry-picking, loss removal, denominator changes or holdout reuse.
- No reading or hashing the sealed 2025 Wave02 dataset without separate explicit authorization and revised preregistration.
- No promotion from historical replay, FAMILY_RESEARCH, assumed costs or a green CI result alone.
- No Mother, Confirmation, News veto or Risk Gate bypass or policy mutation.
- No merge, deployment, service restart, Paper/Live activation, private-account API call, order or capital mutation is authorized by this contract.
- Preserve current dashboard capabilities and existing family implementations; add evidence and specialist routing without removing working sections or reverting UI.

## 8. Immediate next engineering action

Perform the read-only source-to-contract gap audit on the existing Trend, Range, Indicator and Combined-with-Indicator adapters and their Journals, reusing PRs #735, #739, #740 and #750. Produce a per-family/per-regime matrix of data parity, candidate funnel, unique episodes, executable eligibility, resolved outcomes, MFE/MAE, costs, and missing evidence. Then implement only the highest-impact missing contract or test in the existing research branch. Do not tune a threshold until the audit proves the funnel is correctly measured.
