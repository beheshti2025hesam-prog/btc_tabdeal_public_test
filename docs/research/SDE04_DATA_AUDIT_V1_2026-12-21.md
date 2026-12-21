# SDE-04 Data Audit V1

**Scope:** Gate.io USDT perpetual BTC_USDT, 2023-01-01 through 2026-11-30 UTC.
**Status:** Source/data audit complete; no strategy outcome scoring has been run.

## Coverage

- Official monthly archive coverage: 47 months.
- Futures 5m candles: 411,828 rows.
- Mark-price 5m aggregates: 411,822 rows.
- Executed funding applications: 4,290 rows.
- Exact execution/mark common rows: 411,813.
- Complete 15m signal bars after alignment: 137,264.
- Continuous 15m segments: 12; shortest segment: 1,015 bars.

## Integrity and gaps

- Futures archive has 5 timestamp gaps; mark archive has 8.
- Common execution/mark data has 11 gaps, creating 12 independent contiguous segments.
- No missing bars were interpolated or forward-filled.
- Official 1m archives were downloaded for five gap months to test whether missing 5m bars could be reconstructed. No 5m rows were reconstructed; all gaps remain explicit.
- Incomplete 15m buckets are excluded. Any candidate whose full 24-hour outcome horizon crosses a missing execution or mark interval is censored.
- All OHLC rows pass finite/positive and high/low validation during normalized loading.

## Funding provenance

- Executed funding archive rows: 4,290.
- Funding intervals: {'28800': 4248, '28801': 19, '28799': 21, '28802': 1} seconds; minor +/-1-2 second settlement timestamp offsets are retained, not rounded away.
- Funding timestamp offsets within 15m slots: 0s=3728, 1s=458, 2s=89, 3s=15.
- Existing public API/archive overlap: 244 rows; exact rate matches: 244; mismatches: 0.
- The API's 180-day historical-window restriction prevents API cross-check of the older monthly archives; official monthly archive hashes remain the source of truth for those months. The 244-row comparison is preserved in evidence/sde04_funding_crowding_v1_20261221/funding_archive_crosscheck.csv (SHA-256: f7b5d4731b0feaef6cea3d01d3f76e866776b6e27cd240bf43cba494fbcfcc3e).

## Provenance artifacts

The evidence directory contains raw archive manifests, gap audit, normalized file hashes and exact source URLs. Raw archives are retained outside Git; no large raw market-data files are committed.

No candidate counts, win rates, expectancy, or PnL have been inspected. Strategy scoring remains blocked until the frozen SDE-04 preregistration is committed.
