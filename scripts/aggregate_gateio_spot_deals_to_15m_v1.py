#!/usr/bin/env python3
"""Aggregate Gate.io monthly Spot deal archives into deterministic 15m OHLCV JSONL."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expected_month_candle_count(month: str) -> int:
    year, mon = int(month[:4]), int(month[4:])
    return monthrange(year, mon)[1] * 96


def aggregate_trade_rows(rows):
    """Aggregate CSV rows [timestamp, trade_id, price, amount, side] into 15m bars."""
    buckets = {}
    trade_count = 0
    min_timestamp = None
    max_timestamp = None
    for line_number, row in enumerate(rows, start=1):
        if len(row) < 5:
            raise ValueError(f"CSV_SCHEMA_INVALID:{line_number}")
        try:
            timestamp = Decimal(row[0])
            trade_id = int(row[1])
            price = Decimal(row[2])
            amount = Decimal(row[3])
            side = int(row[4])
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"CSV_VALUE_INVALID:{line_number}") from exc
        if (not timestamp.is_finite() or not price.is_finite()
                or not amount.is_finite() or price <= 0 or amount < 0
                or side not in (1, 2)):
            raise ValueError(f"TRADE_VALUE_OUT_OF_RANGE:{line_number}")

        bucket = int(timestamp // Decimal(900)) * 900
        order_key = (timestamp, trade_id)
        candle = buckets.get(bucket)
        if candle is None:
            candle = {
                "open": price, "close": price, "high": price, "low": price,
                "volume": Decimal(0), "quote_volume": Decimal(0),
                "taker_buy_base_volume": Decimal(0),
                "taker_sell_base_volume": Decimal(0), "trade_count": 0,
                "_open_key": order_key, "_close_key": order_key,
            }
            buckets[bucket] = candle
        else:
            if order_key < candle["_open_key"]:
                candle["open"] = price
                candle["_open_key"] = order_key
            if order_key > candle["_close_key"]:
                candle["close"] = price
                candle["_close_key"] = order_key
            candle["high"] = max(candle["high"], price)
            candle["low"] = min(candle["low"], price)

        candle["volume"] += amount
        candle["quote_volume"] += price * amount
        if side == 2:
            candle["taker_buy_base_volume"] += amount
        else:
            candle["taker_sell_base_volume"] += amount
        candle["trade_count"] += 1
        trade_count += 1
        min_timestamp = timestamp if min_timestamp is None else min(min_timestamp, timestamp)
        max_timestamp = timestamp if max_timestamp is None else max(max_timestamp, timestamp)

    for candle in buckets.values():
        candle.pop("_open_key", None)
        candle.pop("_close_key", None)
    return buckets, trade_count, min_timestamp, max_timestamp


def validate_month_coverage(month: str, buckets: dict) -> int:
    year, mon = int(month[:4]), int(month[4:])
    expected = expected_month_candle_count(month)
    start = int(datetime(year, mon, 1, tzinfo=timezone.utc).timestamp())
    keys = sorted(buckets)
    if (len(keys) != expected or not keys or keys[0] != start
            or keys[-1] != start + (expected - 1) * 900
            or any(keys[i] - keys[i - 1] != 900 for i in range(1, len(keys)))):
        raise ValueError(
            f"MONTH_COVERAGE_INVALID:{month}:actual={len(keys)}:expected={expected}"
        )
    return expected


def write_month_candles(month: str, buckets: dict, raw_sha256: str,
                        output_path: Path, retrieved_at: str) -> str:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".partial")
    digest = hashlib.sha256()
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for bucket in sorted(buckets):
            candle = buckets[bucket]
            row = {
                "schema": "gateio_spot_deals_15m_v1",
                "source": "gateio_public_spot",
                "source_segment": "official_monthly_spot_deals_archive",
                "symbol": "BTC_USDT",
                "timeframe": "15m",
                "timestamp": bucket,
                "open_time": bucket,
                "close_time": bucket + 900,
                "open": format(candle["open"], ".6f"),
                "high": format(candle["high"], ".6f"),
                "low": format(candle["low"], ".6f"),
                "close": format(candle["close"], ".6f"),
                "volume": format(candle["volume"], ".6f"),
                "quote_volume": format(candle["quote_volume"], ".12f"),
                "taker_buy_base_volume": format(candle["taker_buy_base_volume"], ".6f"),
                "taker_sell_base_volume": format(candle["taker_sell_base_volume"], ".6f"),
                "trade_count": candle["trade_count"],
                "closed": True,
                "raw_source_sha256": raw_sha256,
                "source_month": month,
                "retrieved_at": retrieved_at,
            }
            line = json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
            stream.write(line)
            digest.update(line.encode("utf-8"))
    temporary.replace(output_path)
    return digest.hexdigest()


def process_month(month: str, raw_dir: Path, output_dir: Path,
                  manifest: dict, resume: bool = True) -> tuple[str, dict]:
    raw_path = raw_dir / f"BTC_USDT-{month}.csv.gz"
    candle_path = output_dir / "candles_15m_monthly" / f"BTC_USDT-{month}-15m.jsonl"
    if not raw_path.exists():
        raise FileNotFoundError(f"RAW_MONTH_NOT_FOUND:{raw_path}")
    raw_hash = sha256_file(raw_path)
    previous = manifest.get("months", {}).get(month, {})
    if (resume and candle_path.exists() and previous.get("coverage_complete")
            and previous.get("raw_compressed_sha256") == raw_hash
            and previous.get("candles_sha256") == sha256_file(candle_path)):
        return month, previous

    with gzip.open(raw_path, "rt", newline="") as stream:
        buckets, trade_count, min_timestamp, max_timestamp = aggregate_trade_rows(
            csv.reader(stream)
        )
    expected = validate_month_coverage(month, buckets)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    candle_hash = write_month_candles(
        month, buckets, raw_hash, candle_path, retrieved_at
    )
    year, mon = int(month[:4]), int(month[4:])
    start = int(datetime(year, mon, 1, tzinfo=timezone.utc).timestamp())
    record = {
        "month": month,
        "url": f"https://download.gatedata.org/spot/deals/{month}/BTC_USDT-{month}.csv.gz",
        "raw_file": raw_path.name,
        "raw_compressed_sha256": raw_hash,
        "raw_compressed_bytes": raw_path.stat().st_size,
        "trade_rows_accepted": trade_count,
        "expected_candle_count": expected,
        "candle_count": len(buckets),
        "candles_file": str(candle_path.relative_to(output_dir)),
        "candles_sha256": candle_hash,
        "first_trade_time_utc": datetime.fromtimestamp(
            float(min_timestamp), timezone.utc
        ).isoformat(),
        "last_trade_time_utc": datetime.fromtimestamp(
            float(max_timestamp), timezone.utc
        ).isoformat(),
        "month_start_open_time": start,
        "coverage_complete": True,
    }
    return month, record


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--months", nargs="+", required=True,
                        help="YYYYMM month identifiers")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--no-resume", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.workers < 1:
        raise SystemExit("--workers must be >= 1")
    months = sorted(set(args.months))
    for month in months:
        if len(month) != 6 or not month.isdigit():
            raise SystemExit(f"Invalid month identifier: {month}")
        year, mon = int(month[:4]), int(month[4:])
        if not 1 <= mon <= 12:
            raise SystemExit(f"Invalid month identifier: {month}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {
        "schema": "hes_gateio_spot_monthly_deals_archive_v1",
        "source": "Gate.io official Spot monthly deals archive",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "months": {},
    }
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                process_month, month, args.raw_dir, args.output_dir,
                manifest, not args.no_resume,
            ): month
            for month in months
        }
        for future in as_completed(futures):
            month, record = future.result()
            manifest["months"][month] = record
            temporary = manifest_path.with_suffix(".json.partial")
            temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
            temporary.replace(manifest_path)
    print(json.dumps({
        "status": "COMPLETE",
        "months_processed": months,
        "months_complete": len(manifest["months"]),
        "manifest_path": str(manifest_path),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
