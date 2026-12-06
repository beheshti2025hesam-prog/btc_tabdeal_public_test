"""IMR-02: short-horizon serial-correlation fade, research only.

Distinct from centre-distance reversion and boundary sweep/reclaim. OHLC-only;
no VWAP, quote-volume, RSI/MFI, Bollinger, or price-centre features.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json, math
from statistics import mean
from typing import Any, Mapping, Sequence

SOURCE="gateio_public_spot_archive"; SYMBOL="BTC_USDT"; TIMEFRAME="1h"; BAR=3600
HYPOTHESIS_ID="IMR-02"; FAMILY_ID="independent_mean_reversion"
FAMILY_VERSION="hes-imr-02-serial-correlation-fade-v1.0.0-research"
AUTOCORR_WINDOW=48; AUTOCORR_MAX=-0.10; ER_WINDOW=24; ER_MAX=0.25
IMPULSE_BARS=3; IMPULSE_ATR_MIN=1.5; ATR_PERIOD=14
STOP_ATR=1.0; TARGET_ATR=1.5; MAX_HOLD=8
COST_BPS=(5,10,15,30); MIN_RESOLVED=100

def _canon(x): return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def _hash(x): return sha256(_canon(x)).hexdigest()

@dataclass(frozen=True)
class Bar:
    timestamp:int; open:float; high:float; low:float; close:float; volume:float
    @classmethod
    def from_mapping(cls,r:Mapping[str,Any]):
        if not isinstance(r,Mapping) or r.get('closed') is not True: raise ValueError('IMR02_CLOSED_CANDLES_REQUIRED')
        if r.get('source')!=SOURCE or r.get('symbol')!=SYMBOL or r.get('timeframe')!=TIMEFRAME: raise ValueError('IMR02_SOURCE_IDENTITY_MISMATCH')
        try: v={'timestamp':int(r['open_time'] if 'open_time' in r else r['timestamp']),'open':float(r['open']),'high':float(r['high']),'low':float(r['low']),'close':float(r['close']),'volume':float(r['volume'])}
        except (KeyError,TypeError,ValueError,OverflowError) as e: raise ValueError('IMR02_CANDLE_FIELDS_INVALID') from e
        if not all(math.isfinite(x) for x in v.values()): raise ValueError('IMR02_NONFINITE_CANDLE')
        if min(v[k] for k in ('open','high','low','close'))<=0 or v['volume']<0: raise ValueError('IMR02_PRICE_OR_VOLUME_INVALID')
        if v['high']<max(v['open'],v['close'],v['low']) or v['low']>min(v['open'],v['close'],v['high']): raise ValueError('IMR02_CANDLE_GEOMETRY_INVALID')
        if v['timestamp']<0 or v['timestamp']%BAR: raise ValueError('IMR02_TIMESTAMP_ALIGNMENT_INVALID')
        if 'close_time' in r and int(r['close_time'])!=v['timestamp']+BAR: raise ValueError('IMR02_CLOSE_TIME_INVALID')
        return cls(**v)

def validate(rows:Sequence[Mapping|Bar])->list[Bar]:
    if not isinstance(rows,Sequence) or isinstance(rows,(str,bytes)): raise ValueError('IMR02_ROWS_SEQUENCE_REQUIRED')
    bars=[x if isinstance(x,Bar) else Bar.from_mapping(x) for x in rows]
    if len(bars)<AUTOCORR_WINDOW+IMPULSE_BARS+2: raise ValueError('IMR02_INSUFFICIENT_HISTORY')
    for a,b in zip(bars,bars[1:]):
        if b.timestamp<=a.timestamp: raise ValueError('IMR02_ORDER_OR_DUPLICATE')
        if b.timestamp-a.timestamp!=BAR: raise ValueError('IMR02_INTERVAL_GAP')
    return bars

def _atr(bars,i):
    if i+1<ATR_PERIOD: return None
    tr=[]
    for j in range(i-ATR_PERIOD+1,i+1):
        p=bars[j-1].close
        tr.append(max(bars[j].high-bars[j].low,abs(bars[j].high-p),abs(bars[j].low-p)))
    x=mean(tr)
    return x if math.isfinite(x) and x>0 else None

def _returns(bars): return [math.log(bars[i].close/bars[i-1].close) for i in range(1,len(bars))]
def _corr(a,b):
    if len(a)!=len(b) or len(a)<3: return None
    ma,mb=mean(a),mean(b); da=[x-ma for x in a]; db=[x-mb for x in b]
    va=sum(x*x for x in da); vb=sum(x*x for x in db)
    if va<=0 or vb<=0: return None
    return sum(x*y for x,y in zip(da,db))/math.sqrt(va*vb)
def _er(rs):
    den=sum(abs(x) for x in rs)
    return abs(sum(rs))/den if den>0 else None

def _prior_return_windows(rs, signal_index):
    # The three-bar impulse starts at return index signal_index-3; filters end before it.
    end=signal_index-IMPULSE_BARS
    return rs[end-AUTOCORR_WINDOW:end], rs[end-ER_WINDOW:end]

def _replay(bars,i,direction,atr):
    ei=i+1
    if ei>=len(bars): return {'status':'CENSORED_NO_NEXT_BAR','entry_index':None,'exit_index':None,'entry':None,'exit':None,'gross_pnl':None,'gross_r':None,'cost_sensitivity':{str(x):None for x in COST_BPS}}
    entry=bars[ei].open; risk=STOP_ATR*atr; reward=TARGET_ATR*atr
    stop,target=(entry-risk,entry+reward) if direction=='LONG' else (entry+risk,entry-reward)
    last=ei+MAX_HOLD-1; end=min(last,len(bars)-1)
    for j in range(ei,end+1):
        b=bars[j]
        if direction=='LONG':
            sh=b.low<=stop; th=b.high>=target
            if sh: px=min(b.open,stop) if b.open<stop else stop; status='STOP'
            elif th: px=target; status='TARGET'
            else: continue
            pnl=px-entry
        else:
            sh=b.high>=stop; th=b.low<=target
            if sh: px=max(b.open,stop) if b.open>stop else stop; status='STOP'
            elif th: px=target; status='TARGET'
            else: continue
            pnl=entry-px
        costs={str(x):round((pnl-entry*x/10000)/(risk+entry*x/10000),8) for x in COST_BPS}
        return {'status':status,'entry_index':ei,'exit_index':j,'entry':entry,'exit':px,'stop':stop,'target':target,'gross_pnl':round(pnl,8),'gross_r':round(pnl/risk,8),'cost_sensitivity':costs,'stop_first_ambiguity':bool(sh and th)}
    if last>=len(bars): return {'status':'CENSORED_END_OF_DATA','entry_index':ei,'exit_index':len(bars)-1,'entry':entry,'exit':bars[-1].close,'gross_pnl':None,'gross_r':None,'cost_sensitivity':{str(x):None for x in COST_BPS}}
    px=bars[last].close; pnl=(px-entry) if direction=='LONG' else (entry-px)
    costs={str(x):round((pnl-entry*x/10000)/(risk+entry*x/10000),8) for x in COST_BPS}
    return {'status':'TIME_EXIT','entry_index':ei,'exit_index':last,'entry':entry,'exit':px,'stop':stop,'target':target,'gross_pnl':round(pnl,8),'gross_r':round(pnl/risk,8),'cost_sensitivity':costs,'stop_first_ambiguity':False}

def _metrics(candidates,bps):
    rows=[x for x in candidates if x['outcome']['status'] in ('STOP','TARGET','TIME_EXIT')]
    v=[x['outcome']['cost_sensitivity'][str(bps)] for x in rows]
    if not v:return {'resolved_events':0,'mean_net_r':None,'win_rate_pct':None,'profit_factor':None,'max_drawdown_r':0.0}
    gains=sum(x for x in v if x>0); losses=-sum(x for x in v if x<0); eq=peak=dd=0
    for x in v: eq+=x; peak=max(peak,eq); dd=max(dd,peak-eq)
    return {'resolved_events':len(v),'mean_net_r':round(mean(v),8),'median_net_r':round(sorted(v)[len(v)//2],8),'win_rate_pct':round(100*sum(x>0 for x in v)/len(v),4),'profit_factor':round(gains/losses,8) if losses else (None if not gains else 'INF'),'max_drawdown_r':round(dd,8),'total_net_r':round(sum(v),8)}

def run_imr02(rows):
    bars=validate(rows); rs=_returns(bars)
    config={'autocorr_window':AUTOCORR_WINDOW,'autocorr_max':AUTOCORR_MAX,'er_window':ER_WINDOW,'er_max':ER_MAX,'impulse_bars':IMPULSE_BARS,'impulse_atr_min':IMPULSE_ATR_MIN,'atr_period':ATR_PERIOD,'stop_atr':STOP_ATR,'target_atr':TARGET_ATR,'max_hold':MAX_HOLD,'cost_bps':list(COST_BPS),'minimum_resolved':MIN_RESOLVED,'filter_window_policy':'strictly_pre_impulse_v1'}
    ch=_hash(config); events=[]; locked_until=-1
    for i,b in enumerate(bars):
        snap=_hash([asdict(x) for x in bars[max(0,i-55):i+1]])
        eid='IMR02-'+_hash({'version':FAMILY_VERSION,'timestamp':b.timestamp,'snapshot':snap,'config':ch})[:24]
        base={'schema':'hes_imr_02_journal_event_v1','event_id':eid,'hypothesis_id':HYPOTHESIS_ID,'family_id':FAMILY_ID,'family_version':FAMILY_VERSION,'source':SOURCE,'symbol':SYMBOL,'timeframe':TIMEFRAME,'observed_at':datetime.fromtimestamp(b.timestamp+BAR,timezone.utc).isoformat(),'signal_open_time':b.timestamp,'snapshot_sha256':snap,'config_sha256':ch,'research_only':True,'candidate_generation_authorized':False,'mother_selection_eligible':False,'confirmation_approved':False,'risk_approved':False,'execution_enabled':False,'orders_placed':False,'base_volume_used':False,'quote_volume_used':False,'vwap_used':False,'cost_model_verified':False}
        if i<AUTOCORR_WINDOW+IMPULSE_BARS+2:
            events.append({**base,'decision':'NO_TRADE','reason_codes':['INSUFFICIENT_HISTORY'],'candidate':None,'outcome':None}); continue
        if i<=locked_until:
            events.append({**base,'decision':'NO_TRADE','reason_codes':['NON_OVERLAPPING_EVENT_LOCK'],'candidate':None,'outcome':None}); continue
        # Return indices are close-to-close returns; all filters are computed strictly before the 3-bar impulse.
        prior_corr, prior_er_returns=_prior_return_windows(rs,i)
        corr=_corr(prior_corr[:-1],prior_corr[1:])
        prior_er=_er(prior_er_returns)
        impulse=rs[i-IMPULSE_BARS:i]
        atr=_atr(bars,i)
        reasons=[]
        if corr is None or prior_er is None or atr is None:
            events.append({**base,'decision':'NO_TRADE','reason_codes':['FEATURE_UNAVAILABLE'],'candidate':None,'outcome':None}); continue
        direction=None
        same_up=all(x>0 for x in impulse); same_down=all(x<0 for x in impulse)
        displacement=abs(bars[i].close-bars[i-IMPULSE_BARS].close)
        if corr>AUTOCORR_MAX: reasons.append('LAG1_AUTOCORRELATION_NOT_NEGATIVE_ENOUGH')
        if prior_er>ER_MAX: reasons.append('PRIOR_EFFICIENCY_RATIO_TOO_HIGH')
        if not (same_up or same_down): reasons.append('THREE_BAR_IMPULSE_NOT_UNIDIRECTIONAL')
        if displacement<IMPULSE_ATR_MIN*atr: reasons.append('THREE_BAR_IMPULSE_TOO_SMALL')
        if reasons:
            events.append({**base,'decision':'NO_TRADE','reason_codes':reasons,'candidate':None,'outcome':None,'diagnostics':{'lag1_autocorrelation':round(corr,8),'prior_er24':round(prior_er,8),'impulse_displacement_atr':round(displacement/atr,8)}}); continue
        direction='SHORT' if same_up else 'LONG'
        outcome=_replay(bars,i,direction,atr)
        candidate={'direction':direction,'lag1_autocorrelation':round(corr,8),'prior_er24':round(prior_er,8),'impulse_displacement':round(displacement,8),'impulse_displacement_atr':round(displacement/atr,8),'signal_atr14':round(atr,8),'entry_method':'NEXT_CONTIGUOUS_1H_OPEN','stop_distance_atr':STOP_ATR,'target_distance_atr':TARGET_ATR,'max_holding_bars':MAX_HOLD}
        events.append({**base,'decision':'CANDIDATE_'+direction,'reason_codes':['NEGATIVE_LAG1_SERIAL_DEPENDENCE','LOW_PRIOR_DIRECTIONAL_EFFICIENCY','THREE_BAR_IMPULSE_FADE'],'candidate':candidate,'outcome':outcome})
        if outcome.get('exit_index') is not None: locked_until=int(outcome['exit_index'])
    cand=[x for x in events if x['decision'].startswith('CANDIDATE_')]
    metrics={str(x):_metrics(cand,x) for x in COST_BPS}
    resolved=metrics['15']['resolved_events']; avg=metrics['15']['mean_net_r']
    gate='INSUFFICIENT_DEVELOPMENT_EVENTS' if resolved<MIN_RESOLVED else ('DEVELOPMENT_EDGE_NOT_DEMONSTRATED' if avg is None or avg<=0 else 'DEVELOPMENT_GATE_PASSED_PENDING_VALIDATION')
    report={'schema':'hes_imr_02_development_report_v1','hypothesis_id':HYPOTHESIS_ID,'family_version':FAMILY_VERSION,'source':SOURCE,'symbol':SYMBOL,'timeframe':TIMEFRAME,'input_candles':len(bars),'journal_events':len(events),'candidate_events':len(cand),'no_trade_events':len(events)-len(cand),'resolved_events_15bp':resolved,'minimum_resolved_events':MIN_RESOLVED,'cost_sensitivity':metrics,'development_gate':gate,'validation_run':False,'prospective_holdout_started':False,'config':config,'config_sha256':ch,'input_snapshot_sha256':_hash([asdict(x) for x in bars]),'base_volume_used':False,'quote_volume_used':False,'vwap_used':False,'candidate_generation_authorized':False,'mother_selection_eligible':False,'execution_enabled':False,'orders_placed':False,'limitations':['5/10/15/30 bp are cost stress assumptions, not verified fills or fees.','Development only; no Validation or prospective holdout is claimed.']}
    return events,report
