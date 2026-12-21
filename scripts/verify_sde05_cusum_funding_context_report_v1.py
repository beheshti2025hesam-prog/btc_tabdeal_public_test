#!/usr/bin/env python3
from __future__ import annotations
import hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"research"/"sde05"))
import cusum_funding_context_v1 as sde05

OUT=ROOT/"reports/research/sde05_cusum_funding_context_dev_2023_2024_20261221"

def sha(p:Path)->str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verify(path:Path,meta:dict)->dict:
    rows=[json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    base=[]
    for row in rows:
        item=dict(row); item.pop("event_hash",None); item.pop("previous_event_hash",None); base.append(item)
    rebuilt=sde05.hash_chain(base)
    valid=len(rows)==len(rebuilt) and all(
        a.get("event_hash")==b.get("event_hash")
        and a.get("previous_event_hash")==b.get("previous_event_hash")
        for a,b in zip(rows,rebuilt)
    )
    if not valid: raise SystemExit(f"hash-chain verification failed: {path.name}")
    final_hash=rows[-1]["event_hash"] if rows else None
    if final_hash!=meta.get("final_event_hash"):
        raise SystemExit(f"final event hash mismatch: {path.name}")
    if len(rows)!=meta["rows"] or sha(path)!=meta["sha256"]:
        raise SystemExit(f"journal manifest mismatch: {path.name}")
    return {"file":path.name,"rows":len(rows),"sha256":sha(path),"hash_chain_valid":True}

def main():
    report_path=OUT/"report.json"
    report=json.loads(report_path.read_text())
    prereg=ROOT/"docs/research/SDE05_CUSUM_FUNDING_CONTEXT_PREREGISTRATION_V1_2026-12-21.md"
    manifest=ROOT/"evidence/sde05_development_2023_2024/normalized_data_manifest.json"
    if sha(prereg)!=report["preregistration_sha256"]:
        raise SystemExit("preregistration SHA-256 mismatch")
    if sha(manifest)!=report["normalized_data_manifest_sha256"]:
        raise SystemExit("development data manifest SHA-256 mismatch")
    if report["historical_2025_2026_scored"] is not False:
        raise SystemExit("holdout policy violated")
    if report["net_performance_eligible"] is not False:
        raise SystemExit("unverified execution costs cannot be net-performance eligible")
    source_hashes={
        "strategy_module_sha256":ROOT/"research/sde05/cusum_funding_context_v1.py",
        "runner_sha256":ROOT/"scripts/run_sde05_cusum_funding_context_v1.py",
        "collector_sha256":ROOT/"scripts/collect_sde05_development_data_v1.py",
        "simulator_sha256":ROOT/"research/sde04/shared_r3_futures_simulator_v2.py",
    }
    for key,path in source_hashes.items():
        if sha(path)!=report[key]:
            raise SystemExit(f"source-code hash mismatch: {key}")
    results={}
    event=report["decision_journal"]
    results[event["file"]]=verify(OUT/event["file"],event)
    decision_rows=[json.loads(line) for line in (OUT/event["file"]).read_text().splitlines() if line.strip()]
    resolved_ids={x["candidate_id"] for x in decision_rows if x.get("status")=="RESOLVED" and x.get("candidate_id")}
    for cost,meta in report["outcome_journals"].items():
        results[meta["file"]]=verify(OUT/meta["file"],meta)
        outcome_rows=[json.loads(line) for line in (OUT/meta["file"]).read_text().splitlines() if line.strip()]
        outcome_ids={x["candidate_id"] for x in outcome_rows}
        if outcome_ids!=resolved_ids or len(outcome_rows)!=len(resolved_ids):
            raise SystemExit(f"candidate/outcome identity mismatch: {cost}")
    if report["unexplained_simulator_nonfills"]!=0 or not report["candidate_accounting_complete"]:
        raise SystemExit("candidate accounting gate failed")
    print(json.dumps({"report_sha256":sha(report_path),"preregistration_sha256":report["preregistration_sha256"],
        "development_screen":report["development_screen"],"acceptance_status":report["acceptance_status"],
        "journals":results},indent=2,sort_keys=True))
if __name__=="__main__":
    main()
