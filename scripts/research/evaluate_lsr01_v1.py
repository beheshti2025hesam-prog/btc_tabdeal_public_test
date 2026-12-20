#!/usr/bin/env python3
import json, math, hashlib, statistics, random, datetime
from pathlib import Path

ROOT = Path("/opt/hes-trade-agent")
DATA_DIR = ROOT / "data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1"
OUT_DIR = ROOT / "data/research/lsr01_wick_sweep_reversal_v1"
CANDLE = DATA_DIR / "BTC_USDT_15m.jsonl"
MANIFEST = DATA_DIR / "manifest.json"
PREREG = OUT_DIR / "LSR_01_WICK_SWEEP_REVERSAL_PREREG_V1_2026-12-20.md"
EVALUATOR = OUT_DIR / "evaluate_lsr01_v1.py"
LEDGER = OUT_DIR / "results.events.jsonl"
RESULT = OUT_DIR / "results.json"
COST = 0.0032
BOOTSTRAPS = 5000
SEED = 20261220
SPLITS = [
    ("DEV_2021_2023", 1609459200, 1704067200),
    ("EXPLORATORY_2024", 1704067200, 1735689600),
]
END_2025 = 1767225600

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def sha_2021_2024_prefix(path):
    h = hashlib.sha256()
    expected_rows = 35040 + 35040 + 35040 + 35136
    with path.open("rb") as f:
        for _ in range(expected_rows):
            line = f.readline()
            if not line:
                raise SystemExit("DATASET_SHORT_BEFORE_2025_BOUNDARY")
            h.update(line)
    return h.hexdigest()

def load_bars():
    # The 2021-2024 row count is derived from the UTC calendar (including leap year 2024).
    # Read exactly that many records; do not open or parse any 2025 record.
    expected_rows = 35040 + 35040 + 35040 + 35136
    bars = []
    with CANDLE.open() as f:
        for _ in range(expected_rows):
            line = f.readline()
            if not line:
                raise SystemExit("DATASET_SHORT_BEFORE_2025_BOUNDARY")
            bars.append(json.loads(line))
    if len(bars) != expected_rows or bars[-1]["open_time"] >= END_2025:
        raise SystemExit("2021_2024_BOUNDARY_CHECK_FAILED")
    return bars

def atr_wilder(bars, period=14):
    out = [None] * len(bars)
    prev_close = None
    trs = []
    value = None
    for i, b in enumerate(bars):
        tr = b["high"] - b["low"]
        if prev_close is not None:
            tr = max(tr, abs(b["high"] - prev_close), abs(b["low"] - prev_close))
        trs.append(tr)
        if i == period - 1:
            value = sum(trs[:period]) / period
        elif i >= period:
            value = ((period - 1) * value + tr) / period
        if i >= period - 1:
            out[i] = value
        prev_close = b["close"]
    return out

def month_key(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m")

def score_split(name, lo, hi, bars, atr, common, ledger_f):
    idxs = [i for i,b in enumerate(bars) if lo <= b["open_time"] < hi]
    if not idxs:
        return {"n": 0, "acceptance": False, "reason": "EMPTY_SPLIT"}
    start, end = idxs[0], idxs[-1]
    trades = []
    i = max(start + 20, 14)
    while i < end:
        b = bars[i]
        event = {
            **common, "event_id": hashlib.sha256(f'LSR01|{name}|{b["open_time"]}'.encode()).hexdigest(),
            "split": name, "signal_open_time": b["open_time"], "status": "NO_TRADE",
            "reason": "NO_WICK_SWEEP",
        }
        if i + 32 > end:
            event["reason"] = "INSUFFICIENT_REMAINING_BARS_IN_SPLIT"
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        if i + 1 > end or bars[i+1]["open_time"] - b["open_time"] != 900:
            event["reason"] = "NEXT_BAR_MISSING_OR_NONCONTIGUOUS"
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        if atr[i] is None or atr[i] <= 0:
            event["reason"] = "ATR_UNAVAILABLE"
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        prior = bars[i-20:i]
        prior_low = min(x["low"] for x in prior)
        prior_high = max(x["high"] for x in prior)
        long_signal = b["low"] < prior_low and b["close"] > prior_low and b["close"] > b["open"]
        short_signal = b["high"] > prior_high and b["close"] < prior_high and b["close"] < b["open"]
        if not long_signal and not short_signal:
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        if long_signal and short_signal:
            event["status"], event["reason"] = "REJECTED", "DUAL_DIRECTION_CONFLICT"
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        direction = "LONG" if long_signal else "SHORT"
        entry_bar = bars[i+1]
        entry = entry_bar["open"]
        stop = b["low"] - 0.10 * atr[i] if direction == "LONG" else b["high"] + 0.10 * atr[i]
        risk = entry - stop if direction == "LONG" else stop - entry
        if not math.isfinite(risk) or risk <= 0:
            event["status"], event["reason"] = "REJECTED", "NONPOSITIVE_INITIAL_RISK"
            ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
            i += 1
            continue
        target = entry + 2.0*risk if direction == "LONG" else entry - 2.0*risk
        event.update({"status":"SIGNAL","reason":"WICK_SWEEP_RECLAIM","direction":direction,
                      "entry_open_time":entry_bar["open_time"],"entry":entry,"stop":stop,
                      "target":target,"initial_risk":risk})
        exit_idx = None
        exit_price = None
        exit_reason = None
        last = min(i+32, end)
        for k in range(i+1, last+1):
            x = bars[k]
            if direction == "LONG":
                stop_gap = x["open"] <= stop
                target_gap = x["open"] >= target
                stop_hit = x["low"] <= stop
                target_hit = x["high"] >= target
                if stop_gap:
                    exit_idx, exit_price, exit_reason = k, x["open"], "STOP_GAP"
                elif stop_hit and target_hit:
                    exit_idx, exit_price, exit_reason = k, stop, "STOP_FIRST"
                elif stop_hit:
                    exit_idx, exit_price, exit_reason = k, stop, "STOP"
                elif target_hit:
                    exit_idx, exit_price, exit_reason = k, target, "TARGET"
            else:
                stop_gap = x["open"] >= stop
                target_gap = x["open"] <= target
                stop_hit = x["high"] >= stop
                target_hit = x["low"] <= target
                if stop_gap:
                    exit_idx, exit_price, exit_reason = k, x["open"], "STOP_GAP"
                elif stop_hit and target_hit:
                    exit_idx, exit_price, exit_reason = k, stop, "STOP_FIRST"
                elif stop_hit:
                    exit_idx, exit_price, exit_reason = k, stop, "STOP"
                elif target_hit:
                    exit_idx, exit_price, exit_reason = k, target, "TARGET"
            if exit_idx is not None:
                break
        if exit_idx is None:
            exit_idx = last
            exit_price = bars[last]["close"]
            exit_reason = "TIME"
        gross_r = ((exit_price-entry)/risk) if direction == "LONG" else ((entry-exit_price)/risk)
        cost_r = COST * entry / risk
        net_r = gross_r - cost_r
        trade = {
            "signal_open_time":b["open_time"],"entry_open_time":entry_bar["open_time"],
            "exit_open_time":bars[exit_idx]["open_time"],"entry_month":month_key(entry_bar["open_time"]),
            "direction":direction,"entry":entry,"exit":exit_price,"stop":stop,"target":target,
            "initial_risk":risk,"exit_reason":exit_reason,"gross_r":gross_r,"cost_r":cost_r,"net_r":net_r
        }
        trades.append(trade)
        event.update({"exit_open_time":trade["exit_open_time"],"exit":exit_price,"exit_reason":exit_reason,
                      "gross_r":gross_r,"cost_r":cost_r,"net_r":net_r})
        ledger_f.write(json.dumps(event, separators=(",",":")) + "\n")
        # Record all bars while the position is active as explicit NO_TRADE events.
        for j in range(i+1, exit_idx+1):
            x = bars[j]
            active = {**common,"event_id":hashlib.sha256(f'LSR01|{name}|{x["open_time"]}'.encode()).hexdigest(),
                      "split":name,"signal_open_time":x["open_time"],"status":"NO_TRADE",
                      "reason":"POSITION_ALREADY_OPEN"}
            ledger_f.write(json.dumps(active,separators=(",",":")) + "\n")
        i = exit_idx + 1
    return summarize(name, trades)

def summarize(name, trades):
    n=len(trades)
    vals=[t["net_r"] for t in trades]
    pos=sum(x for x in vals if x>0)
    neg=-sum(x for x in vals if x<0)
    months=sorted({t["entry_month"] for t in trades})
    ci=[None,None]
    if n and months:
        by_month={m:[t["net_r"] for t in trades if t["entry_month"]==m] for m in months}
        rng=random.Random(SEED + (2024 if "2024" in name else 2021))
        means=[]
        for _ in range(BOOTSTRAPS):
            sample=[]
            for _m in range(len(months)):
                sample.extend(by_month[rng.choice(months)])
            if sample:
                means.append(sum(sample)/len(sample))
        means.sort()
        ci=[means[int(0.025*(len(means)-1))],means[int(0.975*(len(means)-1))]] if means else [None,None]
    dirs={d:sum(t["direction"]==d for t in trades) for d in ("LONG","SHORT")}
    mean=sum(vals)/n if n else None
    gross=[t["gross_r"] for t in trades]
    mean_gross=sum(gross)/n if n else None
    pf=pos/neg if neg>0 else (None if pos==0 else float("inf"))
    pass_gate=(n>=100 and dirs["LONG"]>=30 and dirs["SHORT"]>=30 and mean is not None and mean>0 and pf is not None and pf>1 and ci[0] is not None and ci[0]>0)
    return {"n":n,"directions":dirs,"mean_gross_r":mean_gross,"mean_net_r":mean,"net_pf":pf,
            "net_win_rate":sum(x>0 for x in vals)/n if n else None,
            "month_block_bootstrap":{"months_with_trades":len(months),"ci_95":ci,"replicates":BOOTSTRAPS},
            "acceptance_gate_pass":pass_gate,
            "exit_reasons":{r:sum(t["exit_reason"]==r for t in trades) for r in sorted({t["exit_reason"] for t in trades})}}

def main():
    manifest=json.loads(MANIFEST.read_text())
    manifest_sha=sha(MANIFEST)
    candle_sha=sha_2021_2024_prefix(CANDLE)
    expected=35040 + 35040 + 35040 + 35136
    prereg_sha=sha(PREREG)
    evaluator_sha=sha(EVALUATOR)
    common={"preregistration_sha256":prereg_sha,"evaluator_sha256":evaluator_sha,
            "dataset_manifest_sha256":manifest_sha,"candle_prefix_sha256_2021_2024":candle_sha}
    bars=load_bars()
    for a,b in zip(bars,bars[1:]):
        if b["open_time"]-a["open_time"] != 900:
            raise SystemExit("NONCONTIGUOUS_DATASET")
    atr=atr_wilder(bars,14)
    results={}
    with LEDGER.open("w") as ledger_f:
        for name,lo,hi in SPLITS:
            results[name]=score_split(name,lo,hi,bars,atr,common,ledger_f)
    accepted=all(results[x]["acceptance_gate_pass"] for x in results)
    out={"schema":"hes_lsr01_wick_sweep_reversal_results_v1","status":"FROZEN_RESEARCH_ONLY",
         "decision":"2025_NOT_OPENED_REJECT_OR_HOLD" if not accepted else "ELIGIBLE_FOR_SINGLE_2025_FINAL_CHECK",
         "window":"2021-01-01..2024-12-31 UTC; 2025 sealed unless both prior splits pass",
         "preregistration_sha256":prereg_sha,"evaluator_sha256":evaluator_sha,
         "manifest_sha256":manifest_sha,"candle_prefix_sha256_2021_2024":candle_sha,
         "bars_read":len(bars),"2025_records_read":False,"primary_cost_round_trip_bps":32,
         "cost_status":"UNVERIFIED_STRESS_ASSUMPTION","results":results,
         "event_ledger_path":str(LEDGER),"event_ledger_rows":sum(1 for _ in LEDGER.open()),
         "event_ledger_sha256":sha(LEDGER),
         "safety":{"research_only":True,"production_strategy_modified":False,"mother_modified":False,
                   "risk_gate_bypassed":False,"journal_modified":False,"paper_activated":False,
                   "deployment":False,"orders_placed":False}}
    RESULT.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")
    print(json.dumps(out,indent=2,sort_keys=True))

if __name__=="__main__":
    main()
