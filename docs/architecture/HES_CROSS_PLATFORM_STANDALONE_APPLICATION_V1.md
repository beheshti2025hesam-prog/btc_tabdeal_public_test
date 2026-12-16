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
- The route/method/query allowlist must be reconciled against the exact release before implementation.

**Tailscale Funnel** is the selected no-cost public-edge candidate. It provides the public HTTPS path on the existing tailnet-owned `.ts.net` hostname without requiring end users to install Tailscale. Funnel is transport only, not an identity provider; the single-user gateway password/session authenticates all routes. Use HTTPS 8443 so the current tailnet-only Tailscale Serve listener on 443 remains untouched. Funnel is not enabled; explicit owner approval and the gateway security gate are still required.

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
- The client build matrix passed at source SHA 4563a343f9bd1ec525a9b58f2d9914eefad75a91. The subsequent gateway/application documentation alignment commit requires a new exact-head CI run before merge.



## 11. Free public edge and gateway prototype — 2026-12-15

The user selected a no-cost path. Tailscale Funnel is now the chosen staging candidate instead of a paid-domain-dependent Cloudflare setup. It can provide a stable `.ts.net` HTTPS hostname on all Tailscale plans without requiring end users to install Tailscale. Funnel is beta and has non-configurable bandwidth limits. Since the current private Tailscale Serve listener owns port 443, the candidate public edge uses Funnel port 8443; the existing Serve configuration must not be changed.

A standard-library Python gateway prototype now exists at `apps/hes-gateway/gateway.py`, with policy tests at `apps/hes-gateway/test_gateway.py`. It binds to 127.0.0.1:8766 and proxies only to the existing 127.0.0.1:8765 dashboard. It requires a generated PBKDF2 password hash and a verified public Host setting; issues random Secure/HttpOnly/SameSite=Strict sessions; includes logout; limits routes, methods, query keys, request/response sizes and request rates; and preserves the dashboard CSP and original Host/Origin semantics. The separate Mother Chat application token is not stored or reused by the gateway.

The Tauri origin validator now allows HTTPS port 443 or 8443 only. Seven gateway policy tests passed on the VPS in an isolated temporary directory. No production checkout was modified, no gateway service or package was installed, no credential was generated, and Funnel was not enabled. Remaining gates: add full HTTP integration tests, reconcile the allowlist against the exact active dashboard release, obtain a user-chosen gateway password through the secure setup flow, complete CI and verify WebView cookie/session behavior on all three platforms.


## 12. Active-release verification and gateway tests — 2026-12-15

The live `dashboard-current` symlink was inspected read-only and resolved to `releases/hes-dashboard-forward-20261213-visual-first-v1`. Its exact route table and HTML asset references were reconciled against the gateway allowlist. The allowlist now includes the observed `/api/opportunity-performance` route and the two logo/emblem PNG assets; `/healthz`, retired `/api/signal`, unknown routes, methods and query keys remain blocked.

Nine gateway policy and HTTP integration tests passed on the VPS in an isolated temporary directory. They verify login/session cookie flags, password hashing, exact route policy, authenticated reverse proxying, preservation of Host/Origin and the dashboard CSP, Mother Chat cookie pass-through, logout/revocation and cross-origin POST rejection. The live production checkout, dashboard service, private Serve listener, firewall and trading runtime remain unchanged.

The exact-head client CI at source SHA 4563a343f9bd1ec525a9b58f2d9914eefad75a91 passed all four jobs: Rust/security/URL tests, Windows bundle, macOS bundle and Android debug APK. Full repository regression and the execution canary also passed after action refs were pinned. The subsequent documentation-only alignment commit requires a fresh exact-head CI run before merge.


## 13. Exact HES origin pin and client URL tests — 2026-12-15

The native bootstrap and Rust validator pin the first deployment to the existing Tailscale hostname `hes-app.tail27d155.ts.net`; arbitrary public domains and DNS aliases are rejected. Only HTTPS 443 and the dedicated Funnel candidate port 8443 are accepted. Changing the server hostname requires a reviewed client update. The pure ES-module URL policy passed 4/4 Node tests and the main JavaScript syntax check passed. The Rust client now uses the documented Tauri 2 mobile entry point in `lib.rs`, with desktop `main.rs` delegating to the same shared library. Cross-platform CI passed at source SHA 4563a343f9bd1ec525a9b58f2d9914eefad75a91; the documentation-only commit after that run still needs a fresh exact-head check.


## 12. Gateway ingress trust-boundary update — 2026-12-16

The original loopback TCP port 8766 plus PROXY v2 proposal is superseded. The gateway now uses only the AF_UNIX socket /run/hes-gateway/ingress.sock. systemd creates a 0700 DynamicUser-owned runtime directory and the socket is 0600. The gateway authenticates each connecting peer using SO_PEERCRED plus the exact root UID/GID and unified cgroup-v2 path of tailscaled.service before parsing HTTP.

The current VPS read-only preflight confirms tailscaled runs as root in /system.slice/tailscaled.service and the installed Tailscale 1.106.6 CLI supports Unix socket Funnel targets. PROXY v2 is not used with Unix sockets. Tailscale sets backend Host=localhost and overwrites X-Forwarded-Host with the original public Host; the gateway validates both and restores the public Host to the dashboard. After peer authentication, the gateway trusts the single canonical X-Forwarded-For value overwritten by Tailscale's reverse proxy; per-IP login throttling remains 10 attempts per 10 minutes, with a global fallback for missing/invalid values.

The public staging command, not executed by this change, is: sudo tailscale funnel --bg --https=8443 unix:/run/hes-gateway/ingress.sock. Existing tailnet-only Serve on 443 remains unchanged. Funnel stays disabled until explicit owner approval, real staging verification, negative local-process testing, exact-head CI and independent human review.
