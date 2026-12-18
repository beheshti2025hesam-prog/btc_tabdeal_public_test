# HES Secure Access Gateway — Threat Model and Deployment Contract

**Recorded:** 2026-12-15  
**Status:** design baseline; no gateway deployed and no public origin configured.  
**Security rule:** the existing dashboard is not safe to publish directly.

## 1. Confirmed origin surface

The active dashboard is a Python ThreadingHTTPServer on 127.0.0.1:8765. It currently serves these paths:

### Publicly authenticated dashboard shell and static assets
- GET /
- GET /static/dashboard.css
- GET /static/dashboard-visual-first.css
- GET /static/dashboard.js
- GET /static/documentation.js
- GET /static/documentation.css
- GET /static/hes-mark.svg
- GET /static/hes-official-logo.png
- GET /static/hes-official-emblem.png
- GET /static/third_party/lightweight-charts/5.0.8/lightweight-charts.standalone.production.js
- GET of the exact bundled chart-library asset path (resolve its constant from the active release during implementation).

### Read-only dashboard API projections
- GET /api/candles (bounded symbol/interval query allowlist)
- GET /api/precision-entry
- GET /api/journal (bounded integer limit)
- GET /api/strategy-v2
- GET /api/opportunity-performance
- GET /api/mother
- GET /api/news
- GET /api/technical-intelligence (supported symbol allowlist)
- GET /api/documentation (lang restricted to fa, en, de, fr)
- GET /api/mother-chat/history (also requires the dashboard's existing Mother Chat session)

### Existing Mother Chat POST surface
- POST /api/mother-chat/session
- POST /api/mother-chat
- POST /api/mother-chat/logout
- POST /api/mother-chat/clear

All four require same-origin checks in the dashboard. Chat login additionally requires its existing application token; this token is not a Tailscale key. The gateway must preserve request Host and Origin semantics and HTTPS indication. It must not read, store, inject or expose the chat token.

### Explicitly excluded
- GET /healthz: internal health probe only; never publish.
- GET /api/signal: retired endpoint; keep its 410 response private or deny it at the gateway.
- Any unknown path, unlisted static asset, method, query key, upload, file path, admin endpoint, metrics endpoint or internal service route.
- All methods other than the exact allowlisted GET/POST above.

The route list must be reconciled against the exact release commit immediately before implementation. This document is a baseline, not a substitute for exact-head route tests.

## 2. Threat model

Protect against:
- unauthenticated Internet access to market, journal, Mother Agent or chat projections;
- accidental exposure of the dashboard loopback service or health endpoint;
- credential theft, replay, session fixation and session leakage;
- CSRF, cross-origin requests, host-header injection and spoofed forwarded headers;
- route/method/query smuggling and unintended proxy access to internal paths;
- oversized bodies, request floods, brute-force login and abusive chat requests;
- stale or misleading market information;
- an app update or remote page attempting to invoke native filesystem, shell, secret-store or trading capabilities.

## 3. Selected free public-edge candidate — Tailscale Funnel

The user explicitly selected a no-cost solution. Use Tailscale Funnel as the first staging candidate; no purchased domain, Cloudflare account or additional VPS is required.

Verified official constraints:
- Funnel is available on all Tailscale plans and currently remains in beta.
- It publishes a stable hostname under the tailnet's `.ts.net` domain; end users do not need Tailscale installed.
- Funnel accepts HTTPS ports 443, 8443 and 10000 only, and has non-configurable bandwidth limits.
- A port cannot be shared by Serve and Funnel at the same time. The existing private Tailscale Serve listener on 443 must remain untouched.
- Use Funnel HTTPS port 8443 for the gateway staging path, subject to confirming the actual public URL and Host header.
- Funnel is a transport/public edge, not an identity provider. Anyone who knows the URL can reach the gateway login page; the gateway must authenticate every dashboard route independently.

Chosen staging topology:
Internet → Tailscale Funnel HTTPS :8443 → authenticated Unix socket /run/hes-gateway/ingress.sock → HES Gateway → existing dashboard 127.0.0.1:8765.

Never point Funnel directly at port 8765. Do not expose the dashboard until the gateway's password/session layer, route allowlist, rate limits, CSRF/origin checks and platform cookie behavior pass review. Tailscale Serve on 443 remains tailnet-only for operator recovery.

Official references:
- Funnel availability, requirements and limitations: https://tailscale.com/docs/features/tailscale-funnel
- Funnel CLI and supported HTTPS ports: https://tailscale.com/docs/reference/tailscale-cli/funnel
- Funnel public exposure warning and setup: https://tailscale.com/docs/use-cases/application-testing/share-local-dev-server-with-internet

No Funnel has been enabled and no public route exists yet. The exact hostname, admin-policy approval and HTTPS port behavior must be confirmed before configuring the app origin.

## 4. Edge and origin requirements

- Keep hes-readonly-dashboard.service on 127.0.0.1:8765; do not bind it to 0.0.0.0.
- Run Tailscale Funnel only on HTTPS port 8443, targeting unix:/run/hes-gateway/ingress.sock; never target 8765 directly.
- Treat Funnel as transport/public reachability only. The gateway password and short-lived session are the authentication layer; Funnel does not supply user identity or an Access policy.
- Keep existing Tailscale Serve on 443 tailnet-only and untouched for private operator administration and recovery.
- Do not install cloudflared, Caddy or Nginx for the first implementation; the Python gateway already enforces the route/method/query allowlist. Add another proxy only if a verified acceptance gap requires it.
- Do not change the existing port 443 listener, firewall, SSH, or service definitions as part of this design stage.
- Keep the dashboard origin unreachable from the public interface; tunnel is the only public ingress.
- Validate origin request headers and forwarded-protocol behavior through a staging hostname before production.

## 5. Authentication and request policy

Tailscale Funnel is the public transport edge only; it is not an identity provider. The gateway's single-user password hash and short-lived Secure/HttpOnly/SameSite session protect every dashboard route. The dashboard's Mother Chat token remains a separate app-level authorization factor; the gateway must not read or store it. Never reuse a Tailscale key as an app credential.

- Every HTML, JS, CSS, image and API request must pass through Access.
- Do not cache authenticated HTML, API projections, journal or chat responses at the edge; configure bypass/no-store for all dynamic and session-bearing paths.
- Enforce same-origin requests. Reject unexpected Origin, Host, forwarded-host and cross-site fetch metadata.
- Restrict methods and exact routes to the allowlist above.
- Reject duplicate or unknown query parameters; validate values and maximum lengths.
- Bound request body size and read time; permit JSON only on the exact chat POST routes.
- Apply authentication, request-size, concurrency and rate limits at the gateway; Funnel provides no identity policy or application rate limit.
- Do not trust client-supplied identity headers or arbitrary X-Forwarded-* / CF-* headers. Use the fixed gateway public-host configuration and verified Funnel ingress path only.
- Never trust arbitrary X-Forwarded-* or CF-* headers arriving directly from a client.
- Use HTTPS at the public edge, secure cookies, HttpOnly, SameSite=Strict where compatible, short sessions and revocation.
- Add privacy-minimal audit events: timestamp, route, outcome, coarse request ID; do not log cookies, PINs, chat token, message bodies, keys or market account secrets.

## 6. Native client boundary

- Native client stores only the public HES origin, never an identity credential or API secret.
- The remote dashboard receives no Tauri filesystem, shell, process, clipboard, credential-store or trading permissions.
- Only the local bootstrap screen may invoke the one-time native navigation command.
- Restrict navigation to the configured HTTPS origin after bootstrap; block arbitrary external redirects/popups and unknown origins.
- Test Access OTP login and cookie persistence inside Windows WebView2, macOS WKWebView and Android System WebView. If a platform cannot safely complete the Access flow, use a reviewed system-browser authentication handoff; do not weaken Access.
- App logout must clear the Access session/cookies and the separate Mother Chat session where applicable.

## 7. Rollout and rollback gates

1. Confirm Tailscale admin policy explicitly permits Funnel and the exact ts.net hostname.
2. Configure the gateway password hash and public-host value through a root-only environment file; never place the plaintext password in the repository or logs.
3. Take a recovery checkpoint and verify rollback to the current tailnet-only path.
4. After explicit owner approval, enable Funnel only on HTTPS 8443, targeting unix:/run/hes-gateway/ingress.sock; leave Serve 443 unchanged.
5. Verify unauthenticated external requests receive only the login page; every API/static path requires a valid session.
6. Verify the correct password succeeds, wrong passwords fail, sessions expire/revoke, logout clears cookies, and rate limits and CSRF/origin checks work.
7. Verify allowlisted routes, blocked paths, methods, query keys, body/response limits, no-store behavior and the Mother Chat token boundary.
8. Verify login/session/cookie behavior on Windows, macOS and Android WebViews.
9. Confirm the dashboard remains loopback-only and no public inbound port is opened; verify rollback.
10. Obtain independent security review and exact-head CI before production approval.

At any failure, remove/disable the staging route and retain the existing Tailscale-only access. Never solve a failed test by publishing port 8765 or disabling authentication.

## 8. Acceptance

The gateway is NOT ACCEPTED until the complete route/method allowlist, Access default-deny policy, public-edge tests, origin isolation, session behavior, logs/privacy, native app compatibility, rollback and independent review all pass. Until then the current dashboard remains tailnet-only and the app is a prototype.

## 9. Minimal edge topology to validate

Selected staging topology:

Internet → Tailscale Funnel HTTPS :8443 → HES Gateway 127.0.0.1:8766 → existing dashboard 127.0.0.1:8765.

No additional Caddy, Nginx or cloudflared proxy is required for the first implementation. The gateway is the only public application origin and must enforce exact routes/methods/query keys, block /healthz and retired routes, bound request/response sizes, and preserve original Host/Origin and HTTPS semantics for Mother Chat.

Funnel is not an identity gate. The gateway password and session are mandatory on every protected route. The gateway listens only on the authenticated AF_UNIX socket /run/hes-gateway/ingress.sock; the dashboard stays on 127.0.0.1:8765; the existing Tailscale Serve listener on 443 remains untouched. Do not trust arbitrary forwarded headers. Tailscale ingress and Host behavior must be verified before enabling Funnel.

No package install, service creation or public exposure is authorized by this design note. The gateway code and systemd template remain drafts until exact-head CI, independent review, a recovery checkpoint and explicit owner approval.

## 10. Host preflight — read-only result

A second read-only check on the sole production VPS confirmed:
- Historical preflight found cloudflared, Caddy and Nginx absent; none is required for the selected Funnel-to-Python-gateway topology.
- the dashboard still listens only on 127.0.0.1:8765;
- the wildcard local :443 listener is currently owned by Tailscale Serve, which remains tailnet-only and forwards to 127.0.0.1:8765;
- UFW is not installed (this does not prove that no firewall policy exists; firewall policy must be inspected separately before any rollout).

No package was installed, no service was created, no port was opened, and no existing listener was changed. Before selecting Caddy/Nginx, inspect existing nftables/iptables policy and choose the smallest maintainable route-filter proxy.



## 11. Free Funnel gateway implementation — 2026-12-15

A standard-library Python gateway candidate has been added under `apps/hes-gateway/`. It binds only to 127.0.0.1:8766 and proxies to the existing 127.0.0.1:8765 dashboard. It requires a PBKDF2-HMAC-SHA256 password hash, issues random Secure/HttpOnly/SameSite=Strict eight-hour in-memory sessions, supports logout, applies request/body/response limits and rate limits, and enforces an exact read-only route/method/query allowlist. It preserves the dashboard CSP and original Host/Origin semantics needed by Mother Chat. It does not read or store the separate Mother Chat application token.

The native client URL validator now permits only HTTPS port 443 or the dedicated Funnel candidate port 8443; all other nonstandard ports remain rejected.

Seven gateway policy tests have been executed on the VPS in an isolated temporary directory and passed. The gateway is not installed or running; no password hash, service, package, public route, port, firewall or Tailscale Serve setting has been changed. Exact active-release route reconciliation, full HTTP integration tests, CI and cross-platform cookie tests remain release blockers.


## 12. Exact active-release route reconciliation — 2026-12-15

Read-only inspection of the live symlink `dashboard-current` resolved to `releases/hes-dashboard-forward-20261213-visual-first-v1`. Its actual `web/dashboard.py` route table and HTML asset references were checked directly. The gateway allowlist now includes the observed active GET surface:
- `/`, `/api/candles`, `/api/precision-entry`, `/api/journal`, `/api/strategy-v2`, `/api/opportunity-performance`, `/api/mother`, `/api/news`, `/api/technical-intelligence`, `/api/documentation`, `/api/mother-chat/history`;
- the exact observed CSS, JavaScript, logo/emblem PNG, SVG mark and bundled Lightweight Charts asset paths;
- the four exact existing Mother Chat POST paths.

The gateway intentionally excludes `/healthz`, `/api/signal`, every other method, unknown query keys, duplicate query keys, unsupported symbols/timeframes/languages, and unknown static paths. The source branch's dashboard implementation was not used as a substitute for this live-release check.

The gateway test suite now includes 9 passing tests on the production VPS using an isolated temporary directory and loopback mock upstream. The integration tests verify login/session cookie flags, password verification, authenticated proxying, preservation of Host/Origin and existing CSP, Mother Chat cookie pass-through, logout/revocation, and cross-origin POST rejection. No files in the production checkout were modified.


## 13. Gateway concurrency and client-origin hardening — 2026-12-15

The gateway now caps concurrent request handlers at 32, applies a 10-second client socket read timeout, rejects duplicate Host/Origin/Fetch-Site/Content-Type headers, and handles the existing bodyless Mother Chat logout contract. Its nine policy/HTTP integration tests passed again after these changes. The client now pins the exact current `ts.net` hostname and only allows HTTPS 443/8443; four Node URL-policy tests and ES-module syntax validation passed. The sandboxed systemd unit is a template only. Funnel remains disabled and the dashboard remains tailnet-only.


## 14. Local PROXY v2 sender trust boundary — 2026-12-15

The PROXY v2 parser validates that the TCP peer is loopback, but loopback address validation alone does **not** authenticate the connecting process as Tailscale. Any other local process that can connect to 127.0.0.1:8766 could send a forged PROXY v2 preamble and rotate the claimed source IP, weakening per-IP brute-force throttling. The gateway password remains required, but this is a real local-origin trust boundary.

Before enabling Funnel:
- Restrict local TCP access to port 8766 to the actual Tailscale ingress process using a verified host firewall/socket-owner or equivalent control; do not assume 127.0.0.1 means Tailscale-only.
- Confirm the Tailscale process identity on the actual VPS before choosing the rule; do not hardcode an assumed UID.
- Test that an unprivileged local process cannot connect or spoof a PROXY v2 source, while real Funnel ingress still works.
- If the host cannot enforce this distinction safely, replace the trust design with an authenticated local ingress boundary before public exposure.

No firewall or host configuration has been changed. Funnel remains disabled. This is an additional release blocker, not a reason to weaken the gateway password or publish the dashboard directly.


### Read-only VPS validation of the local boundary

The sole HES VPS was inspected without changing host configuration:
- tailscaled runs as root (systemd User is unset; observed process user is root).
- The active inet filter input chain currently accepts all loopback traffic with an unconditional iifname "lo" accept; therefore, if the Gateway were installed on 127.0.0.1:8766, that current rule would not distinguish Tailscale from another local process.
- Port 8766 is currently not listening and the Gateway is not installed.

This confirms the local-origin concern is applicable to the actual host, not merely theoretical. Before deployment, add and validate a narrowly scoped local-output/socket-owner restriction so only the verified Tailscale daemon identity can connect to TCP 8766, or implement an equivalent authenticated local ingress boundary. Preserve the existing 443 Serve path and all current firewall rules except a separately reviewed minimal rule. Test both an allowed Tailscale connection and a denied unprivileged local connection. No firewall rule was added or changed.


## 15. Authenticated Unix-socket ingress — 2026-12-16 (supersedes TCP/PROXY v2 design)

The previous TCP 127.0.0.1:8766 + PROXY v2 design is rejected and must not be deployed. Loopback identifies an address, not the process that connected; a local process could forge a PROXY v2 source address. No firewall exception or trust-on-loopback workaround is accepted.

### Selected boundary

Internet → Tailscale Funnel HTTPS :8443 → unix:/run/hes-gateway/ingress.sock → HES Gateway → dashboard 127.0.0.1:8765.

- The gateway has no TCP listener and accepts only AF_UNIX stream connections.
- systemd creates /run/hes-gateway as a DynamicUser-owned 0700 RuntimeDirectory; the socket is 0600. An ordinary local user cannot traverse the directory or connect.
- Before parsing HTTP, the gateway reads SO_PEERCRED and requires the expected peer PID/UID/GID. It then reads /proc/<pid>/cgroup and requires the exact unified cgroup path configured for tailscaled.service.
- On the current VPS, read-only checks confirmed tailscaled runs as root:root in /system.slice/tailscaled.service, and the DynamicUser-like SentinelX account can read /proc/<pid>/cgroup. The peer check fails closed if SO_PEERCRED, /proc metadata or cgroup-v2 identity is unavailable.
- A different local process, even if it can reach the socket path, is rejected unless it has the trusted root identity and exact tailscaled systemd cgroup. Root compromise is outside this host-local threat model.
- PROXY v2 is removed. The gateway trusts only the single canonical X-Forwarded-For value overwritten by the authenticated Tailscale reverse proxy; no client-supplied or arbitrary forwarded identity header is trusted.
- Tailscale's Unix-socket reverse proxy sets backend Host=localhost and overwrites X-Forwarded-Host with the original public Host. The gateway requires exactly Host=localhost and one matching X-Forwarded-Host, validates Origin, then restores the public Host when forwarding to the dashboard.
- After the Unix peer is authenticated, Tailscale's reverse proxy overwrites X-Forwarded-For with the observed source IP. The gateway parses exactly one canonical IP and applies 10 attempts per 10 minutes per source. Missing, invalid or multi-value input uses a global fallback bucket, plus the existing per-session limits.
- The dashboard remains at 127.0.0.1:8765. The existing private Serve path on 443 remains unchanged. No firewall or SSH change is required by this design.

### Compatibility evidence

The installed HES VPS Tailscale CLI is 1.106.6. Its read-only help explicitly supports Unix domain socket targets for Funnel. Tailscale documents PROXY protocol for TCP forwarding; current Tailscale source rejects PROXY protocol when the backend is a Unix socket. The selected HTTP reverse-proxy mode therefore uses the Unix socket without PROXY v2.

References:
- https://tailscale.com/docs/reference/tailscale-cli/funnel
- https://github.com/tailscale/tailscale/blob/v1.106.6/cmd/tailscale/cli/serve_v2.go
- https://github.com/tailscale/tailscale/blob/v1.106.6/ipn/ipnlocal/serve.go (addProxyForwardedHeaders overwrites X-Forwarded-For from the authenticated Serve/Funnel source address)
- https://man7.org/linux/man-pages/man7/unix.7.html

### Required negative and staging tests

1. Unit/integration tests prove an ordinary local process is rejected before HTTP parsing; a mocked peer with the exact root UID/GID and tailscaled cgroup is accepted by the predicate.
2. A real local negative test must attempt a connection from outside tailscaled.service and confirm immediate close.
3. After explicit owner approval only, a real Funnel staging test must verify the Unix-socket route, public Host/Origin, login/session/logout, global throttling, exact route allowlist, and that Serve 443 remains unchanged.
4. Funnel remains disabled until the real staging test and independent human review pass. No public endpoint, password, service or host firewall change is authorized by this source update.
