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
Internet → Tailscale Funnel HTTPS :8443 → loopback gateway 127.0.0.1:8766 → existing dashboard 127.0.0.1:8765.

Never point Funnel directly at port 8765. Do not expose the dashboard until the gateway's password/session layer, route allowlist, rate limits, CSRF/origin checks and platform cookie behavior pass review. Tailscale Serve on 443 remains tailnet-only for operator recovery.

Official references:
- Funnel availability, requirements and limitations: https://tailscale.com/docs/features/tailscale-funnel
- Funnel CLI and supported HTTPS ports: https://tailscale.com/docs/reference/tailscale-cli/funnel
- Funnel public exposure warning and setup: https://tailscale.com/docs/use-cases/application-testing/share-local-dev-server-with-internet

No Funnel has been enabled and no public route exists yet. The exact hostname, admin-policy approval and HTTPS port behavior must be confirmed before configuring the app origin.

## 4. Edge and origin requirements

- Keep hes-readonly-dashboard.service on 127.0.0.1:8765; do not bind it to 0.0.0.0.
- Run cloudflared as a separate least-privilege service, with its tunnel credential file root-owned and mode 0600; never commit or print its token.
- Route only the chosen public hostname to the loopback dashboard origin.
- Apply an Access self-hosted app policy with an explicit allowlist containing only the user's approved identity. Default deny; do not allow all emails or all visitors.
- Preserve Tailscale for private operator administration and recovery.
- Do not change the existing port 443 listener, firewall, SSH, or service definitions as part of this design stage.
- Keep the dashboard origin unreachable from the public interface; tunnel is the only public ingress.
- Validate origin request headers and forwarded-protocol behavior through a staging hostname before production.

## 5. Authentication and request policy

Cloudflare Access is the outer end-user identity gate. The dashboard's Mother Chat token remains a separate app-level authorization factor unless a separately reviewed migration removes it. Never reuse the Tailscale key as an app credential.

- Every HTML, JS, CSS, image and API request must pass through Access.
- Do not cache authenticated HTML, API projections, journal or chat responses at the edge; configure bypass/no-store for all dynamic and session-bearing paths.
- Enforce same-origin requests. Reject unexpected Origin, Host, forwarded-host and cross-site fetch metadata.
- Restrict methods and exact routes to the allowlist above.
- Reject duplicate or unknown query parameters; validate values and maximum lengths.
- Bound request body size and read time; permit JSON only on the exact chat POST routes.
- Apply rate limits to authentication and chat at the edge and origin.
- Strip client-supplied identity headers and trust Access identity headers only when they originate from the verified tunnel path.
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

1. Confirm user-owned domain and Cloudflare account.
2. Create a staging hostname and Access policy; no production route yet.
3. Deploy tunnel only after a recovery checkpoint; do not touch the existing Tailscale Serve listener.
4. Verify Access default-deny behavior from an unauthenticated external network.
5. Verify the approved identity can log in, and unapproved identities cannot.
6. Verify all allowlisted routes, blocked routes, methods, headers, body limits, no-store behavior and chat token boundary.
7. Verify app login/session/cookie behavior on all three platforms.
8. Verify origin is still loopback-only and no public inbound ports were opened.
9. Independent security review and exact-head CI.
10. Controlled production cutover with a documented rollback to the current tailnet-only workflow.

At any failure, remove/disable the staging route and retain the existing Tailscale-only access. Never solve a failed test by publishing port 8765 or disabling authentication.

## 8. Acceptance

The gateway is NOT ACCEPTED until the complete route/method allowlist, Access default-deny policy, public-edge tests, origin isolation, session behavior, logs/privacy, native app compatibility, rollback and independent review all pass. Until then the current dashboard remains tailnet-only and the app is a prototype.

## 9. Minimal edge topology to validate

Preferred low-operations topology for a staging proof:

Internet → Cloudflare Access identity gate → Cloudflare Tunnel → loopback path-filter proxy (Caddy or Nginx on 127.0.0.1:8766) → existing dashboard (127.0.0.1:8765).

This keeps the dashboard service unchanged and keeps local port 443/Tailscale Serve untouched. The tunnel should target the path-filter proxy, not the dashboard directly. The proxy must enforce the exact route and method allowlist, block /healthz and retired routes, reject unknown query keys and oversized bodies, and forward the original Host and correct HTTPS scheme needed by the existing same-origin Mother Chat handler.

The proxy must not be trusted as the only identity gate: Cloudflare Access remains the outer authentication layer, default-deny for all identities except the approved user. The proxy origin is loopback-only and is reachable by cloudflared only. Any forwarded client IP is untrusted unless the proxy accepts it only from the local tunnel path; origin-side rate limits must not assume every request is a distinct source merely because a forwarded header exists.

No package install or service creation is authorized by this design note. Before implementation, inspect installed reverse-proxy packages and the current Tailscale Serve ownership, then prepare a reversible config and preflight.

## 10. Host preflight — read-only result

A second read-only check on the sole production VPS confirmed:
- cloudflared is not installed;
- Caddy is not installed;
- Nginx is not installed;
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
