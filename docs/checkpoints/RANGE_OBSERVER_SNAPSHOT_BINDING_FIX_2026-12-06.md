# Range Observer Snapshot-Binding Fix

**Date:** 2026-12-06  
**Branch:** fix/range-observer-snapshot-binding-v1-20261206  
**Base:** 493cf4fda9f67e709f81c207e0e45869aecdcedc  
**Status:** isolated fix / review required / no deployment

## Finding

The Range v2 shadow runner reads closed Gate.io Spot BTC_USDT candles for 15m, 1h and 4h and hashes each bounded input window. The Mother observer checked report freshness, scope, close-time binding, hash syntax and the self-consistency of the observation ID. It did not compare the reported window hashes and counts with the actual candles in Mother's loaded market snapshot.

A controlled negative test replaced all three hashes with unrelated but well-formed values and recomputed the observation ID. The observer still returned VERIFIED. This demonstrated a provenance-binding gap, not evidence that a production report had actually been falsified.

## Change

- Added one canonical helper to compute the Range runner's bounded OHLCV window hashes from Mother's own loaded rows.
- The Mother observer now requires exact equality of all three timeframe hashes and candle counts against that same market snapshot.
- The paper-lane adapter independently repeats the exact snapshot comparison, so a caller cannot bypass the observer check by supplying a self-consistent VERIFIED object.
- Invalid observations no longer propagate their own untrusted reason codes; the lane emits a deterministic observer-unavailable or snapshot-mismatch reason.
- Existing report freshness, policy identity, closed-candle time binding and all false authority flags remain enforced.

The hash representation matches the existing runner's bounded OHLCV representation: open time, OHLC, base volume, quote volume and closed flag, over the last 240 rows (or the full available window when it contains 220–239 rows).

## Tests

- Added a regression proving that self-consistent but incorrect hashes are rejected by the observer.
- Added a regression proving that the paper lane rejects the same mismatch even when observer_status is VERIFIED.
- Updated runner-to-Mother and Mother-runtime tests to use actual snapshot-derived hashes.
- Full repository regression: **1,811 passed, 84 subtests passed**.
- git diff --check: passed.

## Safety boundary

This change only strengthens research-observation provenance. It does not change Range v2 thresholds, create strategy candidates, grant Mother selection authority, change Confirmation or Risk policy, activate Paper/Live, deploy, restart services, or place orders. Range v2 remains research-only and edge-not-proven.