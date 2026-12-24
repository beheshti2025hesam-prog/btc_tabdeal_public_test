import unittest

from forward.gateio_mother_snapshot_witness_v1 import (
    WitnessValidationError,
    canonical_market_values_sha256,
    expected_open_times,
    normalize_gateio_candle,
    normalize_local_candle,
    validate_witness_input,
    verify_timeframe_rows,
)


def _local_row(open_time, *, close="100.5", closed=True):
    return {
        "open_time": open_time,
        "open": "100",
        "high": "101",
        "low": "99",
        "close": close,
        "volume": "12.5",
        "quote_volume": "1250.0",
        "closed": closed,
    }


def _gate_row(row):
    return [
        str(row["open_time"]),
        row["quote_volume"],
        row["close"],
        row["high"],
        row["low"],
        row["open"],
        row["volume"],
        "true" if row["closed"] else "false",
    ]


def _spec(rows):
    normalized = [normalize_local_candle(row) for row in rows]
    return {
        "rows": len(rows),
        "interval_seconds": 60,
        "first_open_time": rows[0]["open_time"],
        "last_open_time": rows[-1]["open_time"],
        "mother_batch_sha256": "a" * 64,
        "market_values_sha256": canonical_market_values_sha256(normalized),
    }


class GateioMotherSnapshotWitnessTests(unittest.TestCase):
    def test_gateio_and_local_normalization_match(self):
        local = _local_row(1_000)
        self.assertEqual(normalize_gateio_candle(_gate_row(local)), normalize_local_candle(local))

    def test_canonical_digest_is_order_stable_by_normalized_row_order(self):
        rows = [normalize_local_candle(_local_row(1_000)), normalize_local_candle(_local_row(1_060))]
        self.assertEqual(canonical_market_values_sha256(rows), canonical_market_values_sha256(rows))

    def test_exact_pinned_window_passes(self):
        local = [_local_row(1_000), _local_row(1_060)]
        result = verify_timeframe_rows(
            "1m", _spec(local), [_gate_row(local[1]), _gate_row(local[0])],
            response_sha256="b" * 64, server_date="Mon, 21 Dec 2026 14:00:00 GMT",
        )
        self.assertTrue(result["match"])
        self.assertEqual(result["verified_rows"], 2)

    def test_market_value_mismatch_fails(self):
        local = [_local_row(1_000), _local_row(1_060)]
        changed = [_gate_row(local[0]), _gate_row(_local_row(1_060, close="100.6"))]
        result = verify_timeframe_rows("1m", _spec(local), changed, response_sha256="b" * 64)
        self.assertFalse(result["match"])
        self.assertNotEqual(result["observed_market_values_sha256"], result["expected_market_values_sha256"])

    def test_missing_timestamp_fails(self):
        local = [_local_row(1_000), _local_row(1_060)]
        result = verify_timeframe_rows("1m", _spec(local), [_gate_row(local[0])], response_sha256="b" * 64)
        self.assertFalse(result["match"])
        self.assertEqual(result["missing_open_times"], [1_060])

    def test_unclosed_candle_fails(self):
        local = [_local_row(1_000), _local_row(1_060)]
        rows = [_gate_row(local[0]), _gate_row(_local_row(1_060, closed=False))]
        result = verify_timeframe_rows("1m", _spec(local), rows, response_sha256="b" * 64)
        self.assertFalse(result["match"])
        self.assertEqual(result["unclosed_open_times"], [1_060])

    def test_duplicate_timestamp_fails(self):
        local = [_local_row(1_000), _local_row(1_060)]
        rows = [_gate_row(local[0]), _gate_row(local[1]), _gate_row(local[1])]
        result = verify_timeframe_rows("1m", _spec(local), rows, response_sha256="b" * 64)
        self.assertFalse(result["match"])
        self.assertEqual(result["duplicate_open_times"], [1_060])

    def test_non_contiguous_pinned_window_rejected(self):
        with self.assertRaisesRegex(WitnessValidationError, "TIMEFRAME_WINDOW_NOT_CONTIGUOUS"):
            expected_open_times({
                "rows": 3, "interval_seconds": 60,
                "first_open_time": 1_000, "last_open_time": 1_180,
            })

    def test_witness_input_requires_all_four_timeframes_and_digests(self):
        timeframes = {}
        for name, interval in (("15m", 900), ("1h", 3600), ("4h", 14400), ("1m", 60)):
            first = 1_000_000
            last = first + 239 * interval
            timeframes[name] = {
                "rows": 240, "interval_seconds": interval,
                "first_open_time": first, "last_open_time": last,
                "mother_batch_sha256": "a" * 64,
                "market_values_sha256": "b" * 64,
            }
        document = {
            "schema": "hes.gateio_mother_snapshot_witness_input.v1",
            "captured_at": "2026-12-21T14:51:09+00:00",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "decision": "NO_TRADE",
            "mother_snapshot_sha256": "c" * 64,
            "mother_audit_sha256": "d" * 64,
            "timeframes": timeframes,
        }
        validate_witness_input(document)
        del document["timeframes"]["1m"]
        with self.assertRaisesRegex(WitnessValidationError, "WITNESS_TIMEFRAME_SET_INVALID"):
            validate_witness_input(document)


if __name__ == "__main__":
    unittest.main()
