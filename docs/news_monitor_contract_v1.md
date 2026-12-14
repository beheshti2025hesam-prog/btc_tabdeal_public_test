# HES News Monitor v1 — Runtime Contract

**Status:** candidate implementation; not deployed until the containing dashboard release passes its approval and deployment gates.

## Purpose

Run the existing `NewsIntelligenceBrain` continuously inside the existing read-only dashboard process. This adds a scheduler and durable evidence snapshot; it does not add a second news engine, orchestrator, decision journal, or market-data source.

## Fixed boundaries

- Gate.io Public Spot remains the sole canonical source for live market data, candles, indicators and chart input.
- Gate.io announcements are consumed only as venue-operational news by the existing news engine. They are not chart or market-price data.
- The trading venue adapter remains execution/order-status only.
- News is context and a veto input. It cannot originate LONG/SHORT, override confirmation or Risk Gate, or authorize an order.
- Source coverage remains exactly what the qualified registry says. Partial coverage is shown as partial; disabled or unqualified publishers are not fetched.

## Lifecycle and polling

- The monitor starts with the existing dashboard service process and stops when that process shuts down.
- It performs one immediate poll at startup, then polls every 300 seconds (5 minutes) by default.
- `HES_NEWS_MONITOR_INTERVAL_SECONDS` may be set from 15 to 3600 seconds.
- The same lock serializes monitor polls and request-time cache misses, preventing duplicate concurrent source fan-out.
- The legacy `/api/signal` V1 route is retired with HTTP 410 and is not polled by the dashboard. News Radar is displayed as context-only evidence; Strategy Policy V2 remains the canonical decision/report path and does not consume News as a directional authorization input in this release.

## Durable evidence

Default snapshot: `/var/lib/hes-news-monitor/news_brief_latest.json`. Override with `HES_NEWS_MONITOR_SNAPSHOT`. The staged `30-news-monitor-state.conf.example` systemd drop-in declares `StateDirectory=hes-news-monitor` (mode `0750`), preserving the existing base unit and read-only release tree while granting only the dashboard process access to its monitor state.

Each atomic snapshot contains:
- schema version `hes.news_monitor_snapshot.v1`;
- poll status, interval, last poll, last fully successful poll, and last error type;
- market/symbol/venue/timeframe context;
- the full versioned news brief, per-source health (`ok`, `ok_empty`, `failed`) with explicit `international`/`domestic`/`venue` scope, item counts, newest publication timestamps, available feed digests, source provenance and source failures;
- SHA-256 digest of the canonical brief JSON and a separate SHA-256 digest covering the complete snapshot envelope, including monitor health metadata.

The writer uses a same-directory temporary file, flush/fsync, and atomic replace. The reader validates schema, both digests, status, timezone-aware timestamp, future-clock tolerance, and maximum age. Per-source telemetry distinguishes a successful empty feed from a failed fetch; an empty feed is never silently reported as a source failure.

## Health states

- `OK`: the configured sources were polled without source failures. This does **not** mean news coverage is comprehensive; the market profile still carries its qualified coverage status.
- `DEGRADED`: the poll completed but one or more configured sources failed. Failures remain visible in the brief provenance and the last fully successful poll is retained.
- `BLOCKED`: the registry, collector, or snapshot persistence failed. No fresh brief is exposed as healthy.
- A missing, corrupt, future-dated, or stale snapshot makes `GET /api/news` return HTTP 503 with `fail_closed=true`, `execution_enabled=false`, and `orders_placed=false`.

## Operational limits

This is a process-owned worker, not a separate systemd unit. It is supervised by the already-running dashboard service; systemd restart of that service restarts the monitor. It does not create new host services or widen SentinelX service policy. The snapshot directory is provisioned by systemd's `StateDirectory` mechanism via the optional dashboard-service drop-in; no project/release path is made writable.

The monitor is single-context in this release (crypto / BTCUSDT / Gate.io / 15m). Adding another asset or venue requires an explicit qualified market profile and context registry; do not silently broaden the source fan-out.

## Acceptance gates

1. Unit tests cover atomic snapshot creation, digest verification, source degradation, poll failure, last-success preservation, invalid interval, and future timestamps.
2. Dashboard tests cover `/api/news` success and fail-closed stale/missing snapshots.
3. CI runs Python compilation, news-brain/veto/monitor/dashboard regression, and JavaScript syntax checks on the exact branch head.
4. Full repository regression and independent review must pass after the stacked base is accepted.
5. Deployment must use the approved release pointer/rollback process. Do not mutate the dirty working checkout, activate services outside the existing dashboard process, or enable trading as part of this change.

## Unified publication-freshness contract

The news brain and the continuous source monitor use the same publication-age windows:

- `fresh`: age from -5 minutes (clock-skew tolerance) through 180 minutes.
- `aging`: older than 180 minutes and no older than the configured maximum age (72 hours by default).
- `stale`: older than the configured maximum age; the brain drops these findings, while the monitor reports the source as stale.
- `future` / `future_timestamp`: publication time more than 5 minutes ahead of the monitor/analysis clock.
- Missing or unparsable publication time remains `unknown`; transport `failed` and successful `empty` remain separate statuses.

Only `fresh` high-impact items inside the explicit 180-minute confirmation window can require a new confirmation check. `aging` items remain context only and cannot hard-veto a current setup. The legacy `recent` item label remains accepted by downstream readers for older snapshots, but the canonical writer no longer emits it.
