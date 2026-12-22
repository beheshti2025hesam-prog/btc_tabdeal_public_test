# HES Range v2 — Opportunity Funnel Root Cause and ER64 Horizon Hypothesis

**Date:** 2026-12-22  
**Status:** RESEARCH ONLY / NOT PROMOTED / NO POLICY CHANGE  
**PR:** #739 (Draft, unmerged)

## 1. Scope and reproducibility

The unchanged Range v2 engine was evaluated at stride 1 over every closed 15m window in:
- 2023 development slice: 35,040 windows.
- 2024 exploratory slice: 35,136 windows.

The replay used causal 240-bar 15m/1h/4h windows. All 70,176 independent feature diagnostics completed. First-rejection counts matched the prior full-resolution scans exactly. The annual slices were defined by candle open time; the final in-year candle is included even though its close timestamp falls at the next midnight boundary.

No 2025 row was read.

### Source code and data identity

- Engine blob: d03fe71502433c986baca1bb0d77cb54f9b9ba09
- Diagnostic blob: 793525da36b223192747771ace38cad47f309503
- Indicator blob: f5f8f7630b5d408fe96feb58642ef262ea0ca877

2023 prefix input SHA-256:
- 15m: 9d07dfd7915627e9f554f0a670c81fbbadc8211cced0c5b29ff346a3c54bee26
- 1h: b7fd5b0e96e8ee0e1d7d1d8644563473540402ba17e7f6cbd3d7bac5f1c79993
- 4h: 7b1daff52621f6183f6c64dc376dd72307be16592f1e72c276fff83465152344

2024 prefix input SHA-256:
- 15m: 84718b745bd4d371142f70ab971dcdbc294d2e387867ef86cbd56f930476f46e
- 1h: 112065b59c3853cb0d953117ad525b8250ac4323183f8ba542945fe958c84c0c
- 4h: 424b1f8a2f65420be010d40ed6dd141a4d002ede7c4caf90dbfce6de176ef1ab

## 2. Independent classifier and boundary diagnostics

The first-rejection counts alone understate gate failures because the engine stops at the first failing gate. Independent checks were therefore evaluated across every window.

| Independent check | 2023 | 2024 exploratory |
|---|---:|---:|
| CHOP(14) fails minimum 58 | 30,649 / 35,040 (87.5%) | 29,205 / 35,136 (83.1%) |
| ER(20) fails maximum 0.25 | 11,523 (32.9%) | 12,064 (34.3%) |
| Both CHOP and ER fail | 10,676 (30.5%) | 10,880 (31.0%) |
| CHOP-only failure | 19,973 (57.0%) | 18,325 (52.1%) |
| ER-only failure | 847 (2.4%) | 1,184 (3.4%) |
| Both classifier predicates pass | 3,544 (10.1%) | 4,747 (13.5%) |
| Boundary touch separation fails | 14,655 (41.8%) | 15,364 (43.7%) |
| Both classifier and boundary checks fail | 13,173 (37.6%) | 13,439 (38.2%) |
| Classifier-only failure | 18,323 (52.3%) | 16,950 (48.2%) |
| Boundary-only failure | 1,482 (4.2%) | 1,925 (5.5%) |
| Both checks pass | 2,062 (5.9%) | 2,822 (8.0%) |

The complete classifier fails at least one predicate in 31,496 windows in 2023 and 30,389 in 2024, although only 16,272 and 15,696 respectively have it as the first rejection.

### CHOP and ER are not mainly near-threshold failures

- CHOP(14) is the dominant classifier blocker. Of all CHOP failures, 25,294 in 2023 (82.5%) and 23,088 in 2024 (79.1%) are more than five CHOP points below 58. Only 848 and 1,075 respectively are within one point below the threshold.
- ER(20) failures are also generally not marginal: 8,484 in 2023 and 8,917 in 2024 exceed 0.30.
- Monthly classifier-fail rates remained high throughout the year: 85.2–95.8% in 2023 and 81.9–91.5% in 2024.

### Boundary spacing is a real second bottleneck

Touch counts are generally plentiful. Among boundary-separation failures, the median lower and upper touch spans are both 11 bars in each year, just below the 12-bar requirement.

| Boundary separation failure | 2023 | 2024 exploratory |
|---|---:|---:|
| Lower side | 7,729 | 8,352 |
| Upper side | 8,484 | 9,082 |
| Both sides | 1,558 | 2,070 |

Monthly boundary-fail rates ranged 35.3–47.5% in 2023 and 37.3–49.9% in 2024.

### Horizon alignment check

A descriptive comparison found weak correlation between CHOP(14) and CHOP(64): 0.281 in 2023 and 0.257 in 2024. CHOP(64) medians were 47.13 and 48.25; its 90th percentiles were 54.71 and 56.12, both below the existing threshold of 58. ER(64) medians were 0.0986 and 0.1036.

This does not support simply replacing CHOP(14) with CHOP(64) while keeping the threshold at 58. It does show that the existing classifier mixes shorter horizons (14/20 bars) with a 64-bar boundary structure.

## 3. Separate frozen hypothesis: HES-RANGE-ER64-HORIZON-01

A separate research replay replaced only the classifier condition:

- Baseline: CHOP(14) >= 58 AND ER(20) <= 0.25
- Research hypothesis: ER(64) <= 0.25, aligned to the existing 64-bar boundary lookback

All other width, persistence, boundary-touch, ADX, HTF pressure, sweep/reclaim, geometry and cost-floor gates remained unchanged and in the same order. This was an isolated replay; Range v2 source and policy were not edited.

| Metric | 2023 | 2024 exploratory |
|---|---:|---:|
| Baseline candidates | 2 | 4 |
| ER64-hypothesis candidates | 12 | 13 |
| ER64 pass after prior gates | 17,011 | 17,030 |
| ER64 fail after prior gates | 1,206 | 1,321 |
| Trend-strength first rejections | 13,155 | 13,401 |
| Sweep/reclaim first rejections | 3,841 | 3,581 |

All six baseline candidate timestamps were retained.

### Combined outcome replay

- 25 unique candidates.
- 15 SHORT candidates rejected by Spot-only economics.
- 10 LONG candidates; 2 were excluded for overlap and 8 reached next-open replay.
- Stop-first outcomes: 6 STOP and 2 TARGET.
- The eight LONG outcomes totalled -1.5391R gross, mean -0.1924R.
- Under unverified assumed round-trip costs, mean net R was -0.5295 at 20bp, -0.6084 at 30bp, -0.6641 at 40bp and -0.7057 at 50bp.

This is a very small exploratory sample. Costs are unverified; no performance conclusion is permitted. Candidate frequency increased, but the Spot-long outcome sample did not show an improvement. The hypothesis is **not promoted**.

## 4. Decision and next priority

1. Keep the existing Range v2 thresholds and policy unchanged.
2. Do not repeat the same ER(64)-only classifier as a proposed fix; this experiment did not demonstrate better Spot-long outcomes.
3. Continue root-cause work on the next bottlenecks exposed by the separate replay: trend-strength/ADX and sweep/reclaim confirmation.
4. Any alternative must be separately versioned, frozen before outcome inspection, causally replayed, and kept research-only until independent validation and verified costs exist.

## 5. Research artifact hashes

- Independent funnel summary JSON: 362d509559a830b79cd33028cbf99b7e2cd129c0e097bbdd72859fc5b4768438
- Horizon-alignment diagnostic JSON: 9364c1850fe517ecf0949c73cd321a27f3a41852df86c5414c756525c5f05f1f
- ER64 hypothesis replay JSON, 2023: c51ed5165a6e6bafc893be3782325bb6ed125bc653c564c27f031dc0a44c7c77
- ER64 hypothesis replay JSON, 2024: 55770d8050dfa7b38b2c6d09fb29afdf57e959c9f6a92917ee49fb5d14dd2dfc

## 6. Safety and authority

Research-only. No existing Range v2 policy or production engine threshold changed. No merge to main, deployment, production writes, Paper/Live activation, training eligibility, orders or capital mutation. 2025 remains sealed.
