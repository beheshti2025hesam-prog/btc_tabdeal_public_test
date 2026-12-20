#!/usr/bin/env python3
"""MSR-01 fixed multi-symbol 4h-trend/1h-pullback replication; research-only."""
from __future__ import annotations
import argparse, bisect, calendar, gzip, hashlib, importlib.util, json, math, random, statistics, sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/opt/hes-trade-agent/data/research/msr01_gateio_spot_multi_symbol_2023_2024_v1")
PREREG = ROOT / "reports/research/MSR_01_MULTISYMBOL_4H1H_PULLBACK_PREREG_V1_2026-12-20.json"
OUT_JSON = ROOT / "reports/research/MSR_01_MULTISYMBOL_4H1H_PULLBACK_RESULTS_V1_2026-12-20.json"
OUT_MD = ROOT / "docs/research/MSR_01_MULTISYMBOL_4H1H_PULLBACK_RESULTS_V1_2026-12-20.md"
SPLITS = {"DEV_2023": (1672531200, 1704067200), "EXPLORATORY_2024": (1704067200, 1735689600)}
COSTS = {"20_BPS": (10.0, 0.0), "32_BPS": (11.0, 5.0), "40_BPS": (15.0, 5.0), "50_BPS": (20.0, 5.0)}
AUTHORITY = {"research_only": True, "production_strategy_modified": False, "mother_modified": False,
             "risk_gate_bypassed": False, "journal_modified": False, "execution_enabled": False, "orders_placed": False}

def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def load_prereg():
    d = json.loads(PREREG.read_text())
    if d.get("status") != "PREREGISTERED_BEFORE_SCORING" or d.get("safety", {}).get("orders_placed") is not False:
        raise RuntimeError("PREREGISTRATION_NOT_FROZEN_OR_UNSAFE")
    return d

def load_manifest():
    p = DATA / "manifest.json"
    if not p.exists():
        raise RuntimeError("DATA_MANIFEST_MISSING")
    d = json.loads(p.read_text())
    if d.get("integrity_status") != "PASS":
        raise RuntimeError("DATA_INTEGRITY_GATE_FAILED:" + str(d.get("integrity_status")))
    if d.get("window") != "2023-01-01 through 2024-12-31 UTC only" or d.get("holdout_2025") != "NOT_REQUESTED_NOT_DOWNLOADED_NOT_READ":
        raise RuntimeError("UNEXPECTED_DATA_WINDOW_OR_HOLDOUT_POLICY")
    if len(d.get("files", [])) != 15 * 2 * 24:
        raise RuntimeError("UNEXPECTED_SOURCE_FILE_COUNT")
    for item in d["files"]:
        if item.get("error") or item.get("invalid_rows", 0) or item.get("duplicate_timestamps", 0) or item.get("intra_file_gaps", 0):
            raise RuntimeError("SOURCE_FILE_INTEGRITY_FAILURE")
        if "2025" in item.get("url", "") or "2025" in item.get("month", ""):
            raise RuntimeError("2025_SOURCE_REFERENCE_FORBIDDEN")
        fp = DATA / "raw" / item["timeframe"] / item["symbol"] / (item["month"] + ".csv.gz")
        if not fp.exists() or sha256(fp) != item["sha256_compressed"]:
            raise RuntimeError("SOURCE_HASH_MISMATCH:" + str(fp))
    return d, sha256(p)

def read_monthly_rows(path, step):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            c = [x.strip() for x in line.split(",")]
            if len(c) != 6:
                raise RuntimeError(f"CSV_COLUMN_COUNT:{path}:{line_no}")
            ts = int(float(c[0]))
            vol, close, high, low, op = map(float, c[1:])
            if ts % step or not all(math.isfinite(x) for x in (vol, close, high, low, op)):
                raise RuntimeError(f"INVALID_ROW:{path}:{line_no}")
            if vol < 0 or min(close, high, low, op) <= 0 or low > min(op, close) or high < max(op, close):
                raise RuntimeError(f"INVALID_OHLCV:{path}:{line_no}")
            rows.append({"timestamp": ts, "open": op, "high": high, "low": low, "close": close, "volume": vol})
    if any(b["timestamp"] <= a["timestamp"] for a, b in zip(rows, rows[1:])):
        raise RuntimeError("UNSORTED_OR_DUPLICATE_ROWS:" + str(path))
    return rows

def validate_monthly_coverage(rows, year, month, step):
    expected_count = calendar.monthrange(year, month)[1] * (86400 // step)
    expected_start = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())
    if len(rows) != expected_count or not rows or rows[0]["timestamp"] != expected_start:
        raise RuntimeError(f"MONTHLY_COVERAGE_MISMATCH:{year}-{month:02d}:{len(rows)}:{expected_count}")
    expected_last = expected_start + (expected_count - 1) * step
    if rows[-1]["timestamp"] != expected_last:
        raise RuntimeError(f"MONTHLY_END_MISMATCH:{year}-{month:02d}")

def latest_closed_htf_index(signal_close_time, htf_close_times):
    return bisect.bisect_right(htf_close_times, signal_close_time) - 1

def load_symbol_tf(symbol, tf):
    step = 3600 if tf == "1h" else 14400
    rows = []
    for year in (2023, 2024):
        for month in range(1, 13):
            ym = f"{year}{month:02d}"
            fp = DATA / "raw" / tf / symbol / (ym + ".csv.gz")
            monthly = read_monthly_rows(fp, step)
            validate_monthly_coverage(monthly, year, month, step)
            rows.extend(monthly)
    if not rows or any(b["timestamp"] - a["timestamp"] != step for a, b in zip(rows, rows[1:])):
        raise RuntimeError("EMPTY_OR_GAPPED_DATA:" + symbol + ":" + tf)
    return rows

def ema(values, period):
    out = [None] * len(values)
    value = None
    alpha = 2.0 / (period + 1.0)
    for i, x in enumerate(values):
        if i == period - 1:
            value = sum(values[:period]) / period
            out[i] = value
        elif i >= period:
            value = alpha * x + (1.0 - alpha) * value
            out[i] = value
    return out

def atr_wilder(rows, period=14):
    tr = []
    for i, b in enumerate(rows):
        if i == 0:
            tr.append(b["high"] - b["low"])
        else:
            pc = rows[i - 1]["close"]
            tr.append(max(b["high"] - b["low"], abs(b["high"] - pc), abs(b["low"] - pc)))
    out = [None] * len(rows)
    value = None
    for i, x in enumerate(tr):
        if i == period - 1:
            value = sum(tr[:period]) / period
            out[i] = value
        elif i >= period:
            value = ((period - 1) * value + x) / period
            out[i] = value
    return out

def wilson(wins, n, z=1.959963984540054):
    if not n:
        return None
    p = wins / n
    den = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0.0, center - half), min(1.0, center + half)]

def month_key(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m")

def month_block_ci(rows, seed=20261220, reps=5000):
    by_month = defaultdict(list)
    for r in rows:
        by_month[month_key(int(r["entry_timestamp"]))].append(float(r["net_r"]))
    clusters = [v for _, v in sorted(by_month.items()) if v]
    if len(clusters) < 2:
        return {"months_with_trades": len(clusters), "ci_95": None}
    rng = random.Random(seed)
    n = len(clusters)
    cluster_sums = [sum(v) for v in clusters]
    cluster_counts = [len(v) for v in clusters]
    vals = []
    for _ in range(reps):
        indices = [rng.randrange(n) for _ in range(n)]
        total = sum(cluster_sums[i] for i in indices)
        count = sum(cluster_counts[i] for i in indices)
        vals.append(total / count)
    vals.sort()
    return {"months_with_trades": n, "ci_95": [vals[int(0.025 * reps)], vals[min(reps - 1, int(0.975 * reps))]]}

def stats(rows, cost_name):
    if not rows:
        return {"n": 0, "net_win_rate": None, "mean_gross_r": None, "mean_net_r": None,
                "net_profit_factor": None, "max_drawdown_r_diagnostic": None,
                "wilson_95": None, "month_block_bootstrap": {"months_with_trades": 0, "ci_95": None}}
    ordered = sorted(rows, key=lambda x: (int(x["exit_timestamp"]), x["symbol"], x["candidate_event_id"]))
    net = [float(x["net_r"]) for x in ordered]
    gross = [float(x["gross_r"]) for x in ordered]
    wins, losses = [x for x in net if x > 0], [x for x in net if x < 0]
    curve = peak = max_dd = 0.0
    for x in net:
        curve += x
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    return {
        "n": len(rows), "symbols": len({x["symbol"] for x in rows}), "net_wins": len(wins),
        "net_win_rate": len(wins) / len(rows), "wilson_95": wilson(len(wins), len(rows)),
        "mean_gross_r": statistics.mean(gross), "mean_net_r": statistics.mean(net),
        "net_profit_factor": sum(wins) / -sum(losses) if losses else None,
        "max_drawdown_r_diagnostic": max_dd, "worst_net_r": min(net),
        "month_block_bootstrap": month_block_ci(rows, seed=20261220 + int(cost_name.split("_")[0])),
        "drawdown_note": "Pooled event-time sum is diagnostic only, not a sized portfolio drawdown."
    }

def load_evaluator():
    path = ROOT / "research/historical_candidate_eval_v1.py"
    spec = importlib.util.spec_from_file_location("hes_msr01_evaluator", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def generate_and_score(prereg, manifest, manifest_sha):
    ev = load_evaluator()
    all_results = {split: {cost: [] for cost in COSTS} for split in SPLITS}
    by_symbol, counts = {}, defaultdict(lambda: defaultdict(int))
    symbols = prereg["universe"]
    for symbol in symbols:
        one, four = load_symbol_tf(symbol, "1h"), load_symbol_tf(symbol, "4h")
        e1, a1 = ema([x["close"] for x in one], 20), atr_wilder(one, 14)
        e4_fast, e4_slow = ema([x["close"] for x in four], 20), ema([x["close"] for x in four], 50)
        four_close = [x["timestamp"] + 14400 for x in four]
        symbol_rows = {split: {cost: [] for cost in COSTS} for split in SPLITS}
        last_exit = {split: -1 for split in SPLITS}
        for i in range(50, len(one) - 1):
            signal = one[i]
            signal_close = signal["timestamp"] + 3600
            split_name = "DEV_2023" if SPLITS["DEV_2023"][0] <= signal["timestamp"] < SPLITS["DEV_2023"][1] else "EXPLORATORY_2024" if SPLITS["EXPLORATORY_2024"][0] <= signal["timestamp"] < SPLITS["EXPLORATORY_2024"][1] else None
            if split_name is None:
                continue
            h = latest_closed_htf_index(signal_close, four_close)
            if h < 49 or e4_fast[h] is None or e4_slow[h] is None or e1[i] is None or a1[i] is None:
                counts[split_name][symbol + ":no_valid_closed_htf_or_features"] += 1
                continue
            if e4_fast[h] <= e4_slow[h]:
                continue
            mid, av = e1[i], a1[i]
            band = 0.25 * av
            if not (signal["low"] <= mid + band and signal["high"] >= mid - band
                    and signal["close"] > mid and signal["close"] > one[i - 1]["high"]):
                continue
            entry_i = i + 1
            entry_ts = one[entry_i]["timestamp"]
            if entry_ts != signal_close:
                counts[split_name][symbol + ":next_open_gap"] += 1
                continue
            split_end = SPLITS[split_name][1]
            if entry_ts + 96 * 3600 > split_end or entry_i + 96 > len(one):
                counts[split_name][symbol + ":censored_split_or_horizon"] += 1
                continue
            if entry_ts <= last_exit[split_name]:
                counts[split_name][symbol + ":overlap_excluded"] += 1
                continue
            entry = one[entry_i]["open"]
            risk = max(1.5 * av, 0.011 * entry)
            candidate = {
                "candidate_event_id": f"MSR01-{symbol}-{entry_ts}-LONG",
                "strategy_family_id": "msr01_multisymbol_4h1h_pullback_research",
                "independence_group_id": "msr01:" + symbol,
                "strategy_variant_id": "MSR01_4H_TREND_1H_PULLBACK_RECLAIM_LONG",
                "strategy_family_version": "msr01-v1-preregistered-2026-12-20",
                "symbol": symbol, "timeframe": "1h", "direction": "LONG",
                "entry": entry, "stop_loss": entry - risk, "take_profit": entry + 3.0 * risk,
                "quantity": 1.0, "entry_timestamp": entry_ts,
                "research_only": True, "candidate_generation_authorized": False,
                "decision_authority": False, "risk_gate_bypass": False,
                "execution_enabled": False, "orders_placed": False,
            }
            window = one[entry_i:entry_i + 96]
            base = ev.evaluate_candidate(candidate, window,
                costs={"instrument_type": "SPOT", "fee_bps_per_side": 11.0,
                       "slippage_bps_per_side": 5.0, "conversion_bps_per_side": 0.0},
                timeframe_seconds=3600, max_bars=96)
            if base.get("status") != "RESOLVED":
                counts[split_name][symbol + ":unresolved_or_unscorable"] += 1
                continue
            last_exit[split_name] = int(base["exit_timestamp"])
            counts[split_name][symbol + ":resolved"] += 1
            for cost_name, (fee, slip) in COSTS.items():
                costs = {"instrument_type": "SPOT", "fee_bps_per_side": fee,
                         "slippage_bps_per_side": slip, "conversion_bps_per_side": 0.0,
                         "execution_venue": "GATEIO_SPOT_PRICE_PROXY", "market": symbol,
                         "fee_rate_status": "UNVERIFIED_STRESS_ASSUMPTION_NOT_ACCOUNT_FEE",
                         "slippage_status": "UNVERIFIED_STRESS_ASSUMPTION",
                         "cost_model_status": cost_name + "_ROUND_TRIP_UNVERIFIED",
                         "net_performance_eligible": False}
                outcome = ev.evaluate_candidate(candidate, window, costs=costs,
                                                 timeframe_seconds=3600, max_bars=96)
                if outcome.get("status") != "RESOLVED":
                    raise RuntimeError("COST_SCENARIO_CHANGED_OUTCOME_STATUS")
                outcome["candidate_event_id"], outcome["symbol"], outcome["cost_scenario"] = candidate["candidate_event_id"], symbol, cost_name
                symbol_rows[split_name][cost_name].append(outcome)
                all_results[split_name][cost_name].append(outcome)
        by_symbol[symbol] = {split: {cost: stats(symbol_rows[split][cost], cost) for cost in COSTS} for split in SPLITS}
    pooled = {split: {cost: stats(all_results[split][cost], cost) for cost in COSTS} for split in SPLITS}
    per_symbol_counts = {s: {sp: len([r for r in all_results[sp]["32_BPS"] if r["symbol"] == s]) for sp in SPLITS} for s in symbols}
    gate = {}
    for split in SPLITS:
        x = pooled[split]["32_BPS"]
        eligible_symbols = sum(per_symbol_counts[s][split] >= 20 for s in symbols)
        ci = x["month_block_bootstrap"]["ci_95"]
        gate[split] = {
            "pooled_positions": x["n"], "symbols_with_at_least_20_positions": eligible_symbols,
            "mean_net_r_positive": bool(x["mean_net_r"] is not None and x["mean_net_r"] > 0),
            "net_pf_above_1": bool(x["net_profit_factor"] is not None and x["net_profit_factor"] > 1),
            "month_block_ci_lower_positive": bool(ci is not None and ci[0] > 0),
            "sample_gate_pass": x["n"] >= 100 and eligible_symbols >= 5,
        }
        gate[split]["statistical_screen_pass"] = all(gate[split][k] for k in (
            "sample_gate_pass", "mean_net_r_positive", "net_pf_above_1", "month_block_ci_lower_positive"))
    return {
        "schema": "hes_msr01_multisymbol_4h1h_results_v1", "status": "RESEARCH_ONLY_NO_PROMOTION",
        "preregistration_sha256": sha256(PREREG), "dataset_manifest_sha256": manifest_sha,
        "evaluator_script_sha256": sha256(Path(__file__)),
        "dataset_integrity_status": manifest["integrity_status"],
        "source_coverage_summary": manifest["summary"],
        "data_window": "2023-01-01 through 2024-12-31 UTC only",
        "holdout_2025": "NOT_DOWNLOADED_NOT_READ_NOT_FEATURED_NOT_SCORED",
        "universe": symbols, "split_definitions": {"DEV_2023": "2023-01-01 to 2024-01-01 UTC", "EXPLORATORY_2024": "2024-01-01 to 2025-01-01 UTC"},
        "rule": prereg["rule"],
        "cost_scenarios": {"20_BPS": "10 fee + 0 slippage per side", "32_BPS": "11 fee + 5 slippage per side",
                           "40_BPS": "15 fee + 5 slippage per side", "50_BPS": "20 fee + 5 slippage per side",
                           "status": "UNVERIFIED_STRESS_ONLY; not measured Gate Spot or Tabdeal account costs"},
        "pooled_results": pooled, "per_symbol_results": by_symbol,
        "per_symbol_position_counts": per_symbol_counts, "acceptance_gate": gate,
        "interpretation_limitations": [
            "Long-only Spot price research; no short-side inference.",
            "2024 is exploratory replication, not pristine out-of-sample validation.",
            "Cost scenarios are assumptions; actual target-venue fee tier and slippage are unverified.",
            "Pooled drawdown is a diagnostic sum, not a capital-sized portfolio drawdown.",
            "The fixed 15-pair basket is not a full survivorship-bias-free market universe; results apply only to this prespecified sample.",
            "Gate.io Spot candles are a price proxy, not Tabdeal contract/mark-price execution history."
        ],
        "counts": {split: dict(counts[split]) for split in SPLITS}, "safety": AUTHORITY,
    }

def render_md(report):
    lines = ["# MSR-01 Results — Multi-Symbol 4h Trend / 1h Pullback Reclaim", "",
             "Research only. No strategy promoted. 2025 remains untouched.", "",
             f"- Symbols: {len(report['universe'])}", "- Data: Gate.io official Spot 1h/4h archives, 2023–2024 UTC only.",
             f"- Dataset SHA-256: {report['dataset_manifest_sha256']}",
             f"- Preregistration SHA-256: {report['preregistration_sha256']}",
             f"- Evaluator script SHA-256: {report['evaluator_script_sha256']}", "", "## Pooled results"]
    for split in SPLITS:
        lines += ["", f"### {split}", "", "| Cost | N | Net win | Mean net R | Net PF | Month-block 95% CI |",
                  "|---|---:|---:|---:|---:|---|"]
        for cost in COSTS:
            x = report["pooled_results"][split][cost]
            ci = x["month_block_bootstrap"]["ci_95"]
            lines.append(f"| {cost} | {x['n']} | {x['net_win_rate'] if x['net_win_rate'] is not None else '—'} | {x['mean_net_r'] if x['mean_net_r'] is not None else '—'} | {x['net_profit_factor'] if x['net_profit_factor'] is not None else '—'} | {ci if ci is not None else '—'} |")
        lines += ["", f"Acceptance gate at 32 bps: {report['acceptance_gate'][split]}"]
    lines += ["", "## Per-symbol 32 bps results", "",
              "| Symbol | 2023 N | 2023 Mean net R | 2024 N | 2024 Mean net R |", "|---|---:|---:|---:|---:|"]
    for symbol in report["universe"]:
        a = report["per_symbol_results"][symbol]
        lines.append(f"| {symbol} | {a['DEV_2023']['32_BPS']['n']} | {a['DEV_2023']['32_BPS']['mean_net_r']} | {a['EXPLORATORY_2024']['32_BPS']['n']} | {a['EXPLORATORY_2024']['32_BPS']['mean_net_r']} |")
    lines += ["", "## Limitations", *[f"- {x}" for x in report["interpretation_limitations"]],
              "", "## Safety", "- Research-only; no production, Mother, Risk Gate, Journal, execution or order state changed.",
              "- No merge to main, deployment, paper activation or live orders."]
    return "\n".join(lines) + "\n"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", action="store_true", help="score only after frozen preregistration and data integrity gates pass")
    args = parser.parse_args()
    prereg = load_prereg()
    manifest, manifest_sha = load_manifest()
    coverage = {}
    for symbol in prereg["universe"]:
        coverage[symbol] = {tf: len(load_symbol_tf(symbol, tf)) for tf in ("1h", "4h")}
    if not args.score:
        print(json.dumps({"status": "PREREGISTERED_DATA_READY", "manifest_sha256": manifest_sha,
                          "integrity": manifest["integrity_status"], "symbols": len(prereg["universe"]),
                          "coverage": coverage,
                          "message": "Pass --score explicitly to run the frozen evaluation."}, indent=2))
        return
    report = generate_and_score(prereg, manifest, manifest_sha)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(render_md(report))
    print(json.dumps({"status": report["status"], "dataset_manifest_sha256": manifest_sha,
                      "acceptance_gate": report["acceptance_gate"],
                      "pooled": {s: {c: {"n": report["pooled_results"][s][c]["n"],
                                        "mean_net_r": report["pooled_results"][s][c]["mean_net_r"],
                                        "pf": report["pooled_results"][s][c]["net_profit_factor"],
                                        "ci": report["pooled_results"][s][c]["month_block_bootstrap"]["ci_95"]}
                                 for c in COSTS} for s in SPLITS},
                      "outputs": [str(OUT_JSON), str(OUT_MD)]}, indent=2))

if __name__ == "__main__":
    main()
