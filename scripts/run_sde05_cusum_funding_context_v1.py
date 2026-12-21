#!/usr/bin/env python3
"""Frozen SDE-05 2023-2024 discovery evaluator. Research only; never reads 2025-2026."""
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from pathlib import Path
from pandas import Timestamp

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"research"/"sde04"))
sys.path.insert(0,str(ROOT/"research"/"sde05"))
import funding_crowding_v1 as sde04
import shared_r3_futures_simulator_v2 as simulator
import cusum_funding_context_v1 as sde05

EXPECTED_PREREG_SHA256="d03b5a8ed1c58fe37be7c091810e0d5b88b1ce7340ae7b670371f06c3bafa0ac"
EXPECTED_DATA_MANIFEST_SHA256="bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a"
EVIDENCE=ROOT/"evidence/sde05_development_2023_2024"
PREREG=ROOT/"docs/research/SDE05_CUSUM_FUNDING_CONTEXT_PREREGISTRATION_V1_2026-12-21.md"
COSTS=sde04.COSTS

def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_data(raw_root:Path,data_root:Path)->dict:
    if sha(PREREG)!=EXPECTED_PREREG_SHA256:
        raise ValueError("frozen SDE-05 preregistration SHA-256 mismatch")
    manifest_path=EVIDENCE/"normalized_data_manifest.json"
    if sha(manifest_path)!=EXPECTED_DATA_MANIFEST_SHA256:
        raise ValueError("frozen SDE-05 development manifest SHA-256 mismatch")
    manifest=json.loads(manifest_path.read_text())
    if manifest["period_utc"]!=["2023-01-01","2024-12-31"] or manifest["historical_2025_2026_read"]:
        raise ValueError("development data period/holdout policy mismatch")
    if manifest["raw_archive_count"]!=73:
        raise ValueError("frozen development manifest must bind exactly 73 raw archive files")
    for name,key in [("raw_manifest.json","raw_manifest_sha256"),("mark_manifest.json","mark_manifest_sha256"),
                     ("gap_repair_manifest.json","gap_repair_manifest_sha256"),("data_audit.json","data_audit_sha256")]:
        if sha(EVIDENCE/name)!=manifest[key]:
            raise ValueError(f"committed evidence hash mismatch: {name}")
    audit=json.loads((EVIDENCE/"data_audit.json").read_text())
    if audit["period_utc"]!=["2023-01-01","2024-12-31"] or audit["schema"]!="hes.sde05_data_audit_v1" or audit.get("historical_2025_2026_read") is not False:
        raise ValueError("development data audit period/schema mismatch")
    for key,value in manifest["data_audit_summary"].items():
        if audit.get(key)!=value:
            raise ValueError(f"data audit summary mismatch: {key}")
    rawm=json.loads((EVIDENCE/"raw_manifest.json").read_text())
    markm=json.loads((EVIDENCE/"mark_manifest.json").read_text())
    gapm=json.loads((EVIDENCE/"gap_repair_manifest.json").read_text())
    expected_months=manifest["months"]
    if [x["month"] for x in rawm["months"]]!=expected_months or [x["month"] for x in markm["months"]]!=expected_months:
        raise ValueError("raw archive manifests contain unexpected months")
    raw_files=[]
    for month in expected_months:
        rm=next(x for x in rawm["months"] if x["month"]==month)
        mm=next(x for x in markm["months"] if x["month"]==month)
        raw_files.extend([rm["candlesticks_5m"],rm["funding_applies"],mm["mark_prices"]])
    raw_files.extend(gapm["months"])
    expected_names=set()
    for item in raw_files:
        path=raw_root/"raw"/item["file"]
        expected_names.add(item["file"])
        if not path.exists() or sha(path)!=item["sha256"]:
            raise ValueError(f"raw archive hash mismatch: {path}")
    actual_names={p.name for p in (raw_root/"raw").glob("*.csv.gz")}
    if actual_names!=expected_names or len(actual_names)!=73:
        raise ValueError("unexpected raw archive set/count; expected exactly 73 verified 2023-2024 files")
    actual_normalized_names={p.name for p in data_root.glob("*.csv")}
    if actual_normalized_names!=set(manifest["normalized_files"]):
        raise ValueError("unexpected normalized CSV set; refusing unmanifested data")
    normalized={}
    for name,expected in manifest["normalized_files"].items():
        path=data_root/name
        if not path.exists() or sha(path)!=expected["sha256"] or path.stat().st_size!=expected["bytes"]:
            raise ValueError(f"normalized file hash/size mismatch: {name}")
        with path.open(newline="") as f:
            reader=csv.DictReader(f); first=next(reader); last=first; count=1
            for row in reader: last=row; count+=1
        if count!=expected["rows"] or first["timestamp"]!=expected["first_timestamp"] or last["timestamp"]!=expected["last_timestamp"]:
            raise ValueError(f"normalized row-count/boundary mismatch: {name}")
        if int(float(first["timestamp"]))<1672531200 or int(float(last["timestamp"]))>=1735689600:
            raise ValueError(f"normalized file includes rows outside 2023-2024: {name}")
        normalized[name]=expected
    return {"preregistration_sha256":EXPECTED_PREREG_SHA256,
            "normalized_data_manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256,
            "raw_archives_verified":len(actual_names),"normalized_files":normalized,
            "data_audit_sha256":sha(EVIDENCE/"data_audit.json"),
            "data_audit_summary":{k:audit[k] for k in ["futures_5m_rows","mark_5m_rows","funding_rows",
                "execution_mark_common_rows","complete_15m_bars","common_gap_count","reconstructed_5m_rows"]}}

def cfg(cost:dict)->simulator.Cfg:
    return simulator.Cfg(leverage=1.0,risk_pct=0.0025,fee=cost["fee"],slip=cost["slip"],mmr=0.003,
        atr_sl=1.0,tp_r=1.0,max_hold=sde05.MAX_HOLD_15M,min_stop_pct=sde05.MIN_STOP_PCT,
        daily_loss=1.0,max_consec_loss=1000,cooldown_bars=0,start_equity=1000.0)

def write_jsonl(path:Path,records:list[dict])->dict:
    chained=sde05.hash_chain([sde04.json_safe(x) for x in records])
    path.write_text("".join(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n" for x in chained))
    return {"file":path.name,"rows":len(chained),"sha256":sha(path),"final_event_hash":chained[-1]["event_hash"] if chained else None}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data-dir",type=Path,default=Path("/tmp/hes-sde05-development-data-v1/normalized"))
    parser.add_argument("--raw-dir",type=Path,default=Path("/tmp/hes-sde05-development-data-v1"))
    parser.add_argument("--output-dir",type=Path,default=ROOT/"reports/research/sde05_cusum_funding_context_dev_2023_2024_20261221")
    args=parser.parse_args()
    if args.output_dir.exists():
        raise SystemExit(f"refusing to overwrite existing output directory: {args.output_dir}")
    provenance=verify_data(args.raw_dir,args.data_dir)
    execution,mark,funding=sde04.load_dataset(args.data_dir)
    if execution.index.min()<Timestamp("2023-01-01T00:00:00Z") or execution.index.max()>=Timestamp("2025-01-01T00:00:00Z"):
        raise ValueError("loaded execution data escaped the frozen 2023-2024 development period")
    signal15=sde04.build_signal_bars(execution)
    decisions,candidate_map,h4=sde05.generate_decisions(signal15,execution,mark,funding,EXPECTED_PREREG_SHA256)
    if not decisions:
        raise ValueError("empty decision journal")
    candidates=[x for x in decisions if x.get("status")=="CANDIDATE"]
    candidate_ids=[x["candidate_id"] for x in candidates]
    candidate_by_id={x["candidate_id"]:x for x in candidates}
    if len(candidate_ids)!=len(set(candidate_ids)):
        raise ValueError("duplicate candidate IDs")
    args.output_dir.mkdir(parents=True,exist_ok=False)
    all_results={}; trades_by_cost={}; nonfills_by_cost={}
    for cost_name,cost in COSTS.items():
        trades,nonfills=sde04.run_split("DEVELOPMENT_2023_2024",signal15,execution,mark,funding,
                                        candidate_map,cfg(cost),simulator)
        ids=[t.get("candidate_id") for t in trades]
        if not set(ids).issubset(set(candidate_ids)):
            raise ValueError(f"simulator returned an unknown candidate ID for {cost_name}")
        for trade in trades:
            if Timestamp(trade["entry_time"])!=Timestamp(candidate_by_id[trade["candidate_id"]]["entry_time"]):
                raise ValueError(f"next-open entry timestamp mismatch for {trade['candidate_id']}")
        if len(ids)!=len(set(ids)):
            raise ValueError(f"duplicate trade candidate IDs for {cost_name}")
        nonfill_ids=[x["candidate_id"] for x in nonfills]
        if len(nonfill_ids)!=len(set(nonfill_ids)) or set(ids).intersection(nonfill_ids):
            raise ValueError(f"candidate outcome identity collision for {cost_name}")
        if set(ids).union(nonfill_ids)!=set(candidate_ids):
            raise ValueError(f"candidate accounting incomplete for {cost_name}")
        trades_by_cost[cost_name]=trades
        nonfills_by_cost[cost_name]=nonfills
        all_results[cost_name]=sde04.summarize_trades(trades,"DEVELOPMENT_2023_2024",cost_name)
    id_sets={name:set(t.get("candidate_id") for t in trades) for name,trades in trades_by_cost.items()}
    if len({frozenset(x) for x in id_sets.values()})!=1:
        raise ValueError("cost scenarios changed trade/overlap lifecycle; investigate simulator non-determinism")
    nonfill_sets={name:frozenset((x["candidate_id"],x["status"]) for x in rows) for name,rows in nonfills_by_cost.items()}
    if len(set(nonfill_sets.values()))!=1:
        raise ValueError("cost scenarios changed non-fill classifications")
    primary=trades_by_cost["32BPS"]
    primary_map={t["candidate_id"]:t for t in primary}
    primary_nonfills={x["candidate_id"]:x for x in nonfills_by_cost["32BPS"]}
    for rec in decisions:
        cid=rec.get("candidate_id")
        if not cid: continue
        if cid in primary_map:
            trade=primary_map[cid]
            rec["status"]="RESOLVED"
            rec["outcome_reason"]=trade["reason"]
            rec["exit_time"]=str(trade["t"])
            rec["net_R_32bps"]=float(trade["R"])
        elif cid in primary_nonfills:
            rec["status"]=primary_nonfills[cid]["status"]
            rec["reason"]=primary_nonfills[cid]["reason"]
        else:
            rec["status"]="SIMULATOR_NOT_FILLED"
            rec["reason"]="UNEXPLAINED_SIMULATOR_NONFILL"
    unresolved=sum(1 for rows in nonfills_by_cost.values() for x in rows if x["status"]=="SIMULATOR_NOT_FILLED")
    if unresolved:
        raise ValueError(f"{unresolved} unexplained simulator non-fills across cost scenarios")
    overlap_count=sum(1 for x in nonfills_by_cost["32BPS"] if x["status"]=="OVERLAP_EXCLUDED")
    engine_warmup_count=sum(1 for x in nonfills_by_cost["32BPS"] if x["status"]=="ENGINE_WARMUP")
    event_meta=write_jsonl(args.output_dir/"decisions.jsonl",[
        {**x,"preregistration_sha256":EXPECTED_PREREG_SHA256,
         "normalized_data_manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256} for x in decisions])
    outcome_meta={}
    for cost_name,trades in trades_by_cost.items():
        trade_map={t["candidate_id"]:t for t in trades}
        nonfill_map={x["candidate_id"]:x for x in nonfills_by_cost[cost_name]}
        rows=[]
        for candidate in candidates:
            cid=candidate["candidate_id"]
            if cid in trade_map:
                t=trade_map[cid]
                rows.append({**candidate,"schema":"hes_sde05_outcome_v1","status":"RESOLVED",
                    "cost_scenario":cost_name,"exit_time":str(t["t"]),"exit_reason":t["reason"],
                    "pnl":float(t["pnl"]),"net_R":float(t["R"]),"funding_pnl":float(t["funding_pnl"]),
                    "bars_held":int(t["bars"]),"preregistration_sha256":EXPECTED_PREREG_SHA256,
                    "normalized_data_manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256})
            else:
                nf=nonfill_map[cid]
                rows.append({**candidate,"schema":"hes_sde05_outcome_v1","status":nf["status"],
                    "cost_scenario":cost_name,"reason":nf["reason"],
                    "preregistration_sha256":EXPECTED_PREREG_SHA256,
                    "normalized_data_manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256})
        outcome_meta[cost_name]=write_jsonl(args.output_dir/f"outcomes_{cost_name.lower()}.jsonl",rows)
    primary_stats=all_results["32BPS"]
    n=int(primary_stats.get("trades",0)); wins=int(primary_stats.get("win_count",0))
    status_counts={}
    reason_counts={}
    for rec in decisions:
        status=str(rec.get("status","UNKNOWN")); reason=str(rec.get("reason","NONE"))
        status_counts[status]=status_counts.get(status,0)+1
        reason_counts[reason]=reason_counts.get(reason,0)+1
    wr=primary_stats.get("win_rate")
    wilson=sde05.wilson_interval(wins,n)
    mean=primary_stats.get("mean_net_R")
    pf=primary_stats.get("profit_factor")
    if n<100:
        screen="INSUFFICIENT_EVIDENCE"
    elif wr is not None and wr>=0.80 and mean is not None and mean>0 and pf is not None and (pf=="INF" or pf>1):
        screen="PROMISING_FOR_PROSPECTIVE_VALIDATION"
    else:
        screen="REJECTED_FOR_FURTHER_VALIDATION"
    report={
        "schema":"hes_sde05_cusum_funding_context_dev_report_v1",
        "hypothesis_id":"SDE05_CUSUM_FUNDING_CONTEXT_V1",
        "preregistration_sha256":EXPECTED_PREREG_SHA256,
        "normalized_data_manifest_sha256":EXPECTED_DATA_MANIFEST_SHA256,
        "strategy_module_sha256":sha(ROOT/"research/sde05/cusum_funding_context_v1.py"),
        "runner_sha256":sha(Path(__file__).resolve()),
        "collector_sha256":sha(ROOT/"scripts/collect_sde05_development_data_v1.py"),
        "simulator_sha256":sha(ROOT/"research/sde04/shared_r3_futures_simulator_v2.py"),
        "provenance":provenance,
        "period_utc":["2023-01-01","2024-12-31"],
        "historical_2025_2026_scored":False,
        "signal_bars_4h":len(h4),"complete_signal_bars_15m":len(signal15),
        "decision_events":len(decisions),"candidate_events":len(candidates),
        "decision_status_counts":status_counts,"decision_reason_counts":reason_counts,
        "resolved_trades_32bps":n,"overlap_excluded_candidates":overlap_count,
        "engine_warmup_candidates":engine_warmup_count,
        "candidate_accounting_complete":unresolved==0,
        "unexplained_simulator_nonfills":unresolved,
        "cost_results":all_results,"wilson_95_win_rate":wilson,
        "development_screen":screen,"acceptance_status":"DISCOVERY_ONLY",
        "net_performance_eligible":False,
        "execution_cost_evidence_status":"UNVERIFIED",
        "decision_journal":event_meta,"outcome_journals":outcome_meta,
        "authority":{"research_only":True,"mother_decision_authority":False,"paper_activation":False,
                     "execution_enabled":False,"orders_placed":False,"risk_gate_bypass":False},
    }
    (args.output_dir/"report.json").write_text(json.dumps(sde04.json_safe(report),indent=2,sort_keys=True,allow_nan=False)+"\n")
    print(json.dumps({"development_screen":screen,"candidate_events":len(candidates),
        "resolved_32bps":n,"win_rate_32bps":wr,"mean_net_R_32bps":mean,"profit_factor_32bps":pf,
        "wilson_95":wilson,"overlap_excluded":len(candidates)-n,"unexplained_nonfills":unresolved,
        "output_dir":str(args.output_dir)},indent=2))

if __name__=="__main__":
    main()
