# HES Dashboard — Cross-Platform Application Contract

**Status:** mandatory product requirement accepted 2026-12-15; implementation in progress.

The dashboard is the shared UI foundation for installable Windows, macOS and Android clients. A responsive browser page alone does not satisfy this requirement.

## Current verified dashboard facts

- Python web.dashboard serves the UI and JSON projections.
- HTML is currently assembled in web/dashboard.py; JS/CSS and the bundled Lightweight Charts library are served from web/static.
- The active dashboard service binds to loopback port 8765.
- Tailscale Serve is currently tailnet-only.
- Existing dashboard GET projections do not have a global end-user authentication layer. The bounded Mother Chat session is separate and does not protect every API.
- No PWA manifest, service worker or native client project was present in the active dashboard release at inventory time.

## Binding rules

1. Keep the existing dashboard and chart/data contracts. Reuse before rewriting.
2. Use one shared client shell and one Mother Agent backend.
3. Do not expose port 8765 publicly. All end-user traffic must pass through a separately authenticated HTTPS gateway.
4. Tailscale is for private operator administration, not normal end-user access.
5. Never place VPS, SSH, Tailscale, exchange or API secrets in browser code or client binaries.
6. Keep the dashboard read-only. No client can create orders, change policy, bypass Risk Gate or write the canonical journal.
7. Offline data must show its timestamp and stale/cached state; it cannot imply live connectivity or authorize execution.
8. Preserve all sections, Persian RTL, LTR locales, accessibility, chart provenance, NO_TRADE and Risk Gate visibility.

## Delivery sequence

- APP0: actual frontend/backend/deployment/access inventory — completed 2026-12-15.
- APP1: secure gateway, authentication, sessions, allowlisted routes and public edge — in progress.
- APP2: Tauri 2 client bootstrap proof of concept — started in apps/hes-client.
- APP3: gateway implementation and security tests.
- APP4: Windows, macOS and Android installable packages.
- APP5: real-device acceptance, independent review, controlled release and rollback.

See the canonical cross-platform architecture: ../architecture/HES_CROSS_PLATFORM_STANDALONE_APPLICATION_V1.md


## Signed auto-update and stable identity — mandatory

- One-time install/migration, then safe update-in-place without uninstalling the previous application. Preserve app data, settings and valid device sessions.
- Android uses native package installation with the same package ID and permanent signing certificate; download can be automatic, while OS confirmation may be required. Do not promise silent install on ordinary devices.
- Windows/macOS use signed Tauri v2 updater packages and pinned public verification keys. Desktop updater support must not be assumed for Android.
- Reject invalid signatures, wrong identity, corrupt/incomplete packages and downgrade attempts. Failed updates leave the installed version usable.
- Defer restart during critical activity; expose update status, size/version, verification and actionable failure states.
- Keep private signing keys outside Git and logs; use approved secret storage and encrypted recovery backups.
- Release evidence includes exact source commit, version, signer fingerprint/key ID, CI run, artifact SHA-256, test and recovery evidence.
- Stable baseline cannot be locked until signed upgrade, settings/session preservation and recovery pass on real target devices.

Canonical release contract: `../release/HES_UPDATE_AND_RELEASE_GOVERNANCE_V1.md`.
