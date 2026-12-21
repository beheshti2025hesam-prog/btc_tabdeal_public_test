# Gate.io Mother Snapshot External Witness V1

## Purpose

Provide an independently executed, reproducible source-data parity check for one pinned Mother market snapshot. The verifier runs on a GitHub-hosted runner, outside the HES VPS, and reads only Gate.io's public Spot candlestick endpoint.

## Pinned input

`docs/evidence/GATEIO_MOTHER_SNAPSHOT_WITNESS_INPUT_2026-12-21.json` binds:

- The exact Mother snapshot SHA-256 and audit SHA-256.
- Capture time, source, symbol and Mother decision.
- The Mother input-batch SHA-256 for each timeframe.
- The exact 240-candle time window and a canonical digest of exchange-value fields for 15m, 1h, 4h and 1m.

The canonical exchange-value digest includes open time, OHLC, base volume, quote volume and closed status. It deliberately excludes local observation timestamps and transport metadata, which an external exchange query cannot reproduce.

## External verification

The standalone verifier performs four bounded HTTPS GET requests to:

`https://api.gateio.ws/api/v4/spot/candlesticks`

For each timeframe it:

1. Requests public BTC_USDT Spot candles.
2. Selects the exact 240 pinned open timestamps.
3. Requires every timestamp to exist exactly once and every candle to be closed.
4. Recomputes the canonical exchange-value digest.
5. Compares it with the digest pinned from the Mother snapshot.
6. Records the raw Gate.io response SHA-256 and HTTP Date header.

Any missing, duplicate, unclosed or changed candle fails the witness. No order, account, private API or execution endpoint is used.

## Signed attestation

The branch-only GitHub Actions workflow runs on the isolated research branch. On a successful parity check, `actions/attest` creates a Sigstore-backed GitHub artifact attestation. The attestation subject is the pinned snapshot-input JSON; the custom predicate is the external witness report. The workflow uses least-privilege token permissions and actions pinned to immutable commit SHAs.

The report and attestation must be independently verified by a reviewer against the repository, workflow identity, input digest and Gate.io response hashes before this evidence is accepted.

## Scope and limitations

This proves only that the pinned 960 closed-candle exchange-value rows match a separate Gate.io Public Spot REST retrieval at witness time. It does not independently reconstruct local observation metadata or the Mother input-batch hashes; those remain preserved as references. It does not prove Mother runtime code integrity, strategy profitability, statistical win rate, News/Confirmation/Risk approval, Paper readiness, or live execution authority.

The workflow is research-only. It does not modify the VPS, production services, dashboard, policies, journals or exchange state. No order path is invoked.
