#!/usr/bin/env python3
"""Fail-closed, single-user HTTPS-edge gateway for the HES read-only dashboard."""
from __future__ import annotations

from collections import defaultdict, deque
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import base64, hashlib, hmac, ipaddress, json, os, secrets, struct, sys, time
from threading import BoundedSemaphore, RLock
from urllib.parse import parse_qsl, urlsplit

BIND_HOST, BIND_PORT = "127.0.0.1", 8766
UPSTREAM_HOST, UPSTREAM_PORT = "127.0.0.1", 8765
SESSION_COOKIE = "hes_gateway_session"
SESSION_TTL = 8 * 60 * 60
MAX_BODY, MAX_RESPONSE = 64 * 1024, 12 * 1024 * 1024
STATIC_GET = {
    "/", "/static/dashboard.css", "/static/dashboard-visual-first.css",
    "/static/dashboard.js", "/static/documentation.js", "/static/documentation.css",
    "/static/hes-mark.svg", "/static/hes-official-logo.png", "/static/hes-official-emblem.png",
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
REQUEST_EVENTS = defaultdict(deque)
LOGIN_SEMAPHORE = BoundedSemaphore(1)
LOGIN_EVENTS = defaultdict(deque)
PROXY_V2_SIGNATURE = bytes.fromhex('0d0a0d0a000d0a515549540a')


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


def _host_origin_ok(handler, expected):
    host_headers = handler.headers.get_all("Host", [])
    origin_headers = handler.headers.get_all("Origin", [])
    fetch_headers = handler.headers.get_all("Sec-Fetch-Site", [])
    if len(host_headers) != 1 or len(origin_headers) > 1 or len(fetch_headers) > 1:
        return False
    host = host_headers[0]
    if not host or not hmac.compare_digest(host.casefold(), expected.casefold()):
        return False
    origin = origin_headers[0] if origin_headers else None
    if origin:
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        if parsed.scheme != "https" or parsed.netloc.casefold() != expected.casefold():
            return False
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            return False
    return handler.headers.get("Sec-Fetch-Site", "") in {"", "same-origin", "none"}


def _session_valid(token):
    if not token or len(token) > 128:
        return False
    key, now = _digest(token), time.monotonic()
    with LOCK:
        record = SESSIONS.get(key)
        if not record or record["expires"] <= now:
            SESSIONS.pop(key, None)
            REQUEST_EVENTS.pop(key, None)
            return False
        return True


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


def parse_proxy_v2(peer_ip, packet):
    try:
        if not ipaddress.ip_address(peer_ip).is_loopback:
            raise ValueError("untrusted proxy peer")
    except ValueError as exc:
        raise ValueError("untrusted proxy peer") from exc
    if len(packet) < 16 or packet[:12] != PROXY_V2_SIGNATURE:
        raise ValueError("invalid PROXY v2 signature")
    version_command, family_protocol, length = struct.unpack("!BBH", packet[12:16])
    if version_command != 0x21 or length > 512 or len(packet) != 16 + length:
        raise ValueError("invalid PROXY v2 header")
    payload = packet[16:]
    if family_protocol == 0x11 and length >= 12:
        source = str(ipaddress.ip_address(payload[:4]))
        port = struct.unpack("!H", payload[8:10])[0]
    elif family_protocol == 0x21 and length >= 36:
        source = str(ipaddress.ip_address(payload[:16]))
        port = struct.unpack("!H", payload[32:34])[0]
    else:
        raise ValueError("unsupported PROXY v2 address family")
    return source, port


LOGIN_HTML = """<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ورود امن | HES</title>
<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1220;color:#e5edf7;font-family:system-ui,sans-serif;padding:20px}main{width:min(100%,420px);padding:30px;border:1px solid #29384d;border-radius:20px;background:#111b2b}h1{font-size:22px}p,small{color:#a9b8cb;line-height:1.7}label{display:block;margin:22px 0 8px}input,button{width:100%;height:50px;border-radius:10px;font:inherit}input{padding:0 12px;border:1px solid #40516a;background:#0c1626;color:white}button{margin-top:14px;border:0;background:#38c8bd;color:#07151b;font-weight:800}</style>
<main><h1>HES Trade Agent</h1><p>برای دسترسی به داشبورد، رمز عبور اختصاصی HES را وارد کنید.</p>
<form method="post" action="/_hes/login"><label for="password">رمز عبور</label>
<input id="password" name="password" type="password" minlength="20" maxlength="256" autocomplete="current-password" required autofocus>
<button type="submit">ورود امن</button></form><small>اتصال رمزگذاری‌شده · دسترسی فقط‌خواندنی · بدون امکان ثبت سفارش</small></main></html>""".encode("utf-8")


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, *args, **kwargs):
        self._slots = BoundedSemaphore(32)
        super().__init__(*args, **kwargs)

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
            if os.environ.get("HES_GATEWAY_PROXY_PROTOCOL") == "2":
                try:
                    request.settimeout(3)
                    prefix = bytearray()
                    while len(prefix) < 16:
                        chunk = request.recv(16 - len(prefix))
                        if not chunk:
                            raise ValueError("truncated PROXY v2 header")
                        prefix.extend(chunk)
                    if prefix[:12] != PROXY_V2_SIGNATURE:
                        raise ValueError("invalid PROXY v2 signature")
                    length = struct.unpack("!H", prefix[14:16])[0]
                    if length > 512:
                        raise ValueError("oversized PROXY v2 header")
                    payload = bytearray()
                    while len(payload) < length:
                        chunk = request.recv(length - len(payload))
                        if not chunk:
                            raise ValueError("truncated PROXY v2 address")
                        payload.extend(chunk)
                    source, port = parse_proxy_v2(client_address[0], bytes(prefix + payload))
                    client_address = (source, port)
                    request.settimeout(10)
                except Exception:
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, client_address)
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
        self.send_header("Cache-Control", "no-store")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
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
        address = self.client_address[0]
        if os.environ.get("HES_GATEWAY_PROXY_PROTOCOL") != "2":
            address = "127.0.0.1"
        return _login_rate_ok(address)

    def do_GET(self):
        expected = os.environ.get("HES_GATEWAY_PUBLIC_HOST", "").strip()
        if not expected or not _host_origin_ok(self, expected):
            return self.error(403, "host_or_origin_rejected")
        try:
            parsed = urlsplit(self.path)
        except ValueError:
            return self.error(400, "invalid_url")
        if parsed.path == "/_hes/login" and not parsed.query:
            return self.send_body(200, LOGIN_HTML, "text/html; charset=utf-8")
        token = self.authenticated_token()
        if not token:
            return self.send_body(303, headers=[("Location", "/_hes/login")])
        self.proxy("GET", parsed.path, parsed.query, token)

    def do_POST(self):
        expected = os.environ.get("HES_GATEWAY_PUBLIC_HOST", "").strip()
        if not expected or not self.headers.get("Origin") or not _host_origin_ok(self, expected):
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
        if parsed.path == "/_hes/logout" and not parsed.query:
            key = _digest(token)
            with LOCK:
                SESSIONS.pop(key, None)
                REQUEST_EVENTS.pop(key, None)
            cookies = [
                ("Set-Cookie", SESSION_COOKIE + "=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"),
                ("Set-Cookie", "hes_mother_session=; Max-Age=0; Path=/api/mother-chat; Secure; HttpOnly; SameSite=Strict"),
                ("Location", "/_hes/login"),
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
            key, now = _digest(token), time.monotonic()
            with LOCK:
                for old in [k for k, v in SESSIONS.items() if v["expires"] <= now]:
                    SESSIONS.pop(old, None)
                    REQUEST_EVENTS.pop(old, None)
                while len(SESSIONS) >= 8:
                    oldest = min(SESSIONS, key=lambda k: SESSIONS[k]["created"])
                    SESSIONS.pop(oldest, None)
                    REQUEST_EVENTS.pop(oldest, None)
                SESSIONS[key] = {"created": now, "expires": now + SESSION_TTL}
            cookie = "%s=%s; Max-Age=%d; Path=/; Secure; HttpOnly; SameSite=Strict" % (SESSION_COOKIE, token, SESSION_TTL)
            self.send_body(303, headers=[("Location", "/"), ("Set-Cookie", cookie)])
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
                payload = payload.replace(b"<header>", '<header><form method="post" action="/_hes/logout" aria-label="Sign out"><button type="submit">خروج / Sign out</button></form>'.encode("utf-8"), 1)
            if len(payload) > MAX_RESPONSE:
                return self.error(502, "upstream_response_too_large")
            response_headers = [
                (n, v) for n, v in response.getheaders()
                if (
                    n.casefold() in {"location", "content-security-policy"}
                    or (
                        n.casefold() == "set-cookie"
                        and v.split("=", 1)[0].strip().casefold() != SESSION_COOKIE
                    )
                )
            ]
            content_type = next((v for n, v in response.getheaders()
                                 if n.casefold() == "content-type"), "application/octet-stream")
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
    if os.environ.get("HES_GATEWAY_PROXY_PROTOCOL") != "2":
        raise SystemExit("HES_GATEWAY_PROXY_PROTOCOL=2 is required; direct public HTTP mode is disabled.")
    BoundedHTTPServer((BIND_HOST, BIND_PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
