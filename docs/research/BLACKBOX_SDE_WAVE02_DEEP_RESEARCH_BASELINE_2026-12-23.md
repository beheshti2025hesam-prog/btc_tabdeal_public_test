# Black Box / SDE Wave 02 — Deep Research Baseline
**Date:** 2026-12-23  
**Status:** RESEARCH-ONLY BASELINE; NO STRATEGY ACCEPTANCE

## Purpose
Establish a reproducible baseline for the next Black Box research layer: compare BULL / BEAR / RANGE opportunity generation, explain NO_TRADE funnel stages, and keep historical SDE evidence separate from current forward/paper evidence. This note does not authorize candidate generation, training, tournament promotion, Paper/Live activation, orders, policy changes, merge to main, or deployment.

## Source and persistence integrity
- Source evaluation: `evidence/sde_wave02_v2_run_20261223/SDE_WAVE_02_RESULTS_2021_2024_V2.json` (PR #741).
- Source rows: 8,766 closed 4h candles across the authorized 2021–2024 input; 2025 rows were not read and remain prohibited.
- Persisted SDE rows: 26,550, carried as `FAMILY_RESEARCH` with `research_eligible=false`, `training_eligible=false`, `matured=false`, `provenance_complete=false`, `costs_verified=false`, and `net_r=null`.
- Persisted segment: `segment-00000002-040eb05e779e-b89340f5.jsonl.zst`; compressed SHA-256 `47dc4d9445fdea612890236cdec11c942da0d5de480031205ef7daf731545018`.
- Segment manifest SHA-256: `74db32cc59c7988abc3bc513462ba1ab88e9b4ecda5589df927a7c2e9cbd08f0`.
- Independent read-only scan of the segment found 26,550 SDE rows, zero duplicate SDE event IDs, and zero duplicate SDE source event IDs. The segment also contains older non-SDE experience rows; its total 36,289 rows must not be confused with the SDE append count.
- SDE split counts: Development 2021–2023 = 19,917; Exploratory 2024 = 6,633.
- Hypothesis counts: BULL = 8,799; BEAR = 8,802; RANGE = 8,949.
- Event types: NO_TRADE 26,154; SIGNAL 133; ENTRY 119; RESOLVED 119; OVERLAP_EXCLUDED 14; REJECTED 11.
- Three NO_TRADE events are timestamped exactly `2025-01-01T00:00:00+00:00` inside the 2024 exploratory journal. This is a boundary condition, not evidence that 2025 candle rows were read. Do not reinterpret it without a dedicated boundary audit.

## Opportunity-generation baseline
The source report records `REGIME_OR_WARMUP` as the largest funnel reason in all six runs:
| Hypothesis | Development 2021–2023 | Exploratory 2024 |
|---|---:|---:|
| BULL-VOLATILITY-01 | 5,530 | 1,689 |
| BEAR-VOLATILITY-01 | 5,759 | 2,006 |
| RANGE-VOLUME-PROFILE-01 | 4,751 | 1,669 |
| **Total** | **16,040** | **5,364** |

Combined `REGIME_OR_WARMUP` count: **21,404**. The combined label initially looks like a warmup bottleneck, but direct inspection of all six original journals and the exact evaluator code decomposes it.

### Decomposition by the recorded market regime
The source report's 8,766-candle regime totals are:
- BULL: 1,553
- BEAR: 1,001
- RANGE: 2,346
- TRANSITION: 3,812
- INSUFFICIENT_DATA: 54

For each strategy family, every non-target regime (including TRANSITION and INSUFFICIENT_DATA) is recorded as `REGIME_OR_WARMUP`. The exact arithmetic is:
- BULL family: 7,213 out-of-family / transition / insufficient-data rows + 6 target-regime warmup rows = 7,219.
- BEAR family: 7,765 out-of-family / transition / insufficient-data rows = 7,765.
- RANGE family: 6,420 out-of-family / transition / insufficient-data rows = 6,420.
- Total: 7,213 + 6 + 7,765 + 6,420 = **21,404**.

The analyzer independently decomposes the total across all six journals into:
- Other (non-target) BULL/BEAR/RANGE regimes: **9,800**
- TRANSITION: **11,436**
- INSUFFICIENT_DATA: **162** (54 rows × three family evaluations)
- Actual target-regime warmup: **6**

The six BULL target-regime rows are confirmed warmup, not merely suspected: their candle indices are **t=54..59**, while `compression_signal()` explicitly returns `REGIME_OR_WARMUP` when `t < 63` (or ATR is unavailable). These six rows are therefore explained by the declared 63-bar preliminary guard.

This changes the diagnosis: the dominant count is not evidence that HES is stuck warming up. **Only 6 of 21,404 combined-reason records are true target-regime warmup; the other 21,398 are expected regime mismatch, TRANSITION, or INSUFFICIENT_DATA.** Do not relax regime filters to increase the raw candidate count.

### Filters inside each target regime
Direct row-level inspection of the six journals gives the following target-regime breakdown:
| Target family/regime | Target-regime rows | Recorded next-stage reasons |
|---|---:|---|
| BULL | 1,553 | 6 warmup; 1,270 `COMPRESSION_NOT_LOW`; 219 `QUOTE_VOLUME_NOT_CONFIRMED`; 40 `NO_BREAKOUT`; 18 SIGNAL |
| BEAR | 1,001 | 845 `COMPRESSION_NOT_LOW`; 122 `QUOTE_VOLUME_NOT_CONFIRMED`; 16 `NO_BREAKDOWN`; 18 SIGNAL |
| RANGE | 2,346 | 2,238 `NO_VALUE_AREA_REENTRY`; 97 SIGNAL; 11 `ENTRY_GAP_THROUGH_TARGET` |

The next research question is now narrower: within the correctly matched regime, are compression / volume / breakout / value-area requirements calibrated to the hypothesis's intended market structure, and are SIGNAL-to-ENTRY lifecycle losses correctly attributed? This is diagnostic work, not permission to tune thresholds. The evaluator's current reason code does not prove which filter should change.

### Frozen-filter distribution (descriptive only)
The separate `scripts/analyze_sde_wave02_filter_distribution_v1.py` reran the frozen evaluator functions against exactly 8,766 rows. It verified the source manifest and regime-policy hashes, ended at the final 2024 candle open, and reported `rows_2025_read=false`. The pre-registered thresholds in the BULL / BEAR / RANGE preregistration documents match the evaluator; no threshold drift or parameter change was made.

**BULL / BEAR compression pipeline**
| Family / split | Target rows | Compression pass | Volume pass at 1.5× (of compression pass) | Breakout pass / final SIGNAL |
|---|---:|---:|---:|---:|
| BULL development | 1,046 | 163 / 1,040 warmed rows | 32 / 163 | 12 / 32 |
| BULL exploratory 2024 | 507 | 114 / 507 | 26 / 114 | 6 / 26 |
| BEAR development | 811 | 136 / 811 | 30 / 136 | 15 / 30 |
| BEAR exploratory 2024 | 190 | 20 / 190 | 4 / 20 | 3 / 4 |

The BULL development denominator excludes the six known warmup rows. Compression ratio is current 8-bar range divided by the nearest-rank 20th percentile of the 55 prior rolling 8-bar reference ranges. Its median / p90 values were: BULL development 1.652 / 3.737; BULL 2024 1.624 / 3.907; BEAR development 1.604 / 3.734; BEAR 2024 1.679 / 3.722.

Among bars that passed compression, the current quote-volume / prior-20-bar median ratio had median / p90 values: BULL development 0.941 / 1.872; BULL 2024 0.828 / 2.336; BEAR development 0.920 / 1.944; BEAR 2024 0.637 / 1.819. Only about 20–23% of compression-pass bars met the frozen 1.5× quote-volume condition. This is a strong selective gate, but it is pre-registered; the descriptive count is not authorization to lower it.

**RANGE value-area re-entry pipeline**
| Split | Target rows / valid profiles | Recent cross | Cross + prior close outside | Full re-entry conditions | Entry-gap rejects | Final SIGNAL |
|---|---:|---:|---:|---:|---:|---:|
| Development 2021–2023 | 1,819 / 1,819 | 399 | 282 | 93 | 10 | 83 |
| Exploratory 2024 | 527 / 527 | 97 | 81 | 15 | 1 | 14 |

The component counts overlap and are not additive. The full re-entry condition is a conjunction: a recent cross outside the value area, prior close still outside on the matching side, and current close back inside. The 11 entry-gap rejections occur after the signal condition and explain why 108 raw re-entry conditions become 97 final SIGNAL events. The profile remains a 20-bin candle-volume approximation, not true trade-level volume-at-price, as explicitly disclosed in the preregistration.

**Warmup-index guard discrepancy found during test development**
The preregistered 55 reference ranges end at indices t-9 through t-63, and each reference range contains eight bars. Therefore the earliest complete reference window starts at t-70; full compression metrics require **t≥70**. The historical evaluator's explicit preliminary guard is only `t<63`, but its subsequent window-length check still rejects t=63..69 as `REGIME_OR_WARMUP`. No target-regime BULL/BEAR rows occur at t=60..69 in this archived dataset, so this discrepancy does not change the six observed warmup rows or the completed Wave 02 outputs. The filter-distribution analyzer uses the mathematically complete t≥70 boundary and tests it explicitly. A future evaluator revision should make the guard explicit at t<70; do not mutate the evaluator version or hashes used by the completed historical run.

Interpretation: compression and volume gates are selective by design, while RANGE re-entry is a rare conjunction by definition. None of these descriptive distributions establish that a filter is too strict or that relaxing it improves net edge. The 2024 split remains exploratory; no threshold sweep, optimization, or outcome-based parameter selection was performed.

### Candidate lifecycle and identity
The 133 SIGNAL events reconcile to 119 ENTRY events and 119 RESOLVED events:
- BEAR: 18 SIGNAL → 18 ENTRY → 18 RESOLVED.
- BULL: 18 SIGNAL; 15 ENTRY / RESOLVED; 3 OVERLAP_EXCLUDED.
- RANGE: 97 SIGNAL; 86 ENTRY / RESOLVED; 11 OVERLAP_EXCLUDED.
- All 14 OVERLAP_EXCLUDED IDs match a prior SIGNAL; all ENTRY and RESOLVED IDs reconcile to their expected prior lifecycle event.
- The 11 RANGE `REJECTED` events with reason `ENTRY_GAP_THROUGH_TARGET` have no `candidate_event_id` or nested candidate identity. Source inspection confirms this is how the evaluator currently emits pre-candidate rejection events: it records the reason and signal details, but no stable proposal identity. They cannot be safely joined to SIGNAL events; the analyzer reports them as identity warnings rather than fabricating links.

A future research-schema improvement should add a deterministic `proposal_event_id` to pre-candidate REJECTED events, distinct from `candidate_event_id` (because candidate geometry validation did not pass). This is a recommendation for a separately reviewed change; no source journal is rewritten here.

The persisted SDE event types also include 26,154 NO_TRADE events. These are historical research events, not live/paper outcomes and not a claim of executable edge. The lifecycle analyzer uses original journal ordering and event hashes; it does not infer one-to-one lifecycle links from aggregate counts.

## Analyzer verification
- `scripts/analyze_sde_wave02_opportunity_funnel_v1.py` ran against all six original source journals: **PASS (6/6)**.
- `scripts/analyze_sde_wave02_filter_distribution_v1.py` reran the frozen evaluator on 8,766 pre-2025 rows: **PASS**; manifest and policy hashes matched.
- The funnel analyzer recomputed event hashes and previous-hash links, verified terminal RUN_COMPLETED counts and hash anchors, checked chronological ordering, source manifest consistency, disabled execution authority, and the 2025 boundary.
- Ten deterministic test functions passed through a standard-library direct harness (six funnel tests and four filter-distribution tests). The VPS Python environment does not have pytest installed, so this is not reported as a pytest invocation.
- Exact 2025-01-01 boundary NO_TRADE events were retained; any decision event later than the boundary fails closed.
- The analyzer surfaced the 11 RANGE REJECTED records as missing-candidate-ID warnings; it did not attempt to reconstruct identifiers.

## Separate current forward / family-evidence diagnostics
These are separate cohorts from the 26,550 SDE historical rows:
- Current Black Box family-evidence audit saw 230 family outcomes (Range 78, Trend 152); **0** were verified eligible. Both families have zero verified train outcomes and zero verified independent OOS outcomes.
- The principal blockers include candidate not gate-approved, unverified cost model / fee / slippage provenance, missing or invalid net-R, incomplete provenance, unproven purged chronology, missing train/OOS role, and invalid preregistration/source-manifest hashes. Rejection-reason counts overlap; do not sum them as unique outcomes.
- Current 24h matured NO_TRADE diagnostic: 192 decision rows, 190 complete gap-free 24h decisions. It reports 155 `NO_INDEPENDENT_CANDIDATE` and 37 `STRUCTURE_ONLY_CANDIDATE_NO_PROPOSAL`; primary attribution is 155 `CONFIRMATION_REJECT` and 37 `CANDIDATE_GENERATION_LOCKED`. These are diagnostic categories, not missed trades or proof of avoided losses.
- Strategy-family raw outcome counts (Range 20 wins / 58 losses; Trend 51 wins / 93 losses / 8 timeouts) are not performance-eligible and must not be presented as win rates or accepted edge.

## Follow-on contract implementation (separate branch; historical evidence unchanged)
A separate implementation branch, `research/sde-wave02-proposal-identity-warmup-guard-v1-20261223`, now contains:
- Compression guard changed to explicit `t<70`, matching the earliest complete 55 prior rolling 8-bar reference windows. The old Wave 02 journals and evaluator outputs are immutable and are not regenerated.
- Deterministic `proposal_event_id` for pre-candidate `REJECTED` records. The identity binds schema version, hypothesis, split, signal time, rejection reason, decision-candle-slice hash, and signal details. It is intentionally distinct from `candidate_event_id`; no trade candidate is fabricated.
- Evaluator revision and source-module SHA-256 stamps in newly generated run metadata and decision events.
- Read-only funnel audit understands both new proposal identities and legacy journals. Missing IDs in the eleven historical RANGE rejections remain explicitly classified as legacy gaps; duplicate or malformed new IDs fail the audit.
- Verification on an isolated VPS temp directory: **15/15 deterministic test functions PASS**; the six immutable Wave 02 journals still audit **PASS (6/6)** with the eleven expected legacy identity warnings. This was a standard-library direct harness, not a pytest invocation.

This implementation is a forward-compatible contract revision only. It does not backfill identities, rewrite historical journals, alter frozen preregistration thresholds, or change Mother/Risk Gate authority.

## Next implementation sequence
1. Complete PR review/CI for the contract revision; preserve it as Draft/unmerged until evidence and regression gates are independently reviewed.
2. Only after that, compare candidate outcome quality and costs under frozen rules, keeping 2024 exploratory separate from 2021–2023 development.
3. Produce a second-stage research report after source-level questions are resolved. No parameter tuning, filter relaxation, training, or tournament eligibility changes in this phase.

## Operational guardrails
- 2025 remains sealed; do not read it.
- Do not modify the persisted Black Box memory or source journals.
- Do not change Mother, Risk Gate, candidate-generation policy, or execution authority.
- No main merge, deployment, service restart, training run, tournament run, Paper/Live activation, or orders.
- Preserve the existing dirty main worktree and the isolated bridge worktree; do not clean, reset, prune, or delete either as part of this task.
- A previous local verification attempt failed because the temporary Git clone contains a broken ref/worktree pointing at commit `fe5d8aa27e927a96c5e75ef42abc3e85bbe3c219`, which the remote does not advertise. This must be handled only in a fresh isolated workspace after preserving its current contents; do not repair by deleting refs or resetting the shared repository.
