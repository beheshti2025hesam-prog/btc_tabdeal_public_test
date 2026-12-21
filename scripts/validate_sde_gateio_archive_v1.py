"""Read-only validator for the frozen SDE-01 Gate.io BTC_USDT archive."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

EXPECTED_MANIFEST_SHA256 = "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
CANONICAL_SOURCE = "gateio_public_spot"
CANONICAL_SYMBOL = "BTC_USDT"
TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
DISCOVERY_START_UTC = 1609459200
DISCOVERY_END_EXCLUSIVE_UTC = 1735689600
EXPECTED_DISCOVERY_ROWS = {"15m": 140256, "1h": 35064, "4h": 8766}


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def validate_candle_row(
    row: Any, *, timeframe: str, expected_open_time: int | None = None,
) -> None:
    """Raise ValueError for a malformed, noncanonical, or discontinuous candle."""
    if not isinstance(row, Mapping):
        raise ValueError("CANDLE_ROW_MAPPING_REQUIRED")
    seconds = TIMEFRAME_SECONDS.get(timeframe)
    if seconds is None:
        raise ValueError("TIMEFRAME_UNSUPPORTED")
    if row.get("source") != CANONICAL_SOURCE or row.get("symbol") != CANONICAL_SYMBOL:
        raise ValueError("CANDLE_MARKET_IDENTITY_MISMATCH")
    if row.get("timeframe") != timeframe or row.get("closed") is not True:
        raise ValueError("CANDLE_TIMEFRAME_OR_CLOSED_FLAG_INVALID")
    opened = row.get("open_time")
    if isinstance(opened, bool) or not isinstance(opened, int):
        raise ValueError("CANDLE_OPEN_TIME_INVALID")
    if expected_open_time is not None and opened != expected_open_time:
        raise ValueError("CANDLE_GAP_OR_DUPLICATE")
    if opened % seconds != 0 or row.get("close_time") != opened + seconds:
        raise ValueError("CANDLE_TIME_BOUNDARY_INVALID")
    values = [row.get(key) for key in ("open", "high", "low", "close", "volume", "quote_volume")]
    if not all(_finite_number(value) for value in values):
        raise ValueError("CANDLE_NUMERIC_FIELDS_INVALID")
    op, high, low, close, volume, quote_volume = map(float, values)
    if min(op, high, low, close) <= 0 or volume < 0 or quote_volume < 0:
        raise ValueError("CANDLE_OHLCV_NONPOSITIVE_OR_NEGATIVE")
    if high < max(op, close, low) or low > min(op, close, high):
        raise ValueError("CANDLE_OHLC_RANGE_INVALID")
    trades = row.get("trades_count")
    if isinstance(trades, bool) or not isinstance(trades, int) or trades < 0:
        raise ValueError("CANDLE_TRADES_COUNT_INVALID")


def _aggregate_add(
    aggregates: dict[int, dict[str, Any]], bucket: int, row: Mapping[str, Any],
) -> dict[str, Any]:
    current = aggregates.get(bucket)
    if current is None:
        current = {
            "count": 0, "open": float(row["open"]), "high": float(row["high"]),
            "low": float(row["low"]), "close": float(row["close"]),
            "volume": 0.0, "quote_volume": 0.0, "trades_count": 0,
        }
        aggregates[bucket] = current
    current["count"] += 1
    current["high"] = max(current["high"], float(row["high"]))
    current["low"] = min(current["low"], float(row["low"]))
    current["close"] = float(row["close"])
    current["volume"] += float(row["volume"])
    current["quote_volume"] += float(row["quote_volume"])
    current["trades_count"] += int(row["trades_count"])
    return current


def _aggregate_matches(aggregate: Mapping[str, Any], target: Mapping[str, Any]) -> bool:
    for key in ("open", "high", "low", "close", "volume", "quote_volume"):
        if not math.isclose(
            float(aggregate[key]), float(target[key]), rel_tol=1e-9, abs_tol=1e-7,
        ):
            return False
    return aggregate["trades_count"] == target.get("trades_count")


def _file_index(path: Path) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            result[int(row["open_time"])] = row
    return result


def _validate_file(
    *, root: Path, item: Mapping[str, Any], timeframe: str,
) -> tuple[dict[str, Any], Path]:
    relative = item.get("path")
    if not isinstance(relative, str) or Path(relative).name != relative:
        raise ValueError("MANIFEST_FILE_PATH_INVALID:" + timeframe)
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise ValueError("ARCHIVE_FILE_MISSING_OR_SYMLINK:" + timeframe)
    seconds = TIMEFRAME_SECONDS[timeframe]
    digest = hashlib.sha256()
    count = 0
    discovery_count = 0
    first_open = None
    last_open = None
    with path.open("rb") as handle:
        for raw in handle:
            digest.update(raw)
            try:
                row = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("ARCHIVE_JSONL_INVALID:" + timeframe) from exc
            opened = row.get("open_time") if isinstance(row, Mapping) else None
            expected_open = None if count == 0 else last_open + seconds
            validate_candle_row(row, timeframe=timeframe, expected_open_time=expected_open)
            count += 1
            if first_open is None:
                first_open = opened
            last_open = opened
            if DISCOVERY_START_UTC <= opened < DISCOVERY_END_EXCLUSIVE_UTC:
                discovery_count += 1

    actual_sha = digest.hexdigest()
    if count != item.get("rows"):
        raise ValueError("ARCHIVE_ROW_COUNT_MISMATCH:" + timeframe)
    if actual_sha != item.get("sha256"):
        raise ValueError("ARCHIVE_FILE_SHA256_MISMATCH:" + timeframe)
    if first_open != item.get("first_open_time") or last_open != item.get("last_open_time"):
        raise ValueError("ARCHIVE_COVERAGE_MISMATCH:" + timeframe)
    if discovery_count != EXPECTED_DISCOVERY_ROWS[timeframe]:
        raise ValueError("SDE_DISCOVERY_SLICE_COUNT_MISMATCH:" + timeframe)
    return {
        "timeframe": timeframe,
        "rows": count,
        "sha256": actual_sha,
        "first_open_time": first_open,
        "last_open_time": last_open,
        "discovery_rows_2021_2024": discovery_count,
        "status": "PASS",
    }, path


def validate_archive(
    dataset_root: str | Path,
    *,
    expected_manifest_sha256: str = EXPECTED_MANIFEST_SHA256,
) -> dict[str, Any]:
    """Verify pinned manifest, all files, candle continuity and 1h/4h aggregation."""
    root = Path(dataset_root).expanduser().resolve()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("ARCHIVE_ROOT_MISSING_OR_SYMLINK")
    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("ARCHIVE_MANIFEST_MISSING_OR_SYMLINK")
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_sha != expected_manifest_sha256:
        raise ValueError("SDE_ARCHIVE_MANIFEST_PIN_MISMATCH")
    manifest = json.loads(manifest_bytes)
    window = manifest.get("data_window", {})
    if window.get("start_utc") != "2021-01-01T00:00:00Z" or window.get("end_exclusive_utc") != "2026-01-01T00:00:00Z":
        raise ValueError("SDE_ARCHIVE_DATA_WINDOW_MISMATCH")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ValueError("ARCHIVE_MANIFEST_FILES_REQUIRED")
    by_tf = {item.get("timeframe"): item for item in entries if isinstance(item, Mapping)}
    if set(by_tf) != set(TIMEFRAME_SECONDS) or len(entries) != 3:
        raise ValueError("ARCHIVE_MANIFEST_TIMEFRAME_SET_INVALID")

    file_results: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    for timeframe in ("15m", "1h", "4h"):
        file_results[timeframe], paths[timeframe] = _validate_file(
            root=root, item=by_tf[timeframe], timeframe=timeframe,
        )

    hourly = _file_index(paths["1h"])
    four_hour = _file_index(paths["4h"])
    aggregates_1h: dict[int, dict[str, Any]] = {}
    aggregates_4h: dict[int, dict[str, Any]] = {}
    mismatches: list[dict[str, Any]] = []
    verified_1h = 0
    verified_4h = 0
    with paths["15m"].open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            opened = int(row["open_time"])
            hour_bucket = (opened // 3600) * 3600
            four_hour_bucket = (opened // 14400) * 14400
            hour_aggregate = _aggregate_add(aggregates_1h, hour_bucket, row)
            if hour_aggregate["count"] == 4:
                target = hourly.get(hour_bucket)
                if target is None or not _aggregate_matches(hour_aggregate, target):
                    if len(mismatches) < 10:
                        mismatches.append({"timeframe": "1h", "open_time": hour_bucket})
                else:
                    verified_1h += 1
                del aggregates_1h[hour_bucket]
            four_aggregate = _aggregate_add(aggregates_4h, four_hour_bucket, row)
            if four_aggregate["count"] == 16:
                target = four_hour.get(four_hour_bucket)
                if target is None or not _aggregate_matches(four_aggregate, target):
                    if len(mismatches) < 10:
                        mismatches.append({"timeframe": "4h", "open_time": four_hour_bucket})
                else:
                    verified_4h += 1
                del aggregates_4h[four_hour_bucket]

    aggregation_pass = (
        not aggregates_1h and not aggregates_4h
        and verified_1h == len(hourly) and verified_4h == len(four_hour)
        and not mismatches
    )
    if not aggregation_pass:
        raise ValueError("SDE_CROSS_TIMEFRAME_AGGREGATION_MISMATCH:" + json.dumps({
            "verified_1h": verified_1h, "expected_1h": len(hourly),
            "verified_4h": verified_4h, "expected_4h": len(four_hour),
            "mismatches": mismatches,
            "unfinished_1h": len(aggregates_1h), "unfinished_4h": len(aggregates_4h),
        }, sort_keys=True))
    return {
        "schema": "hes.sde_gateio_archive_validation.v1",
        "status": "PASS",
        "manifest_sha256": manifest_sha,
        "dataset_window_utc": window,
        "discovery_window_utc": ["2021-01-01T00:00:00Z", "2025-01-01T00:00:00Z"],
        "files": [file_results[tf] for tf in ("15m", "1h", "4h")],
        "cross_timeframe_aggregation": {
            "status": "PASS",
            "verified_1h_groups": verified_1h,
            "verified_4h_groups": verified_4h,
            "mismatch_count": 0,
        },
        "research_only": True,
        "production_authority": False,
        "mother_decision_authority": False,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-root",
        default="data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1",
    )
    args = parser.parse_args()
    try:
        result = validate_archive(args.dataset_root)
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error": f"{type(exc).__name__}:{str(exc)[:240]}"},
                         sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
