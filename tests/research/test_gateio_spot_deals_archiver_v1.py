import csv
import gzip
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[2] / "scripts" / "aggregate_gateio_spot_deals_to_15m_v1.py"
SPEC = importlib.util.spec_from_file_location("gateio_deals_archiver_v1", MODULE_PATH)
ARCHIVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ARCHIVER)


def test_expected_month_candle_count_handles_leap_year():
    assert ARCHIVER.expected_month_candle_count("202102") == 28 * 96
    assert ARCHIVER.expected_month_candle_count("202402") == 29 * 96


def test_aggregate_trade_rows_builds_ohlcv_and_taker_volumes():
    rows = [
        ["900.0", "1", "100", "1", "2"],
        ["901.0", "2", "101", "2", "1"],
        ["902.0", "3", "99", "3", "2"],
        ["1800.0", "4", "102", "1", "2"],
    ]
    buckets, trade_count, first, last = ARCHIVER.aggregate_trade_rows(rows)
    bar = buckets[900]
    assert bar["open"] == 100
    assert bar["high"] == 101
    assert bar["low"] == 99
    assert bar["close"] == 99
    assert bar["volume"] == 6
    assert bar["quote_volume"] == 597
    assert bar["taker_buy_base_volume"] == 4
    assert bar["taker_sell_base_volume"] == 2
    assert bar["trade_count"] == 3
    assert trade_count == 4
    assert first == 900
    assert last == 1800


def test_aggregate_trade_rows_is_deterministic_for_out_of_order_input():
    ordered = [
        ["900.0", "1", "100", "1", "2"],
        ["901.0", "2", "101", "1", "2"],
        ["902.0", "3", "99", "1", "1"],
    ]
    shuffled = [ordered[2], ordered[0], ordered[1]]
    a, *_ = ARCHIVER.aggregate_trade_rows(ordered)
    b, *_ = ARCHIVER.aggregate_trade_rows(shuffled)
    for field in ("open", "high", "low", "close", "volume", "quote_volume",
                  "taker_buy_base_volume", "taker_sell_base_volume", "trade_count"):
        assert a[900][field] == b[900][field]


def test_aggregate_trade_rows_rejects_invalid_side():
    with pytest.raises(ValueError, match="TRADE_VALUE_OUT_OF_RANGE"):
        ARCHIVER.aggregate_trade_rows([["900", "1", "100", "1", "3"]])


def test_validate_month_coverage_rejects_missing_bar():
    with pytest.raises(ValueError, match="MONTH_COVERAGE_INVALID"):
        ARCHIVER.validate_month_coverage("202102", {1612137600: {}})


def test_process_month_writes_verified_month_and_resume_skips(tmp_path):
    raw_dir = tmp_path / "raw"
    output_dir = tmp_path / "archive"
    raw_dir.mkdir()
    raw_path = raw_dir / "BTC_USDT-202102.csv.gz"
    start = int(datetime(2021, 2, 1, tzinfo=timezone.utc).timestamp())
    with gzip.open(raw_path, "wt", newline="") as stream:
        writer = csv.writer(stream)
        for index in range(28 * 96):
            writer.writerow([
                str(start + index * 900 + 1), str(index + 1),
                "30000.0", "0.01", "2" if index % 2 == 0 else "1",
            ])
    manifest = {"months": {}}
    month, record = ARCHIVER.process_month("202102", raw_dir, output_dir, manifest)
    target = output_dir / "candles_15m_monthly" / "BTC_USDT-202102-15m.jsonl"
    assert month == "202102"
    assert record["coverage_complete"] is True
    assert record["expected_candle_count"] == 28 * 96
    assert record["candle_count"] == 28 * 96
    assert record["raw_compressed_sha256"]
    assert record["candles_sha256"]
    rows = [json.loads(line) for line in target.read_text().splitlines()]
    assert len(rows) == 28 * 96
    assert rows[0]["source"] == "gateio_public_spot"
    assert rows[0]["closed"] is True
    manifest["months"]["202102"] = record
    before = target.stat().st_mtime_ns
    _, resumed = ARCHIVER.process_month("202102", raw_dir, output_dir, manifest)
    assert resumed == record
    assert target.stat().st_mtime_ns == before
