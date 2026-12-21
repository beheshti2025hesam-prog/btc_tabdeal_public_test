#!/usr/bin/env python3
"""One-shot SDE-02 discovery scorer; frozen preregistration, research-only."""
from __future__ import annotations
import bisect, collections, hashlib, json, math, statistics, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MANIFEST_PATH=Path('/tmp/hes_sde_flow_joined_15m_2021_2024_manifest.json')
JOINED_DIRS=[Path('/tmp/hes_sde_flow_joined_15m_2021_01_2023_03'),Path('/tmp/hes_sde_flow_joined_15m_2023_04_2024_12')]
EVALUATOR_ROOT=Path('/tmp/hes-historical-evaluator-708-20261221')
EVALUATOR_COMMIT='1c7d5e009bb664edef55da9565789808a9f9311a'
PREREG=ROOT/'reports/research/SDE_02_REPORTED_SIDE_PREREGISTRATION_V1_2026-12-21.json'
EXPECTED_MANIFEST='e69e2847e3e0f7874a423534521b233776d1e8b99ee485bedc1882939f61151d'
EXPECTED_PREREG='2fcccab5946ca4705ee721c94f02344d0913ce2497bb6f6109d34ffa011c90f9'
START=int(datetime(2021,3,1,tzinfo=timezone.utc).timestamp())
END=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
sys.path.insert(0,str(EVALUATOR_ROOT))
sys.path.insert(0,str(ROOT))
from research.historical_candidate_eval_v1 import evaluate_independent_cohort
from forward.sde_reported_side_imbalance_v1 import generate, journal_jsonl
from forward.sde_month_block_bootstrap_v1 import month_block_bootstrap_net_expectancy


def sha(path:Path)->str: return hashlib.sha256(path.read_bytes()).hexdigest()

def wilson(k:int,n:int,z:float=1.959963984540054):
    if n==0:return [None,None]
    p=k/n; den=1+z*z/n; centre=(p+z*z/(2*n))/den
    half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [centre-half,centre+half]

def summarize(rows, include_bootstrap=False):
    resolved=[x for x in rows if x.get('status')=='RESOLVED']
    vals=[float(x['net_r']) for x in resolved]
    n=len(vals); wins=sum(v>0 for v in vals); losses=sum(v<0 for v in vals)
    pos=sum(v for v in vals if v>0); neg=abs(sum(v for v in vals if v<0))
    result={'resolved':n,'wins_net':wins,'losses_net':losses,'flat_net':n-wins-losses,
      'net_win_rate':wins/n if n else None,'wilson_95':wilson(wins,n),
      'mean_net_r':statistics.mean(vals) if vals else None,
      'median_net_r':statistics.median(vals) if vals else None,
      'net_profit_factor':pos/neg if neg else ('INF' if pos else None),
      'outcomes':dict(collections.Counter(x.get('outcome','UNKNOWN') for x in resolved)),
      'directions':dict(collections.Counter(x.get('direction','UNKNOWN') for x in resolved)),
      'censored':sum(x.get('status')=='CENSORED' for x in rows),
      'unscorable':sum(x.get('status')=='UNSCORABLE' for x in rows)}
    if include_bootstrap and n>=3:
      result['month_block_bootstrap']=month_block_bootstrap_net_expectancy(resolved)
    return result

def main():
    started=time.time()
    if sha(MANIFEST_PATH)!=EXPECTED_MANIFEST: raise SystemExit('SDE02_MANIFEST_SHA256_MISMATCH')
    if sha(PREREG)!=EXPECTED_PREREG: raise SystemExit('SDE02_PREREGISTRATION_SHA256_MISMATCH')
    import subprocess
    actual_eval=subprocess.check_output(['git','-C',str(EVALUATOR_ROOT),'rev-parse','HEAD'],text=True).strip()
    if actual_eval!=EVALUATOR_COMMIT: raise SystemExit('SDE02_SHARED_EVALUATOR_COMMIT_MISMATCH')
    manifest=json.loads(MANIFEST_PATH.read_text())
    all_rows=[]; file_count=0
    for item in manifest['monthly_files']:
      month=item['month']; filename=f'BTC_USDT-{month}-15m.jsonl'
      path=next((d/filename for d in JOINED_DIRS if (d/filename).is_file()),None)
      if path is None: raise SystemExit('SDE02_MONTHLY_JOINED_FILE_MISSING:'+filename)
      if sha(path)!=item['joined_sha256']: raise SystemExit('SDE02_MONTHLY_JOINED_HASH_MISMATCH:'+filename)
      with path.open() as f:
       for line in f:
        if line.strip(): all_rows.append(json.loads(line))
      file_count+=1
    all_rows.sort(key=lambda x:int(x['open_time']))
    open_times=[int(x['open_time']) for x in all_rows]
    if len(all_rows)!=manifest['total_bars']: raise SystemExit('SDE02_TOTAL_BAR_COUNT_MISMATCH')
    if any(int(b['open_time'])-int(a['open_time'])!=900 for a,b in zip(all_rows,all_rows[1:])): raise SystemExit('SDE02_CANONICAL_15M_GAP_OR_DUPLICATE')
    scoring_rows=[r for r in all_rows if START<=int(r['open_time'])<END]
    if len(scoring_rows)!=manifest['scoring_window_eligible_bars']+manifest['excluded_bars']:
      raise SystemExit('SDE02_SCORING_WINDOW_BAR_COUNT_MISMATCH')
    print('DATA_VERIFIED',json.dumps({'monthly_files':file_count,'total_bars':len(all_rows),'scoring_window_bars':len(scoring_rows),'manifest_sha256':EXPECTED_MANIFEST}),flush=True)

    hypotheses=['RDSI_CONT_01','RDSI_INV_01']
    candidates_by_h={}; no_trade_by_h={}; candidate_journal=[]; no_trade_journal=[]
    for hid in hypotheses:
      candidates,no_trade=generate(all_rows,hid,EXPECTED_MANIFEST)
      candidates=[x for x in candidates if START<=int(x['signal_open_time'])<END]
      no_trade=[x for x in no_trade if START<=int(x['signal_open_time'])<END]
      candidates_by_h[hid]=candidates; no_trade_by_h[hid]=no_trade
      candidate_journal.extend({'event_type':'CANDIDATE',**x} for x in candidates)
      no_trade_journal.extend({'event_type':'NO_TRADE',**x} for x in no_trade)
      print('GENERATED',hid,'candidates',len(candidates),'no_trade',len(no_trade),flush=True)

    # Candidate entry timestamps are the next contiguous 15m open; shared evaluator owns preparation and exits.
    candles_by_h={}; evaluator_candidates={}
    for hid in hypotheses:
      mapping={}; records=[]
      for c in candidates_by_h[hid]:
        entry_ts=int(c['entry_time'])
        idx=bisect.bisect_left(open_times,entry_ts)
        if idx>=len(all_rows) or int(all_rows[idx]['open_time'])!=entry_ts: continue
        record={'candidate_event_id':c['candidate_id'],'strategy_family_id':hid,'independence_group_id':hid,
          'strategy_variant_id':hid+'_V1','strategy_family_version':'1.0.0','market_regime':'UNFILTERED',
          'symbol':'BTC_USDT','timeframe':'15m','source':'gateio_public_spot','data_manifest_sha256':EXPECTED_MANIFEST,
          'direction':c['direction'],'candidate_time':entry_ts,'entry':c['entry_price'],
          'stop_loss':c['stop_loss'],'take_profit':c['take_profit'],'quantity':1.0}
        records.append(record)
        mapping[record['candidate_event_id']]=all_rows[idx:idx+8]
      evaluator_candidates[hid]=records
      candles_by_h[hid]=mapping

    scenarios=[(20,0),(30,5),(32,6),(40,10),(50,15)]
    results={}; scenario_details={}; scenario_exclusions={}
    for rt_bps,slippage_side in scenarios:
      label=f'{rt_bps}bps_RT'
      for hid in hypotheses:
        costs={'instrument_type':'SPOT','fee_bps_per_side':10,'slippage_bps_per_side':slippage_side,'conversion_bps_per_side':0,
          'execution_venue':'tabdeal','market':'spot','fee_rate_status':'PROVISIONAL_10BPS_PER_SIDE_ACCOUNT_TIER_UNVERIFIED',
          'slippage_status':'ASSUMED_SCENARIO_NOT_MEASURED','cost_model_status':'UNVERIFIED_STRESS','net_performance_eligible':False}
        eval_result=evaluate_independent_cohort(evaluator_candidates[hid],candles_by_h[hid],costs=costs,timeframe_seconds=900,max_bars=8)
        rows=eval_result['evaluated']
        summary=summarize(rows,include_bootstrap=(rt_bps==40))
        summary.update({'overlap_exclusions':len(eval_result['excluded']),'overlap_exclusion_reasons':dict(collections.Counter(x.get('reason','UNKNOWN') for x in eval_result['excluded']))})
        results.setdefault(hid,{})[label]=summary
        scenario_details.setdefault(label,{})[hid]=rows
        scenario_exclusions.setdefault(label,{})[hid]=eval_result['excluded']
      print('SCORED',label,{hid:results[hid][label]['resolved'] for hid in hypotheses},flush=True)

    # Every candidate and NO_TRADE, then every primary-scenario resolution/exclusion, is preserved separately.
    candidate_journal.sort(key=lambda x:(x['signal_open_time'],x['hypothesis_id']))
    no_trade_journal.sort(key=lambda x:(x['signal_open_time'],x['hypothesis_id'],x['reason']))
    outdir=ROOT/'reports/research'; outdir.mkdir(parents=True,exist_ok=True)
    cand_path=outdir/'SDE_02_REPORTED_SIDE_CANDIDATE_NO_TRADE_JOURNAL_V1_2026-12-21.jsonl'
    with cand_path.open('w') as f:
      for row in sorted(candidate_journal+no_trade_journal,key=lambda x:(x['signal_open_time'],x['hypothesis_id'],x['event_type'])):
        f.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')
    outcome_path=outdir/'SDE_02_REPORTED_SIDE_ALL_COST_SCENARIO_OUTCOME_JOURNAL_V1_2026-12-21.jsonl'
    with outcome_path.open('w') as f:
      for label in sorted(scenario_details):
        for hid in hypotheses:
          for row in scenario_details[label][hid]: f.write(json.dumps({'cost_scenario':label,'hypothesis_id':hid,'event_type':'OUTCOME',**row},sort_keys=True,allow_nan=False)+'\n')
          for row in scenario_exclusions[label][hid]: f.write(json.dumps({'cost_scenario':label,'hypothesis_id':hid,'event_type':'OVERLAP_EXCLUSION',**row},sort_keys=True,allow_nan=False)+'\n')
    counts={hid:{'candidates':len(candidates_by_h[hid]),'no_trade':len(no_trade_by_h[hid]),
      'no_trade_reasons':dict(collections.Counter(x['reason'] for x in no_trade_by_h[hid]))} for hid in hypotheses}
    report={'schema':'hes.sde02_reported_side_discovery_results.v1','status':'DISCOVERY_SCORED_RESEARCH_ONLY',
      'created_at_utc':datetime.now(timezone.utc).isoformat(),'data_manifest_sha256':EXPECTED_MANIFEST,
      'preregistration_sha256':EXPECTED_PREREG,'shared_evaluator_commit':EVALUATOR_COMMIT,
      'data_integrity':{'monthly_files_verified':file_count,'total_bars':len(all_rows),'scoring_window_bars_including_excluded':len(scoring_rows),
        'scoring_window_eligible_bars':manifest['scoring_window_eligible_bars'],'quality_totals':manifest['quality_totals']},
      'candidate_and_no_trade_counts':counts,'cost_scenarios':results,'primary_scenario':'40bps_RT',
      'acceptance_targets':json.loads(PREREG.read_text())['acceptance_targets'],
      'multiple_testing':{'family_size':30,'familywise_alpha':0.05,'raw_p_threshold':0.05/30,
        'per_hypothesis_p_values':{hid:results[hid]['40bps_RT'].get('month_block_bootstrap',{}).get('one_sided_p_value') for hid in hypotheses}},
      'cost_evidence_status':'PARTIAL_UNVERIFIED_ASSUMPTIONS_ONLY','role_semantics':'REPORTED_SIDE_ONLY_ROLE_UNVERIFIED',
      'promotion_eligible':False,'authority':{'research_only':True,'mother_decision_authority':False,'production_authority':False,'paper_activation':False,'execution_enabled':False,'orders_placed':False},
      'journals':{'candidate_no_trade':cand_path.name,'candidate_no_trade_sha256':sha(cand_path),
        'all_cost_scenario_outcomes_and_exclusions':outcome_path.name,'all_cost_scenario_outcomes_and_exclusions_sha256':sha(outcome_path)},
      'elapsed_seconds':round(time.time()-started,3)}
    report_path=outdir/'SDE_02_REPORTED_SIDE_DISCOVERY_RESULTS_V1_2026-12-21.json'
    report_path.write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n')
    report_sha=sha(report_path)
    (outdir/(report_path.name+'.sha256')).write_text(report_sha+'  '+report_path.name+'\n')
    print('REPORT',report_path,'sha256',report_sha,flush=True)
    for hid in hypotheses: print('PRIMARY_SUMMARY',hid,json.dumps(results[hid]['40bps_RT'],sort_keys=True),flush=True)

if __name__=='__main__': main()
