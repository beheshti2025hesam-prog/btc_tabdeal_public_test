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

def wilson(successes,n,z=1.959963984540054):
 if not n:return None
 p=successes/n;den=1+z*z/n;center=(p+z*z/(2*n))/den;half=z*((p*(1-p)/n+z*z/(4*n*n))**0.5)/den
 return [max(0.0,center-half),min(1.0,center+half)]

def summarize(rows):
 if not rows:return {"n":0,"net_win_rate_wilson_95":None}
 vals=[float(r['net_r']) for r in rows];gross=[float(r['gross_r']) for r in rows]
 wins=[x for x in vals if x>0];loss=[x for x in vals if x<0]
 positive=sum(x for x in vals if x>0);negative=abs(sum(x for x in vals if x<0))
 cumulative=peak=dd=0.0
 for x in vals:cumulative+=x;peak=max(peak,cumulative);dd=max(dd,peak-cumulative)
 return {"n":len(rows),"net_win_rate":len(wins)/len(rows),"net_win_rate_wilson_95":wilson(len(wins),len(rows)),"gross_win_rate":sum(x>0 for x in gross)/len(rows),
  "mean_net_r":statistics.mean(vals),"mean_gross_r":statistics.mean(gross),"profit_factor_net":positive/negative if negative else None,
  "max_drawdown_r":dd,"wins":len(wins),"losses":len(loss),"mean_net_win_r":statistics.mean(wins) if wins else None,"mean_net_loss_r":statistics.mean(loss) if loss else None,"median_net_r":statistics.median(vals)}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--repo-root',type=Path,required=True);ap.add_argument('--dataset-dir',type=Path,required=True);ap.add_argument('--release-dir',type=Path,required=True);ap.add_argument('--cost-model',type=Path,required=True);ap.add_argument('--candidate-ledger',type=Path,required=True);ap.add_argument('--outcome-ledger',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
 root=a.repo_root.resolve();runner=load_module('hes_hist_runner',root/'scripts/run_historical_candidate_evaluation_v1.py');evaluator=load_module('hes_hist_eval',root/'research/historical_candidate_eval_v1.py')
 engine,range_engine,family=runner.load_active_release(a.release_dir.resolve())
 manifest_path=a.dataset_dir/'manifest.json';manifest=json.loads(manifest_path.read_text());manifest_sha=digest(manifest_path)
 frames={}
 for item in manifest['files']:
  path=a.dataset_dir/item['path']
  if digest(path)!=item['sha256']:raise ValueError('DATA_HASH_MISMATCH:'+item['timeframe'])
  rows=runner.read_jsonl(path);runner.validate_rows(rows,item['timeframe']);frames[item['timeframe']]=rows
 r15,r1,r4=frames['15m'],frames['1h'],frames['4h']
 close15=[int(x['close_time']) for x in r15];close1=[int(x['close_time']) for x in r1];close4=[int(x['close_time']) for x in r4];open15=[int(x['open_time']) for x in r15]
 bars={tf:runner.to_indicator_bars(rows,engine) for tf,rows in [('15m',r15),('1h',r1),('4h',r4)]}
 candidates=read_jsonl(a.candidate_ledger);outcomes=read_jsonl(a.outcome_ledger)
 source_manifest_counts=dict(collections.Counter(x.get('candidate_source_data_manifest_sha256','MISSING') for x in candidates))
 if any(x.get('candidate_source_data_manifest_sha256') not in source_manifest_counts for x in candidates):raise ValueError('CANDIDATE_SOURCE_MANIFEST_MISSING')
 split24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp());split25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
 # Frozen candidates are reused; outcomes are independently re-evaluated for every candidate (including previously overlapped candidates).
 feature_by_time={}; eligible=[c for c in candidates if int(c['candidate_time'])<split25]
 for n,ts in enumerate(sorted({int(c['candidate_time']) for c in eligible}),1):
  i=bisect.bisect_left(close15,ts)
  j1=bisect.bisect_right(close1,ts)-1;j4=bisect.bisect_right(close4,ts)-1
  if i>=len(r15) or close15[i]!=ts or j1<219 or j4<219:continue
  s15=engine.build_snapshot(bars['15m'][max(0,i-239):i+1],venue='gateio',market='spot',symbol='BTC_USDT',timeframe='15m',volume_semantics_qualified=True)
  s1=engine.build_snapshot(bars['1h'][max(0,j1-239):j1+1],venue='gateio',market='spot',symbol='BTC_USDT',timeframe='1h',volume_semantics_qualified=True)
  s4=engine.build_snapshot(bars['4h'][max(0,j4-239):j4+1],venue='gateio',market='spot',symbol='BTC_USDT',timeframe='4h',volume_semantics_qualified=True)
  f={k:getattr(v,'value',None) for k,v in s15.indicators.items()}
  f.update({'htf_1h_adx_14':getattr(s1.indicators.get('adx_14'),'value',None),'htf_4h_adx_14':getattr(s4.indicators.get('adx_14'),'value',None),
   'htf_1h_regime':s1.regime.label,'htf_4h_regime':s4.regime.label,'setup_regime':s15.regime.label})
  feature_by_time[ts]=f
  if n%2000==0:print('feature_snapshots',n,'of',len({int(c['candidate_time']) for c in eligible}),flush=True)
 cm=json.loads(a.cost_model.read_text());costs={'instrument_type':cm['instrument_type'],'fee_bps_per_side':float(cm['fee']['stress_fee_bps_per_side']),'slippage_bps_per_side':float(cm['slippage']['stress_bps_per_side']),'conversion_bps_per_side':float(cm['currency_conversion']['bps_per_side']),'funding_coverage_complete':True,'funding_events':[],'execution_venue':cm['execution_venue'],'market':cm['market'],'fee_rate_status':cm['fee']['status'],'slippage_status':cm['slippage']['status'],'funding_model':cm['funding']['model'],'cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
 outcome_by_id={}
 for n,c in enumerate(eligible,1):
  ts=int(c['candidate_time']);idx=bisect.bisect_left(open15,ts)
  if idx>=len(r15) or open15[idx]!=ts:continue
  enriched={**c,'entry_timestamp':ts}
  if abs(float(r15[idx]['open'])-float(c['entry']))>max(1e-8,abs(float(c['entry']))*1e-8):raise ValueError('ENTRY_PRICE_MISMATCH:'+c['candidate_event_id'])
  horizon=r15[idx:min(idx+96,len(r15))]
  outcome_by_id[c['candidate_event_id']]=evaluator.evaluate_candidate(enriched,horizon,costs=costs,max_bars=96)
  if n%2000==0:print('outcomes_scored',n,'of',len(eligible),flush=True)
 results={}; counts=collections.Counter()
 for split,lo,hi in [('DEV_2021_2023',0,split24),('VALIDATION_2024',split24,split25)]:
  results[split]={}
  for name,predicate in FILTERS.items():
   results[split][name]={}
   for variant in family.VARIANTS:
    selected=[]
    for c in eligible:
     if c.get('strategy_variant_id')!=variant:continue
     ts=int(c['candidate_time']);et=int(c.get('entry_timestamp',ts))
     if not (lo<=et<hi):continue
     f=feature_by_time.get(ts)
     if f is None or not predicate(f):continue
     o=outcome_by_id.get(c['candidate_event_id'])
     if o is None or int(o.get('exit_timestamp',0))>=hi:continue
     selected.append((c,o))
    selected.sort(key=lambda z:(int(z[0].get('entry_timestamp',z[0]['candidate_time'])),z[0]['candidate_event_id']))
    accepted=[];last_exit=-1
    for c,o in selected:
     if int(c.get('entry_timestamp',c['candidate_time']))<=last_exit:continue
     accepted.append(o);last_exit=int(o['exit_timestamp'])
    results[split][name][variant]={**summarize(accepted),'candidates_after_filter':len(selected),'resolved_independent':len(accepted)}
 report={'schema':'hes_indicator_quality_filter_experiment_v1','status':'RESEARCH_ONLY_2025_HOLDOUT_UNTOUCHED','dataset_manifest_sha256':manifest_sha,
  'dataset_rows':{k:len(v) for k,v in frames.items()},'source_candidate_ledger_sha256':digest(a.candidate_ledger),'source_outcome_ledger_sha256':digest(a.outcome_ledger),'source_candidate_manifest_counts':source_manifest_counts,'recomputed_outcome_count':len(outcome_by_id),
  'development_validation_splits':{'DEV_2021_2023':['2021-01-01','2023-12-31'],'VALIDATION_2024':['2024-01-01','2024-12-31']},
  'holdout_policy':'2025 candidates and outcomes were excluded from feature filtering and scoring.',
  'candidate_count_by_variant':dict(collections.Counter(x['strategy_variant_id'] for x in eligible)),
  'feature_snapshot_timestamps':len(feature_by_time),'filters':list(FILTERS),'results':results,'cost_model_status':'UNVERIFIED_STRESS_32BPS',
  'safety':{'research_only':True,'strategy_modified':False,'production_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':report['status'],'feature_snapshot_timestamps':len(feature_by_time),'candidate_count':len(eligible),'results':results},indent=2),flush=True)
if __name__=='__main__':main()
