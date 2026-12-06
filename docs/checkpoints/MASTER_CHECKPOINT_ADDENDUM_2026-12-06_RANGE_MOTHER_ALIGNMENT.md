# Master Checkpoint Addendum — Range ↔ Mother Alignment

**Date:** 2026-12-06  
**Project:** HES Trade Agent  
**Status:** Research/fix branches only; no merge or deployment

## Current PR state

- PR #592 — Range Observer Snapshot-Binding fix. Draft, open, unmerged. All three GitHub Actions workflows completed successfully on head `7d686fb135206333f2b8bdcf17418b001005476d`.
- PR #593 — independent Mother structural evidence for Range + timestamp-aware v3 research audit. Draft, open, based on PR #592. The original code-bearing commit passed all three workflows. A fail-closed hardening change was added at code head `8d8621b150bf4027f34b8f0a6c890c47db206b19`. All three GitHub Actions workflows now pass on that exact code commit: Native OHLCV Dashboard Single Path, Native OHLCV Browser Render Smoke, and full repository regression.
- Do not merge PR #593 before PR #592. No production deployment, service restart, Paper/Live activation, or orders.

## PR #592 finding and fix

The Range v2 observer previously accepted self-consistent hashes without proving that they described the actual candles loaded by Mother. PR #592 recomputes 15m/1h/4h bounded OHLCV hashes from Mother's loaded snapshot and checks exact hash/count equality in both the observer and Paper-lane adapter. Invalid observations fail closed and untrusted reason codes are not propagated.

The PR #592 head has all three Actions workflows successful. I also compared its canonical hash payload and last-240-row window against the Range v2 runner's actual selection and serialization; the representations match. It remains Draft/open/unmerged pending dependency-ordered review.

## PR #593 Mother ↔ Range alignment

Range's independent shadow Confirmation now requires a separately validated Mother structural regime result:
- Mother RANGE → PASS.
- Mother UPTREND/DOWNTREND → FAIL.
- UNKNOWN, missing, stale, malformed, or policy replay mismatch → UNKNOWN.

The Mother runtime builds this structure from the same cached market input via `inspect_structure(data["timeframes"]["15m"], observed_at)`, then passes that structure and the Range observation into the family lane. The check is non-authorizing and remains a hard Confirmation requirement.

## Structural policy coverage finding

On 3,153 Range-eligible snapshots from the current Gate.io forward-shadow interval (2026-11-01 to 2026-12-06), Mother policy v2 returned:
- UPTREND 817
- DOWNTREND 1,054
- UNKNOWN 1,282
- RANGE 0

All 700 snapshots with a latest LH high + HL low pair were vetoed because v2 receives untimestamped BOS/CHOCH event names. The latest directional events in these cases were 1–16 hours old.

## Timestamp-aware research hypothesis

Research-only policy v3 scopes BOS/CHOCH vetoes to the current contraction episode, starting at the earlier timestamp of the latest LH high and HL low pivots. A break at or after this episode start blocks RANGE; older breaks are treated as prior-episode evidence.

Independent historical development replay, frozen/preregistered before replay and truncated strictly before 2026-11-01 UTC:
- 4,752 eligible snapshots.
- v2: 1,445 UPTREND / 1,286 DOWNTREND / 2,021 UNKNOWN / 0 RANGE.
- v3 research: 1,445 UPTREND / 1,286 DOWNTREND / 894 RANGE / 1,127 UNKNOWN.
- Of 1,003 contracting pairs, 894 were classified RANGE; 109 remained UNKNOWN due to a directional break during the current episode.
- Deterministic summary rerun matched.

This is historical development evidence only, not chronological forward validation or profitability evidence. v3 is not accepted and is not integrated into Mother.

## Additional fail-closed defect fixed

Review found that v3 silently skipped invalid swing labels/kinds. This contradicted the preregistered fail-closed rule and could let malformed input disappear before classification. The policy now raises deterministic errors for malformed Swing records, invalid labels/kinds, and non-aware swing timestamps. Two regression tests were added. Latest code commit: `8d8621b150bf4027f34b8f0a6c890c47db206b19`; all three GitHub Actions workflows pass on this exact code commit. Later commits add only documentation.

## Prospective forward holdout preregistration

Created `docs/checkpoints/RANGE_STRUCTURE_V3_FORWARD_HOLDOUT_PREREG_2026-12-06.md`:
- Frozen implementation commit: `8d8621b150bf4027f34b8f0a6c890c47db206b19`.
- Gate.io public Spot BTC_USDT; 15m/1h/4h.
- Fixed observation interval: 2026-12-07 00:00 UTC through 2027-01-06 00:00 UTC (end exclusive).
- Minimum sufficiency: 1,000 eligible snapshots and 30 distinct contraction episodes.
- 100% causal-integrity invariants; no tuning, no extension after inspecting results.
- This is prospective classifier observation only, not Validation, profitability evidence, Mother integration, or trading authorization.

## Holdout capture readiness — 2026-12-06

Created `docs/checkpoints/RANGE_STRUCTURE_V3_HOLDOUT_CAPTURE_READINESS_2026-12-06.md`.

- All three VPS Gate.io feed services (15m/1h/4h) were active.
- Full persisted-file audit passed: 3,373 15m / 1,529 1h / 757 4h closed candles; zero gaps, duplicates, malformed rows, or ordering errors.
- Independent latest REST overlap: 499 closed rows per timeframe; zero semantic differences and zero REST gaps.
- Frozen warm-up archive created and independently hash-verified on the VPS:
  `/opt/hes-trade-agent/evidence/research/range_structure_v3_forward_holdout_20261207_20270106`.
- Archive manifest SHA-256: `25d6d73c111a02244d4e86fe5e87e01748c68071f7384d186925734bde9462c2`.
- Exact raw REST probe bodies and warm-up JSONL files are preserved with mode 0600. The live source files were not modified.
- Collector recovery is bounded to 500 candles for each timeframe: approximately 5.2 days (15m), 20.8 days (1h), 83.3 days (4h). A longer outage can exceed auto-recovery, especially on 15m; any gap must be paginated from Gate.io with raw page evidence or the affected segment fails closed.
- The mutable VPS checkout remains dirty/untracked and was not touched. Runtime release HEAD is `30794d906e2a8ec4ea401c967c32bee1b1c08164`; PR #592/#593 are not deployed.
- Journal logs were not readable under current SentinelX permissions; no clean-log claim is made.
- No service was restarted, no code deployed, and no orders/Paper/Live activity occurred.

## Hard boundaries

- No Range v2 entry thresholds or parameters changed.
- No strategy candidate or order was created by these audits.
- No Mother decision/router authority was granted.
- Paper/Live execution remains disabled.
- No Validation was passed.
- Zero-Cost-first and capital-protection principles remain unchanged.

## Next action

Review PR #592 first, then PR #593. Both are still Draft/open/unmerged; CI is green on both code heads. Do not merge either automatically. Begin prospective data collection only after the frozen implementation is reviewed and the holdout archive/collection process is verified. Any code change invalidates the holdout preregistration.
