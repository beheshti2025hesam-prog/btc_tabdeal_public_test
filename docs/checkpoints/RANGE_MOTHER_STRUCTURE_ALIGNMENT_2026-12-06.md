# Range ↔ Mother Structural Evidence Alignment

**Date:** 2026-12-06  
**Branch:** fix/range-mother-structure-evidence-v1-20261206  
**Parent:** Range Observer Snapshot-Binding fix (PR #592)  
**Status:** isolated research/fix branch; no merge or deployment

## Finding: two independent classifiers were not connected

Range v2 uses its own OHLCV-derived persistence, boundary interaction, choppiness, efficiency-ratio, ADX and EMA-slope filters. Mother separately computes causal 15m swings and applies hes-market-structure-regime-policy-v2.0.0. The Range shadow Confirmation path previously checked only the Range feature snapshot; it did not require a separate same-snapshot structural regime result from Mother.

A read-only replay on the Gate.io BTC_USDT closed-candle data evaluated 3,153 snapshots eligible under the Range runner's 15m/1h/4h minimum-history requirements:

| Mother policy v2 regime | Snapshots |
|---|---:|
| UPTREND | 817 |
| DOWNTREND | 1,054 |
| UNKNOWN | 1,282 |
| RANGE | 0 |

This is a structural-coverage finding, not a trading-performance result.

## Why v2 never emitted RANGE

Policy v2 accepts a contracting latest swing pair (LH high + HL low) only when no recent directional BOS/CHOCH event is present. However, the policy receives event names, not event timestamps. Its recent_directional_events therefore means the last three events in list order, not events recent in elapsed market time.

Across the 3,153 eligible snapshots:
- 700 had the latest high label LH and latest low label HL.
- All 700 were vetoed by the directional-event condition.
- The latest directional event was 1–4 hours old in 394 snapshots, 4–8 hours old in 237, and 8–16 hours old in 69.

This exposes a missing time/episode boundary in the word recent. It does not prove that every such contraction is a tradable range.

## Exploratory timestamp-aware policy v3

Added forward/market_structure_regime_policy_v3_research.py, a research-only alternative. It preserves v2 directional classification and evaluates a contracting pair using its current structural episode:

- Find the latest LH swing high and HL swing low.
- Set the contraction episode start to the earlier timestamp of those two pivots.
- A directional BOS/CHOCH before that point belongs to the prior structure episode.
- A directional BOS/CHOCH at or after that point blocks RANGE.
- Future, invalid, or incomplete evidence fails closed.

On the same development snapshot, this exploratory definition produced:

| Regime | v2 | v3 research |
|---|---:|---:|
| UPTREND | 817 | 817 |
| DOWNTREND | 1,054 | 1,054 |
| RANGE | 0 | 654 |
| UNKNOWN | 1,282 | 628 |

Of the 700 contracting-pair snapshots, 654 became RANGE under v3; 46 remained UNKNOWN due to a directional break during the contraction episode.

**Critical limitation:** v3 was formulated after inspecting this dataset. These figures are post-hoc descriptive coverage only. v3 is not accepted, not integrated into Mother, not a validation result, and not evidence of profitability. It must be frozen/preregistered and evaluated on a separate chronological development dataset before any Validation decision.

## Code changes in this branch

1. Range's independent shadow Confirmation now receives the same Mother structure snapshot.
2. Added mother_structure_regime_valid as a separate required Confirmation check:
   - Mother RANGE → PASS.
   - Mother UPTREND/DOWNTREND → FAIL.
   - Mother UNKNOWN, missing, stale, malformed, or policy-replay mismatch → UNKNOWN.
3. The Mother structure evidence is checked for timestamp, policy version, status, internal label/event consistency, and deterministic replay under the declared v2 policy.
4. Added the v3 exploratory classifier, a read-only replay script, a JSON audit artifact, and focused regression tests.

The new structural check is deliberately conservative. With current v2 coverage, Range Confirmation remains blocked; this is safer than silently treating Range's internal indicator filters as independent structural proof.

## Independent historical development replay

The timestamp-aware v3 hypothesis was frozen in docs/checkpoints/RANGE_STRUCTURE_V3_DEV_PREREG_2026-12-06.md before replaying a separate archived interval, with an exclusive cutoff of 2026-11-01 00:00 UTC. No candle at or after the cutoff was used.

On 4,752 eligible snapshots from the earlier Gate.io archive:
- v2: 1,445 UPTREND, 1,286 DOWNTREND, 2,021 UNKNOWN, zero RANGE.
- v3 research: 1,445 UPTREND, 1,286 DOWNTREND, 894 RANGE, 1,127 UNKNOWN.
- 1,003 contracting LH/HL pairs were found; 894 were classified RANGE by v3, while 109 remained UNKNOWN due to a directional break inside the current contraction episode.
- Directional regime counts were unchanged between v2 and v3.

This independent historical development replay supports the classifier-coverage hypothesis, but it is still not chronological forward validation: the hypothesis was discovered on a later period. A future holdout after 2026-12-06 is still required before acceptance or Mother integration.

## Data provenance

- Source: Gate.io public Spot, BTC_USDT.
- 15m: 3,372 closed rows, 2026-11-01 06:00 UTC through 2026-12-06 09:00 UTC.
- 1h: 1,529 closed rows, 2026-10-03 16:00 UTC through 2026-12-06 09:00 UTC.
- 4h: 757 closed rows, 2026-08-02 04:00 UTC through 2026-12-06 08:00 UTC.
- Raw SHA-256:
  - 15m: 76441a0710193fa40dbabe2b2ab4c228168c71a64771b2c3750a2bcb2d037b6b
  - 1h: 56c14f9925e1ccc35bd8304f8e85d57282480d75d9d61bef8d417139623c0ccf
  - 4h: 85624b7f3c7e67e26a3d5fd1eb9d7113ff812c1aeadaf7e4d03fa1d0eaaec78a

Full machine-readable output: research/range_mother_structure_alignment_v1/range_mother_structure_alignment_2026-12-06.json.

## Safety boundary

- No Range v2 entry thresholds or parameters changed.
- No strategy candidates were created by the audit.
- No Mother decision authority or router authority was granted.
- Paper/Live execution remains disabled; no orders were placed.
- No Validation was run for v3.
