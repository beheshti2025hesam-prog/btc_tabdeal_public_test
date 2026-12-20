#!/usr/bin/env python3
"""Reproduce the two fixed entry-timing experiments. Never reads 2025 rows."""
import hashlib,importlib.util,json,math,statistics,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DATA=Path('/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1')
LEDGER=Path('/opt/hes-trade-agent/data/research/historical_candidate_evaluation_2021_2025_validation_v1/results')
EVAL=ROOT/'research/historical_candidate_eval_v1.py'
S24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp());E25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
def load(path,key):
 rows=[]
 with path.open(encoding='utf-8') as f:
  for line in f:
   if not line.strip():continue
   x=json.loads(line)
   if int(x[key])>=E25:break
   rows.append(x)
 return rows
def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def ema(xs,n=20):
 out=[None]*len(xs);v=None;a=2/(n+1)
 for i,x in enumerate(xs):
  if i==n-1:v=sum(xs[:n])/n;out[i]=v
  elif i>=n:v=a*x+(1-a)*v;out[i]=v
 return out
def stats(rows):
 if not rows:return {'n':0}
 xs=[float(x['net_r']) for x in rows];gs=[float(x['gross_r']) for x in rows];w=[x for x in xs if x>0];l=[x for x in xs if x<0];curve=peak=dd=0
 for x in xs:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 z=1.959963984540054;n=len(xs);p=len(w)/n;den=1+z*z/n;center=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
 return {'n':n,'net_win_rate':p,'wilson_95':[max(0,center-half),min(1,center+half)],'mean_gross_r':statistics.mean(gs),'mean_net_r':statistics.mean(xs),'net_profit_factor':sum(w)/(-sum(l)) if l else None,'max_drawdown_r':dd,'stop_rate':sum(x['outcome']=='STOP' for x in rows)/n,'target_rate':sum(x['outcome']=='TARGET' for x in rows)/n}
def independent(rows):
 out=[];last=-1
 for x in sorted(rows,key=lambda x:(int(x['entry_timestamp']),x['candidate_event_id'])):
  if int(x['entry_timestamp'])<=last:continue
  out.append(x);last=int(x['exit_timestamp'])
 return out
def main():
 spec=importlib.util.spec_from_file_location('hes_entry_eval',EVAL);ev=importlib.util.module_from_spec(spec);sys.modules['hes_entry_eval']=ev;spec.loader.exec_module(ev)
 manifest_sha=sha(DATA/'manifest.json');bars=load(DATA/'BTC_USDT_15m.jsonl','open_time');idx={int(x['open_time']):i for i,x in enumerate(bars)}
 e20=ema([float(x['close']) for x in bars])
 allc=load(LEDGER/'candidates.jsonl','candidate_time');outs=load(LEDGER/'outcomes_stress_32bps.jsonl','entry_timestamp')
 costs={'instrument_type':'PERPETUAL','fee_bps_per_side':11.0,'slippage_bps_per_side':5.0,'conversion_bps_per_side':0.0,'funding_coverage_complete':True,'funding_events':[],'execution_venue':'TABDEAL','market':'BTC_USDT_PERPETUAL_FUTURES','funding_model':'NO_HOURLY_RENEWAL_FEE','fee_rate_status':'UNVERIFIED_STRESS','slippage_status':'UNVERIFIED_STRESS','cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
 definitions=[
  ('breakout_retest','momentum_breakout','Donchian20 prior high/low retest and reclaim', 'momentum_breakout_retest_v1'),
  ('trend_ema20_pullback','trend_confirmation','EMA20 pullback and directional reclaim','trend_confirmation_ema20_pullback_v1')]
 for model,variant,description,group in definitions:
  source=[x for x in allc if x.get('strategy_variant_id')==variant]
  counts={'source_candidates':len(source),'missing_signal_candle':0,'invalidated_by_stop':0,'invalidated_by_target':0,'invalidated_both_stop_first':0,'no_retest_or_pullback':0,'qualifying_retest_or_pullback':0,'censored':0,'resolved':0}
  scored=[]
  for c in sorted(source,key=lambda x:int(x['candidate_time'])):
   ts=int(c['candidate_time'])
   if ts>=E25:continue
   j=idx.get(ts)
   if j is None or j<21 or j+9>=len(bars):counts['missing_signal_candle']+=1;continue
   direction=c['direction'];risk=abs(float(c['entry'])-float(c['stop_loss']))
   if risk<=0:continue
   tol=.25*(risk/1.5);found=None;invalid=False
   if model=='breakout_retest':
    sig=bars[j-1];prior=bars[j-21:j-1]
    level=max(float(x['high']) for x in prior) if direction=='LONG' else min(float(x['low']) for x in prior)
    if (direction=='LONG' and float(sig['close'])<=level) or (direction=='SHORT' and float(sig['close'])>=level):
     counts['missing_signal_candle']+=1;continue
   for k in range(j,min(j+9,len(bars))):
    b=bars[k];lo=float(b['low']);hi=float(b['high']);cl=float(b['close'])
    sl=(lo<=float(c['stop_loss'])) if direction=='LONG' else (hi>=float(c['stop_loss']))
    tp=(hi>=float(c['take_profit'])) if direction=='LONG' else (lo<=float(c['take_profit']))
    if sl or tp:
     if sl and tp:counts['invalidated_both_stop_first']+=1;counts['invalidated_by_stop']+=1
     elif sl:counts['invalidated_by_stop']+=1
     else:counts['invalidated_by_target']+=1
     invalid=True;break
    if model=='breakout_retest':
     ok=(lo<=level+tol and lo>=level-tol and cl>level) if direction=='LONG' else (hi>=level-tol and hi<=level+tol and cl<level)
    else:
     mid=e20[k]
     if mid is None:continue
     ok=(lo>=mid-tol and lo<=mid+tol and cl>mid) if direction=='LONG' else (hi>=mid-tol and hi<=mid+tol and cl<mid)
    if ok:found=k;break
   if invalid:continue
   if found is None:counts['no_retest_or_pullback']+=1;continue
   counts['qualifying_retest_or_pullback']+=1
   entry_i=found+1
   if entry_i+96>len(bars) or int(bars[entry_i+95]['open_time'])>=E25:counts['censored']+=1;continue
   entry=float(bars[entry_i]['open']);stop=entry-risk if direction=='LONG' else entry+risk;target=entry+3*risk if direction=='LONG' else entry-3*risk
   eid=f"{model}-{c['candidate_event_id']}-{int(bars[found]['open_time'])}"
   cand={'candidate_event_id':eid,'strategy_family_id':'indicator_entry_timing_research','independence_group_id':group,'strategy_variant_id':group,'strategy_family_version':'hes-entry-timing-research-v1','direction':direction,'entry':entry,'stop_loss':stop,'take_profit':target,'quantity':1.0,'entry_timestamp':int(bars[entry_i]['open_time']),'research_only':True,'candidate_generation_authorized':False,'decision_authority':False,'risk_gate_bypass':False,'execution_enabled':False,'orders_placed':False}
   o=ev.evaluate_candidate(cand,bars[entry_i:entry_i+96],costs=costs,max_bars=96)
   if o.get('status')!='RESOLVED':counts['censored']+=1;continue
   o['candidate_event_id']=eid;scored.append(o);counts['resolved']+=1
  indep=independent(scored);base_group='indicator_strategy:'+variant
  baseline=independent([x for x in outs if x.get('status')=='RESOLVED' and x.get('independence_group_id')==base_group])
  results={}
  for split,lo,hi in [('DEV_2021_2023',0,S24),('VALIDATION_2024',S24,E25)]:
   b=[x for x in baseline if lo<=int(x['entry_timestamp'])<hi and int(x['exit_timestamp'])<hi]
   r=[x for x in indep if lo<=int(x['entry_timestamp'])<hi and int(x['exit_timestamp'])<hi]
   results[split]={'immediate_entry_baseline':stats(b),'delayed_entry_model':stats(r),'delayed_candidates_before_overlap':sum(lo<=int(x['entry_timestamp'])<hi for x in scored),'delayed_independent_count':len(r)}
  report={'schema':'hes_indicator_'+model+'_experiment_v1','status':'RESEARCH_ONLY_2025_UNTOUCHED','dataset_manifest_sha256':manifest_sha,'window':'2021-01-01 through 2024-12-31 UTC only','holdout_2025':'NOT READ, NOT FEATURED, NOT SCORED','hypothesis':description,'fixed_rule':{'wait_window':'up to 8 closed 15m candles after original signal','tolerance':'0.25 x original stop distance / 1.5','entry':'next 15m open after first qualifying retest/reclaim candle','risk':'same absolute stop distance as original frozen candidate','target':'3R','horizon':'96 bars','collision':'STOP_FIRST','costs':'32 bps round trip: 11 bps fee + 5 bps slippage each side; unverified stress'},'counts':counts,'results':results,'limitations':['New research variant, not the current Indicator V1 strategy.','2024 is exploratory replication only, not pristine validation.','Net performance is not eligible for promotion; fee tier and slippage remain unverified.','OHLC simulation only; no intrabar path or order-book execution.'],'safety':{'research_only':True,'strategy_modified':False,'mother_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
  out=ROOT/'reports/research'/('INDICATOR_BREAKOUT_RETEST_ENTRY_EXPERIMENT_V1_2026-12-20.json' if model=='breakout_retest' else 'INDICATOR_TREND_EMA_PULLBACK_ENTRY_EXPERIMENT_V1_2026-12-20.json')
  out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
  print(json.dumps({'model':model,'counts':counts,'results':results,'report':str(out)},indent=2))
if __name__=='__main__':main()
