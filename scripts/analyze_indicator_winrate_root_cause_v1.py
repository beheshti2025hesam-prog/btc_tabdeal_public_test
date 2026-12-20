#!/usr/bin/env python3
"""Deterministic root-cause diagnostics for frozen historical candidate/outcome ledgers."""
from __future__ import annotations
import argparse, collections, json, math
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median


def load_jsonl(path: Path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def wilson(successes: int, n: int, z: float = 1.959963984540054):
    if n == 0: return None
    p=successes/n; den=1+z*z/n
    center=(p+z*z/(2*n))/den
    half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0.0,center-half),min(1.0,center+half)]


def summarize(rows):
    if not rows: return {"resolved_positions":0}
    wins=[r for r in rows if float(r.get("net_r",0))>0]
    gross_wins=[r for r in rows if float(r.get("gross_r",0))>0]
    losses=[r for r in rows if float(r.get("net_r",0))<0]
    avg_win=mean(float(r["net_r"]) for r in wins) if wins else None
    avg_loss=mean(float(r["net_r"]) for r in losses) if losses else None
    breakeven=(abs(avg_loss)/(avg_win+abs(avg_loss))) if avg_win is not None and avg_loss is not None and avg_win+abs(avg_loss)>0 else None
    years=collections.defaultdict(list)
    for r in rows:
        years[datetime.fromtimestamp(int(r["entry_timestamp"]),timezone.utc).year].append(r)
    def slice_summary(items):
        n=len(items); return {"n":n,"gross_win_rate":sum(float(x.get("gross_r",0))>0 for x in items)/n if n else None,
            "net_win_rate":sum(float(x.get("net_r",0))>0 for x in items)/n if n else None,
            "mean_gross_r":mean(float(x["gross_r"]) for x in items) if n else None,
            "mean_net_r":mean(float(x["net_r"]) for x in items) if n else None}
    return {
        "resolved_positions":len(rows),
        "gross_win_count":len(gross_wins),"net_win_count":len(wins),"net_loss_count":len(losses),
        "gross_win_rate":len(gross_wins)/len(rows),"net_win_rate":len(wins)/len(rows),
        "net_win_rate_wilson_95":wilson(len(wins),len(rows)),
        "mean_gross_r":mean(float(r["gross_r"]) for r in rows),
        "mean_net_r":mean(float(r["net_r"]) for r in rows),
        "mean_cost_drag_r":mean(float(r["gross_r"])-float(r["net_r"]) for r in rows),
        "median_net_r":median(float(r["net_r"]) for r in rows),
        "mean_net_win_r":avg_win,"mean_net_loss_r":avg_loss,
        "empirical_net_break_even_win_rate":breakeven,
        "outcomes":dict(collections.Counter(r.get("outcome","UNKNOWN") for r in rows)),
        "directions":{k:slice_summary([r for r in rows if r.get("direction")==k]) for k in sorted({r.get("direction") for r in rows})},
        "regimes":{k:slice_summary([r for r in rows if r.get("market_regime")==k]) for k in sorted({r.get("market_regime") for r in rows})},
        "years":{str(k):slice_summary(v) for k,v in sorted(years.items())},
        "median_holding_bars":median(int(r.get("bars_held",0)) for r in rows),
        "median_stop_distance_pct":median(abs(float(r["entry_price"])-float(r["stop_loss"]))/float(r["entry_price"])*100 for r in rows),
        "median_target_to_stop_ratio":median(abs(float(r["take_profit"])-float(r["entry_price"]))/abs(float(r["entry_price"])-float(r["stop_loss"])) for r in rows),
    }


def build_report(candidates, outcomes, data_manifest_sha256):
    groups=sorted({r["independence_group_id"] for r in outcomes if r.get("status")=="RESOLVED"})
    metrics={}
    for group in groups:
        rr=[r for r in outcomes if r.get("status")=="RESOLVED" and r.get("independence_group_id")==group]
        cc=[r for r in candidates if r.get("independence_group_id")==group]
        metrics[group]={"candidate_count":len(cc),**summarize(rr)}
    ids={g:{int(r["candidate_time"]):r for r in candidates if r.get("independence_group_id")==g} for g in
         ("indicator_strategy:trend_confirmation","indicator_strategy:momentum_breakout")}
    trend,breakout=ids.values(); common=set(trend)&set(breakout)
    exact=sum((trend[t].get("direction"),trend[t].get("entry"),trend[t].get("stop_loss"),trend[t].get("take_profit")) ==
              (breakout[t].get("direction"),breakout[t].get("entry"),breakout[t].get("stop_loss"),breakout[t].get("take_profit")) for t in common)
    overlap={"trend_candidate_count":len(trend),"breakout_candidate_count":len(breakout),"shared_candidate_timestamps":len(common),
        "breakout_share_overlapping":len(common)/len(breakout) if breakout else None,
        "trend_share_overlapping":len(common)/len(trend) if trend else None,
        "timestamp_jaccard":len(common)/len(set(trend)|set(breakout)) if set(trend)|set(breakout) else None,
        "shared_timestamps_with_identical_direction_entry_stop_target":exact}
    return {"schema":"hes_indicator_winrate_root_cause_report_v1","status":"RESEARCH_DIAGNOSTIC_ONLY",
        "data_manifest_sha256":data_manifest_sha256,"metrics_by_variant":metrics,"candidate_overlap":overlap,
        "diagnostic_findings":[
            "A 3R target with a 1R stop requires approximately 25% gross target-equivalent wins before costs; transaction costs raise the empirical net break-even win rate.",
            "Trend Confirmation and Momentum Breakout may emit the same candidate at the same timestamp with identical geometry; treat them as correlated evidence, not independent diversification.",
            "Do not optimize win rate alone: require positive net expectancy, drawdown control, adequate sample size, and untouched chronological holdout.",
            "No parameters, strategy predicates, production authority, Risk Gate, or execution settings are changed by this diagnostic."],
        "safety":{"research_only":True,"strategy_modified":False,"production_files_modified":False,"risk_gate_bypassed":False,"execution_enabled":False,"orders_placed":False}}


def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--candidates",type=Path,required=True); ap.add_argument("--outcomes",type=Path,required=True); ap.add_argument("--manifest-sha256",required=True); ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args(); report=build_report(load_jsonl(a.candidates),load_jsonl(a.outcomes),a.manifest_sha256)
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"output":str(a.output),"groups":{k:{"n":v["resolved_positions"],"net_win_rate":v.get("net_win_rate"),"mean_net_r":v.get("mean_net_r"),"empirical_net_break_even_win_rate":v.get("empirical_net_break_even_win_rate")} for k,v in report["metrics_by_variant"].items()},"overlap":report["candidate_overlap"]},indent=2))

if __name__=="__main__": main()
