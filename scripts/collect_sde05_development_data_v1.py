#!/usr/bin/env python3
"""Build a 2023-2024-only SDE-05 development dataset from verified SDE-04 raw archives."""
from __future__ import annotations
import argparse, hashlib, json, shutil, subprocess, sys
from pathlib import Path

MONTHS = [f"{year}{month:02d}" for year in (2023, 2024) for month in range(1, 13)]
KINDS = ("candlesticks_5m", "funding_applies", "mark_prices")

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, default=Path("/tmp/hes-sde04-funding-data-v1"))
    parser.add_argument("--output-root", type=Path, default=Path("/tmp/hes-sde05-development-data-v1"))
    args = parser.parse_args()
    if args.output_root.exists() and any(args.output_root.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty development root: {args.output_root}")
    source_raw = args.source_root / "raw"
    source_raw_manifest = json.loads((args.source_root / "raw_manifest.json").read_text())
    source_mark_manifest = json.loads((args.source_root / "mark_manifest.json").read_text())
    source_gap_manifest = json.loads((args.source_root / "gap_repair_manifest.json").read_text())
    raw_by_month = {x["month"]: x for x in source_raw_manifest["months"]}
    mark_by_month = {x["month"]: x for x in source_mark_manifest["months"]}
    gap_by_month = {x["month"]: x for x in source_gap_manifest["months"]}
    if not all(m in raw_by_month and m in mark_by_month for m in MONTHS):
        raise RuntimeError("source archive manifests do not cover the frozen 2023-2024 development period")
    dst = args.output_root / "raw"
    dst.mkdir(parents=True, exist_ok=True)
    copied = []
    for month in MONTHS:
        items = [raw_by_month[month]["candlesticks_5m"], raw_by_month[month]["funding_applies"],
                 mark_by_month[month]["mark_prices"]]
        for item in items:
            source = source_raw / item["file"]
            if not source.exists() or sha(source) != item["sha256"]:
                raise RuntimeError(f"source archive failed frozen SHA-256 verification: {source}")
            target = dst / item["file"]
            shutil.copy2(source, target)
            if sha(target) != item["sha256"]:
                raise RuntimeError(f"copied archive SHA-256 mismatch: {target}")
            copied.append(item["file"])
    for month in MONTHS:
        if month in gap_by_month:
            item = gap_by_month[month]
            source = source_raw / item["file"]
            if not source.exists() or sha(source) != item["sha256"]:
                raise RuntimeError(f"source gap diagnostic archive failed SHA-256 verification: {source}")
            target = dst / item["file"]
            shutil.copy2(source, target)
            if sha(target) != item["sha256"]:
                raise RuntimeError(f"copied gap archive SHA-256 mismatch: {target}")
            copied.append(item["file"])
    collector = Path(__file__).resolve().parents[1] / "scripts/collect_sde04_funding_data_v1.py"
    cmd = [sys.executable, str(collector), "--root", str(args.output_root),
           "--start-month", "202301", "--end-month", "202412", "--reuse-existing"]
    result = subprocess.run(cmd, text=True)
    if result.returncode:
        raise SystemExit(result.returncode)
    out_raw = json.loads((args.output_root / "raw_manifest.json").read_text())
    out_mark = json.loads((args.output_root / "mark_manifest.json").read_text())
    if [x["month"] for x in out_raw["months"]] != MONTHS or [x["month"] for x in out_mark["months"]] != MONTHS:
        raise RuntimeError("development collector produced unexpected month coverage")
    # The shared SDE-04 collector's legacy audit writer hard-codes its full-period end date.
    # Correct only this metadata field in the SDE-05 slice; no normalized row is changed.
    audit_path = args.output_root / "data_audit.json"
    audit = json.loads(audit_path.read_text())
    audit["schema"] = "hes.sde05_data_audit_v1"
    audit["period_utc"] = ["2023-01-01", "2024-12-31"]
    audit["historical_2025_2026_read"] = False
    audit_path.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"months": MONTHS, "verified_copied_archives": len(copied),
                      "period_utc": audit["period_utc"],
                      "futures_5m_rows": audit["futures_5m_rows"],
                      "mark_5m_rows": audit["mark_5m_rows"],
                      "funding_rows": audit["funding_rows"],
                      "historical_2025_2026_read": False,
                      "output_root": str(args.output_root)}, indent=2))

if __name__ == "__main__":
    main()
