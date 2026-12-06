"""One-shot chronological development/validation runner for Range v3 H3-FA."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from math import sqrt
from pathlib import Path
import sys
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forward.range_strategy_engine_v3 import (
    BAR_SECONDS, COST_GRID_BPS, MAX_HOLDING_BARS, MIN_BARS_15M, CostModel,
    evaluate_range_strategy_v3, frozen_grid_sha256, load_frozen_grid,
)
from forward.universal_indicator_engine_v1 import OHLCVBar

DEFAULT_SOURCE = Path(
    "/opt/hes-trade-agent/evidence/research/"
    "range_v2_gateio_oos_20261119_20261205/gateio_btcusdt_15m_closed_100d.jsonl"
)
EXPECTED_SOURCE_SHA256 = "185df68cd1bd73fdd5373d551507332a336c92ec86bcbddf808ee22e20ecfd3a"
COSTS_BPS = COST_GRID_BPS
EMBARGO_BARS = MAX_HOLDING_BARS


def load_source(path: Path) -> tuple[list[OHLCVBar], str]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EXPECTED_SOURCE_SHA256:
        raise ValueError("RANGE_V3_DEVELOPMENT_SOURCE_HASH_MISMATCH")
    bars = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if (row.get("source") != "gateio_public_spot" or row.get("symbol") != "BTC_USDT"
                or row.get("timeframe") != "15m" or row.get("closed") is not True):
            raise ValueError("RANGE_V3_NONCANONICAL_OR_UNCLOSED_SOURCE")
        bars.append(OHLCVBar(
            int(row["open_time"]), float(row["open"]), float(row["high"]),
            float(row["low"]), float(row["close"]), float(row["volume"]),
            float(row["quote_volume"]), True))
    if len(bars) != 9600:
        raise ValueError("RANGE_V3_DEVELOPMENT_SOURCE_ROW_COUNT_MISMATCH")
    if any(bars[i+1].timestamp - bars[i].timestamp != BAR_SECONDS for i in range(len(bars)-1)):
        raise ValueError("RANGE_V3_DEVELOPMENT_SOURCE_GAP")
    return bars, digest


def wilson_interval(wins: int, n: int, z: float = 1.959963984540054):
    if n <= 0:
        return None
    p = wins / n
    den = 1.0 + z*z/n
    center = (p + z*z/(2*n)) / den
    margin = z * sqrt((p*(1-p)/n) + z*z/(4*n*n)) / den
    return [round(max(0.0, center-margin)*100, 4), round(min(1.0, center+margin)*100, 4)]


def settle_trade(bars, signal_index, evaluation, cost_bps, segment_end):
    entry_index = signal_index + 1
    last_index = min(segment_end - 1, entry_index + MAX_HOLDING_BARS - 1)
    if entry_index >= segment_end or last_index < entry_index + MAX_HOLDING_BARS - 1:
        return None, "CENSORED_NO_FULL_HORIZON"
    entry = bars[entry_index].open
    stop, target, direction = evaluation.stop_loss, evaluation.take_profit, evaluation.direction
    if direction == "LONG" and not stop < entry < target:
        return None, "INVALID_NEXT_OPEN_GEOMETRY"
    if direction == "SHORT" and not target < entry < stop:
        return None, "INVALID_NEXT_OPEN_GEOMETRY"

    exit_price = None
    exit_index = None
    outcome = None
    for j in range(entry_index, last_index + 1):
        bar = bars[j]
        if direction == "LONG":
            if bar.open <= stop:
                exit_price, exit_index, outcome = bar.open, j, "STOP_GAP"
                break
            if bar.open >= target:
                exit_price, exit_index, outcome = target, j, "TARGET_GAP"
                break
            if bar.low <= stop:
                exit_price, exit_index, outcome = stop, j, "STOP"
                break
            if bar.high >= target:
                exit_price, exit_index, outcome = target, j, "TARGET"
                break
        else:
            if bar.open >= stop:
                exit_price, exit_index, outcome = bar.open, j, "STOP_GAP"
                break
            if bar.open <= target:
                exit_price, exit_index, outcome = target, j, "TARGET_GAP"
                break
            if bar.high >= stop:
                exit_price, exit_index, outcome = stop, j, "STOP"
                break
            if bar.low <= target:
                exit_price, exit_index, outcome = target, j, "TARGET"
                break
    if exit_price is None:
        exit_index, exit_price, outcome = last_index, bars[last_index].close, "TIME_EXIT"
    signed = exit_price-entry if direction == "LONG" else entry-exit_price
    cost = entry * (cost_bps / 10000.0)
    risk = abs(entry-stop)
    net_r = (signed-cost)/(risk+cost)
    return {
        "signal_index": signal_index, "entry_index": entry_index, "exit_index": exit_index,
        "direction": direction, "entry": entry, "stop": stop, "target": target,
        "exit_price": exit_price, "outcome": outcome, "net_r": net_r,
        "cost_bps": cost_bps, "event_id": evaluation.event_id,
    }, None


def summarize(trades, rejects):
    if not trades:
        return {
            "resolved_trades": 0, "wins": 0, "win_rate_pct": None,
            "win_rate_95pct_wilson_ci": None, "mean_net_r": None, "median_net_r": None,
            "total_net_r": 0.0, "profit_factor": None, "max_drawdown_r": 0.0,
            "cvar_95_net_r": None, "outcomes": {}, "rejects": dict(rejects),
        }
    rs = [t["net_r"] for t in trades]
    wins = sum(x > 0 for x in rs)
    equity = peak = max_dd = 0.0
    for value in rs:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak-equity)
    gross_profit = sum(x for x in rs if x > 0)
    gross_loss = abs(sum(x for x in rs if x < 0))
    worst_n = max(1, int(len(rs)*0.05 + 0.999999))
    return {
        "resolved_trades": len(rs), "wins": wins,
        "win_rate_pct": round(100*wins/len(rs), 4),
        "win_rate_95pct_wilson_ci": wilson_interval(wins, len(rs)),
        "mean_net_r": round(mean(rs), 8), "median_net_r": round(median(rs), 8),
        "total_net_r": round(sum(rs), 8),
        "profit_factor": round(gross_profit/gross_loss, 8) if gross_loss else None,
        "max_drawdown_r": round(max_dd, 8),
        "cvar_95_net_r": round(mean(sorted(rs)[:worst_n]), 8),
        "outcomes": {k: sum(t["outcome"] == k for t in trades)
                     for k in sorted({t["outcome"] for t in trades})},
        "rejects": dict(rejects),
    }


def scan_signals(bars, config, start_index, end_index):
    signals = []
    rejection_counts = {}
    boundary_rejection_counts = {}
    for i in range(max(MIN_BARS_15M-1, start_index), min(end_index, len(bars)-1)):
        window = bars[max(0, i-239):i+1]
        observed = datetime.fromtimestamp(bars[i].timestamp+BAR_SECONDS, tz=timezone.utc)
        evaluation = evaluate_range_strategy_v3(
            source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
            observed_at=observed, bars_15m=window,
            cost_model=CostModel("ASSUMED_15BP_SELECTION", 0.0015, False),
            config=config)
        if evaluation.state == "RESEARCH_CANDIDATE":
            signals.append((i, evaluation))
        else:
            for reason in evaluation.reason_codes:
                rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            nested = evaluation.feature_snapshot.get("boundary_rejection_counts", {})
            for reason, count in nested.items():
                boundary_rejection_counts[reason] = boundary_rejection_counts.get(reason, 0) + int(count)
    return signals, rejection_counts, boundary_rejection_counts


def replay_segment(bars, signals, cost_bps, segment_start, segment_end):
    trades, rejects = [], {}
    last_exit_index = segment_start - 1
    for signal_index, evaluation in signals:
        if signal_index < segment_start or signal_index >= segment_end:
            continue
        entry_index = signal_index + 1
        if entry_index <= last_exit_index:
            rejects["OVERLAP_SUPPRESSED"] = rejects.get("OVERLAP_SUPPRESSED", 0) + 1
            continue
        trade, reason = settle_trade(bars, signal_index, evaluation, cost_bps, segment_end)
        if reason:
            rejects[reason] = rejects.get(reason, 0) + 1
            continue
        trades.append(trade)
        last_exit_index = trade["exit_index"]
    return summarize(trades, rejects), trades


def evaluate_config(bars, config, segment):
    start, end = segment
    signals, rejection_counts, boundary_rejection_counts = scan_signals(bars, config, start, end-EMBARGO_BARS)
    result = {
        "config_id": config.config_id,
        "parameters": {
            "pivot_lookback_bars": config.pivot_lookback_bars,
            "pivot_cluster_tolerance_atr": config.pivot_cluster_tolerance_atr,
            "minimum_breach_excursion_atr": config.minimum_breach_excursion_atr,
            "stop_buffer_atr": config.stop_buffer_atr,
        },
        "raw_candidate_signals": len(signals),
        "rejection_reason_counts": rejection_counts,
        "boundary_rejection_detail_counts": boundary_rejection_counts,
        "cost_scenarios": {},
    }
    for cost in COSTS_BPS:
        summary, trades = replay_segment(bars, signals, cost, start, end)
        result["cost_scenarios"][str(cost)] = summary
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=ROOT/"research/range_strategy_v3/range_v3_dev_report.json")
    args = parser.parse_args()

    bars, source_hash = load_source(args.source)
    grid = load_frozen_grid()
    n = len(bars)
    train_end = int(n*0.60)
    validation_end = int(n*0.80)
    segments = {
        "train": (MIN_BARS_15M-1, train_end),
        "validation": (train_end+EMBARGO_BARS, validation_end),
        "historical_diagnostic": (validation_end+EMBARGO_BARS, n),
    }
    train_results = []
    for config in grid:
        train_results.append(evaluate_config(bars, config, segments["train"]))
    eligible = [
        r for r in train_results
        if r["cost_scenarios"]["15"]["resolved_trades"] >= 100
        and r["cost_scenarios"]["15"]["mean_net_r"] is not None
        and r["cost_scenarios"]["15"]["mean_net_r"] > 0
    ]
    selected = None
    if eligible:
        selected = sorted(eligible, key=lambda r: (
            -r["cost_scenarios"]["15"]["mean_net_r"],
            r["cost_scenarios"]["15"]["max_drawdown_r"],
            -r["cost_scenarios"]["15"]["resolved_trades"],
            r["config_id"]))[0]
    report = {
        "schema": "hes_range_v3_development_report_v1",
        "hypothesis_id": "H3-FA",
        "family_version": "hes-range-mean-reversion-v3.0.0-research",
        "source_sha256": source_hash,
        "source_rows": n,
        "source_start_utc": datetime.fromtimestamp(bars[0].timestamp, tz=timezone.utc).isoformat(),
        "source_end_utc": datetime.fromtimestamp(bars[-1].timestamp+BAR_SECONDS, tz=timezone.utc).isoformat(),
        "grid_sha256": frozen_grid_sha256(),
        "engine_sha256": hashlib.sha256((ROOT/"forward/range_strategy_engine_v3.py").read_bytes()).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "journal_writer_sha256": hashlib.sha256((ROOT/"forward/range_strategy_v3_journal.py").read_bytes()).hexdigest(),
        "grid_configurations": len(grid),
        "split_method": "chronological_60_20_20_with_64_bar_embargo",
        "segments": {k: {"start_index": v[0], "end_index_exclusive": v[1],
                         "eligible_signal_rows": max(0, v[1]-EMBARGO_BARS-v[0])} for k,v in segments.items()},
        "selection_rule": "train_only_max_mean_net_R_at_15bp_subject_to_100_resolved_events_and_positive_expectancy",
        "train_configurations": train_results,
        "selected_config_id": selected["config_id"] if selected else None,
        "validation": None,
        "historical_diagnostic": None,
        "status": "INSUFFICIENT_DEVELOPMENT_EVENTS" if not selected else "TRAIN_SELECTED_VALIDATION_PENDING",
        "limitations": [
            "The 90-day source overlaps this 100-day source and is not an independent sample.",
            "The historical final 20 percent is a diagnostic only, not independent OOS.",
            "Costs are 5/10/15/30 bp assumptions, not verified execution costs.",
            "No historical News context is included.",
            "15m stop-first resolution is used; no 1m precision execution model is inferred.",
        ],
        "candidate_generation_authorized": False,
        "mother_selection_eligible": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    if selected:
        config = next(c for c in grid if c.config_id == selected["config_id"])
        validation = evaluate_config(bars, config, segments["validation"])
        diagnostic = evaluate_config(bars, config, segments["historical_diagnostic"])
        report["validation"] = validation
        report["historical_diagnostic"] = diagnostic
        val = validation["cost_scenarios"]["15"]
        if val["resolved_trades"] == 0:
            report["status"] = "VALIDATION_INCONCLUSIVE_NO_RESOLVED_EVENTS"
        elif val["mean_net_r"] is None or val["mean_net_r"] <= 0:
            report["status"] = "VALIDATION_REJECTED_NONPOSITIVE_EXPECTANCY"
        else:
            report["status"] = "VALIDATION_NOT_REJECTED_NOT_PROMOTED"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False)+"\n")
    print(json.dumps({
        "output": str(args.output), "source_rows": n, "grid_sha256": report["grid_sha256"],
        "train_status": report["status"], "selected_config_id": report["selected_config_id"],
        "train_15bp": [
            {"config_id": r["config_id"],
             "raw_candidates": r["raw_candidate_signals"],
             "resolved": r["cost_scenarios"]["15"]["resolved_trades"],
             "mean_net_r": r["cost_scenarios"]["15"]["mean_net_r"],
             "win_rate_pct": r["cost_scenarios"]["15"]["win_rate_pct"]}
            for r in train_results
        ],
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
