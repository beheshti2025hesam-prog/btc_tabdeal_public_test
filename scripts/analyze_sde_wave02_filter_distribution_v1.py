#!/usr/bin/env python3
"""Descriptive-only filter distribution audit for the frozen SDE Wave 02 evaluator."""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BOUNDARIES = {
    "development_2021_2023": (1609459200, 1704067200),
    "exploratory_2024": (1704067200, 1735689600),
}
FAMILIES = {
    "BULL-VOLATILITY-01": ("BULL", "compression"),
    "BEAR-VOLATILITY-01": ("BEAR", "compression"),
    "RANGE-VOLUME-PROFILE-01": ("RANGE", "range"),
}
BOUNDARY_2025_UTC = 1735689600
MIN_COMPRESSION_INDEX = 70


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"MODULE_LOAD_FAILED:{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _quantiles(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    ordered = sorted(float(value) for value in values)

    def at(p: float) -> float:
        position = (len(ordered) - 1) * p
        lower = int(position)
        upper = min(len(ordered) - 1, lower + 1)
        value = ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
        return round(value, 6)

    return {
        "n": len(ordered),
        "p10": at(0.10),
        "p25": at(0.25),
        "median": at(0.50),
        "p75": at(0.75),
        "p90": at(0.90),
    }


def _compression_features(rows: list[dict[str, Any]], t: int, evaluator) -> tuple[float, float]:
    if t < MIN_COMPRESSION_INDEX:
        raise ValueError("COMPRESSION_REFERENCE_WARMUP_INCOMPLETE")
    compression = rows[t - 8:t]
    current_range = max(float(row["high"]) for row in compression) - min(
        float(row["low"]) for row in compression
    )
    reference_ranges = []
    for end in range(t - 9, t - 64, -1):
        window = rows[end - 7:end + 1]
        if len(window) != 8:
            raise ValueError("COMPRESSION_REFERENCE_WINDOW_INVALID")
        reference_ranges.append(
            max(float(row["high"]) for row in window)
            - min(float(row["low"]) for row in window)
        )
    threshold = evaluator.nearest_rank(reference_ranges, 0.20)
    if threshold <= 0:
        raise ValueError("COMPRESSION_REFERENCE_THRESHOLD_NONPOSITIVE")
    prior_volume_median = statistics.median(
        float(row["quote_volume"]) for row in rows[t - 20:t]
    )
    if prior_volume_median <= 0:
        raise ValueError("PRIOR_VOLUME_MEDIAN_NONPOSITIVE")
    volume_ratio = float(rows[t]["quote_volume"]) / prior_volume_median
    return current_range / threshold, volume_ratio


def _range_reentry_components(rows: list[dict[str, Any]], t: int, evaluator) -> dict[str, bool] | None:
    value_area = evaluator.value_area(rows, t)
    if value_area is None:
        return None
    previous_close = float(rows[t - 1]["close"])
    current_close = float(rows[t]["close"])
    short_cross = False
    long_cross = False
    for index in range(t - 3, t):
        if index < 1:
            continue
        if (
            float(rows[index - 1]["close"]) <= value_area["vah"]
            and float(rows[index]["close"]) > value_area["vah"]
        ):
            short_cross = True
        if (
            float(rows[index - 1]["close"]) >= value_area["val"]
            and float(rows[index]["close"]) < value_area["val"]
        ):
            long_cross = True

    short_reentry = (
        short_cross and previous_close > value_area["vah"]
        and value_area["val"] < current_close <= value_area["vah"]
    )
    long_reentry = (
        long_cross and previous_close < value_area["val"]
        and value_area["val"] <= current_close < value_area["vah"]
    )
    return {
        "valid_value_area": True,
        "recent_cross_any": short_cross or long_cross,
        "previous_close_outside": (
            previous_close > value_area["vah"] or previous_close < value_area["val"]
        ),
        "current_close_inside": (
            value_area["val"] <= current_close <= value_area["vah"]
        ),
        "cross_and_previous_close_outside": (
            (short_cross and previous_close > value_area["vah"])
            or (long_cross and previous_close < value_area["val"])
        ),
        "full_reentry_conditions": short_reentry or long_reentry,
    }


def analyze_filter_distributions() -> dict[str, Any]:
    evaluator = _load_module(ROOT / "research/sde_wave02_evaluator_v2.py", "sde_wave02_filter_evaluator")
    labeler_module = _load_module(
        ROOT / "research/sde_causal_regime_labeler_v2.py", "sde_wave02_filter_labeler"
    )
    manifest_path = evaluator.DATA.parent / "manifest.json"
    manifest_sha = evaluator.sha_file(manifest_path)
    if manifest_sha != evaluator.MANIFEST_SHA:
        raise RuntimeError("SOURCE_DATA_MANIFEST_SHA_MISMATCH")

    rows = evaluator.load_rows()
    if len(rows) != 8766:
        raise RuntimeError(f"EXPECTED_8766_PRE_2025_ROWS_GOT_{len(rows)}")
    if evaluator.ts(rows[-1]) >= BOUNDARY_2025_UTC:
        raise RuntimeError("2025_CANDLE_ROW_READ_OR_BOUNDARY_VIOLATION")

    labeler = labeler_module.CausalRegimeLabelerV2(window_bars=55, interval_seconds=evaluator.TF)
    if labeler.policy_sha256 != evaluator.POLICY_SHA:
        raise RuntimeError("REGIME_POLICY_HASH_MISMATCH")
    labels = labeler.label(rows)
    atr = evaluator.wilder_atr(rows)

    report: dict[str, Any] = {
        "schema": "hes.sde_wave02_filter_distribution_audit_v1",
        "status": "PASS",
        "research_only": True,
        "descriptive_only": True,
        "no_parameters_changed": True,
        "rows_read": len(rows),
        "rows_2025_read": False,
        "first_open_time": evaluator.ts(rows[0]),
        "last_open_time": evaluator.ts(rows[-1]),
        "data_manifest_sha256": manifest_sha,
        "regime_policy_sha256": labeler.policy_sha256,
        "compression_reference_min_index": MIN_COMPRESSION_INDEX,
        "threshold_contract": {
            "compression": "current 8-bar range <= nearest-rank 20th percentile of the 55 prior rolling 8-bar reference ranges ending at t-9 through t-63; earliest complete reference window requires t>=70",
            "quote_volume": "current quote_volume >= 1.5 * median quote_volume of preceding 20 bars",
            "breakout": "close beyond current 8-bar compression high (BULL) or low (BEAR)",
            "range_profile": "55-bar trailing volume profile, 20 bins, 70% value area; recent cross and close re-entry required",
        },
        "runs": {},
    }

    for hypothesis, (target_regime, family_type) in FAMILIES.items():
        for split, (start, end) in BOUNDARIES.items():
            start_index = next(i for i, row in enumerate(rows) if evaluator.ts(row) >= start)
            end_index = next(
                (i for i, row in enumerate(rows) if evaluator.ts(row) >= end), len(rows)
            )
            target_indices = [
                index for index in range(start_index, end_index)
                if labels[index].label == target_regime
            ]
            reasons: Counter = Counter()
            compression_ratios: list[float] = []
            volume_ratios_after_compression: list[float] = []
            compression_pass_count = 0
            volume_pass_count = 0
            breakout_pass_count = 0
            candidate_rejection_count = 0
            signals = 0
            range_components: Counter = Counter()

            for index in target_indices:
                if family_type == "compression":
                    signal, reason = evaluator.compression_signal(
                        rows, index, target_regime, atr, target_regime
                    )
                    if index >= MIN_COMPRESSION_INDEX and atr[index] is not None:
                        compression_ratio, volume_ratio = _compression_features(
                            rows, index, evaluator
                        )
                        compression_ratios.append(compression_ratio)
                        if compression_ratio <= 1.0:
                            compression_pass_count += 1
                            volume_ratios_after_compression.append(volume_ratio)
                            if volume_ratio >= 1.5:
                                volume_pass_count += 1
                                compression_window = rows[index - 8:index]
                                compression_high = max(float(row["high"]) for row in compression_window)
                                compression_low = min(float(row["low"]) for row in compression_window)
                                close = float(rows[index]["close"])
                                breakout_pass = (
                                    close > compression_high if target_regime == "BULL"
                                    else close < compression_low
                                )
                                breakout_pass_count += int(breakout_pass)

                    if signal is None:
                        reasons[reason] += 1
                    else:
                        candidate, rejection = evaluator.candidate_for(
                            hypothesis, signal, index, rows, end_index
                        )
                        if candidate is None:
                            candidate_rejection_count += 1
                            reasons[rejection] += 1
                        else:
                            signals += 1
                            reasons["SIGNAL"] += 1
                else:
                    signal, reason = evaluator.range_signal(rows, index, target_regime, atr)
                    if index >= 58 and atr[index] is not None:
                        components = _range_reentry_components(rows, index, evaluator)
                        if components is not None:
                            for key, value in components.items():
                                range_components[key] += int(value)
                    if signal is None:
                        reasons[reason] += 1
                    else:
                        candidate, rejection = evaluator.candidate_for(
                            hypothesis, signal, index, rows, end_index
                        )
                        if candidate is None:
                            candidate_rejection_count += 1
                            reasons[rejection] += 1
                        else:
                            signals += 1
                            reasons["SIGNAL"] += 1

            run: dict[str, Any] = {
                "target_regime": target_regime,
                "target_regime_rows": len(target_indices),
                "reason_counts": dict(sorted(reasons.items())),
                "signals": signals,
                "candidate_rejections": candidate_rejection_count,
            }
            if family_type == "compression":
                run.update({
                    "compression_ratio_vs_preregistered_p20": _quantiles(compression_ratios),
                    "compression_pass_count": compression_pass_count,
                    "volume_ratio_among_compression_pass": _quantiles(volume_ratios_after_compression),
                    "volume_pass_at_preregistered_1_5x": volume_pass_count,
                    "breakout_pass_after_volume": breakout_pass_count,
                })
            else:
                run["range_reentry_components"] = dict(sorted(range_components.items()))

            report["runs"][f"{split}__{hypothesis}"] = run

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(analyze_filter_distributions(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
