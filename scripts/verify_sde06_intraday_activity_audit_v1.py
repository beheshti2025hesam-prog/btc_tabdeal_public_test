#!/usr/bin/env python3
from __future__ import annotations
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"reports/research/sde06_intraday_activity_seasonality_audit_2023_2024_20261221"
PREREG=ROOT/"docs/research/SDE06_INTRADAY_ACTIVITY_SEASONALITY_AUDIT_PREREGISTRATION_V1_2026-12-21.md"
MANIFEST=ROOT/"evidence/sde05_development_2023_2024/normalized_data_manifest.json"

def sha(p:Path)->str: return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    report=json.loads((OUT/"report.json").read_text())
    artifacts=json.loads((OUT/"artifact_manifest.json").read_text())
    if sha(PREREG)!=report["provenance"]["preregistration_sha256"]:
        raise SystemExit("preregistration hash mismatch")
    if sha(MANIFEST)!=report["provenance"]["manifest_sha256"]:
        raise SystemExit("normalized data manifest hash mismatch")
    for key,path in (
        ("module_sha256",ROOT/"research/sde06/intraday_activity_seasonality_v1.py"),
        ("runner_sha256",ROOT/"scripts/run_sde06_intraday_activity_seasonality_audit_v1.py"),
    ):
        if sha(path)!=report[key]: raise SystemExit(f"source hash mismatch: {key}")
    flags=report
    if flags["strategy_scored"] or flags["candidate_generated"] or flags["sde_confirmatory_hypothesis_slot_consumed"] or flags["true_liquidity_measured"]:
        raise SystemExit("data-only/no-strategy authority boundary violated")
    prov=report["provenance"]
    if prov["historical_2025_2026_read"] or prov["period_utc"]!=["2023-01-01","2024-12-31"]:
        raise SystemExit("historical holdout boundary violated")
    actual={p.name for p in OUT.iterdir() if p.name!="artifact_manifest.json"}
    if actual!=set(artifacts): raise SystemExit("artifact manifest file set mismatch")
    for name,meta in artifacts.items():
        p=OUT/name
        if not p.exists() or p.stat().st_size!=meta["bytes"] or sha(p)!=meta["sha256"]:
            raise SystemExit(f"artifact hash/size mismatch: {name}")
    summary=report["summary"]
    if summary["decision"]!="ROBUST_ACTIVITY_OR_VOLATILITY_SEASONALITY_SUPPORTED":
        raise SystemExit("unexpected preregistered audit decision")
    if summary["strategy_scored"] or summary["candidate_generated"] or summary["directional_returns_used"] or summary["strategy_outcomes_used"]:
        raise SystemExit("strategy outcome contamination detected")
    if summary["true_liquidity_measured"] or summary["sde_confirmatory_hypothesis_slot_consumed"]:
        raise SystemExit("liquidity/slot claim invalid")
    if len(summary["supported_primary_tests"])!=4:
        raise SystemExit("not all four primary tests are supported")
    for name,test in summary["primary_tests"].items():
        ci=test["ci95_week_block_bootstrap"]
        if test["p_value_holm_4_tests"]>=0.05 or not (ci[0]>0 or ci[1]<0):
            raise SystemExit(f"primary test does not meet frozen decision rule: {name}")
        if not test["same_direction_2023_2024"] or min(test["yearly_week_block_counts"].values())<12:
            raise SystemExit(f"year stability rule failed: {name}")
    print(json.dumps({"report_sha256":sha(OUT/"report.json"),"decision":summary["decision"],
        "complete_days":summary["complete_days"],"complete_weeks":summary["complete_weeks"],
        "primary_tests_verified":len(summary["supported_primary_tests"]),
        "strategy_scored":False,"slot_consumed":False,"artifacts":artifacts},indent=2,sort_keys=True))

if __name__=="__main__": main()
