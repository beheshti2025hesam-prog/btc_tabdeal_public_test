import importlib.util
from pathlib import Path
import unittest
import os
import socket
import tempfile
import threading
import time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

MODULE = Path(__file__).with_name("gateway.py")
SPEC = importlib.util.spec_from_file_location("hes_gateway", MODULE)
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


class GatewayPolicyTests(unittest.TestCase):
    def test_exact_read_only_get_routes(self):
        for path in gateway.STATIC_GET | gateway.API_GET:
            self.assertTrue(gateway.route_allowed("GET", path), path)

    def test_only_exact_chat_posts(self):
        for path in gateway.API_POST:
            self.assertTrue(gateway.route_allowed("POST", path), path)
        self.assertFalse(gateway.route_allowed("POST", "/api/candles"))
        self.assertFalse(gateway.route_allowed("GET", "/api/mother-chat"))
        self.assertTrue(gateway.route_allowed("GET", "/api/opportunity-performance"))
        self.assertTrue(gateway.route_allowed("GET", "/static/hes-official-logo.png"))
        self.assertTrue(gateway.route_allowed("GET", "/static/hes-official-emblem.png"))

    def test_private_and_retired_routes_are_denied(self):
        for path in ("/healthz", "/api/signal", "/admin", "/metrics",
                     "/api/execution", "/.env", "/static/unknown.js"):
            self.assertFalse(gateway.route_allowed("GET", path), path)

    def test_method_and_path_normalization_are_denied(self):
        for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
            self.assertFalse(gateway.route_allowed(method, "/api/candles"))
        for path in ("/%61pi/candles", "/api//candles", "/api/../healthz",
                     "/api\\candles"):
            self.assertFalse(gateway.route_allowed("GET", path), path)

    def test_candles_query_is_bounded(self):
        self.assertTrue(gateway.route_allowed("GET", "/api/candles", "symbol=BTCUSDT&interval=15m"))
        self.assertFalse(gateway.route_allowed("GET", "/api/candles", "symbol=UNKNOWN"))
        self.assertFalse(gateway.route_allowed("GET", "/api/candles", "symbol=BTCUSDT&symbol=ETHUSDT"))
        self.assertFalse(gateway.route_allowed("GET", "/api/candles", "symbol=BTCUSDT&interval=1m&limit=100"))

    def test_other_query_parameters_are_strict(self):
        self.assertTrue(gateway.route_allowed("GET", "/api/journal", "limit=50"))
        self.assertFalse(gateway.route_allowed("GET", "/api/journal", "limit=100000"))
        self.assertFalse(gateway.route_allowed("GET", "/api/journal", "limit=-1"))
        self.assertTrue(gateway.route_allowed("GET", "/api/documentation", "lang=fa"))
        self.assertFalse(gateway.route_allowed("GET", "/api/documentation", "lang=xx"))
        self.assertTrue(gateway.route_allowed("GET", "/api/technical-intelligence", "symbol=ETHUSDT"))
        self.assertFalse(gateway.route_allowed("GET", "/api/technical-intelligence", "symbol=ETHUSDT&debug=1"))

    def test_tailscale_peer_requires_root_credentials_and_exact_cgroup(self):
        left, right = socket.socketpair()
        expected = "/system.slice/tailscaled.service"
        try:
            # A real local process is not trusted merely because it uses AF_UNIX.
            self.assertFalse(gateway.is_trusted_tailscale_peer(left, expected))
            with patch.dict(os.environ, {
                "HES_GATEWAY_TRUSTED_PEER_UID": "0",
                "HES_GATEWAY_TRUSTED_PEER_GID": "0",
            }):
                with patch.object(gateway, "_peer_credentials", return_value=(123, 0, 0)), \
                     patch.object(gateway, "_peer_cgroup", return_value=expected):
                    self.assertTrue(gateway.is_trusted_tailscale_peer(left, expected))
                with patch.object(gateway, "_peer_credentials", return_value=(123, 1000, 1000)), \
                     patch.object(gateway, "_peer_cgroup", return_value=expected):
                    self.assertFalse(gateway.is_trusted_tailscale_peer(left, expected))
                with patch.object(gateway, "_peer_credentials", return_value=(123, 0, 0)), \
                     patch.object(gateway, "_peer_cgroup", return_value="/system.slice/other.service"):
                    self.assertFalse(gateway.is_trusted_tailscale_peer(left, expected))
        finally:
            left.close()
            right.close()

    def test_peer_cgroup_parser_reads_only_unified_cgroup_v2(self):
        with tempfile.TemporaryDirectory() as proc_root:
            process_dir = Path(proc_root) / "123"
            process_dir.mkdir()
            (process_dir / "cgroup").write_text(
                "0::/system.slice/tailscaled.service\n", encoding="ascii"
            )
            self.assertEqual(gateway._peer_cgroup(123, proc_root), "/system.slice/tailscaled.service")
            (process_dir / "cgroup").write_text(
                "2:cpu,cpuacct:/system.slice/tailscaled.service\n", encoding="ascii"
            )
            self.assertIsNone(gateway._peer_cgroup(123, proc_root))
    def test_trusted_forwarded_ip_requires_one_canonical_address(self):
        self.assertEqual(gateway._trusted_client_ip("203.0.113.7"), "203.0.113.7")
        self.assertEqual(gateway._trusted_client_ip("2001:db8::7"), "2001:db8::7")
        self.assertEqual(gateway._trusted_client_ip("203.0.113.7, 198.51.100.9"), "tailscale-funnel-global")
        self.assertEqual(gateway._trusted_client_ip(""), "tailscale-funnel-global")
        self.assertEqual(gateway._trusted_client_ip("not-an-ip"), "tailscale-funnel-global")

    def test_login_rate_limit_uses_source_ip_and_expires(self):
        source_a = gateway._trusted_client_ip("203.0.113.1")
        source_b = gateway._trusted_client_ip("203.0.113.2")
        with patch.object(gateway.time, "monotonic", return_value=1000):
            for _ in range(10):
                self.assertTrue(gateway._login_rate_ok(source_a))
            self.assertFalse(gateway._login_rate_ok(source_a))
            self.assertTrue(gateway._login_rate_ok(source_b))
        with patch.object(gateway.time, "monotonic", return_value=1601):
            self.assertTrue(gateway._login_rate_ok(source_a))
    def test_gateway_startup_fails_closed_without_unix_transport(self):
        env = {
            "HES_GATEWAY_PUBLIC_HOST": "hes-test.example:8443",
            "HES_GATEWAY_PASSWORD_HASH": "test",
            "HES_GATEWAY_TRANSPORT": "tcp",
        }
        with patch.dict(os.environ, env, clear=True), patch.object(gateway.sys, "argv", ["gateway.py"]):
            with self.assertRaisesRegex(SystemExit, "HES_GATEWAY_TRANSPORT=unix is required"):
                gateway.main()

    def test_gateway_startup_fails_closed_without_trusted_cgroup(self):
        env = {
            "HES_GATEWAY_PUBLIC_HOST": "hes-test.example:8443",
            "HES_GATEWAY_PASSWORD_HASH": "test",
            "HES_GATEWAY_TRANSPORT": "unix",
            "HES_GATEWAY_SOCKET_PATH": gateway.DEFAULT_SOCKET_PATH,
        }
        with patch.dict(os.environ, env, clear=True), patch.object(gateway.sys, "argv", ["gateway.py"]):
            with self.assertRaisesRegex(SystemExit, "HES_GATEWAY_TRUSTED_PEER_CGROUP is required"):
                gateway.main()
    def test_device_session_persists_in_database_and_is_revocable(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                         "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash("unit test password long enough")}
        ):
            token = "device-session-token-value-long-enough"
            key = gateway._digest(token)
            gateway._store_session(key, 1_900_000_000)
            with patch.object(gateway.time, "time", return_value=1_900_000_001):
                self.assertTrue(gateway._session_valid(token))
            gateway._revoke_session(key)
            self.assertFalse(gateway._session_valid(token))

    def test_password_rotation_revokes_existing_device_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            first_hash = gateway.password_hash("first long test password")
            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                "HES_GATEWAY_PASSWORD_HASH": first_hash,
            }):
                token = "device-session-password-rotation-long-enough"
                gateway._store_session(gateway._digest(token), time.time())
                self.assertTrue(gateway._session_valid(token))
                with patch.dict(os.environ, {"HES_GATEWAY_PASSWORD_HASH": gateway.password_hash("second long test password")}):
                    self.assertFalse(gateway._session_valid(token))

    def test_device_session_refresh_cannot_extend_absolute_lifetime(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                         "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash("unit test password long enough")}
        ):
            token = "device-session-absolute-expiry-long-enough"
            key = gateway._digest(token)
            created = 1_900_000_000
            gateway._store_session(key, created)
            # Model a session that has remained active: its idle expiry was
            # refreshed recently, while created_at still anchors the 30-day cap.
            with gateway._session_db() as conn:
                conn.execute(
                    "UPDATE device_sessions SET expires_at=? WHERE token_hash=?",
                    (created + gateway.SESSION_ABSOLUTE_TTL - 10 + gateway.SESSION_TTL, key),
                )
            with patch.object(gateway.time, "time", return_value=created + gateway.SESSION_ABSOLUTE_TTL - 10):
                cookie = gateway._refresh_session(token)
                self.assertIn("Max-Age=10", cookie)
            with patch.object(gateway.time, "time", return_value=created + gateway.SESSION_ABSOLUTE_TTL + 1):
                self.assertFalse(gateway._session_valid(token))

    def test_device_session_refresh_cannot_resurrect_idle_expired_session(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                         "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash("unit test password long enough")}
        ):
            token = "device-session-idle-expiry-refresh-long-enough"
            key = gateway._digest(token)
            created = 1_900_000_000
            gateway._store_session(key, created)
            with patch.object(gateway.time, "time", return_value=created + gateway.SESSION_TTL + 1):
                cookie = gateway._refresh_session(token)
                self.assertIn("Max-Age=0", cookie)
                self.assertFalse(gateway._session_valid(token))

    def test_device_session_refresh_cannot_rebind_rotated_password(self):
        with tempfile.TemporaryDirectory() as directory:
            first_hash = gateway.password_hash("first long test password")
            second_hash = gateway.password_hash("second long test password")
            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                "HES_GATEWAY_PASSWORD_HASH": first_hash,
            }):
                token = "device-session-password-race-long-enough"
                key = gateway._digest(token)
                created = 1_900_000_000
                gateway._store_session(key, created)
                with patch.dict(os.environ, {"HES_GATEWAY_PASSWORD_HASH": second_hash}):
                    with patch.object(gateway.time, "time", return_value=created + 1):
                        cookie = gateway._refresh_session(token)
                        self.assertIn("Max-Age=0", cookie)
                        self.assertFalse(gateway._session_valid(token))

    def test_device_session_expiry_is_checked_against_wall_clock(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"HES_GATEWAY_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
                         "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash("unit test password long enough")}
        ):
            token = "device-session-token-expired-long-enough"
            key = gateway._digest(token)
            gateway._store_session(key, 1_900_000_000)
            with patch.object(gateway.time, "time", return_value=1_900_000_000 + gateway.SESSION_TTL + 1):
                self.assertFalse(gateway._session_valid(token))

    def test_systemd_unit_provisions_private_persistent_session_storage(self):
        unit = (Path(__file__).parents[2] / "deploy" / "systemd" / "hes-gateway.service").read_text()
        self.assertIn("StateDirectory=hes-gateway", unit)
        self.assertIn("StateDirectoryMode=0700", unit)
        self.assertIn("HES_GATEWAY_SESSION_DB=/var/lib/hes-gateway/sessions.sqlite3", unit)

    def test_password_hash_verifies_and_is_salted(self):
        first = gateway.password_hash("correct horse battery staple 2026")
        second = gateway.password_hash("correct horse battery staple 2026")
        self.assertNotEqual(first, second)
        self.assertTrue(gateway.verify_password("correct horse battery staple 2026", first))
        self.assertFalse(gateway.verify_password("wrong password", first))
        self.assertFalse(gateway.verify_password("correct horse battery staple 2026", "invalid"))


class GatewayHTTPIntegrationTests(unittest.TestCase):
    class Upstream(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.seen_host = self.headers.get("Host")
            self.server.seen_origin = self.headers.get("Origin")
            body = b"<html><header>HES</header></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'")
            self.send_header("Set-Cookie", "hes_gateway_session=upstream-forgery; Path=/; Secure; HttpOnly; SameSite=Strict")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.server.post_host = self.headers.get("Host")
            self.server.post_origin = self.headers.get("Origin")
            self.server.post_cookie = self.headers.get("Cookie")
            body = b'{"status":"OK"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "hes_mother_session=chat-session; Path=/api/mother-chat; HttpOnly; Secure; SameSite=Strict")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    def setUp(self):
        self.host = "hes-test.example.ts.net:8443"
        self.password = "integration test password long enough"
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), self.Upstream)
        self.gateway = ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler)
        self.upstream_thread = threading.Thread(target=self.upstream.serve_forever, daemon=True)
        self.gateway_thread = threading.Thread(target=self.gateway.serve_forever, daemon=True)
        self.upstream_thread.start()
        self.gateway_thread.start()
        self.session_dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "HES_GATEWAY_PUBLIC_HOST": self.host,
            "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash(self.password),
            "HES_GATEWAY_SESSION_DB": str(Path(self.session_dir.name) / "sessions.sqlite3"),
        })
        self.env.start()
        self.port_patch = patch.object(gateway, "UPSTREAM_PORT", self.upstream.server_port)
        self.port_patch.start()
        with gateway.LOCK:
            gateway.REQUEST_EVENTS.clear()
            gateway.LOGIN_EVENTS.clear()

    def tearDown(self):
        self.port_patch.stop()
        self.env.stop()
        self.session_dir.cleanup()
        self.gateway.shutdown()
        self.upstream.shutdown()
        self.gateway.server_close()
        self.upstream.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=5)
        merged = {
            "Host": "localhost",
            "X-Forwarded-Host": self.host,
            "X-Forwarded-For": "203.0.113.10",
        }
        if headers:
            merged.update(headers)
        conn.request(method, path, body=body, headers=merged)
        response = conn.getresponse()
        payload = response.read()
        result = (response.status, response.msg, payload)
        conn.close()
        return result

    def test_login_session_proxy_csp_and_logout(self):
        status, headers, _ = self.request("GET", "/", headers={"Sec-Fetch-Site": "none"})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/_hes/login")

        status, login_headers, page = self.request("GET", "/_hes/login", headers={"Sec-Fetch-Site": "none"})
        self.assertEqual(status, 200)
        self.assertIn("رمز عبور".encode("utf-8"), page)
        self.assertEqual(login_headers.get("Referrer-Policy"), "same-origin")
        self.assertEqual(login_headers.get("Cache-Control"), "no-store")

        bad_form = "password=wrong-password"
        for _ in range(9):
            status, _, _ = self.request(
                "POST", "/_hes/login", body=bad_form,
                headers={
                    "Origin": "https://" + self.host,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Content-Length": str(len(bad_form)),
                },
            )
            self.assertEqual(status, 401)

        form = "password=" + self.password.replace(" ", "+")
        status, headers, _ = self.request(
            "POST", "/_hes/login", body=form,
            headers={
                "Origin": "https://" + self.host,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(form)),
            },
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "https://" + self.host)
        cookie = headers.get("Set-Cookie", "")
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Max-Age=" + str(gateway.SESSION_TTL), cookie)
        token = cookie.split(";", 1)[0]
        self.assertTrue(gateway._session_valid(token.split("=", 1)[1]))
        db_path = Path(os.environ["HES_GATEWAY_SESSION_DB"])
        self.assertEqual(db_path.stat().st_mode & 0o777, 0o600)
        import sqlite3
        with sqlite3.connect(db_path) as db:
            stored = db.execute("SELECT token_hash FROM device_sessions").fetchone()[0]
        self.assertNotEqual(stored, token.split("=", 1)[1])
        self.assertIn("Max-Age=" + str(gateway.SESSION_TTL), headers.get("Set-Cookie", ""))

        status, headers, body = self.request(
            "GET", "/", headers={"Cookie": token, "Origin": "https://" + self.host}
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIn("خروج از حساب / Sign out".encode("utf-8"), body)
        self.assertIn(b'<details class="hes-account-menu">', body)
        self.assertIn(b'data-hes-logout', body)
        self.assertNotIn(b'<header><form', body)
        self.assertTrue(any("Max-Age=" + str(gateway.SESSION_TTL) in value
                            for value in headers.get_all("Set-Cookie", [])))
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        self.assertIn("frame-ancestors 'none'", headers.get("Content-Security-Policy", ""))
        refreshed_cookies = headers.get_all("Set-Cookie", [])
        self.assertTrue(any("hes_gateway_session=" in value for value in refreshed_cookies))
        self.assertFalse(any("upstream-forgery" in value for value in refreshed_cookies))
        self.assertEqual(self.upstream.seen_host, self.host)
        self.assertEqual(self.upstream.seen_origin, "https://" + self.host)

        status, asset_headers, _ = self.request(
            "GET", "/static/hes-official-logo.webp",
            headers={"Cookie": token, "Origin": "https://" + self.host},
        )
        self.assertEqual(status, 200)
        self.assertEqual(asset_headers.get("Cache-Control"), "private, max-age=3600")

        chat_body = '{"token":"not-a-real-chat-token"}'
        status, chat_headers, chat_payload = self.request(
            "POST", "/api/mother-chat/session", body=chat_body,
            headers={"Cookie": token + "; hes_mother_session=chat-token; theme=dark",
                     "Origin": "https://" + self.host,
                     "Content-Type": "application/json", "Content-Length": str(len(chat_body))},
        )
        self.assertEqual(status, 200)
        self.assertEqual(chat_payload, b'{"status":"OK"}')
        self.assertEqual(self.upstream.post_host, self.host)
        self.assertEqual(self.upstream.post_origin, "https://" + self.host)
        self.assertNotIn(gateway.SESSION_COOKIE, self.upstream.post_cookie or "")
        self.assertIn("hes_mother_session=chat-token", self.upstream.post_cookie or "")
        self.assertIn("theme=dark", self.upstream.post_cookie or "")
        self.assertIn("hes_mother_session=chat-session", chat_headers.get("Set-Cookie", ""))

        status, chat_logout_headers, _ = self.request(
            "POST", "/api/mother-chat/logout",
            headers={"Cookie": token, "Origin": "https://" + self.host},
        )
        self.assertEqual(status, 200)
        self.assertIn("hes_mother_session=chat-session", chat_logout_headers.get("Set-Cookie", ""))

        status, headers, _ = self.request(
            "POST", "/_hes/logout",
            headers={"Cookie": token, "Origin": "https://" + self.host},
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "https://" + self.host + "/_hes/login")
        self.assertFalse(gateway._session_valid(token.split("=", 1)[1]))

    def test_top_level_get_requires_browser_fetch_metadata(self):
        status, _, _ = self.request("GET", "/")
        self.assertEqual(status, 403)
        status, _, _ = self.request("GET", "/", headers={"Sec-Fetch-Site": "none"})
        self.assertEqual(status, 303)

    def test_originless_post_requires_exact_same_origin_referer(self):
        body = "password=wrong-password"
        headers = {
            "Referer": "https://" + self.host + "/_hes/login",
            "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/x-www-form-urlencoded",
            "Content-Length": str(len(body)),
        }
        status, _, _ = self.request("POST", "/_hes/login", body=body, headers=headers)
        self.assertEqual(status, 401)
        headers["Referer"] = "https://evil.example/_hes/login"
        status, _, _ = self.request("POST", "/_hes/login", body=body, headers=headers)
        self.assertEqual(status, 403)
        headers.pop("Referer")
        status, _, _ = self.request("POST", "/_hes/login", body=body, headers=headers)
        self.assertEqual(status, 403)

    def test_cross_origin_post_is_rejected(self):
        status, _, _ = self.request(
            "POST", "/_hes/login", body="password=anything",
            headers={
                "Origin": "https://evil.example",
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": "16",
            },
        )
        self.assertEqual(status, 403)

    def test_public_host_must_come_from_tailscale_forwarded_host(self):
        status, _, _ = self.request("GET", "/", headers={"X-Forwarded-Host": "evil.example"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("GET", "/", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_bounded_unix_server_rejects_untrusted_local_process(self):
        with tempfile.TemporaryDirectory() as directory:
            socket_path = str(Path(directory) / "ingress.sock")
            server = gateway.BoundedUnixHTTPServer(
                socket_path, gateway.Handler,
                expected_cgroup="/system.slice/tailscaled.service",
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                    conn.connect(socket_path)
                    conn.sendall(
                        b"GET / HTTP/1.1\r\n"
                        b"Host: localhost\r\n"
                        b"X-Forwarded-Host: hes-test.example.ts.net:8443\r\n"
                        b"X-Forwarded-For: 203.0.113.10\r\n"
                        b"Connection: close\r\n\r\n"
                    )
                    conn.settimeout(5)
                    try:
                        response = conn.recv(4096)
                    except ConnectionResetError:
                        response = b""
                    self.assertEqual(response, b"")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_bounded_unix_server_processes_only_authenticated_peer(self):
        with tempfile.TemporaryDirectory() as directory:
            socket_path = str(Path(directory) / "ingress.sock")
            server = gateway.BoundedUnixHTTPServer(
                socket_path, gateway.Handler,
                expected_cgroup="/system.slice/tailscaled.service",
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, {
                    "HES_GATEWAY_PUBLIC_HOST": "hes-test.example.ts.net:8443",
                    "HES_GATEWAY_PASSWORD_HASH": "test",
                }), patch.object(gateway, "is_trusted_tailscale_peer", return_value=True):
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                        conn.connect(socket_path)
                        conn.sendall(
                            b"GET / HTTP/1.1\r\n"
                            b"Host: localhost\r\n"
                        b"X-Forwarded-Host: hes-test.example.ts.net:8443\r\n"
                        b"X-Forwarded-For: 203.0.113.10\r\n"
                        b"Sec-Fetch-Site: none\r\n"
                            b"Connection: close\r\n\r\n"
                        )
                        conn.settimeout(5)
                        response = conn.recv(4096)
                        self.assertIn(b"303", response)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

if __name__ == "__main__":
    unittest.main()
