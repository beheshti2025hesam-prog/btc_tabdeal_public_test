"""Read-only replay of recent VPS Gate.io forward candles for Range v2."""
from __future__ import annotations

import bisect
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forward.range_strategy_diagnostics_v1 import (
    SCHEMA as DIAGNOSTIC_SCHEMA,
    VERSION as DIAGNOSTIC_VERSION,
    diagnose_range_candidate,
)
from forward.range_strategy_engine_v2 import (
    MAX_HTF_EMA50_SLOPE_ATR,
    CostModel,
    evaluate_range_strategy,
)
from forward.range_research_observer_v1 import build_range_observation_id, range_input_window_sha256
from forward.sealed_jsonl_segments_v1 import logical_sha256, read_jsonl_records
from forward.universal_indicator_engine_v1 import OHLCVBar

DATA = Path("/opt/hes-trade-agent/data/forward")
FILES = {
    "15m": DATA / "global_market_candles_v1.jsonl",
    "1m": DATA / "global_market_candles_1m_v1.jsonl",
    "1h": DATA / "global_market_candles_1h_v1.jsonl",
    "4h": DATA / "global_market_candles_4h_v1.jsonl",
}
SECONDS = {"15m": 900, "1m": 60, "1h": 3600, "4h": 14400}
COSTS = (5, 10, 15, 30)
FEATURES = {
    "choppiness_14": "choppiness_14",
    "efficiency_ratio_20": "efficiency_ratio_20",
    "range_persistence": "range_persistence",
    "range_width_atr": "range_width_atr",
    "lower_boundary_touches": "lower_boundary_touches",
    "upper_boundary_touches": "upper_boundary_touches",
    "adx_14_15m": "adx_14_15m",
    "adx_14_1h": "adx_14_1h",
    "adx_14_4h": "adx_14_4h",
    "ema50_slope_atr_1h": "ema50_slope_atr_1h",
    "ema50_slope_atr_4h": "ema50_slope_atr_4h",
}


def load(tf: str, path: Path):
    rows = read_jsonl_records(path)
    digest = logical_sha256(path)
    bars = []
    for row in rows:
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != "gateio_public_spot"
            or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != tf
        ):
            raise ValueError("NONCANONICAL_ROW:" + tf)
        if row.get("closed") is not True:
            continue
        if int(row["close_time"]) != int(row["open_time"]) + SECONDS[tf]:
            raise ValueError("CANDLE_CLOSE_TIME_MISMATCH:" + tf)
        bars.append(
            OHLCVBar(
                int(row["open_time"]),
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
                float(row["quote_volume"]),
                True,
            )
        )
    bars.sort(key=lambda bar: bar.timestamp)
    if len({bar.timestamp for bar in bars}) != len(bars):
        raise ValueError("DUPLICATE_CANDLE:" + tf)
    if any(
        bars[index + 1].timestamp - bars[index].timestamp != SECONDS[tf]
        for index in range(len(bars) - 1)
    ):
        raise ValueError("CANDLE_GAP:" + tf)
    return bars, digest


def _window_sha256(bars):
    """Compatibility wrapper around the shared Range/Mother window hash."""
    return range_input_window_sha256(bars)


def _quantile(values, probability):
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction, 6)


def _feature_quantiles(samples):
    return {
        key: {
            "sample_count": len(values),
            "p10": _quantile(values, 0.10),
            "p25": _quantile(values, 0.25),
            "p50": _quantile(values, 0.50),
            "p75": _quantile(values, 0.75),
            "p90": _quantile(values, 0.90),
        }
        for key, values in samples.items()
    }


def main():
    loaded = {}
    hashes = {}
    for timeframe, path in FILES.items():
        loaded[timeframe], hashes[timeframe] = load(timeframe, path)

    bars_15m = loaded["15m"]
    bars_1m = loaded["1m"]
    bars_1h = loaded["1h"]
    bars_4h = loaded["4h"]
    h1_close_times = [bar.timestamp + 3600 for bar in bars_1h]
    h4_close_times = [bar.timestamp + 14400 for bar in bars_4h]
    m1_open_times = [bar.timestamp for bar in bars_1m]

    costs = {
        str(bps): {
            "raw_candidates": 0,
            "cost_pass": 0,
            "cost_reject": 0,
            "one_minute_window_complete": 0,
            "one_minute_window_missing": 0,
        }
        for bps in COSTS
    }
    first_failure_counts = Counter()
    multi_failure_counts = Counter()
    diagnostic_incomplete_counts = Counter()
    diagnostic_integrity_errors = Counter()
    boundary_side_counts = Counter()
    feature_samples = {key: [] for key in FEATURES}
    evaluated_windows = 0
    feature_complete_windows = 0
    candidate_count = 0
    latest_observation = None
    discovery_rows = []

    for index in range(219, len(bars_15m)):
        bar = bars_15m[index]
        observed_epoch = bar.timestamp + 900
        h1_count = bisect.bisect_right(h1_close_times, observed_epoch)
        h4_count = bisect.bisect_right(h4_close_times, observed_epoch)
        if h1_count < 220 or h4_count < 220:
            continue

        evaluated_windows += 1
        window_15m = bars_15m[max(0, index - 239):index + 1]
        window_1h = bars_1h[max(0, h1_count - 240):h1_count]
        window_4h = bars_4h[max(0, h4_count - 240):h4_count]
        observed = datetime.fromtimestamp(observed_epoch, tz=timezone.utc)

        candidate = evaluate_range_strategy(
            source="gateio_public_spot",
            symbol="BTC_USDT",
            timeframe="15m",
            observed_at=observed,
            bars_15m=window_15m,
            bars_1h=window_1h,
            bars_4h=window_4h,
            cost_model=CostModel("ZERO_COST_SCREEN", 0.0, False),
        )
        input_hashes = {
            "15m": _window_sha256(window_15m),
            "1h": _window_sha256(window_1h),
            "4h": _window_sha256(window_4h),
        }
        latest_observation = {
            "schema": "hes_range_research_observation_v1",
            "observation_id": build_range_observation_id(
                policy_version=candidate.policy_version,
                observed_at=candidate.observed_at,
                input_window_sha256=input_hashes,
            ),
            "family_id": candidate.family_id,
            "family_version": candidate.family_version,
            "policy_id": candidate.policy_id,
            "policy_version": candidate.policy_version,
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "15m",
            "observed_at": candidate.observed_at,
            "last_closed_15m_open_time": window_15m[-1].timestamp,
            "last_closed_15m_close_time": window_15m[-1].timestamp + 900,
            "input_window_sha256": input_hashes,
            "input_window_candles": {
                "15m": len(window_15m), "1h": len(window_1h), "4h": len(window_4h),
            },
            "state": candidate.state,
            "direction": candidate.direction,
            "reason_codes": list(candidate.reason_codes),
            "feature_snapshot": dict(candidate.feature_snapshot),
            "entry_reference": candidate.entry_reference,
            "stop_loss": candidate.stop_loss,
            "take_profit": candidate.take_profit,
            "gross_rr": candidate.gross_rr,
            "net_rr_estimate": candidate.net_rr_estimate,
            "cost_model_id": candidate.cost_model_id,
            "cost_model_verified": False,
            "research_only": True,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }

        diagnostic = diagnose_range_candidate(candidate, window_15m)
        if diagnostic["status"] == "COMPLETE":
            feature_complete_windows += 1
            multi_failure_counts.update(diagnostic["failed_reason_codes"])
            checks = diagnostic.get("checks", {})
            range_regime = (
                "RANGE"
                if (
                    all(checks.get(name, {}).get("status") == "PASS" for name in (
                        "range_classifier", "trend_strength", "higher_timeframe_directional_pressure"
                    ))
                    and abs(float(candidate.feature_snapshot["ema50_slope_atr_1h"])) <= MAX_HTF_EMA50_SLOPE_ATR
                    and abs(float(candidate.feature_snapshot["ema50_slope_atr_4h"])) <= MAX_HTF_EMA50_SLOPE_ATR
                )
                else "NO_TRADE"
            )
            discovery_rows.append({
                "schema": "hes_blackbox_range_feature_snapshot_v1",
                "event_id": latest_observation["observation_id"],
                "observed_at": candidate.observed_at,
                "market_regime": range_regime,
                "feature_snapshot": dict(candidate.feature_snapshot),
                "source": "gateio_public_spot",
                "symbol": "BTC_USDT",
                "timeframe": "15m",
                "family_id": candidate.family_id,
                "family_version": candidate.family_version,
                "policy_version": candidate.policy_version,
                "input_window_sha256": dict(input_hashes),
                "research_only": True,
                "outcomes_used_for_discovery": False,
                "training_eligible": False,
                "candidate_generation_authorized": False,
                "confirmation_approved": False,
                "risk_approved": False,
                "decision_authority": False,
                "cost_model_verified": False,
                "execution_enabled": False,
                "orders_placed": False,
            })
            for check_name in (
                "lower_boundary_touch_separation",
                "upper_boundary_touch_separation",
            ):
                if checks.get(check_name, {}).get("status") == "FAIL":
                    boundary_side_counts[check_name] += 1
            for output_name, feature_name in FEATURES.items():
                value = candidate.feature_snapshot.get(feature_name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    feature_samples[output_name].append(float(value))
        elif diagnostic["status"] == "INCOMPLETE":
            diagnostic_incomplete_counts.update(diagnostic.get("reason_codes", []))
        else:
            diagnostic_integrity_errors.update(diagnostic.get("reason_codes", []))

        if candidate.state != "RESEARCH_CANDIDATE":
            if candidate.reason_codes:
                first_failure_counts.update(candidate.reason_codes)
            continue

        candidate_count += 1
        for bps in COSTS:
            item = costs[str(bps)]
            item["raw_candidates"] += 1
            entry = candidate.entry_reference
            risk = abs(entry - candidate.stop_loss)
            reward = abs(candidate.take_profit - entry)
            cost = entry * (bps / 10000.0)
            net_rr = (reward - cost) / (risk + cost)
            if reward <= cost or net_rr < 1.20:
                item["cost_reject"] += 1
                continue
            item["cost_pass"] += 1

            # A complete next-15m 1m window is only a data-availability check.
            start = observed_epoch
            end = start + 900
            left = bisect.bisect_left(m1_open_times, start)
            right = bisect.bisect_left(m1_open_times, end)
            window_1m = bars_1m[left:right]
            complete = (
                len(window_1m) == 15
                and window_1m[0].timestamp == start
                and all(
                    window_1m[j + 1].timestamp - window_1m[j].timestamp == 60
                    for j in range(len(window_1m) - 1)
                )
            )
            item[
                "one_minute_window_complete" if complete else "one_minute_window_missing"
            ] += 1

    diagnostic_status = (
        "COMPLETE"
        if feature_complete_windows == evaluated_windows
        and not diagnostic_integrity_errors
        else "PARTIAL"
    )
    updated_at = datetime.now(timezone.utc).isoformat()
    discovery_output = DATA / "blackbox_range_feature_snapshots_v1.jsonl"
    discovery_tmp = discovery_output.with_name(discovery_output.name + ".tmp")
    if discovery_output.is_symlink() or discovery_tmp.is_symlink():
        raise ValueError("RANGE_DISCOVERY_OUTPUT_SYMLINK_REJECTED")
    discovery_output.parent.mkdir(parents=True, exist_ok=True)
    with discovery_tmp.open("w", encoding="utf-8") as stream:
        for row in discovery_rows:
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(discovery_tmp, discovery_output)
    report = {
        "schema": "hes_range_strategy_v2_forward_shadow_report",
        "policy_version": "2.0.0-research",
        "updated_at": updated_at,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "latest_observation": latest_observation,
        "status": "RESEARCH_ONLY_NOT_ACTIVE",
        "execution_enabled": False,
        "orders_placed": False,
        "source_files": {
            timeframe: {
                "path": str(FILES[timeframe]),
                "sha256": hashes[timeframe],
                "hash_semantics": "LOGICAL_SEALED_JSONL_CONTENT",
                "rows": len(loaded[timeframe]),
                "first_open_utc": datetime.fromtimestamp(
                    loaded[timeframe][0].timestamp, tz=timezone.utc
                ).isoformat(),
                "last_close_utc": datetime.fromtimestamp(
                    loaded[timeframe][-1].timestamp + SECONDS[timeframe],
                    tz=timezone.utc,
                ).isoformat(),
            }
            for timeframe in FILES
        },
        "htf_source": "actual Gate.io 1h and 4h candle files; no resampling",
        "setup_source": "actual closed Gate.io 15m candle file",
        "precision_source": (
            "actual closed Gate.io 1m candle file; window completeness only, "
            "no precision-entry approval"
        ),
        "evaluated_setup_count": evaluated_windows,
        "candidate_setup_count": candidate_count,
        "rejection_reason_counts": dict(first_failure_counts),
        "diagnostics": {
            "schema": DIAGNOSTIC_SCHEMA,
            "version": DIAGNOSTIC_VERSION,
            "status": diagnostic_status,
            "method": "OVERLAPPING_INDEPENDENT_PREDICATE_COUNTS",
            "evaluated_windows": evaluated_windows,
            "feature_complete_windows": feature_complete_windows,
            "feature_incomplete_reason_counts": dict(diagnostic_incomplete_counts),
            "integrity_error_counts": dict(diagnostic_integrity_errors),
            "first_failure_counts": dict(first_failure_counts),
            "multi_failure_reason_counts_overlapping": dict(multi_failure_counts),
            "boundary_touch_side_failure_counts": dict(boundary_side_counts),
            "feature_quantiles": _feature_quantiles(feature_samples),
            "interpretation": (
                "Multi-failure counts overlap and are not additive. They describe "
                "independent failed predicates on the same closed-candle windows; "
                "they do not authorize candidates or imply that any threshold should change."
            ),
        },
        "cost_scenarios": costs,
        "limitations": [
            "This is a read-only replay of append-only VPS candle files, not a live paper order.",
            "A complete 1m window is only a data-availability check; the 1m precision-entry contract is not implemented here.",
            "Cost scenarios are assumptions, not verified fills or fee schedules.",
            "No candidate is an approval; all family candidates remain research-only.",
            "Multi-failure diagnostics are non-authoritative and do not alter engine outcomes.",
        ],
    }
    output = DATA / "range_strategy_v2_forward_shadow_latest.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(
        json.dumps(
            {
                "output": str(output),
                "evaluated_setup_count": evaluated_windows,
                "candidate_setup_count": candidate_count,
                "diagnostic_status": diagnostic_status,
                "first_failure_counts": dict(first_failure_counts),
                "multi_failure_reason_counts_overlapping": dict(multi_failure_counts),
                "diagnostic_integrity_errors": dict(diagnostic_integrity_errors),
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
