from __future__ import annotations
import bisect,collections,hashlib,importlib.util,json,math,statistics,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path('/opt/hes-trade-agent/.worktrees/indicator-entry-failure-analysis-v1-20261220')
RUNNER_PATH=Path('/opt/hes-trade-agent/.worktrees/indicator-winrate-improvement-v1-20261220/scripts/run_historical_candidate_evaluation_v1.py')
EVAL_PATH=Path('/opt/hes-trade-agent/.worktrees/indicator-winrate-improvement-v1-20261220/research/historical_candidate_eval_v1.py')
DATA=Path('/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1')
LEDGER=Path('/opt/hes-trade-agent/data/research/historical_candidate_evaluation_2021_2025_validation_v1/results')
OUT=ROOT/'reports/research/INDICATOR_SIMPLIFICATION_ABLATION_V1_2026-12-20.json'
SCRIPT=ROOT/'scripts/run_indicator_simplification_ablation_v1.py'
SCRIPT.parent.mkdir(parents=True,exist_ok=True)
SCRIPT.write_text(Path(__file__).read_text(encoding='utf-8'),encoding='utf-8')
S24=int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp()); E25=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
def load_module(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);sys.modules[n]=m;s.loader.exec_module(m);return m
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def read_until(p,key):
 out=[]
 with p.open(encoding='utf-8') as f:
  for line in f:
   if not line.strip():continue
   x=json.loads(line)
   if int(x.get(key,0))>=E25:break
   out.append(x)
 return out
def ema(vals,n):
 out=[None]*len(vals);alpha=2.0/(n+1);seed=None
 for i,x in enumerate(vals):
  if i==n-1:
   seed=sum(vals[:n])/n;out[i]=seed
  elif i>=n:
   seed=alpha*x+(1-alpha)*seed;out[i]=seed
 return out
def atr_wilder(rows,n=14):
 tr=[]
 for i,r in enumerate(rows):
  h=float(r['high']);l=float(r['low'])
  if i==0:tr.append(h-l)
  else:
   pc=float(rows[i-1]['close']);tr.append(max(h-l,abs(h-pc),abs(l-pc)))
 out=[None]*len(rows);seed=None
 for i,x in enumerate(tr):
  if i==n-1:seed=sum(tr[:n])/n;out[i]=seed
  elif i>=n:seed=((n-1)*seed+x)/n;out[i]=seed
 return out
def wilson(w,n,z=1.959963984540054):
 if not n:return None
 p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def stats(rows):
 if not rows:return {'n':0,'net_win_rate':None,'mean_net_r':None,'profit_factor_net':None,'wilson_95':None}
 xs=[float(x['net_r']) for x in rows];gs=[float(x['gross_r']) for x in rows];wins=[x for x in xs if x>0];loss=[x for x in xs if x<0];pos=sum(wins);neg=-sum(loss);curve=peak=dd=0.0
 for x in xs:curve+=x;peak=max(peak,curve);dd=max(dd,peak-curve)
 return {'n':len(xs),'net_wins':len(wins),'net_win_rate':len(wins)/len(xs),'wilson_95':wilson(len(wins),len(xs)),'mean_gross_r':statistics.mean(gs),'mean_net_r':statistics.mean(xs),'profit_factor_net':pos/neg if neg else None,'max_drawdown_r':dd}
def independent(rows,lo,hi):
 rr=sorted([x for x in rows if lo<=int(x['entry_timestamp'])<hi and int(x['exit_timestamp'])<hi],key=lambda x:(int(x['entry_timestamp']),x.get('candidate_event_id',x.get('event_id',''))));out=[];last=-1
 for x in rr:
  if int(x['entry_timestamp'])<=last:continue
  out.append(x);last=int(x['exit_timestamp'])
 return out
runner=load_module('hes_hist_runner',RUNNER_PATH);ev=load_module('hes_hist_eval',EVAL_PATH)
manifest_path=DATA/'manifest.json';manifest=json.loads(manifest_path.read_text());manifest_sha=digest(manifest_path)
frames={}
for item in manifest['files']:
 p=DATA/item['path']
 if digest(p)!=item['sha256']:raise RuntimeError('DATA_HASH_MISMATCH:'+item['timeframe'])
 rows=read_until(p,'open_time');runner.validate_rows(rows,item['timeframe']);frames[item['timeframe']]=rows
r15,r1=frames['15m'],frames['1h']
close15=[int(x['close_time']) for x in r15];close1=[int(x['close_time']) for x in r1];open15=[int(x['open_time']) for x in r15]
c15=[float(x['close']) for x in r15];c1=[float(x['close']) for x in r1]
e20_15=ema(c15,20);e50_15=ema(c15,50);atr15=atr_wilder(r15,14)
e20_1=ema(c1,20);e50_1=ema(c1,50)
signals=collections.defaultdict(list);raw=collections.Counter()
for i in range(220,min(len(r15)-1,len(close15))):
 ts=close15[i]
 if ts>=E25:break
 j=bisect.bisect_right(close1,ts)-1
 if j<50 or e20_15[i] is None or e50_15[i] is None or atr15[i] is None:continue
 if e20_1[j] is None or e50_1[j] is None:continue
 entry_ts=open15[i+1]
 if entry_ts!=ts or entry_ts>=E25:continue
 close=c15[i];hi=max(float(r15[k]['high']) for k in range(i-20,i));lo=min(float(r15[k]['low']) for k in range(i-20,i))
 long15=e20_15[i]>e50_15[i];short15=e20_15[i]<e50_15[i]
 long1=e20_1[j]>e50_1[j];short1=e20_1[j]<e50_1[j]
 rules={
  'trend_ema20_50_only': [('LONG',long15),('SHORT',short15)],
  'trend_ema20_50_plus_1h': [('LONG',long15 and long1),('SHORT',short15 and short1)],
  'breakout_donchian20_only': [('LONG',close>hi),('SHORT',close<lo)],
  'breakout_donchian20_plus_1h': [('LONG',close>hi and long1),('SHORT',close<lo and short1)],
 }
 for name,dirs in rules.items():
  for direction,ok in dirs:
   if ok:
    raw[name]+=1;signals[name].append((entry_ts,i+1,direction,float(atr15[i])))
# Base historical control.
base_c=read_until(LEDGER/'candidates.jsonl','candidate_time');base_o=read_until(LEDGER/'outcomes_stress_32bps.jsonl','entry_timestamp');base={}
for variant in ('trend_confirmation','momentum_breakout'):
 group='indicator_strategy:'+variant;rows=[x for x in base_o if x.get('status')=='RESOLVED' and x.get('independence_group_id')==group]
 base[variant]={'frozen_candidates_2021_2024':sum(1 for x in base_c if x.get('strategy_variant_id')==variant),'by_split':{
  'DEV_2021_2023':stats(independent(rows,0,S24)),'VALIDATION_2024':stats(independent(rows,S24,E25))}}
costs={'instrument_type':'PERPETUAL','fee_bps_per_side':11.0,'slippage_bps_per_side':5.0,'conversion_bps_per_side':0.0,'funding_coverage_complete':True,'funding_events':[],'execution_venue':'TABDEAL','market':'BTC_USDT_PERPETUAL_FUTURES','fee_rate_status':'PUBLISHED_FEE_TIER_UNVERIFIED','slippage_status':'UNVERIFIED_STRESS_5BPS_PER_SIDE','funding_model':'NO_HOURLY_RENEWAL_FEE','cost_model_status':'UNVERIFIED_STRESS_32BPS','net_performance_eligible':False}
result={}
for name,items in signals.items():
 result[name]={'raw_candidates':raw[name],'by_split':{}}
 for split,low,high in [('DEV_2021_2023',0,S24),('VALIDATION_2024',S24,E25)]:
  evaluated=[];last_exit=-1
  for entry_ts,idx,direction,atr in items:
   if not low<=entry_ts<high or entry_ts<=last_exit:continue
   entry=float(r15[idx]['open']);risk=1.5*atr;stop=entry-risk if direction=='LONG' else entry+risk;target=entry+3*risk if direction=='LONG' else entry-3*risk
   if min(entry,stop,target)<=0 or (direction=='LONG' and not stop<entry<target) or (direction=='SHORT' and not target<entry<stop):continue
   c={'candidate_event_id':f'{name}-BTC_USDT-15m-{entry_ts}-{direction}','strategy_family_id':'indicator_simplification_research','independence_group_id':name,'strategy_variant_id':name,'strategy_family_version':'hes-indicator-simplification-ablation-v1','direction':direction,'entry':entry,'stop_loss':stop,'take_profit':target,'quantity':1.0,'entry_timestamp':entry_ts,'research_only':True,'candidate_generation_authorized':False,'decision_authority':False,'risk_gate_bypass':False,'execution_enabled':False,'orders_placed':False}
   o=ev.evaluate_candidate(c,r15[idx:idx+96],costs=costs,max_bars=96)
   if o.get('status')=='RESOLVED' and int(o['exit_timestamp'])<high:evaluated.append(o);last_exit=int(o['exit_timestamp'])
  result[name]['by_split'][split]=stats(evaluated)
  result[name].setdefault('independent_counts',{})[split]=len(evaluated)
report={'schema':'hes_indicator_simplification_ablation_v1','status':'RESEARCH_ONLY_2025_HOLDOUT_UNTOUCHED','dataset_manifest_sha256':manifest_sha,'dataset_window_scored':'2021-01-01 through 2024-12-31 UTC only','holdout_policy':'2025 rows were hash-verified but not parsed, used for feature generation, candidate generation or outcome evaluation.','baseline_control':base,
 'ablations':{'trend_ema20_50_only':'15m EMA20/EMA50 direction only; no regime classifier, HTF, ADX, DMI, RSI, MACD or Supertrend gates.','trend_ema20_50_plus_1h':'15m EMA20/EMA50 direction plus 1h EMA20/EMA50 direction; no 4h or other indicator gates.','breakout_donchian20_only':'close crosses prior 20-bar high/low; no HTF, ADX, ROC or MACD.','breakout_donchian20_plus_1h':'prior 20-bar high/low breakout plus 1h EMA20/EMA50 direction.'},
 'entry_exit':'next 15m open; Wilder ATR14; 1.5 ATR stop; 3R target; 96-bar horizon; STOP_FIRST collision policy.','cost_model':{'round_trip_bps':32,'fee_bps_per_side':11,'slippage_bps_per_side':5,'conversion_bps_per_side':0,'status':'UNVERIFIED_STRESS; actual slippage and fee tier not verified'},'results':result,
 'safety':{'research_only':True,'production_strategy_modified':False,'mother_modified':False,'risk_gate_bypassed':False,'execution_enabled':False,'orders_placed':False}}
OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
print(json.dumps({'status':report['status'],'baseline_control':base,'results':result,'output':str(OUT)},indent=2),flush=True)
