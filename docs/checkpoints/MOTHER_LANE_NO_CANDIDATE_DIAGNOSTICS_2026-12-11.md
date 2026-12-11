# Mother Lane No-Candidate Diagnostics — 2026-12-11

## Purpose
Make a zero-candidate result explain the observed blocker without changing candidate selection or authority.

## Observed live case
- Gate.io Spot BTC_USDT data quality passed.
- 1m precision feed was READY.
- Mother indicator regimes: 15m TRANSITION, 1h BEARISH, 4h BEARISH.
- Structure regime: UPTREND.
- The indicator family intentionally returns no trend candidate while 15m is TRANSITION; the old lane response only said NO_TREND_FAMILY_CANDIDATE and left regime consensus NOT_EVALUATED.

## Change
- Add explicit 15M_REGIME_NOT_DIRECTIONAL and MULTI_TIMEFRAME_REGIME_DISAGREEMENT diagnostics.
- Distinguish an aligned directional regime with no setup (NO_TREND_FAMILY_SETUP).
- Keep Range research-only and report RANGE_FAMILY_RESEARCH_ONLY_NOT_PROMOTED.
- Preserve NO_TREND_FAMILY_CANDIDATE for compatibility.

## Safety
- No candidate is created, selected, ranked, or authorized by this change.
- decision_authority remains false.
- execution_enabled and orders_placed remain false.
- No production deployment, Paper activation, timer, service, or data change.

## Validation
- Focused family-lane tests: 10 passed.
- Related router and Mother-specialist tests: 32 passed.
- Full repository suite on the same main-aligned source snapshot: 1,775 passed; 84 subtests passed.
- CI on the PR head is the final repository-level confirmation.
