#!/usr/bin/env python3
"""DST-01 preregistered Donchian swing-trend research. Research only."""
import argparse, hashlib, json, math, random, statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

DATA=Path("/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1")
SPLITS={"DEV_2021_2023":(1609459200,1704067200),"EXPLORATORY_2024":(1704067200,1735689600),"FINAL_2025_ONCE":(1735689600,1767225600)}
COSTS={"20_BPS":20.0,"32_BPS":32.0,"40_BPS":40.0,"50_BPS":50.0}
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def load(path):
 rows=[]
 with Path(path).open() as f:
  for s in f:
   if s.strip():rows.append(json.loads(s))
 return rows
def tr(b,prev):
 return max(float(b["high"])-float(b["low"]),abs(float(b["high"])-float(prev["close"])),abs(float(b["low"])-float(prev["close"])))
def wilson(w,n,z=1.959963984540054):
 if not n:return None
 p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def month_ci(rows,seed=20261220,reps=10000):
 groups=defaultdict(list)
 for x in rows:
  m=datetime.fromtimestamp(x["entry_ts"],timezone.utc).strftime("%Y-%m")
  groups[m].append(x["net_r"])
 months=sorted(groups)
 if len(months)<2:return {"months":len(months),"ci_95":None}
 rng=random.Random(seed);vals=[]
 for _ in range(reps):
  sample=[rng.choice(months) for _ in months]
  vals.append(statistics.mean(v for m in sample for v in groups[m]))
 vals.sort()
 return {"months":len(months),"ci_95":[vals[int(.025*reps)],vals[min(reps-1,int(.975*reps))]]}
def summarize(rows,cost_bps,seed):
 if not rows:return {"n":0,"directions":{"LONG":0,"SHORT":0},"mean_gross_r":None,"mean_net_r":None,"net_pf":None,"month_block_bootstrap":{"months":0,"ci_95":None}}
 gross=[x["gross_r"] for x in rows];net=[x["gross_r"]-cost_bps/10000*x["entry"]/x["risk"] for x in rows]
 wins=[x for x in net if x>0];loss=[x for x in net if x<0]
 curve=peak=dd=0
 for x in net:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 scored=[]
 for x,n in zip(rows,net):y=dict(x);y["net_r"]=n;scored.append(y)
 return {"n":len(rows),"directions":{d:sum(x["direction"]==d for x in rows) for d in ("LONG","SHORT")},
 "gross_win_rate":sum(x>0 for x in gross)/len(gross),"net_win_rate":len(wins)/len(net),"wilson_95":wilson(len(wins),len(net)),
 "mean_gross_r":statistics.mean(gross),"mean_net_r":statistics.mean(net),
 "net_pf":sum(wins)/(-sum(loss)) if loss else None,"worst_net_r":min(net),
 "max_drawdown_r_diagnostic":dd,"month_block_bootstrap":month_ci(scored,seed)}
def run(output):
 manifest_path=DATA/"manifest.json";manifest=json.loads(manifest_path.read_text())
 f=DATA/"BTC_USDT_4h.jsonl"
 expected=next(x["sha256"] for x in manifest["files"] if x["timeframe"]=="4h")
 actual=sha(f)
 if actual!=expected:raise RuntimeError("4H_HASH_MISMATCH")
 bars=load(f)
 if len(bars)!=10956 or any(x.get("closed") is not True for x in bars):raise RuntimeError("CANDLE_COUNT_OR_CLOSED_FLAG_FAILURE")
 ts=[int(x["open_time"]) for x in bars]
 if any(b-a!=14400 for a,b in zip(ts,ts[1:])):raise RuntimeError("4H_GAP_OR_ORDER_FAILURE")
 # ATR20 simple average of TR on signal bar and prior 19 bars.
 trs=[None]
 for i in range(1,len(bars)):trs.append(tr(bars[i],bars[i-1]))
 funnel=Counter();results={};all_candidates={}
 for split,(lo,hi) in SPLITS.items():
  start=next(i for i,t in enumerate(ts) if t>=lo)
  end=next((i for i,t in enumerate(ts) if t>=hi),len(ts))
  trades=[];i=max(start,55)
  while i<end-1:
   # signals evaluated at closed bar i; prior 55 excludes signal bar
   prev=bars[i-55:i]
   upper=max(float(x["high"]) for x in prev);lower=min(float(x["low"]) for x in prev)
   close=float(bars[i]["close"])
   direction="LONG" if close>upper else ("SHORT" if close<lower else None)
   if not direction:
    funnel[split+"_NO_55_BREAKOUT"]+=1;i+=1;continue
   funnel[split+"_BREAKOUT_SIGNAL"]+=1
   ent_i=i+1
   if ent_i>=end or ts[ent_i]!=ts[i]+14400:
    funnel[split+"_MISSING_NEXT_OPEN"]+=1;i+=1;continue
   if i<20 or any(x is None for x in trs[i-19:i+1]):
    funnel[split+"_ATR_UNAVAILABLE"]+=1;i+=1;continue
   atr=statistics.mean(trs[i-19:i+1]);entry=float(bars[ent_i]["open"]);risk=2.0*atr
   if atr<=0 or risk<=0:
    funnel[split+"_INVALID_RISK"]+=1;i+=1;continue
   stop=entry-risk if direction=="LONG" else entry+risk
   j=ent_i;exit_price=None;exit_reason=None;exit_i=None
   while j<end:
    b=bars[j];op=float(b["open"]);hi_b=float(b["high"]);lo_b=float(b["low"])
    stop_hit=(lo_b<=stop) if direction=="LONG" else (hi_b>=stop)
    if stop_hit:
     if direction=="LONG":exit_price=op if op<stop else stop
     else:exit_price=op if op>stop else stop
     exit_reason="STOP";exit_i=j;break
    if j>=20:
     prior20=bars[j-20:j]
     exit_level=min(float(x["low"]) for x in prior20) if direction=="LONG" else max(float(x["high"]) for x in prior20)
     close_j=float(b["close"])
     channel_hit=(close_j<exit_level) if direction=="LONG" else (close_j>exit_level)
     if channel_hit:
      if j+1>=end or ts[j+1]!=ts[j]+14400:
       exit_reason="CENSORED_DONCHIAN_NEXT_OPEN_MISSING";break
      exit_i=j+1;exit_price=float(bars[exit_i]["open"]);exit_reason="DONCHIAN20_EXIT";break
    j+=1
   if exit_i is None or exit_price is None:
    funnel[split+"_CENSORED_OPEN_POSITION"]+=1;i=end;continue
   pnl=(exit_price-entry)*(1 if direction=="LONG" else -1)
   gross_r=pnl/risk
   trade={"entry_ts":ts[ent_i],"exit_ts":ts[exit_i],"direction":direction,"entry":entry,"exit":exit_price,"risk":risk,"atr20":atr,"stop":stop,"gross_r":gross_r,"exit_reason":exit_reason,"bars_held":exit_i-ent_i}
   trades.append(trade);funnel[split+"_RESOLVED_"+exit_reason]+=1
   i=exit_i+1
  all_candidates[split]=trades
  results[split]={name:summarize(trades,cost,20261220+int(cost)) for name,cost in COSTS.items()}
 report={"schema":"hes_dst01_donchian_swing_trend_results_v1","status":"RESEARCH_ONLY_NO_PROMOTION",
 "manifest_sha256":sha(manifest_path),"4h_candle_sha256":actual,"window":"2021-01-01..2025-12-31 UTC",
 "strategy":{"entry":"Donchian55 close breakout; next 4h open","initial_stop":"fixed 2x SMA(TR20)","exit":"Donchian20 opposite close; next open","collision":"STOP_FIRST","one_position_at_a_time":True,"pyramiding":False},
 "funnel":dict(funnel),"independent_resolved_by_split":{k:len(v) for k,v in all_candidates.items()},
 "results":results,"acceptance_gate":{},"limitations":["4h data is derived from the verified official 15m archive, not an independent exchange feed.","Gate.io Spot is a price proxy, not Tabdeal futures mark-price execution history.","32 bps and other cost scenarios are unverified stress assumptions; funding/borrow not modeled.","2024 is exploratory, not pristine OOS; 2025 is one-time for this hypothesis but source data was used by other research.","OHLC data cannot establish intrabar path; STOP_FIRST resolves stop/exit collisions conservatively.","R drawdown is diagnostic, not sized portfolio drawdown."],
 "safety":{"research_only":True,"production_strategy_modified":False,"mother_modified":False,"risk_gate_bypassed":False,"journal_modified":False,"execution_enabled":False,"orders_placed":False,"deployment":False}}
 for split in SPLITS:
  x=results[split]["32_BPS"];sample=x["n"]>=100 and x["directions"]["LONG"]>=30 and x["directions"]["SHORT"]>=30
  ci=x["month_block_bootstrap"]["ci_95"];stat=x["mean_net_r"] is not None and x["mean_net_r"]>0 and x["net_pf"] is not None and x["net_pf"]>1 and ci is not None and ci[0]>0
  report["acceptance_gate"][split]={"sample_gate_pass":sample,"net_expectancy_positive":bool(x["mean_net_r"] is not None and x["mean_net_r"]>0),"net_pf_above_1":bool(x["net_pf"] is not None and x["net_pf"]>1),"month_block_ci_lower_positive":bool(ci is not None and ci[0]>0),"statistical_screen_pass":bool(sample and stat)}
 p=Path(output)
 if p.exists():raise FileExistsError("REFUSE_OVERWRITE:"+str(p))
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
 print(json.dumps({"funnel":report["funnel"],"independent_resolved":report["independent_resolved_by_split"],"acceptance":report["acceptance_gate"],"results":{s:{c:{k:v for k,v in x.items() if k in ("n","directions","mean_gross_r","mean_net_r","net_pf","month_block_bootstrap","net_win_rate")} for c,x in costs.items()} for s,costs in results.items()},"output":str(p)},indent=2))
if __name__=="__main__":
 a=argparse.ArgumentParser();a.add_argument("--score",action="store_true",required=True);a.add_argument("--output",required=True);z=a.parse_args();run(z.output)
