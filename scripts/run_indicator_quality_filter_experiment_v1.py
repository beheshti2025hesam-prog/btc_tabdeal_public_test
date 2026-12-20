#!/usr/bin/env python3
"""Pre-registered Indicator V1 quality-filter experiment; 2025 remains untouched."""
from __future__ import annotations
import argparse, bisect, collections, hashlib, importlib.util, json, statistics, sys
from datetime import datetime, timezone
from pathlib import Path

FILTERS={
 "BASELINE":lambda f:True,
 "ADX_GE_25":lambda f:(f.get("adx_14") or 0)>=25,
 "ADX_GE_30":lambda f:(f.get("adx_14") or 0)>=30,
 "ER_GE_030":lambda f:(f.get("efficiency_ratio_20") or 0)>=0.30,
 "RVOL_GE_12":lambda f:(f.get("relative_volume_20") or 0)>=1.20,
 "TREND_QUALITY":lambda f:(f.get("adx_14") or 0)>=25 and (f.get("efficiency_ratio_20") or 0)>=0.30 and (f.get("choppiness_14") or 100)<=55 and (f.get("relative_volume_20") or 0)>=1.0,
}

def load_module(name,path):
 spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod

def digest(path):
 h=hashlib.sha256();
 with path.open('rb') as s:
  for chunk in iter(lambda:s.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()

def read_jsonl(path):
 with path.open(encoding='utf-8') as s:return [json.loads(x) for x in s if x.strip()]

def summarize(rows):
 if not rows:return {"n":0}
 vals=[float(r['net_r']) for r in rows];gross=[float(r['gross_r']) for r in rows]
 wins=[x for x in vals if x>0];loss=[x for x in vals if x<0]
 positive=sum(x for x in vals if x>0);negative=abs(sum(x for x in vals if x<0))
 cumulative=peak=dd=0.0
 for x in vals:cumulative+=x;peak=max(peak,cumulative);dd=max(dd,peak-cumulative)
 return {"n":len(rows),"net_win_rate":len(wins)/len(rows),"gross_win_rate":sum(x>0 for x in gross)/len(rows),
  "mean_net_r":statistics.mean(vals),"mean_gross_r":statistics.mean(gross),"profit_factor_net":positive/negative if negative else None,
  "max_drawdown_r":dd,"wins":len(wins),"losses":len(loss),"median_net_r":statistics.median(vals)}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--repo-root',type=Path,required=True);ap.add_argument('--dataset-dir',type=Path,required=True);ap.add_argument('--release-dir',type=Path,required=True);ap.add_argument('--cost-model',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
 root=a.repo_root.resolve();runner=load_module('hes_hist_runner',root/'scripts/run_historical_candidate_evaluation_v1.py');evaluator=load_module('hes_hist_eval',root/'research/historical_candidate_eval_v1.py')
 engine,range_engine,family=runner.load_active_release(a.release_dir.resolve())
 manifest_path=a.dataset_dir/'manifest.json';manifest=json.loads(manifest_path.read_text());manifest_sha=digest(manifest_path)
 frames={}
 for item in manifest['files']:
  path=a.dataset_dir/item['path']
  if digest(path)!=item['sha256']:raise ValueError('DATA_HASH_MISMATCH:'+item['timeframe'])
  rows=runner.read_jsonl(path);runner.validate_rows(rows,item['timeframe']);frames[item['timeframe']]=rows
 r15,r1,r4=frames['15m'],frames['1h'],frames['4h']
 close1=[int(x['close_time']) for x in r1];close4=[int(x['close_time']) for x in r4]
 split_2024=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp());split_2025=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
 bars={tf:runner.to_indicator_bars(rows,engine) for tf,rows in [('15m',r15),('1h',r1),('4h',r4)]}
 cache={};candidates=[];open_times=[int(x['open_time']) for x in r15];end_dev=bisect.bisect_left(open_times,split_2024);end_val=bisect.bisect_left(open_times,split_2025);cm=json.loads(a.cost_model.read_text());costs={'instrument_type':cm['instrument_type'],'fee_bps_per_side':float(cm['fee']['stress_fee_bps_per_side']),'slippage_bps_per_side':float(cm['slippage']['stress_bps_per_side']),'conversion_bps_per_side':float(cm['currency_conversion']['bps_per_side']),'funding_coverage_complete':True,'funding_events':[],'execution_venue':cm['execution_venue'],'market':cm['market'],'fee_rate_status':cm['fee']['status'],'slippage_status':cm['slippage']['status'],'funding_model':cm['funding']['model'],'cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
 for i in range(220,len(r15)-1):
  signal_time=int(r15[i]['close_time'])
  if signal_time>=split_2025:break
  j1=bisect.bisect_right(close1,signal_time)-1;j4=bisect.bisect_right(close4,signal_time)-1
  if j1<219 or j4<219:continue
  def snap(tf,idx):
   cached=cache.get(tf)
   if cached is not None and cached[0]==idx:return cached[1]
   snapshot=engine.build_snapshot(bars[tf][max(0,idx-239):idx+1],venue='gateio',market='spot',symbol='BTC_USDT',timeframe=tf,volume_semantics_qualified=True)
   cache[tf]=(idx,snapshot)
   return snapshot
  s15,s1,s4=snap('15m',i),snap('1h',j1),snap('4h',j4)
  found=family.evaluate_indicator_family(s15,s1,s4,close=float(r15[i]['close']))
  for c in found:
   entry=float(r15[i+1]['open']);geo=family.geometry(c,entry)
   if not geo:continue
   features={k:(getattr(v,'value',None)) for k,v in s15.indicators.items()}
   features.update({'htf_1h_adx_14':getattr(s1.indicators.get('adx_14'),'value',None),'htf_4h_adx_14':getattr(s4.indicators.get('adx_14'),'value',None),
    'htf_1h_regime':s1.regime.label,'htf_4h_regime':s4.regime.label,'setup_regime':s15.regime.label})
   group='indicator_strategy:'+c.variant_id
   cid=f"quality-{c.variant_id}-BTC_USDT-15m-{signal_time}"
   candidate={'schema':'hes_indicator_quality_candidate_v1','candidate_event_id':cid,'strategy_family_id':'indicator_strategy','independence_group_id':group,
    'strategy_variant_id':c.variant_id,'strategy_family_version':c.family_version,'candidate_time':signal_time,'entry_timestamp':int(r15[i+1]['open_time']),
    'direction':c.direction,'entry':entry,'stop_loss':geo['stop_loss'],'take_profit':geo['take_profit'],'quantity':1.0,'symbol':'BTC_USDT','timeframe':'15m',
    'market_regime':c.regime,'reason_codes':list(c.reason_codes),'feature_snapshot':features,'research_only':True,'candidate_generation_authorized':False,
    'decision_authority':False,'risk_gate_bypass':False,'execution_enabled':False,'orders_placed':False}
   end_idx=end_dev if candidate['entry_timestamp']<split_2024 else end_val
   start_idx=i+1; horizon=r15[start_idx:min(start_idx+96,end_idx)]
   outcome=evaluator.evaluate_candidate(candidate,horizon,costs=costs,max_bars=96)
   candidates.append({'candidate':candidate,'outcome':outcome,'split':'DEV_2021_2023' if candidate['entry_timestamp']<split_2024 else 'VALIDATION_2024'})
  if i and i%20000==0:print('processed_15m',i,'candidates',len(candidates),flush=True)

 results={}
 for split in ('DEV_2021_2023','VALIDATION_2024'):
  results[split]={}
  for name,predicate in FILTERS.items():
   results[split][name]={}
   for variant in family.VARIANTS:
    selected=[x for x in candidates if x['split']==split and x['candidate']['strategy_variant_id']==variant and predicate(x['candidate']['feature_snapshot'])]
    selected.sort(key=lambda x:(x['candidate']['entry_timestamp'],x['candidate']['candidate_event_id']))
    accepted=[];last_exit=-1
    for x in selected:
     o=x['outcome'];
     if o.get('status')!='RESOLVED':continue
     if int(x['candidate']['entry_timestamp'])<=last_exit:continue
     accepted.append(o);last_exit=int(o['exit_timestamp'])
    results[split][name][variant]={**summarize(accepted),'candidates_after_filter':len(selected),'resolved_independent':len(accepted)}
 report={'schema':'hes_indicator_quality_filter_experiment_v1','status':'RESEARCH_ONLY_2025_HOLDOUT_UNTOUCHED','dataset_manifest_sha256':manifest_sha,
  'dataset_rows':{k:len(v) for k,v in frames.items()},'development_validation_splits':{'DEV_2021_2023':["2021-01-01","2023-12-31"], 'VALIDATION_2024':["2024-01-01","2024-12-31"]},
  'holdout_policy':'2025 candles were not used for candidate generation or outcome evaluation in this experiment.',
  'candidate_count_by_variant':dict(collections.Counter(x['candidate']['strategy_variant_id'] for x in candidates)),
  'filters':list(FILTERS),'results':results,'cost_model_status':'UNVERIFIED_STRESS_32BPS','safety':{'research_only':True,'strategy_modified':False,'production_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':report['status'],'candidate_count':len(candidates),'results':results},indent=2),flush=True)
if __name__=='__main__':main()
