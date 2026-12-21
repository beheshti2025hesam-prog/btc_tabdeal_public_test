#!/usr/bin/env python3
"""Download and normalize official Gate.io BTC_USDT futures archives for SDE-04.

Raw archives are kept outside Git. No price interpolation or 5m gap filling is done.
The optional 1m archives are fetched only to document missing 5m intervals; they
are never used to reconstruct the normalized execution series.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import gzip
import hashlib
import json
import time
import urllib.request
from collections import Counter
from pathlib import Path


BASE = "https://download.gatedata.org/futures_usdt"
GAP_REPAIR_MONTHS = {"202305", "202501", "202504", "202510", "202605"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, path: Path, reuse: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if reuse and path.exists() and path.stat().st_size > 0:
        with path.open("rb") as f:
            if f.read(2) == b"\x1f\x8b":
                return
    last_error = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "HES-SDE04-read-only-research/1.0"})
            with urllib.request.urlopen(req, timeout=90) as response, path.open("wb") as out:
                if response.status != 200:
                    raise RuntimeError(f"HTTP {response.status}")
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    out.write(block)
            with path.open("rb") as f:
                if f.read(2) != b"\x1f\x8b":
                    raise RuntimeError("archive response is not gzip")
            return
        except Exception as exc:
            last_error = str(exc)
            time.sleep(attempt + 1)
    raise RuntimeError(f"download failed: {url}: {last_error}")


def month_list(start: str, end: str) -> list[str]:
    sy, sm = int(start[:4]), int(start[4:])
    ey, em = int(end[:4]), int(end[4:])
    out = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        out.append(f"{y}{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def archive_meta(path: Path, url: str) -> dict:
    first = last = None
    count = 0
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if not row:
                continue
            if first is None:
                first = row
            last = row
            count += 1
    if count == 0:
        raise ValueError(f"empty archive: {path}")
    return {
        "file": path.name, "url": url, "sha256": sha256(path),
        "bytes": path.stat().st_size, "rows": count,
        "first": first, "last": last,
    }


def month_start_epoch(ym: str) -> int:
    import datetime
    dt = datetime.datetime(int(ym[:4]), int(ym[4:]), 1, tzinfo=datetime.timezone.utc)
    return int(dt.timestamp())


def normalize(root: Path, months: list[str], crosscheck_path: Path | None) -> dict:
    raw = root / "raw"
    out = root / "normalized"
    out.mkdir(parents=True, exist_ok=True)
    futures_path = out / "futures_5m.csv"
    mark_path = out / "mark_5m.csv"
    funding_path = out / "funding_applies.csv"

    futures_ts, mark_ts, funding_ts = [], [], []
    monthly = []
    with futures_path.open("w", newline="") as ff, mark_path.open("w", newline="") as mf, funding_path.open("w", newline="") as fundf:
        fw, mw, fundw = csv.writer(ff), csv.writer(mf), csv.writer(fundf)
        fw.writerow(["timestamp", "open", "high", "low", "close", "volume", "source"])
        mw.writerow(["timestamp", "open", "high", "low", "close"])
        fundw.writerow(["timestamp", "rate"])

        for ym in months:
            year, month = int(ym[:4]), int(ym[4:])
            days = calendar.monthrange(year, month)[1]
            expected = days * 288
            fut_path = raw / f"candlesticks_5m_{ym}.csv.gz"
            fun_path = raw / f"funding_applies_{ym}.csv.gz"
            mark_raw = raw / f"mark_prices_{ym}.csv.gz"

            month_fut = []
            with gzip.open(fut_path, "rt", encoding="utf-8-sig", newline="") as f:
                for row in csv.reader(f):
                    if not row:
                        continue
                    ts = int(row[0]); volume = float(row[1])
                    o, h, l, c = map(float, row[2:6])
                    if min(o, h, l, c) <= 0 or h < max(o, c, l) or l > min(o, c, h):
                        raise ValueError(f"invalid OHLC in {ym} at {ts}")
                    fw.writerow([ts, o, h, l, c, volume, "ARCHIVE_5M"])
                    month_fut.append(ts)
                    futures_ts.append(ts)

            month_funding = []
            with gzip.open(fun_path, "rt", encoding="utf-8-sig", newline="") as f:
                for row in csv.reader(f):
                    if not row:
                        continue
                    ts, rate = int(row[0]), float(row[1])
                    fundw.writerow([ts, rate])
                    month_funding.append(ts)
                    funding_ts.append(ts)

            # Stream tick-level mark prices into 5m OHLC without forward filling.
            month_mark = []
            current_bucket = None
            bucket_open = bucket_high = bucket_low = bucket_close = None
            with gzip.open(mark_raw, "rt", encoding="utf-8-sig", newline="") as f:
                for row in csv.reader(f):
                    if not row:
                        continue
                    ts = float(row[0]); bucket = int(ts // 300) * 300
                    px = float(row[2])  # official mark-price field
                    if px <= 0:
                        raise ValueError(f"invalid mark price in {ym} at {ts}")
                    if current_bucket is None:
                        current_bucket = bucket
                        bucket_open = bucket_high = bucket_low = bucket_close = px
                    elif bucket != current_bucket:
                        mw.writerow([current_bucket, bucket_open, bucket_high, bucket_low, bucket_close])
                        month_mark.append(current_bucket); mark_ts.append(current_bucket)
                        current_bucket = bucket
                        bucket_open = bucket_high = bucket_low = bucket_close = px
                    else:
                        bucket_high = max(bucket_high, px)
                        bucket_low = min(bucket_low, px)
                        bucket_close = px
            if current_bucket is not None:
                mw.writerow([current_bucket, bucket_open, bucket_high, bucket_low, bucket_close])
                month_mark.append(current_bucket); mark_ts.append(current_bucket)

            start = month_start_epoch(ym)
            expected_ts = set(range(start, start + expected * 300, 300))
            missing_fut = sorted(expected_ts - set(month_fut))
            missing_mark = sorted(expected_ts - set(month_mark))
            intervals = Counter(b-a for a,b in zip(month_funding, month_funding[1:]))
            monthly.append({
                "month": ym, "expected_5m_rows": expected,
                "futures_rows": len(month_fut), "futures_missing_5m": missing_fut,
                "mark_rows": len(month_mark), "mark_missing_5m": missing_mark,
                "funding_rows": len(month_funding), "funding_intervals_seconds": dict(intervals),
            })

    def gap_count(ts: list[int]) -> tuple[int, list[list[int]]]:
        gaps = [[a, b, b-a] for a,b in zip(ts, ts[1:]) if b-a != 300]
        return len(gaps), gaps
    futures_ts.sort(); mark_ts.sort(); funding_ts.sort()
    f_gap_n, f_gaps = gap_count(futures_ts)
    m_gap_n, m_gaps = gap_count(mark_ts)
    common = sorted(set(futures_ts).intersection(mark_ts))
    c_gap_n, c_gaps = gap_count(common)
    bucket_counts = Counter((t // 900) * 900 for t in common)
    signal15 = sorted(t for t,n in bucket_counts.items() if n == 3)
    segments = []
    current = []
    for t in signal15:
        if current and t-current[-1] != 900:
            segments.append(current); current = []
        current.append(t)
    if current:
        segments.append(current)
    funding_intervals = Counter(b-a for a,b in zip(funding_ts, funding_ts[1:]))
    funding_offsets = Counter(t % 900 for t in funding_ts)

    crosscheck = {"rows": 0, "exact_rate_matches": 0, "mismatches": 0, "sha256": None}
    if crosscheck_path and crosscheck_path.exists():
        with crosscheck_path.open(newline="") as f:
            rows = list(csv.DictReader(f))
        crosscheck = {
            "rows": len(rows),
            "exact_rate_matches": sum(1 for r in rows if r["exact_rate_match"].lower() == "true"),
            "mismatches": sum(1 for r in rows if r["exact_rate_match"].lower() != "true"),
            "sha256": sha256(crosscheck_path),
        }

    audit = {
        "schema": "hes_sde04_data_audit_v1", "months": len(months),
        "period_utc": ["2023-01-01", "2026-11-30"],
        "futures_5m_rows": len(futures_ts), "mark_5m_rows": len(mark_ts),
        "funding_rows": len(funding_ts), "execution_mark_common_rows": len(common),
        "execution_global_gap_count": f_gap_n, "execution_gap_examples": f_gaps[:30],
        "mark_global_gap_count": m_gap_n, "mark_gap_examples": m_gaps[:30],
        "common_gap_count": c_gap_n, "common_gap_examples": c_gaps[:30],
        "complete_15m_bars": len(signal15), "continuous_15m_segments": len(segments),
        "shortest_segment_15m_bars": min(map(len, segments)) if segments else 0,
        "funding_interval_counts": dict(funding_intervals),
        "funding_timestamp_offset_seconds": dict(funding_offsets),
        "funding_api_archive_crosscheck": crosscheck,
        "reconstructed_5m_rows": 0,
        "gap_policy": "No interpolation or forward-fill; 1m gap archives are diagnostic only.",
        "monthly": monthly,
    }
    (root / "data_audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    return audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("/tmp/hes-sde04-funding-data-v1"))
    parser.add_argument("--start-month", default="202301")
    parser.add_argument("--end-month", default="202611")
    parser.add_argument("--reuse-existing", action="store_true")
    parser.add_argument("--crosscheck-file", type=Path, default=None)
    args = parser.parse_args()
    months = month_list(args.start_month, args.end_month)
    raw = args.root / "raw"; raw.mkdir(parents=True, exist_ok=True)
    gap_manifest = []

    for i, ym in enumerate(months, 1):
        for kind in ("candlesticks_5m", "funding_applies", "mark_prices"):
            name = f"{kind}_{ym}.csv.gz"
            path = raw / name
            url = f"{BASE}/{kind}/{ym}/BTC_USDT-{ym}.csv.gz"
            fetch(url, path, args.reuse_existing)
        if i % 6 == 0:
            print(f"downloaded {i}/{len(months)} months", flush=True)

    # Gap months are determined from the frozen audit; these 1m files are not used in normalization.
    for ym in sorted(GAP_REPAIR_MONTHS.intersection(months)):
        name = f"candlesticks_1m_{ym}.csv.gz"
        path = raw / name
        url = f"{BASE}/candlesticks_1m/{ym}/BTC_USDT-{ym}.csv.gz"
        fetch(url, path, args.reuse_existing)
        gap_manifest.append({"month": ym, **archive_meta(path, url)})

    # Rebuild manifests with stable per-month schemas.
    raw_months = []
    mark_months = []
    for ym in months:
        raw_months.append({
            "month": ym,
            "candlesticks_5m": archive_meta(raw / f"candlesticks_5m_{ym}.csv.gz", f"{BASE}/candlesticks_5m/{ym}/BTC_USDT-{ym}.csv.gz"),
            "funding_applies": archive_meta(raw / f"funding_applies_{ym}.csv.gz", f"{BASE}/funding_applies/{ym}/BTC_USDT-{ym}.csv.gz"),
        })
        mark_months.append({
            "month": ym,
            "mark_prices": archive_meta(raw / f"mark_prices_{ym}.csv.gz", f"{BASE}/mark_prices/{ym}/BTC_USDT-{ym}.csv.gz"),
        })
    (args.root / "raw_manifest.json").write_text(json.dumps({"schema":"hes_sde04_gate_futures_dataset_v1","months":raw_months},indent=2)+"\n")
    (args.root / "mark_manifest.json").write_text(json.dumps({"schema":"hes_sde04_gate_mark_price_archives_v1","months":mark_months},indent=2)+"\n")
    (args.root / "gap_repair_manifest.json").write_text(json.dumps({"schema":"hes_sde04_gap_repair_archives_v1","months":gap_manifest},indent=2)+"\n")

    audit = normalize(args.root, months, args.crosscheck_file)
    print(json.dumps({k:v for k,v in audit.items() if k != "monthly"}, indent=2))


if __name__ == "__main__":
    main()
