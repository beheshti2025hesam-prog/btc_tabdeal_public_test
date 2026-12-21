#!/usr/bin/env python3
"""Frozen SDE-01 discovery scorer. Research-only; reuses PR #708 outcome resolver."""
from __future__ import annotations
import bisect, hashlib, json, math, statistics, sys, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=Path('/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1')
EVAL=Path('/tmp/hes-historical-evaluator-708-20261221')
sys.path.insert(0,str(EVAL))
from research.historical_candidate_eval_v1 import evaluate_independent_cohort
from forward.sde_causal_regime_labeler_v1 import label_causal_regime
from forward.sde_month_block_bootstrap_v1 import month_block_bootstrap_net_expectancy

MANIFEST_SHA='62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab'
START=int(datetime(2021,3,1,tzinfo=timezone.utc).timestamp())
END=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
FAMILY={
 'VCE_BULL_01':('VCE_BULL_01','LONG'),
 'SPL_BEAR_01':('SPL_BEAR_01','SHORT'),
 'RCL_RANGE_01':('RCL_RANGE_01',None),
}

def load_rows(tf):
 p=DATA/f'BTC_USDT_{tf}.jsonl'
 return [json.loads(x) for x in p.open() if x.strip()]

def wilder_atr(rows,n=14):
 tr=[0.0]*len(rows); out=[None]*len(rows)
 for i,r in enumerate(rows):
  if i==0: tr[i]=float(r['high'])-float(r['low'])
  else:
   pc=float(rows[i-1]['close']); h=float(r['high']); l=float(r['low'])
   tr[i]=max(h-l,abs(h-pc),abs(l-pc))
  if i==n: out[i]=sum(tr[1:n+1])/n
  elif i>n: out[i]=out[i-1]+(tr[i]-out[i-1])/n
 return tr,out

def wilson(k,n,z=1.959963984540054):
 if n==0:return [None,None]
 p=k/n; den=1+z*z/n; centre=(p+z*z/(2*n))/den
 half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
 return [centre-half,centre+half]

def summary(rows):
 resolved=[x for x in rows if x.get('status')=='RESOLVED']
 vals=[float(x['net_r']) for x in resolved]; n=len(vals); wins=sum(x>0 for x in vals); losses=sum(x<0 for x in vals)
 pos=sum(x for x in vals if x>0); neg=abs(sum(x for x in vals if x<0))
 return {'resolved':n,'wins_net':wins,'losses_net':losses,'flat_net':n-wins-losses,
  'net_win_rate':wins/n if n else None,'wilson_95':wilson(wins,n),
  'mean_net_r':statistics.mean(vals) if vals else None,'median_net_r':statistics.median(vals) if vals else None,
  'net_profit_factor':pos/neg if neg else ('INF' if pos else None),
  'outcomes':dict(Counter(x.get('outcome','UNKNOWN') for x in resolved)),
  'directions':dict(Counter(x.get('direction','UNKNOWN') for x in resolved)),
  'censored':sum(x.get('status')=='CENSORED' for x in rows),
  'unscorable':sum(x.get('status')=='UNSCORABLE' for x in rows),
  'bootstrap_month_block':month_block_bootstrap_net_expectancy(resolved) if n>=3 and len({datetime.fromtimestamp(int(x['entry_timestamp']),timezone.utc).strftime('%Y-%m') for x in resolved})>=3 else None}

def main():
 t0=time.time(); manifest=json.loads((DATA/'manifest.json').read_text())
 if hashlib.sha256((DATA/'manifest.json').read_bytes()).hexdigest()!=MANIFEST_SHA: raise SystemExit('DATA_MANIFEST_HASH_MISMATCH')
 for rec in manifest['files']:
  p=DATA/rec['path']
  if hashlib.sha256(p.read_bytes()).hexdigest()!=rec['sha256']: raise SystemExit('DATA_FILE_HASH_MISMATCH:'+rec['path'])
 r15=load_rows('15m'); r1=load_rows('1h'); r4=load_rows('4h')
 c15=[int(x['close_time']) for x in r15]; c1=[int(x['close_time']) for x in r1]; c4=[int(x['close_time']) for x in r4]; o15=[int(x['open_time']) for x in r15]
 tr15,atr15=wilder_atr(r15); tr1,atr1=wilder_atr(r1)
 highs=[]; lows=[]
 for i in range(2,len(r1)-2):
  h=float(r1[i]['high']); l=float(r1[i]['low'])
  if all(h>float(r1[j]['high']) for j in (i-2,i-1,i+1,i+2)): highs.append((i,h,int(r1[i+2]['close_time'])))
  if all(l<float(r1[j]['low']) for j in (i-2,i-1,i+1,i+2)): lows.append((i,l,int(r1[i+2]['close_time'])))
 high_confirm=[x[2] for x in highs]; low_confirm=[x[2] for x in lows]
 raw=Counter(); labels=Counter(); no_trade=Counter(); candidates=[]; journal=[]; label_cache={}
 start_i=bisect.bisect_left(c15,START); end_i=bisect.bisect_left(c15,END)
 for i in range(max(start_i,240),min(end_i,len(r15)-1)):
  sig=r15[i]; ts=int(sig['close_time']); op=float(sig['open']); hi=float(sig['high']); lo=float(sig['low']); cl=float(sig['close'])
  if int(r15[i+1]['open_time'])!=ts or ts+32*900>=END: continue
  a15=atr15[i]
  if a15 is None or not math.isfinite(a15) or a15<=0 or hi<=lo: continue
  j1=bisect.bisect_right(c1,ts)-1; j4=bisect.bisect_right(c4,ts)-1
  if j1<220 or j4<220: continue
  found=[]
  # VCE_BULL_01: prior compression then current expansion and directional close.
  if i>=120 and tr15[i]>0:
   C=statistics.median(tr15[i-20:i]); B=statistics.median(tr15[i-120:i-20]); clv=(cl-lo)/(hi-lo)
   if C>0 and B>0 and C/B<=0.80 and tr15[i]>=1.50*C and clv>=0.75 and cl>op and cl>float(r15[i-1]['close']):
    found.append(('VCE_BULL_01','LONG',lo-0.25*a15,None,{'C':C,'B':B,'TR':tr15[i],'CLV':clv}))
  # SPL_BEAR_01: latest two confirmed lower-high/lower-low pivots and break below base.
  hc=bisect.bisect_right(high_confirm,ts)-1; lc=bisect.bisect_right(low_confirm,ts)-1
  if hc>=1 and lc>=1:
   hp, hpb=highs[hc-1],highs[hc]; lp, lb=lows[lc-1],lows[lc]
   if hpb[0]>lb[0] and hpb[1]<hp[1] and lb[1]<lp[1] and cl<lb[1] and cl<op:
    a1=atr1[j1]
    if a1 is not None and math.isfinite(a1) and a1>0:
     found.append(('SPL_BEAR_01','SHORT',hpb[1]+0.25*a1,None,{'H_prev':hp,'H_pullback':hpb,'L_prev':lp,'L_base':lb,'ATR1h':a1}))
  # RCL_RANGE_01: no-sweep close-location rejection at 20 completed 1h range.
  if j1>=20 and atr1[j1] is not None and atr1[j1]>0:
   w1=r1[j1-19:j1+1]; rh=max(float(x['high']) for x in w1); rl=min(float(x['low']) for x in w1); mid=(rh+rl)/2
   width=(rh-rl)/atr1[j1]; clv=(cl-lo)/(hi-lo)
   if 2.0<=width<=8.0:
    long_ok=(0<=lo-rl<=0.15*a15 and lo>=rl and cl>=rl+0.10*a15 and clv>=0.75)
    short_ok=(0<=rh-hi<=0.15*a15 and hi<=rh and cl<=rh-0.10*a15 and clv<=0.25)
    if long_ok != short_ok:
     direction='LONG' if long_ok else 'SHORT'
     stop=(lo-0.25*a15) if long_ok else (hi+0.25*a15)
     found.append(('RCL_RANGE_01',direction,stop,mid,{'range_high':rh,'range_low':rl,'midpoint':mid,'width_atr':width,'CLV':clv}))
  for hid,direction,stop,target,features in found:
   raw[hid]+=1
   if ts not in label_cache:
    data={'source':'gateio_public_spot','symbol':'BTC_USDT','timeframes':{'15m':r15[max(0,i-239):i+1],'1h':r1[max(0,j1-239):j1+1],'4h':r4[max(0,j4-239):j4+1]}}
    decision=datetime.fromtimestamp(ts,timezone.utc)
    label_cache[ts]=label_causal_regime(data=data,decision_time=decision)
   regime=label_cache[ts]['label']; expected={'VCE_BULL_01':'BULL','SPL_BEAR_01':'BEAR','RCL_RANGE_01':'RANGE'}[hid]
   if regime!=expected:
    no_trade[hid+':REGIME_'+regime]+=1
    journal.append({'hypothesis_id':hid,'signal_close_time':ts,'status':'NO_TRADE','reason':'REGIME_'+regime,'expected_regime':expected,'observed_regime':regime})
    continue
   entry=float(r15[i+1]['open']); risk=(entry-stop) if direction=='LONG' else (stop-entry)
   if not math.isfinite(risk) or risk<=0:
    no_trade[hid+':INVALID_NEXT_OPEN_RISK_GEOMETRY']+=1
    journal.append({'hypothesis_id':hid,'signal_close_time':ts,'status':'NO_TRADE','reason':'INVALID_NEXT_OPEN_RISK_GEOMETRY'})
    continue
   if hid=='RCL_RANGE_01':
    if (direction=='LONG' and target<=entry) or (direction=='SHORT' and target>=entry):
     no_trade[hid+':MIDPOINT_NOT_FAVOURABLE']=1+no_trade[hid+':MIDPOINT_NOT_FAVOURABLE']
     journal.append({'hypothesis_id':hid,'signal_close_time':ts,'status':'NO_TRADE','reason':'MIDPOINT_NOT_FAVOURABLE'})
     continue
   else: target=entry+2*risk if direction=='LONG' else entry-2*risk
   eid=hashlib.sha256(f'{hid}|{ts}|{MANIFEST_SHA}'.encode()).hexdigest()
   cand={'candidate_event_id':eid,'strategy_family_id':hid,'independence_group_id':hid,'strategy_variant_id':hid+'_V1','strategy_family_version':'1.0.0','market_regime':expected,'symbol':'BTC_USDT','timeframe':'15m','source':'gateio_public_spot','data_manifest_sha256':MANIFEST_SHA,'direction':direction,'candidate_time':ts,'entry_timestamp':ts,'entry':entry,'stop_loss':stop,'take_profit':target,'quantity':1.0}
   candidates.append(cand)
   journal.append({'hypothesis_id':hid,'candidate_event_id':eid,'signal_close_time':ts,'status':'CANDIDATE','direction':direction,'regime':regime,'entry':entry,'stop_loss':stop,'take_profit':target,'features':features,'regime_input_sha256':label_cache[ts]['input_sha256']})
  if i%20000==0: print('scan',i,'raw',dict(raw),'label_cache',len(label_cache),flush=True)

 print('generated',dict(raw),'candidates',len(candidates),'no_trade',dict(no_trade),'labels',len(label_cache),flush=True)
 # Evaluate all preregistered cost scenarios using the exact shared outcome resolver.
 scenarios=[('TABDEAL_PROVISIONAL_20BPS_RT',10,0),('TABDEAL_PROVISIONAL_30BPS_RT',10,5),('TABDEAL_STRESS_32BPS_RT',10,6),('TABDEAL_HIGH_SLIPPAGE_40BPS_RT',10,10),('TABDEAL_EXTREME_50BPS_RT',10,15)]
 outputs={}; details={}
 candle_map={c['candidate_event_id']:r15[bisect.bisect_left(o15,int(c['entry_timestamp'])):][:32] for c in candidates}
 for scenario,fee,slip in scenarios:
  costs={'instrument_type':'SPOT','fee_bps_per_side':fee,'slippage_bps_per_side':slip,'conversion_bps_per_side':0.0,'execution_venue':'tabdeal','market':'spot','fee_rate_status':'PROVISIONAL_10BPS_PER_SIDE_ACCOUNT_TIER_UNVERIFIED','slippage_status':'ASSUMED_SCENARIO_NOT_MEASURED','cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
  result=evaluate_independent_cohort(candidates,candle_map,costs=costs,timeframe_seconds=900,max_bars=32)
  for hid in FAMILY:
   family_rows=[x for x in result['evaluated'] if x.get('strategy_family_id')==hid]
   s=summary(family_rows)
   outputs.setdefault(hid,{})[scenario]=s
   if scenario=='TABDEAL_HIGH_SLIPPAGE_40BPS_RT': details[hid]=family_rows
  print('scenario',scenario,{hid:outputs[hid][scenario]['resolved'] for hid in FAMILY},flush=True)
 report={'schema':'hes.sde_hypothesis_discovery_scoring.v1','status':'RESEARCH_ONLY_DISCOVERY_COMPLETE','created_at_utc':datetime.now(timezone.utc).isoformat(),'preregistration_sha256':hashlib.sha256((ROOT/'reports/research/SDE_01_HYPOTHESIS_PREREGISTRATION_V1_2026-12-21.json').read_bytes()).hexdigest(),'data_manifest_sha256':MANIFEST_SHA,'data_window_utc':['2021-03-01T00:00:00Z','2024-12-31T23:59:59Z'],'evaluator_commit':'1c7d5e009bb664edef55da9565789808a9f9311a','candidate_counts':dict(raw),'candidate_validated_counts':dict(Counter(x['hypothesis_id'] for x in journal if x['status']=='CANDIDATE')),'no_trade_counts':dict(no_trade),'label_evaluations':len(label_cache),'cost_scenarios':outputs,'primary_scenario':'TABDEAL_HIGH_SLIPPAGE_40BPS_RT','candidate_and_no_trade_journal':journal,'primary_evaluation_details':details,'multiple_testing':{'family_size':30,'familywise_alpha':0.05,'bonferroni_per_test_threshold':0.05/30},'cost_evidence_status':'PARTIAL_UNVERIFIED','final_promotion_eligible':False,'authority':{'research_only':True,'production_authority':False,'mother_decision_authority':False,'paper_activation':False,'execution_enabled':False,'orders_placed':False},'elapsed_seconds':round(time.time()-t0,2)}
 out=ROOT/'reports/research/SDE_01_DISCOVERY_SCORING_RESULTS_V1_2026-12-21.json'
 out.write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n')
 (ROOT/'reports/research/SDE_01_DISCOVERY_SCORING_RESULTS_V1_2026-12-21.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n')
 print('REPORT',out,'sha256',hashlib.sha256(out.read_bytes()).hexdigest(),'elapsed',round(time.time()-t0,2),flush=True)
 for hid in FAMILY:
  print('SUMMARY',hid,json.dumps(outputs[hid]['TABDEAL_HIGH_SLIPPAGE_40BPS_RT'],sort_keys=True),flush=True)

if __name__=='__main__': main()
