# HES Cross-Platform Standalone Application — Architecture V1

**Recorded:** 2026-12-15  
**Priority:** P1 permanent product workstream; existing P0 trading-evidence, capital-protection and security gates retain precedence.  
**Status:** APP0 complete; Tauri client bootstrap and cross-platform build matrix pass; gateway implementation/tests exist but are not deployed; real-device and release-signing acceptance remain pending.

## 1. Product decision

HES Trade Agent / Mother Agent must be delivered as independently installable applications for Windows, macOS and Android. A browser dashboard reachable only through a private Tailscale network is not the final product.

The existing dashboard remains the UI source of truth. All clients connect to one Mother Agent backend on the VPS. No client contains a trading engine, exchange credential, VPS/SSH key, Tailscale key or private API secret.

Required deliverables:
- Windows: signed installer (MSI/EXE or equivalent).
- macOS: signed/notarized DMG/PKG or equivalent.
- Android: signed APK; AAB when a store distribution channel is selected.
- One shared product experience, responsive layouts, Persian RTL and English/German/French LTR.
- No end-user requirement to install Tailscale or possess a private tailnet key.

## 2. Verified current-state inventory — 2026-12-15

The inventory was performed read-only against the single connected production VPS and the active dashboard release.

### Existing dashboard

- Active service: **hes-readonly-dashboard.service**.
- Runtime: Python ThreadingHTTPServer, entry point **web.dashboard**.
- Bind address: **127.0.0.1:8765**; it is not directly bound to a public interface.
- Active dashboard pointer: **/opt/hes-trade-agent/dashboard-current**, resolving to the immutable **releases/hes-dashboard-forward-20261213-visual-first-v1** tree.
- The page HTML is currently assembled in **web/dashboard.py**; frontend assets are **web/static/dashboard.js**, **dashboard.css**, **dashboard-visual-first.css**, **documentation.js** and **documentation.css**.
- TradingView Lightweight Charts 5.0.8 is bundled locally under **web/static/third_party**; chart rendering does not need a third-party runtime CDN.
- Existing routes include market candles, technical intelligence, precision entry, Strategy V2, Mother runtime, opportunity performance, journal, news, documentation and the bounded Mother chat.
- The dashboard is read-only for trading: no order-submit route; NO_TRADE_ONLY, execution_enabled=false and orders_placed=false remain required invariants.

### Access and security boundary

- Tailscale Serve currently publishes the dashboard as **tailnet-only**. This confirms why the current user workflow depends on private Tailscale access.
- The dashboard process is local-only. Do not bind port 8765 to the public interface and do not expose it directly.
- The current Mother Chat has a separate short-lived signed HttpOnly session. That is not equivalent to authentication for the complete dashboard API: the existing GET projections are not protected by a global end-user authentication layer.
- Therefore, switching Tailscale Serve to a public endpoint or embedding the existing URL in an app would be unsafe and would not satisfy the product requirement.
- No PWA manifest, service worker, Tauri/Electron/Capacitor project, native installer or APK was present in the active release during this inventory.
- Port 443 is currently occupied by Tailscale Serve. Any public edge design must preserve operator access and must not silently replace or disable the existing private control path.

### Repository and release safety

- The VPS checkout had 1,137 dirty/untracked entries on branch **feat/no-trade-counterfactual-maturity-v2** at observed HEAD **30794d906e2a**. It was not edited.
- The dashboard is served from a separately protected immutable release pointer. Production release pointers, service state, trading logic and data were not changed.
- GitHub PR #661 is an active presentation-only visual identity change. This workstream must not duplicate or overwrite its UI changes.
- The GitHub repository contains web/dashboard.py and the dashboard source. The older DNA note saying the frontend repository was unresolved is historical and is superseded by this verified source/release evidence; retain the old note as history, not as the current status.

## 3. Client technology decision — prototype, not final acceptance

**Selected for the first proof of concept: Tauri 2.**

Reason:
- One lightweight native shell can target Windows, macOS and Android.
- It uses each platform's maintained system webview: WebView2 on Windows, WKWebView on macOS and Android System WebView on Android.
- This avoids shipping a full Chromium runtime and avoids maintaining three separate frontends.
- The current dashboard can remain the same remote UI while the client shell supplies native installation and a safe connection bootstrap.

The prototype deliberately grants no filesystem, shell, credential-store or trading permissions to remote dashboard content. Its only native bootstrap action validates an HTTPS server origin and navigates to it. The configured server address is not a secret.

This is a candidate architecture until the prototype passes platform builds, remote-navigation restrictions, cookie/session behavior, Android back navigation, reconnect behavior and real-device tests. If any platform fails, compare alternatives before committing to a heavier or duplicated stack.

Official references:
- Tauri prerequisites and platform toolchains: https://v2.tauri.app/start/prerequisites/
- Tauri webview/runtime behavior: https://github.com/tauri-apps/tauri-docs/blob/v2/src/content/docs/reference/webview-versions.md
- Tauri configuration and external webview URLs: https://v2.tauri.app/reference/config/
- Tauri WebviewWindow API: https://v2.tauri.app/reference/javascript/api/namespacewebviewwindow/

## 4. Required client/server architecture

1. **Native client shell:** Tauri app installed on Windows/macOS/Android. It stores only the non-secret HES service origin and uses the platform webview.
2. **Public HTTPS edge / Secure API Gateway:** the only public application entry point. It must authenticate every protected dashboard/API request, apply least-privilege scopes, rate limits, origin/CSRF protections for stateful routes, short-lived revocable sessions and privacy-safe audit logs.
3. **Existing dashboard service:** remains loopback-only and read-only. The gateway proxies only explicitly allowlisted routes. It must not bypass current source, freshness, provenance, NO_TRADE or Risk Gate contracts.
4. **Mother Agent / HES core:** remains one backend on the VPS. No duplicated agent or strategy runtime is placed in the clients.

### Gateway requirements before public exposure

- HTTPS with a verified public origin and a managed certificate.
- Authentication across all dashboard projections, not only Mother Chat.
- Secure, HttpOnly, SameSite session cookies; short expiry and revocation.
- CSRF/origin checks for any stateful endpoint; rate limiting and request-size limits.
- Explicit route/method allowlist. Keep the existing read-only product read-only.
- No direct public route to port 8765, internal data paths, SSH, Tailscale or system services.
- Separate operator administration from end-user access. Tailscale remains for private maintenance only.
- The existing Tailscale Serve listener on 443 must not be displaced until a tested edge coexistence/cutover and rollback plan exists.
- Tailscale Funnel is selected as the no-cost public-edge candidate; it supplies a tailnet-owned `ts.net` hostname without a purchased domain. The staging candidate uses HTTPS port 8443 so the current private Tailscale Serve listener on 443 remains untouched. Funnel is beta, has non-configurable bandwidth limits and is not an identity provider. The gateway must authenticate every route independently. No public Funnel route is enabled yet.

## 5. Work breakdown and evidence gates

| ID | Deliverable | Current status |
|---|---|---|
| APP0 | Inventory actual dashboard, routes, assets, deployment and access model | **Completed — read-only evidence recorded above** |
| APP1 | Secure API Gateway contract, threat model, public edge and session lifecycle | Gateway code and 9 policy/HTTP integration tests are in the draft PR; deployment/public exposure remain blocked pending owner password setup and Funnel approval |
| APP2 | Tauri 2 shared client bootstrap and cross-platform build proof | Tauri 2 shared bootstrap complete; Android mobile entry point corrected; exact-head Windows/macOS/Android CI builds PASS |
| APP3 | Implement and test authenticated gateway; keep dashboard service private | Gateway implementation and 9 tests exist in apps/hes-gateway; not installed or deployed |
| APP4 | Build Windows, macOS and Android packages from the shared client | Windows/macOS bundles and Android debug APK generated by exact-head CI; release signing and real-device install acceptance pending |
| APP5 | Real-device installation, security, UX, reconnect, update/rollback, exact-head CI and independent review | Real-device, security and update/rollback acceptance pending |

## 6. Acceptance criteria

- Installable, launchable and independently testable Windows, macOS and Android deliverables exist.
- The end user does not need Tailscale or a private Tailscale key.
- All clients use the same authenticated HTTPS gateway and the same Mother Agent.
- Remote content has no native filesystem, shell, secret-store or trading capability.
- Existing dashboard sections, charts, Gate.io provenance, journal, data-quality, NO_TRADE and Risk Gate visibility are preserved.
- Offline/stale information is timestamped and explicitly labeled; offline mode never authorizes orders.
- Session expiry/revocation, rate limits, CSRF/origin behavior, route allowlisting, reconnect, platform compatibility, update/rollback and failure states pass tests.
- Exact-build CI and independent review evidence are available for the release commit.
- No merge, production deployment, service restart, public port exposure or trading permission change is implied by this prototype.

**Completion rule:** product status remains ACCEPTED / ROADMAP — NOT YET IMPLEMENTED until all three installable clients and the secure gateway pass the acceptance criteria.

## 7. Secure gateway design progress — 2026-12-15

The active dashboard route surface was rechecked read-only against the running release. The exact baseline allowlist, threat model, edge candidate, authentication boundaries, deployment and rollback gates are documented in:

**docs/architecture/HES_SECURE_ACCESS_GATEWAY_THREAT_MODEL_V1.md**

Important confirmed details:
- Public end-user requests must authenticate the complete HTML/static/API surface.
- Mother Chat has its own existing application token and short-lived session. This token is not the Tailscale private key and must not be copied into the native client or gateway.
- The gateway must preserve same-origin Host/Origin semantics for existing chat POST routes.
- Internal /healthz and retired /api/signal are excluded from public ingress.
- The route/method/query allowlist must be reconciled against the exact active dashboard release before implementation.

**Tailscale Funnel** is the selected no-cost public-edge candidate. It provides the public HTTPS path on the existing tailnet-owned `.ts.net` hostname without requiring end users to install Tailscale. Funnel is transport only, not an identity provider; the single-user gateway password/session authenticates all routes. Use HTTPS 8443 so the current tailnet-only Tailscale Serve listener on 443 remains untouched.

## 8. CI correction status

The exact-head client CI run at source SHA 4563a343f9bd1ec525a9b58f2d9914eefad75a91 completed successfully: Rust format and tests, gateway security tests, JavaScript syntax/URL policy tests, Windows bundle, macOS bundle and Android debug APK all passed. The full-repository regression gate and execution canary also passed after all workflow actions were pinned to immutable 40-character commit SHAs.

Three CI artifacts were produced from that exact source SHA:
- Windows artifact ZIP: 4,451,989 bytes; SHA-256 d080f9cee613bd794754ba72e2d6f5974bcace5050e6145fd59c93967defd0a0.
- macOS artifact ZIP: 5,448,991 bytes; SHA-256 65a1d161b61a4cf8894be0a298ab9d61c8edbfb400c21e5d4144bd46c3b548a5.
- Android debug artifact ZIP: 116,838,862 bytes; SHA-256 2d9adfc6e521409a7d86707f5c668e12a1220b73dffa5128f9aaf831196fc196.

These are CI build artifacts, not accepted release packages: no real-device installation has been performed, Windows/macOS signing/notarization is not configured, Android is a debug build, and the gateway is not deployed. A documentation-only alignment commit was added after this successful run; exact-head CI must pass again before merge. The PR remains draft/open/unmerged.

## 9. Native IPC security hardening

The Tauri prototype now defines one explicit custom permission for connect_to_server and one capability that applies only to the bundled local bootstrap window. No remote URL capability is configured. Remote dashboard content must therefore receive no native IPC permission; it can only render the server-hosted dashboard. The native command independently checks that the current window origin is still the local bootstrap before navigating.

This is defense in depth, not the final navigation policy. Once the official hostname is selected, the app must additionally pin that hostname and block unexpected redirects/popups and navigation to any other origin. Verify the capability behavior in all three platform builds and with an adversarial remote-origin test before acceptance.

Tauri security references:
- https://v2.tauri.app/security/capabilities/
- https://v2.tauri.app/security/runtime-authority/

The navigation guard has also been added: before configuration it permits only the local Tauri bootstrap origin; after configuration it permits only the exact selected HTTPS origin and rejects cross-origin redirects and local/private-origin navigation. The pure policy has adversarial unit tests. If the eventual Access login flow requires an additional origin, add only a reviewed exact origin after platform tests; never use a wildcard.

## 10. CI efficiency and latest hardening

- Tauri CLI installation in CI now uses the prebuilt official npm CLI package instead of compiling the CLI from source with Cargo on each platform.
- CI jobs have explicit time limits, a PR-scoped concurrency group, and a single pull_request trigger to avoid duplicate builds.
- All external GitHub Actions in the client workflow are pinned to immutable full commit SHAs, as required by the repository's workflow-action policy.
- The exact-origin navigation guard and local-only IPC capability are included in the branch.
- The client build matrix passed at source SHA 4563a343f9bd1ec525a9b58f2d9914eefad75a91. The subsequent gateway/application documentation alignment commit requires a fresh exact-head check before merge.

## 11. Gateway ingress trust-boundary update — 2026-12-16

The original loopback TCP + PROXY v2 ingress design is superseded. The deployed gateway uses only the AF_UNIX socket `/run/hes-gateway/ingress.sock`. systemd creates a 0700 runtime directory and the socket is 0600. The gateway authenticates each connecting peer using SO_PEERCRED plus the exact root UID/GID and unified cgroup-v2 path of `tailscaled.service` before parsing HTTP.

The current VPS read-only preflight confirms Tailscale 1.106.6, and the gateway validates Tailscale's backend Host/X-Forwarded-Host behavior before restoring the public Host to the dashboard. After peer authentication, it trusts only the canonical X-Forwarded-For value overwritten by Tailscale's reverse proxy; malformed or missing values use a global fallback rate-limit bucket.

## 12. Superseding operational status — 2026-12-16

This section supersedes earlier status statements in this document that describe the gateway as undeployed or Funnel as disabled. Those statements are retained as historical design snapshots, not the current operational state.

- **Gateway deployment:** `hes-gateway.service` is installed and active on the existing VPS. It accepts only the protected AF_UNIX ingress socket; no gateway TCP listener exists. The read-only dashboard remains loopback-only on `127.0.0.1:8765`.
- **Public staging:** the owner-authorized, temporary Tailscale Funnel route on HTTPS 8443 is active for bounded acceptance. Existing Tailscale Serve on 443 remains tailnet-only and was not changed. This is staging, not a production release.
- **Latest server-side smoke:** browser-like top-level GET `/_hes/login` returned 200; unauthenticated GET `/` returned 303 to login; evil Origin and same hostname with the wrong port returned 403; missing Fetch Metadata returned 403; OPTIONS returned 405. A plain curl without browser Fetch Metadata is expected to receive 403 and is not an availability failure.
- **Not yet proven:** valid-password login, cookie/session persistence and expiry, logout, full dashboard navigation and Android/desktop WebView behavior on real devices; external tailnet-client access to private Serve 443; signed production installers; backup/rollback and final resource-footprint acceptance.
- **Client CI baseline:** PR #663 exact head `3f924ba2a0e9fc0e065db744d06ea1ea5678b123` completed 33/33 GitHub Actions runs successfully. Windows and macOS bundles and an Android debug APK were produced. These are unsigned/debug CI artifacts, not production release packages. Any source change requires checking the new exact head; do not rerun successful builds without a source change.
- **Review and ownership:** the project is operated by the owner and ChatGPT. An adversarial model self-review is not represented as an independent human approval. Keep the PR Draft/unmerged until owner acceptance and all release gates are satisfied.
- **VPS resource snapshot:** the HES repository directory measured approximately 9.7 GB, close to the project target of less than 10 GB. The read-only breakdown found 48 worktrees (about 3.7 GB), staging (about 1.6 GB), releases (about 1.5 GB), Git objects (about 1.3 GB), archive (about 534 MB), forward (about 645 MB) and data (about 215 MB). The primary checkout has a heavily modified/untracked working tree. No worktree, release, staging, archive or Git object was deleted or pruned during this audit; any cleanup requires per-worktree dirty/branch/evidence checks and a recovery point first.
- **Safety:** no trading logic, Risk Gate, live execution, SSH, firewall, private 443, or production dashboard pointer was changed by this status reconciliation.

## 13. Delivery acceptance gates

1. Owner performs a real-device browser acceptance pass against the temporary staging route: login, session persistence across reload/reopen, expiry behavior, logout, full dashboard navigation, charts and static assets.
2. Owner verifies the existing private tailnet-only Serve path on 443 from a separate tailnet-connected device.
3. Windows and macOS production signing/notarization and Android release signing are configured; signed release packages are generated and verified.
4. Backup/rollback and resource-footprint acceptance pass without deleting unverified project evidence.
5. The final release commit passes exact-head CI and the owner explicitly accepts the release. Only then can the PR be considered for merge and production release.
