from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "sde05"))
sys.path.insert(0, str(ROOT / "scripts"))
import cusum_funding_context_v1 as sde05
import run_sde05_cusum_funding_context_v1 as runner
sys.path.insert(0, str(ROOT / "research" / "sde04"))
import shared_r3_futures_simulator_v2 as simulator
import funding_crowding_v1 as sde04


def make_market(n4h=220, event_idx=180, event_return=0.01, gap_15m=None):
    start = pd.Timestamp("2023-01-01T00:00:00Z")
    returns = np.array([0.0001 if i % 2 == 0 else -0.0001 for i in range(n4h)], dtype=float)
    returns[event_idx] = event_return
    closes = 1000.0 * np.exp(np.cumsum(returns))
    opens = np.r_[1000.0, closes[:-1]]
    rows = []
    idx = []
    for i in range(n4h):
        bucket = start + pd.Timedelta(hours=4*i)
        for q in range(16):
            p0 = opens[i] + (closes[i]-opens[i]) * (q/16)
            p1 = opens[i] + (closes[i]-opens[i]) * ((q+1)/16)
            for k in range(3):
                frac0 = k/3
                frac1 = (k+1)/3
                o = p0 + (p1-p0)*frac0
                c = p0 + (p1-p0)*frac1
                t = bucket + pd.Timedelta(minutes=15*q+5*k)
                idx.append(t)
                rows.append({"open":o,"high":max(o,c)*1.002,"low":min(o,c)*0.998,
                             "close":c,"volume":100.0})
    execution = pd.DataFrame(rows,index=pd.DatetimeIndex(idx))
    if gap_15m is not None:
        gap_time = start + pd.Timedelta(minutes=15*gap_15m)
        execution = execution.drop(index=[gap_time + pd.Timedelta(minutes=5*k) for k in range(3)])
    mark = execution[["open","high","low","close"]].copy()
    signal15 = execution.resample("15min",label="left",closed="left").agg(
        {"open":"first","high":"max","low":"min","close":"last","volume":"sum"})
    counts=execution.close.resample("15min",label="left",closed="left").count()
    signal15=signal15.loc[counts[counts==3].index].dropna()
    fidx=pd.date_range(start,periods=126,freq="8h")
    rates=[0.0001 if i%2==0 else 0.0002 for i in range(126)]
    rates[90]=0.00015
    funding=pd.DataFrame({"rate":rates},index=fidx)
    return signal15,execution,mark,funding


def test_build_4h_bars_requires_exactly_sixteen_complete_15m_bars():
    signal, _, _, _ = make_market(n4h=30,event_idx=25)
    bars=sde05.build_4h_bars(signal)
    assert len(bars)==30
    damaged=signal.drop(signal.index[16+3])
    damaged_bars=sde05.build_4h_bars(damaged)
    assert len(damaged_bars)==29
    assert pd.Timestamp("2023-01-01T04:00:00Z") not in damaged_bars.index


def test_funding_context_never_uses_event_at_or_after_signal_close():
    signal, execution, mark, funding=make_market()
    close=pd.Timestamp("2023-01-01T00:00:00Z")+pd.Timedelta(hours=4*180+4)
    future_time=close
    funding.loc[future_time]=0.0003
    funding=funding.sort_index()
    result=sde05.funding_context(funding,close)
    assert result["ok"] is True
    assert result["funding_timestamp"] == (close-pd.Timedelta(hours=4)).isoformat()
    assert abs(result["funding_zscore"]) < 1e-12


def test_cusum_emits_long_and_funding_is_only_a_same_side_veto():
    signal, execution, mark, funding=make_market()
    decisions,candidates,bars=sde05.generate_decisions(signal,execution,mark,funding,"a"*64)
    candidate_rows=[x for x in decisions if x.get("status")=="CANDIDATE"]
    assert len(candidate_rows)==1
    event=candidate_rows[0]
    assert event["direction"]=="LONG"
    assert event["funding_timestamp"]=="2023-01-31T00:00:00+00:00"
    assert abs(event["funding_zscore"]) < 1e-12
    signal_index=signal.index.get_loc(pd.Timestamp(event["entry_time"]))-1
    assert signal_index in candidates
    assert candidates[signal_index]["direction"]=="LONG"
    assert candidates[signal_index]["stop"] < signal.open.iloc[signal_index+1] < candidates[signal_index]["target"]


def test_extreme_positive_funding_vetoes_long_without_reversing_direction():
    signal, execution, mark, funding=make_market()
    # Event at the CUSUM signal close is not available; latest prior event is used.
    signal_close=pd.Timestamp("2023-01-01T00:00:00Z")+pd.Timedelta(hours=4*180+4)
    prior_idx=int(funding.index.searchsorted(signal_close-pd.Timedelta(minutes=5),side="right")-1)
    funding.iloc[prior_idx,funding.columns.get_loc("rate")]=0.0003
    decisions,candidates,_=sde05.generate_decisions(signal,execution,mark,funding,"b"*64)
    veto=[x for x in decisions if x.get("status")=="CROWDED_SIDE_VETO"]
    assert len(veto)==1
    assert veto[0]["direction"]=="LONG"
    assert veto[0]["funding_zscore"]>=1.5
    assert not candidates


def test_gap_resets_cusum_and_invalidates_gap_spanning_return():
    signal, execution, mark, funding=make_market(n4h=220,event_idx=180,gap_15m=16*100+3)
    decisions,_,bars=sde05.generate_decisions(signal,execution,mark,funding,"c"*64)
    reset=[x for x in decisions if x.get("status")=="DATA_GAP_RESET"]
    assert reset
    after_gap=[x for x in decisions if x.get("reason")=="RETURN_SPANS_DATA_GAP"]
    assert after_gap
    # The first valid post-gap sigma cannot use the gap-spanning return.
    gap_open=pd.Timestamp("2023-01-01T00:00:00Z")+pd.Timedelta(hours=4*101)
    j=bars.index.get_loc(gap_open)
    assert pd.isna(np.log(bars.close.iloc[j]/bars.close.iloc[j-1])) or (bars.index[j]-bars.index[j-1]).total_seconds()!=14400


def test_cusum_simultaneous_two_sided_cross_is_ambiguous_and_resets():
    direction,pos,neg,pos_pre,neg_pre=sde05.cusum_update(0.3,-0.3,0.0,0.01)
    assert direction=="AMBIGUOUS"
    assert pos==0.0 and neg==0.0
    assert pos_pre>=sde05.CUSUM_THRESHOLD_H*0.01
    assert neg_pre<=-sde05.CUSUM_THRESHOLD_H*0.01


def test_funding_zscore_requires_exact_prior_90_and_nonzero_variance():
    assert sde05.funding_zscore(0.1,[0.1]*90) is None
    previous=[0.1 if i%2==0 else 0.2 for i in range(90)]
    assert abs(sde05.funding_zscore(0.15,previous)) < 1e-12


def test_preregistration_and_development_manifest_hashes_are_frozen():
    import hashlib
    prereg=ROOT/"docs/research/SDE05_CUSUM_FUNDING_CONTEXT_PREREGISTRATION_V1_2026-12-21.md"
    manifest=ROOT/"evidence/sde05_development_2023_2024/normalized_data_manifest.json"
    assert hashlib.sha256(prereg.read_bytes()).hexdigest()==runner.EXPECTED_PREREG_SHA256
    assert hashlib.sha256(manifest.read_bytes()).hexdigest()==runner.EXPECTED_DATA_MANIFEST_SHA256
    data=json.loads(manifest.read_text())
    assert data["period_utc"]==["2023-01-01","2024-12-31"]
    assert data["historical_2025_2026_read"] is False


def test_shared_r3_simulator_executes_sde05_candidate_with_5m_mark_and_funding():
    signal,execution,mark,funding=make_market()
    decisions,candidates,_=sde05.generate_decisions(signal,execution,mark,funding,"d"*64)
    cost={"fee":0.00110,"slip":0.00050}
    cfg=simulator.Cfg(leverage=1.0,risk_pct=0.0025,fee=cost["fee"],slip=cost["slip"],mmr=0.003,
        atr_sl=1.0,tp_r=1.0,max_hold=sde05.MAX_HOLD_15M,min_stop_pct=sde05.MIN_STOP_PCT,
        daily_loss=1.0,max_consec_loss=1000,cooldown_bars=0,start_equity=1000.0)
    trades,nonfills=sde04.run_split("DEVELOPMENT_2023_2024",signal,execution,mark,funding,
                                    candidates,cfg,simulator)
    assert len(trades)==1
    assert not nonfills
    assert trades[0]["candidate_id"] in {x["candidate_id"] for x in decisions if x.get("status")=="CANDIDATE"}
    assert trades[0]["entry_time"]==pd.Timestamp("2023-01-31T04:00:00Z")
    assert trades[0]["reason"]=="time"
