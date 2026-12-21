#!/usr/bin/env python3
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"research"/"sde06"))
import intraday_activity_seasonality_v1 as sde06

EXPECTED_DATA_MANIFEST_SHA256="bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a"
EXPECTED_PREREG_SHA256="0da4e11f33a2c456502931a2d7b23789163178689c39876773e0b0774172787b"
EVIDENCE=ROOT/"evidence/sde05_development_2023_2024"
PREREG=ROOT/"docs/research/SDE06_INTRADAY_ACTIVITY_SEASONALITY_AUDIT_PREREGISTRATION_V1_2026-12-21.md"

def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_frozen_ohlcv(data_root:Path)->tuple[pd.DataFrame,dict]:
    manifest_path=EVIDENCE/"normalized_data_manifest.json"
    if sha(manifest_path)!=EXPECTED_DATA_MANIFEST_SHA256:
        raise ValueError("SDE-05 normalized data manifest hash mismatch")
    if sha(PREREG)!=EXPECTED_PREREG_SHA256:
        raise ValueError("SDE-06A preregistration hash mismatch")
    manifest=json.loads(manifest_path.read_text())
    if manifest["period_utc"]!=["2023-01-01","2024-12-31"] or manifest["historical_2025_2026_read"]:
        raise ValueError("wrong data period or holdout policy")
    expected=manifest["normalized_files"]["futures_5m.csv"]
    path=data_root/"futures_5m.csv"
    if not path.exists() or sha(path)!=expected["sha256"] or path.stat().st_size!=expected["bytes"]:
        raise ValueError("futures_5m.csv hash/size differs from frozen manifest")
    with path.open(newline="") as f:
        reader=csv.DictReader(f); rows=list(reader)
    if len(rows)!=expected["rows"] or not rows:
        raise ValueError("futures_5m.csv row count mismatch")
    if rows[0]["timestamp"]!=expected["first_timestamp"] or rows[-1]["timestamp"]!=expected["last_timestamp"]:
        raise ValueError("futures_5m.csv boundary timestamp mismatch")
    timestamps=pd.to_datetime([int(float(x["timestamp"])) for x in rows],unit="s",utc=True)
    if timestamps.min()<pd.Timestamp("2023-01-01T00:00:00Z") or timestamps.max()>=pd.Timestamp("2025-01-01T00:00:00Z"):
        raise ValueError("data includes rows outside 2023-2024")
    frame=pd.DataFrame([{k:float(row[k]) for k in ("open","high","low","close","volume")} for row in rows],
                       index=pd.DatetimeIndex(timestamps))
    return frame,{"manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256,
        "preregistration_sha256":EXPECTED_PREREG_SHA256,
        "futures_5m_sha256":expected["sha256"],"futures_5m_rows":len(rows),
        "first_timestamp":str(timestamps.min()),"last_timestamp":str(timestamps.max()),
        "period_utc":["2023-01-01","2024-12-31"],"historical_2025_2026_read":False}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data-dir",type=Path,default=Path("/tmp/hes-sde05-development-data-v1/normalized"))
    parser.add_argument("--output-dir",type=Path,default=ROOT/"reports/research/sde06_intraday_activity_seasonality_audit_2023_2024_20261221")
    parser.add_argument("--bootstrap",type=int,default=5000)
    parser.add_argument("--permutations",type=int,default=20000)
    args=parser.parse_args()
    if args.output_dir.exists():
        raise SystemExit(f"refusing to overwrite existing output directory: {args.output_dir}")
    frame,provenance=load_frozen_ohlcv(args.data_dir)
    result=sde06.run_audit(frame,n_boot=args.bootstrap,n_perm=args.permutations)
    args.output_dir.mkdir(parents=True,exist_ok=False)
    result["hour_of_day_profile"].to_csv(args.output_dir/"hour_of_day_profile.csv",index=False)
    result["hour_of_week_profile"].to_csv(args.output_dir/"hour_of_week_profile.csv",index=False)
    result["weekly_effects"].to_csv(args.output_dir/"weekly_primary_effects.csv",index=False)
    result["daily_profiles"].to_csv(args.output_dir/"complete_daily_profiles.csv",index=False)
    report={"schema":"hes_sde06_intraday_activity_seasonality_audit_v1",
        "study_id":"SDE06A_INTRADAY_ACTIVITY_SEASONALITY",
        "provenance":provenance,"summary":result["summary"],
        "analysis":{"bootstrap_resamples":args.bootstrap,"sign_flip_permutations":args.permutations,
            "bootstrap_seed":20261221,"permutation_seed":20261222,
            "primary_tests":4,"holm_familywise_alpha":0.05},
        "strategy_scored":False,"candidate_generated":False,
        "sde_confirmatory_hypothesis_slot_consumed":False,
        "true_liquidity_measured":False,
        "module_sha256":sha(ROOT/"research/sde06/intraday_activity_seasonality_v1.py"),
        "runner_sha256":sha(Path(__file__).resolve())}
    report_path=args.output_dir/"report.json"
    report_path.write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n")
    artifacts={}
    for path in sorted(args.output_dir.iterdir()):
        artifacts[path.name]={"sha256":sha(path),"bytes":path.stat().st_size}
    (args.output_dir/"artifact_manifest.json").write_text(json.dumps(artifacts,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"decision":result["summary"]["decision"],
        "complete_days":result["summary"]["complete_days"],
        "complete_weeks":result["summary"]["complete_weeks"],
        "supported_primary_tests":result["summary"]["supported_primary_tests"],
        "primary_tests":result["summary"]["primary_tests"],
        "output_dir":str(args.output_dir)},indent=2,sort_keys=True))

if __name__=="__main__":
    main()
