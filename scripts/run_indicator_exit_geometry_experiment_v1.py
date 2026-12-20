#!/usr/bin/env python3
"""Pre-registered exit-geometry sweep for frozen Indicator V1 signals; 2025 untouched."""
from __future__ import annotations
import argparse,bisect,collections,hashlib,importlib.util,json,math,statistics,sys
from datetime import datetime,timezone
from pathlib import Path

GEOMETRIES={
 'RR_1_0':(1.5,1.0),'RR_1_5':(1.5,1.5),'RR_2_0':(1.5,2.0),'RR_2_5':(1.5,2.5),'RR_3_0':(1.5,3.0),'RR_4_0':(1.5,4.0),
 'STOP_ATR_0_75_RR_3':(0.75,3.0),'STOP_ATR_1_0_RR_3':(1.0,3.0),'STOP_ATR_1_25_RR_3':(1.25,3.0),'STOP_ATR_2_0_RR_3':(2.0,3.0),
}

def load_module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod

def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()

def read_jsonl(path):
 with path.open(encoding='utf-8') as f:return [json.loads(x) for x in f if x.strip()]

def wilson(w,n,z=1.959963984540054):
 if not n:return None
 p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]

def summarize(rows):
 if not rows:return {'n':0,'net_win_rate_wilson_95':None}
 vals=[float(x['net_r']) for x in rows];gross=[float(x['gross_r']) for x in rows];wins=[x for x in vals if x>0];losses=[x for x in vals if x<0]
 gp=sum(x for x in vals if x>0);gl=abs(sum(x for x in vals if x<0));eq=peak=dd=0.0
 for x in vals:eq+=x;peak=max(peak,eq);dd=max(dd,peak-eq)
 wr=len(wins)/len(vals);ci=wilson(len(wins),len(vals));avgw=statistics.mean(wins) if wins else None;avgl=statistics.mean(losses) if losses else None
 return {'n':len(vals),'wins':len(wins),'losses':len(losses),'net_win_rate':wr,'net_win_rate_wilson_95':ci,'gross_win_rate':sum(x>0 for x in gross)/len(gross),
  'mean_net_r':statistics.mean(vals),'mean_gross_r':statistics.mean(gross),'profit_factor_net':gp/gl if gl else None,'max_drawdown_r':dd,
  'mean_net_win_r':avgw,'mean_net_loss_r':avgl,'empirical_net_break_even_win_rate':abs(avgl)/(avgw+abs(avgl)) if avgw is not None and avgl is not None and avgw+abs(avgl)>0 else None,
  'sample_adequate_100':len(vals)>=100,'positive_net_expectancy':statistics.mean(vals)>0,'win_rate_90_observed':wr>=0.9,'win_rate_90_supported_95pct':ci[0]>=0.9}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--repo-root',type=Path,required=True);ap.add_argument('--dataset-dir',type=Path,required=True);ap.add_argument('--release-dir',type=Path,required=True);ap.add_argument('--cost-model',type=Path,required=True);ap.add_argument('--candidate-ledger',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
 root=a.repo_root.resolve();runner=load_module('hes_geom_runner',root/'scripts/run_historical_candidate_evaluation_v1.py');evaluator=load_module('hes_geom_eval',root/'research/historical_candidate_eval_v1.py')
 manifest_path=a.dataset_dir/'manifest.json';manifest=json.loads(manifest_path.read_text());manifest_sha=digest(manifest_path)
 data={}
 for item in manifest['files']:
  p=a.dataset_dir/item['path']
  if digest(p)!=item['sha256']:raise ValueError('DATA_HASH_MISMATCH:'+item['timeframe'])
  rows=runner.read_jsonl(p);runner.validate_rows(rows,item['timeframe']);data[item['timeframe']]=rows
 r15=data['15m'];opens=[int(x['open_time']) for x in r15]
 all_candidates=read_jsonl(a.candidate_ledger)
 candidates=[c for c in all_candidates if c.get('strategy_family_id')=='indicator_strategy' and c.get('strategy_variant_id') in ('trend_confirmation','momentum_breakout','range_mean_reversion') and int(c['candidate_time'])<int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())]
 split24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp());split25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
 cm=json.loads(a.cost_model.read_text());costs={'instrument_type':cm['instrument_type'],'fee_bps_per_side':float(cm['fee']['stress_fee_bps_per_side']),'slippage_bps_per_side':float(cm['slippage']['stress_bps_per_side']),'conversion_bps_per_side':float(cm['currency_conversion']['bps_per_side']),'funding_coverage_complete':True,'funding_events':[],'execution_venue':cm['execution_venue'],'market':cm['market'],'fee_rate_status':cm['fee']['status'],'slippage_status':cm['slippage']['status'],'funding_model':cm['funding']['model'],'cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
 results={};total_scored=0
 for g,(stop_mult,rr) in GEOMETRIES.items():
  scored=[]
  for c in candidates:
   ts=int(c['candidate_time']);idx=bisect.bisect_left(opens,ts)
   if idx>=len(r15) or opens[idx]!=ts:continue
   entry=float(r15[idx]['open'])
   if abs(entry-float(c['entry']))>max(1e-8,abs(entry)*1e-8):raise ValueError('ENTRY_PRICE_MISMATCH:'+c['candidate_event_id'])
   base_risk=abs(entry-float(c['stop_loss']));atr=base_risk/1.5;risk=atr*stop_mult
   if c['direction']=='LONG':stop=entry-risk;target=entry+risk*rr
   else:stop=entry+risk;target=entry-risk*rr
   variant={**c,'candidate_event_id':c['candidate_event_id']+'__'+g,'entry_timestamp':ts,'stop_loss':stop,'take_profit':target}
   horizon=r15[idx:min(idx+96,len(r15))]
   out=evaluator.evaluate_candidate(variant,horizon,costs=costs,max_bars=96)
   if out.get('status')=='RESOLVED':scored.append((c,out))
  total_scored+=len(scored);results[g]={}
  for split,lo,hi in [('DEV_2021_2023',0,split24),('VALIDATION_2024',split24,split25)]:
   results[g][split]={}
   for variant in ('trend_confirmation','momentum_breakout','range_mean_reversion'):
    group=sorted([(c,o) for c,o in scored if c['strategy_variant_id']==variant and lo<=int(c['candidate_time'])<hi and int(o['exit_timestamp'])<hi],key=lambda z:(int(z[0]['candidate_time']),z[0]['candidate_event_id']))
    accepted=[];last_exit=-1
    for c,o in group:
     if int(o['entry_timestamp'])<=last_exit:continue
     accepted.append(o);last_exit=int(o['exit_timestamp'])
    results[g][split][variant]={**summarize(accepted),'candidates_scored':len(group),'resolved_independent':len(accepted)}
  print('geometry_done',g,'scored',len(scored),flush=True)
 report={'schema':'hes_indicator_exit_geometry_experiment_v1','status':'RESEARCH_ONLY_2025_HOLDOUT_UNTOUCHED','dataset_manifest_sha256':manifest_sha,
  'candidate_ledger_sha256':digest(a.candidate_ledger),'candidate_count_by_variant':dict(collections.Counter(c['strategy_variant_id'] for c in candidates)),
  'candidate_count':len(candidates),'geometry_scenarios':{k:{'stop_atr_multiple':v[0],'target_r_multiple':v[1]} for k,v in GEOMETRIES.items()},'total_resolved_outcomes_scored_across_scenarios':total_scored,
  'splits':{'DEV_2021_2023':['2021-01-01','2023-12-31'],'VALIDATION_2024':['2024-01-01','2024-12-31']},'holdout_policy':'No 2025 candidate, feature, candle outcome or score was used.',
  'cost_model_status':'UNVERIFIED_STRESS_32BPS','results':results,'safety':{'research_only':True,'strategy_modified':False,'production_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps({'candidate_count':len(candidates),'total_scored':total_scored,'results':results},indent=2),flush=True)
if __name__=='__main__':main()
