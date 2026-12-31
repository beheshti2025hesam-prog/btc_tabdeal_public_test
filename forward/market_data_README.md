# Market Data → Normalized Candle Layer v1

This layer converts fresh Tabdeal trade observations into deterministic 15m candle inputs.

## Boundary

Raw trades → deterministic 15m candles → downstream feature/structure layers.

It does **not** contain:
- indicators
- thresholds
- signal rules
- risk rules
- outcomes
- historical Winner/Survivor logic

## Integrity rules

- `trade.sequence` is preserved only as opaque metadata.
- Every received trade is an independent event; no sequence-based deduplication.
- Event-time ordering uses the venue event timestamp, with local receive ordinal as a tie-breaker only.
- Local receive ordinal does not prove venue ordering or completeness.
- Source completeness remains UNKNOWN because Broadcast replay/gap recovery is undocumented.
- REST reconciliation is an approximate snapshot only and is not implemented as guaranteed recovery.
- Timestamps must be timezone-aware.
- Closed-candle construction must only use observations available by the candle close.
- Missing intervals are never silently fabricated.
- Price and volume retain source numeric precision.

## Important

The event-based normalizer is wired to the read-only observation path in staging. It does not enable the collector or any service. Snapshots are descriptive only: `decision_grade=false` and the observation gate remains false while source completeness is unknown.
