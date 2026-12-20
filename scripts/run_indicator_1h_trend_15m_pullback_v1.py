#!/usr/bin/env python3
"""Evaluate one preregistered 1h-trend/15m-pullback strategy; never reads 2025."""
import argparse,hashlib,importlib.util,json,math,statistics,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DATA=Path('/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1')
LEDGER=Path('/opt/hes-trade-agent/data/research/historical_candidate_evaluation_2021_2025_validation_v1/results')
E25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp());S24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp())
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def load(path,key):
 out=[]
 with path.open(encoding='utf-8') as f:
  for line in f:
   if not line.strip():continue
   x=json.loads(line)
   if int(x[key])>=E25:break
   out.append(x)
 return out
def ema(x,n):
 out=[None]*len(x);v=None;a=2/(n+1)
 for i,z in enumerate(x):
  if i==n-1:v=sum(x[:n])/n;out[i]=v
  elif i>=n:v=a*z+(1-a)*v;out[i]=v
 return out
def atr_wilder(bars,n=14):
 tr=[]
 for i,b in enumerate(bars):
  h=float(b['high']);l=float(b['low']);pc=float(bars[i-1]['close']) if i else float(b['close'])
  tr.append(h-l if i==0 else max(h-l,abs(h-pc),abs(l-pc)))
 out=[None]*len(tr);v=None
 for i,x in enumerate(tr):
  if i==n-1:v=sum(tr[:n])/n;out[i]=v
  elif i>=n:v=((n-1)*v+x)/n;out[i]=v
 return out
def wilson(w,n):
 if not n:return None
 z=1.959963984540054;p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def summarize(rows):
 if not rows:return {'n':0}
 xs=[float(x['net_r']) for x in rows];gs=[float(x['gross_r']) for x in rows];wins=[x for x in xs if x>0];loss=[x for x in xs if x<0];curve=peak=dd=0
 for x in xs:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 directions={d:sum(x['direction']==d for x in rows) for d in ('LONG','SHORT')}
 def directional(items):
  if not items:return {'n':0}
  ns=[float(x['net_r']) for x in items];gs=[float(x['gross_r']) for x in items];ww=[x for x in ns if x>0];ll=[x for x in ns if x<0]
  return {'n':len(items),'net_win_rate':len(ww)/len(items),'mean_gross_r':statistics.mean(gs),'mean_net_r':statistics.mean(ns),'net_profit_factor':sum(ww)/(-sum(ll)) if ll else None}
 by_direction={d:directional([x for x in rows if x['direction']==d]) for d in ('LONG','SHORT')}
 cost_drag=statistics.mean(float(x['gross_r'])-float(x['net_r']) for x in rows)
 fee_only_net=[float(x['gross_r'])-(float(x['gross_r'])-float(x['net_r']))*20/32 for x in rows]
 fee_wins=[x for x in fee_only_net if x>0];fee_losses=[x for x in fee_only_net if x<0]
 fee_only={'mean_net_r':statistics.mean(fee_only_net),'net_win_rate':len(fee_wins)/len(rows),'net_profit_factor':sum(fee_wins)/(-sum(fee_losses)) if fee_losses else None}
 stop_pcts=[float(x['stop_distance_pct']) for x in rows if x.get('stop_distance_pct') is not None]
 if not stop_pcts:
  stop_pcts=[abs(float(x.get('entry_price',x.get('entry')))-float(x['stop_loss']))/float(x.get('entry_price',x.get('entry')))*100 for x in rows if x.get('stop_loss') is not None and x.get('entry_price',x.get('entry'))]
 return {'n':len(rows),'directions':directions,'net_win_rate':len(wins)/len(rows),'wilson_95':wilson(len(wins),len(rows)),
  'mean_gross_r':statistics.mean(gs),'mean_net_r':statistics.mean(xs),'net_profit_factor':sum(wins)/(-sum(loss)) if loss else None,
  'mean_cost_drag_r':cost_drag,'fee_only_20bps_theoretical_lower_bound':fee_only,'by_direction':by_direction,
  'median_stop_distance_pct':statistics.median(stop_pcts) if stop_pcts else None,
  'max_drawdown_r':dd,'stop_rate':sum(x['outcome']=='STOP' for x in rows)/len(rows),'target_rate':sum(x['outcome']=='TARGET' for x in rows)/len(rows)}
def independent(rows):
 out=[];last=-1
 for x in sorted(rows,key=lambda x:(int(x['entry_timestamp']),x['candidate_event_id'])):
  if int(x['entry_timestamp'])<=last:continue
  out.append(x);last=int(x['exit_timestamp'])
 return out
def run(output):
 spec=importlib.util.spec_from_file_location('hes_eval',ROOT/'research/historical_candidate_eval_v1.py');ev=importlib.util.module_from_spec(spec);sys.modules['hes_eval']=ev;spec.loader.exec_module(ev)
 manifest_sha=sha(DATA/'manifest.json')
 b15=load(DATA/'BTC_USDT_15m.jsonl','open_time');b1=load(DATA/'BTC_USDT_1h.jsonl','open_time')
 for rows,step in ((b15,900),(b1,3600)):
  assert all(x.get('closed') is True for x in rows)
  assert all(int(rows[i]['open_time'])-int(rows[i-1]['open_time'])==step for i in range(1,len(rows)))
 c15=[float(x['close']) for x in b15];c1=[float(x['close']) for x in b1]
 e15=ema(c15,20);e1f=ema(c1,20);e1s=ema(c1,50);a15=atr_wilder(b15)
 t1=[int(x['close_time']) for x in b1];idx={int(x['open_time']):i for i,x in enumerate(b15)}
 cost={'instrument_type':'PERPETUAL','fee_bps_per_side':11.0,'slippage_bps_per_side':5.0,'conversion_bps_per_side':0.0,
  'funding_coverage_complete':True,'funding_events':[],'execution_venue':'TABDEAL','market':'BTC_USDT_PERPETUAL_FUTURES',
  'funding_model':'NO_HOURLY_RENEWAL_FEE','fee_rate_status':'UNVERIFIED_STRESS','slippage_status':'UNVERIFIED_STRESS',
  'cost_model_status':'UNVERIFIED_STRESS_32BPS','net_performance_eligible':False}
 counts={'signal_candidates':0,'skipped_no_htf':0,'skipped_no_pullback_reclaim':0,'skipped_incomplete_horizon':0,'resolved_before_overlap':0}
 scored=[]
 for i in range(60,len(b15)-1):
  ts=int(b15[i]['close_time'])
  if ts>=E25:break
  j=__import__('bisect').bisect_right(t1,ts)-1
  if j<50 or e1f[j] is None or e1s[j] is None or e15[i] is None or a15[i] is None:counts['skipped_no_htf']+=1;continue
  direction='LONG' if e1f[j]>e1s[j] else 'SHORT' if e1f[j]<e1s[j] else None
  if direction is None:counts['skipped_no_htf']+=1;continue
  bar=b15[i];lo=float(bar['low']);hi=float(bar['high']);cl=float(bar['close']);mid=e15[i];av=a15[i]
  tol=.25*av
  if direction=='LONG':
   ok=lo>=mid-tol and lo<=mid+tol and cl>mid and cl>float(b15[i-1]['high'])
  else:
   ok=hi>=mid-tol and hi<=mid+tol and cl<mid and cl<float(b15[i-1]['low'])
  if not ok:counts['skipped_no_pullback_reclaim']+=1;continue
  counts['signal_candidates']+=1
  entry_i=i+1;entry_ts=int(b15[entry_i]['open_time'])
  if entry_ts>=E25 or entry_i+96>len(b15) or int(b15[entry_i+95]['open_time'])>=E25:counts['skipped_incomplete_horizon']+=1;continue
  entry=float(b15[entry_i]['open']);risk=max(1.5*av,.011*entry)
  stop=entry-risk if direction=='LONG' else entry+risk;target=entry+3*risk if direction=='LONG' else entry-3*risk
  eid=f"1h15m-pullback-BTC_USDT-{entry_ts}-{direction}"
  c={'candidate_event_id':eid,'strategy_family_id':'indicator_1h_trend_15m_pullback_research','independence_group_id':'indicator_1h_trend_15m_pullback_v1',
   'strategy_variant_id':'indicator_1h_trend_15m_pullback_v1','strategy_family_version':'hes-indicator-1h-trend-15m-pullback-v1',
   'direction':direction,'entry':entry,'stop_loss':stop,'take_profit':target,'quantity':1.0,'entry_timestamp':entry_ts,
   'research_only':True,'candidate_generation_authorized':False,'decision_authority':False,'risk_gate_bypass':False,'execution_enabled':False,'orders_placed':False}
  o=ev.evaluate_candidate(c,b15[entry_i:entry_i+96],costs=cost,max_bars=96)
  if o.get('status')!='RESOLVED':counts['skipped_incomplete_horizon']+=1;continue
  o['candidate_event_id']=eid;o['direction']=direction;o['stop_distance_pct']=risk/entry*100
  scored.append(o);counts['resolved_before_overlap']+=1
 independent_rows=independent(scored)
 # Frozen Trend Confirmation baseline from the same existing outcome ledger.
 old=load(LEDGER/'outcomes_stress_32bps.jsonl','entry_timestamp')
 baseline=independent([x for x in old if x.get('status')=='RESOLVED' and x.get('independence_group_id')=='indicator_strategy:trend_confirmation'])
 results={}
 for split,lo,hi in [('DEV_2021_2023',0,S24),('EXPLORATORY_2024',S24,E25)]:
  new=[x for x in independent_rows if lo<=int(x['entry_timestamp'])<hi and int(x['exit_timestamp'])<hi]
  base=[x for x in baseline if lo<=int(x['entry_timestamp'])<hi and int(x['exit_timestamp'])<hi]
  results[split]={'new_rule':summarize(new),'frozen_trend_baseline':summarize(base)}
 report={'schema':'hes_indicator_1h_trend_15m_pullback_results_v1','status':'RESEARCH_ONLY_2025_UNTOUCHED','dataset_manifest_sha256':manifest_sha,
  'window':'2021-01-01 through 2024-12-31 UTC only','holdout_2025':'NOT READ, NOT FEATURED, NOT SCORED',
  'preregistration':'INDICATOR_1H_TREND_15M_PULLBACK_PREREG_V1_2026-12-20.json',
  'rule':'1h EMA20/50 direction; 15m EMA20 touch within +/-0.25 ATR14; close reclaims EMA20 and prior candle high/low; next-open entry.',
  'risk':'max(1.5 x Wilder ATR14, 1.10% of entry); 3R target; 96-bar horizon; STOP_FIRST; one position at a time.',
  'cost_model':{'execution_venue':'TABDEAL','instrument_type':'PERPETUAL','market':'BTC_USDT_PERPETUAL_FUTURES','fee_bps_per_side':11,'slippage_bps_per_side':5,'round_trip_bps':32,'funding_model':'NO_HOURLY_RENEWAL_FEE','status':'UNVERIFIED_STRESS'},
  'counts':counts,'results':results,'safety':{'research_only':True,'production_strategy_modified':False,'mother_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
 out=Path(output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps(report,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',default=str(ROOT/'reports/research/INDICATOR_1H_TREND_15M_PULLBACK_RESULTS_V1_2026-12-20.json'));a=p.parse_args();run(a.output)
