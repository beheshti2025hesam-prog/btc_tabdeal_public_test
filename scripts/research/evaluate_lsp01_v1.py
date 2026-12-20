#!/usr/bin/env python3
import json, math, hashlib, random, datetime
from pathlib import Path

ROOT=Path("/opt/hes-trade-agent")
DATA=ROOT/"data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1"
OUT=ROOT/"data/research/lsp01_simple_ema_pullback_v1"
CANDLE=DATA/"BTC_USDT_15m.jsonl"
MANIFEST=DATA/"manifest.json"
PREREG=OUT/"LSP_01_SIMPLE_EMA_PULLBACK_PREREG_V1_2026-12-20.md"
SCRIPT=OUT/"evaluate_lsp01_v1.py"
LEDGER=OUT/"results.events.jsonl"
RESULT=OUT/"results.json"
EXPECTED_ROWS=35040+35040+35040+35136
COST=0.0032
BOOT=5000
SEED=20261220
SPLITS=[
 ("DEV_2021_2023",1609459200,1704067200),
 ("EXPLORATORY_2024",1704067200,1735689600),
]
def sha_file(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for c in iter(lambda:f.read(1024*1024),b""): h.update(c)
 return h.hexdigest()
def sha_prefix(p,n):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for _ in range(n):
   line=f.readline()
   if not line: raise SystemExit("DATASET_SHORT")
   h.update(line)
 return h.hexdigest()
def load_bars():
 out=[]
 with CANDLE.open() as f:
  for _ in range(EXPECTED_ROWS):
   line=f.readline()
   if not line: raise SystemExit("DATASET_SHORT_BEFORE_2025")
   out.append(json.loads(line))
 if out[-1]["open_time"]>=1735689600: raise SystemExit("2025_BOUNDARY_BREACH")
 return out
def ema(values,period):
 alpha=2.0/(period+1.0); out=[None]*len(values)
 v=None
 for i,x in enumerate(values):
  v=x if v is None else alpha*x+(1-alpha)*v
  out[i]=v
 return out
def atr_wilder(bars,period=14):
 out=[None]*len(bars); prev=None; val=None
 for i,b in enumerate(bars):
  tr=b["high"]-b["low"]
  if prev is not None: tr=max(tr,abs(b["high"]-prev),abs(b["low"]-prev))
  if i==period-1: val=sum(max(bars[j]["high"]-bars[j]["low"],abs(bars[j]["high"]-bars[j-1]["close"]),abs(bars[j]["low"]-bars[j-1]["close"])) if j>0 else bars[j]["high"]-bars[j]["low"] for j in range(period))/period
  elif i>=period: val=((period-1)*val+tr)/period
  if i>=period-1: out[i]=val
  prev=b["close"]
 return out
def month(ts):
 return datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).strftime("%Y-%m")
def summarize(name,trades):
 n=len(trades); vals=[t["net_r"] for t in trades]
 wins=sum(v for v in vals if v>0); losses=-sum(v for v in vals if v<0)
 months=sorted({t["month"] for t in trades})
 by={m:[t["net_r"] for t in trades if t["month"]==m] for m in months}
 rng=random.Random(SEED+(2021 if "2021" in name else 2024))
 boots=[]
 if n:
  for _ in range(BOOT):
   sample=[]
   for _ in range(len(months)): sample.extend(by[rng.choice(months)])
   boots.append(sum(sample)/len(sample))
 boots.sort()
 ci=[boots[int(.025*(len(boots)-1))],boots[int(.975*(len(boots)-1))]] if boots else [None,None]
 dirs={d:sum(t["direction"]==d for t in trades) for d in ("LONG","SHORT")}
 mean=sum(vals)/n if n else None
 pf=wins/losses if losses else (float("inf") if wins else None)
 return {
  "n":n,"directions":dirs,
  "mean_gross_r":sum(t["gross_r"] for t in trades)/n if n else None,
  "mean_net_r":mean,"net_pf":pf,
  "net_win_rate":sum(v>0 for v in vals)/n if n else None,
  "mean_cost_r":sum(t["cost_r"] for t in trades)/n if n else None,
  "median_cost_r":sorted(t["cost_r"] for t in trades)[n//2] if n else None,
  "median_stop_bps":sorted(t["risk"]/t["entry"]*10000 for t in trades)[n//2] if n else None,
  "month_block_bootstrap":{"months":len(months),"replicates":BOOT,"ci_95":ci},
  "exit_reasons":{r:sum(t["exit_reason"]==r for t in trades) for r in sorted({t["exit_reason"] for t in trades})},
  "acceptance_gate_pass":bool(n>=100 and dirs["LONG"]>=30 and dirs["SHORT"]>=30 and mean is not None and mean>0 and pf is not None and pf>1 and ci[0] is not None and ci[0]>0)
 }
def run_split(name,lo,hi,bars,e20,e50,e200,atr,common,fh):
 idx=[i for i,b in enumerate(bars) if lo<=b["open_time"]<hi]
 start,end=idx[0],idx[-1]; trades=[]
 i=max(start,200)
 while i<=end:
  b=bars[i]
  event={**common,"event_id":hashlib.sha256(f"LSP01|{name}|{b['open_time']}".encode()).hexdigest(),
   "split":name,"bar_open_time":b["open_time"],"status":"NO_TRADE","reason":"NO_EMA_PULLBACK_RECLAIM"}
  if i+32>end:
   event["reason"]="INSUFFICIENT_REMAINING_BARS_IN_SPLIT"
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  if e20[i-1] is None or e20[i] is None or e50[i] is None or e200[i] is None or atr[i] is None or atr[i]<=0:
   event["reason"]="INDICATOR_UNAVAILABLE"
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  if bars[i+1]["open_time"]-b["open_time"]!=900:
   event["reason"]="NEXT_BAR_MISSING_OR_NONCONTIGUOUS"
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  long_sig=(bars[i-1]["close"]<=e20[i-1] and b["close"]>e20[i] and e50[i]>e200[i] and b["close"]>e200[i])
  short_sig=(bars[i-1]["close"]>=e20[i-1] and b["close"]<e20[i] and e50[i]<e200[i] and b["close"]<e200[i])
  if long_sig and short_sig:
   event["status"],event["reason"]="REJECTED","DUAL_DIRECTION_CONFLICT"
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  if not long_sig and not short_sig:
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  direction="LONG" if long_sig else "SHORT"
  entry_bar=bars[i+1]; entry=entry_bar["open"]; risk=2.5*atr[i]
  if not math.isfinite(risk) or risk<=0:
   event["status"],event["reason"]="REJECTED","INVALID_RISK"
   fh.write(json.dumps(event,separators=(",",":"))+"\n"); i+=1; continue
  stop=entry-risk if direction=="LONG" else entry+risk
  target=entry+2*risk if direction=="LONG" else entry-2*risk
  exit_i=None; exit_p=None; exit_reason=None
  for k in range(i+1,i+33):
   x=bars[k]
   if direction=="LONG":
    if x["open"]<=stop: exit_i,exit_p,exit_reason=k,x["open"],"STOP_GAP"
    elif x["low"]<=stop and x["high"]>=target: exit_i,exit_p,exit_reason=k,stop,"STOP_FIRST"
    elif x["low"]<=stop: exit_i,exit_p,exit_reason=k,stop,"STOP"
    elif x["high"]>=target: exit_i,exit_p,exit_reason=k,target,"TARGET"
   else:
    if x["open"]>=stop: exit_i,exit_p,exit_reason=k,x["open"],"STOP_GAP"
    elif x["high"]>=stop and x["low"]<=target: exit_i,exit_p,exit_reason=k,stop,"STOP_FIRST"
    elif x["high"]>=stop: exit_i,exit_p,exit_reason=k,stop,"STOP"
    elif x["low"]<=target: exit_i,exit_p,exit_reason=k,target,"TARGET"
   if exit_i is not None: break
  if exit_i is None: exit_i=i+32; exit_p=bars[exit_i]["close"]; exit_reason="TIME"
  gross=(exit_p-entry)/risk if direction=="LONG" else (entry-exit_p)/risk
  cost=COST*entry/risk; net=gross-cost
  t={"signal_time":b["open_time"],"entry_time":entry_bar["open_time"],"exit_time":bars[exit_i]["open_time"],
   "month":month(entry_bar["open_time"]),"direction":direction,"entry":entry,"exit":exit_p,"risk":risk,
   "exit_reason":exit_reason,"gross_r":gross,"cost_r":cost,"net_r":net}
  trades.append(t)
  event.update({"status":"SIGNAL","reason":"EMA20_RECLAIM_WITH_EMA50_200_TREND","direction":direction,
   "entry_time":t["entry_time"],"entry":entry,"stop":stop,"target":target,"initial_risk":risk,
   "exit_time":t["exit_time"],"exit":exit_p,"exit_reason":exit_reason,
   "gross_r":gross,"cost_r":cost,"net_r":net})
  fh.write(json.dumps(event,separators=(",",":"))+"\n")
  for j in range(i+1,exit_i+1):
   x=bars[j]
   active={**common,"event_id":hashlib.sha256(f"LSP01|{name}|{x['open_time']}".encode()).hexdigest(),
    "split":name,"bar_open_time":x["open_time"],"status":"NO_TRADE","reason":"POSITION_ALREADY_OPEN"}
   fh.write(json.dumps(active,separators=(",",":"))+"\n")
  i=exit_i+1
 return summarize(name,trades)
def main():
 bars=load_bars()
 for a,b in zip(bars,bars[1:]):
  if b["open_time"]-a["open_time"]!=900: raise SystemExit("NONCONTIGUOUS_15M_DATA")
 closes=[b["close"] for b in bars]
 e20,e50,e200=ema(closes,20),ema(closes,50),ema(closes,200)
 atr=atr_wilder(bars)
 prereg_sha=sha_file(PREREG); eval_sha=sha_file(SCRIPT)
 prefix_sha=sha_prefix(CANDLE,EXPECTED_ROWS)
 manifest_sha=sha_file(MANIFEST)
 common={"preregistration_sha256":prereg_sha,"evaluator_sha256":eval_sha,
  "dataset_manifest_sha256":manifest_sha,"candle_prefix_sha256_2021_2024":prefix_sha}
 results={}
 with LEDGER.open("w") as fh:
  for name,lo,hi in SPLITS: results[name]=run_split(name,lo,hi,bars,e20,e50,e200,atr,common,fh)
 passed=all(v["acceptance_gate_pass"] for v in results.values())
 ledger_sha=sha_file(LEDGER); ledger_rows=sum(1 for _ in LEDGER.open())
 out={"schema":"hes_lsp01_simple_ema_pullback_results_v1","status":"FROZEN_RESEARCH_ONLY",
  "decision":"2025_NOT_OPENED_REJECT_OR_HOLD" if not passed else "ELIGIBLE_FOR_SINGLE_2025_FINAL_CHECK",
  "bars_read":len(bars),"2025_records_read":False,"primary_cost_round_trip_bps":32,
  "cost_status":"UNVERIFIED_STRESS_ASSUMPTION","preregistration_sha256":prereg_sha,
  "evaluator_sha256":eval_sha,"dataset_manifest_sha256":manifest_sha,
  "candle_prefix_sha256_2021_2024":prefix_sha,"results":results,
  "event_ledger_path":str(LEDGER),"event_ledger_rows":ledger_rows,"event_ledger_sha256":ledger_sha,
  "safety":{"production_strategy_modified":False,"mother_modified":False,"confirmation_modified":False,
   "risk_gate_bypassed":False,"journal_modified":False,"paper_activated":False,"deployment":False,"orders_placed":False}}
 RESULT.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")
 print(json.dumps(out,indent=2,sort_keys=True))
if __name__=="__main__": main()
