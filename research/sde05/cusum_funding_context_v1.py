"""SDE-05 CUSUM drift-event strategy; research-only."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd

SIGNAL_SECONDS = 4 * 60 * 60
BAR15_SECONDS = 15 * 60
CUSUM_LOOKBACK = 24
CUSUM_DRIFT_K = 0.5
CUSUM_THRESHOLD_H = 2.5
FUNDING_LOOKBACK = 90
FUNDING_VETO_Z = 1.5
FUNDING_LATENCY_SECONDS = 300
FUNDING_MAX_AGE_SECONDS = 8 * 60 * 60 + 3
ATR_PERIOD = 14
STOP_ATR = 1.50
TARGET_ATR = 1.25
MAX_HOLD_4H = 6
MAX_HOLD_15M = MAX_HOLD_4H * 16
MIN_STOP_PCT = 0.0025

def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)

def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()

def hash_chain(records: list[dict]) -> list[dict]:
    prev="0"*64; out=[]
    for raw in records:
        rec=dict(raw); rec["previous_event_hash"]=prev
        digest=hashlib.sha256(canonical_json(rec).encode()).hexdigest()
        rec["event_hash"]=digest; out.append(rec); prev=digest
    return out

def funding_zscore(current: float, previous: list[float] | np.ndarray) -> float | None:
    if len(previous)!=FUNDING_LOOKBACK: return None
    a=np.asarray(previous,dtype=float)
    if not np.isfinite(a).all() or not np.isfinite(current): return None
    sd=float(a.std(ddof=0))
    if sd<=np.finfo(float).eps*max(1.0,abs(float(a.mean()))): return None
    return float((current-float(a.mean()))/sd)

def cusum_update(pos: float, neg: float, ret: float, sigma: float):
    if not np.isfinite(sigma) or sigma<=0:
        return "SIGMA_ZERO",0.0,0.0,0.0,0.0
    p=max(0.0,pos+ret-CUSUM_DRIFT_K*sigma)
    n=min(0.0,neg+ret+CUSUM_DRIFT_K*sigma)
    long_hit=p>=CUSUM_THRESHOLD_H*sigma
    short_hit=n<=-CUSUM_THRESHOLD_H*sigma
    if long_hit and short_hit:
        return "AMBIGUOUS",0.0,0.0,p,n
    if long_hit:
        return "LONG",0.0,0.0,p,n
    if short_hit:
        return "SHORT",0.0,0.0,p,n
    return None,p,n,p,n


def build_4h_bars(signal15: pd.DataFrame) -> pd.DataFrame:
    """Aggregate only exact, complete UTC 16x15m buckets; missing bucket resets CUSUM downstream."""
    if not isinstance(signal15.index,pd.DatetimeIndex) or signal15.index.tz is None:
        raise ValueError("timezone-aware 15m index required")
    rows=[]
    for bucket,group in signal15.groupby(signal15.index.floor("4h"),sort=True):
        expected=pd.date_range(bucket,periods=16,freq="15min")
        if not group.index.equals(expected):
            continue
        rows.append({
            "timestamp":bucket,"open":float(group.open.iloc[0]),"high":float(group.high.max()),
            "low":float(group.low.min()),"close":float(group.close.iloc[-1]),
            "volume":float(group.volume.sum()),"last_15m_timestamp":group.index[-1],
        })
    if not rows:
        return pd.DataFrame(columns=["open","high","low","close","volume","last_15m_timestamp"],
                            index=pd.DatetimeIndex([],tz="UTC",name="timestamp"))
    return pd.DataFrame(rows).set_index("timestamp").sort_index()

def funding_context(funding: pd.DataFrame, signal_close: pd.Timestamp) -> dict:
    cutoff=signal_close-pd.Timedelta(seconds=FUNDING_LATENCY_SECONDS)
    i=int(funding.index.searchsorted(cutoff,side="right")-1)
    if i<0: return {"ok":False,"reason":"FUNDING_NOT_YET_AVAILABLE"}
    event_time=funding.index[i]
    age=(signal_close-event_time).total_seconds()
    if age>FUNDING_MAX_AGE_SECONDS:
        return {"ok":False,"reason":"FUNDING_CONTEXT_STALE","funding_timestamp":event_time.isoformat(),"age_seconds":age}
    if i<FUNDING_LOOKBACK:
        return {"ok":False,"reason":"FUNDING_WARMUP","funding_timestamp":event_time.isoformat()}
    current=float(funding.rate.iloc[i])
    previous=funding.rate.iloc[i-FUNDING_LOOKBACK:i].astype(float).to_numpy()
    z=funding_zscore(current,previous)
    if z is None:
        return {"ok":False,"reason":"FUNDING_ZSCORE_UNDEFINED","funding_timestamp":event_time.isoformat()}
    return {"ok":True,"reason":"FUNDING_CONTEXT_AVAILABLE","funding_timestamp":event_time.isoformat(),
            "funding_rate":current,"funding_zscore":z,"funding_age_seconds":age}

def _atr_wilder(bars: pd.DataFrame) -> pd.Series:
    prev=bars.close.shift(1)
    tr=pd.concat([bars.high-bars.low,(bars.high-prev).abs(),(bars.low-prev).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/ATR_PERIOD,adjust=False,min_periods=ATR_PERIOD).mean()

def generate_decisions(signal15: pd.DataFrame, execution: pd.DataFrame, mark: pd.DataFrame,
                        funding: pd.DataFrame, prereg_sha256: str) -> tuple[list[dict],dict,pd.DataFrame]:
    h4=build_4h_bars(signal15)
    if h4.empty: raise ValueError("no complete 4h bars")
    if funding.index.has_duplicates or not funding.index.is_monotonic_increasing:
        raise ValueError("funding timestamps must be unique and increasing")
    if not execution.index.equals(mark.index):
        raise ValueError("execution/mark timestamps must match")
    atr=_atr_wilder(h4)
    contiguous = h4.index.to_series().diff().dt.total_seconds().eq(SIGNAL_SECONDS)
    returns=np.log(h4.close/h4.close.shift(1)).where(contiguous)
    sigma=returns.shift(1).rolling(CUSUM_LOOKBACK,min_periods=CUSUM_LOOKBACK).std(ddof=0)
    records=[]; candidates={}
    pos=0.0; neg=0.0; previous_time=None
    for j,(ts,row) in enumerate(h4.iterrows()):
        close_time=ts+pd.Timedelta(hours=4)
        gap_detected = previous_time is not None and (ts-previous_time).total_seconds()!=SIGNAL_SECONDS
        if gap_detected:
            pos=neg=0.0
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "status":"DATA_GAP_RESET","reason":"NONCONTIGUOUS_4H_BUCKET",
                            "preregistration_sha256":prereg_sha256})
        previous_time=ts
        if gap_detected:
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"RETURN_SPANS_DATA_GAP","preregistration_sha256":prereg_sha256})
            continue
        sig=float(sigma.iloc[j]) if pd.notna(sigma.iloc[j]) else None
        a=float(atr.iloc[j]) if pd.notna(atr.iloc[j]) else None
        if sig is None or a is None or a<=0:
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"CUSUM_OR_ATR_WARMUP","preregistration_sha256":prereg_sha256})
            continue
        if sig<=0:
            pos=neg=0.0
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"CUSUM_SIGMA_ZERO_RESET","preregistration_sha256":prereg_sha256})
            continue
        r=float(returns.iloc[j])
        direction,pos,neg,pos_before_reset,neg_before_reset=cusum_update(pos,neg,r,sig)
        if direction=="AMBIGUOUS":
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"CUSUM_BOTH_SIDES_AMBIGUOUS","return":r,"sigma_prior24":sig,
                            "cusum_positive_before_reset":pos_before_reset,
                            "cusum_negative_before_reset":neg_before_reset,"atr14":a,
                            "preregistration_sha256":prereg_sha256})
            continue
        if direction=="SIGMA_ZERO":
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"CUSUM_SIGMA_ZERO_RESET","preregistration_sha256":prereg_sha256})
            continue
        if direction is None:
            records.append({"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
                            "signal_close_time":close_time.isoformat(),"status":"NO_TRADE",
                            "reason":"CUSUM_THRESHOLD_NOT_CROSSED","return":r,"sigma_prior24":sig,
                            "cusum_positive":pos,"cusum_negative":neg,"atr14":a,
                            "preregistration_sha256":prereg_sha256})
            continue
        fc=funding_context(funding,close_time)
        base={"schema":"hes_sde05_decision_v1","event_time":ts.isoformat(),
              "signal_close_time":close_time.isoformat(),"direction":direction,"return":r,
              "sigma_prior24":sig,"cusum_positive_before_reset":pos_before_reset,
              "cusum_negative_before_reset":neg_before_reset,"atr14":a,
              "preregistration_sha256":prereg_sha256,**fc}
        if not fc["ok"]:
            records.append({**base,"status":"NO_TRADE","reason":fc["reason"]}); continue
        z=float(fc["funding_zscore"])
        if (direction=="LONG" and z>=FUNDING_VETO_Z) or (direction=="SHORT" and z<=-FUNDING_VETO_Z):
            records.append({**base,"status":"CROWDED_SIDE_VETO","reason":"FUNDING_EXTREME_AGAINST_ENTRY"}); continue
        last15=pd.Timestamp(row.last_15m_timestamp)
        signal_idx=int(signal15.index.get_indexer([last15])[0])
        entry_idx=signal_idx+1
        if entry_idx<=0 or entry_idx>=len(signal15) or signal15.index[entry_idx] != close_time:
            records.append({**base,"status":"CENSORED","reason":"NEXT_4H_ENTRY_BAR_MISSING"}); continue
        expected=pd.date_range(close_time,periods=MAX_HOLD_15M,freq="15min")
        actual=signal15.index[entry_idx:entry_idx+MAX_HOLD_15M]
        if len(actual)!=MAX_HOLD_15M or not actual.equals(expected):
            records.append({**base,"status":"CENSORED","reason":"OUTCOME_HORIZON_CROSSES_DATA_GAP_OR_PERIOD_END"}); continue
        entry=float(signal15.open.iloc[entry_idx])
        side=1 if direction=="LONG" else -1
        stop=entry-side*STOP_ATR*a
        target=entry+side*TARGET_ATR*a
        stop_pct=abs(entry-stop)/entry
        if stop_pct<MIN_STOP_PCT:
            records.append({**base,"status":"RISK_REJECTED","reason":"STOP_DISTANCE_BELOW_0_25_PERCENT",
                            "entry_time":close_time.isoformat(),"stop_pct":stop_pct}); continue
        cid=hashlib.sha256(f"{ts.isoformat()}|{direction}|{prereg_sha256}".encode()).hexdigest()[:24]
        custom={"direction":direction,"stop":stop,"target":target,"regime":"CUSUM_DRIFT",
                "family":"SDE05_CUSUM_FUNDING_CONTEXT","candidate_id":cid,
                "signal_time":close_time.isoformat(),"signal_slot_time":last15.isoformat(),
                "entry_time":close_time.isoformat()}
        candidates[signal_idx]=custom
        records.append({**base,"status":"CANDIDATE","reason":"CUSUM_DRIFT_WITH_FUNDING_CONTEXT",
                        "candidate_id":cid,"entry_time":close_time.isoformat(),
                        "stop":stop,"target":target,"stop_distance":abs(entry-stop),
                        "target_distance":abs(target-entry),"stop_pct":stop_pct})
    return records,candidates,h4

def wilson_interval(wins:int,n:int,z:float=1.959963984540054):
    if n<=0: return None
    p=wins/n; den=1+z*z/n
    center=(p+z*z/(2*n))/den
    half=z*((p*(1-p)/n+z*z/(4*n*n))**0.5)/den
    return [center-half,center+half]
