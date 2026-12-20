#!/usr/bin/env python3
"""Reproduce the pre-registered Indicator entry-filter replication; 2025 is never read."""
import argparse, hashlib, json, math, statistics
from datetime import datetime, timezone
from pathlib import Path
S24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp())
E25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""): h.update(b)
 return h.hexdigest()
def load_before(path,key):
 out=[]
 with path.open(encoding="utf-8") as f:
  for line in f:
   if not line.strip(): continue
   row=json.loads(line)
   if int(row[key])>=E25: break
   out.append(row)
 return out
def ema(values,n):
 out=[None]*len(values);v=None;a=2/(n+1)
 for i,x in enumerate(values):
  if i==n-1: v=sum(values[:n])/n;out[i]=v
  elif i>=n: v=a*x+(1-a)*v;out[i]=v
 return out
def wilson(w,n):
 if not n:return None
 z=1.959963984540054;p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def summarize(rows):
 if not rows:return {"n":0}
 net=[x["net_r"] for x in rows];gross=[x["gross_r"] for x in rows]
 wins=[x for x in net if x>0];loss=[x for x in net if x<0];curve=peak=dd=0
 for x in net:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 return {"n":len(rows),"net_win_rate":len(wins)/len(rows),"wilson_95":wilson(len(wins),len(rows)),
  "mean_gross_r":statistics.mean(gross),"mean_net_r":statistics.mean(net),
  "net_profit_factor":sum(wins)/(-sum(loss)) if loss else None,"max_drawdown_r":dd}
def run(data_dir,ledger_dir,output):
 data_dir=Path(data_dir);ledger_dir=Path(ledger_dir)
 manifest_sha=sha(data_dir/"manifest.json")
 bars=load_before(data_dir/"BTC_USDT_15m.jsonl","open_time")
 close=[float(x["close"]) for x in bars];fast=ema(close,20)
 tr=[]
 for i,b in enumerate(bars):
  h=float(b["high"]);l=float(b["low"]);pc=float(bars[i-1]["close"]) if i else close[0]
  tr.append(h-l if i==0 else max(h-l,abs(h-pc),abs(l-pc)))
 atr=[None]*len(tr);v=None
 for i,x in enumerate(tr):
  if i==13:v=sum(tr[:14])/14;atr[i]=v
  elif i>13:v=(13*v+x)/14;atr[i]=v
 feature={}
 for i,b in enumerate(bars):
  ts=int(b["open_time"])+900
  if ts>=E25:break
  if i<60 or fast[i] is None or fast[i-4] is None or atr[i] is None or not atr[i]:continue
  vol=statistics.median(float(bars[k]["volume"]) for k in range(i-20,i))
  feature[ts]={"slope":(fast[i]-fast[i-4])/atr[i],"volume_ratio":float(b["volume"])/vol if vol else None}
 candidates=load_before(ledger_dir/"candidates.jsonl","candidate_time")
 ids={x["candidate_event_id"] for x in candidates}
 outcomes=load_before(ledger_dir/"outcomes_stress_32bps.jsonl","entry_timestamp")
 results={}
 specs=[("trend_confirmation","indicator_strategy:trend_confirmation","slope",.5),
        ("momentum_breakout","indicator_strategy:momentum_breakout","volume_ratio",2.0)]
 for name,group,key,threshold in specs:
  source=sorted((x for x in outcomes if x.get("status")=="RESOLVED" and x.get("independence_group_id")==group and x.get("candidate_event_id") in ids),
                key=lambda x:(int(x["entry_timestamp"]),x["candidate_event_id"]))
  independent=[];last=-1
  for x in source:
   ts=int(x["entry_timestamp"])
   if ts<=last:continue
   f=feature.get(ts)
   if f is None:continue
   value=f[key]*(1 if x["direction"]=="LONG" else -1) if key=="slope" else f[key]
   independent.append({"entry_timestamp":ts,"exit_timestamp":int(x["exit_timestamp"]),
     "net_r":float(x["net_r"]),"gross_r":float(x["gross_r"]),"filter_value":value})
   last=int(x["exit_timestamp"])
  results[name]={"pre_registered_rule":"directional_ema20_slope4_atr >= 0.50" if key=="slope" else "relative_volume_20 >= 2.00",
   "threshold_source":"2021-2023 development bucket analysis only","splits":{}}
  for label,lo,hi in [("DEV_2021_2023",0,S24),("VALIDATION_2024",S24,E25)]:
   base=[x for x in independent if lo<=x["entry_timestamp"]<hi]
   filt=[x for x in base if x["filter_value"] is not None and x["filter_value"]>=threshold]
   results[name]["splits"][label]={"baseline":summarize(base),"filtered":summarize(filt),
    "retained_fraction":len(filt)/len(base) if base else None}
 report={"schema":"hes_indicator_entry_filter_replication_v1","status":"RESEARCH_ONLY_2025_UNTOUCHED",
  "dataset_manifest_sha256":manifest_sha,"data_window_scored":"2021-01-01 through 2024-12-31 UTC",
  "holdout_2025":"NOT READ, NOT FEATURED, NOT SCORED",
  "selection_policy":"One threshold per family selected from development bucket analysis; 2024 is exploratory replication only and not pristine validation.",
  "costs":"Frozen 32 bps stress outcome ledger; fee tier and slippage remain unverified.",
  "position_policy":"Non-overlapping resolved positions per family, chronological entry order; Wilder ATR(14).",
  "results":results,"safety":{"research_only":True,"strategy_modified":False,"mother_modified":False,
  "risk_gate_bypassed":False,"execution_enabled":False,"orders_placed":False}}
 output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
 output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
 return report
if __name__=="__main__":
 p=argparse.ArgumentParser()
 p.add_argument("--data-dir",required=True);p.add_argument("--ledger-dir",required=True);p.add_argument("--output",required=True)
 print(json.dumps(run(p.parse_args().data_dir,p.parse_args().ledger_dir,p.parse_args().output),indent=2))
