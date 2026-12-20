#!/usr/bin/env python3
"""FBR-01 preregistered failed-Donchian-breakout reversal research; research only."""
from __future__ import annotations
import argparse, bisect, hashlib, importlib.util, json, math, random, statistics, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/opt/hes-trade-agent/data/research/gateio_spot_BTC_USDT_2021_2025_complete_v1")
LEDGER = Path("/opt/hes-trade-agent/data/research/historical_candidate_evaluation_2021_2025_validation_v1/results")
PREREG = ROOT / "reports/research/FBR_01_FAILED_DONCHIAN_BREAKOUT_REVERSAL_PREREG_V1_2026-12-20.json"
SPLITS = {
    "DEV_2021_2023": (1609459200, 1704067200),
    "EXPLORATORY_2024": (1704067200, 1735689600),
    "SEALED_2025": (1735689600, 1767225600),
}
COSTS = {"20_BPS": (10.0, 0.0), "32_BPS": (11.0, 5.0),
         "40_BPS": (15.0, 5.0), "50_BPS": (20.0, 5.0)}
AUTHORITY = {"research_only": True, "production_strategy_modified": False,
             "mother_modified": False, "risk_gate_bypassed": False,
             "journal_modified": False, "execution_enabled": False, "orders_placed": False}

def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def read_before(path, key, end_exclusive):
    rows = []
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if int(row[key]) >= end_exclusive:
                break
            rows.append(row)
    return rows

def channel(bars, signal_index, lookback=20):
    """Prior fully closed bars only; excludes the breakout signal candle."""
    if signal_index < lookback:
        return None
    prior = bars[signal_index-lookback:signal_index]
    upper = max(float(x["high"]) for x in prior)
    lower = min(float(x["low"]) for x in prior)
    return upper, lower

def build_failed_breakout_candidate(source, bars, index_by_open):
    """Return (candidate, reason, source_id); no future candle is used before its close."""
    source_id = source["candidate_event_id"]
    entry_ts = int(source["candidate_time"])
    entry_i = index_by_open.get(entry_ts)
    if entry_i is None or entry_i < 21:
        return None, "MISSING_ENTRY_OR_WARMUP", source_id
    signal_i = entry_i - 1
    if int(bars[signal_i]["open_time"]) + 900 != entry_ts:
        return None, "NONCONTIGUOUS_SIGNAL_TO_ENTRY", source_id
    ch = channel(bars, signal_i, 20)
    if ch is None:
        return None, "INSUFFICIENT_DONCHIAN_HISTORY", source_id
    upper, lower = ch
    mid = (upper + lower) / 2.0
    original = source["direction"]
    signal_close = float(bars[signal_i]["close"])
    if original == "LONG" and not signal_close > upper:
        return None, "SIGNAL_NOT_OUTSIDE_DONCHIAN", source_id
    if original == "SHORT" and not signal_close < lower:
        return None, "SIGNAL_NOT_OUTSIDE_DONCHIAN", source_id
    reentry_i = None
    for i in range(entry_i, min(entry_i + 8, len(bars))):
        close = float(bars[i]["close"])
        if (original == "LONG" and close <= upper) or (original == "SHORT" and close >= lower):
            reentry_i = i
            break
    if reentry_i is None:
        return None, "NO_REENTRY_WITHIN_8_BARS", source_id
    confirm_i = None
    for i in range(reentry_i + 1, min(reentry_i + 5, len(bars))):
        previous = bars[i-1]
        close = float(bars[i]["close"])
        confirmed = (close < float(previous["low"])) if original == "LONG" else (close > float(previous["high"]))
        if confirmed:
            confirm_i = i
            break
    if confirm_i is None:
        return None, "NO_OPPOSITE_STRUCTURE_CONFIRMATION_WITHIN_4_BARS", source_id
    next_i = confirm_i + 1
    if next_i >= len(bars) or int(bars[next_i]["open_time"]) != int(bars[confirm_i]["open_time"]) + 900:
        return None, "MISSING_OR_NONCONTIGUOUS_NEXT_OPEN", source_id
    # The stop covers the full failed-breakout excursion through confirmation.
    interval = bars[signal_i:confirm_i+1]
    entry = float(bars[next_i]["open"])
    if original == "LONG":
        direction, stop, target = "SHORT", max(float(x["high"]) for x in interval), mid
    else:
        direction, stop, target = "LONG", min(float(x["low"]) for x in interval), mid
    if direction == "LONG" and not (stop < entry < target):
        return None, "INVALID_LONG_STOP_OR_CHANNEL_TARGET_GEOMETRY", source_id
    if direction == "SHORT" and not (target < entry < stop):
        return None, "INVALID_SHORT_STOP_OR_CHANNEL_TARGET_GEOMETRY", source_id
    event_id = f"FBR01-{source_id}-{int(bars[confirm_i]['open_time'])}"
    candidate = {
        "candidate_event_id": event_id,
        "source_momentum_candidate_id": source_id,
        "strategy_family_id": "failed_breakout_reversal_research",
        "independence_group_id": "fbr01:BTC_USDT",
        "strategy_variant_id": "FBR01_DONCHIAN20_FAILED_BREAKOUT_REVERSAL",
        "strategy_family_version": "fbr01-v1-preregistered-2026-12-20",
        "symbol": "BTC_USDT", "timeframe": "15m", "direction": direction,
        "entry": entry, "stop_loss": stop, "take_profit": target,
        "quantity": 1.0, "entry_timestamp": int(bars[next_i]["open_time"]),
        "research_only": True, "candidate_generation_authorized": False,
        "decision_authority": False, "risk_gate_bypass": False,
        "execution_enabled": False, "orders_placed": False,
        "source_breakout_direction": original,
        "donchian_upper": upper, "donchian_lower": lower,
        "reentry_timestamp": int(bars[reentry_i]["open_time"]),
        "confirmation_timestamp": int(bars[confirm_i]["open_time"]),
    }
    return candidate, "READY", source_id

def wilson(wins, n, z=1.959963984540054):
    if not n:
        return None
    p = wins/n
    den = 1 + z*z/n
    center = (p + z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den
    return [max(0.0, center-half), min(1.0, center+half)]

def month_block_ci(rows, seed=20261220, reps=10000):
    groups = defaultdict(list)
    for row in rows:
        dt = datetime.fromtimestamp(int(row["entry_timestamp"]), tz=timezone.utc)
        groups[dt.strftime("%Y-%m")].append(float(row["net_r"]))
    months = sorted(groups)
    if len(months) < 2:
        return {"months": len(months), "ci_95": None}
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        sample = [rng.choice(months) for _ in months]
        vals = [v for month in sample for v in groups[month]]
        means.append(statistics.mean(vals))
    means.sort()
    return {"months": len(months), "ci_95": [means[int(.025*reps)], means[min(reps-1, int(.975*reps))]]}

def summarize(rows, seed):
    if not rows:
        return {"n": 0, "mean_net_r": None, "net_profit_factor": None,
                "wilson_95": None, "month_block_bootstrap": {"months": 0, "ci_95": None}}
    net = [float(x["net_r"]) for x in rows]
    gross = [float(x["gross_r"]) for x in rows]
    wins, losses = [x for x in net if x > 0], [x for x in net if x < 0]
    curve = peak = max_dd = 0.0
    for x in net:
        curve += x
        peak = max(peak, curve)
        max_dd = max(max_dd, peak-curve)
    directions = {d: sum(x["direction"] == d for x in rows) for d in ("LONG", "SHORT")}
    return {
        "n": len(rows), "directions": directions, "wins": len(wins),
        "net_win_rate": len(wins)/len(rows), "wilson_95": wilson(len(wins), len(rows)),
        "mean_gross_r": statistics.mean(gross), "mean_net_r": statistics.mean(net),
        "net_profit_factor": sum(wins)/(-sum(losses)) if losses else None,
        "max_drawdown_r_diagnostic": max_dd, "worst_net_r": min(net),
        "month_block_bootstrap": month_block_ci(rows, seed=seed),
    }

def load_evaluator():
    path = ROOT / "research/historical_candidate_eval_v1.py"
    spec = importlib.util.spec_from_file_location("hes_fbr01_evaluator", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def run(output):
    prereg = json.loads(PREREG.read_text())
    if prereg.get("status") != "PREREGISTERED_BEFORE_SCORING":
        raise RuntimeError("PREREGISTRATION_NOT_FROZEN")
    manifest_path = DATA / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("end_exclusive_time") != 1767225600:
        raise RuntimeError("UNEXPECTED_DATASET_END")
    manifest_sha = sha256(manifest_path)
    candle_path = DATA / "BTC_USDT_15m.jsonl"
    candle_hash = sha256(candle_path)
    expected = next(x["sha256"] for x in manifest["files"] if x["timeframe"] == "15m")
    if candle_hash != expected:
        raise RuntimeError("15M_CANDLE_HASH_MISMATCH")
    bars = read_before(candle_path, "open_time", 1767225600)
    if len(bars) != 175296 or any(x.get("closed") is not True for x in bars):
        raise RuntimeError("CANDLE_COVERAGE_OR_CLOSED_FLAG_FAILURE")
    opens = [int(x["open_time"]) for x in bars]
    if any(b-a != 900 for a,b in zip(opens, opens[1:])):
        raise RuntimeError("CANDLE_GAP_OR_ORDER_FAILURE")
    index_by_open = {ts:i for i,ts in enumerate(opens)}
    candidates_path = LEDGER / "candidates.jsonl"
    outcomes_path = LEDGER / "outcomes_stress_32bps.jsonl"
    candidates = read_before(candidates_path, "candidate_time", 1767225600)
    baseline = read_before(outcomes_path, "entry_timestamp", 1767225600)
    source = [x for x in candidates if x.get("strategy_variant_id") == "momentum_breakout"]
    baseline_by_id = {x["candidate_event_id"]:x for x in baseline if x.get("strategy_variant_id") == "momentum_breakout" and x.get("status") == "RESOLVED"}
    evaluator = load_evaluator()
    funnel = Counter()
    constructed = []
    for row in source:
        candidate, reason, source_id = build_failed_breakout_candidate(row, bars, index_by_open)
        funnel[reason] += 1
        if candidate:
            constructed.append(candidate)
    # Score the frozen candidate geometry once at primary cost to establish exit times,
    # then apply non-overlap chronologically. No candidates are silently removed.
    primary = {"instrument_type":"SPOT","fee_bps_per_side":11.0,"slippage_bps_per_side":5.0,
               "conversion_bps_per_side":0.0,"execution_venue":"GATEIO_SPOT_PRICE_PROXY",
               "market":"BTC_USDT_SPOT","fee_rate_status":"UNVERIFIED_STRESS",
               "slippage_status":"UNVERIFIED_STRESS","cost_model_status":"UNVERIFIED_STRESS_32BPS",
               "net_performance_eligible":False}
    evaluated = []
    for c in sorted(constructed, key=lambda x:(int(x["entry_timestamp"]),x["candidate_event_id"])):
        start = index_by_open[c["entry_timestamp"]]
        split = next((name for name,(lo,hi) in SPLITS.items() if lo <= c["entry_timestamp"] < hi),None)
        if split is None:
            funnel["OUTSIDE_PREREGISTERED_SPLITS"] += 1
            continue
        lo,hi = SPLITS[split]
        if c["entry_timestamp"] + 96*900 > hi or start+96 > len(bars):
            funnel[split+"_CENSORED_SPLIT_OR_HORIZON"] += 1
            continue
        o = evaluator.evaluate_candidate(c, bars[start:start+96], costs=primary, timeframe_seconds=900, max_bars=96)
        if o.get("status") != "RESOLVED":
            funnel[split+"_UNRESOLVED"] += 1
            continue
        o["source_momentum_candidate_id"] = c["source_momentum_candidate_id"]
        o["candidate_event_id"] = c["candidate_event_id"]
        o["direction"] = c["direction"]
        o["split"] = split
        o["candidate"] = c
        evaluated.append(o)
    accepted, last_exit = [], {}
    for o in evaluated:
        split = o["split"]
        if int(o["entry_timestamp"]) <= last_exit.get(split, -1):
            funnel[split+"_OVERLAP_EXCLUDED"] += 1
            continue
        accepted.append(o)
        last_exit[split] = int(o["exit_timestamp"])
        funnel[split+"_INDEPENDENT_RESOLVED"] += 1
    all_results = {}
    for split,(lo,hi) in SPLITS.items():
        cohort = [x for x in accepted if x["split"] == split]
        all_results[split] = {}
        for name,(fee,slip) in COSTS.items():
            costs = {"instrument_type":"SPOT","fee_bps_per_side":fee,"slippage_bps_per_side":slip,
                     "conversion_bps_per_side":0.0,"execution_venue":"GATEIO_SPOT_PRICE_PROXY",
                     "market":"BTC_USDT_SPOT","fee_rate_status":"UNVERIFIED_STRESS",
                     "slippage_status":"UNVERIFIED_STRESS","cost_model_status":name+"_UNVERIFIED_STRESS",
                     "net_performance_eligible":False}
            scored = []
            for x in cohort:
                c = x["candidate"]; start = index_by_open[int(c["entry_timestamp"])]
                y = evaluator.evaluate_candidate(c, bars[start:start+96], costs=costs,
                                                 timeframe_seconds=900, max_bars=96)
                if y.get("status") != "RESOLVED":
                    raise RuntimeError("COST_SCENARIO_CHANGED_RESOLUTION")
                y["source_momentum_candidate_id"] = x["source_momentum_candidate_id"]
                scored.append(y)
            all_results[split][name] = summarize(scored, 20261220 + int(fee*10) + lo)
            if name == "32_BPS":
                paired = [baseline_by_id[x["source_momentum_candidate_id"]] for x in cohort
                          if x["source_momentum_candidate_id"] in baseline_by_id]
                all_results[split][name]["matched_original_momentum_baseline"] = summarize(paired, 20261221)
                all_results[split][name]["matched_baseline_n"] = len(paired)
    report = {
        "schema":"hes_fbr01_failed_breakout_reversal_results_v1",
        "status":"RESEARCH_ONLY_NO_PROMOTION",
        "preregistration_sha256":sha256(PREREG),
        "dataset_manifest_sha256":manifest_sha,
        "15m_candle_sha256":candle_hash,
        "candidate_ledger_sha256":sha256(candidates_path),
        "baseline_outcome_ledger_sha256":sha256(outcomes_path),
        "window":"2021-01-01 through 2025-12-31 UTC",
        "2025_policy":"Hypothesis-specific final check scored once after preregistration and evaluator freeze; no retuning permitted.",
        "funnel":dict(funnel),
        "source_momentum_candidates":len(source),
        "constructed_fbr_candidates":len(constructed),
        "independent_resolved_by_split":{k:sum(1 for x in accepted if x["split"]==k) for k in SPLITS},
        "results":all_results,
        "acceptance_gate":{},
        "limitations":["Gate.io Spot candles are a price proxy, not Tabdeal futures mark-price execution history.",
          "32 bps is an unverified stress assumption; actual fee tier, spread and slippage are not verified.",
          "No funding or borrow costs are modeled; statistical results do not prove executable net profitability.",
          "2024 is exploratory, not pristine OOS; 2025 was sealed for this hypothesis but the underlying data source has been used by other research.",
          "OHLC bars do not reveal intrabar path; STOP_FIRST is conservative for same-bar collisions."],
        "safety":AUTHORITY,
    }
    for split in SPLITS:
        x = all_results[split]["32_BPS"]
        dev_ok = x["n"] >= 100 and x["directions"]["LONG"] >= 30 and x["directions"]["SHORT"] >= 30
        stats_ok = x["mean_net_r"] is not None and x["mean_net_r"] > 0 and x["net_profit_factor"] is not None and x["net_profit_factor"] > 1
        ci = x["month_block_bootstrap"]["ci_95"]
        ci_ok = ci is not None and ci[0] > 0
        report["acceptance_gate"][split] = {"sample_gate_pass":dev_ok,"positive_net_expectancy":stats_ok,
            "month_block_ci_lower_positive":ci_ok,"statistical_screen_pass":bool(dev_ok and stats_ok and ci_ok)}
    out = Path(output)
    if out.exists():
        raise FileExistsError("REFUSE_OVERWRITE_EXISTING_RESULT:" + str(out))
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"status":report["status"],"funnel":report["funnel"],
      "independent_resolved_by_split":report["independent_resolved_by_split"],
      "acceptance_gate":report["acceptance_gate"],
      "results":{s:{c:{k:v for k,v in x.items() if k in ("n","directions","net_win_rate","mean_gross_r","mean_net_r","net_profit_factor","month_block_bootstrap","matched_baseline_n","matched_original_momentum_baseline")} for c,x in costs.items()} for s,costs in report["results"].items()},
      "output":str(out)},indent=2))
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--score",action="store_true",help="required explicit one-time execution of the frozen preregistered protocol")
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    if not args.score: raise SystemExit("REFUSE_SCORE_WITHOUT_EXPLICIT_FLAG")
    run(args.output)

if __name__=="__main__":
    main()
