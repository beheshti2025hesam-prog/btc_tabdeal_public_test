# HES Application — Read-only Delivery Smoke Audit
## 2026-12-08 10:36 UTC

This is a read-only smoke audit of the existing single VPS. No service, route, release pointer, source file, data, schedule, or policy was changed.

## What was proven locally

- `hes-readonly-dashboard.service` is enabled and active; main process is `/opt/hes-trade-agent/.venv/bin/python -m web.dashboard`, observed running since 2026-12-05 06:16 UTC.
- Dashboard binds locally at **127.0.0.1:8765**. The first attempted port 9011 was not the dashboard; it answered with an SSH banner. Do not treat 9011 as the app.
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

- The current dashboard pointer resolves to `releases/dashboard-brand-polish-20261126-v1`, manifest commit `6f03a3fd42adfec6ab2e425f6709ef456ede8ea8`. This is the deployed dashboard build observed, not proof that the newest Mother code is deployed.
- Dashboard service is active but no external/browser/mobile real-device acceptance was performed in this audit.
- Command Center history returned HTTP 401 without a session. This is consistent with auth protection, but authenticated end-to-end user-to-Mother interaction remains unverified because no credential was used or exposed.
- A public-facing test against localhost HTTPS returned Cloudflare 403; without the correct public hostname/origin this does not establish that the real public URL is broken or healthy. External reachability is not yet proven.
- The News endpoint returned HTTP 200 once, but its first finding showed age about 4,095 minutes while freshness was labeled `recent`; this apparent freshness/age inconsistency requires investigation. Do not let stale/ambiguous News evidence influence directional decisions.
- In a subsequent sequential smoke run, the candles endpoint remained 200 but the next endpoint returned HTTP 503; the run stopped at that point. Endpoint stability and exact failure payload need repeatable checks. No retries were made that could trigger side effects.
- `/health`, `/api/health`, and `/api/status` are not registered routes (404); do not use them as health probes.

## Delivery-first next steps

1. Inspect and validate the dashboard's actual registered API routes and freshness contracts; correct the transient 503 and News age/freshness mismatch in an isolated branch.
2. Run authenticated Command Center → Mother request → response/history E2E with a secure test credential, no real orders.
3. Validate external routing with the actual configured hostname, then browser/mobile rendering.
4. Prove the deployed dashboard is wired to the intended persisted Mother runtime and current data; build a signed release manifest and rollback test.
5. Run exact-head regression, security/access-control, live Gate.io freshness, and paper-only integration acceptance.
6. Only after all gates pass, seek explicit deployment authorization.

## Safety and date integrity

The last approved delivery date found in the accessible project history is 2026-11-26, which has elapsed by this audit date. No replacement date is invented. The application is not declared delivered. The user has stated the date must not change again; quality/security/real tests remain mandatory. No merge, deployment, live order, credential access, or production mutation was performed.
