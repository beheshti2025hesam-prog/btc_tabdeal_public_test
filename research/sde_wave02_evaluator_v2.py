from __future__ import annotations
import argparse, hashlib, importlib.util, json, math, random, statistics, sys
from collections import Counter, defaultdict
from research.sde_source_event_order_v1 import SourceEventOrderList, normalize_source_trace_events
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "reports/research/SDE_WAVE_02_HYPOTHESIS_REGISTRY_V1_2026-12-20.json"
DATA = Path("/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1/BTC_USDT_4h.jsonl")
EVALUATOR = ROOT / "deps/historical-evaluator/research/historical_candidate_eval_v1.py"
POLICY = ROOT / "research/sde_causal_regime_labeler_v2.py"
OUT = ROOT / "evidence/sde_wave02_v2"
MANIFEST_SHA = "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
POLICY_SHA = "fd7bb65c5264d6739b7ced53b80833a0b86b92568be65f324f1d7191937ebcb4"
EVALUATOR_SHA = "d7792b72dff72090e406def09c1f13da8366b4542c8877460ce958da296c4e4c"
TF = 14400
AUTH = {"research_only": True, "decision_authority": False, "candidate_generation_authorized": False,
        "risk_gate_bypass": False, "paper_activation": False, "execution_enabled": False, "orders_placed": False}
HYP = {
 "BULL-VOLATILITY-01": ("BULL", "LONG", 24, "docs/research/BULL_VOLATILITY_01_PREREG_V1_2026-12-20.md"),
 "BEAR-VOLATILITY-01": ("BEAR", "SHORT", 24, "docs/research/BEAR_VOLATILITY_01_PREREG_V1_2026-12-20.md"),
 "RANGE-VOLUME-PROFILE-01": ("RANGE", "BOTH", 12, "docs/research/RANGE_VOLUME_PROFILE_01_PREREG_V1_2026-12-20.md"),
}
COSTS = {"20bps":{"fee_bps_per_side":10.0,"slippage_bps_per_side":0.0},
 "30bps":{"fee_bps_per_side":10.0,"slippage_bps_per_side":5.0},
 "32bps_primary_unverified":{"fee_bps_per_side":11.0,"slippage_bps_per_side":5.0},
 "40bps":{"fee_bps_per_side":10.0,"slippage_bps_per_side":10.0},
 "50bps":{"fee_bps_per_side":15.0,"slippage_bps_per_side":10.0}}

def digest(b): return hashlib.sha256(b).hexdigest()

TRACE_SCHEMA = "hes_sde_wave02_predicate_trace_v1"
TRACE_VERSION = "SDE-WAVE02-PREDICATE-TRACE-v1"


def trace_predicate(trace_out, *, check_id, passed, reason_code, source_function,
                    evaluated_at, evidence, provenance="STRATEGY_LOCAL_CHECK",
                    decision_index=None, evaluation_index=None):
 if trace_out is None: return bool(passed)
 if not isinstance(trace_out, list): raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
 evidence_sha = digest(json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=True).encode("utf-8"))
 row = {"schema":TRACE_SCHEMA,"trace_version":TRACE_VERSION,"provenance":provenance,
        "check_id":check_id,"check_version":"v1","evaluation_order":len(trace_out),
        "result":"PASS" if passed else "FAIL","reason_code":None if passed else reason_code,
        "evaluated_at":int(evaluated_at),"input_evidence_sha256":evidence_sha,
        "source_function":source_function,"source_version":"SDE-WAVE02-v2"}
 if decision_index is not None: row["decision_index"]=int(decision_index)
 if evaluation_index is not None: row["evaluation_index"]=int(evaluation_index)
 trace_out.append(row)
 return bool(passed)
def trace_loop_boundary(trace_out, *, loop_id, check_id, marker, source_function, evaluated_at,
                        iteration_indexes=None, decision_index=None):
 """Record actual source loop boundaries; this is control-flow evidence, not a gate predicate."""
 if trace_out is None: return
 if not isinstance(trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if marker not in {"START","END"}: raise ValueError("SDE_CONTROL_TRACE_MARKER_INVALID")
 evidence={"loop_id":loop_id,"check_id":check_id,"marker":marker}
 if marker=="END":
  if not isinstance(iteration_indexes,list): raise ValueError("SDE_CONTROL_TRACE_INDEXES_REQUIRED")
  evidence["iteration_indexes"]=list(iteration_indexes)
 row={"schema":"hes_sde_wave02_control_flow_v1","event_type":"LOOP_BOUNDARY",
  "event_ordinal":len(trace_out),"event_id":digest(json.dumps({"source_function":source_function,
  "evaluated_at":int(evaluated_at),**evidence},sort_keys=True,separators=(",",":")).encode())[:24],
  "provenance_namespace":"STRATEGY_LOCAL_CHECK","check_id":check_id,"check_version":"v1",
  "source_function":source_function,"source_version":"SDE-WAVE02-v2",
  "trace_contract_version":TRACE_VERSION,"evaluated_at":int(evaluated_at),
  "loop_id":loop_id,"marker":marker,
  "input_evidence_sha256":digest(json.dumps(evidence,sort_keys=True,separators=(",",":")).encode())}
 if decision_index is not None: row["decision_index"]=int(decision_index)
 if marker=="END":
  row["declared_iteration_count"]=len(iteration_indexes)
  row["iteration_indexes"]=list(iteration_indexes)
 trace_out.append(row)


def trace_branch_decision(control_trace_out, *, branch_id, source_function,
                          controller_identity=None, controller_result=None,
                          controller_witnesses=None, selected, evaluated_at,
                          decision_index):
 if control_trace_out is None: return
 if not isinstance(control_trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if (controller_witnesses is None) == (controller_identity is None):
  raise ValueError("SDE_BRANCH_CONTROLLER_SHAPE_INVALID")
 if controller_witnesses is not None:
  witnesses=[{"identity":dict(row["identity"]),"result":row["result"]} for row in controller_witnesses]
  if not witnesses or any(row["result"] not in {"PASS","FAIL"} for row in witnesses):
   raise ValueError("SDE_BRANCH_CONTROLLER_WITNESSES_INVALID")
  payload={"controller_witnesses":witnesses}
 else:
  if controller_result not in {"PASS","FAIL"}: raise ValueError("SDE_BRANCH_CONTROLLER_RESULT_INVALID")
  payload={"controller_identity":dict(controller_identity),"controller_result":controller_result}
 evidence={"branch_id":branch_id,**payload,"selected":bool(selected),"decision_index":int(decision_index)}
 evidence_sha=digest(json.dumps(evidence,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))
 control_trace_out.append({
  "schema":"hes_sde_wave02_control_flow_v1","event_type":"BRANCH_DECIDED",
  "event_ordinal":len(control_trace_out),
  "event_id":digest(json.dumps({"source_version":"SDE-WAVE02-v2","evaluated_at":int(evaluated_at),**evidence},
   sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))[:24],
  "provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":source_function,
  "source_version":"SDE-WAVE02-v2","trace_contract_version":TRACE_VERSION,
  "evaluated_at":int(evaluated_at),"decision_index":int(decision_index),
  **evidence,"input_evidence_sha256":evidence_sha})



def trace_applicability_decision(control_trace_out, *, check_id, source_function,
                                 controller_identity, controller_result,
                                 evaluated_at, decision_index):
 if control_trace_out is None: return
 if not isinstance(control_trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if controller_result not in {"PASS","FAIL"}: raise ValueError("SDE_APPLICABILITY_CONTROLLER_RESULT_INVALID")
 evidence={"check_id":check_id,"controller_identity":dict(controller_identity),
           "controller_result":controller_result,"applicable":False,"decision_index":int(decision_index)}
 evidence_sha=digest(json.dumps(evidence,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))
 control_trace_out.append({
  "schema":"hes_sde_wave02_control_flow_v1","event_type":"APPLICABILITY_DECIDED",
  "event_ordinal":len(control_trace_out),
  "event_id":digest(json.dumps({"source_version":"SDE-WAVE02-v2","evaluated_at":int(evaluated_at),**evidence},
   sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))[:24],
  "provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":source_function,
  "source_version":"SDE-WAVE02-v2","trace_contract_version":TRACE_VERSION,
  "evaluated_at":int(evaluated_at),"decision_index":int(decision_index),
  "check_id":check_id,"check_version":"v1","applicable":False,
  "controller_identity":dict(controller_identity),"controller_result":controller_result,
  "input_evidence_sha256":evidence_sha})


def wave02_occurrence_key(*, hypothesis_id, split_id, decision_candle_id,
                          evaluation_ordinal, preregistration_sha256, data_manifest_sha256):
 material = {
  "adapter_id":"sde_wave02_v2","adapter_version":"sde_wave02_v2",
  "hypothesis_id":hypothesis_id,"split_id":split_id,
  "decision_candle_id":decision_candle_id,"evaluation_ordinal":int(evaluation_ordinal),
  "preregistration_sha256":preregistration_sha256,
  "data_manifest_sha256":data_manifest_sha256,
 }
 return digest(json.dumps(material,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8"))


def normalize_wave02_decision_trace(regime_predicate_trace, regime_control_trace,
                                    predicate_trace, control_trace, *,
                                    decision_index, occurrence_key,
                                    decision_candle_id, evaluation_ordinal):
 def selected(rows):
  return [dict(row) for row in rows if row.get("decision_index") == decision_index]
 predicates = selected(regime_predicate_trace) + selected(predicate_trace)
 controls = selected(regime_control_trace) + selected(control_trace)
 for index,row in enumerate(predicates):
  row["evaluation_order"] = index
 for index,row in enumerate(controls):
  if "event_ordinal" in row:
   row["event_ordinal"] = index
 return normalize_source_trace_events(
  predicates, controls, occurrence_key=occurrence_key,
  decision_candle_id=decision_candle_id, evaluation_ordinal=evaluation_ordinal,
 )


def sha_file(p): return digest(p.read_bytes())
def ts(row): return int(row.get("open_time", row.get("timestamp")))
def load_module(path, name):
 spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec); sys.modules[name]=mod; spec.loader.exec_module(mod); return mod
def load_rows():
 rows=[]
 with DATA.open() as f:
  for _ in range(8766):
   line=f.readline()
   if not line: raise RuntimeError("ARCHIVE_TRUNCATED_BEFORE_2025_BOUNDARY")
   row=json.loads(line); t=ts(row)
   if t < 1609459200 or t >= 1735689600: raise RuntimeError("PRE_2025_DATA_WINDOW_VIOLATION")
   rows.append(row)
 if len(rows)!=8766: raise RuntimeError(f"EXPECTED_8766_PRE_2025_ROWS_GOT_{len(rows)}")
 for i,r in enumerate(rows):
  if r.get("closed") is not True: raise ValueError("CANDLE_NOT_CLOSED")
  if i and ts(r)-ts(rows[i-1])!=TF: raise ValueError("CANDLE_GAP_OR_ORDER")
  o,h,l,c=map(float,(r["open"],r["high"],r["low"],r["close"]))
  if not (0<l<=min(o,c)<=max(o,c)<=h): raise ValueError("INVALID_OHLC")
 return rows
def wilder_atr(rows):
 tr=[]
 for i,r in enumerate(rows):
  h,l,c=map(float,(r["high"],r["low"],r["close"]))
  pc=float(rows[i-1]["close"]) if i else None
  tr.append(h-l if pc is None else max(h-l,abs(h-pc),abs(l-pc)))
 out=[None]*len(rows)
 if len(rows)>=14:
  a=sum(tr[:14])/14; out[13]=a
  for i in range(14,len(rows)): a=(a*13+tr[i])/14; out[i]=a
 return out
def nearest_rank(values,p):
 return sorted(values)[max(0,math.ceil(p*len(values))-1)]
def value_area(rows,t):
 # exactly t-58 ... t-4, 55 bars
 sample=rows[t-58:t-3]
 if len(sample)!=55: return None
 lo=min(float(x["low"]) for x in sample); hi=max(float(x["high"]) for x in sample)
 if not (0<lo<hi): return None
 width=(hi-lo)/20; bins=[0.0]*20
 quote_volumes=[]
 for r in sample:
  raw_volume=r.get("quote_volume")
  if raw_volume is None or isinstance(raw_volume,bool): return None
  try: quote_volume=float(raw_volume)
  except (TypeError,ValueError): return None
  if not math.isfinite(quote_volume) or quote_volume<0: return None
  quote_volumes.append(quote_volume)
 for r,quote_volume in zip(sample,quote_volumes):
  typical=(float(r["high"])+float(r["low"])+float(r["close"]))/3
  ix=19 if typical>=hi else max(0,min(19,int((typical-lo)/width)))
  bins[ix]+=quote_volume
 total=sum(bins)
 if total<=0: return None
 poc=max(range(20),key=lambda j:(bins[j],-j))
 left=right=poc; included=bins[poc]
 while included < .70*total and (left>0 or right<19):
  lv=bins[left-1] if left>0 else -1
  rv=bins[right+1] if right<19 else -1
  if lv>=rv: left-=1; included+=bins[left]
  else: right+=1; included+=bins[right]
 return {"val":lo+left*width,"vah":lo+(right+1)*width,"poc":lo+(poc+.5)*width,
         "profile_low":lo,"profile_high":hi,"poc_bin":poc,"value_area_volume_fraction":included/total}
def compression_signal(rows,t,regime,atr,expected_regime,trace_out=None,control_trace_out=None):
 if trace_out is not None and not isinstance(trace_out,list): raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and not isinstance(control_trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and trace_out is None: raise ValueError("SDE_CONTROL_TRACE_REQUIRES_PREDICATE_TRACE")
 stamp=ts(rows[t])+TF
 def check(cid,passed,reason,evidence,ix=None):
  return trace_predicate(trace_out,check_id=cid,passed=passed,reason_code=reason,source_function="compression_signal",evaluated_at=stamp,evidence=evidence,evaluation_index=ix,decision_index=t)
 expected_match=check("EXPECTED_REGIME",regime==expected_regime,"REGIME_NOT_MATCHED",{"regime":regime,"expected_regime":expected_regime})
 trace_branch_decision(control_trace_out,branch_id="COMPRESSION_REGIME_MATCH",source_function="compression_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"EXPECTED_REGIME","check_version":"v1"},
  controller_result="PASS" if expected_match else "FAIL",selected=expected_match,evaluated_at=stamp,decision_index=t)
 if not expected_match: return None,"REGIME_OR_WARMUP"
 warmup_ready=check("SIGNAL_WARMUP_AND_ATR",t>=63 and atr[t] is not None,"SIGNAL_WARMUP_OR_ATR_UNAVAILABLE",{"index":t,"atr_available":atr[t] is not None})
 trace_branch_decision(control_trace_out,branch_id="COMPRESSION_REFERENCE_LOOP",source_function="compression_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"SIGNAL_WARMUP_AND_ATR","check_version":"v1"},
  controller_result="PASS" if warmup_ready else "FAIL",selected=warmup_ready,evaluated_at=stamp,decision_index=t)
 if not warmup_ready: return None,"REGIME_OR_WARMUP"
 comp=rows[t-8:t]
 cr=max(float(x["high"]) for x in comp)-min(float(x["low"]) for x in comp)
 refs=[]
 reference_indexes=list(range(t-9,t-64,-1)); executed_reference_indexes=[]
 trace_loop_boundary(control_trace_out,loop_id="COMPRESSION_REFERENCE_WINDOWS",check_id="REFERENCE_WINDOW_COMPLETE",marker="START",
  source_function="compression_signal",evaluated_at=stamp,decision_index=t)
 reference_loop_failed=False
 for end in reference_indexes:
  executed_reference_indexes.append(end)
  window=rows[end-7:end+1]
  if not check("REFERENCE_WINDOW_COMPLETE",len(window)==8,"REGIME_OR_WARMUP",{"window_end_index":end,"window_length":len(window)},end):
   reference_loop_failed=True
   break
  refs.append(max(float(x["high"]) for x in window)-min(float(x["low"]) for x in window))
 trace_loop_boundary(control_trace_out,loop_id="COMPRESSION_REFERENCE_WINDOWS",check_id="REFERENCE_WINDOW_COMPLETE",marker="END",
  source_function="compression_signal",evaluated_at=stamp,iteration_indexes=executed_reference_indexes,decision_index=t)
 reference_complete=not reference_loop_failed
 check("REFERENCE_WINDOWS_COMPLETE",reference_complete,"REFERENCE_WINDOWS_INCOMPLETE",
  {"declared_indexes":reference_indexes,"executed_indexes":executed_reference_indexes})
 trace_branch_decision(control_trace_out,branch_id="REFERENCE_LOOP_COMPLETE",source_function="compression_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"REFERENCE_WINDOWS_COMPLETE","check_version":"v1"},
  controller_result="PASS" if reference_complete else "FAIL",selected=reference_complete,evaluated_at=stamp,decision_index=t)
 if not reference_complete: return None,"REGIME_OR_WARMUP"
 threshold=nearest_rank(refs,.20)
 compression_passed=check("COMPRESSION_RANGE_AT_OR_BELOW_Q20",not (cr>threshold),"COMPRESSION_NOT_LOW",{"compression_range":cr,"reference_q20":threshold})
 if not compression_passed:
  trace_branch_decision(control_trace_out,branch_id="COMPRESSION_PASSED_FOR_HYPOTHESES",source_function="compression_signal",
   controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1"},
   controller_result="FAIL",selected=False,evaluated_at=stamp,decision_index=t)
  trace_branch_decision(control_trace_out,branch_id="COMPRESSION_RANGE_PASSED",source_function="compression_signal",
   controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1"},
   controller_result="FAIL",selected=False,evaluated_at=stamp,decision_index=t)
  for check_id in ("BULL_BREAKOUT","BEAR_BREAKDOWN"):
   trace_applicability_decision(control_trace_out,check_id=check_id,source_function="compression_signal",
    controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal",
     "check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1"},
    controller_result="FAIL",evaluated_at=stamp,decision_index=t)
  return None,"COMPRESSION_NOT_LOW"
 trace_branch_decision(control_trace_out,branch_id="COMPRESSION_PASSED_FOR_HYPOTHESES",source_function="compression_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1"},
  controller_result="PASS",selected=True,evaluated_at=stamp,decision_index=t)
 bull_selected=regime=="BULL"; bear_selected=regime=="BEAR"
 check("BULL_HYPOTHESIS_SELECTED",bull_selected,"BULL_HYPOTHESIS_NOT_SELECTED",{"regime":regime})
 check("BEAR_HYPOTHESIS_SELECTED",bear_selected,"BEAR_HYPOTHESIS_NOT_SELECTED",{"regime":regime})
 trace_branch_decision(control_trace_out,branch_id="COMPRESSION_RANGE_PASSED",source_function="compression_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1"},
  controller_result="PASS",selected=True,evaluated_at=stamp,decision_index=t)
 quote_volume_issue=None
 quote_volume_values=[]
 for offset,row in enumerate(rows[t-20:t+1],start=t-20):
  raw_volume=row.get("quote_volume")
  if raw_volume is None:
   quote_volume_issue="UNAVAILABLE"; break
  if isinstance(raw_volume,bool):
   quote_volume_issue="INVALID"; break
  try: quote_volume=float(raw_volume)
  except (TypeError,ValueError):
   quote_volume_issue="INVALID"; break
  if not math.isfinite(quote_volume) or quote_volume<0:
   quote_volume_issue="INVALID"; break
  quote_volume_values.append(quote_volume)
 if quote_volume_issue is not None:
  volume_reason="QUOTE_VOLUME_DATA_UNAVAILABLE" if quote_volume_issue=="UNAVAILABLE" else "QUOTE_VOLUME_DATA_INVALID"
  volume_spike=check("QUOTE_VOLUME_SPIKE",False,volume_reason,
   {"availability":quote_volume_issue,"required_lookback_bars":20,
    "missing_or_invalid_offset":offset-t})
 else:
  med=statistics.median(quote_volume_values[:-1]); volume=quote_volume_values[-1]
  volume_spike=check("QUOTE_VOLUME_SPIKE",not (volume<1.5*med),"QUOTE_VOLUME_NOT_CONFIRMED",
   {"current_quote_volume":volume,"prior_median_quote_volume":med,"required_multiple":1.5})
 for branch_id,controller_id,controller_result in (
  ("BULL_HYPOTHESIS","BULL_HYPOTHESIS_SELECTED","PASS" if bull_selected else "FAIL"),
  ("BEAR_HYPOTHESIS","BEAR_HYPOTHESIS_SELECTED","PASS" if bear_selected else "FAIL")):
  selected=volume_spike and controller_result=="PASS"
  trace_branch_decision(control_trace_out,branch_id=branch_id,source_function="compression_signal",
   controller_witnesses=[
    {"identity":{"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":controller_id,"check_version":"v1"},"result":controller_result},
    {"identity":{"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal","check_id":"QUOTE_VOLUME_SPIKE","check_version":"v1"},"result":"PASS" if volume_spike else "FAIL"}],
   selected=selected,evaluated_at=stamp,decision_index=t)
 if not volume_spike:
  for check_id in ("BULL_BREAKOUT","BEAR_BREAKDOWN"):
   trace_applicability_decision(control_trace_out,check_id=check_id,source_function="compression_signal",
    controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"compression_signal",
     "check_id":"QUOTE_VOLUME_SPIKE","check_version":"v1"},
    controller_result="FAIL",evaluated_at=stamp,decision_index=t)
  if quote_volume_issue=="UNAVAILABLE": return None,"QUOTE_VOLUME_DATA_UNAVAILABLE"
  if quote_volume_issue=="INVALID": return None,"QUOTE_VOLUME_DATA_INVALID"
  return None,"QUOTE_VOLUME_NOT_CONFIRMED"
 comp_high=max(float(x["high"]) for x in comp); comp_low=min(float(x["low"]) for x in comp)
 if regime=="BULL":
  if not check("BULL_BREAKOUT",not (float(rows[t]["close"])<=comp_high),"NO_BREAKOUT",{"signal_close":float(rows[t]["close"]),"compression_high":comp_high}): return None,"NO_BREAKOUT"
  return {"direction":"LONG","stop":comp_low-.10*atr[t],"target_r":2.0,"compression_low":comp_low,"compression_high":comp_high},None
 if not check("BEAR_BREAKDOWN",not (float(rows[t]["close"])>=comp_low),"NO_BREAKDOWN",{"signal_close":float(rows[t]["close"]),"compression_low":comp_low}): return None,"NO_BREAKDOWN"
 return {"direction":"SHORT","stop":comp_high+.10*atr[t],"target_r":2.0,"compression_low":comp_low,"compression_high":comp_high},None


def range_signal(rows,t,regime,atr,trace_out=None,control_trace_out=None):
 if trace_out is not None and not isinstance(trace_out,list): raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and not isinstance(control_trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and trace_out is None: raise ValueError("SDE_CONTROL_TRACE_REQUIRES_PREDICATE_TRACE")
 stamp=ts(rows[t])+TF
 def check(cid,passed,reason,evidence,ix=None):
  return trace_predicate(trace_out,check_id=cid,passed=passed,reason_code=reason,source_function="range_signal",evaluated_at=stamp,evidence=evidence,evaluation_index=ix,decision_index=t)
 expected_range=check("EXPECTED_RANGE_REGIME",regime=="RANGE","REGIME_NOT_MATCHED",{"regime":regime})
 trace_branch_decision(control_trace_out,branch_id="RANGE_REGIME_MATCH",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"EXPECTED_RANGE_REGIME","check_version":"v1"},
  controller_result="PASS" if expected_range else "FAIL",selected=expected_range,evaluated_at=stamp,decision_index=t)
 if not expected_range: return None,"REGIME_OR_WARMUP"
 warmup_ready=check("RANGE_SIGNAL_WARMUP_AND_ATR",t>=58 and atr[t] is not None,"SIGNAL_WARMUP_OR_ATR_UNAVAILABLE",{"index":t,"atr_available":atr[t] is not None})
 trace_branch_decision(control_trace_out,branch_id="RANGE_WARMUP_PASSED",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"RANGE_SIGNAL_WARMUP_AND_ATR","check_version":"v1"},
  controller_result="PASS" if warmup_ready else "FAIL",selected=warmup_ready,evaluated_at=stamp,decision_index=t)
 if not warmup_ready: return None,"REGIME_OR_WARMUP"
 va=value_area(rows,t)
 value_area_available=check("VALUE_AREA_AVAILABLE",va is not None,"PROFILE_INVALID",{"index":t})
 trace_branch_decision(control_trace_out,branch_id="VALUE_AREA_CROSS_SCAN",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"VALUE_AREA_AVAILABLE","check_version":"v1"},
  controller_result="PASS" if value_area_available else "FAIL",selected=value_area_available,evaluated_at=stamp,decision_index=t)
 if not value_area_available: return None,"PROFILE_INVALID"
 prev=float(rows[t-1]["close"]); cur=float(rows[t]["close"]); short_cross=None; long_cross=None
 cross_indexes=[]
 trace_loop_boundary(control_trace_out,loop_id="VALUE_AREA_CROSS_SCAN",check_id="VALUE_AREA_UPPER_CROSS",marker="START",
  source_function="range_signal",evaluated_at=stamp,decision_index=t)
 trace_loop_boundary(control_trace_out,loop_id="VALUE_AREA_CROSS_SCAN",check_id="VALUE_AREA_LOWER_CROSS",marker="START",
  source_function="range_signal",evaluated_at=stamp,decision_index=t)
 for k in range(t-3,t):
  if k<1: continue
  cross_indexes.append(k)
  upper=float(rows[k-1]["close"])<=va["vah"] and float(rows[k]["close"])>va["vah"]
  if check("VALUE_AREA_UPPER_CROSS",upper,"NO_VALUE_AREA_REENTRY",{"prior_close":float(rows[k-1]["close"]),"close":float(rows[k]["close"]),"vah":va["vah"]},k): short_cross=k
  lower=float(rows[k-1]["close"])>=va["val"] and float(rows[k]["close"])<va["val"]
  if check("VALUE_AREA_LOWER_CROSS",lower,"NO_VALUE_AREA_REENTRY",{"prior_close":float(rows[k-1]["close"]),"close":float(rows[k]["close"]),"val":va["val"]},k): long_cross=k
 trace_loop_boundary(control_trace_out,loop_id="VALUE_AREA_CROSS_SCAN",check_id="VALUE_AREA_UPPER_CROSS",marker="END",
  source_function="range_signal",evaluated_at=stamp,iteration_indexes=cross_indexes,decision_index=t)
 trace_loop_boundary(control_trace_out,loop_id="VALUE_AREA_CROSS_SCAN",check_id="VALUE_AREA_LOWER_CROSS",marker="END",
  source_function="range_signal",evaluated_at=stamp,iteration_indexes=cross_indexes,decision_index=t)
 check("VALUE_AREA_CROSS_SCAN_COMPLETE",True,None,{"executed_indexes":cross_indexes})
 trace_branch_decision(control_trace_out,branch_id="SHORT_CROSS_SCAN_COMPLETE",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"VALUE_AREA_CROSS_SCAN_COMPLETE","check_version":"v1"},
  controller_result="PASS",selected=True,evaluated_at=stamp,decision_index=t)
 short_reentry=short_cross is not None and prev>va["vah"] and va["val"]<cur<=va["vah"]
 short_reentry_passed=check("SHORT_VALUE_AREA_REENTRY",short_reentry,"NO_VALUE_AREA_REENTRY",{"short_cross_index":short_cross,"previous_close":prev,"current_close":cur,"val":va["val"],"vah":va["vah"]})
 trace_branch_decision(control_trace_out,branch_id="SHORT_REENTRY_PASSED",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"SHORT_VALUE_AREA_REENTRY","check_version":"v1"},
  controller_result="PASS" if short_reentry_passed else "FAIL",selected=short_reentry_passed,evaluated_at=stamp,decision_index=t)
 if short_reentry_passed:
  stop=max(float(x["high"]) for x in rows[short_cross:t+1])+.10*atr[t]
  short_target_valid=check("SHORT_POC_TARGET_VALID",va["poc"]>=0,"PROFILE_INVALID",{"poc":va["poc"]})
  if short_target_valid:
   check("LONG_REENTRY_PATH_SELECTED",False,"SHORT_CANDIDATE_SELECTED",{"short_reentry":True,"short_target_valid":True})
   trace_branch_decision(control_trace_out,branch_id="LONG_REENTRY_PATH_SELECTED",source_function="range_signal",
    controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"LONG_REENTRY_PATH_SELECTED","check_version":"v1"},
    controller_result="FAIL",selected=False,evaluated_at=stamp,decision_index=t)
   return {"direction":"SHORT","stop":stop,"target":va["poc"],"cross_index":short_cross,**va},None
 check("LONG_REENTRY_PATH_SELECTED",True,None,{"short_reentry":short_reentry_passed})
 trace_branch_decision(control_trace_out,branch_id="LONG_REENTRY_PATH_SELECTED",source_function="range_signal",
  controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"range_signal","check_id":"LONG_REENTRY_PATH_SELECTED","check_version":"v1"},
  controller_result="PASS",selected=True,evaluated_at=stamp,decision_index=t)
 long_reentry=long_cross is not None and prev<va["val"] and va["val"]<=cur<va["vah"]
 if check("LONG_VALUE_AREA_REENTRY",long_reentry,"NO_VALUE_AREA_REENTRY",{"long_cross_index":long_cross,"previous_close":prev,"current_close":cur,"val":va["val"],"vah":va["vah"]}):
  stop=min(float(x["low"]) for x in rows[long_cross:t+1])-.10*atr[t]
  return {"direction":"LONG","stop":stop,"target":va["poc"],"cross_index":long_cross,**va},None
 return None,"NO_VALUE_AREA_REENTRY"


def evaluate_hypothesis_signal(hid, rows, t, regime, atr, trace_out=None, control_trace_out=None):
 """Route one hypothesis through its existing signal function and optional trace sink."""
 if hid == "RANGE-VOLUME-PROFILE-01":
  return range_signal(rows, t, regime, atr, trace_out=trace_out, control_trace_out=control_trace_out)
 expected_regime = HYP[hid][0]
 return compression_signal(rows, t, regime, atr, expected_regime, trace_out=trace_out, control_trace_out=control_trace_out)


def evaluate_hypothesis_candidate(hid, signal, t, rows, split_end, trace_out=None, control_trace_out=None):
 """Build a candidate through the existing builder with the same optional trace sink."""
 return candidate_for(hid, signal, t, rows, split_end, trace_out=trace_out, control_trace_out=control_trace_out)


def candidate_for(hid,signal,t,rows,split_end,trace_out=None,control_trace_out=None):
 if trace_out is not None and not isinstance(trace_out,list): raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and not isinstance(control_trace_out,list): raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
 if control_trace_out is not None and trace_out is None: raise ValueError("SDE_CONTROL_TRACE_REQUIRES_PREDICATE_TRACE")
 stamp=ts(rows[t])+TF
 def check(cid,passed,reason,evidence):
  return trace_predicate(trace_out,check_id=cid,passed=passed,reason_code=reason,source_function="candidate_for",evaluated_at=stamp,evidence=evidence,decision_index=t)
 direction=signal.get("direction")
 def geometry_witness(passed):
  geometry_passed=check("CANDIDATE_GEOMETRY_PASSED",passed,"CANDIDATE_GEOMETRY_REJECTED",
   {"hypothesis_id":hid,"direction":direction,"geometry_passed":bool(passed)})
  trace_branch_decision(control_trace_out,branch_id="GEOMETRY_PASSED",source_function="candidate_for",
   controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"candidate_for",
    "check_id":"CANDIDATE_GEOMETRY_PASSED","check_version":"v1"},
   controller_result="PASS" if geometry_passed else "FAIL",selected=geometry_passed,
   evaluated_at=stamp,decision_index=t)
  return geometry_passed
 direction_valid=check("SIGNAL_DIRECTION_VALID",direction in {"LONG","SHORT"},"SIGNAL_DIRECTION_INVALID",{"direction":direction,"hypothesis_id":hid})
 long_selected=check("SIGNAL_DIRECTION_IS_LONG",direction=="LONG","SIGNAL_DIRECTION_NOT_LONG",{"direction":direction,"hypothesis_id":hid})
 short_selected=check("SIGNAL_DIRECTION_IS_SHORT",direction=="SHORT","SIGNAL_DIRECTION_NOT_SHORT",{"direction":direction,"hypothesis_id":hid})
 entry_i=t+1
 within_split=check("NEXT_OPEN_WITHIN_SPLIT",entry_i<split_end,"NEXT_OPEN_OUTSIDE_SPLIT",{"entry_index":entry_i,"split_end_index":split_end})
 contiguous=within_split and ts(rows[entry_i])==ts(rows[t])+TF
 contiguous_reason="NEXT_OPEN_OUTSIDE_SPLIT" if not within_split else "NEXT_OPEN_NOT_CONTIGUOUS"
 contiguous_passed=check("NEXT_OPEN_CONTIGUOUS",contiguous,contiguous_reason,
  {"signal_open_time":ts(rows[t]),"entry_index":entry_i,"within_split":within_split,
   "entry_open_time":ts(rows[entry_i]) if within_split else None})
 for branch_id,direction_check_id,direction_passed in (
     ("LONG_SIGNAL","SIGNAL_DIRECTION_IS_LONG",long_selected),
     ("SHORT_SIGNAL","SIGNAL_DIRECTION_IS_SHORT",short_selected)):
  trace_branch_decision(control_trace_out,branch_id=branch_id,source_function="candidate_for",
   controller_witnesses=[
    {"identity":{"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"candidate_for",
      "check_id":direction_check_id,"check_version":"v1"},"result":"PASS" if direction_passed else "FAIL"},
    {"identity":{"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"candidate_for",
      "check_id":"NEXT_OPEN_CONTIGUOUS","check_version":"v1"},"result":"PASS" if contiguous_passed else "FAIL"}],
   selected=direction_passed and contiguous_passed,evaluated_at=stamp,decision_index=t)
 if not within_split:
  geometry_witness(False)
  return None,"NEXT_OPEN_OUTSIDE_SPLIT"
 if not contiguous_passed:
  geometry_witness(False)
  return None,"NEXT_OPEN_NOT_CONTIGUOUS"
 entry=float(rows[entry_i]["open"]); stop=float(signal["stop"])
 if not direction_valid:
  geometry_witness(False)
  return None,"SIGNAL_DIRECTION_INVALID"
 if direction=="LONG":
  risk=entry-stop
  if not check("LONG_RISK_POSITIVE",not (risk<=0),"ENTRY_GAP_THROUGH_STOP",{"entry":entry,"stop":stop,"risk":risk}):
   trace_applicability_decision(control_trace_out,check_id="LONG_TARGET_ABOVE_ENTRY",source_function="candidate_for",
    controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"candidate_for",
     "check_id":"LONG_RISK_POSITIVE","check_version":"v1"},controller_result="FAIL",evaluated_at=stamp,decision_index=t)
   geometry_witness(False)
   return None,"ENTRY_GAP_THROUGH_STOP"
  target=float(signal.get("target",entry+2*risk))
  if "target" not in signal: target=entry+2*risk
  if not check("LONG_TARGET_ABOVE_ENTRY",not (target<=entry),"ENTRY_GAP_THROUGH_TARGET",{"entry":entry,"target":target}):
   geometry_witness(False)
   return None,"ENTRY_GAP_THROUGH_TARGET"
 else:
  risk=stop-entry
  if not check("SHORT_RISK_POSITIVE",not (risk<=0),"ENTRY_GAP_THROUGH_STOP",{"entry":entry,"stop":stop,"risk":risk}):
   trace_applicability_decision(control_trace_out,check_id="SHORT_TARGET_BELOW_ENTRY",source_function="candidate_for",
    controller_identity={"provenance_namespace":"STRATEGY_LOCAL_CHECK","source_function":"candidate_for",
     "check_id":"SHORT_RISK_POSITIVE","check_version":"v1"},controller_result="FAIL",evaluated_at=stamp,decision_index=t)
   geometry_witness(False)
   return None,"ENTRY_GAP_THROUGH_STOP"
  target=float(signal.get("target",entry-2*risk))
  if "target" not in signal: target=entry-2*risk
  if not check("SHORT_TARGET_BELOW_ENTRY",not (target<=0 or target>=entry),"ENTRY_GAP_THROUGH_TARGET",{"entry":entry,"target":target}):
   geometry_witness(False)
   return None,"ENTRY_GAP_THROUGH_TARGET"
 geometry_witness(True)
 event=digest(f"{hid}|{ts(rows[t])+TF}|{direction}".encode())[:24]
 check("CANDIDATE_RECORD_CONSTRUCTED",True,None,{"hypothesis_id":hid,"candidate_event_id":event,"direction":direction})
 return {"candidate_event_id":event,"strategy_family_id":hid,"independence_group_id":hid,"strategy_variant_id":hid,"strategy_family_version":"V1","candidate_time":ts(rows[t])+TF,"entry_timestamp":ts(rows[entry_i]),"entry":entry,"direction":direction,"stop_loss":stop,"take_profit":target,"quantity":1.0,"symbol":"BTC_USDT","timeframe":"4h","market_regime":HYP[hid][0],"split":None,"research_only":True,"execution_enabled":False},None
def wilson(w,n):
 if n==0:return None
 z=1.959963984540054;p=w/n;d=1+z*z/n;c=(p+z*z/(2*n))/d
 h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
 return [max(0,c-h),min(1,c+h)]
def percentile(v,p):
 v=sorted(v); x=(len(v)-1)*p; a=int(x); b=math.ceil(x)
 return v[a] if a==b else v[a]+(v[b]-v[a])*(x-a)
def bootstrap(net_rows,seed=20261220,nboot=5000):
 by=defaultdict(list)
 for r in net_rows:
  month=datetime.fromtimestamp(int(r["entry_timestamp"]),timezone.utc).strftime("%Y-%m")
  by[month].append(float(r["net_r"]))
 months=sorted(by); n=sum(map(len,by.values()))
 if n<100 or len(months)<6:return {"status":"INSUFFICIENT_EVIDENCE","ci_95":None,"p_one_sided":None,"months":len(months),"replicates":nboot}
 obs=sum(sum(x) for x in by.values())/n; stats=[]; null=[]
 rng=random.Random(seed)
 for _ in range(nboot):
  ss=cc=0; centered=0
  for _ in months:
   vals=by[rng.choice(months)]; s=sum(vals); k=len(vals); ss+=s; cc+=k; centered+=s-obs*k
  stats.append(ss/cc); null.append(centered/cc)
 p=(1+sum(x>=obs for x in null))/(nboot+1)
 return {"status":"COMPUTED","ci_95":[percentile(stats,.025),percentile(stats,.975)],
         "p_one_sided":p,"months":len(months),"replicates":nboot,"seed":seed}
BOOTSTRAP_REPLICATES=5000
def summarize(rows):
 n=len(rows); vals=[float(x["net_r"]) for x in rows]; gross=[float(x["gross_r"]) for x in rows]
 wins=sum(x>0 for x in vals); pos=sum(x for x in vals if x>0); neg=-sum(x for x in vals if x<0)
 cur=peak=dd=0
 for x in vals: cur+=x; peak=max(peak,cur); dd=max(dd,peak-cur)
 boot=bootstrap(rows,nboot=BOOTSTRAP_REPLICATES)
 return {"resolved_n":n,"net_wins":wins,"net_losses":sum(x<0 for x in vals),
  "net_win_rate":wins/n if n else None,"win_rate_wilson_95":wilson(wins,n),
  "mean_net_r":statistics.mean(vals) if n else None,"median_net_r":statistics.median(vals) if n else None,
  "mean_gross_r":statistics.mean(gross) if n else None,
  "profit_factor_net":pos/neg if neg else ("INF" if pos else None),
  "max_drawdown_r_diagnostic":dd if n else None,"worst_net_r":min(vals) if n else None,
  "month_block_bootstrap":boot,"sample_gate":n>=100,
  "expectancy_gate":bool(n and statistics.mean(vals)>0),
  "pf_gate":bool(pos>0 and (neg==0 or pos>neg)),
  "ci_gate":bool(boot["ci_95"] and boot["ci_95"][0]>0)}
def holm(pmap):
 arr=sorted([(k,1.0 if v is None else v) for k,v in pmap.items()],key=lambda x:(x[1],x[0]))
 m=len(arr); running=0; out={}
 for i,(k,p) in enumerate(arr):
  running=max(running,min(1.0,(m-i)*p)); out[k]={"raw_p":pmap[k],"holm_adjusted_p":running,"significant":pmap[k] is not None and running<=.05}
 return out
def chain_write(path, events):
 prev="0"*64
 with path.open("x") as f:
  for ev in events:
   row={**ev,"previous_event_sha256":prev}
   material=json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
   h=digest(material); row["event_sha256"]=h
   f.write(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
   prev=h
 return {"path":str(path),"events":len(events),"final_event_sha256":prev,"ledger_file_sha256":sha_file(path)}
def verify_chain(path):
 prev="0"*64; n=0
 for line in path.open():
  row=json.loads(line); h=row.pop("event_sha256"); assert row["previous_event_sha256"]==prev
  assert digest(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False).encode())==h
  prev=h;n+=1
 return n,prev
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--out",default=str(OUT)); ap.add_argument("--bootstrap",type=int,default=5000); ap.add_argument("--predicate-trace",action="store_true",help="Include optional source predicate observations in each decision event")
 args=ap.parse_args(); global BOOTSTRAP_REPLICATES; BOOTSTRAP_REPLICATES=args.bootstrap; out=Path(args.out)
 if out.exists() and any(out.iterdir()): raise RuntimeError("OUTPUT_DIR_NOT_EMPTY_REFUSING_TO_OVERWRITE_EVIDENCE")
 out.mkdir(parents=True,exist_ok=True)
 registry=json.loads(REGISTRY.read_text())
 if registry["regime_policy"]["sha256"]!=POLICY_SHA: raise RuntimeError("REGISTRY_POLICY_HASH_MISMATCH")
 if sha_file(DATA.parent/"manifest.json")!=MANIFEST_SHA: raise RuntimeError("DATA_MANIFEST_SHA_MISMATCH")
 policy=load_module(POLICY,"sde_regime_v2")
 labeler=policy.CausalRegimeLabelerV2(window_bars=55,interval_seconds=TF)
 if labeler.policy_sha256!=POLICY_SHA: raise RuntimeError("POLICY_SHA_MISMATCH")
 evaluator=load_module(EVALUATOR,"hes_shared_historical_eval")
 if sha_file(EVALUATOR)!=EVALUATOR_SHA: raise RuntimeError("SHARED_EVALUATOR_SHA_MISMATCH")
 rows=load_rows(); labels=labeler.label(rows); atr=wilder_atr(rows)
 regime_counts=Counter(x.label for x in labels)
 splits={"development_2021_2023":(1609459200,1704067200),"exploratory_2024":(1704067200,1735689600)}
 results={"schema":"hes.sde_wave02_evaluation.v2","registry_sha256":sha_file(REGISTRY),
  "data_manifest_sha256":MANIFEST_SHA,"policy_sha256":labeler.policy_sha256,
  "policy_module_sha256":sha_file(POLICY),"historical_evaluator_sha256":sha_file(EVALUATOR),
  "rows_2021_2024":len(rows),"rows_2025_read":False,"regime_counts":dict(regime_counts),
  "costs_unverified":True,"splits":{},"authority":AUTH}
 prereg_hash={hid:sha_file(ROOT/path) for hid,(_,_,_,path) in HYP.items()}
 for split,(start,end) in splits.items():
  si=next(i for i,r in enumerate(rows) if ts(r)>=start)
  ei=next((i for i,r in enumerate(rows) if ts(r)>=end),len(rows))
  # candidates and per-candle decisions; all event rows kept until chain writer
  for hid,(regime,_,horizon,_) in HYP.items():
   cand=[]; decision_events=[]; funnel=Counter()
   decision_orders={}
   if args.predicate_trace:
    regime_predicates=SourceEventOrderList(order_by_key=decision_orders)
    regime_controls=SourceEventOrderList(order_by_key=decision_orders)
    hypothesis_labels=labeler.label(rows,trace_out=regime_predicates,control_trace_out=regime_controls)
    if hypothesis_labels != labels: raise RuntimeError("REGIME_TRACE_ON_OFF_PARITY_MISMATCH")
    regime_predicates_by_index=defaultdict(list)
    regime_controls_by_index=defaultdict(list)
    for row in regime_predicates: regime_predicates_by_index[row["decision_index"]].append(row)
    for row in regime_controls: regime_controls_by_index[row["decision_index"]].append(row)
   else:
    regime_predicates=[]; regime_controls=[]
    regime_predicates_by_index=defaultdict(list); regime_controls_by_index=defaultdict(list)
    hypothesis_labels=labels
   for t in range(si,ei):
    label=hypothesis_labels[t].label
    predicate_trace=SourceEventOrderList(order=decision_orders[t]) if args.predicate_trace else None
    control_trace=SourceEventOrderList(order=decision_orders[t]) if args.predicate_trace else None
    decision_candle_id=str(ts(rows[t]))
    evaluation_ordinal=t-si
    occurrence_key=wave02_occurrence_key(
     hypothesis_id=hid,split_id=split,decision_candle_id=decision_candle_id,
     evaluation_ordinal=evaluation_ordinal,preregistration_sha256=prereg_hash[hid],
     data_manifest_sha256=MANIFEST_SHA)
    def attach_trace_fields(event):
     if predicate_trace is None: return
     event["predicate_trace"]=[
      dict(row) for row in regime_predicates_by_index[t]
     ] + [dict(row) for row in predicate_trace]
     event["control_flow_trace"]=[
      dict(row) for row in regime_controls_by_index[t]
     ] + [dict(row) for row in control_trace]
     event["source_events"]=normalize_wave02_decision_trace(
      regime_predicates_by_index[t],regime_controls_by_index[t],predicate_trace,control_trace,
      decision_index=t,occurrence_key=occurrence_key,
      decision_candle_id=decision_candle_id,evaluation_ordinal=evaluation_ordinal)
    sig,reason=evaluate_hypothesis_signal(hid,rows,t,label,atr,trace_out=predicate_trace,control_trace_out=control_trace)
    decision_slice=digest(json.dumps(rows[max(0,t-63):t+1],sort_keys=True,separators=(",",":"),allow_nan=False).encode())
    base={"schema":"hes.sde_wave02_event.v2","event_type":"NO_TRADE","hypothesis_id":hid,
     "split":split,"signal_candle_open_time":ts(rows[t]),"signal_time":ts(rows[t])+TF,
     "market_regime":label,"regime_decision_time":labels[t].decision_time,
     "preregistration_sha256":prereg_hash[hid],"evaluator_sha256":EVALUATOR_SHA,
     "data_manifest_sha256":MANIFEST_SHA,"regime_policy_sha256":POLICY_SHA,
     "candle_slice_sha256":decision_slice,**AUTH}
    if sig is None:
     attach_trace_fields(base)
     funnel[reason]+=1; decision_events.append({**base,"reason":reason}); continue
    candidate,rej=evaluate_hypothesis_candidate(
     hid,sig,t,rows,ei,trace_out=predicate_trace,control_trace_out=control_trace)
    if candidate is None:
     attach_trace_fields(base)
     funnel[rej]+=1; decision_events.append({**base,"event_type":"REJECTED","status":"REJECTED","reason":rej,"signal_details":sig}); continue
    candidate["split"]=split; candidate["decision_candle_slice_sha256"]=decision_slice
    funnel["SIGNAL"]+=1; funnel["CANDIDATES"]+=1
    cand.append(candidate)
    attach_trace_fields(base)
    decision_events.append({**base,"event_type":"SIGNAL","status":"SIGNAL","reason":None,
     "candidate_event_id":candidate["candidate_event_id"],"candidate_record":candidate,
     "signal_details":sig,"candle_slice_sha256":decision_slice,"entry_timestamp":candidate["entry_timestamp"],
     "entry":candidate["entry"],"stop_loss":candidate["stop_loss"],"take_profit":candidate["take_profit"]})
   candles={}
   for c in cand:
    ix=next(i for i in range(si,ei) if ts(rows[i])==c["entry_timestamp"])
    candles[c["candidate_event_id"]]=rows[ix:min(ei,ix+horizon)]
    c["outcome_candle_slice_sha256"]=digest(json.dumps(candles[c["candidate_event_id"]],sort_keys=True,separators=(",",":"),allow_nan=False).encode())
   per_cost={}
   scored_by_cost={}
   for cname,params in COSTS.items():
    cost={"instrument_type":"SPOT","fee_bps_per_side":params["fee_bps_per_side"],
     "slippage_bps_per_side":params["slippage_bps_per_side"],"conversion_bps_per_side":0.0,
     "execution_venue":"GATE_IO_SPOT_REFERENCE","market":"BTC_USDT","fee_rate_status":"UNVERIFIED",
     "slippage_status":"UNVERIFIED","cost_model_status":"UNVERIFIED_ASSUMPTION",
     "net_performance_eligible":False}
    ev=evaluator.evaluate_independent_cohort(cand,candles,costs=cost,timeframe_seconds=TF,max_bars=horizon)
    scored_by_cost[cname]=ev
    per_cost[cname]=summarize([x for x in ev["evaluated"] if x.get("status")=="RESOLVED"])
   primary=scored_by_cost["32bps_primary_unverified"]
   outcome_map={x.get("event_id"):x for x in primary["evaluated"]}
   excluded_map={x.get("event_id"):x for x in primary["excluded"]}
   outcome_events=[]
   for c in cand:
    eid=c["candidate_event_id"]; outc=outcome_map.get(eid)
    if outc is None:
     ex=excluded_map.get(eid,{})
     outcome_events.append({"schema":"hes.sde_wave02_event.v2","event_type":"OVERLAP_EXCLUDED",
      "hypothesis_id":hid,"split":split,"candidate_event_id":eid,"reason":ex.get("reason","MISSING_OUTCOME"),
      "candidate_record":c,"candle_slice_sha256":c["outcome_candle_slice_sha256"],"preregistration_sha256":prereg_hash[hid],"evaluator_sha256":EVALUATOR_SHA,
      "data_manifest_sha256":MANIFEST_SHA,"regime_policy_sha256":POLICY_SHA,**AUTH})
     funnel["OVERLAP_EXCLUDED"]+=1; continue
    # sensitivity by candidate, preserving exact same candidate cohort
    sens={}
    for cname,ev in scored_by_cost.items():
     z=next((x for x in ev["evaluated"] if x.get("event_id")==eid),None)
     sens[cname]=z
    outcome_events.append({"schema":"hes.sde_wave02_event.v2","event_type":"ENTRY",
     "hypothesis_id":hid,"split":split,"candidate_event_id":eid,"candidate_record":c,"candle_slice_sha256":c["outcome_candle_slice_sha256"],
     "preregistration_sha256":prereg_hash[hid],"evaluator_sha256":EVALUATOR_SHA,
     "data_manifest_sha256":MANIFEST_SHA,"regime_policy_sha256":POLICY_SHA,**AUTH})
    event_type="RESOLVED" if outc.get("status")=="RESOLVED" else "CENSORED"
    outcome_events.append({"schema":"hes.sde_wave02_event.v2","event_type":event_type,
     "hypothesis_id":hid,"split":split,"candidate_event_id":eid,"candidate_record":c,
      "candle_slice_sha256":c["outcome_candle_slice_sha256"],"outcome":outc,
     "cost_sensitivity":{k:({"status":v.get("status"),"net_r":v.get("net_r"),"gross_r":v.get("gross_r"),
       "total_cost_quote":v.get("total_cost_quote"),"outcome":v.get("outcome")} if v else None) for k,v in sens.items()},
     "preregistration_sha256":prereg_hash[hid],"evaluator_sha256":EVALUATOR_SHA,
     "data_manifest_sha256":MANIFEST_SHA,"regime_policy_sha256":POLICY_SHA,**AUTH})
    funnel[event_type]+=1
   all_events=decision_events+outcome_events
   ledger=out/f"{split}__{hid}__journal_v2.jsonl"
   chain=chain_write(ledger,all_events); verified_n,verified_hash=verify_chain(ledger)
   summary={"candidate_count":len(cand),"funnel":dict(funnel),"results":per_cost,
    "ledger":chain,"ledger_verified":verified_n==chain["events"] and verified_hash==chain["final_event_sha256"],
    "preregistration_sha256":prereg_hash[hid]}
   results["splits"].setdefault(split,{})[hid]=summary
  # Holm correction across all three predeclared hypotheses for primary cost
  pmap={hid:results["splits"][split][hid]["results"]["32bps_primary_unverified"]["month_block_bootstrap"]["p_one_sided"] for hid in HYP}
  adj=holm(pmap)
  for hid in HYP:
   res=results["splits"][split][hid]["results"]["32bps_primary_unverified"]
   res["holm"]=adj[hid]
   res["acceptance_gate"]={"n_ge_100":res["resolved_n"]>=100,
    "positive_mean_net_r":bool(res["mean_net_r"] is not None and res["mean_net_r"]>0),
    "pf_gt_1":bool(res["profit_factor_net"]=="INF" or (isinstance(res["profit_factor_net"],(int,float)) and res["profit_factor_net"]>1)),
    "positive_bootstrap_lower_ci":bool(res["month_block_bootstrap"]["ci_95"] and res["month_block_bootstrap"]["ci_95"][0]>0),
    "holm_significant":adj[hid]["significant"]}
   res["accepted_in_split"]=all(res["acceptance_gate"].values())
 # no 2025 access unless both prior splits pass every gate; never auto-open holdout
 results["final_2025_authorized"]=False
 results["strategy_acceptance"]= {hid:("NOT_ACCEPTED" if not all(results["splits"][s][hid]["results"]["32bps_primary_unverified"]["accepted_in_split"] for s in splits) else "ELIGIBLE_FOR_SEPARATE_2025_AUTHORIZATION") for hid in HYP}
 results["run_config"]={"timeframe_seconds":TF,"primary_cost":"32bps_primary_unverified",
  "cost_scenarios":list(COSTS),"bootstrap_replicates":args.bootstrap,"bootstrap_seed":20261220,
  "bootstrap_unit":"UTC calendar month","multiple_testing":"Holm-Bonferroni","alpha":0.05,
  "max_bars":{"BULL":24,"BEAR":24,"RANGE":12},"split_flat":True,
  "2025_read_prohibited":True,"costs_verified":False}
 out_json=out/"SDE_WAVE_02_RESULTS_2021_2024_V2.json"
 with out_json.open("x") as handle: handle.write(json.dumps(results,indent=2,sort_keys=True,allow_nan=False)+"\n")
 print(json.dumps({"result_file":str(out_json),"regime_counts":dict(regime_counts),
  "rows":len(rows),"splits":{s:{h:{"candidates":x["candidate_count"],
  "primary":x["results"]["32bps_primary_unverified"],"ledger_events":x["ledger"]["events"],
  "ledger_verified":x["ledger_verified"]} for h,x in v.items()} for s,v in results["splits"].items()},
  "strategy_acceptance":results["strategy_acceptance"],"rows_2025_read":False},indent=2,allow_nan=False))
if __name__=="__main__": main()
