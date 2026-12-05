"""Preregistered, research-only tests of two Range V2 alternative entry archetypes.

Reads sealed Gate.io candles and writes only to an explicitly supplied output path.
It never modifies the Range V2 engine, Mother journal, Paper lane or production report.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from forward.range_strategy_engine_v2 import (
    MIN_NET_RR_RESEARCH,
    STOP_BUFFER_ATR,
    CostModel,
    evaluate_range_strategy,
)
from forward.range_strategy_diagnostics_v1 import diagnose_range_candidate
from forward.sealed_jsonl_segments_v1 import logical_sha256, read_jsonl_records
from forward.universal_indicator_engine_v1 import OHLCVBar

SECONDS = {"1m": 60, "15m": 900, "1h": 3600, "4h": 14400}
TIMEFRAMES = ("15m", "1m", "1h", "4h")
COST_BPS = (5, 10, 15, 30)
PREREGISTRATION_ID = "HES-RANGE-ALT-ARCHETYPES-PREREG-V1-20261205"


def load_bars(timeframe: str, path: Path) -> tuple[list[OHLCVBar], str]:
    rows = read_jsonl_records(path)
    digest = logical_sha256(path)
    bars = []
    for row in rows:
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != "gateio_public_spot"
            or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != timeframe
        ):
            raise ValueError("NONCANONICAL_ROW:" + timeframe)
        if row.get("closed") is not True:
            continue
        seconds = SECONDS[timeframe]
        if int(row["close_time"]) != int(row["open_time"]) + seconds:
            raise ValueError("CANDLE_CLOSE_TIME_MISMATCH:" + timeframe)
        bars.append(OHLCVBar(
            int(row["open_time"]), float(row["open"]), float(row["high"]),
            float(row["low"]), float(row["close"]), float(row["volume"]),
            float(row["quote_volume"]), True,
        ))
    bars.sort(key=lambda item: item.timestamp)
    if len({bar.timestamp for bar in bars}) != len(bars):
        raise ValueError("DUPLICATE_CANDLE:" + timeframe)
    if any(
        bars[index + 1].timestamp - bars[index].timestamp != SECONDS[timeframe]
        for index in range(len(bars) - 1)
    ):
        raise ValueError("CANDLE_GAP:" + timeframe)
    return bars, digest


def _number(features: Mapping[str, Any], key: str) -> float | None:
    value = features.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _reversal_long(features: Mapping[str, Any]) -> bool:
    rsi, rsi_prev = _number(features, "rsi_14"), _number(features, "rsi_14_previous")
    mfi, mfi_prev = _number(features, "mfi_14"), _number(features, "mfi_14_previous")
    return (
        rsi is not None and rsi_prev is not None and rsi < 45.0 and rsi > rsi_prev
        and mfi is not None and mfi_prev is not None and mfi > mfi_prev and mfi < 60.0
    )


def _reversal_short(features: Mapping[str, Any]) -> bool:
    rsi, rsi_prev = _number(features, "rsi_14"), _number(features, "rsi_14_previous")
    mfi, mfi_prev = _number(features, "mfi_14"), _number(features, "mfi_14_previous")
    return (
        rsi is not None and rsi_prev is not None and rsi > 55.0 and rsi < rsi_prev
        and mfi is not None and mfi_prev is not None and mfi < mfi_prev and mfi > 40.0
    )


def _geometry(
    *, archetype: str, direction: str, entry: float, stop: float, target: float,
    observed_at: int, feature_snapshot: Mapping[str, Any],
) -> dict[str, Any] | None:
    if direction == "LONG" and not stop < entry < target:
        return None
    if direction == "SHORT" and not target < entry < stop:
        return None
    risk = abs(entry - stop)
    reward = abs(target - entry)
    if risk <= 0 or reward <= 0:
        return None
    return {
        "archetype": archetype,
        "direction": direction,
        "observed_at": datetime.fromtimestamp(observed_at, timezone.utc).isoformat(),
        "observed_close_time": observed_at,
        "entry_reference": entry,
        "stop_loss": stop,
        "take_profit": target,
        "gross_rr": reward / risk,
        "feature_snapshot": dict(feature_snapshot),
        "research_only": True,
        "cost_model_verified": False,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def build_multi_candle_signal(
    bars_15m: Sequence[OHLCVBar], features: Mapping[str, Any],
) -> dict[str, Any] | None:
    """H1: previous 1–3 candle close outside boundary, current candle reclaims."""
    if len(bars_15m) < 4:
        return None
    lower, upper = _number(features, "range_lower"), _number(features, "range_upper")
    atr = _number(features, "atr_14")
    width = _number(features, "range_width")
    if any(value is None for value in (lower, upper, atr, width)) or atr <= 0 or width <= 0:
        return None
    current = bars_15m[-1]
    prior_sweeps = list(bars_15m[-4:-1])
    long_sweeps = [bar for bar in prior_sweeps if bar.low < lower and bar.close <= lower]
    short_sweeps = [bar for bar in prior_sweeps if bar.high > upper and bar.close >= upper]
    long_ok = (
        bool(long_sweeps)
        and current.close > lower
        and current.close <= lower + 0.30 * width
        and current.close > current.open
        and _reversal_long(features)
    )
    short_ok = (
        bool(short_sweeps)
        and current.close < upper
        and current.close >= upper - 0.30 * width
        and current.close < current.open
        and _reversal_short(features)
    )
    if long_ok == short_ok:
        return None
    buffer = STOP_BUFFER_ATR * atr
    midpoint = (lower + upper) / 2.0
    if long_ok:
        sweep = max(long_sweeps, key=lambda bar: bar.timestamp)
        signal = _geometry(
            archetype="MULTI_CANDLE_SWEEP_RECLAIM",
            direction="LONG",
            entry=current.close,
            stop=min(sweep.low, current.low) - buffer,
            target=midpoint,
            observed_at=current.timestamp + 900,
            feature_snapshot={
                **dict(features),
                "sweep_candle_open_time": sweep.timestamp,
                "sweep_candle_low": sweep.low,
                "reclaim_candle_open_time": current.timestamp,
            },
        )
    else:
        sweep = max(short_sweeps, key=lambda bar: bar.timestamp)
        signal = _geometry(
            archetype="MULTI_CANDLE_SWEEP_RECLAIM",
            direction="SHORT",
            entry=current.close,
            stop=max(sweep.high, current.high) + buffer,
            target=midpoint,
            observed_at=current.timestamp + 900,
            feature_snapshot={
                **dict(features),
                "sweep_candle_open_time": sweep.timestamp,
                "sweep_candle_high": sweep.high,
                "reclaim_candle_open_time": current.timestamp,
            },
        )
    return signal


def build_boundary_rejection_signal(
    bars_15m: Sequence[OHLCVBar], features: Mapping[str, Any],
) -> dict[str, Any] | None:
    """H2: persistent range-boundary rejection without a boundary sweep."""
    if not bars_15m:
        return None
    lower, upper = _number(features, "range_lower"), _number(features, "range_upper")
    atr = _number(features, "atr_14")
    width = _number(features, "range_width")
    if any(value is None for value in (lower, upper, atr, width)) or atr <= 0 or width <= 0:
        return None
    current = bars_15m[-1]
    body = max(abs(current.close - current.open), atr * 0.02)
    lower_wick = min(current.open, current.close) - current.low
    upper_wick = current.high - max(current.open, current.close)
    long_ok = (
        current.low >= lower
        and current.low <= lower + 0.35 * atr
        and current.close > lower
        and current.close <= lower + 0.30 * width
        and lower_wick >= 1.25 * body
        and _reversal_long(features)
    )
    short_ok = (
        current.high <= upper
        and current.high >= upper - 0.35 * atr
        and current.close < upper
        and current.close >= upper - 0.30 * width
        and upper_wick >= 1.25 * body
        and _reversal_short(features)
    )
    if long_ok == short_ok:
        return None
    buffer = STOP_BUFFER_ATR * atr
    midpoint = (lower + upper) / 2.0
    if long_ok:
        return _geometry(
            archetype="BOUNDARY_REJECTION_ROTATION",
            direction="LONG",
            entry=current.close,
            stop=current.low - buffer,
            target=midpoint,
            observed_at=current.timestamp + 900,
            feature_snapshot=dict(features),
        )
    return _geometry(
        archetype="BOUNDARY_REJECTION_ROTATION",
        direction="SHORT",
        entry=current.close,
        stop=current.high + buffer,
        target=midpoint,
        observed_at=current.timestamp + 900,
        feature_snapshot=dict(features),
    )


def cost_metrics(signal: Mapping[str, Any], cost_bps: int) -> dict[str, float | bool]:
    entry = float(signal["entry_reference"])
    risk = abs(entry - float(signal["stop_loss"]))
    reward = abs(float(signal["take_profit"]) - entry)
    cost = entry * (cost_bps / 10000.0)
    net_reward = reward - cost
    net_rr = net_reward / (risk + cost) if risk + cost > 0 else float("-inf")
    return {
        "cost_bps_round_trip_assumption": cost_bps,
        "cost_price_assumption": cost,
        "net_rr_estimate": net_rr,
        "cost_pass": net_reward > 0 and net_rr >= MIN_NET_RR_RESEARCH,
    }


def simulate_24h_outcome(
    signal: Mapping[str, Any], bars_1m: Sequence[OHLCVBar],
    open_times_1m: Sequence[int],
) -> dict[str, Any]:
    start = int(signal["observed_close_time"])
    end = start + 24 * 3600
    left = bisect.bisect_left(open_times_1m, start)
    right = bisect.bisect_left(open_times_1m, end)
    window = bars_1m[left:right]
    complete = (
        len(window) == 1440
        and window[0].timestamp == start
        and all(window[i + 1].timestamp - window[i].timestamp == 60 for i in range(len(window) - 1))
    )
    if not complete:
        return {"outcome": "PENDING_24H_COVERAGE_INCOMPLETE", "observed_1m_candles": len(window)}
    direction = signal["direction"]
    stop = float(signal["stop_loss"])
    target = float(signal["take_profit"])
    for index, bar in enumerate(window):
        stop_hit = bar.low <= stop if direction == "LONG" else bar.high >= stop
        target_hit = bar.high >= target if direction == "LONG" else bar.low <= target
        if stop_hit and target_hit:
            return {"outcome": "AMBIGUOUS_SAME_1M_CANDLE", "bar_index": index}
        if stop_hit:
            return {"outcome": "STOP_FIRST", "bar_index": index, "exit_reference": stop}
        if target_hit:
            return {"outcome": "TARGET_FIRST", "bar_index": index, "exit_reference": target}
    return {"outcome": "NO_BARRIER_24H", "bar_index": 1439, "exit_reference": window[-1].close}


def _summarize_signals(
    signals: list[dict[str, Any]], bars_1m: Sequence[OHLCVBar], open_times_1m: Sequence[int],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "raw_signal_count": len(signals),
        "cost_scenarios": {},
    }
    for bps in COST_BPS:
        stats = Counter()
        net_rr_values = []
        all_net_rr_values = []
        for signal in signals:
            metrics = cost_metrics(signal, bps)
            all_net_rr_values.append(metrics["net_rr_estimate"])
            stats["cost_pass" if metrics["cost_pass"] else "cost_reject"] += 1
            if not metrics["cost_pass"]:
                continue
            outcome = simulate_24h_outcome(signal, bars_1m, open_times_1m)
            stats[outcome["outcome"]] += 1
            net_rr_values.append(metrics["net_rr_estimate"])
        result["cost_scenarios"][str(bps)] = {
            **dict(stats),
            "net_rr_estimate_min_all_signals": min(all_net_rr_values) if all_net_rr_values else None,
            "net_rr_estimate_mean_all_signals": (
                sum(all_net_rr_values) / len(all_net_rr_values) if all_net_rr_values else None
            ),
            "net_rr_estimate_max_all_signals": max(all_net_rr_values) if all_net_rr_values else None,
            "net_rr_estimate_mean_cost_pass": (
                sum(net_rr_values) / len(net_rr_values) if net_rr_values else None
            ),
        }
    return result


def run_research(data_dir: Path) -> dict[str, Any]:
    files = {
        "15m": data_dir / "global_market_candles_v1.jsonl",
        "1m": data_dir / "global_market_candles_1m_v1.jsonl",
        "1h": data_dir / "global_market_candles_1h_v1.jsonl",
        "4h": data_dir / "global_market_candles_4h_v1.jsonl",
    }
    loaded: dict[str, list[OHLCVBar]] = {}
    hashes: dict[str, str] = {}
    for timeframe, path in files.items():
        loaded[timeframe], hashes[timeframe] = load_bars(timeframe, path)
    bars_15m, bars_1m, bars_1h, bars_4h = (
        loaded["15m"], loaded["1m"], loaded["1h"], loaded["4h"]
    )
    close_1h = [bar.timestamp + 3600 for bar in bars_1h]
    close_4h = [bar.timestamp + 14400 for bar in bars_4h]
    open_1m = [bar.timestamp for bar in bars_1m]
    eligible = 0
    eligible_windows: list[dict[str, Any]] = []
    first_failure_counts = Counter()
    multi_signals: list[dict[str, Any]] = []
    rejection_signals: list[dict[str, Any]] = []
    for index in range(219, len(bars_15m)):
        current = bars_15m[index]
        observed_epoch = current.timestamp + 900
        n1 = bisect.bisect_right(close_1h, observed_epoch)
        n4 = bisect.bisect_right(close_4h, observed_epoch)
        if n1 < 220 or n4 < 220:
            continue
        w15 = bars_15m[max(0, index - 239):index + 1]
        w1 = bars_1h[max(0, n1 - 240):n1]
        w4 = bars_4h[max(0, n4 - 240):n4]
        observed = datetime.fromtimestamp(observed_epoch, timezone.utc)
        candidate = evaluate_range_strategy(
            source="gateio_public_spot",
            symbol="BTC_USDT",
            timeframe="15m",
            observed_at=observed,
            bars_15m=w15,
            bars_1h=w1,
            bars_4h=w4,
            cost_model=CostModel("ZERO_COST_SCREEN", 0.0, False),
        )
        if candidate.reason_codes:
            first_failure_counts.update(candidate.reason_codes)
        if (
            candidate.state != "NO_CANDIDATE"
            or not candidate.reason_codes
            or candidate.reason_codes[0] != "NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL"
        ):
            continue
        diagnostic = diagnose_range_candidate(candidate, w15)
        if (
            diagnostic.get("status") != "COMPLETE"
            or diagnostic.get("failed_reason_codes") != ["NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL"]
        ):
            continue
        eligible += 1
        eligible_windows.append({
            "observed_at": observed.isoformat(),
            "observed_close_time": observed_epoch,
            "diagnostic_status": diagnostic["status"],
            "diagnostic_failed_reason_codes": diagnostic["failed_reason_codes"],
        })
        multi = build_multi_candle_signal(w15, candidate.feature_snapshot)
        rejection = build_boundary_rejection_signal(w15, candidate.feature_snapshot)
        if multi:
            multi["diagnostic_status"] = diagnostic["status"]
            multi["diagnostic_failed_reason_codes"] = diagnostic["failed_reason_codes"]
            multi_signals.append(multi)
        if rejection:
            rejection["diagnostic_status"] = diagnostic["status"]
            rejection["diagnostic_failed_reason_codes"] = diagnostic["failed_reason_codes"]
            rejection_signals.append(rejection)

    multi_summary = _summarize_signals(multi_signals, bars_1m, open_1m)
    rejection_summary = _summarize_signals(rejection_signals, bars_1m, open_1m)
    multi_ids = {item["observed_close_time"] for item in multi_signals}
    rejection_ids = {item["observed_close_time"] for item in rejection_signals}
    report = {
        "schema": "hes_range_alt_entry_research_v1",
        "preregistration_id": PREREGISTRATION_ID,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "setup_timeframe": "15m",
        "htf_timeframes": ["1h", "4h"],
        "outcome_timeframe": "1m",
        "policy_version": "2.0.0-research",
        "sample_selection": {
            "existing_engine_state": "NO_CANDIDATE",
            "existing_engine_first_failure": "NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL",
            "diagnostic_status_required": "COMPLETE",
            "diagnostic_failed_reason_codes_exact": ["NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL"],
            "quality_gates_relaxed": False,
            "eligible_window_count": eligible,
            "eligible_windows": eligible_windows,
        },
        "first_failure_reason_counts_all_windows": dict(first_failure_counts),
        "hypotheses": {
            "multi_candle_sweep_reclaim": {
                **multi_summary,
                "unique_signal_windows": len(multi_ids),
            },
            "boundary_rejection_rotation": {
                **rejection_summary,
                "unique_signal_windows": len(rejection_ids),
            },
            "overlap_window_count": len(multi_ids & rejection_ids),
        },
        "signals": {
            "multi_candle_sweep_reclaim": multi_signals,
            "boundary_rejection_rotation": rejection_signals,
        },
        "source_files": {
            timeframe: {
                "path": str(files[timeframe]),
                "logical_sha256": hashes[timeframe],
                "closed_rows": len(loaded[timeframe]),
                "first_open_utc": datetime.fromtimestamp(loaded[timeframe][0].timestamp, timezone.utc).isoformat(),
                "last_close_utc": datetime.fromtimestamp(
                    loaded[timeframe][-1].timestamp + SECONDS[timeframe], timezone.utc
                ).isoformat(),
            }
            for timeframe in TIMEFRAMES
        },
        "authority": {
            "research_only": True,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
            "capital_mutated": False,
        },
        "limitations": [
            "Entry is a closed-15m reference price, not a verified fill.",
            "Round-trip costs are assumptions, not verified fees or slippage.",
            "24h outcomes use only complete contiguous 1m windows; incomplete horizons remain pending.",
            "This sample is restricted to windows passing all existing V2 quality gates and failing only the current entry pattern.",
            "This report is descriptive research only and cannot promote or authorize a strategy family.",
        ],
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("/opt/hes-trade-agent/data/forward"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data_dir = args.data_dir.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit("OUTPUT_ALREADY_EXISTS")
    if output == data_dir or data_dir in output.parents:
        raise SystemExit("OUTPUT_MUST_BE_OUTSIDE_INPUT_DATA_DIRECTORY")
    report = run_research(data_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "eligible_window_count": report["sample_selection"]["eligible_window_count"],
        "multi_candle_signal_count": report["hypotheses"]["multi_candle_sweep_reclaim"]["raw_signal_count"],
        "boundary_rejection_signal_count": report["hypotheses"]["boundary_rejection_rotation"]["raw_signal_count"],
        "authority": report["authority"],
    }, indent=2))


if __name__ == "__main__":
    main()
