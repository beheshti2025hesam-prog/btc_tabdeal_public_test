#!/usr/bin/env python3
"""Fail-closed, single-user HTTPS-edge gateway for the HES read-only dashboard."""
from __future__ import annotations

from collections import defaultdict, deque
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
import base64, hashlib, hmac, ipaddress, json, os, secrets, socket, socketserver, stat, struct, sys, time, sqlite3
from pathlib import Path
from threading import BoundedSemaphore, RLock
from contextlib import contextmanager
from urllib.parse import parse_qsl, urlsplit

DEFAULT_SOCKET_PATH = "/run/hes-gateway/ingress.sock"
UPSTREAM_HOST, UPSTREAM_PORT = "127.0.0.1", 8765
SESSION_COOKIE = "hes_gateway_session"
SESSION_TTL = 365 * 24 * 60 * 60
MAX_BODY, MAX_RESPONSE = 64 * 1024, 12 * 1024 * 1024
STATIC_GET = {
    "/", "/static/dashboard.css", "/static/dashboard-visual-first.css",
    "/static/dashboard.js", "/static/documentation.js", "/static/documentation.css",
    "/static/hes-mark.svg",
    "/static/hes-official-logo.png", "/static/hes-official-logo.webp",
    "/static/hes-official-emblem.png", "/static/hes-official-emblem.webp",
    "/static/third_party/lightweight-charts/5.0.8/lightweight-charts.standalone.production.js",
}
API_GET = {
    "/api/candles", "/api/precision-entry", "/api/journal", "/api/strategy-v2",
    "/api/mother", "/api/news", "/api/opportunity-performance", "/api/technical-intelligence",
    "/api/documentation", "/api/mother-chat/history",
}
API_POST = {
    "/api/mother-chat/session", "/api/mother-chat",
    "/api/mother-chat/logout", "/api/mother-chat/clear",
}
SYMBOLS = {"BTCUSDT", "ETHUSDT", "SOLUSDT"}
INTERVALS = {"1m", "15m", "1h", "4h"}
LANGUAGES = {"fa", "en", "de", "fr"}
LOCK = RLock()
SESSIONS = {}
DEFAULT_SESSION_DB = "/var/lib/hes-gateway/sessions.sqlite3"
REQUEST_EVENTS = defaultdict(deque)
LOGIN_SEMAPHORE = BoundedSemaphore(1)
LOGIN_EVENTS = defaultdict(deque)


def validate_query(path: str, raw: str) -> bool:
    if not raw:
        return True
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=4)
    except ValueError:
        return False
    values = {}
    for key, value in pairs:
        if key in values or not key or len(key) > 24 or len(value) > 32:
            return False
        values[key] = value
    if path == "/api/candles":
        return (set(values) <= {"symbol", "interval"}
                and values.get("symbol", "BTCUSDT") in SYMBOLS
                and values.get("interval", "15m") in INTERVALS)
    if path == "/api/technical-intelligence":
        return set(values) <= {"symbol"} and values.get("symbol", "BTCUSDT") in SYMBOLS
    if path == "/api/journal":
        if set(values) - {"limit"}:
            return False
        value = values.get("limit")
        return value is None or (value.isdigit() and 1 <= int(value) <= 100)
    if path == "/api/documentation":
        return set(values) <= {"lang"} and values.get("lang", "en") in LANGUAGES
    return False


def route_allowed(method: str, path: str, query: str = "") -> bool:
    if "%" in path or "\\" in path or "//" in path or path in {"/healthz", "/api/signal"}:
        return False
    if method == "GET" and (path in STATIC_GET or path in API_GET):
        return validate_query(path, query)
    if method == "POST" and path in API_POST:
        return query == ""
    return False


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    rounds = 310_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    salt64 = base64.urlsafe_b64encode(salt).decode().rstrip("=")
    digest64 = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return "pbkdf2_sha256$%d$%s$%s" % (rounds, salt64, digest64)


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds_text, salt_text, digest_text = encoded.split("$", 3)
        rounds = int(rounds_text)
        if scheme != "pbkdf2_sha256" or not 200_000 <= rounds <= 1_000_000:
            return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(digest_text + "=" * (-len(digest_text) % 4))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _cookie(headers, name):
    try:
        cookie_headers = headers.get_all("Cookie", [])
        if len(cookie_headers) > 1:
            return None
        jar = SimpleCookie()
        jar.load(cookie_headers[0] if cookie_headers else "")
        return jar[name].value if name in jar else None
    except Exception:
        return None


def _upstream_cookie(headers):
    cookie_headers = headers.get_all("Cookie", [])
    if len(cookie_headers) != 1:
        return None
    try:
        jar = SimpleCookie()
        jar.load(cookie_headers[0])
        jar.pop(SESSION_COOKIE, None)
        return "; ".join(f"{name}={morsel.value}" for name, morsel in jar.items())
    except Exception:
        return None


def _digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _host_origin_reason(handler, expected):
    host_headers = handler.headers.get_all("Host", [])
    forwarded_host_headers = handler.headers.get_all("X-Forwarded-Host", [])
    origin_headers = handler.headers.get_all("Origin", [])
    fetch_headers = handler.headers.get_all("Sec-Fetch-Site", [])
    if len(host_headers) != 1: return "host_header_count"
    if len(forwarded_host_headers) != 1: return "forwarded_host_count"
    if len(origin_headers) > 1: return "origin_header_count"
    if len(fetch_headers) > 1: return "fetch_header_count"
    if not hmac.compare_digest(host_headers[0].casefold(), "localhost"): return "backend_host_mismatch"
    forwarded_host = forwarded_host_headers[0]
    if not forwarded_host or not hmac.compare_digest(forwarded_host.casefold(), expected.casefold()): return "forwarded_host_mismatch"
    origin = origin_headers[0] if origin_headers else None
    fetch_site = handler.headers.get("Sec-Fetch-Site", "")
    if origin:
        if origin == "null":
            # Android WebView can serialize a same-origin form POST's Origin as
            # the opaque value "null". Accept it only with Fetch Metadata proving
            # same-origin AND a strict HTTPS Referer for this exact public host.
            if fetch_site != "same-origin":
                return "origin_null_without_same_origin_metadata"
            referer = handler.headers.get("Referer", "")
            try: parsed_ref = urlsplit(referer)
            except ValueError: return "referer_malformed"
            if (parsed_ref.scheme != "https"
                    or parsed_ref.netloc.casefold() != expected.casefold()
                    or parsed_ref.username or parsed_ref.password
                    or parsed_ref.path not in {"", "/", "/_hes/login"}
                    or parsed_ref.query or parsed_ref.fragment):
                return "origin_null_referer_mismatch"
        else:
            try: parsed = urlsplit(origin)
            except ValueError: return "origin_malformed"
            if parsed.scheme != "https" or parsed.netloc.casefold() != expected.casefold(): return "origin_mismatch"
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment: return "origin_components"
    else:
        # Some browsers omit Origin on native form POST. Accept only a strict,
        # same-origin HTTPS Referer together with Sec-Fetch-Site=same-origin.
        referer = handler.headers.get("Referer", "")
        if fetch_site != "same-origin" or not referer:
            return "origin_and_referer_missing"
        try: parsed_ref = urlsplit(referer)
        except ValueError: return "referer_malformed"
        if parsed_ref.scheme != "https" or parsed_ref.netloc.casefold() != expected.casefold():
            return "referer_mismatch"
        if parsed_ref.username or parsed_ref.password or parsed_ref.path not in {"", "/", "/_hes/login"} or parsed_ref.query or parsed_ref.fragment:
            return "referer_components"
    if fetch_site not in {"", "same-origin", "none"}: return "fetch_site_rejected"
    return "ok"

def _host_origin_ok(handler, expected):
    return _host_origin_reason(handler, expected) == "ok"


def _session_db_path():
    return os.environ.get("HES_GATEWAY_SESSION_DB", DEFAULT_SESSION_DB)


@contextmanager
def _session_db():
    path = _session_db_path()
    parent = os.path.dirname(path)
    if not parent or not os.path.isdir(parent):
        raise RuntimeError("gateway_session_state_directory_unavailable")
    parent_info = os.stat(parent)
    if parent_info.st_uid != os.geteuid() or stat.S_IMODE(parent_info.st_mode) & 0o077:
        raise RuntimeError("gateway_session_state_directory_permissions_invalid")
    if os.path.lexists(path):
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise RuntimeError("gateway_session_database_permissions_invalid")
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA journal_mode=DELETE")
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS device_sessions ("
            "token_hash TEXT PRIMARY KEY, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
            "password_fingerprint TEXT NOT NULL DEFAULT '')"
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(device_sessions)")}
        if "password_fingerprint" not in columns:
            conn.execute("ALTER TABLE device_sessions ADD COLUMN password_fingerprint TEXT NOT NULL DEFAULT ''")
        conn.commit()
        os.chmod(path, 0o600)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _password_fingerprint():
    encoded = os.environ.get("HES_GATEWAY_PASSWORD_HASH", "")
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest() if encoded else ""


def _store_session(key, now):
    fingerprint = _password_fingerprint()
    if not fingerprint:
        raise RuntimeError("gateway_password_configuration_missing")
    with _session_db() as conn:
        conn.execute(
            "INSERT INTO device_sessions(token_hash, created_at, expires_at, password_fingerprint) VALUES(?,?,?,?)",
            (key, int(now), int(now + SESSION_TTL), fingerprint),
        )


def _refresh_session(token):
    key, now = _digest(token), int(time.time())
    fingerprint = _password_fingerprint()
    with _session_db() as conn:
        conn.execute(
            "UPDATE device_sessions SET expires_at=?, password_fingerprint=? WHERE token_hash=?",
            (now + SESSION_TTL, fingerprint, key),
        )
    return "%s=%s; Max-Age=%d; Path=/; Secure; HttpOnly; SameSite=Strict" % (
        SESSION_COOKIE, token, SESSION_TTL
    )


def _revoke_session(key):
    with _session_db() as conn:
        conn.execute("DELETE FROM device_sessions WHERE token_hash=?", (key,))
    with LOCK:
        REQUEST_EVENTS.pop(key, None)


def _session_valid(token):
    if not token or len(token) > 128:
        return False
    key, now = _digest(token), int(time.time())
    try:
        with _session_db() as conn:
            row = conn.execute(
                "SELECT expires_at, password_fingerprint FROM device_sessions WHERE token_hash=?", (key,)
            ).fetchone()
            fingerprint = _password_fingerprint()
            if (row is None or int(row[0]) <= now or not fingerprint
                    or not hmac.compare_digest(str(row[1]), fingerprint)):
                conn.execute("DELETE FROM device_sessions WHERE token_hash=?", (key,))
                with LOCK:
                    REQUEST_EVENTS.pop(key, None)
                return False
            return True
    except (OSError, sqlite3.Error, RuntimeError):
        return False


def _rate_ok(key, limit):
    now = time.monotonic()
    with LOCK:
        events = REQUEST_EVENTS[key]
        while events and now - events[0] >= 60:
            events.popleft()
        if len(events) >= limit:
            return False
        events.append(now)
        return True


def _login_rate_ok(address):
    now = time.monotonic()
    with LOCK:
        expired = [ip for ip, events in LOGIN_EVENTS.items()
                   if not events or now - events[-1] >= 600]
        for ip in expired:
            LOGIN_EVENTS.pop(ip, None)
        events = LOGIN_EVENTS[address]
        while events and now - events[0] >= 600:
            events.popleft()
        if len(events) >= 10:
            return False
        events.append(now)
        if len(LOGIN_EVENTS) > 4096:
            oldest = min(LOGIN_EVENTS, key=lambda ip: LOGIN_EVENTS[ip][-1] if LOGIN_EVENTS[ip] else 0)
            LOGIN_EVENTS.pop(oldest, None)
        return True


def _peer_credentials(conn):
    if not hasattr(socket, "SO_PEERCRED"):
        return None
    size = struct.calcsize("3i")
    try:
        raw = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size)
        if len(raw) != size:
            return None
        return struct.unpack("3i", raw)
    except (OSError, AttributeError, struct.error):
        return None


def _peer_cgroup(pid, proc_root="/proc"):
    try:
        lines = Path(proc_root, str(pid), "cgroup").read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError):
        return None
    for line in lines:
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0] == "0" and parts[1] == "":
            return parts[2]
    return None


def _trusted_client_ip(value):
    # This is called only after the AF_UNIX peer has been authenticated as tailscaled.
    # Tailscale's reverse proxy overwrites inbound X-Forwarded-For with its observed source IP.
    try:
        return str(ipaddress.ip_address(value.strip()))
    except (AttributeError, ValueError):
        return "tailscale-funnel-global"


def is_trusted_tailscale_peer(conn, expected_cgroup=None, proc_root="/proc"):
    expected_cgroup = (expected_cgroup or os.environ.get("HES_GATEWAY_TRUSTED_PEER_CGROUP", "")).strip()
    if not expected_cgroup.startswith("/") or expected_cgroup == "/" or ".." in expected_cgroup.split("/"):
        return False
    try:
        expected_uid = int(os.environ.get("HES_GATEWAY_TRUSTED_PEER_UID", "0"))
        expected_gid = int(os.environ.get("HES_GATEWAY_TRUSTED_PEER_GID", "0"))
    except ValueError:
        return False
    credentials = _peer_credentials(conn)
    if credentials is None:
        return False
    pid, uid, gid = credentials
    if pid <= 1 or uid != expected_uid or gid != expected_gid:
        return False
    return _peer_cgroup(pid, proc_root) == expected_cgroup

LOGIN_HTML = """<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ورود امن | HES</title>
<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1220;color:#e5edf7;font-family:system-ui,sans-serif;padding:20px}main{width:min(100%,420px);padding:30px;border:1px solid #29384d;border-radius:20px;background:#111b2b}h1{font-size:22px}p,small{color:#a9b8cb;line-height:1.7}label{display:block;margin:22px 0 8px}input,button{width:100%;height:50px;border-radius:10px;font:inherit}input{padding:0 12px;border:1px solid #40516a;background:#0c1626;color:white}button{margin-top:14px;border:0;background:#38c8bd;color:#07151b;font-weight:800}.password-field{position:relative}.password-field input{padding-inline-end:54px}.password-toggle{position:absolute;inset-inline-end:8px;top:7px;width:36px;height:36px;margin:0;padding:7px;border:0;background:transparent;color:#a9b8cb;display:grid;place-items:center;cursor:pointer}.password-toggle svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.password-toggle:focus-visible{outline:2px solid #38c8bd;outline-offset:2px}</style>
<main><h1>HES Trade Agent</h1><p>برای دسترسی به داشبورد، رمز عبور اختصاصی HES را وارد کنید.</p>
<form method="post" action="/_hes/login"><label for="password">رمز عبور</label>
<div class="password-field"><input id="password" name="password" type="password" minlength="20" maxlength="256" autocomplete="current-password" required autofocus>
<button id="password-toggle" class="password-toggle" type="button" aria-label="نمایش رمز عبور" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg></button></div>
<button type="submit">ورود امن</button></form><small>اتصال رمزگذاری‌شده · دسترسی فقط‌خواندنی · بدون امکان ثبت سفارش</small></main>
<script nonce="__HES_CSP_NONCE__">(()=>{const input=document.getElementById("password");const toggle=document.getElementById("password-toggle");if(!input||!toggle)return;const eye='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';const eyeOff='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 3 18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.2A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a16 16 0 0 1-3.1 3.8M6.2 6.2C3.5 8 2 12 2 12s3.6 7 10 7a10 10 0 0 0 4-.8"/></svg>';toggle.addEventListener("click",()=>{const start=input.selectionStart;const end=input.selectionEnd;const visible=input.type==="password";input.type=visible?"text":"password";toggle.setAttribute("aria-pressed",String(visible));toggle.setAttribute("aria-label",visible?"مخفی کردن رمز عبور":"نمایش رمز عبور");toggle.innerHTML=visible?eyeOff:eye;input.focus();if(start!==null&&end!==null)input.setSelectionRange(start,end);});})();</script></html>""".encode("utf-8")


class BoundedUnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 32

    def __init__(self, socket_path, RequestHandlerClass, expected_cgroup=None):
        self._slots = BoundedSemaphore(32)
        self._socket_path = os.path.abspath(socket_path)
        self.expected_cgroup = (expected_cgroup or os.environ.get("HES_GATEWAY_TRUSTED_PEER_CGROUP", "")).strip()
        if not self.expected_cgroup.startswith("/") or self.expected_cgroup == "/":
            raise ValueError("trusted Tailscale systemd cgroup is required")
        parent = os.path.dirname(self._socket_path)
        parent_stat = os.stat(parent, follow_symlinks=False)
        if (not stat.S_ISDIR(parent_stat.st_mode)
                or parent_stat.st_uid != os.geteuid()
                or stat.S_IMODE(parent_stat.st_mode) & 0o077):
            raise PermissionError("gateway socket directory must be owned by the gateway user and mode 0700")
        if os.path.lexists(self._socket_path):
            raise FileExistsError("gateway socket path already exists")
        super().__init__(self._socket_path, RequestHandlerClass)
        os.chmod(self._socket_path, 0o600)

    def server_close(self):
        path = getattr(self, "_socket_path", None)
        super().server_close()
        if path:
            try:
                info = os.lstat(path)
                if stat.S_ISSOCK(info.st_mode) and info.st_uid == os.geteuid():
                    os.unlink(path)
            except FileNotFoundError:
                pass

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(3)
            if not is_trusted_tailscale_peer(request, self.expected_cgroup):
                self.shutdown_request(request)
                return
            request.settimeout(10)
            super().process_request_thread(request, client_address)
        except Exception:
            self.shutdown_request(request)
        finally:
            self._slots.release()

class Handler(BaseHTTPRequestHandler):
    server_version = "HES-Secure-Gateway"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        # Do not log request paths, query strings, headers, cookies or bodies.
        sys.stderr.write("hes-gateway request\\n")

    def send_body(self, status, body=b"", content_type="text/plain; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # Keep authenticated HTML/API responses uncacheable, but allow an
        # explicit private cache policy for static dashboard assets.
        has_cache_policy = any(key.casefold() == "cache-control" for key, _ in headers)
        if not has_cache_policy:
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if not any(key.casefold() == "referrer-policy" for key, _ in headers):
            self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if not any(key.casefold() == "content-security-policy" for key, _ in headers):
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)
        self.close_connection = True

    def error(self, status, code):
        self.send_body(status, json.dumps({"error": code}, separators=(",", ":")).encode(),
                       "application/json; charset=utf-8")

    def read_body(self, maximum):
        if self.headers.get("Transfer-Encoding"):
            return None
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1:
            return None
        try:
            size = int(lengths[0])
        except ValueError:
            return None
        if size < 0 or size > maximum:
            return None
        body = self.rfile.read(size)
        return body if len(body) == size else None

    def authenticated_token(self):
        token = _cookie(self.headers, SESSION_COOKIE)
        return token if _session_valid(token) else None

    def server_login_rate_ok(self):
        # Safe only because BoundedUnixHTTPServer authenticated tailscaled before HTTP parsing.
        return _login_rate_ok(_trusted_client_ip(self.headers.get("X-Forwarded-For", "")))

    def do_GET(self):
        expected = os.environ.get("HES_GATEWAY_PUBLIC_HOST", "").strip()
        reason = _host_origin_reason(self, expected) if expected else "expected_host_missing"
        # A browser's direct top-level navigation normally has no Origin or Referer.
        # Sec-Fetch-Site=none identifies that navigation; host and forwarded-host
        # checks above still apply. Cross-site subresource/navigation requests remain rejected.
        if reason == "origin_and_referer_missing" and self.headers.get("Sec-Fetch-Site", "") in {"none", "same-origin"}:
            # Browsers omit Origin on GET and the document's no-referrer policy
            # suppresses Referer. Sec-Fetch-Site plus validated Host/forwarded-host
            # is sufficient for these read-only same-origin GET routes.
            reason = "ok"
        if reason != "ok":
            return self.error(403, "host_or_origin_rejected")
        try:
            parsed = urlsplit(self.path)
        except ValueError:
            return self.error(400, "invalid_url")
        if parsed.path == "/_hes/login" and not parsed.query:
            # Permit a same-origin Referer fallback for browsers that omit Origin on form POST.
            # A per-response nonce keeps the tiny visibility control compatible with a strict CSP.
            nonce = secrets.token_urlsafe(18)
            page = LOGIN_HTML.replace(b"__HES_CSP_NONCE__", nonce.encode("ascii"))
            csp = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-%s'; "
                   "form-action 'self'; base-uri 'none'; frame-ancestors 'none'") % nonce
            return self.send_body(200, page, "text/html; charset=utf-8",
                                  [("Referrer-Policy", "same-origin"),
                                   ("Content-Security-Policy", csp)])
        token = self.authenticated_token()
        if not token:
            return self.send_body(303, headers=[("Location", "/_hes/login")])
        self._device_cookie_refresh = _refresh_session(token)
        self.proxy("GET", parsed.path, parsed.query, token)

    def do_POST(self):
        expected = os.environ.get("HES_GATEWAY_PUBLIC_HOST", "").strip()
        if not expected:
            sys.stderr.write("hes-gateway login rejected: expected_host_missing\n")
            return self.error(403, "host_or_origin_rejected")
        reason = _host_origin_reason(self, expected)
        if reason != "ok":
            origin = self.headers.get("Origin", "")
            referer = self.headers.get("Referer", "")
            try:
                parsed_origin = urlsplit(origin)
                origin_meta = (parsed_origin.scheme[:12], parsed_origin.netloc[:255])
            except ValueError:
                origin_meta = ("invalid", "invalid")
            try:
                parsed_referer = urlsplit(referer)
                referer_meta = (parsed_referer.scheme[:12], parsed_referer.netloc[:255])
            except ValueError:
                referer_meta = ("invalid", "invalid")
            host_meta = self.headers.get("Host", "")[:255]
            forwarded_meta = self.headers.get("X-Forwarded-Host", "")[:255]
            fetch_meta = self.headers.get("Sec-Fetch-Site", "")[:64]
            expected_meta = expected[:255]
            sys.stderr.write("hes-gateway login rejected: %s origin_repr=%r origin_scheme=%s origin_netloc=%s referer_scheme=%s referer_netloc=%s host=%s forwarded_host=%s fetch_site=%s expected=%s\\n" % (reason, origin[:128], origin_meta[0], origin_meta[1], referer_meta[0], referer_meta[1], host_meta, forwarded_meta, fetch_meta, expected_meta))
            return self.error(403, "host_or_origin_rejected")
        try:
            parsed = urlsplit(self.path)
        except ValueError:
            return self.error(400, "invalid_url")
        if parsed.path == "/_hes/login" and not parsed.query:
            return self.login(expected)
        token = self.authenticated_token()
        if not token:
            return self.error(401, "session_required")
        self._device_cookie_refresh = _refresh_session(token)
        if parsed.path == "/_hes/logout" and not parsed.query:
            key = _digest(token)
            _revoke_session(key)
            self._device_cookie_refresh = None
            cookies = [
                ("Set-Cookie", SESSION_COOKIE + "=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"),
                ("Set-Cookie", "hes_mother_session=; Max-Age=0; Path=/api/mother-chat; Secure; HttpOnly; SameSite=Strict"),
                ("Location", "https://" + os.environ["HES_GATEWAY_PUBLIC_HOST"] + "/_hes/login"),
            ]
            return self.send_body(303, headers=cookies)
        self.proxy("POST", parsed.path, parsed.query, token)

    def login(self, expected):
        if not self.server_login_rate_ok():
            return self.error(429, "login_rate_limited")
        if not LOGIN_SEMAPHORE.acquire(blocking=False):
            return self.error(429, "login_temporarily_busy")
        try:
            body = self.read_body(4096)
            if body is None or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self.error(400, "invalid_login_request")
            try:
                pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=2)
                fields = dict(pairs)
                if len(pairs) != 1 or set(fields) != {"password"}:
                    raise ValueError("fields")
            except (UnicodeDecodeError, ValueError):
                return self.error(400, "invalid_login_request")
            encoded = os.environ.get("HES_GATEWAY_PASSWORD_HASH", "")
            if not encoded or not verify_password(fields["password"], encoded):
                time.sleep(0.25)
                return self.error(401, "authentication_failed")
            token = secrets.token_urlsafe(32)
            key, now = _digest(token), time.time()
            try:
                _store_session(key, now)
            except (OSError, sqlite3.Error, RuntimeError):
                return self.error(503, "session_store_unavailable")
            cookie = "%s=%s; Max-Age=%d; Path=/; Secure; HttpOnly; SameSite=Strict" % (SESSION_COOKIE, token, SESSION_TTL)
            self.send_body(303, headers=[
                ("Location", "https://" + expected),
                ("Set-Cookie", cookie),
                ("Content-Security-Policy",
                 "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                 "connect-src 'self'; img-src 'self' data:; font-src 'self' data:; "
                 "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
            ])
        finally:
            LOGIN_SEMAPHORE.release()

    def proxy(self, method, path, query, token):
        if not route_allowed(method, path, query):
            return self.error(404, "route_not_allowed")
        key = _digest(token)
        chat = path.startswith("/api/mother-chat")
        if not _rate_ok(key, 15 if chat else 180):
            return self.error(429, "request_rate_limited")
        body = b""
        if method == "POST":
            if len(self.headers.get_all("Content-Type", [])) > 1:
                return self.error(400, "duplicate_content_type")
            if path == "/api/mother-chat/logout":
                lengths = self.headers.get_all("Content-Length", [])
                if self.headers.get("Transfer-Encoding") or lengths not in ([], ["0"]):
                    return self.error(400, "logout_body_not_allowed")
                body = b""
            else:
                body = self.read_body(MAX_BODY)
                if body is None:
                    return self.error(413, "request_body_rejected")
                if self.headers.get_content_type() != "application/json":
                    return self.error(415, "json_required")
        forwarded = []
        allowed = {"accept", "accept-language", "content-type", "origin",
                   "sec-fetch-site", "user-agent", "referer"}
        for name, value in self.headers.items():
            if name.casefold() in allowed:
                forwarded.append((name, value))
        upstream_cookie = _upstream_cookie(self.headers)
        if upstream_cookie:
            forwarded.append(("Cookie", upstream_cookie))
        forwarded.extend([
            ("Host", os.environ["HES_GATEWAY_PUBLIC_HOST"]),
            ("X-Forwarded-Proto", "https"),
            ("Connection", "close"),
        ])
        conn = HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=15)
        try:
            target = path + (("?" + query) if query else "")
            conn.request(method, target, body=body if method == "POST" else None, headers=dict(forwarded))
            response = conn.getresponse()
            payload = response.read(MAX_RESPONSE + 1)
            if method == "GET" and path == "/":
                payload = payload.replace(b"</div></header>", '<details class="hes-account-menu"><summary>حساب کاربری</summary><form method="post" action="/_hes/logout" data-hes-logout><button type="submit">خروج از حساب / Sign out</button></form></details></div></header>'.encode("utf-8"), 1)
            if len(payload) > MAX_RESPONSE:
                return self.error(502, "upstream_response_too_large")
            response_headers = [
                (n, v) for n, v in response.getheaders()
                if (
                    (
                        n.casefold() == "location"
                        or (
                            n.casefold() == "set-cookie"
                            and v.split("=", 1)[0].strip().casefold() != SESSION_COOKIE
                        )
                    )
                    and not (method == "GET" and path == "/"
                             and n.casefold() == "referrer-policy")
                )
            ]
            if method == "GET" and path == "/":
                # Same-origin referrers are sent only back to this same origin.
                # This lets WebViews with Origin: null prove the dashboard form
                # POST is same-origin without weakening the CSRF boundary.
                response_headers.append(("Referrer-Policy", "same-origin"))
            if getattr(self, "_device_cookie_refresh", None):
                response_headers.append(("Set-Cookie", self._device_cookie_refresh))
            # Keep the dashboard's own same-origin CSS/JS/images available through
            # the gateway while retaining a restrictive, self-only content policy.
            response_headers.append((
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; img-src 'self' data:; font-src 'self' data:; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
            ))
            # Static dashboard assets are non-sensitive. Let the browser cache
            # them privately to avoid retransferring multi-megabyte brand images
            # and JavaScript on every dashboard visit. HTML/API stay no-store.
            if method == "GET" and path.startswith("/static/") and response.status == 200:
                cache_ttl = 60 if path == "/static/dashboard.css" else 3600
                response_headers.append(("Cache-Control", "private, max-age=%d" % cache_ttl))
            content_type = next((v for n, v in response.getheaders()
                                 if n.casefold() == "content-type"), "application/octet-stream")
            if path == "/" or path.startswith("/static/"):
                sys.stderr.write("hes-gateway asset method=%s path=%s status=%d type=%s bytes=%d\n" %
                                 (method, path[:180], response.status, content_type[:80], len(payload)))
            self.send_body(response.status, payload, content_type, response_headers)
        except Exception as exc:
            sys.stderr.write("hes-gateway upstream failure: %s\\n" % type(exc).__name__)
            self.error(502, "upstream_unavailable")
        finally:
            conn.close()

    def unsupported(self):
        self.error(405, "method_not_allowed")

    do_PUT = unsupported
    do_PATCH = unsupported
    do_DELETE = unsupported
    do_OPTIONS = unsupported
    do_HEAD = unsupported


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--hash-password":
        import getpass
        first = getpass.getpass("New HES gateway password (minimum 20 characters): ")
        second = getpass.getpass("Confirm password: ")
        if first != second or len(first) < 20:
            raise SystemExit("Passwords must match and contain at least 20 characters.")
        print(password_hash(first))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: gateway.py [--hash-password]")
    if not os.environ.get("HES_GATEWAY_PUBLIC_HOST") or not os.environ.get("HES_GATEWAY_PASSWORD_HASH"):
        raise SystemExit("HES_GATEWAY_PUBLIC_HOST and HES_GATEWAY_PASSWORD_HASH are required.")
    if os.environ.get("HES_GATEWAY_TRANSPORT") != "unix":
        raise SystemExit("HES_GATEWAY_TRANSPORT=unix is required; TCP and PROXY protocol ingress are disabled.")
    socket_path = os.environ.get("HES_GATEWAY_SOCKET_PATH", "").strip()
    if socket_path != DEFAULT_SOCKET_PATH:
        raise SystemExit("HES_GATEWAY_SOCKET_PATH must be " + DEFAULT_SOCKET_PATH + ".")
    trusted_cgroup = os.environ.get("HES_GATEWAY_TRUSTED_PEER_CGROUP", "").strip()
    if not trusted_cgroup:
        raise SystemExit("HES_GATEWAY_TRUSTED_PEER_CGROUP is required.")
    try:
        with _session_db():
            pass
    except (OSError, sqlite3.Error, RuntimeError) as exc:
        raise SystemExit("Persistent device-session storage is unavailable or unsafe.") from exc
    server = BoundedUnixHTTPServer(socket_path, Handler, expected_cgroup=trusted_cgroup)
    try:
        server.serve_forever()
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
