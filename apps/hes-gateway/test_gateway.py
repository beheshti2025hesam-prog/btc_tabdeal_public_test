import importlib.util
from pathlib import Path
import unittest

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

    def test_password_hash_verifies_and_is_salted(self):
        first = gateway.password_hash("correct horse battery staple 2026")
        second = gateway.password_hash("correct horse battery staple 2026")
        self.assertNotEqual(first, second)
        self.assertTrue(gateway.verify_password("correct horse battery staple 2026", first))
        self.assertFalse(gateway.verify_password("wrong password", first))
        self.assertFalse(gateway.verify_password("correct horse battery staple 2026", "invalid"))

if __name__ == "__main__":
    unittest.main()
