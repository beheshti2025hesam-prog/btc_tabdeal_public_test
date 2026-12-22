# HES Secure Gateway (staging candidate)

A small, single-user, standard-library Python gateway for the existing read-only HES dashboard.

## Security boundary

- The gateway has **no TCP listener**. It binds only to AF_UNIX at /run/hes-gateway/ingress.sock.
- The socket directory is created by systemd as mode 0700; the socket is mode 0600. The DynamicUser gateway owns both. Tailscale runs as root and can connect; ordinary local users cannot traverse the directory.
- Every accepted connection is authenticated before HTTP parsing using Linux SO_PEERCRED (peer PID/UID/GID) plus the peer's exact unified-cgroup-v2 path. The default deployment expects root:root in /system.slice/tailscaled.service. Missing credentials, unreadable /proc metadata, a different UID/GID or any other cgroup is rejected and closed.
- The public edge is Tailscale Funnel HTTPS port 8443 targeting the Unix socket. The existing tailnet-only Tailscale Serve listener on 443 remains untouched.
- **PROXY protocol v2 is removed.** A loopback TCP address is not process identity, and a local process must never be allowed to invent a client IP.
- After SO_PEERCRED/cgroup verification, the gateway trusts only the single canonical X-Forwarded-For value set by Tailscale's reverse proxy. Tailscale overwrites client-supplied XFF with its observed source address. Missing, invalid or multi-value headers use a global fallback bucket. Login throttling is 10 attempts per 10 minutes per source IP, with the global fallback for invalid/missing values. Per-session request limits remain.
- Every dashboard request requires a separate HES gateway password session. The password is stored as a PBKDF2-HMAC-SHA256 hash, not plaintext.
- Each browser/app installation receives its own random, persistent Secure, HttpOnly and SameSite=Strict cookie with an 8-hour rolling idle expiry and a 12-hour absolute lifetime (idle expiry refreshes on authenticated requests, but the absolute lifetime never extends). Only SHA-256 token digests and creation/expiry metadata are stored in a private SQLite database under /var/lib/hes-gateway; raw session tokens and passwords are never stored. Sessions survive gateway restarts; explicit logout revokes that device session. The database binds each device session to the current password-hash fingerprint, so password rotation revokes every existing device session.
- Strict exact-path/method/query allowlist; no health, retired signal, admin, execution or unknown routes.
- Request body and response limits; bounded concurrency and timeouts.
- Tailscale's Unix-socket proxy sets backend Host to localhost and overwrites X-Forwarded-Host with the original public Host. The gateway requires exactly Host=localhost and X-Forwarded-Host=HES_GATEWAY_PUBLIC_HOST, validates Origin, then restores the public Host when forwarding to the dashboard. It does not read or store the separate Mother Chat application token.
- Preserves the dashboard Content-Security-Policy and Set-Cookie headers.
- No CORS, WebSocket, uploads, arbitrary proxy targets or order routes.

The trust boundary assumes the host root account and the Tailscale daemon's systemd cgroup are trusted. A root-compromised host is outside this local-process threat model. The real Funnel staging test remains a separate release gate.

## Per-device app sign-in

- The native client stores only the approved HTTPS origin in its own local app storage and reconnects automatically on the next launch.
- The first visit on each device asks for the HES gateway password. The gateway issues a random HttpOnly/Secure/SameSite=Strict device cookie, stores only its SHA-256 digest in the private SQLite state directory, and refreshes its rolling one-year expiry during authenticated use.
- The HES Trade AI unlock is separate on first use of that device. Its signed HttpOnly cookie is valid for one year and is checked automatically before showing the unlock form on later visits.
- Explicit gateway sign-out revokes that device's gateway session and clears both gateway and HES AI cookies. Rotating the gateway password hash revokes every gateway device session.
- Clearing app data, removing cookies, changing browser profiles, or using another device intentionally requires a new sign-in. Never store either password in localStorage or inside the APK.

## Local validation

```bash
python3 -B -m unittest discover -s apps/hes-gateway -p 'test_*.py'
```

## Configuration (not deployed)

Generate a password hash interactively:

```bash
python3 apps/hes-gateway/gateway.py --hash-password
```

Place the hash and exact public Host header in a root-owned environment file with mode 0600:

```ini
HES_GATEWAY_PASSWORD_HASH=<generated-pbkdf2-hash>
HES_GATEWAY_PUBLIC_HOST=<device-name>.<tailnet-name>.ts.net:8443
```

The systemd unit supplies the transport, socket path, trusted Tailscale cgroup and peer UID/GID, and must create /var/lib/hes-gateway as a private persistent StateDirectory owned by the service user with StateDirectoryMode=0700. On the current HES VPS, read-only inspection confirmed tailscaled runs as root in /system.slice/tailscaled.service. If the service's ControlGroup differs on another host, update the unit only after verifying the exact value with systemctl show tailscaled.service -p ControlGroup.

Do not put the password/hash in Git, chat, shell history, logs or the native client.

## Funnel staging (not enabled by this repository)

After gateway authentication, negative local-process tests, exact-head CI and independent review are accepted — and only after explicit owner approval — the separate public edge can use:

```bash
sudo tailscale funnel --bg --https=8443 unix:/run/hes-gateway/ingress.sock
sudo tailscale funnel status
```

Rollback:

```bash
sudo tailscale funnel --https=8443 off
```

The installed Tailscale 1.106.6 CLI confirms Unix-domain-socket targets are supported. PROXY protocol is a TCP-forwarding feature and is not used with Unix socket targets. Funnel makes the configured service reachable from the public Internet; port 443 remains assigned to private Tailscale Serve. Never point Funnel directly at dashboard port 8765.

The gateway trusts X-Forwarded-For only after SO_PEERCRED and cgroup authentication, because the Tailscale reverse proxy overwrites it with the observed source address. The gateway accepts exactly one canonical IP value; missing, invalid or chained values fall back to a global bucket. It never trusts a direct client-supplied forwarded header or a PROXY preamble.

## Required staging acceptance

1. Obtain explicit owner approval before enabling any public Funnel route.
2. Confirm tailscaled ControlGroup, UID and GID; confirm the gateway socket directory is 0700 and socket is 0600.
3. Prove an ordinary local process cannot connect or forge an ingress identity; prove a peer outside the tailscaled cgroup is rejected.
4. Through a real staging Funnel on HTTPS 8443, verify Host/Origin, login/session cookies, logout, route allowlist and per-source-IP throttling (plus global fallback for invalid/missing XFF).
5. Verify the existing tailnet-only Serve path on 443 remains unchanged.
6. Disable Funnel immediately if any check fails. Do not expose dashboard port 8765.

## Deployment boundary

This repository change does not install the gateway, create a password hash, change the firewall, modify Tailscale Serve, enable Funnel, open a public port or change trading services. The gateway and native client remain prototypes until all security, platform and rollback gates pass.
