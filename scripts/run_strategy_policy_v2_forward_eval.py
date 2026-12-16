#!/usr/bin/env python3
"""Forward-only paper evaluator. No live orders."""
import hashlib,json,math,os,sys,time,uuid
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal
from types import SimpleNamespace
CODE_ROOT=Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path: sys.path.insert(0,str(CODE_ROOT))
from scripts.runtime_paths_v1 import CODE_ROOT, DATA_ROOT
ROOT=DATA_ROOT
from forward.global_market_data_reader_v1 import load_market_input, build_market_data_batch_provenance
from scripts.analyze_gateio_snapshot_v1 import snapshot
from forward.strategy_policy_v2 import evaluate,POLICY_VERSION
from forward.strategy_policy_gate_v1 import enforce_final_gates
from forward.strategy_gate_pipeline_v1 import PIPELINE_VERSION, evaluate_gate_evidence
from forward.paper_lifecycle_runtime_v1 import run_paper_lifecycle_runtime

def paper_lifecycle_config_path():
 """Resolve an operator-owned mutable Paper config without editing an immutable release."""
 raw = os.environ.get("HES_PAPER_RISK_CONTEXT_PATH")
 if not raw:
  return CODE_ROOT/'forward/paper_risk_context_v1.json'
 candidate = Path(raw).expanduser()
 if not candidate.is_absolute():
  raise ValueError('PAPER_CONFIG_OVERRIDE_MUST_BE_ABSOLUTE')
 try:
  candidate.resolve(strict=False).relative_to(DATA_ROOT.resolve(strict=False))
 except ValueError as exc:
  raise ValueError('PAPER_CONFIG_OVERRIDE_OUTSIDE_DATA_ROOT') from exc
 for component in (candidate, *candidate.parents):
  if component.is_symlink():
   raise ValueError('PAPER_CONFIG_OVERRIDE_SYMLINK_FORBIDDEN')
 if candidate.exists() and not candidate.is_file():
  raise ValueError('PAPER_CONFIG_OVERRIDE_NOT_REGULAR_FILE')
 return candidate

def paper_cost_assumptions():
 """Load the same explicit per-side costs used by the Paper fill engine."""
 cfg = json.loads(paper_lifecycle_config_path().read_text(encoding='utf-8'))
 fee = cfg.get('fee_fraction_per_side')
 slippage = cfg.get('slippage_fraction_per_side')
 if (isinstance(fee,bool) or not isinstance(fee,(int,float)) or not math.isfinite(fee)
     or isinstance(slippage,bool) or not isinstance(slippage,(int,float)) or not math.isfinite(slippage)
     or fee < 0 or slippage < 0 or fee > 0.02 or slippage > 0.02):
  raise ValueError('PAPER_COST_MODEL_INVALID')
 return float(fee), float(slippage)
from forward.paper_position_ledger_v1 import PaperPositionLedgerV1
from forward.paper_ledger_outcome_projection_v1 import project_closed_paper_positions
from forward.forward_journal_v1 import ForwardJournalV1
from forward.sealed_jsonl_segments_v1 import read_jsonl_records, read_jsonl_entries, has_sealed_segments
from forward.strategy_v2_run_provenance_v1 import create_run_manifest, append_run_manifest
from forward.signal_quality_acceptance_v1 import evaluate_acceptance
from forward.strategy_family_journal_v1 import sync_strategy_family_result_journals
from forward.strategy_family_oos_preregistration_v1 import (
    LEDGER_NAME as OOS_PREREGISTRATION_LEDGER,
    BASELINE_LEDGER_NAME as OOS_BASELINE_LEDGER,
    NO_TRADE_BASELINE_SOURCE_SHA256,
    validate_family_oos_preregistration,
    load_matched_baseline_events,
    build_matched_baseline_event,
    append_matched_baseline_event,
    assign_family_oos_candidate,
)
from forward.strategy_entry_context_v1 import build_entry_context
from core.risk.decimal_math import as_finite_decimal, ratio_meets_minimum_with_tolerance
BASE=ROOT/'data/forward'; STATE=BASE/'strategy_policy_v2_eval_state.json'
CAND=BASE/'strategy_policy_v2_eval_candidates.jsonl'; OUT=BASE/'strategy_policy_v2_eval_outcomes.jsonl'; REPORT=BASE/'strategy_policy_v2_eval_report.json'
MAX_SECONDS=86400
JOURNAL=ForwardJournalV1(BASE/'trade_journal_v2.jsonl')
RUN_MANIFEST=BASE/'strategy_policy_v2_run_manifests_v2.jsonl'
RUN_PROVENANCE=None
PAPER_OUTCOME_PROJECTION={"status":"NOT_RUN","projected_records":0,"new_records_appended":0,"execution_enabled":False,"orders_placed":False}
PROVENANCE_FIELDS=('run_id','service_name','code_release_id','source_hashes','strategy_source_sha256','evaluator_source_sha256','gate_pipeline_source_sha256','entry_context_source_sha256','precision_engine_source_sha256','precision_journal_source_sha256','learning_loop_source_sha256','market_data_reader_source_sha256','acceptance_evaluator_source_sha256','provenance_module_sha256','source_manifest_sha256','run_manifest_sha256')
OOS_FIELDS=('family_id','family_version','preregistration_id','preregistration_sha256','hypothesis_id','multiple_testing_family','sample_role','preregistered','hypothesis_status','oos_assignment_status','oos_assignment_reason','independent_oos','chronological_purged','baseline_match_id','baseline_observed_at','baseline_net_R','baseline_source_sha256','baseline_evidence_sha256','baseline_policy_id','baseline_evidence_status')
def initialize_run_provenance():
 global RUN_PROVENANCE
 if RUN_PROVENANCE is None:
  RUN_PROVENANCE=create_run_manifest(root=CODE_ROOT, service_name='strategy_policy_v2_forward_evaluator', policy_version=POLICY_VERSION, run_id='HESV2-'+uuid.uuid4().hex)
  append_run_manifest(RUN_MANIFEST,RUN_PROVENANCE)
 return RUN_PROVENANCE

def load_oos_preregistrations():
 path=BASE/OOS_PREREGISTRATION_LEDGER
 registrations={}
 for line_no,event in enumerate(_read_jsonl(path),1):
  if not validate_family_oos_preregistration(event):
   raise ValueError(f'OOS_PREREGISTRATION_LEDGER_INVALID:{line_no}')
  key=event['preregistration_id']; prior=registrations.get(key)
  if prior is not None and prior.get('preregistration_sha256')!=event.get('preregistration_sha256'):
   raise ValueError('OOS_PREREGISTRATION_ID_COLLISION')
  registrations[key]=event
 return registrations

def provenance_fields():
 if RUN_PROVENANCE is None: raise RuntimeError('Strategy V2 run provenance not initialized')
 return {k:RUN_PROVENANCE[k] for k in PROVENANCE_FIELDS}
def classify_decision_class(proposal_decision, final_gate_decision):
 if final_gate_decision in ('LONG','SHORT'): return 'APPROVED'
 if proposal_decision in ('LONG','SHORT'): return 'BLOCKED'
 return 'NO_TRADE'

def classify_outcome_class(outcome, final_gate_decision, paper_fill_confirmed=False):
 if final_gate_decision not in ('LONG','SHORT'): return 'BLOCKED'
 if paper_fill_confirmed is not True: return 'COUNTERFACTUAL_RESEARCH_ONLY'
 return {'wins':'TRADE_SUCCESS','losses':'TRADE_FAILURE','timeouts':'TRADE_NEUTRAL'}.get(str(outcome).lower(),'UNRESOLVED')

def classify_block_reason(final_gate_decision, preapproval_paper_eligible):
 if final_gate_decision in ('LONG','SHORT'): return None
 if preapproval_paper_eligible is True: return 'FINAL_POLICY_APPROVAL_REQUIRED'
 if final_gate_decision == 'NO_TRADE': return 'GATE_REJECTED'
 return 'UNVERIFIED_OR_UNKNOWN_GATE'
def append(p,x):
 # All JSONL artifacts, including candidates and outcomes, use the same
 # per-file lock, strict existing-history validation and event-id idempotency.
 if not ForwardJournalV1(p).append_event(x):
  return False
 return True
def sync_outcomes_to_journal():
  # Idempotently mirror the canonical ledgers without relabelling Shadow rows as Paper.
  journal=BASE/'trade_journal_v2.jsonl'
  known={row.get('event_id') for row in _read_jsonl(journal) if row.get('event_id')}
  for path,kind in ((CAND,'PAPER_CANDIDATE'),(OUT,'PAPER_OUTCOME')):
   for row in _read_jsonl(path):
    if kind=='PAPER_CANDIDATE':
     candidate_id=_candidate_event_id(row)
     event_id=candidate_id
     event_kind='PAPER_CANDIDATE' if row.get('preapproval_paper_eligible') is True else 'SHADOW_CANDIDATE'
     schema='hes_trade_journal_paper_candidate_v1' if event_kind=='PAPER_CANDIDATE' else 'hes_trade_journal_shadow_candidate_v1'
     event={'schema':schema,'event_id':event_id,'candidate_event_id':candidate_id,'observed_at':row.get('observed_at'),'candle_close_time':row.get('candidate_time'),'symbol':row.get('symbol','BTC_USDT'),'timeframe':'15m','direction':row.get('direction'),'decision':event_kind,'entry':row.get('entry'),'stop_loss':row.get('stop_loss'),'take_profit':row.get('take_profit'),'rr':row.get('rr'),'final_gate_decision':row.get('final_gate_decision'),'final_gate_reasons':row.get('final_gate_reasons',[]),'candidate_class':row.get('candidate_class') or classify_decision_class(row.get('direction'),row.get('final_gate_decision')),'block_reason_class':row.get('block_reason_class') or classify_block_reason(row.get('final_gate_decision'),row.get('preapproval_paper_eligible') is True),'preapproval_paper_eligible':row.get('preapproval_paper_eligible') is True,'entry_semantics':row.get('entry_semantics'),'strategy_family_id':row.get('strategy_family_id'),'strategy_family_version':row.get('strategy_family_version'),'strategy_family_activation_state':row.get('strategy_family_activation_state'),'source_hashes':row.get('source_hashes'),'outcome':None,'execution_enabled':False,'orders_placed':False,**{k:row[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in row}}
    else:
     event_id=row.get('event_id') or f"hes-v2-outcome-BTC_USDT-15m-{row.get('candidate_time')}"
     event_kind='PAPER_OUTCOME' if row.get('paper_fill_confirmed') is True else 'SHADOW_OUTCOME'
     schema='hes_trade_journal_paper_outcome_v1' if event_kind=='PAPER_OUTCOME' else 'hes_trade_journal_shadow_outcome_v1'
     event={'schema':schema,'event_id':event_id,'candidate_event_id':row.get('candidate_event_id'),'observed_at':row.get('resolved_at'),'candidate_time':row.get('candidate_time'),'symbol':'BTC_USDT','timeframe':'15m','direction':row.get('direction'),'decision':event_kind,'entry':row.get('entry'),'stop_loss':row.get('stop_loss'),'take_profit':row.get('take_profit'),'outcome':row.get('outcome'),'exit_time':row.get('exit_close_time'),'exit_close':row.get('exit_close'),'exit_price':row.get('exit_price'),'outcome_reason':row.get('reason'),'policy_version':row.get('policy_version',POLICY_VERSION),'preapproval_paper_eligible':row.get('preapproval_paper_eligible') is True,'paper_fill_confirmed':row.get('paper_fill_confirmed') is True,'outcome_class':classify_outcome_class(row.get('outcome'),row.get('final_gate_decision','UNKNOWN'),row.get('paper_fill_confirmed') is True),'outcome_semantics':'PAPER_TRADE_OUTCOME' if event_kind=='PAPER_OUTCOME' else 'COUNTERFACTUAL_RESEARCH_ONLY','block_reason_class':classify_block_reason(row.get('final_gate_decision'),row.get('preapproval_paper_eligible') is True),'outcome_source_semantics':row.get('outcome_semantics'),'cost_model_status':row.get('cost_model_status'),'costs_verified':row.get('costs_verified') is True,'fee_schedule_sha256':row.get('fee_schedule_sha256'),'slippage_evidence_sha256':row.get('slippage_evidence_sha256'),'strategy_family_id':row.get('strategy_family_id'),'strategy_family_version':row.get('strategy_family_version'),'strategy_family_activation_state':row.get('strategy_family_activation_state'),'source_hashes':row.get('source_hashes'),'execution_enabled':False,'orders_placed':False,**{k:row[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in row}}
    if event_id not in known:
     append(journal,event); known.add(event_id)
def _candidate_event_id(row):
 # Stable identity is preferred; legacy rows get a deterministic identity from their candle.
 return str(row.get('candidate_event_id') or row.get('event_id') or
            (f"hes-v2-candidate-{row.get('symbol','BTC_USDT')}-15m-{row.get('candidate_time')}"
             if row.get('candidate_time') is not None else ""))

def _outcome_event_id(candidate_event_id, kind='outcome'):
 if kind not in ('outcome','timeout'): raise ValueError('INVALID_OUTCOME_EVENT_KIND')
 digest=hashlib.sha256(str(candidate_event_id).encode('utf-8')).hexdigest()[:32]
 return f'hes-v2-{kind}-{digest}'

def preapproval_paper_eligibility(proposal, gate_evidence):
 # Research-only paper cohort: all observable structure/confirmation/risk checks must pass,
 # while the final policy-approval gate remains closed. This never authorizes live execution.
 reasons=[]
 family_route=gate_evidence.get('strategy_family_route') if isinstance(gate_evidence,dict) else None
 if not isinstance(family_route,dict):
  reasons.append('FAMILY_ROUTE_EVIDENCE_INVALID')
 else:
  if (not isinstance(family_route.get('family_id'),str) or not family_route.get('family_id')
      or not isinstance(family_route.get('family_version'),str) or not family_route.get('family_version')
      or not isinstance(family_route.get('activation_state'),str) or not family_route.get('activation_state')):
   reasons.append('FAMILY_ROUTE_IDENTITY_INVALID')
  if family_route.get('paper_candidate_generation_authorized') is not True:
   reasons.append('FAMILY_PAPER_SHADOW_NOT_AUTHORIZED')
  if (family_route.get('candidate_generation_authorized') is not False
      or family_route.get('execution_enabled') is not False
      or family_route.get('orders_placed') is not False):
   reasons.append('FAMILY_ROUTE_AUTHORITY_BOUNDARY_NOT_CONFIRMED')
 direction=getattr(proposal,'direction','NONE')
 if getattr(proposal,'decision','NO_TRADE') not in ('LONG','SHORT') or direction not in ('LONG','SHORT'):
  reasons.append('NO_DIRECTIONAL_POLICY_PROPOSAL')
 structure=gate_evidence.get('structure',{}) if isinstance(gate_evidence,dict) else {}
 confirmation=gate_evidence.get('confirmation',{}) if isinstance(gate_evidence,dict) else {}
 risk=gate_evidence.get('risk',{}) if isinstance(gate_evidence,dict) else {}
 if structure.get('status')!='OBSERVED' or structure.get('regime')=='UNKNOWN':
  reasons.append('STRUCTURE_EVIDENCE_NOT_VALID')
 if confirmation.get('state') != ('CONFIRMED_'+direction if direction in ('LONG','SHORT') else 'NO_VALID_DIRECTION'):
  reasons.append('CONFIRMATION_NOT_VALID')
 if risk.get('state')!='RISK_APPROVED':
  reasons.append('RISK_NOT_APPROVED')
 try:
  raw_geometry=(proposal.entry,proposal.stop_loss,proposal.take_profit)
  entry=as_finite_decimal(proposal.entry,allow_string=True)
  stop=as_finite_decimal(proposal.stop_loss,allow_string=True)
  target=as_finite_decimal(proposal.take_profit,allow_string=True)
  if direction=='LONG' and 0<stop<entry<target:
   risk,reward=entry-stop,target-entry
  elif direction=='SHORT' and 0<target<entry<stop:
   risk,reward=stop-entry,entry-target
  else:
   risk,reward=Decimal("0"),Decimal("0")
  representation_tolerance=(Decimal("1e-12") if all(isinstance(value,float) and not isinstance(value,bool) for value in raw_geometry) else Decimal("0"))
  geometry=(risk>0 and reward>0 and ratio_meets_minimum_with_tolerance(
   reward,risk,Decimal("3.0"),representation_tolerance
  ))
 except (TypeError,ValueError,ArithmeticError,OverflowError):
  geometry=False
 if not geometry: reasons.append('RISK_GEOMETRY_INVALID')
 if not isinstance(gate_evidence,dict) or gate_evidence.get('execution_enabled') is not False or gate_evidence.get('orders_placed') is not False:
  reasons.append('PAPER_SAFETY_INVARIANT_NOT_CONFIRMED')
 return {'eligible':not reasons,'status':'PREAPPROVAL_PAPER_ELIGIBLE' if not reasons else 'BLOCKED',
         'reasons':reasons,'final_gate_approval_required':True,
         'execution_enabled':False,'orders_placed':False}

def _epoch_seconds(value):
 if isinstance(value,(int,float)) and not isinstance(value,bool): return int(value)
 if isinstance(value,str):
  try:
   stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
   if stamp.tzinfo is None or stamp.utcoffset() is None: return None
   return int(stamp.astimezone(timezone.utc).timestamp())
  except ValueError: return None
 return None

def _read_jsonl(path):
 source=Path(path)
 if not source.exists() and not has_sealed_segments(source): return []
 return read_jsonl_records(source)

def project_mother_family_candidates(*, journal_path=None, candidates_path=None, baseline_path=None, now=None):
 """Project witnessed Mother family candidates into the existing 15m Paper evaluator ledger.

 This is a research-only projection. It creates no second journal, never changes live
 authority, and keeps preapproval outcomes separate from the official 1m acceptance cohort.
 """
 journal_path=Path(journal_path or BASE/'trade_journal_v2.jsonl')
 candidates_path=Path(candidates_path or CAND)
 now=int(now if now is not None else datetime.now(timezone.utc).timestamp())
 existing={_candidate_event_id(row) for row in _read_jsonl(candidates_path) if _candidate_event_id(row)}
 registrations=load_oos_preregistrations()
 baseline_path=Path(baseline_path or BASE/OOS_BASELINE_LEDGER)
 baseline_events=load_matched_baseline_events(baseline_path)
 projected=[]
 for mother in _read_jsonl(journal_path):
  if mother.get('schema')!='hes_mother_decision_journal_event_v1': continue
  if mother.get('witness_verified') is not True: continue
  if any(mother.get(key) is not False for key in ('execution_enabled','orders_placed','outcomes_inferred')): continue
  gate=mother.get('gate_evidence') if isinstance(mother.get('gate_evidence'),dict) else {}
  lane=gate.get('strategy_family_paper_lane') if isinstance(gate.get('strategy_family_paper_lane'),dict) else {}
  if lane.get('paper_candidate_generation_authorized') is not True: continue
  candidate=lane.get('selected_candidate')
  if not isinstance(candidate,dict): continue
  route=candidate.get('strategy_family_route') if isinstance(candidate.get('strategy_family_route'),dict) else {}
  consensus=candidate.get('regime_consensus') if isinstance(candidate.get('regime_consensus'),dict) else {}
  if candidate.get('paper_candidate_generation_authorized') is not True: continue
  if route.get('paper_candidate_generation_authorized') is not True or route.get('candidate_generation_authorized') is not False: continue
  if route.get('execution_enabled') is not False or route.get('orders_placed') is not False: continue
  if candidate.get('execution_enabled') is not False or candidate.get('orders_placed') is not False: continue
  if candidate.get('decision_authority') is not False or candidate.get('risk_gate_bypass') is not False: continue
  if consensus.get('status')!='ALIGNED': continue
  family_id=route.get('family_id')
  if not family_id or family_id!=candidate.get('parent_family_id'): continue
  candidate_id=candidate.get('event_id')
  if not isinstance(candidate_id,str) or not candidate_id or candidate_id in existing: continue
  candidate_time=_epoch_seconds(candidate.get('candidate_observed_at') or candidate.get('observed_at'))
  if candidate_time is None or candidate_time<=0 or candidate_time>now: continue
  direction=candidate.get('direction')
  if direction not in ('LONG','SHORT'): continue
  entry=candidate.get('reference_price') or candidate.get('entry')
  stop=candidate.get('stop_loss') or candidate.get('stop')
  target=candidate.get('take_profit') or candidate.get('target')
  rr=candidate.get('rr')
  try:
   entry=float(entry); stop=float(stop); target=float(target); rr=float(rr)
   if not all(map(lambda v: v>0 and v< float('inf'),(entry,stop,target,rr))): continue
  except (TypeError,ValueError,OverflowError): continue
  structure={'status':'OBSERVED','regime':consensus.get('structure_regime','UNKNOWN')}
  confirmation=candidate.get('confirmation') if isinstance(candidate.get('confirmation'),dict) else {}
  risk=candidate.get('risk') if isinstance(candidate.get('risk'),dict) else {}
  gate_evidence={'structure':structure,'confirmation':confirmation,'risk':risk,
                 'strategy_family_route':route,'regime_consensus':consensus,
                 'execution_enabled':False,'orders_placed':False}
  proposal=SimpleNamespace(decision=direction,direction=direction,entry=entry,stop_loss=stop,
                           take_profit=target,rr=rr)
  eligibility=preapproval_paper_eligibility(proposal,gate_evidence)
  if candidate.get('status')!='CONFIRMED_RISK_APPROVED_PAPER_ONLY':
   eligibility={**eligibility,'eligible':False,'status':'BLOCKED',
                'reasons':list(dict.fromkeys((*eligibility.get('reasons',[]),'CANDIDATE_NOT_FULLY_CONFIRMED')))}
  if candidate.get('precision_entry_1m_ready') is not True:
   eligibility={**eligibility,'eligible':False,'status':'BLOCKED',
                'reasons':list(dict.fromkeys((*eligibility.get('reasons',[]),'PRECISION_ENTRY_1M_FEED_NOT_READY')))}
  mother_source_hashes=mother.get('source_hashes') if isinstance(mother.get('source_hashes'),dict) else {}
  if len(mother_source_hashes)<3 or any(not isinstance(v,str) or len(v)!=64 for v in mother_source_hashes.values()): continue
  mother_event_id=mother.get('event_id')
  if not isinstance(mother_event_id,str) or not mother_event_id: continue
  mother_event_payload=json.dumps(mother,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
  mother_event_sha256=hashlib.sha256(mother_event_payload.encode('utf-8')).hexdigest()
  record={'schema':'hes_strategy_policy_v2_paper_candidate','candidate_event_id':candidate_id,'event_id':candidate_id,
          'candidate_time':candidate_time,'direction':direction,'entry':entry,'stop_loss':stop,'take_profit':target,'rr':rr,
          'strategy_family_id':family_id,'strategy_family_version':route.get('family_version'),
          'strategy_family_activation_state':route.get('activation_state'),
          'strategy_variant_id':candidate.get('variant_id'),
          'family_candidate_origin':'MOTHER_STRATEGY_FAMILY_PAPER_LANE',
          'mother_event_id':mother_event_id,'mother_event_sha256':mother_event_sha256,
          'mother_source_hashes':mother_source_hashes,
          'evaluation_mode':'PREAPPROVAL_PAPER_ONLY' if eligibility['eligible'] else 'RESEARCH_ONLY_PAPER',
          'preapproval_paper_eligible':eligibility['eligible'],'preapproval_paper_status':eligibility['status'],
          'preapproval_paper_reasons':eligibility['reasons'],'final_gate_decision':mother.get('decision','NO_TRADE'),
          'final_gate_reasons':mother.get('reason_codes',[]),'entry_semantics':candidate.get('entry_semantics'),
          'entry_context':{'entry_semantics':candidate.get('entry_semantics'),
                           'precision_entry_1m_feed_ready':candidate.get('precision_entry_1m_ready') is True,
                           'fill_model':'15M_CLOSED_REFERENCE_NOT_EXECUTION_FILL'},
          'gate_evidence':gate_evidence,'observed_at':mother.get('observed_at'),
          'source':mother.get('source','gateio_public_spot'),'symbol':mother.get('symbol','BTC_USDT'),
          'policy_version':route.get('family_version'),**provenance_fields(),
          'execution_enabled':False,'orders_placed':False,'decision_authority':False,'risk_gate_bypass':False}
  # The release-pinned no-trade baseline is recorded at candidate time.
  # This is counterfactual evidence only; it grants no trade authority.
  baseline_event=baseline_events.get(candidate_id)
  if (
   family_id in ('trend_breakout','range_mean_reversion') and baseline_event is None
   and (family_id == 'trend_breakout' or candidate.get('variant_id') is None)
   and candidate_time <= datetime.now(timezone.utc).timestamp()
  ):
   baseline_event=build_matched_baseline_event(
    candidate_event_id=candidate_id,
    family_id=family_id,
    family_version=route.get('family_version'),
    candidate_time=candidate_time,
    baseline_net_R=0.0,
    baseline_source_sha256=NO_TRADE_BASELINE_SOURCE_SHA256,
    baseline_observed_at=datetime.fromtimestamp(candidate_time,tz=timezone.utc).isoformat(),
    strategy_variant_id=candidate.get('variant_id'),
   )
   append_matched_baseline_event(baseline_path,baseline_event)
   baseline_events[candidate_id]=baseline_event
  if baseline_event is not None:
   record.update({
    'baseline_match_id':baseline_event.get('baseline_match_id'),
    'baseline_observed_at':baseline_event.get('baseline_observed_at'),
    'baseline_net_R':baseline_event.get('baseline_net_R'),
    'baseline_source_sha256':baseline_event.get('baseline_source_sha256'),
    'baseline_policy_id':baseline_event.get('baseline_policy_id'),
    'baseline_evidence_sha256':baseline_event.get('baseline_evidence_sha256'),
    'baseline_evidence_status':'MATCHED',
   })
  record=assign_family_oos_candidate(record,registrations,baseline_events)
  if append(candidates_path,record):
   projected.append(record); existing.add(candidate_id)
 return projected

def reconcile_active_candidates(state):
 """Rebuild missing active Paper candidates from the append-only candidate/outcome ledgers."""
 candidates=_read_jsonl(CAND); outcomes=_read_jsonl(OUT)
 resolved={str(row.get('candidate_event_id')) for row in outcomes if row.get('candidate_event_id')}
 active=state.setdefault('active',[])
 active_ids={_candidate_event_id(row) for row in active if _candidate_event_id(row)}
 recovered=0
 for row in candidates:
  cid=_candidate_event_id(row)
  if not cid or cid in resolved or cid in active_ids: continue
  if row.get('execution_enabled') is not False or row.get('orders_placed') is not False: continue
  if not all(row.get(key) is not None for key in ('candidate_time','direction','entry','stop_loss','take_profit')): continue
  active.append(row); active_ids.add(cid); recovered+=1
 return recovered

def win_rate_target_met(metrics, *, minimum_resolved=100, target_pct=90.0, cohort='eligible'):
 # Contract uses strict >90%; exactly 90% never passes.
 prefix='preapproval_paper' if cohort=='preapproval_paper' else 'eligible'
 return bool(
  int(metrics.get(prefix+'_resolved', 0)) >= minimum_resolved
  and metrics.get(prefix+'_win_rate_pct') is not None
  and float(metrics[prefix+'_win_rate_pct']) > target_pct
  and int(metrics.get('unmatched_outcome_records', 0)) == 0
  and int(metrics.get('ambiguous_legacy_timestamp_matches', 0)) == 0
  and int(metrics.get(prefix+'_unscorable_outcomes', 0)) == 0
 )

def performance_metrics():
 # Stable candidate IDs are authoritative; legacy timestamp matches require uniqueness.
 candidates=_read_jsonl(CAND)
 by_id={_candidate_event_id(row):row for row in candidates if _candidate_event_id(row)}
 by_time={}
 for row in candidates:
  if row.get('candidate_time') is not None:
   by_time.setdefault(str(row.get('candidate_time')),[]).append(row)
 outcomes=_read_jsonl(OUT)
 linked=[]; unmatched=0; ambiguous=0
 for row in outcomes:
  cid=str(row.get('candidate_event_id') or "")
  candidate=by_id.get(cid) if cid else None
  if candidate is None and not cid and row.get('candidate_time') is not None:
   possible=by_time.get(str(row.get('candidate_time')),[])
   if len(possible)==1: candidate=possible[0]
   elif len(possible)>1: ambiguous+=1
  if candidate is None:
   unmatched+=1
   continue
  linked.append((row,candidate))
 approved=[(r,c) for r,c in linked if c.get('final_gate_decision') in ('LONG','SHORT')
           and r.get('paper_fill_confirmed') is True and r.get('performance_eligible') is True]
 preapproval=[(r,c) for r,c in linked if c.get('final_gate_decision') not in ('LONG','SHORT')
              and c.get('preapproval_paper_eligible') is True and r.get('paper_fill_confirmed') is True]
 preapproval_shadow=[(r,c) for r,c in linked if c.get('final_gate_decision') not in ('LONG','SHORT')
                      and c.get('preapproval_paper_eligible') is True and r.get('paper_fill_confirmed') is not True]
 research=[(r,c) for r,c in linked if c.get('preapproval_paper_eligible') is not True
           and r.get('paper_fill_confirmed') is not True]
 fee=slip=0.0
 try:
  fee,slip=paper_cost_assumptions()
 except (OSError,ValueError,KeyError,TypeError):
  fee=slip=0.0
 cost_side=fee+slip
 def score(rows):
  wins=losses=flats=timeouts=unscorable=0
  net_r_values=[]; net_pnl_per_unit_values=[]; net_pnl_usdt_values=[]
  for r,c in rows:
   outcome=str(r.get('outcome','')).lower()
   if outcome not in ('wins','losses','flats','timeouts'): continue
   if outcome=='timeouts': timeouts+=1
   if r.get('paper_fill_confirmed') is True:
    try:
     net=float(r['net_pnl_usdt']); net_r=float(r['net_R'])
     if not math.isfinite(net) or not math.isfinite(net_r): raise ValueError()
    except (KeyError,TypeError,ValueError):
     unscorable+=1
     continue
    net_pnl_usdt_values.append(net)
   else:
    direction=str(r.get('direction') or c.get('direction') or '')
    entry=r.get('entry',c.get('entry')); stop=r.get('stop_loss',c.get('stop_loss'))
    target=r.get('take_profit',c.get('take_profit'))
    exit_price=r.get('exit_price')
    if exit_price is None:
     reason=str(r.get('reason') or '')
     if 'STOP_LOSS' in reason or 'STOP_AND_TARGET' in reason: exit_price=stop
     elif 'TAKE_PROFIT' in reason: exit_price=target
     else: exit_price=r.get('exit_close')
    try:
     entry=float(entry); stop=float(stop); exit_price=float(exit_price)
     if entry<=0 or stop<=0 or exit_price<=0 or direction not in ('LONG','SHORT'): raise ValueError()
    except (TypeError,ValueError):
     unscorable+=1
     continue
    gross=(exit_price-entry) if direction=='LONG' else (entry-exit_price)
    net=gross-(entry+exit_price)*cost_side
    risk=abs(entry-stop)
    net_r=net/risk if risk>0 else None
    net_pnl_per_unit_values.append(net)
   if net_r is not None: net_r_values.append(net_r)
   if net>0: wins+=1
   elif net<0: losses+=1
   else: flats+=1
  resolved=wins+losses+flats
  return {'wins':wins,'losses':losses,'timeouts':timeouts,'flats':flats,
          'resolved':resolved,'win_rate_pct':round(100*wins/resolved,2) if resolved else None,
          'decisive_win_rate_pct':round(100*wins/(wins+losses),2) if wins+losses else None,
          'net_R_sum_assumption_based':round(sum(net_r_values),6) if net_r_values else None,
          'net_pnl_per_unit_sum_assumption_based':round(sum(net_pnl_per_unit_values),6) if net_pnl_per_unit_values else None,
          'net_pnl_usdt_sum_assumption_based':round(sum(net_pnl_usdt_values),6) if net_pnl_usdt_values else None,
          'unscorable_outcomes':unscorable}
 e=score(approved); pp=score(preapproval); pps=score(preapproval_shadow); r=score(research)
 return {'eligible_wins':e['wins'],'eligible_losses':e['losses'],'eligible_timeouts':e['timeouts'],
         'eligible_flats':e['flats'],'eligible_resolved':e['resolved'],
         'eligible_win_rate_pct':e['win_rate_pct'],'eligible_decisive_win_rate_pct':e['decisive_win_rate_pct'],
         'eligible_net_R_sum_assumption_based':e['net_R_sum_assumption_based'],
         'eligible_net_pnl_per_unit_sum_assumption_based':e['net_pnl_per_unit_sum_assumption_based'],
         'eligible_net_pnl_usdt_sum_assumption_based':e['net_pnl_usdt_sum_assumption_based'],
         'eligible_unscorable_outcomes':e['unscorable_outcomes'],
         'preapproval_paper_outcomes':len(preapproval),'preapproval_paper_wins':pp['wins'],
         'preapproval_paper_losses':pp['losses'],'preapproval_paper_timeouts':pp['timeouts'],
         'preapproval_paper_flats':pp['flats'],'preapproval_paper_resolved':pp['resolved'],
         'preapproval_paper_win_rate_pct':pp['win_rate_pct'],
         'preapproval_paper_decisive_win_rate_pct':pp['decisive_win_rate_pct'],
         'preapproval_paper_net_R_sum_assumption_based':pp['net_R_sum_assumption_based'],
         'preapproval_paper_net_pnl_usdt_sum_assumption_based':pp['net_pnl_usdt_sum_assumption_based'],
         'preapproval_paper_unscorable_outcomes':pp['unscorable_outcomes'],
         'preapproval_shadow_outcomes':len(preapproval_shadow),
         'preapproval_shadow_wins':pps['wins'],'preapproval_shadow_losses':pps['losses'],
         'preapproval_shadow_timeouts':pps['timeouts'],'preapproval_shadow_flats':pps['flats'],
         'preapproval_shadow_resolved':pps['resolved'],
         'preapproval_shadow_win_rate_pct':pps['win_rate_pct'],
         'preapproval_shadow_outcome_semantics':'SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL',
         'paper_fill_confirmed_outcomes':sum(r.get('paper_fill_confirmed') is True for r,c in linked),
         'research_only_wins':r['wins'],'research_only_losses':r['losses'],
         'research_only_timeouts':r['timeouts'],'research_only_flats':r['flats'],
         'research_only_resolved':r['resolved'],'research_only_win_rate_pct':r['win_rate_pct'],
         'research_only_net_R_sum_assumption_based':r['net_R_sum_assumption_based'],
         'excluded_rejected_outcomes':len(research),'outcome_records':len(outcomes),
         'candidate_records':len(candidates),
         'preapproval_paper_candidate_records':sum(c.get('preapproval_paper_eligible') is True for c in candidates),
         'linked_outcome_records':len(linked),'unmatched_outcome_records':unmatched,
         'ambiguous_legacy_timestamp_matches':ambiguous,
         'cost_model':{'status':'ASSUMPTION_BASED' if cost_side>0 else 'UNAVAILABLE',
                       'fee_fraction_per_side':fee,'slippage_fraction_per_side':slip,
                       'cost_fraction_per_side':cost_side,
                       'note':'Conservative simulation assumptions only; not verified exchange/account costs.'}}

def sync_paper_ledger_outcomes_to_canonical():
 global PAPER_OUTCOME_PROJECTION
 try:
  config_path=paper_lifecycle_config_path()
  config=json.loads(config_path.read_text(encoding='utf-8'))
  bridge=config.get('paper_lifecycle_bridge',{})
  if not isinstance(bridge,dict) or bridge.get('enabled') is not True:
   PAPER_OUTCOME_PROJECTION={"status":"DISABLED","projected_records":0,"new_records_appended":0,"execution_enabled":False,"orders_placed":False}
   return PAPER_OUTCOME_PROJECTION
  watermark=bridge.get('activation_watermark_epoch')
  ledger_path=BASE/'paper_positions.jsonl'
  # Never create, follow or replace the operator-preinitialized Paper ledger.
  if ledger_path.is_symlink() or not ledger_path.is_file():
   raise ValueError("PAPER_LEDGER_MISSING_OR_UNSAFE")
  scope=config.get('scope')
  if not isinstance(scope,dict):
   raise ValueError("PAPER_SCOPE_INVALID")
  ledger=PaperPositionLedgerV1(ledger_path)
  snapshot=ledger.replay(
   initial_equity=config.get('initial_simulated_equity_usdt'),
   mark_prices={},require_marks=False,
  )
  if snapshot.status!='VERIFIED':
   raise ValueError("PAPER_LEDGER_REPLAY_NOT_VERIFIED")
  candidates=read_jsonl_records(CAND) if CAND.exists() or has_sealed_segments(CAND) else []
  entries=read_jsonl_entries(ledger_path)
  run_manifest_rows=read_jsonl_records(RUN_MANIFEST) if RUN_MANIFEST.exists() or has_sealed_segments(RUN_MANIFEST) else []
  run_manifest_roots={}
  release_base=CODE_ROOT.parent.resolve()
  for row in run_manifest_rows:
   if not isinstance(row,dict) or not isinstance(row.get('code_release_id'),str):
    continue
   release_id=row['code_release_id']
   release_root=CODE_ROOT if CODE_ROOT.name==release_id else release_base/release_id
   try:
    resolved_root=release_root.resolve(strict=True)
    if (not release_root.is_symlink() and resolved_root.is_dir()
        and resolved_root.is_relative_to(release_base)):
     run_manifest_roots[release_id]=resolved_root
   except (OSError,RuntimeError):
    continue
  records=project_closed_paper_positions(
   ledger_entries=entries,
   candidate_rows=candidates,
   activation_watermark_epoch=watermark,
   expected_source=scope.get('source'),
   expected_symbol=scope.get('symbol'),
   expected_timeframe=scope.get('timeframe'),
   fee_fraction_per_side=config.get('fee_fraction_per_side'),
   slippage_fraction_per_side=config.get('slippage_fraction_per_side'),
   cost_model_evidence=config.get('cost_model_evidence'),
   run_manifest_rows=run_manifest_rows,
   run_manifest_roots=run_manifest_roots,
   expected_execution_venue=config.get('execution_venue'),
   expected_market_type=config.get('market_type'),
  )
  # Preflight the full batch before the first append; event IDs are deterministic.
  existing={row.get('event_id'):row for row in _read_jsonl(OUT) if row.get('event_id')}
  for row in records:
   previous=existing.get(row.get('event_id'))
   if previous is not None and json.dumps(previous,sort_keys=True,separators=(',',':')) != json.dumps(row,sort_keys=True,separators=(',',':')):
    raise ValueError("PAPER_OUTCOME_EVENT_ID_CONTENT_CONFLICT")
  appended=0
  for row in records:
   if append(OUT,row):
    appended+=1
  if records:
   sync_outcomes_to_journal()
  PAPER_OUTCOME_PROJECTION={
   "status":"VERIFIED",
   "ledger_event_count":snapshot.event_count,
   "projected_records":len(records),
   "new_records_appended":appended,
   "costs_verified":all(row.get('costs_verified') is True for row in records) if records else False,
   "execution_enabled":False,"orders_placed":False,
  }
 except (OSError,ValueError,TypeError,KeyError,ArithmeticError) as exc:
  PAPER_OUTCOME_PROJECTION={
   "status":"BLOCKED",
   "reason_codes":[str(exc)[:160] or type(exc).__name__],
   "projected_records":0,"new_records_appended":0,
   "execution_enabled":False,"orders_placed":False,
  }
 return PAPER_OUTCOME_PROJECTION


def run_active_paper_lifecycle_runtime(*, bars, observed_at):
 """Run the opt-in Paper bridge, then project only verified Paper ledger closes."""
 result=run_paper_lifecycle_runtime(
  candidates_path=CAND,
  ledger_path=BASE/'paper_positions.jsonl',
  config_path=paper_lifecycle_config_path(),
  bars=bars,
  observed_at=observed_at,
  freshness_reference_at=datetime.now(timezone.utc),
 )
 sync_paper_ledger_outcomes_to_canonical()
 return result

def main():
 try: st=json.loads(STATE.read_text())
 except Exception: st={'last_seen':None,'active':[],'wins':0,'losses':0,'timeouts':0,'ambiguous_losses':0}
 initialize_run_provenance()
 sync_strategy_family_result_journals(candidates_path=CAND,outcomes_path=OUT,output_dir=BASE,report_path=BASE/'strategy_family_results_report_v1.json')
 print('EVALUATOR_STARTED '+POLICY_VERSION,flush=True)
 while True:
  try:
   src=load_market_input(root=ROOT);frames=src['timeframes'];bars=frames['15m'];now=int(bars[-1]['close_time'])
   project_mother_family_candidates(now=now)
   reconcile_active_candidates(st)
   sync_outcomes_to_journal()
   paper_runtime = run_active_paper_lifecycle_runtime(
    bars=bars,
    observed_at=now,
   )
   pending=[]
   for t in st['active']:
    done=False
    for b in bars:
     ct=int(b['close_time'])
     if ct<=t['candidate_time']:continue
     hi=float(b['high']);lo=float(b['low']);islong=t['direction']=='LONG'
     sl=lo<=t['stop_loss'] if islong else hi>=t['stop_loss']
     tp=hi>=t['take_profit'] if islong else lo<=t['take_profit']
     if sl or tp:
      outcome='losses' if sl else 'wins'; reason='STOP_AND_TARGET_SAME_CANDLE_CONSERVATIVE_LOSS' if sl and tp else 'STOP_LOSS' if sl else 'TAKE_PROFIT'
      st[outcome]+=1
      if sl and tp:st['ambiguous_losses']+=1
      closed_at=datetime.now(timezone.utc).isoformat()
      candidate_event_id=t.get('candidate_event_id') or f"hes-v2-candidate-{src['symbol'] if 'src' in locals() else 'BTC_USDT'}-15m-{t['candidate_time']}"
      exit_price=float(t['stop_loss']) if sl else float(t['take_profit'])
      outcome_event_id=_outcome_event_id(candidate_event_id,'outcome')
      outcome_record={'schema':'hes_strategy_policy_v2_paper_outcome','event_id':outcome_event_id,'candidate_event_id':candidate_event_id,'preapproval_paper_eligible':bool(t.get('preapproval_paper_eligible',False)),'policy_version':t.get('policy_version',POLICY_VERSION),'candidate_time':t['candidate_time'],'direction':t['direction'],'final_gate_decision':t.get('final_gate_decision','UNKNOWN'),'performance_eligible':False,'paper_fill_confirmed':False,'outcome_class':classify_outcome_class(outcome,t.get('final_gate_decision','UNKNOWN'),False),'block_reason_class':classify_block_reason(t.get('final_gate_decision','UNKNOWN'),t.get('preapproval_paper_eligible') is True),'outcome_semantics':'SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL','cost_model_status':'UNVERIFIED','costs_verified':False,'fee_schedule_sha256':None,'slippage_evidence_sha256':None,'training_label_eligible':False,'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'entry_semantics':t.get('entry_semantics'),'entry':t['entry'],'stop_loss':t['stop_loss'],'take_profit':t['take_profit'],'outcome':outcome,'exit_close_time':ct,'exit_close':float(b['close']),'exit_price':exit_price,'reason':reason,'resolved_at':closed_at,'source_hashes':t.get('source_hashes'),**{k:t[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in t},'execution_enabled':False,'orders_placed':False}
      append(OUT,outcome_record)
      append(BASE/'trade_journal_v2.jsonl',{'schema':'hes_trade_journal_shadow_outcome_v1','event_id':outcome_record['event_id'],'observed_at':closed_at,'symbol':'BTC_USDT','timeframe':'15m','direction':t['direction'],'decision':'SHADOW_OUTCOME','outcome_class':outcome_record['outcome_class'],'block_reason_class':outcome_record['block_reason_class'],'candidate_time':t['candidate_time'],'candidate_event_id':candidate_event_id,'entry':t['entry'],'stop_loss':t['stop_loss'],'take_profit':t['take_profit'],'outcome':outcome,'exit_time':ct,'exit_close':float(b['close']),'outcome_reason':reason,'policy_version':POLICY_VERSION,'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'paper_fill_confirmed':False,'outcome_semantics':'SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL','cost_model_status':'UNVERIFIED','costs_verified':False,'training_label_eligible':False,**{k:t[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in t},'execution_enabled':False,'orders_placed':False})
      done=True;break
     if ct-t['candidate_time']>=MAX_SECONDS:
      st['timeouts']+=1
      closed_at=datetime.now(timezone.utc).isoformat()
      candidate_event_id=t.get('candidate_event_id') or f"hes-v2-candidate-{src['symbol']}-15m-{t['candidate_time']}"
      timeout_event_id=_outcome_event_id(candidate_event_id,'timeout')
      outcome_record={'schema':'hes_strategy_policy_v2_paper_outcome','event_id':timeout_event_id,'candidate_event_id':candidate_event_id,'preapproval_paper_eligible':bool(t.get('preapproval_paper_eligible',False)),'policy_version':t.get('policy_version',POLICY_VERSION),'candidate_time':t['candidate_time'],'direction':t['direction'],'final_gate_decision':t.get('final_gate_decision','UNKNOWN'),'performance_eligible':False,'paper_fill_confirmed':False,'outcome_class':classify_outcome_class(outcome,t.get('final_gate_decision','UNKNOWN'),False),'block_reason_class':classify_block_reason(t.get('final_gate_decision','UNKNOWN'),t.get('preapproval_paper_eligible') is True),'outcome_semantics':'SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL','cost_model_status':'UNVERIFIED','costs_verified':False,'fee_schedule_sha256':None,'slippage_evidence_sha256':None,'training_label_eligible':False,'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'entry_semantics':t.get('entry_semantics'),'outcome':'timeouts','exit_close_time':ct,'exit_close':float(b['close']),'exit_price':float(b['close']),'reason':'MAX_HOLD_24H','resolved_at':closed_at,'source_hashes':t.get('source_hashes'),**{k:t[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in t},'execution_enabled':False,'orders_placed':False}
      append(OUT,outcome_record)
      append(BASE/'trade_journal_v2.jsonl',{'schema':'hes_trade_journal_shadow_outcome_v1','event_id':outcome_record['event_id'],'observed_at':closed_at,'symbol':'BTC_USDT','timeframe':'15m','direction':t['direction'],'decision':'SHADOW_OUTCOME','outcome_class':outcome_record['outcome_class'],'block_reason_class':outcome_record['block_reason_class'],'candidate_time':t['candidate_time'],'candidate_event_id':candidate_event_id,'entry':t['entry'],'stop_loss':t['stop_loss'],'take_profit':t['take_profit'],'outcome':'timeouts','exit_time':ct,'exit_price':float(b['close']),'exit_close':float(b['close']),'outcome_reason':'MAX_HOLD_24H','policy_version':POLICY_VERSION,'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'paper_fill_confirmed':False,'outcome_semantics':'SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL','cost_model_status':'UNVERIFIED','costs_verified':False,'training_label_eligible':False,**{k:t[k] for k in (*PROVENANCE_FIELDS,*OOS_FIELDS) if k in t},'execution_enabled':False,'orders_placed':False})
      done=True;break
    if not done:pending.append(t)
   st['active']=pending
   gate_evidence=None
   if REPORT.exists():
    try: gate_evidence=json.loads(REPORT.read_text()).get('latest_gate_evidence')
    except Exception: gate_evidence=None
   new_candle = now != st.get('last_seen')
   feats={tf:snapshot(tf,rows) for tf,rows in frames.items()}
   try: paper_fee,paper_slippage=paper_cost_assumptions()
   except (OSError,ValueError,KeyError,TypeError): paper_fee,paper_slippage=math.nan,0.0
   proposal=evaluate(feats,fee_fraction_per_side=paper_fee,slippage_fraction_per_side=paper_slippage)
   gate_evidence=evaluate_gate_evidence(
    proposal=proposal,rows_15m=frames['15m'],frames=frames,
    source=src['source'],symbol=src['symbol'],observed_at=now,
    paper_portfolio_check=paper_runtime.portfolio_check,
   )
   market_data_provenance=build_market_data_batch_provenance(src)
   gate_evidence['market_data_provenance']=market_data_provenance
   gate_evidence['strategy_run_provenance']=provenance_fields()
   d=enforce_final_gates(proposal,gate_evidence)
   preapproval={'eligible':False,'status':'BLOCKED','reasons':['NO_DIRECTIONAL_15M_PROPOSAL'],'final_gate_approval_required':True,'execution_enabled':False,'orders_placed':False}
   entry_context=None
   if proposal.decision in ('LONG','SHORT') and proposal.entry is not None:
    preapproval=preapproval_paper_eligibility(proposal,gate_evidence)
    if preapproval['eligible']:
     try:
      entry_context=build_entry_context(source=src['source'],symbol=src['symbol'],candidate_time=now,policy_version=POLICY_VERSION,direction=proposal.direction,entry=proposal.entry,stop=proposal.stop_loss,target=proposal.take_profit,gate_evidence=gate_evidence)
      gate_evidence['entry_context']=entry_context
     except (TypeError,ValueError) as context_error:
      preapproval={'eligible':False,'status':'BLOCKED','reasons':['ENTRY_CONTEXT_BUILD_FAILED:'+str(context_error)[:120]],'final_gate_approval_required':True,'execution_enabled':False,'orders_placed':False}
   if new_candle:
    # Append every closed-candle decision to the validated immutable trade journal.
    # A proposal is not an approved trade: operational gate decision is what is journaled.
    record={
     'event_id':f"hes-v2-{src['symbol']}-15m-{now}",
     'observed_at':datetime.now(timezone.utc).isoformat(),
     'symbol':src['symbol'],'timeframe':'15m','market_regime':gate_evidence['structure']['regime'],
     'direction':d.decision if d.decision in ('LONG','SHORT') else 'NONE',
     'signal_state':proposal.decision,'confirmation_state':gate_evidence['confirmation']['state'],'risk_state':gate_evidence['risk']['state'],
     'decision':d.decision,'decision_class':classify_decision_class(proposal.decision,d.decision),'entry':proposal.entry if d.decision in ('LONG','SHORT') else None,
     'stop_loss':proposal.stop_loss if d.decision in ('LONG','SHORT') else None,
     'take_profit':proposal.take_profit if d.decision in ('LONG','SHORT') else None,
     'rr':proposal.rr if d.decision in ('LONG','SHORT') else None,'net_rr_after_assumed_costs':proposal.net_rr_after_assumed_costs if d.decision in ('LONG','SHORT') else None,
     'quality_score':proposal.quality_score,
     'no_trade_reason':'|'.join(d.reasons) if d.decision=='NO_TRADE' else None,
     'outcome':None,'closed_at':None,'evidence_source':src['source'],
     'policy_version':POLICY_VERSION,'strategy_family_route':gate_evidence.get('strategy_family_route'),
     'strategy_family_id':(gate_evidence.get('strategy_family_route') or {}).get('family_id'),
     'strategy_family_version':(gate_evidence.get('strategy_family_route') or {}).get('family_version'),
     'strategy_family_activation_state':(gate_evidence.get('strategy_family_route') or {}).get('activation_state'),
     'strategy_family_context':gate_evidence.get('strategy_family_context'),
     'strategy_family_context_status':gate_evidence.get('strategy_family_context_status'),
     'proposal_decision':proposal.decision,
     'proposal_direction':proposal.direction,'proposal_entry':proposal.entry,
     'proposal_stop_loss':proposal.stop_loss,'proposal_take_profit':proposal.take_profit,
     'proposal_rr':proposal.rr,'net_rr_after_assumed_costs':proposal.net_rr_after_assumed_costs,'proposal_reasons':list(proposal.reasons),
     'gate_reasons':list(d.reasons),'gate_evidence':gate_evidence,**provenance_fields(),'market_structure_state':gate_evidence['structure']['regime'],'confirmation_state':gate_evidence['confirmation']['state'],'risk_state':gate_evidence['risk']['state'],'execution_enabled':False,'orders_placed':False
    }
    try: JOURNAL.append_decision(record)
    except ValueError as e:
     if str(e)!='duplicate event_id': raise
    # Research-only scoring of the locked candidate, separate from operational approval.
    # Final gate remains fail-closed; this path records hypothetical outcomes only.
    if proposal.decision in ('LONG','SHORT') and proposal.entry is not None:
     candidate_event_id=f"hes-v2-candidate-{src['symbol']}-15m-{now}"
     family_route=gate_evidence.get('strategy_family_route') or {}
     t={'candidate_time':now,'candidate_event_id':candidate_event_id,'strategy_variant_id':'strategy_v2_cost_adjusted' if family_route.get('family_id')=='trend_breakout' else None,'strategy_family_id':family_route.get('family_id'),'strategy_family_version':family_route.get('family_version'),'strategy_family_activation_state':family_route.get('activation_state'),'direction':proposal.direction,'entry':proposal.entry,'stop_loss':proposal.stop_loss,'take_profit':proposal.take_profit,'rr':proposal.rr,'net_rr_after_assumed_costs':proposal.net_rr_after_assumed_costs,'final_gate_decision':d.decision,'final_gate_reasons':list(d.reasons),'candidate_class':classify_decision_class(proposal.decision,d.decision),'block_reason_class':classify_block_reason(d.decision,preapproval['eligible']),'preapproval_paper_eligible':preapproval['eligible'],'preapproval_paper_status':preapproval['status'],'preapproval_paper_reasons':preapproval['reasons'],**provenance_fields()}
     candidate_observed_at=datetime.now(timezone.utc).isoformat()
     candidate_record={'schema':'hes_strategy_policy_v2_paper_candidate','candidate_event_id':candidate_event_id,'event_id':candidate_event_id,'evaluation_mode':'PREAPPROVAL_PAPER_ONLY','preapproval_paper_eligible':preapproval['eligible'],'preapproval_paper_status':preapproval['status'],'preapproval_paper_reasons':preapproval['reasons'],'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'entry_context':entry_context,'gate_evidence':gate_evidence,'final_gate_decision':d.decision,'final_gate_reasons':list(d.reasons),**t,'policy_version':POLICY_VERSION,'observed_at':candidate_observed_at,'source':src['source'],'symbol':src['symbol'],**provenance_fields(),'execution_enabled':False,'orders_placed':False}
     candidate_record=assign_family_oos_candidate(candidate_record,load_oos_preregistrations(),load_matched_baseline_events(BASE/OOS_BASELINE_LEDGER))
     for key in OOS_FIELDS:
      if key in candidate_record:t[key]=candidate_record[key]
     st['active'].append(t);append(CAND,candidate_record)
     append(BASE/'trade_journal_v2.jsonl',{'schema':'hes_trade_journal_paper_candidate_v1' if preapproval['eligible'] else 'hes_trade_journal_shadow_candidate_v1','event_id':candidate_event_id,'candidate_event_id':candidate_event_id,'observed_at':datetime.now(timezone.utc).isoformat(),'candle_close_time':now,'symbol':src['symbol'],'timeframe':'15m','direction':proposal.direction,'decision':'PAPER_CANDIDATE' if preapproval['eligible'] else 'SHADOW_CANDIDATE','candidate_class':classify_decision_class(proposal.decision,d.decision),'block_reason_class':classify_block_reason(d.decision,preapproval['eligible']),'entry':proposal.entry,'stop_loss':proposal.stop_loss,'take_profit':proposal.take_profit,'rr':proposal.rr,'quality_score':proposal.quality_score,'proposal_reasons':list(proposal.reasons),'final_gate_decision':d.decision,'final_gate_reasons':list(d.reasons),'preapproval_paper_eligible':preapproval['eligible'],'preapproval_paper_status':preapproval['status'],'preapproval_paper_reasons':preapproval['reasons'],'strategy_family_id':t.get('strategy_family_id'),'strategy_family_version':t.get('strategy_family_version'),'strategy_family_activation_state':t.get('strategy_family_activation_state'),'entry_context':entry_context,'gate_evidence':gate_evidence,'outcome':None,'closed_at':None,**provenance_fields(),**{k:t[k] for k in OOS_FIELDS if k in t},'execution_enabled':False,'orders_placed':False})
    st['last_seen']=now
   resolved=st['wins']+st['losses'];wr=round(100*st['wins']/resolved,2) if resolved else None
   pm=performance_metrics()
   # Official performance is derived only from the append-only 1m precision ledger.
   # The 15m preapproval journal remains a separate diagnostic cohort.
   acceptance=evaluate_acceptance(root=CODE_ROOT,data_root=DATA_ROOT,metrics=pm,candidates=[],independent_oos=None)
   family_results=sync_strategy_family_result_journals(candidates_path=CAND,outcomes_path=OUT,output_dir=BASE,report_path=BASE/'strategy_family_results_report_v1.json',baseline_events_path=BASE/OOS_BASELINE_LEDGER)
   report={'schema':'hes_strategy_policy_v2_forward_evaluation','policy_version':POLICY_VERSION,**provenance_fields(),'updated_at':datetime.now(timezone.utc).isoformat(),'source':src['source'],'symbol':src['symbol'],'closed_15m_candle_time':now,'active_candidates':len(st['active']),'wins':pm['eligible_wins'],'losses':pm['eligible_losses'],'timeouts':pm['eligible_timeouts'],'ambiguous_losses':st['ambiguous_losses'],'resolved_win_rate_pct':pm['eligible_win_rate_pct'],'performance_metrics':pm,'strategy_family_results':family_results,'research_only_raw_wins':st['wins'],'research_only_raw_losses':st['losses'],'final_gate_version':'hes-strategy-policy-final-gate-v1.0.0','gate_pipeline_version':PIPELINE_VERSION,'market_data_provenance':market_data_provenance,'latest_gate_evidence':gate_evidence,'paper_lifecycle_runtime':paper_runtime.as_dict(),'directional_candidates_blocked_until_gates_approved':True,'target_win_rate_pct':acceptance['target_win_rate_pct'],'target_met':acceptance['status']=='PASS','precision_entry_paper_target_met':acceptance['status']=='PASS','minimum_resolved_trades_for_target_claim':acceptance['minimum_resolved_closed_trades'],'target_policy_status':acceptance['status'],'paper_performance_scope':acceptance['performance_cohort'],'signal_quality_acceptance':acceptance,'execution_enabled':False,'orders_placed':False,'caveat':'Acceptance contract is enforced fail-closed. Official paper acceptance uses only the append-only 1m precision-entry READY ledger: strictly >90% over at least 100 resolved closed trades, <=3 actionable entries per UTC day (cap, never quota), clean event/candidate/outcome linkage, verified fees/slippage, and independent out-of-sample evidence. 15m preapproval and research-only cohorts are baseline diagnostics only. Official final-gate approval remains separate; no live trading.'}
   STATE.write_text(json.dumps(st,indent=2)+'\n');REPORT.write_text(json.dumps(report,indent=2)+'\n')
   print(json.dumps({'candle':now,'active':len(st['active']),'wins':st['wins'],'losses':st['losses'],'timeouts':st['timeouts'],'win_rate_pct':wr,'decision':d.decision if new_candle else 'TRACKING','gate_version':d.gate_version} if new_candle else {'candle':now,'active':len(st['active']),'wins':st['wins'],'losses':st['losses'],'timeouts':st['timeouts'],'win_rate_pct':wr,'decision':'TRACKING'}),flush=True)
  except Exception as e:print(json.dumps({'error':type(e).__name__+':'+str(e)[:180],'decision':'NO_TRADE','execution_enabled':False}),flush=True)
  time.sleep(30)
if __name__=='__main__':main()