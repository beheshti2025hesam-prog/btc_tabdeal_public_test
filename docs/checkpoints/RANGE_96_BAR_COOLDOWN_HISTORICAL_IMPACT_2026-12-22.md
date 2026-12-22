# Range 96-Bar Cooldown — Historical Impact Audit

**Date:** 2026-12-22  
**Scope:** Existing full-resolution Range v2 baseline scans only  
**Classification:** Research-only, retrospective impact measurement  
**PR:** #739 — OPEN / DRAFT / UNMERGED

## Executive result

The historical baseline evidence shows **zero unique Range candidate opportunities suppressed** by the erroneous 96-bar post-exit lock across the authorized 2023 development and 2024 exploratory scans.

The defect nevertheless created an unnecessary post-exit lock interval after each of the two resolved LONG positions:

- Both LONG positions stopped on their first eligible future 15m candle.
- Under the old adapter formula, the lock remained active for 95 subsequent decision timestamps after the actual exit candle close.
- Across the two years, that is 190 decision timestamps inside an unnecessary lock interval.
- The complete full-resolution candidate lists contain no other unique base-engine candidate inside either interval.

This is a retrospective reconstruction from the already completed full-resolution scans and their recorded candidate timestamps/outcomes. **No new market-data replay was run for this audit.** It does not rerun ER64 and does not access 2025.

## Evidence scope and provenance

The unchanged Range v2 engine was previously scanned at stride 1 over every closed 15m window:

| Slice | Role | Windows | Unique base-engine candidates |
|---|---|---:|---:|
| 2023-01-01–2023-12-31 UTC | Development | 35,040 | 2 |
| 2024-01-01–2024-12-31 UTC | Exploratory | 35,136 | 4 |
| **Total** | | **70,176** | **6** |

The prior full-resolution scan record identifies these source-prefix SHA-256 values:

**2023**
- 15m: `9d07dfd7915627e9f554f0a670c81fbbadc8211cced0c5b29ff346a3c54bee26`
- 1h: `b7fd5b0e96e8ee0e1d7d1d8644563473540402ba17e7f6cbd3d7bac5f1c79993`
- 4h: `7b1daff52621f6183f6c64dc376dd72307be16592f1e72c276fff83465152344`

**2024 exploratory**
- 15m: `84718b745bd4d371142f70ab971dcdbc294d2e387867ef86cbd56f930476f46e`
- 1h: `112065b59c3853cb0d953117ad525b8250ac4323183f8ba542945fe958c84c0c`
- 4h: `424b1f8a2f65420be010d40ed6dd141a4d002ede7c4caf90dbfce6de176ef1ab`

The prior scan reports exact 35,040 / 35,136 row coverage, stride 1, causal 240-bar 15m/1h/4h feature windows, and no 2025 rows read. The scan findings are recorded in `RANGE_V2_FUNNEL_ROOT_CAUSE_AND_ER64_HYPOTHESIS_2026-12-22.md` and the PR #739 research discussion.

## Candidate timeline and lock reconstruction

The old Range adapter set:

`busy_until = min(split_end_index - 1, i + 1 + MAX_HOLD_BARS - 1)`

With `MAX_HOLD_BARS = 96`, this resolves to `i + 96`. The candidate loop excludes a later candidate when `decision_index < busy_until`. Therefore the old behavior blocks decision indices `i+1` through `i+95`: **95 decision timestamps** after an early exit. The actual exit is on the first future candle, at index `i+1`.

The complete six-candidate baseline timeline is:

| Decision time (UTC) | Direction | Baseline disposition | Cooldown relevance |
|---|---|---|---|
| 2023-06-18 19:45 | SHORT | Rejected: Spot short economics | No position; no lock |
| 2023-10-10 19:00 | LONG | Entered next open; STOP on first future candle | Creates one early-exit lock |
| 2024-03-10 13:15 | SHORT | Rejected: Spot short economics | No position; no lock |
| 2024-03-23 10:45 | SHORT | Rejected: Spot short economics | No position; no lock |
| 2024-06-28 18:15 | LONG | Entered next open; STOP on first future candle | Creates one early-exit lock |
| 2024-08-16 17:15 | SHORT | Rejected: Spot short economics | Outside the earlier LONG lock |

### 2023 interval

The 2023 LONG at 2023-10-10 19:00 UTC exited on its first eligible future candle. There was no later unique base-engine candidate in the 2023 full-resolution candidate list. Thus no candidate was suppressed inside its 95-timestamp artificial lock interval.

### 2024 interval

The 2024 LONG at 2024-06-28 18:15 UTC exited on its first eligible future candle. The next unique base-engine candidate was the SHORT at 2024-08-16 17:15 UTC, **4,700 15m bars after the LONG decision**. It is far outside the 96-bar lock interval and is independently rejected by the Spot-only short-economics rule. The two March SHORT candidates occurred before the LONG and cannot be affected by its cooldown.

Thus no unique base-engine candidate was suppressed in 2024 either.

## Quantified baseline impact

| Measure | 2023 | 2024 exploratory | Combined |
|---|---:|---:|---:|
| Unique base-engine candidates | 2 | 4 | 6 |
| LONG early exits | 1 | 1 | 2 |
| Unnecessary post-exit decision timestamps per early exit | 95 | 95 | 190 |
| Unique base-engine candidates inside those lock intervals | 0 | 0 | **0** |
| Candidate opportunities suppressed by cooldown | 0 | 0 | **0** |

For this baseline sample, the old cooldown does not change the reported six-candidate count, four Spot-short rejections, two LONG entries, or two resolved -1R outcomes.

The 190 figure counts decision timestamps falling inside the unnecessary lock intervals; it does **not** mean the adapter skipped evaluating those windows. The adapter evaluates the engine and motif predicates before applying the overlap check. A timestamp is rejected as `OVERLAP_EXCLUDED` only if it independently reaches the candidate/entry path while the lock is active. No such unique baseline candidate exists in these intervals.

## Interpretation and limits

1. The defect is real at the source-code level: the old lock used the maximum holding horizon instead of the actual exit candle.
2. Its measured impact on the six unique baseline opportunities in the already-scanned 2023/2024 sample is zero.
3. This does not establish zero impact on other datasets, future periods, other strategy families, or the separately frozen ER64 hypothesis. ER64 is intentionally excluded from this audit and must not be rerun.
4. 2024 remains exploratory and is not independent OOS. Costs remain unverified. These six candidates are not a performance sample.
5. The current PR #739 head already contains an isolated actual-exit cooldown correction and deterministic synthetic coverage. This report adds no code change and does not authorize adapter promotion, merge, deployment, or activation.

## Decision

- Keep all strategy thresholds, Spot eligibility, entry/exit policy and the 96-bar maximum holding horizon unchanged.
- Retain the actual-exit cooldown correction only in the isolated Draft PR pending independent review; do not merge or deploy it on the basis of this small baseline sample alone.
- Preserve the strict half-open split boundary contract; do not loosen split-end comparisons.
- Do not rerun ER64.
- Keep 2025 sealed, unread and unauthorized.
- No VPS write/deployment, Paper/Live activation, orders, or capital mutation.

