# HES Secure Gateway (staging candidate)

This is a small, single-user, standard-library Python reverse proxy for the existing read-only HES dashboard.

## Security boundary

- Binds only to `127.0.0.1:8766`; upstream remains `127.0.0.1:8765`.
- Intended public edge: Tailscale Funnel on HTTPS port 8443. The current Tailscale Serve listener on 443 remains private and untouched.
- Every dashboard request requires a separate HES gateway password session.
- The gateway password is stored as a PBKDF2-HMAC-SHA256 hash, not plaintext.
- Sessions are random, in-memory, eight-hour cookies with Secure, HttpOnly and SameSite=Strict. Restarting the process revokes all sessions.
- Strict exact-path/method/query allowlist; no health, retired signal, admin, execution or unknown routes.
- Request body and response limits; per-source-IP login throttling (10 attempts per 10 minutes); per-session rate limits.
- Requires Tailscale Funnel PROXY protocol v2. The gateway trusts source-IP metadata only from a loopback peer and rejects direct HTTP startup without this mode.
- Forwards the original Host and Origin so the existing Mother Chat same-origin checks continue to work. It does not read or store the separate Mother Chat application token.
- Preserves the dashboard's Content-Security-Policy and Set-Cookie headers.
- No CORS, WebSocket, uploads, arbitrary proxy targets or order routes.

## Local validation

```bash
python3 -B -m unittest discover -s apps/hes-gateway -p 'test_*.py'
```

## Configuration (not deployed)

Generate a password hash interactively:

```bash
python3 apps/hes-gateway/gateway.py --hash-password
```

Place the hash and the exact public Host header in a root-owned environment file with mode 0600:

```ini
HES_GATEWAY_PASSWORD_HASH=<generated-pbkdf2-hash>
HES_GATEWAY_PUBLIC_HOST=<device-name>.<tailnet-name>.ts.net:8443
HES_GATEWAY_PROXY_PROTOCOL=2
```

Start only after the environment file, dedicated least-privilege service account, systemd unit, rollback and independent route reconciliation have been reviewed. Do not put the password/hash in Git, chat, shell history, logs or the native client.

## Funnel staging (not enabled by this repository)

After gateway authentication and tests are accepted, the separate public edge can use:

```bash
sudo tailscale funnel --bg --proxy-protocol=2 --tls-terminated-tcp=8443 tcp://127.0.0.1:8766
sudo tailscale funnel status
```

Funnel is available on all Tailscale plans but is currently beta, has non-configurable bandwidth limits, and makes the configured service reachable from the public Internet. PROXY protocol v2 is used so the gateway can rate-limit login attempts by the actual client IP instead of trusting an HTTP header. Never point it directly at dashboard port 8765. The gateway must be running and independently tested first. Port 443 remains assigned to private Tailscale Serve.

Official documentation: https://tailscale.com/docs/reference/tailscale-cli/funnel

## Important deployment blockers

- The active dashboard release route surface must be rechecked immediately before rollout; this allowlist is intentionally conservative.
- The exact Funnel public hostname/port and PROXY v2 source-address path must be verified before setting the native app origin. The CLI currently installed on the HES VPS is Tailscale 1.106.6; read-only status confirms the existing HTTPS 443 endpoint is tailnet-only and Funnel has not been enabled.
- Tailscale admin policy may require explicit approval to enable Funnel.
- Native app login, cookie persistence, sign-out and chat session behavior must pass on Windows WebView2, macOS WKWebView and Android System WebView.
- This candidate is not deployed. No service, package, firewall, Tailscale Serve or public route is changed by these source files.
