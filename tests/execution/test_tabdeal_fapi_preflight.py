import json
import unittest

from core.execution.tabdeal_fapi_preflight import (
    TabdealPreflightError,
    run_tabdeal_fapi_preflight,
)


class TabdealFapiPreflightTests(unittest.TestCase):
    def setUp(self):
        self.responses = {
            "ping": {},
            "time": {"serverTime": 1793618289138},
            "exchangeInfo": {"symbols": [
                {"symbol": "ETH_USDT", "status": "TRADING", "baseAsset": "ETH", "quoteAsset": "USDT", "pricePrecision": 2, "quantityPrecision": 3},
                {"symbol": "BTC_USDT", "status": "TRADING", "baseAsset": "BTC", "quoteAsset": "USDT", "pricePrecision": 1, "quantityPrecision": 5},
            ]},
        }

    def getter(self, path):
        return 200, json.dumps(self.responses[path]).encode()

    def test_exact_instrument_and_precision_are_verified_read_only(self):
        result = run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289000)
        self.assertEqual(result["connectivity"], "OK")
        self.assertEqual(result["instrument"]["symbol"], "BTC_USDT")
        self.assertEqual(result["instrument"]["price_precision"], 1)
        self.assertEqual(result["instrument"]["quantity_precision"], 5)
        self.assertEqual(result["market_count"], 2)
        self.assertEqual(result["server_clock_offset_ms"], 138)
        self.assertFalse(result["execution_ready"])
        self.assertFalse(result["order_submission_performed"])

    def test_leverage_20_remains_unverified(self):
        result = run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)
        self.assertEqual(result["target_leverage"], 20)
        self.assertFalse(result["max_leverage_verified"])
        self.assertEqual(result["target_leverage_supported"], "UNKNOWN_NOT_EXPOSED_BY_PUBLIC_EXCHANGE_INFO")

    def test_compact_symbol_alias_is_not_accepted(self):
        with self.assertRaisesRegex(TabdealPreflightError, "EXPECTED_SYMBOL_NOT_UNIQUE:BTCUSDT"):
            run_tabdeal_fapi_preflight(getter=self.getter, expected_symbol="BTCUSDT", local_time_ms=lambda: 1793618289138)

    def test_duplicate_symbol_is_rejected(self):
        self.responses["exchangeInfo"]["symbols"].append(dict(self.responses["exchangeInfo"]["symbols"][1]))
        with self.assertRaisesRegex(TabdealPreflightError, "EXPECTED_SYMBOL_NOT_UNIQUE"):
            run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)

    def test_inactive_instrument_is_rejected(self):
        self.responses["exchangeInfo"]["symbols"][1]["status"] = "HALT"
        with self.assertRaisesRegex(TabdealPreflightError, "INSTRUMENT_NOT_TRADING"):
            run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)

    def test_asset_mismatch_is_rejected(self):
        self.responses["exchangeInfo"]["symbols"][1]["quoteAsset"] = "IRT"
        with self.assertRaisesRegex(TabdealPreflightError, "INSTRUMENT_ASSET_MAPPING_MISMATCH"):
            run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)

    def test_malformed_precision_is_rejected(self):
        self.responses["exchangeInfo"]["symbols"][1]["quantityPrecision"] = True
        with self.assertRaisesRegex(TabdealPreflightError, "INSTRUMENT_PRECISION_INVALID"):
            run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)

    def test_http_failure_is_fail_closed(self):
        def broken(path):
            return (503, b"maintenance") if path == "ping" else self.getter(path)
        with self.assertRaisesRegex(TabdealPreflightError, "PUBLIC_ENDPOINT_HTTP_503"):
            run_tabdeal_fapi_preflight(getter=broken, local_time_ms=lambda: 1793618289138)

    def test_invalid_server_time_is_rejected(self):
        self.responses["time"] = {"serverTime": "1793618289138"}
        with self.assertRaisesRegex(TabdealPreflightError, "SERVER_TIME_RESPONSE_INVALID"):
            run_tabdeal_fapi_preflight(getter=self.getter, local_time_ms=lambda: 1793618289138)


if __name__ == "__main__":
    unittest.main()
