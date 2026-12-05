#!/usr/bin/env python3
"""Deterministic, read-only HES strategy-family replay v1.

The 90d dataset is previously inspected exploratory data, never an OOS holdout.
The sealed forward window is evaluated only after its review_not_before_utc.
SHORT outcomes are not scored from Spot candles. No orders are possible.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, math, statistics, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "releases/f5d505567522555ee1be9c260e83085347515721"
sys.path.insert(0, str(RELEASE))
sys.path.insert(0, str(ROOT))
from scripts.analyze_gateio_snapshot_v1 import snapshot
from forward.strategy_policy_v2 import evaluate as evaluate_breakout
from forward.range_opportunity_policy_v1 import RangeSnapshot, evaluate_range_candidate
from forward.range_band_reversion_policy_v1 import RangeBandSnapshot, evaluate_range_band_candidate

DATA_MANIFEST = ROOT / "evidence/research/gateio_btcusdt_90d_20261104/manifest.json"
FORWARD_MANIFEST = ROOT / "evidence/research/strategy_family_forward_20261112/manifest.json"
COSTS_BPS = (10, 20, 30, 50)
MAX_HOLD = 96
FAMILIES = ("trend_breakout", "trend_pullback", "range_sweep_reclaim", "range_band_reentry")

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def read_jsonl(path: Path) -> list[dict]:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    if not rows:
        raise ValueError(f"EMPTY_DATA:{path}")
    return rows

def validate_rows(rows: list[dict], tf: str, expected_hash: str | None = None, path: Path | None = None) -> None:
    if expected_hash and path and sha(path.read_bytes()) != expected_hash:
        raise ValueError(f"DATA_HASH_MISMATCH:{tf}")
    previous = None
    step = {"15m":900, "1h":3600, "4h":14400}[tf]
    for row in rows:
        if row.get("source") != "gateio_public_spot" or row.get("symbol") != "BTC_USDT" or row.get("timeframe") != tf or row.get("closed") is not True:
            raise ValueError(f"DATA_SCOPE_OR_CLOSED_INVALID:{tf}")
        stamp = int(row["open_time"])
        if previous is not None and stamp - previous != step:
            raise ValueError(f"DATA_GAP_OR_DUPLICATE:{tf}:{previous}:{stamp}")
        previous = stamp

def ema_series(values: list[float], period: int) -> list[float]:
    alpha = 2.0 / (period + 1.0)
    out, current = [], values[0]
    for value in values:
        current = alpha * value + (1.0 - alpha) * current
        out.append(current)
    return out

def rsi_series(values: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) <= period: return out
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = [max(x, 0.0) for x in changes]; losses = [max(-x, 0.0) for x in changes]
    ag, al = sum(gains[:period])/period, sum(losses[:period])/period
    def val(a, b): return 100.0 if b == 0 else 100.0 - 100.0/(1.0+a/b)
    out[period] = val(ag, al)
    for i in range(period, len(gains)):
        ag = (ag*(period-1)+gains[i])/period; al = (al*(period-1)+losses[i])/period
        out[i+1] = val(ag, al)
    return out

def mfi_series(rows: list[dict], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(rows)
    tp = [(float(x["high"])+float(x["low"])+float(x["close"]))/3 for x in rows]
    for end in range(period, len(rows)):
        pos = neg = 0.0
        for j in range(end-period+1, end+1):
            flow = tp[j] * float(rows[j]["volume"])
            if tp[j] > tp[j-1]: pos += flow
            elif tp[j] < tp[j-1]: neg += flow
        out[end] = 50.0 if pos == neg == 0 else 100.0 if neg == 0 else 0.0 if pos == 0 else 100.0/(1.0+neg/pos)
    return out

def atr_series(rows: list[dict], period: int = 14) -> list[float | None]:
    tr = [None]
    for i in range(1, len(rows)):
        h,l,pc = float(rows[i]["high"]),float(rows[i]["low"]),float(rows[i-1]["close"])
        tr.append(max(h-l,abs(h-pc),abs(l-pc)))
    out: list[float | None] = [None]*len(rows)
    for i in range(period, len(rows)):
        out[i] = sum(float(x) for x in tr[i-period+1:i+1])/period
    return out

def adx_series(rows: list[dict], period: int = 14) -> list[float | None]:
    n=len(rows); out: list[float | None]=[None]*n
    if n < 2*period+1: return out
    trs=[]; plus=[]; minus=[]
    for i in range(1,n):
        h,l,ph,pl,pc = float(rows[i]["high"]),float(rows[i]["low"]),float(rows[i-1]["high"]),float(rows[i-1]["low"]),float(rows[i-1]["close"])
        up,down=h-ph,pl-l
        plus.append(up if up>down and up>0 else 0.0); minus.append(down if down>up and down>0 else 0.0)
        trs.append(max(h-l,abs(h-pc),abs(l-pc)))
    st,sp,sm=sum(trs[:period]),sum(plus[:period]),sum(minus[:period])
    dx=[]
    for i in range(period-1,len(trs)):
        if i>period-1:
            st=st-st/period+trs[i]; sp=sp-sp/period+plus[i]; sm=sm-sm/period+minus[i]
        pdi=100*sp/st if st else 0; mdi=100*sm/st if st else 0
        dx.append(100*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi else 0)
        if len(dx)>=period:
            a=sum(dx[:period])/period
            for d in dx[period:]: a=(a*(period-1)+d)/period
            out[i+1]=a
    return out

def precompute(rows: list[dict]) -> dict:
    closes=[float(r["close"]) for r in rows]
    return {"ema50":ema_series(closes,50),"ema200":ema_series(closes,200),
            "atr":atr_series(rows),"adx":adx_series(rows),
            "rsi":rsi_series(closes),"mfi":mfi_series(rows),
            "close_times":[int(r["close_time"]) for r in rows]}

def snapshot_at(tf: str, rows: list[dict], cache: dict, i: int) -> dict:
    if i < 20: raise ValueError("SNAPSHOT_WARMUP_INSUFFICIENT")
    last=rows[i]; prior=rows[i-19:i]; recent=rows[i-19:i+1]
    high20=max(float(r["high"]) for r in prior); low20=min(float(r["low"]) for r in prior)
    typ=[(float(r["high"])+float(r["low"])+float(r["close"]))/3 for r in recent]
    vols=[float(r["volume"]) for r in recent]
    vwap=sum(t*v for t,v in zip(typ,vols))/sum(vols) if sum(vols)>0 else None
    close=float(last["close"]); ema50=cache["ema50"][i]; ema200=cache["ema200"][i]
    return {"timeframe":tf,"bars":i+1,"last_closed_open_time":last["open_time"],
      "last_closed_at_utc":datetime.fromtimestamp(int(last["close_time"]),timezone.utc).isoformat(),
      "close":close,"ema50":round(ema50,4),"ema200":round(ema200,4),
      "ema50_vs_ema200":"BULLISH" if ema50>ema200 else "BEARISH" if ema50<ema200 else "FLAT",
      "close_vs_ema50":"ABOVE" if close>ema50 else "BELOW",
      "rsi14":round(cache["rsi"][i],2) if cache["rsi"][i] is not None else None,
      "mfi14":round(cache["mfi"][i],2) if cache["mfi"][i] is not None else None,
      "atr14":round(cache["atr"][i],4) if cache["atr"][i] is not None else None,
      "vwap20":round(vwap,4) if vwap is not None else None,
      "close_vs_vwap20":"ABOVE" if vwap and close>vwap else "BELOW" if vwap else "UNAVAILABLE",
      "prior20_high":high20,"prior20_low":low20,
      "close_breakout20":"UP" if close>high20 else "DOWN" if close<low20 else "NONE",
      "volume_last":float(last["volume"]),"candle_closed":last["closed"]}

def causal_structure_series(rows: list[dict]) -> list[dict]:
    """Incrementally replay the existing Structure Policy V1 without future candles."""
    from decimal import Decimal
    from forward.candle_normalizer_v1 import Candle15m
    from forward.structure_policy_v1 import confirm_swings_v1
    from forward.market_structure_v1 import classify_swing_labels, infer_regime
    from forward.opportunity_policy_v1 import OpportunityPolicyV1

    swings=[]; labels=[]; directional_events=[]
    output=[{"regime":"UNKNOWN","labels":[],"events":[],"candidate":"NO_CANDIDATE",
             "direction":"NONE","event_ok":False,"swing_count":0} for _ in rows]
    policy=OpportunityPolicyV1()
    for i in range(4,len(rows)):
        window=rows[i-4:i+1]; candles=[]
        for j,row in enumerate(window):
            op=datetime.fromtimestamp(int(row["open_time"]),timezone.utc)
            ct=datetime.fromtimestamp(int(row["close_time"]),timezone.utc)
            candles.append(Candle15m("BTC_USDT","15m",op,ct,
                Decimal(str(row["open"])),Decimal(str(row["high"])),Decimal(str(row["low"])),
                Decimal(str(row["close"])),Decimal(str(row["volume"])),1,i-4+j,i-4+j,op,ct))
        observed=datetime.fromtimestamp(int(rows[i]["close_time"]),timezone.utc)
        new_swings=confirm_swings_v1(candles,observed_at=observed)
        for swing in new_swings:
            prior_regime=infer_regime(labels)
            label_tuple=classify_swing_labels(swings,swing)
            label=label_tuple[0] if label_tuple else None
            if label is not None: labels.append(label)
            previous_same=next((x for x in reversed(swings) if x.kind==swing.kind),None)
            if previous_same is not None:
                bullish_break=swing.kind=="SWING_HIGH" and swing.price>previous_same.price
                bearish_break=swing.kind=="SWING_LOW" and swing.price<previous_same.price
                if bullish_break and prior_regime=="DOWNTREND":
                    directional_events.append("CHOCH_BULLISH")
                elif bullish_break and prior_regime=="UPTREND":
                    directional_events.append("BOS_BULLISH")
                elif bearish_break and prior_regime=="UPTREND":
                    directional_events.append("CHOCH_BEARISH")
                elif bearish_break and prior_regime=="DOWNTREND":
                    directional_events.append("BOS_BEARISH")
            swings.append(swing)
        regime=infer_regime(labels)
        candidate=policy.evaluate(observed_at=observed,symbol="BTC_USDT",timeframe="15m",
            regime=regime,structure_labels=labels,structure_events=directional_events)
        direction=("LONG" if candidate.state=="CANDIDATE_LONG" else
                   "SHORT" if candidate.state=="CANDIDATE_SHORT" else "NONE")
        event_ok=((direction=="LONG" and any(x in ("BOS_BULLISH","CHOCH_BULLISH") for x in directional_events)) or
                  (direction=="SHORT" and any(x in ("BOS_BEARISH","CHOCH_BEARISH") for x in directional_events)))
        output[i]={"regime":regime,"labels":list(labels[-8:]),"events":list(directional_events),
                   "candidate":candidate.state,"direction":direction,"event_ok":event_ok,
                   "swing_count":len(swings)}
    return output

def range_features(rows15: list[dict], rows1: list[dict], rows4: list[dict],
                   cache15: dict, cache1: dict, cache4: dict, i: int,
                   j1: int, j4: int, cost_fraction: float) -> tuple[RangeSnapshot, RangeBandSnapshot] | None:
    if i < 40 or j1 < 55 or j4 < 55: return None
    last=rows15[i]; asof=int(last["close_time"])
    a15=cache15["adx"][i]; a1=cache1["adx"][j1]; a4=cache4["adx"][j4]
    atr=cache15["atr"][i]; atr1=cache1["atr"][j1]; atr4=cache4["atr"][j4]
    rsi=cache15["rsi"][i]; rsi_prev=cache15["rsi"][i-1]
    mfi=cache15["mfi"][i]; mfi_prev=cache15["mfi"][i-1]
    if any(v is None for v in (a15,a1,a4,atr,atr1,atr4,rsi,rsi_prev,mfi,mfi_prev)): return None
    e1=cache1["ema50"]; e4=cache4["ema50"]
    slope1=(e1[j1]-e1[j1-5])/atr1; slope4=(e4[j4]-e4[j4-5])/atr4
    prior=rows15[i-20:i]; recent=rows15[i-19:i+1]
    prior_hi=max(float(r["high"]) for r in prior); prior_lo=min(float(r["low"]) for r in prior)
    adx_prev=[v for v in cache15["adx"][i-20:i] if v is not None]
    if len(adx_prev)<20: return None
    persist25=sum(v<25 for v in adx_prev)/20
    persist35=sum(v<35 for v in adx_prev)/20
    typical=[(float(r["high"])+float(r["low"])+float(r["close"]))/3 for r in recent]
    volumes=[float(r["volume"]) for r in recent]
    closes=[float(r["close"]) for r in recent]
    mid=sum(closes)/20; sd=statistics.pstdev(closes)
    upper,lower=mid+2*sd,mid-2*sd
    trs=[]
    for k in range(i-19,i+1):
        h,l,pc=float(rows15[k]["high"]),float(rows15[k]["low"]),float(rows15[k-1]["close"])
        trs.append(max(h-l,abs(h-pc),abs(l-pc)))
    span=max(max(float(r["high"]) for r in recent)-min(float(r["low"]) for r in recent),1e-12)
    chop=100*math.log10(sum(trs)/span)/math.log10(20) if sum(trs)>0 else 50
    changes=[abs(float(rows15[k]["close"])-float(rows15[k-1]["close"])) for k in range(i-18,i+1)]
    er=abs(closes[-1]-closes[0])/sum(changes) if sum(changes)>0 else 0
    vwap=sum(t*v for t,v in zip(typical,volumes))/sum(volumes) if sum(volumes)>0 else 0
    stamp=datetime.fromtimestamp(asof,timezone.utc)
    common=dict(symbol="BTC_USDT",timeframe="15m",candle_closed=True,observed_at=stamp,
      open=float(last["open"]),high=float(last["high"]),low=float(last["low"]),close=float(last["close"]),
      atr14=float(atr),adx14=float(a15),adx14_1h=float(a1),adx14_4h=float(a4),
      ema50_slope_atr_1h=slope1,ema50_slope_atr_4h=slope4,
      rsi14_previous=float(rsi_prev),rsi14=float(rsi),mfi14_previous=float(mfi_prev),mfi14=float(mfi),
      estimated_round_trip_cost_fraction=cost_fraction)
    sweep=RangeSnapshot(**common,prior_range_high=prior_hi,prior_range_low=prior_lo,range_persistence=persist25)
    band=RangeBandSnapshot(**common,band_upper=upper,band_mid=mid,band_lower=lower,
      choppiness20=chop,efficiency_ratio20=er,range_persistence=persist35)
    return sweep,band

def simulate(rows: list[dict], entry_i: int, direction: str, entry: float, stop: float, target: float) -> dict:
    end=min(len(rows)-1,entry_i+MAX_HOLD-1)
    for j in range(entry_i,end+1):
        r=rows[j]; hi=float(r["high"]); lo=float(r["low"])
        sl=lo<=stop if direction=="LONG" else hi>=stop
        tp=hi>=target if direction=="LONG" else lo<=target
        if sl or tp:
            px=stop if sl else target
            return {"outcome":"STOP_LOSS" if sl else "TAKE_PROFIT","exit_index":j,
                    "exit_time":int(r["close_time"]),"exit_price":px,
                    "hold_bars":j-entry_i+1,"ambiguous":bool(sl and tp)}
    if len(rows)-entry_i < MAX_HOLD:
        return {"outcome":"PENDING","exit_index":len(rows)-1,
                "exit_time":int(rows[-1]["close_time"]),"exit_price":None,
                "hold_bars":len(rows)-entry_i,"ambiguous":False}
    r=rows[end]
    return {"outcome":"TIMEOUT","exit_index":end,"exit_time":int(r["close_time"]),
            "exit_price":float(r["close"]),"hold_bars":end-entry_i+1,"ambiguous":False}

def metrics(trades: list[dict], bps: int) -> dict:
    pending=sum(t.get("outcome")=="PENDING" for t in trades)
    resolved=[t for t in trades if t["outcome"]!="PENDING" and t.get("exit_price") is not None]
    if not resolved:
        return {"trade_count":0,"pending_count":pending,"wins":0,"losses":0,
                "expectancy_pct":None,"profit_factor":None,"net_compounded_return_pct":None,
                "max_drawdown_pct":None,"worst_trade_pct":None,"cvar5_pct":None,"avg_hold_bars":None}
    rs=[]
    for t in resolved:
        gross=(t["exit_price"]-t["entry"])/t["entry"]*100 if t["direction"]=="LONG" else 0.0
        rs.append(gross-bps/100)
    wins=[x for x in rs if x>0]; losses=[x for x in rs if x<0]
    equity=peak=1.0; maxdd=0.0
    for x in rs:
        equity*=1+x/100; peak=max(peak,equity); maxdd=max(maxdd,(peak-equity)/peak*100)
    ordered=sorted(rs); tail=ordered[:max(1,math.ceil(len(ordered)*0.05))]
    return {"trade_count":len(rs),"pending_count":pending,"wins":len(wins),"losses":len(losses),
      "win_rate_pct":round(100*len(wins)/len(rs),4),"expectancy_pct":round(statistics.mean(rs),6),
      "profit_factor":round(sum(wins)/abs(sum(losses)),6) if losses else None,
      "net_compounded_return_pct":round((equity-1)*100,6),"max_drawdown_pct":round(maxdd,6),
      "worst_trade_pct":round(min(rs),6),"cvar5_pct":round(statistics.mean(tail),6),
      "avg_hold_bars":round(statistics.mean(t["hold_bars"] for t in resolved),3)}

def load_forward_dataset() -> tuple[dict[str,list[dict]],dict]:
    manifest=json.loads(FORWARD_MANIFEST.read_text())
    review=datetime.fromisoformat(manifest["review_not_before_utc"].replace("Z","+00:00"))
    if datetime.now(timezone.utc) < review:
        raise SystemExit("FORWARD_REVIEW_NOT_YET_ELIGIBLE:"+manifest["review_not_before_utc"])
    if manifest.get("safety")!={"candidate_generation_authorized":False,"strategy_promoted":False,
                                "execution_enabled":False,"orders_placed":False}:
        raise SystemExit("FORWARD_SAFETY_INVARIANT_BROKEN")
    frames={}
    for tf,base in manifest["feed_baselines"].items():
        path=ROOT/base["path"]; raw=path.read_bytes()
        lines=raw.splitlines(keepends=True)
        if len(lines)<base["baseline_rows"]: raise SystemExit("FORWARD_BASELINE_TRUNCATED:"+tf)
        prefix=b"".join(lines[:base["baseline_rows"]])
        if sha(prefix)!=base["baseline_prefix_sha256"]: raise SystemExit("FORWARD_BASELINE_PREFIX_MUTATED:"+tf)
        rows=[json.loads(line) for line in lines if line.strip()]
        validate_rows(rows,tf)
        if tf in ("15m","1h","4h"): frames[tf]=rows
    for key,source in manifest["policy_sources"].items():
        path=ROOT/source["path"]
        if not path.is_file() or sha(path.read_bytes())!=source["sha256"]:
            raise SystemExit("FORWARD_PINNED_SOURCE_MUTATED:"+key)
    for key,tool in manifest.get("tooling",{}).items():
        path=ROOT/tool["path"]
        if not path.is_file() or sha(path.read_bytes())!=tool["sha256"]:
            raise SystemExit("FORWARD_PINNED_TOOL_MUTATED:"+key)
    return frames,manifest

def load_dataset() -> tuple[dict[str,list[dict]],dict]:
    manifest=json.loads(DATA_MANIFEST.read_text())
    frames={}
    for item in manifest["files"]:
        p=ROOT/item["path"]; rows=read_jsonl(p); validate_rows(rows,item["timeframe"],item["sha256"],p); frames[item["timeframe"]]=rows
    return frames,manifest

def replay(frames: dict[str,list[dict]], costs: tuple[int,...]=COSTS_BPS, eligible_start_open: int | None = None) -> dict:
    from bisect import bisect_right
    r15,r1,r4=frames["15m"],frames["1h"],frames["4h"]
    c15,c1,c4=precompute(r15),precompute(r1),precompute(r4)
    structure_rows=causal_structure_series(r15)
    results={f:{str(b):[] for b in costs} for f in FAMILIES}
    candidate_counts={f:{str(b):0 for b in costs} for f in FAMILIES}
    short_counts={f:{str(b):0 for b in costs} for f in FAMILIES}
    overlap_skips={f:{str(b):0 for b in costs} for f in FAMILIES}
    structure_stats={str(b):{"policy_v2_directional":0,"structure_candidate_directional":0,
                             "structure_gate_rejected":0,"combined_long_eligible":0,
                             "combined_short_not_testable":0,"geometry_rejected":0,"regimes":{}} for b in costs}
    for bps in costs:
        blocked={f:-1 for f in FAMILIES}
        for i in range(220,len(r15)-1):
            bar=r15[i]; close_time=int(bar["close_time"]); entry_i=i+1
            if eligible_start_open is not None and int(bar["open_time"]) < eligible_start_open: continue
            j1=bisect_right(c1["close_times"],close_time)-1
            j4=bisect_right(c4["close_times"],close_time)-1
            if j1<200 or j4<200: continue
            feats={"15m":snapshot_at("15m",r15,c15,i),
                   "1h":snapshot_at("1h",r1,c1,j1),
                   "4h":snapshot_at("4h",r4,c4,j4)}
            proposal=evaluate_breakout(feats)
            structure=structure_rows[i]
            stats=structure_stats[str(bps)]
            if proposal.decision in ("LONG","SHORT"):
                stats["policy_v2_directional"]+=1
                regime=structure["regime"]
                stats["regimes"][regime]=stats["regimes"].get(regime,0)+1
                if structure["direction"] in ("LONG","SHORT"):
                    stats["structure_candidate_directional"]+=1
                if structure["direction"]!=proposal.direction or not structure["event_ok"]:
                    stats["structure_gate_rejected"]+=1
                else:
                    f="trend_breakout"; candidate_counts[f][str(bps)]+=1
                    if proposal.direction=="SHORT":
                        short_counts[f][str(bps)]+=1
                        stats["combined_short_not_testable"]+=1
                    else:
                        stats["combined_long_eligible"]+=1
                        entry=float(r15[entry_i]["open"]); stop=float(proposal.stop_loss); target=float(proposal.take_profit)
                        if stop<entry<target and (target-entry)/(entry-stop)>=3.0:
                            if entry_i>blocked[f]:
                                outcome=simulate(r15,entry_i,"LONG",entry,stop,target)
                                outcome.update({"direction":"LONG","entry":entry,"regime":regime,"fold":min(3,(i*3)//len(r15)+1),
                                                "structure_labels":structure["labels"],"structure_events":structure["events"]})
                                results[f][str(bps)].append(outcome); blocked[f]=outcome["exit_index"]
                            else: overlap_skips[f][str(bps)]+=1
                        else:
                            stats["geometry_rejected"]+=1
            pair=range_features(r15,r1,r4,c15,c1,c4,i,j1,j4,bps/10000.0)
            if pair:
                sweep,band=pair
                for f,cand in (("range_sweep_reclaim",evaluate_range_candidate(sweep)),
                               ("range_band_reentry",evaluate_range_band_candidate(band))):
                    if cand.state!="CANDIDATE": continue
                    candidate_counts[f][str(bps)]+=1
                    if cand.direction=="SHORT":
                        short_counts[f][str(bps)]+=1
                        continue
                    entry=float(r15[entry_i]["open"]); stop=float(cand.stop_loss); target=float(cand.take_profit)
                    if stop<entry<target:
                        if entry_i>blocked[f]:
                            out=simulate(r15,entry_i,"LONG",entry,stop,target)
                            out.update({"direction":"LONG","entry":entry,"regime":"RANGE","fold":min(3,(i*3)//len(r15)+1)})
                            results[f][str(bps)].append(out); blocked[f]=out["exit_index"]
                        else: overlap_skips[f][str(bps)]+=1
    report={"schema":"hes_strategy_family_replay_report_v1","created_at_utc":datetime.now(timezone.utc).isoformat(),
      "data_manifest_sha256":sha(DATA_MANIFEST.read_bytes()),"dataset_rows":{k:len(v) for k,v in frames.items()},
      "eligible_start_open_time":eligible_start_open,
      "families":{},"trend_pullback":{"status":"NOT_TESTABLE_PREDICATE_NOT_FROZEN","candidate_count":0},
      "structure_gate_summary":structure_stats,
      "assumptions":{"entry":"next 15m open after closed setup","max_holding_bars":MAX_HOLD,"same_candle_stop_target":"STOP_FIRST_ADVERSE",
        "overlap":"one open position per family","costs_bps_round_trip":list(costs),"costs_verified":False,
        "structure_gate":"Existing causal Structure Policy V1 + OpportunityPolicyV1; 2-right-candle pivot confirmation; only closed contiguous 15m candles; exact policy parity checked against strategy_gate_pipeline_v1.",
        "short_economics":"NOT_TESTABLE_FROM_GATEIO_SPOT","1m":"not used; distinct forward precision feed"},
      "limitations":["Exploratory dataset was previously inspected; this is not an OOS holdout.",
        "Trend breakout now includes the existing causal structure-event gate but still does not model 1m precision-entry refinement.",
        "Trend pullback remains NOT_TESTABLE because its exact 15m predicate was not frozen.",
        "SHORT price paths are not scored as economic outcomes from Spot candles."],
      "safety":{"execution_enabled":False,"orders_placed":False,"strategy_promoted":False}}
    for f in ("trend_breakout","range_sweep_reclaim","range_band_reentry"):
        report["families"][f]={"cost_scenarios":{}}
        for bps in costs:
            ts=results[f][str(bps)]
            by_regime={reg:metrics([t for t in ts if t["regime"]==reg],bps) for reg in ("UPTREND","DOWNTREND","RANGE","UNKNOWN")}
            by_fold={str(k):metrics([t for t in ts if t["fold"]==k],bps) for k in (1,2,3)}
            report["families"][f]["cost_scenarios"][str(bps)+"bps"]={"candidate_events":candidate_counts[f][str(bps)],
              "short_candidates_not_testable":short_counts[f][str(bps)],"overlap_skipped":overlap_skips[f][str(bps)],
              "long_metrics":metrics(ts,bps),"by_regime":by_regime,"by_chronological_fold":by_fold}
    return report


def main() -> None:
    ap=argparse.ArgumentParser()
    ap.add_argument("--output",default=None)
    ap.add_argument("--forward-window",action="store_true")
    args=ap.parse_args()
    if args.forward_window:
        frames,window=load_forward_dataset()
        threshold=int(window["feed_baselines"]["15m"]["next_eligible_open_time"])
        result=replay(frames,eligible_start_open=threshold)
        result["status"]="SEALED_FORWARD_WINDOW_REVIEW_DIAGNOSTIC_ONLY"
        result["forward_window_manifest_sha256"]=sha(FORWARD_MANIFEST.read_bytes())
        result["review_not_before_utc"]=window["review_not_before_utc"]
        default_output="evidence/research/strategy_family_forward_20261112/review_report.json"
    else:
        frames,manifest=load_dataset()
        result=replay(frames)
        result["status"]="EXPLORATORY_REPLAY_NOT_HOLDOUT_NOT_PROMOTION_ELIGIBLE"
        default_output="evidence/research/strategy_family_replay_v1_exploratory.json"
    out=ROOT/(args.output or default_output); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"status":result["status"],"output":str(out),"sha256":sha(out.read_bytes()),
      "families":{k:{s:{"resolved":v["long_metrics"]["trade_count"],"pending":v["long_metrics"]["pending_count"],
                         "expectancy_pct":v["long_metrics"]["expectancy_pct"]}
                    for s,v in x["cost_scenarios"].items()} for k,x in result["families"].items()},
      "trend_pullback":result["trend_pullback"],"safety":result["safety"]},indent=2))

if __name__ == "__main__":
    main()
