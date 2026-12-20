#!/usr/bin/env python3
"""BMR-01 preregistered Bollinger re-entry mean-reversion research; research only."""
import argparse,hashlib,json,math,random,statistics
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
DATA=Path("/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1")
ROOT=Path(__file__).resolve().parents[1]
PREREG=ROOT/"reports/research/BMR_01_BOLLINGER_REENTRY_MEAN_REVERSION_PREREG_V1_2026-12-20.json"
SPLITS={"DEV_2021_2023":(1609459200,1704067200),"EXPLORATORY_2024":(1704067200,1735689600),"FINAL_2025_ONCE":(1735689600,1767225600)}
COSTS={"20_BPS":20.0,"32_BPS":32.0,"40_BPS":40.0,"50_BPS":50.0}
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def load(p):
 out=[]
 with Path(p).open() as f:
  for line in f:
   if line.strip():out.append(json.loads(line))
 return out
def bands(bars,i):
 closes=[float(x["close"]) for x in bars[i-19:i+1]]
 mid=statistics.mean(closes);sd=statistics.pstdev(closes)
 return mid,mid-2*sd,mid+2*sd
def wilson(w,n,z=1.959963984540054):
 if not n:return None
 p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def month_ci(rows,seed=20261220,reps=10000):
 groups=defaultdict(list)
 for x in rows:groups[datetime.fromtimestamp(x["entry_ts"],timezone.utc).strftime("%Y-%m")].append(x["net_r"])
 months=sorted(groups)
 if len(months)<2:return {"months":len(months),"ci_95":None}
 rng=random.Random(seed);vals=[]
 for _ in range(reps):
  sample=[rng.choice(months) for _ in months]
  vals.append(statistics.mean(v for m in sample for v in groups[m]))
 vals.sort();return {"months":len(months),"ci_95":[vals[int(.025*reps)],vals[min(reps-1,int(.975*reps))]]}
def summarize(rows,cost,seed):
 if not rows:return {"n":0,"directions":{"LONG":0,"SHORT":0},"mean_gross_r":None,"mean_net_r":None,"net_pf":None,"month_block_bootstrap":{"months":0,"ci_95":None}}
 gross=[x["gross_r"] for x in rows];net=[x["gross_r"]-cost/10000*x["entry"]/x["risk"] for x in rows]
 wins=[x for x in net if x>0];loss=[x for x in net if x<0];curve=peak=dd=0
 for x in net:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 scored=[]
 for x,n in zip(rows,net):y=dict(x);y["net_r"]=n;scored.append(y)
 return {"n":len(rows),"directions":{d:sum(x["direction"]==d for x in rows) for d in ("LONG","SHORT")},
 "gross_win_rate":sum(x>0 for x in gross)/len(gross),"net_win_rate":len(wins)/len(net),"wilson_95":wilson(len(wins),len(net)),
 "mean_gross_r":statistics.mean(gross),"mean_net_r":statistics.mean(net),
 "net_pf":sum(wins)/(-sum(loss)) if loss else None,"worst_net_r":min(net),
 "max_drawdown_r_diagnostic":dd,"month_block_bootstrap":month_ci(scored,seed)}
def run(output):
 if not PREREG.exists():raise RuntimeError("PREREGISTRATION_FILE_MISSING")
 prereg_sha=sha(PREREG);pr=json.loads(PREREG.read_text())
 if pr.get("status")!="PREREGISTERED_BEFORE_SCORING":raise RuntimeError("PREREGISTRATION_NOT_FROZEN")
 mp=DATA/"manifest.json";manifest=json.loads(mp.read_text());manifest_sha=sha(mp)
 candle=DATA/"BTC_USDT_4h.jsonl";candle_sha=sha(candle)
 expected=next(x["sha256"] for x in manifest["files"] if x["timeframe"]=="4h")
 if candle_sha!=expected:raise RuntimeError("CANDLE_HASH_MISMATCH")
 bars=load(candle);ts=[int(x["open_time"]) for x in bars]
 if len(bars)!=10956 or any(x.get("closed") is not True for x in bars):raise RuntimeError("CANDLE_COVERAGE_FAILURE")
 if any(b-a!=14400 for a,b in zip(ts,ts[1:])):raise RuntimeError("CANDLE_GAP_OR_ORDER_FAILURE")
 evaluator_sha=sha(Path(__file__));events=[];funnel=Counter();results={};trades_by_split={}
 def ev(split,idx,status,reason=None,**extra):
  payload={"event_id":hashlib.sha256(f"BMR01|{split}|{ts[idx]}|{status}|{reason}".encode()).hexdigest()[:24],
   "split":split,"timestamp":ts[idx],"status":status,"reason":reason,
   "rule_version":"BMR01-v1-preregistered-2026-12-20","preregistration_sha256":prereg_sha,
   "manifest_sha256":manifest_sha,"evaluator_sha256":evaluator_sha}
  payload.update(extra);events.append(payload)
 for split,(lo,hi) in SPLITS.items():
  start=next(i for i,t in enumerate(ts) if t>=lo);end=next((i for i,t in enumerate(ts) if t>=hi),len(ts))
  trades=[];i=max(start,20)
  while i<end-1:
   mid,lower,upper=bands(bars,i)
   pmid,plower,pupper=bands(bars,i-1)
   prev_close=float(bars[i-1]["close"]);close=float(bars[i]["close"])
   direction="LONG" if prev_close<plower and close>=lower else ("SHORT" if prev_close>pupper and close<=upper else None)
   if not direction:
    funnel[split+"_NO_TRADE"]+=1;ev(split,i,"NO_TRADE","NO_BAND_REENTRY");i+=1;continue
   funnel[split+"_SIGNAL"]+=1;ev(split,i,"SIGNAL","BOLLINGER_REENTRY",direction=direction,mid=mid,lower=lower,upper=upper)
   ent_i=i+1
   if ent_i>=end or ts[ent_i]!=ts[i]+14400:
    funnel[split+"_REJECTED"]+=1;ev(split,i,"REJECTED","MISSING_NEXT_OPEN");i+=1;continue
   interval=bars[i-1:i+1];entry=float(bars[ent_i]["open"])
   stop=min(float(x["low"]) for x in interval) if direction=="LONG" else max(float(x["high"]) for x in interval)
   target=mid
   valid=(stop<entry<target) if direction=="LONG" else (target<entry<stop)
   if not valid:
    funnel[split+"_REJECTED_INVALID_GEOMETRY"]+=1;ev(split,i,"REJECTED","INVALID_STOP_TARGET_GEOMETRY",direction=direction,entry=entry,stop=stop,target=target);i+=1;continue
   risk=abs(entry-stop);ev(split,ent_i,"ENTERED","NEXT_OPEN",direction=direction,entry=entry,stop=stop,target=target,risk=risk)
   exit_price=None;exit_i=None;reason=None
   for j in range(ent_i,min(ent_i+20,end)):
    b=bars[j];op=float(b["open"]);hi_b=float(b["high"]);lo_b=float(b["low"])
    stop_hit=lo_b<=stop if direction=="LONG" else hi_b>=stop
    target_hit=hi_b>=target if direction=="LONG" else lo_b<=target
    if stop_hit:
     exit_price=(op if op<stop else stop) if direction=="LONG" else (op if op>stop else stop)
     exit_i=j;reason="STOP_EXIT";break
    if target_hit:
     exit_price=target;exit_i=j;reason="TARGET_EXIT";break
    if j==ent_i+19:
     if j+1>=end or ts[j+1]!=ts[j]+14400:
      reason="CENSORED";break
     exit_i=j+1;exit_price=float(bars[exit_i]["open"]);reason="TIME_EXIT";break
   if exit_i is None or exit_price is None:
    funnel[split+"_CENSORED"]+=1;ev(split,min(end-1,ent_i+19),"CENSORED",reason or "SPLIT_END",direction=direction,entry=entry,stop=stop,target=target);i=end;break
   pnl=(exit_price-entry)*(1 if direction=="LONG" else -1);gross=pnl/risk
   trade={"entry_ts":ts[ent_i],"exit_ts":ts[exit_i],"direction":direction,"entry":entry,"exit":exit_price,"stop":stop,"target":target,"risk":risk,"gross_r":gross,"exit_reason":reason,"bars_held":exit_i-ent_i}
   trades.append(trade);funnel[split+"_"+reason]+=1;ev(split,exit_i,reason,"RESOLVED",direction=direction,entry=entry,exit=exit_price,gross_r=gross,source_signal_ts=ts[i])
   i=exit_i+1
  trades_by_split[split]=trades
  results[split]={name:summarize(trades,cost,20261220+int(cost)) for name,cost in COSTS.items()}
 out=Path(output);event_path=out.with_suffix(".events.jsonl")
 if out.exists() or event_path.exists():raise FileExistsError("REFUSE_OVERWRITE_EXISTING_RESULT_OR_EVENT_LEDGER")
 event_path.parent.mkdir(parents=True,exist_ok=True)
 with event_path.open("x") as f:
  for x in events:f.write(json.dumps(x,sort_keys=True)+"\n")
 report={"schema":"hes_bmr01_bollinger_reentry_results_v1","status":"RESEARCH_ONLY_NO_PROMOTION",
 "preregistration_sha256":prereg_sha,"evaluator_sha256":evaluator_sha,"manifest_sha256":manifest_sha,"4h_candle_sha256":candle_sha,
 "event_ledger_sha256":sha(event_path),"event_ledger_rows":len(events),"event_ledger_path":str(event_path),
 "window":"2021-01-01..2025-12-31 UTC","funnel":dict(funnel),
 "independent_resolved_by_split":{k:len(v) for k,v in trades_by_split.items()},"results":results,
 "acceptance_gate":{},"limitations":["4h bars are derived from verified official 15m candles, not an independent exchange feed.","Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history.","Cost scenarios are unverified stress assumptions; funding/borrow omitted.","2024 is exploratory, not pristine OOS; 2025 is one-time for this hypothesis but source data used by other research.","OHLC cannot establish intrabar path; STOP_FIRST resolves same-bar collision conservatively.","R drawdown is diagnostic, not sized portfolio drawdown."],
 "safety":{"research_only":True,"production_strategy_modified":False,"mother_modified":False,"risk_gate_bypassed":False,"journal_modified":False,"execution_enabled":False,"orders_placed":False,"deployment":False}}
 for split in SPLITS:
  x=results[split]["32_BPS"];sample=x["n"]>=100 and x["directions"]["LONG"]>=30 and x["directions"]["SHORT"]>=30
  ci=x["month_block_bootstrap"]["ci_95"];stat=x["mean_net_r"] is not None and x["mean_net_r"]>0 and x["net_pf"] is not None and x["net_pf"]>1 and ci is not None and ci[0]>0
  report["acceptance_gate"][split]={"sample_gate_pass":sample,"net_expectancy_positive":bool(x["mean_net_r"] is not None and x["mean_net_r"]>0),"net_pf_above_1":bool(x["net_pf"] is not None and x["net_pf"]>1),"month_block_ci_lower_positive":bool(ci is not None and ci[0]>0),"statistical_screen_pass":bool(sample and stat)}
 out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
 print(json.dumps({"funnel":dict(funnel),"independent_resolved":report["independent_resolved_by_split"],"acceptance":report["acceptance_gate"],"results":{s:{c:{k:v for k,v in x.items() if k in ("n","directions","mean_gross_r","mean_net_r","net_pf","month_block_bootstrap","net_win_rate")} for c,x in costs.items()} for s,costs in results.items()},"event_rows":len(events),"event_ledger_sha256":report["event_ledger_sha256"],"result_sha256":sha(out),"output":str(out)},indent=2))
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--score",action="store_true",required=True);p.add_argument("--output",required=True);a=p.parse_args();run(a.output)
