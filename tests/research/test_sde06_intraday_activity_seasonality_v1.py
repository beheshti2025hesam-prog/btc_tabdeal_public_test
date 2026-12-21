from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"research"/"sde06"))
sys.path.insert(0,str(ROOT/"scripts"))
import intraday_activity_seasonality_v1 as sde06
import run_sde06_intraday_activity_seasonality_audit_v1 as runner


def make_frame(days=14,start="2023-01-02T00:00:00Z"):
    idx=pd.date_range(start,periods=days*288,freq="5min")
    rows=[]; close=100.0
    for ts in idx:
        weekend=ts.day_of_week>=5
        volume=(0.8 if weekend else 1.0)*(2.0 if ts.hour==16 else 1.0)
        ret=(0.00008 if weekend else 0.0001)*(2.0 if ts.hour==16 else 1.0)
        op=close; close=op*np.exp(ret)
        rows.append({"open":op,"high":max(op,close)*1.0001,"low":min(op,close)*0.9999,
                     "close":close,"volume":volume})
    return pd.DataFrame(rows,index=idx)


def test_daily_profiles_require_full_days_and_normalize_shares():
    df=sde06.prepare_bars(make_frame(days=2))
    daily,excluded=sde06.build_daily_profiles(df)
    assert len(daily)==1
    assert len(excluded)==1
    assert abs(sum(daily.iloc[0][f"volume_share_{h:02d}"] for h in range(24))-1)<1e-12
    assert abs(sum(daily.iloc[0][f"rv_share_{h:02d}"] for h in range(24))-1)<1e-12
    assert daily.iloc[0]["volume_share_16"] > (1-daily.iloc[0]["volume_share_16"])/23


def test_weekly_profiles_exclude_incomplete_weeks():
    df=sde06.prepare_bars(make_frame(days=14))
    daily,_=sde06.build_daily_profiles(df)
    weekly,excluded=sde06.build_weekly_profiles(df)
    assert len(daily)==13
    assert len(weekly)==1
    assert len(excluded)==1
    assert abs(sum(weekly.iloc[0][f"volume_share_{h:03d}"] for h in range(168))-1)<1e-12


def test_gap_invalidates_next_return_and_incomplete_day():
    frame=make_frame(days=3)
    gap=frame.index[288+50]
    frame=frame.drop(index=gap)
    df=sde06.prepare_bars(frame)
    next_bar=gap+pd.Timedelta(minutes=5)
    assert pd.isna(df.loc[next_bar,"rv_component"])
    daily,excluded=sde06.build_daily_profiles(df)
    assert len(daily)==1
    assert len(excluded)==2


def test_holm_adjustment_is_monotone_and_preserves_nulls():
    got=sde06.holm_adjust({"a":0.01,"b":0.04,"c":0.03,"d":None})
    assert got["a"]==0.03
    assert got["c"]==0.06
    assert got["b"]==0.06
    assert got["d"] is None


def test_week_block_bootstrap_and_sign_flip_are_deterministic():
    x=np.array([0.1,0.2,0.15,0.08,0.11,0.17,0.13,0.09,0.12,0.14])
    assert sde06.bootstrap_ci(x,n_boot=500,seed=12)==sde06.bootstrap_ci(x,n_boot=500,seed=12)
    p1=sde06.sign_flip_pvalue(x,n_perm=1000,seed=13)
    p2=sde06.sign_flip_pvalue(x,n_perm=1000,seed=13)
    assert p1==p2 and 0<=p1<=1


def test_full_audit_is_descriptive_and_never_generates_strategy_candidates():
    frame=make_frame(days=104*7)
    result=sde06.run_audit(frame,n_boot=300,n_perm=500)
    summary=result["summary"]
    assert summary["decision"]=="ROBUST_ACTIVITY_OR_VOLATILITY_SEASONALITY_SUPPORTED"
    assert summary["complete_week_blocks_primary"]>=100
    assert all(n>=12 for test in summary["primary_tests"].values()
               for n in test["yearly_week_block_counts"].values())
    assert summary["directional_returns_used"] is False
    assert summary["strategy_outcomes_used"] is False
    assert summary["true_liquidity_measured"] is False
    assert summary["strategy_scored"] is False
    assert summary["candidate_generated"] is False
    assert summary["sde_confirmatory_hypothesis_slot_consumed"] is False
    assert len(result["hour_of_day_profile"])==24
    assert len(result["hour_of_week_profile"])==168


def test_preregistration_and_data_manifest_hashes_are_frozen():
    import hashlib,json
    prereg=ROOT/"docs/research/SDE06_INTRADAY_ACTIVITY_SEASONALITY_AUDIT_PREREGISTRATION_V1_2026-12-21.md"
    manifest=ROOT/"evidence/sde05_development_2023_2024/normalized_data_manifest.json"
    assert hashlib.sha256(prereg.read_bytes()).hexdigest()==runner.EXPECTED_PREREG_SHA256
    assert hashlib.sha256(manifest.read_bytes()).hexdigest()==runner.EXPECTED_DATA_MANIFEST_SHA256
    data=json.loads(manifest.read_text())
    assert data["period_utc"]==["2023-01-01","2024-12-31"]
    assert data["historical_2025_2026_read"] is False
