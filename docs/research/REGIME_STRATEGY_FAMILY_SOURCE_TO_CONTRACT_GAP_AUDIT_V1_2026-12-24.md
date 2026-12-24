# Regime Strategy Family — Source-to-Contract Gap Audit v1

**Date:** 2026-12-24  
**Status:** Read-only code/documentation audit; no strategy, data, runtime or authority changes.  
**Parent:** PR #748 SDE Autonomous Strategy Discovery & Evolution.  
**Companion contract:** `docs/research/REGIME_SPECIALIST_STRATEGY_FAMILY_90_PERCENT_ACCEPTANCE_CONTRACT_V1_2026-12-24.md`.

## 1. Audited source heads

| Source | Exact head | Scope inspected |
|---|---|---|
| PR #723 | `de212f07ba72efdf3ae087a7e73f20cdf06c657f` | Existing causal multi-timeframe regime labeler (4h anchor; 15m/1h/4h evidence) |
| PR #735 | `05710774bb55b1100148c8c27cac42596d7b0ec1` | Mother family evaluation adapter and family independence tests |
| PR #739 | `3084193f5cbf4fd2e3d35e0fd75ad98c593fa566` | Shared historical replay, SDE/Range adapters, regime labeler, source-to-contract mapping |
| PR #740 | `d948d989a5ad8fa5ee4cc5a2325f07d4a435ab44` | Replay Journal writer/validator and SDE Journal bridge |
| PR #750 | `30d07a2c20b14ceeaab4c03f5d8d6a14479e5193` | SDE discovery/evolution cycle and Blackbox research bridge |
| PR #764 | `694442d19259217d22f2c6619a39fd43b9ccca6e` | DST-01 multi-symbol transfer adapter and frozen result |
| PR #765 | `7c1968314ab1498c9173a0d2d6965b67dee5ec7a` | Opt-in 15-symbol 4h capture design; not deployed |
| Indicator root-cause worktree | `67cf8671f4` | Frozen Indicator V1 root-cause and duplicate-candidate diagnostic |
| Indicator quality-filter worktree | `02edf7cb42` | ADX/ER/relative-volume filter experiments and results |
| Indicator exit-geometry worktree | `b1c8e175d4` | Ten stop/target geometry scenarios and 2024 validation |
| Indicator pullback worktree | `2229b17386` | Preregistered 1h trend + 15m pullback/reclaim hypothesis and results |

These are separate Draft PR heads. Their code is not assumed to be present in the active release or in one common merged tree.

## 2. Critical findings

### F1 — Research adapter coverage does not yet cover the full family roster

At PR #739/#740 shared replay core, `ALLOWED_ADAPTERS` is limited to:
- `sde_wave02_v2`
- `blackbox_range_v2`
- `blackbox_indicator_v1`

The core does not yet expose a distinct historical adapter for the canonical Trend Breakout policy, nor a Combined-with-Indicator strategy adapter. The live/Mother evaluation adapter in PR #735 is not automatically a historical replay adapter.

**Impact:** the shared research engine cannot yet produce a complete, comparable historical family evaluation for Trend, Indicator, Range and Combined-with-Indicator through one canonical pipeline. Do not interpret a live family roster as proof that all families have equivalent historical evidence.

### F2 — Regime identity is not yet a single cross-lane contract

Three regime paths are present, and an existing reusable multi-timeframe labeler already provides a candidate canonical contract:

1. SDE Wave02 historical labeler in PR #739: frozen 55-bar trailing 4h policy; labels BULL, BEAR, RANGE, TRANSITION and INSUFFICIENT_DATA.
2. Causal multi-timeframe labeler in PR #723: reuses the frozen Universal Indicator Engine policy, uses 4h as anchor, evaluates causal 1h/15m non-opposition, and returns BULL/BEAR/RANGE or UNKNOWN with policy/input hashes. It is research-only and not yet connected to PR #735.
3. PR #735 Mother family evaluation adapter: computes Universal Indicator snapshots for 15m/1h/4h, then uses the 15m snapshot regime as the common `regime` field for Trend, Indicator and Range results. It retains all three labels as evidence, but the routing regime is the 15m label.

The Range Blackbox replay adapter has an additional local diagnostic classification (`RANGE` versus `NO_TRADE`) based on Range gate checks. This is not equivalent to any of the three market-regime policies.

**Impact:** a BULL/BEAR/RANGE scorecard can mix different state definitions and cannot yet be compared fairly across families. The 55-bar 4h Wave02 label, the PR #723 4h-anchored multi-timeframe consensus, the 15m Mother router label and Range diagnostic state must not be silently treated as interchangeable.

**Required fix:** reuse and independently review PR #723's existing 4h-anchored multi-timeframe labeler as the leading canonical-regime candidate rather than creating another classifier. Define explicit migration/parity semantics against the frozen Wave02 labeler and the PR #735 router; add same-snapshot, causal, warm-up, boundary and conflict tests. Keep each original label and hash in evidence; do not rewrite historical results or retune thresholds as part of parity.

### F3 — Shared replay report is integrity-complete but not a per-regime performance scorecard

The shared replay core persists a hash-chained event stream and a report containing run identity, dataset/split bindings, selection manifests, total event counts and evidence authority flags. The core report does not itself calculate a complete family × regime scorecard with resolved net WR, Wilson interval, expectancy, PF, drawdown, tail loss and period stability.

**Impact:** event journaling exists, but the owner’s per-regime >90% objective is not yet directly measurable from one canonical report. A separate deterministic, read-only scorecard is required after event schema semantics are closed. It must not infer missing outcomes or turn unverified costs into net performance.

### F4 — Combined-with-Indicator has an explicit data/adapter blocker

The existing family evaluation roster in PR #735 emits:
- Trend Breakout / MTF confirmed breakout;
- Indicator Trend Confirmation;
- Indicator Momentum Breakout;
- Range v2.

The Combined-with-Indicator strategy is not present in this roster. Earlier family evaluation notes identify missing historical News archives as a blocker for Combined-with-Indicator evaluation.

**Impact:** do not label Combined-with-Indicator as tested or qualified using incomplete historical News context. Either inventory an authorized, provenance-complete historical News source and build a dedicated adapter, or keep it explicitly `UNSUPPORTED_DATA` / `DISCOVERED_UNTESTED`. Never replace missing historical News with present-day news or synthetic labels.

### F5 — Indicator variants have substantial signal duplication

The recorded Indicator root-cause diagnostic found 939 shared candidate timestamps between Trend Confirmation and Momentum Breakout; all 939 had identical direction, entry, stop and target. This is 39.5% of Momentum Breakout candidates.

**Impact:** pooled Indicator results would double-count highly overlapping opportunities and overstate independent evidence. Keep variants separate, assign structural episode identity, and require paired ablation/incremental-value evidence before any combined family claim.

### F6 — Existing outcomes do not support the target

- Trend Confirmation: 1,642 resolved historical positions; net WR 25.9%; mean net R -0.587 under the 32 bps stress model; net PF 0.504.
- Momentum Breakout: 1,150 resolved; net WR 25.5%; mean net R -0.593; net PF 0.503.
- Indicator Range Mean Reversion: 19 resolved; insufficient sample.
- Range v2: 2 resolved in the historical family evaluation; insufficient sample.
- Range v2 full-resolution candidate audit: six unique candidates across 70,176 windows; four Spot-ineligible shorts and two longs, both stopped at -1R.
- ER64-only Range hypothesis: eight replayed long entries, six STOP / two TARGET, gross total -1.5391R; not promoted.
- SDE Wave02: all six hypothesis/split cohorts below 100 resolved events; BULL did not replicate in 2024, BEAR 3/3 exploratory is underpowered, RANGE negative in both splits.
- DST-01 transfer: 898 resolved events and positive pooled mean/PF at assumed 32 bps, but month-block 95% CI [-0.21544,+0.83231] crosses zero; decision remains INSUFFICIENT_EVIDENCE_OR_REJECT.
- Indicator ADX/ER/relative-volume quality filters: adequately sampled 2021–2023 and 2024 cohorts remained around 22.9%–30.3% net WR with negative net expectancy and PF <1; ADX≥30 development improvement did not replicate in 2024.
- Indicator exit-geometry sweep: 10 scenarios; highest 2024 net WR was 47.5% (Trend Confirmation, 1R) and 45.2% (Momentum Breakout, 1R), but every adequately sampled scenario retained negative mean net R and PF <1. Lower RR raised hit rate but worsened expectancy.
- Preregistered 1h trend + 15m pullback/reclaim: 1,518 development events (28.7% net WR, -0.252R mean net, PF 0.701) and 450 exploratory 2024 events (30.4%, -0.282R, PF 0.656); improved over the frozen baseline but remained loss-making and was not promoted.

These findings are reasons to diagnose and design genuinely different mechanisms, not to loosen gates or re-score old variants until they look better.

### F7 — Execution costs remain ineligible for final net-performance claims

PR #747 records only about 3.20% valid observation coverage as of its 2026-12-24 update, with its fixed 28-day collection continuing until 2027-01-20 09:34 UTC. It collects Gate.io public Spot/USDT-Futures book evidence. The target execution scope in the current HES cost contract is Tabdeal Perpetual Futures BTC_USDT; personal fee rates, matched-fill realized slippage and realized funding cashflows remain unverified.

**Impact:** historical assumed-cost scores may screen hypotheses but cannot establish the final >90% net win-rate gate.

## 3. Family × regime readiness matrix

| Family / regime | BULL | BEAR | RANGE | TRANSITION / UNKNOWN |
|---|---|---|---|---|
| Trend Breakout | Historical adapter gap; no per-regime qualified evidence | Historical adapter gap; Spot short economics invalid | Not a specialist acceptance target | Must abstain or explicitly fail closed |
| Indicator Trend Confirmation | Negative pooled net results; no per-regime qualification | Negative pooled net results; short economics require correct venue | No per-regime qualification | Existing unresolved-state gates retained |
| Indicator Momentum Breakout | Negative pooled net results; high duplication with Trend Confirmation | Negative pooled net results; short economics require correct venue | No per-regime qualification | Existing unresolved-state gates retained |
| Indicator Range Mean Reversion | No adequate sample | No adequate sample | Only 19 resolved in prior historical evaluation | No per-regime qualification |
| Range v2 | Not established | Spot SHORTs excluded from executable P&L | Only 2 resolved in prior family evaluation; separate full-resolution six-candidate audit | Range diagnostics may return NO_TRADE; shared label parity unresolved |
| Combined-with-Indicator | No historical News-complete adapter | No historical News-complete adapter | No historical News-complete adapter | Must fail closed when News evidence missing |

**Status meaning:** “not established” or “no per-regime qualification” is not a zero-win estimate; it means evidence is insufficient or adapter parity is missing. No cell currently satisfies the >90% net-WR acceptance contract.

## 4. Additional contract checks before scoring

1. **Episode identity:** current run-scoped occurrence keys identify each selected decision row; they are not structural opportunity IDs across hypotheses/runs. A separate canonical episode identity/deduplication contract is required before counting 100 independent opportunities.
2. **Per-regime event attribution:** each Journal candidate/outcome must carry the frozen regime ID, policy hash, regime decision timestamp, timeframe role and exact input-window hashes. The independent validator must verify consistency from observation through resolution.
3. **Resolved net outcome:** win/loss must be derived from exact realized/simulated exit cashflow after verified cost components. TIMEOUT and partial/censored cases need preregistered treatment; no outcome can be silently omitted.
4. **Confidence:** calculate Wilson 95% intervals per family × regime and use block-based uncertainty for serially correlated event streams. A nominal 100 trades does not itself establish a >90% claim.
5. **Multiple testing:** charge all family, rule, parameter, regime and cost-model variants to one preregistered family budget. Do not create a new family ID to reset the correction.
6. **Independent validation:** 2024 is already exploratory; 2025 Wave02 remains sealed/unread/unauthorized. New validation requires a separately authorized untouched future/forward window and preregistration.
7. **Authority:** all outputs remain research-only. Mother, Confirmation, News and Risk gates are not modified by the scorecard or optimizer.

## 5. Prioritized next engineering slices

### P0-A — Regime parity contract
- Freeze the regime schema and timeframe-role policy.
- Add adversarial tests for future leakage, warm-up, timestamp boundaries, conflicting 15m/1h/4h states, missing data and TRANSITION/UNKNOWN.
- Compare historical and Mother labels on the same immutable snapshots.
- No threshold changes.

### P0-B — Family adapter completeness
- Add/reuse a Trend Breakout historical adapter only after its exact entry/exit semantics are frozen and mapped to the Journal.
- Keep Indicator variants distinct and add episode-level paired ablation.
- Keep Combined-with-Indicator blocked until historical News provenance is complete.
- Preserve Range's Spot-short exclusion; do not fabricate derivatives economics.

### P0-C — Journal-backed per-regime scorecard
- Build a pure read-only analyzer over the canonical Journal, not a second replay engine.
- Report the entire family × regime funnel, independent episodes, resolved net WR + Wilson, net expectancy/PF, drawdown/tail loss, costs and chronological blocks.
- Fail closed on missing regime identity, missing outcome, cost assumptions or journal validation failure.

### P0-D — Opportunity-generation root cause
- Continue Trend-entry, Momentum false-breakout and Range CHOP/ER/ADX/Sweep-Reclaim diagnostics using frozen predicates.
- Measure MFE/MAE for all eligible episodes, including non-entered/rejected opportunities.
- The ADX/ER/relative-volume filter sweep, ten exit-geometry scenarios and the 1h/15m pullback rule have already failed positive-net-expectancy gates. Do not repeat these threshold/geometry sweeps or promote them.
- The next Trend/Momentum experiment must be a structurally distinct, preregistered entry mechanism, with a specific falsifiable reason it should avoid the known false-breakout/late-entry failure modes. Charge it to the existing multiple-testing family.
- No threshold loosening, ER64 promotion, or outcome-driven family selection.

## 6. Safety and scope

This audit was read-only. No strategy source, thresholds, data, journals, active release, VPS service, Mother, Confirmation, News veto or Risk Gate was changed. No 2025 data was accessed. No merge, deployment, Paper/Live activation, private-account read, order or capital action occurred.

PR #748 remains Draft/Open/Unmerged. PRs #735, #739, #740, #750, #764 and #765 remain separate Draft workstreams; no dependency is treated as merged or deployed.


## Follow-up — PR #723 v1.3.0 correction (2026-12-24)

The local policy/code mismatch described in the companion orchestration contract has since been corrected on PR #723 head `2ebb0a54aad89de841153af2141f0bfe291266bd`: a 4h TRANSITION/UNKNOWN anchor now remains UNKNOWN; only a 4h RANGE anchor can produce RANGE. The old v1.2.0 sanity JSON remains immutable historical evidence and is not valid for v1.3.0. Exact-head CI, a fresh v1.3.0 sanity report and same-snapshot parity against Wave02 and Mother are still pending. Therefore the original parity gap is narrowed, not closed; canonical family × regime scorecards remain blocked.
