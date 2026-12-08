# HES Application — Read-only Delivery Smoke Audit
## 2026-12-08 10:36 UTC

This is a read-only smoke audit of the existing single VPS. No service, route, release pointer, source file, data, schedule, or policy was changed.

## What was proven locally

- `hes-readonly-dashboard.service` is enabled and active; main process is `/opt/hes-trade-agent/.venv/bin/python -m web.dashboard`, observed running since 2026-12-05 06:16 UTC.
- Dashboard binds locally at **127.0.0.1:8765**. Port 9011 was not the dashboard; it answered with an SSH banner. Do not treat 9011 as the app.
- `GET /` on 8765 returned HTTP 200, HTML title HES Trade Agent, viewport meta, multilingual UI choices (English/Persian/German/French), official emblem assets, Gate.io Public Spot labeling, chart library, and Command Center navigation.
- Dashboard CSS, JS, documentation assets, chart library all returned HTTP 200.
- Dashboard HTML sets restrictive CSP, X-Content-Type-Options nosniff, X-Frame-Options DENY, no-store, Referrer-Policy no-referrer, and restrictive Permissions-Policy.
- `GET /api/candles?symbol=BTCUSDT&interval=1m` returned HTTP 200 with `status=ok`, `source=gateio_public_spot`, `source_reader=global_market_data_reader_v1`, verified symbol mapping, `feature_ready=true`, and `execution_enabled=false/orders_placed=false`. At first sample latest age was 35.384 seconds; a later sample was 65.926 seconds.
- `GET /api/strategy-v2` returned HTTP 200, `status=VERIFIED`, fresh report (about 14.4 sec old), UPTREND regime, but decision `NO_TRADE`, zero active candidates, no resolved win-rate, and target policy `NOT_MET`.
- `GET /api/mother` returned HTTP 200 and runtime mode `LIVE_DATA_RUNTIME_SPECIALISTS`, but status `BLOCKED_RISK_VETO`, decision `NO_TRADE`, with confirmation/risk gates not passed. Execution remained disabled and no orders were placed.
- `GET /api/technical-intelligence?symbol=BTCUSDT` returned HTTP 200, `status=VERIFIED`, source Gate.io public spot.
- `GET /api/journal?limit=3` returned HTTP 200 and journal `status=VERIFIED`, 2,876 total events / 2,694 decision events.
- `GET /api/documentation?lang=fa` returned HTTP 200 with Persian documentation.

## Gaps / blockers

- Dashboard pointer resolves to `releases/dashboard-brand-polish-20261126-v1`, manifest commit `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`. This is the deployed dashboard build observed, not proof newest Mother code is deployed.
- No external/browser/mobile real-device acceptance was performed.
- Command Center history returned HTTP 401 without a session. Authenticated end-to-end user-to-Mother interaction remains unverified; no credential was used or exposed.
- A public-facing test against localhost HTTPS returned Cloudflare 403; without correct public hostname/origin this does not establish whether real public URL is healthy. External reachability is unproven.
- News endpoint returned HTTP 200 in repeated checks; first finding age was ~4,100 minutes but its item-level freshness was labeled `recent`. Source-level freshness uses different thresholds: `news_monitor.py` classifies >72 hours as `stale`, while `news_brain.py` labels every age >180 minutes as `recent` with no upper bound. This is a confirmed semantic inconsistency between item and source freshness. Do not let stale/ambiguous News evidence influence directional decisions until the contract is unified and tested.
- The earlier sequential HTTP 503 was not reproduced in two read-only sequential cycles (14 endpoint calls; all returned HTTP 200). This does not prove the transient is fixed; retain it as an intermittent stability risk and add repeatable regression/observability.
- `/health`, `/api/health`, and `/api/status` are not registered routes (404); do not use them as health probes.

## Delivery-first next steps

1. Inspect registered API routes and freshness contracts; correct transient 503 and News age/freshness mismatch in an isolated branch.
2. Run authenticated Command Center → Mother request → response/history E2E with secure test auth, no real orders.
3. Validate external routing with actual configured hostname, then browser/mobile rendering.
4. Prove dashboard is wired to intended persisted Mother runtime and current data; build release manifest and rollback test.
5. Run exact-head regression, security/access-control, live Gate.io freshness, and paper-only integration acceptance.
6. Seek explicit deployment authorization only after all gates pass.

## Safety and immutable date

Canonical approved delivery date: **1 Bahman 1405 / Thursday 21 January 2027**. The previously recorded dates 19 November 2026 and 26 November 2026 are obsolete and must not be used. The approved reverse plan is documented in `FIXED_DELIVERY_CRITICAL_PATH_2026-12-08.md`. The app is not declared delivered. No merge, deployment, live order, credential access, or production mutation was performed.
