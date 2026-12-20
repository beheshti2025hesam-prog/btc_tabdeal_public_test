#!/usr/bin/env python3
"""Build a provenance-pinned Gate.io Spot BTC_USDT 15m/1h/4h dataset for 2021-2025."""
from __future__ import annotations
import argparse, hashlib, json, os
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

START = int(datetime(2021, 1, 1, tzinfo=timezone.utc).timestamp())
END = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
EXPECTED_15M = (END - START) // 900
EARLY_MONTHS = [f"{year}{month:02d}" for year in (2021, 2022, 2023)
                for month in range(1, 13) if not (year == 2023 and month > 3)]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"INVALID_JSONL:{path}:{number}") from exc
    return rows


def write_jsonl(path: Path, rows: Iterable[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".partial")
    digest = hashlib.sha256()
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            line = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
            stream.write(line)
            digest.update(line.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return digest.hexdigest()


def normalize_15m(row: dict, *, source_segment: str) -> dict:
    open_time = int(row.get("open_time", row.get("timestamp")))
    close_time = int(row.get("close_time", open_time + 900))
    if close_time != open_time + 900 or row.get("closed") is not True:
        raise ValueError("15M_CANDLE_NOT_CLOSED_OR_INVALID_TIME")
    normalized = {
        "source": "gateio_public_spot", "source_segment": source_segment,
        "symbol": "BTC_USDT", "timeframe": "15m", "open_time": open_time,
        "close_time": close_time, "open": float(row["open"]),
        "high": float(row["high"]), "low": float(row["low"]),
        "close": float(row["close"]), "volume": float(row["volume"]),
        "quote_volume": float(row["quote_volume"]), "closed": True,
    }
    if "raw_source_sha256" in row:
        normalized["raw_source_sha256"] = row["raw_source_sha256"]
    trade_count = row.get("trade_count", row.get("trades_count"))
    if trade_count is not None:
        normalized["trades_count"] = int(trade_count)
    if not all(normalized[k] > 0 for k in ("open", "high", "low", "close")):
        raise ValueError("NON_POSITIVE_OHLC")
    if normalized["high"] < max(normalized["open"], normalized["close"], normalized["low"]):
        raise ValueError("INVALID_OHLC_HIGH")
    if normalized["low"] > min(normalized["open"], normalized["close"], normalized["high"]):
        raise ValueError("INVALID_OHLC_LOW")
    return normalized


def aggregate_timeframe(rows_15m: list[dict], timeframe: str) -> list[dict]:
    seconds = {"1h": 3600, "4h": 14400}[timeframe]
    width = seconds // 900
    output = []
    for offset in range(0, len(rows_15m), width):
        group = rows_15m[offset:offset + width]
        if len(group) != width:
            raise ValueError(f"INCOMPLETE_{timeframe.upper()}_BUCKET")
        start = int(group[0]["open_time"])
        if start % seconds != 0:
            raise ValueError(f"UNALIGNED_{timeframe.upper()}_BUCKET:{start}")
        if any(int(row["open_time"]) != start + i * 900 for i, row in enumerate(group)):
            raise ValueError(f"GAP_IN_{timeframe.upper()}_BUCKET:{start}")
        result = {
            "source": "gateio_public_spot", "source_segment": "derived_from_official_15m",
            "symbol": "BTC_USDT", "timeframe": timeframe,
            "open_time": start, "close_time": start + seconds,
            "open": group[0]["open"], "high": max(row["high"] for row in group),
            "low": min(row["low"] for row in group), "close": group[-1]["close"],
            "volume": sum(row["volume"] for row in group),
            "quote_volume": sum(row["quote_volume"] for row in group),
            "closed": True, "source_15m_rows": width,
        }
        if all("trades_count" in row for row in group):
            result["trades_count"] = sum(row["trades_count"] for row in group)
        output.append(result)
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--early-deals-dir", type=Path, required=True)
    parser.add_argument("--early-deals-manifest", type=Path, required=True)
    parser.add_argument("--existing-15m", type=Path, required=True)
    parser.add_argument("--existing-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    early_manifest = json.loads(args.early_deals_manifest.read_text(encoding="utf-8"))
    existing_manifest = json.loads(args.existing_manifest.read_text(encoding="utf-8"))
    early_manifest_sha = sha256_file(args.early_deals_manifest)
    existing_manifest_sha = sha256_file(args.existing_manifest)
    existing_source_sha = sha256_file(args.existing_15m)
    expected_existing = next(x["sha256"] for x in existing_manifest["files"] if x["timeframe"] == "15m")
    if existing_source_sha != expected_existing:
        raise ValueError("EXISTING_15M_SOURCE_HASH_MISMATCH")

    missing = [m for m in EARLY_MONTHS if m not in early_manifest.get("months", {})]
    incomplete = [m for m in EARLY_MONTHS if m in early_manifest.get("months", {})
                  and early_manifest["months"][m].get("coverage_complete") is not True]
    if missing or incomplete:
        raise ValueError(f"EARLY_ARCHIVE_INCOMPLETE:missing={missing}:incomplete={incomplete}")

    rows_15m, early_sources = [], []
    for month in EARLY_MONTHS:
        record = early_manifest["months"][month]
        source_path = args.early_deals_dir / f"BTC_USDT-{month}-15m.jsonl"
        if sha256_file(source_path) != record["candles_sha256"]:
            raise ValueError(f"EARLY_MONTH_HASH_MISMATCH:{month}")
        monthly = read_jsonl(source_path)
        if len(monthly) != record["expected_candle_count"]:
            raise ValueError(f"EARLY_MONTH_ROW_COUNT_MISMATCH:{month}")
        rows_15m.extend(normalize_15m(row, source_segment="official_gate_spot_deals_archive")
                        for row in monthly)
        early_sources.append({
            "month": month, "url": record["url"],
            "raw_compressed_sha256": record["raw_compressed_sha256"],
            "candles_sha256": record["candles_sha256"],
            "trade_rows_accepted": record["trade_rows_accepted"],
            "candle_count": record["candle_count"],
        })

    for row in read_jsonl(args.existing_15m):
        stamp = int(row["open_time"])
        if int(datetime(2023, 4, 1, tzinfo=timezone.utc).timestamp()) <= stamp < END:
            rows_15m.append(normalize_15m(
                row, source_segment=str(row.get("source_segment", "previously_verified_official_spot_archive"))))

    rows_15m.sort(key=lambda row: int(row["open_time"]))
    timestamps = [int(row["open_time"]) for row in rows_15m]
    if len(timestamps) != EXPECTED_15M:
        raise ValueError(f"15M_ROW_COUNT_MISMATCH:{len(timestamps)}:{EXPECTED_15M}")
    if timestamps[0] != START or timestamps[-1] != END - 900:
        raise ValueError("15M_WINDOW_BOUNDARY_MISMATCH")
    if len(set(timestamps)) != len(timestamps):
        raise ValueError("15M_DUPLICATES_FOUND")
    if any(b - a != 900 for a, b in zip(timestamps, timestamps[1:])):
        raise ValueError("15M_GAP_FOUND")

    rows_1h = aggregate_timeframe(rows_15m, "1h")
    rows_4h = aggregate_timeframe(rows_15m, "4h")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for timeframe, rows in (("15m", rows_15m), ("1h", rows_1h), ("4h", rows_4h)):
        path = args.output_dir / f"BTC_USDT_{timeframe}.jsonl"
        digest = write_jsonl(path, rows)
        files.append({"timeframe": timeframe, "path": path.name, "rows": len(rows),
                      "sha256": digest, "first_open_time": int(rows[0]["open_time"]),
                      "last_open_time": int(rows[-1]["open_time"])})

    manifest = {
        "schema": "hes_gateio_spot_historical_dataset_v1",
        "source": "Gate.io official Spot BTC_USDT", "symbol": "BTC_USDT",
        "data_window": {"start_utc": "2021-01-01T00:00:00Z",
                        "end_exclusive_utc": "2026-01-01T00:00:00Z"},
        "start_open_time": START, "end_exclusive_time": END,
        "builder_script_sha256": sha256_file(Path(__file__).resolve()),
        "provenance": {
            "2021-01_to_2023-03": {"source": "official monthly Gate.io Spot deals",
                "manifest_path": str(args.early_deals_manifest),
                "manifest_sha256": early_manifest_sha, "months": early_sources},
            "2023-04_to_2025-12": {"source": "previously verified official Gate.io Spot archive",
                "normalized_15m_path": str(args.existing_15m),
                "normalized_15m_sha256": existing_source_sha,
                "source_manifest_path": str(args.existing_manifest),
                "source_manifest_sha256": existing_manifest_sha},
            "higher_timeframes": "UTC aggregation from complete 15m bars; 1h=4 bars, 4h=16 bars",
        },
        "quality": {"expected_15m_rows": EXPECTED_15M, "15m_rows": len(rows_15m),
                    "1h_rows": len(rows_1h), "4h_rows": len(rows_4h),
                    "15m_gaps": 0, "15m_duplicates": 0, "invalid_rows": 0, "all_closed": True},
        "files": files,
        "safety": {"research_only": True, "production_files_modified": False,
                   "execution_enabled": False, "orders_placed": False},
    }
    manifest_path = args.output_dir / "manifest.json"
    temporary = manifest_path.with_suffix(".json.partial")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, manifest_path)
    print(json.dumps({"status": "DATASET_BUILT", "manifest": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path), "quality": manifest["quality"],
        "files": files, "safety": manifest["safety"]}, indent=2))


if __name__ == "__main__":
    main()
