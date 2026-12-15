import importlib.util
from pathlib import Path
import unittest
import os
import socket
import threading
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

    def test_proxy_v2_parses_only_loopback_trusted_peer(self):
        signature = gateway.PROXY_V2_SIGNATURE
        ipv4_payload = bytes([203, 0, 113, 7, 127, 0, 0, 1]) + (443).to_bytes(2, "big") + (8766).to_bytes(2, "big")
        packet = signature + bytes([0x21, 0x11]) + len(ipv4_payload).to_bytes(2, "big") + ipv4_payload
        self.assertEqual(gateway.parse_proxy_v2("127.0.0.1", packet), ("203.0.113.7", 443))
        with self.assertRaises(ValueError):
            gateway.parse_proxy_v2("203.0.113.9", packet)
        with self.assertRaises(ValueError):
            gateway.parse_proxy_v2("127.0.0.1", b"invalid")
        ipv6_source = bytes.fromhex("20010db8000000000000000000000007")
        ipv6_dest = bytes.fromhex("20010db8000000000000000000000001")
        ipv6_payload = ipv6_source + ipv6_dest + (443).to_bytes(2, "big") + (8766).to_bytes(2, "big")
        ipv6_packet = signature + bytes([0x21, 0x21]) + len(ipv6_payload).to_bytes(2, "big") + ipv6_payload
        self.assertEqual(gateway.parse_proxy_v2("::1", ipv6_packet), ("2001:db8::7", 443))

    def test_login_rate_limit_is_per_source_and_expires(self):
        with patch.object(gateway.time, "monotonic", return_value=1000):
            for _ in range(10):
                self.assertTrue(gateway._login_rate_ok("203.0.113.1"))
            self.assertFalse(gateway._login_rate_ok("203.0.113.1"))
            self.assertTrue(gateway._login_rate_ok("203.0.113.2"))
        with patch.object(gateway.time, "monotonic", return_value=1601):
            self.assertTrue(gateway._login_rate_ok("203.0.113.1"))

    def test_gateway_startup_fails_closed_without_proxy_protocol(self):
        with patch.dict(os.environ, {"HES_GATEWAY_PUBLIC_HOST": "hes-test.example:8443", "HES_GATEWAY_PASSWORD_HASH": "test"}, clear=True), patch.object(gateway.sys, "argv", ["gateway.py"]):
            with self.assertRaisesRegex(SystemExit, "HES_GATEWAY_PROXY_PROTOCOL=2 is required"):
                gateway.main()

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
        self.env = patch.dict(os.environ, {
            "HES_GATEWAY_PUBLIC_HOST": self.host,
            "HES_GATEWAY_PASSWORD_HASH": gateway.password_hash(self.password),
        })
        self.env.start()
        self.port_patch = patch.object(gateway, "UPSTREAM_PORT", self.upstream.server_port)
        self.port_patch.start()
        with gateway.LOCK:
            gateway.SESSIONS.clear()
            gateway.REQUEST_EVENTS.clear()
            gateway.LOGIN_EVENTS.clear()

    def tearDown(self):
        self.port_patch.stop()
        self.env.stop()
        self.gateway.shutdown()
        self.upstream.shutdown()
        self.gateway.server_close()
        self.upstream.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=5)
        merged = {"Host": self.host}
        if headers:
            merged.update(headers)
        conn.request(method, path, body=body, headers=merged)
        response = conn.getresponse()
        payload = response.read()
        result = (response.status, dict(response.getheaders()), payload)
        conn.close()
        return result

    def test_login_session_proxy_csp_and_logout(self):
        status, headers, _ = self.request("GET", "/")
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/_hes/login")

        status, _, page = self.request("GET", "/_hes/login")
        self.assertEqual(status, 200)
        self.assertIn("رمز عبور".encode("utf-8"), page)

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
        cookie = headers.get("Set-Cookie", "")
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        token = cookie.split(";", 1)[0]

        status, headers, body = self.request(
            "GET", "/", headers={"Cookie": token, "Origin": "https://" + self.host}
        )
        self.assertEqual(status, 200)
        self.assertIn("خروج / Sign out".encode("utf-8"), body)
        self.assertEqual(headers.get("Content-Security-Policy"), "default-src 'self'; script-src 'self'")
        self.assertNotIn("hes_gateway_session", headers.get("Set-Cookie", ""))
        self.assertEqual(self.upstream.seen_host, self.host)
        self.assertEqual(self.upstream.seen_origin, "https://" + self.host)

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
        self.assertEqual(headers.get("Location"), "/_hes/login")
        self.assertFalse(gateway._session_valid(token.split("=", 1)[1]))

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


    def test_bounded_server_consumes_proxy_v2_and_uses_real_client_ip(self):
        server = gateway.BoundedHTTPServer(("127.0.0.1", 0), gateway.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        signature = gateway.PROXY_V2_SIGNATURE
        address = bytes([203, 0, 113, 7, 127, 0, 0, 1]) + (443).to_bytes(2, "big") + (8766).to_bytes(2, "big")
        preamble = signature + bytes([0x21, 0x11]) + len(address).to_bytes(2, "big") + address
        body = b"password=wrong"
        request = (
            b"POST /_hes/login HTTP/1.1\r\n"
            + ("Host: " + self.host + "\r\n").encode()
            + ("Origin: https://" + self.host + "\r\n").encode()
            + b"Content-Type: application/x-www-form-urlencoded\r\n"
            + ("Content-Length: " + str(len(body)) + "\r\n").encode()
            + b"Connection: close\r\n\r\n"
            + body
        )
        try:
            with patch.dict(os.environ, {"HES_GATEWAY_PROXY_PROTOCOL": "2"}):
                with socket.create_connection(server.server_address, timeout=5) as conn:
                    conn.sendall(preamble + request)
                    response = bytearray()
                    while b"\r\n\r\n" not in response:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        response.extend(chunk)
                    header_end = response.find(b"\r\n\r\n")
                    self.assertGreaterEqual(header_end, 0, bytes(response[:120]))
                    headers = response[:header_end].decode("latin-1").split("\r\n")
                    content_length = next(int(line.split(":", 1)[1].strip()) for line in headers[1:]
                                           if line.casefold().startswith("content-length:"))
                    while len(response) - header_end - 4 < content_length:
                        response.extend(conn.recv(4096))
            self.assertTrue(response.startswith(b"HTTP/1.0 401"), bytes(response[:80]))
            self.assertEqual(len(gateway.LOGIN_EVENTS["203.0.113.7"]), 1)
            self.assertNotIn("127.0.0.1", gateway.LOGIN_EVENTS)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_bounded_server_rejects_missing_proxy_preamble(self):
        server = gateway.BoundedHTTPServer(("127.0.0.1", 0), gateway.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {"HES_GATEWAY_PROXY_PROTOCOL": "2"}):
                with socket.create_connection(server.server_address, timeout=5) as conn:
                    conn.sendall(b"GET / HTTP/1.1\r\nHost: " + self.host.encode() + b"\r\n\r\n")
                    conn.settimeout(5)
                    self.assertEqual(conn.recv(4096), b"")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
