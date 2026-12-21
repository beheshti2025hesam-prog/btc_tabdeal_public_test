from __future__ import annotations
import numpy as np
import pandas as pd

BAR_SECONDS=300
BARS_PER_DAY=288
BARS_PER_HOUR=12
BARS_PER_WEEK=2016
HOURS_PER_WEEK=168
HOURS_PER_DAY=24
PRIMARY_HOUR_UTC=16


def prepare_bars(frame: pd.DataFrame) -> pd.DataFrame:
    required={"open","high","low","close","volume"}
    if not required.issubset(frame.columns):
        raise ValueError(f"missing OHLCV columns: {sorted(required-set(frame.columns))}")
    df=frame[list(required)].copy().sort_index()
    if not isinstance(df.index,pd.DatetimeIndex) or df.index.tz is None:
        raise ValueError("timestamps must be timezone-aware UTC")
    if str(df.index.tz)!="UTC":
        df.index=df.index.tz_convert("UTC")
    if df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise ValueError("timestamps must be unique and increasing")
    if any(int(ts.timestamp())%BAR_SECONDS for ts in df.index):
        raise ValueError("timestamps must align to the 5-minute UTC grid")
    values=df[["open","high","low","close","volume"]].astype(float)
    if not np.isfinite(values.to_numpy()).all():
        raise ValueError("OHLCV contains non-finite values")
    if (values[["open","high","low","close"]]<=0).any().any() or (values["volume"]<0).any():
        raise ValueError("OHLC prices must be positive and volume nonnegative")
    if (values["high"]<values[["open","close","low"]].max(axis=1)).any():
        raise ValueError("invalid high")
    if (values["low"]>values[["open","close","high"]].min(axis=1)).any():
        raise ValueError("invalid low")
    df=values
    delta=df.index.to_series().diff().dt.total_seconds()
    logret=np.log(df["close"]/df["close"].shift(1))
    df["rv_component"]=(logret.pow(2)).where(delta.eq(BAR_SECONDS))
    df["range_pct"]=(df["high"]-df["low"])/df["close"]
    df["date"]=df.index.floor("D")
    df["hour"]=df.index.hour
    df["dow"]=df.index.day_of_week
    df["week_start"]=df["date"]-pd.to_timedelta(df["dow"],unit="D")
    df["hour_of_week"]=df["dow"]*24+df["hour"]
    return df


def build_daily_profiles(df:pd.DataFrame):
    rows=[]; excluded=[]
    for date,g in df.groupby("date",sort=True):
        counts=g.groupby("hour").size().reindex(range(24),fill_value=0)
        if len(g)!=BARS_PER_DAY or not (counts==BARS_PER_HOUR).all() or not np.isfinite(g["rv_component"]).all():
            excluded.append({"date":date.isoformat(),"rows":len(g),"reason":"INCOMPLETE_DAY_OR_RETURN_GAP"})
            continue
        row={"date":date.isoformat(),"year":int(date.year),"week_start":g["week_start"].iloc[0].isoformat(),
             "dow":int(date.day_of_week),"total_volume":float(g["volume"].sum()),
             "total_rv":float(g["rv_component"].sum()),"total_range_pct":float(g["range_pct"].sum())}
        if row["total_volume"]<=0 or row["total_rv"]<=0:
            excluded.append({"date":date.isoformat(),"rows":len(g),"reason":"ZERO_DAILY_ACTIVITY"})
            continue
        for hour,h in g.groupby("hour",sort=True):
            vol=float(h["volume"].sum()); rv=float(h["rv_component"].sum())
            row[f"volume_hour_{hour:02d}"]=vol
            row[f"rv_hour_{hour:02d}"]=rv
            row[f"range_volume_hour_{hour:02d}"]=float(h["range_pct"].sum()/max(vol,1e-12))
            row[f"volume_share_{hour:02d}"]=vol/row["total_volume"]
            row[f"rv_share_{hour:02d}"]=rv/row["total_rv"]
        rows.append(row)
    return pd.DataFrame(rows),excluded


def build_weekly_profiles(df:pd.DataFrame):
    rows=[]; excluded=[]
    for week,g in df.groupby("week_start",sort=True):
        counts=g.groupby("hour_of_week").size().reindex(range(HOURS_PER_WEEK),fill_value=0)
        if len(g)!=BARS_PER_WEEK or not (counts==BARS_PER_HOUR).all() or not np.isfinite(g["rv_component"]).all():
            excluded.append({"week_start":week.isoformat(),"rows":len(g),"reason":"INCOMPLETE_WEEK_OR_RETURN_GAP"})
            continue
        total_volume=float(g["volume"].sum()); total_rv=float(g["rv_component"].sum())
        if total_volume<=0 or total_rv<=0:
            excluded.append({"week_start":week.isoformat(),"rows":len(g),"reason":"ZERO_WEEKLY_ACTIVITY"})
            continue
        row={"week_start":week.isoformat(),"year":int(week.year),"total_volume":total_volume,"total_rv":total_rv}
        grouped=g.groupby("hour_of_week",sort=True)
        for how,h in grouped:
            vol=float(h["volume"].sum()); rv=float(h["rv_component"].sum())
            row[f"volume_share_{how:03d}"]=vol/total_volume
            row[f"rv_share_{how:03d}"]=rv/total_rv
        rows.append(row)
    return pd.DataFrame(rows),excluded


def weekly_primary_effects(daily:pd.DataFrame)->pd.DataFrame:
    rows=[]
    for week,g in daily.groupby("week_start",sort=True):
        if len(g)!=7 or set(g["dow"].astype(int))!=set(range(7)):
            continue
        v16=g["volume_share_16"].to_numpy(float)
        r16=g["rv_share_16"].to_numpy(float)
        v16_effect=v16-(1.0-v16)/23.0
        r16_effect=r16-(1.0-r16)/23.0
        weekend=g[g["dow"].isin([5,6])]
        weekdays=g[g["dow"].isin([0,1,2,3,4])]
        if weekend.empty or weekdays.empty: continue
        rows.append({
            "week_start":week,"year":int(g["year"].iloc[0]),
            "hour16_volume_share_diff":float(v16_effect.mean()),
            "hour16_rv_share_diff":float(r16_effect.mean()),
            "weekend_volume_log_ratio":float(np.log(weekend["total_volume"].mean()/weekdays["total_volume"].mean())),
            "weekend_rv_log_ratio":float(np.log(weekend["total_rv"].mean()/weekdays["total_rv"].mean())),
        })
    return pd.DataFrame(rows)


def bootstrap_ci(values,n_boot=5000,seed=20261221):
    x=np.asarray(values,dtype=float); x=x[np.isfinite(x)]
    if len(x)<8: return None
    rng=np.random.default_rng(seed)
    draws=rng.choice(x,size=(n_boot,len(x)),replace=True).mean(axis=1)
    return [float(np.quantile(draws,0.025)),float(np.quantile(draws,0.975))]


def sign_flip_pvalue(values,n_perm=20000,seed=20261222):
    x=np.asarray(values,dtype=float); x=x[np.isfinite(x)]
    if len(x)<8: return None
    rng=np.random.default_rng(seed)
    observed=abs(float(x.mean()))
    exceed=0; done=0
    batch=1000
    while done<n_perm:
        n=min(batch,n_perm-done)
        signs=rng.choice(np.array([-1.0,1.0]),size=(n,len(x)))
        stats=np.abs((signs*x).mean(axis=1))
        exceed+=int((stats>=observed-1e-15).sum())
        done+=n
    return float((exceed+1)/(n_perm+1))


def holm_adjust(pvalues:dict[str,float|None])->dict[str,float|None]:
    valid=sorted([(k,float(v)) for k,v in pvalues.items() if v is not None],key=lambda z:z[1])
    out={k:None for k in pvalues}
    running=0.0; m=len(valid)
    for i,(key,p) in enumerate(valid):
        adjusted=min(1.0,(m-i)*p)
        running=max(running,adjusted)
        out[key]=float(running)
    return out


def profile_tables(daily:pd.DataFrame,weekly:pd.DataFrame):
    hod=[]
    for h in range(24):
        hod.append({"hour_utc":h,
            "mean_daily_volume_share":float(daily[f"volume_share_{h:02d}"].mean()),
            "mean_daily_rv_share":float(daily[f"rv_share_{h:02d}"].mean()),
            "mean_daily_range_per_volume_proxy":float(daily[f"range_volume_hour_{h:02d}"].mean()),
            "baseline_share":1/24})
    how=[]
    for h in range(168):
        how.append({"hour_of_week":h,"weekday_utc":h//24,"hour_utc":h%24,
            "mean_weekly_volume_share":float(weekly[f"volume_share_{h:03d}"].mean()),
            "mean_weekly_rv_share":float(weekly[f"rv_share_{h:03d}"].mean()),
            "baseline_share":1/168})
    return pd.DataFrame(hod),pd.DataFrame(how)


def run_audit(frame:pd.DataFrame,n_boot=5000,n_perm=20000):
    df=prepare_bars(frame)
    daily,excluded_days=build_daily_profiles(df)
    weekly,excluded_weeks=build_weekly_profiles(df)
    effects=weekly_primary_effects(daily)
    if len(effects)<20:
        raise ValueError("insufficient complete weekly blocks for the preregistered audit")
    cols={
        "hour16_volume_share_diff":"16UTC_VOLUME_SHARE",
        "hour16_rv_share_diff":"16UTC_REALIZED_VARIANCE_SHARE",
        "weekend_volume_log_ratio":"WEEKEND_VS_WEEKDAY_VOLUME",
        "weekend_rv_log_ratio":"WEEKEND_VS_WEEKDAY_REALIZED_VARIANCE",
    }
    raw_p={}
    tests={}
    for col,name in cols.items():
        x=effects[col].to_numpy(float)
        raw_p[name]=sign_flip_pvalue(x,n_perm=n_perm,seed=20261222+len(tests))
        year_groups=list(effects.groupby("year"))
        yearly={str(y):float(g[col].mean()) for y,g in year_groups}
        yearly_counts={str(y):int(len(g)) for y,g in year_groups}
        signs=[np.sign(v) for v in yearly.values() if v!=0]
        same_direction=(len(signs)==2 and signs[0]==signs[1]
                        and len(yearly_counts)==2 and all(n>=12 for n in yearly_counts.values()))
        tests[name]={"n_week_blocks":len(x),"mean_effect":float(x.mean()),
            "ci95_week_block_bootstrap":bootstrap_ci(x,n_boot=n_boot,seed=20261221+len(tests)),
            "p_value_sign_flip_two_sided":raw_p[name],"yearly_mean_effects":yearly,
            "yearly_week_block_counts":yearly_counts,
            "same_direction_2023_2024":bool(same_direction)}
    adjusted=holm_adjust(raw_p)
    supported=[]
    for name,t in tests.items():
        ci=t["ci95_week_block_bootstrap"]
        excludes_zero=bool(ci and (ci[0]>0 or ci[1]<0))
        ok=adjusted[name] is not None and adjusted[name]<0.05 and excludes_zero and t["same_direction_2023_2024"]
        t["p_value_holm_4_tests"]=adjusted[name]
        t["stable_primary_effect"]=bool(ok)
        if ok: supported.append(name)
    hod,how=profile_tables(daily,weekly)
    year_summary={}
    for y,g in daily.groupby("year"):
        year_summary[str(y)]={"complete_days":len(g),"mean_daily_volume":float(g.total_volume.mean()),
            "mean_daily_realized_variance":float(g.total_rv.mean())}
    decision="ROBUST_ACTIVITY_OR_VOLATILITY_SEASONALITY_SUPPORTED" if supported else "NO_ROBUST_SEASONALITY_EVIDENCE"
    return {"bars":df,"daily_profiles":daily,"weekly_profiles":weekly,"weekly_effects":effects,
        "hour_of_day_profile":hod,"hour_of_week_profile":how,
        "summary":{"decision":decision,"primary_tests":tests,"supported_primary_tests":supported,
            "complete_days":len(daily),"excluded_days":len(excluded_days),
            "complete_weeks":len(weekly),"excluded_weeks":len(excluded_weeks),
            "complete_week_blocks_primary":len(effects),"year_summary":year_summary,
            "excluded_day_examples":excluded_days[:20],"excluded_week_examples":excluded_weeks[:20],
            "directional_returns_used":False,"strategy_outcomes_used":False,
            "true_liquidity_measured":False,"strategy_scored":False,
            "candidate_generated":False,"sde_confirmatory_hypothesis_slot_consumed":False}}
