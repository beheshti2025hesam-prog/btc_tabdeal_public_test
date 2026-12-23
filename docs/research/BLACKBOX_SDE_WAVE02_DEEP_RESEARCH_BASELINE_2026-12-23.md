# Black Box / SDE Wave 02 — Deep Research Baseline
**Date:** 2026-12-23  
**Status:** RESEARCH-ONLY BASELINE; NO STRATEGY ACCEPTANCE

## Purpose
Establish a reproducible baseline for the next read-only research layer: compare BULL / BEAR / RANGE opportunity generation, explain the dominant NO_TRADE funnel stages, and keep historical SDE evidence separate from current forward/paper evidence. This note does not authorize candidate generation, training, tournament promotion, Paper/Live activation, orders, policy changes, merge to main, or deployment.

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

Combined `REGIME_OR_WARMUP` count: **21,404**. This is a combined reason code; it does not prove that all these rows are warmup failures. The next analyzer must decompose warmup, insufficient-data, disallowed regime, transition regime, and any other underlying cause from the original journals/evaluator. Do not relax filters based on this aggregate.

Other recorded dominant family-specific filters include:
- BULL: `COMPRESSION_NOT_LOW`, `QUOTE_VOLUME_NOT_CONFIRMED`, `NO_BREAKOUT`.
- BEAR: `COMPRESSION_NOT_LOW`, `QUOTE_VOLUME_NOT_CONFIRMED`, `NO_BREAKDOWN`.
- RANGE: `NO_VALUE_AREA_REENTRY`, plus `ENTRY_GAP_THROUGH_TARGET` and overlap exclusions.

The persisted SDE event type counts show 133 SIGNAL events and 119 ENTRY / 119 RESOLVED events across the three hypotheses. These are historical research events, not live/paper outcomes and not a claim of executable edge.

## Separate current forward / family-evidence diagnostics
These are separate cohorts from the 26,550 SDE historical rows:
- Current Black Box family-evidence audit saw 230 family outcomes (Range 78, Trend 152); **0** were verified eligible. Both families have zero verified train outcomes and zero verified independent OOS outcomes.
- The principal blockers include candidate not gate-approved, unverified cost model / fee / slippage provenance, missing or invalid net-R, incomplete provenance, unproven purged chronology, missing train/OOS role, and invalid preregistration/source-manifest hashes. Rejection-reason counts overlap; do not sum them as unique outcomes.
- Current 24h matured NO_TRADE diagnostic: 192 decision rows, 190 complete gap-free 24h decisions. It reports 155 `NO_INDEPENDENT_CANDIDATE` and 37 `STRUCTURE_ONLY_CANDIDATE_NO_PROPOSAL`; primary attribution is 155 `CONFIRMATION_REJECT` and 37 `CANDIDATE_GENERATION_LOCKED`. These are diagnostic categories, not missed trades or proof of avoided losses.
- Strategy-family raw outcome counts (Range 20 wins / 58 losses; Trend 51 wins / 93 losses / 8 timeouts) are not performance-eligible and must not be presented as win rates or accepted edge.

## Next implementation sequence
1. Build a read-only SDE funnel analyzer that reads the six immutable source journals and emits exact per-hypothesis/per-split event and reason counts.
2. Decompose `REGIME_OR_WARMUP` into its actual underlying causes using original event fields and evaluator logic; report missing evidence separately from policy-disallowed regimes.
3. Reconcile SIGNAL → ENTRY → RESOLVED, overlap, and rejection transitions by stable candidate identity; flag orphaned or mismatched lifecycle events.
4. Compare BULL / BEAR / RANGE with identical denominators and split boundaries; keep 2024 exploratory separate from 2021–2023 development.
5. Add deterministic fixtures and tests for each decomposition and lifecycle invariant; verify hashes and the exact 2025 boundary rule.
6. Only after the read-only analyzer and tests pass, produce a second-stage research report. No parameter tuning, filter relaxation, training, or tournament eligibility changes in this phase.

## Operational guardrails
- 2025 remains sealed; do not read it.
- Do not modify the persisted Black Box memory or source journals.
- Do not change Mother, Risk Gate, candidate-generation policy, or execution authority.
- No main merge, deployment, service restart, training run, tournament run, Paper/Live activation, or orders.
- Preserve the existing dirty main worktree and the isolated bridge worktree; do not clean, reset, prune, or delete either as part of this task.
- A previous local verification attempt failed because the temporary Git clone contains a broken ref/worktree pointing at commit `fe5d8aa27e927a96c5e75ef42abc3e85bbe3c219`, which the remote does not advertise. This must be handled only in a fresh isolated workspace after preserving its current contents; do not repair by deleting refs or resetting the shared repository.
