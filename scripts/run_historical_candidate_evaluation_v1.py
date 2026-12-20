#!/usr/bin/env python3
"""Replay approved HES families with independent candle-based outcome accounting.

Only Range V2 and the three frozen Indicator V1 variants are ranked. Strategy locks
and unavailable historical evidence are respected; no live authority is changed.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import importlib.util
import json
import math
import random
import statistics
import sys
import types
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"INVALID_JSONL:{path}:{line_no}") from exc
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    h = hashlib.sha256()
    with tmp.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            line = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
            stream.write(line)
            h.update(line.encode("utf-8"))
        stream.flush()
    tmp.replace(path)
    return h.hexdigest()


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"MODULE_LOAD_FAILED:{name}:{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_package(name: str, package_dir: Path):
    init = package_dir / "__init__.py"
    if init.exists():
        spec = importlib.util.spec_from_file_location(
            name, init, submodule_search_locations=[str(package_dir)]
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"PACKAGE_LOAD_FAILED:{name}:{package_dir}")
        package = importlib.util.module_from_spec(spec)
        sys.modules[name] = package
        spec.loader.exec_module(package)
        return package
    package = types.ModuleType(name)
    package.__path__ = [str(package_dir)]
    sys.modules[name] = package
    return package


def load_active_release(release_dir: Path):
    sys.path.insert(0, str(release_dir))
    load_package("core", release_dir / "core")
    alias = "hes_active_forward"
    package = types.ModuleType(alias)
    package.__path__ = [str(release_dir / "forward")]
    sys.modules[alias] = package
    engine = load_module(alias + ".universal_indicator_engine_v1",
                         release_dir / "forward/universal_indicator_engine_v1.py")
    range_engine = load_module(alias + ".range_strategy_engine_v2",
                               release_dir / "forward/range_strategy_engine_v2.py")
    indicator_family = load_module(alias + ".indicator_strategy_family_v1",
                                    release_dir / "forward/indicator_strategy_family_v1.py")
    return engine, range_engine, indicator_family


def validate_rows(rows: list[dict], timeframe: str) -> None:
    step = {"15m": 900, "1h": 3600, "4h": 14400}[timeframe]
    previous = None
    for row in rows:
        if row.get("source") != "gateio_public_spot" or row.get("symbol") != "BTC_USDT":
            raise ValueError(f"INVALID_SOURCE_OR_SYMBOL:{timeframe}")
        if row.get("timeframe") != timeframe or row.get("closed") is not True:
            raise ValueError(f"INVALID_TIMEFRAME_OR_OPEN_CANDLE:{timeframe}")
        open_time = int(row.get("open_time", row.get("timestamp")))
        if open_time % step:
            raise ValueError(f"UNALIGNED_OPEN_TIME:{timeframe}:{open_time}")
        if int(row.get("close_time", open_time + step)) != open_time + step:
            raise ValueError(f"INVALID_CLOSE_TIME:{timeframe}:{open_time}")
        if previous is not None and open_time - previous != step:
            raise ValueError(f"GAP_OR_DUPLICATE:{timeframe}:{previous}:{open_time}")
        values = {key: float(row[key]) for key in ("open", "high", "low", "close")}
        if not all(math.isfinite(value) and value > 0 for value in values.values()):
            raise ValueError(f"INVALID_OHLC:{timeframe}:{open_time}")
        if values["high"] < max(values["open"], values["close"]) or values["low"] > min(
            values["open"], values["close"]
        ) or values["high"] < values["low"]:
            raise ValueError(f"INVALID_OHLC_GEOMETRY:{timeframe}:{open_time}")
        for key in ("volume", "quote_volume"):
            volume = float(row[key])
            if not math.isfinite(volume) or volume < 0:
                raise ValueError(f"INVALID_VOLUME:{timeframe}:{open_time}:{key}")
        previous = open_time


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def wilson_interval(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return None
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) / n) + z * z / (4 * n * n)) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def month_block_bootstrap_ci(rows: list[dict], *, iterations: int = 500, seed: int = 20261220):
    by_month: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        month = datetime.fromtimestamp(int(row["entry_timestamp"]), timezone.utc).strftime("%Y-%m")
        by_month[month].append(float(row["net_r"]))
    months = sorted(by_month)
    if len(months) < 3:
        return None
    rng = random.Random(seed)
    estimates = []
    for _ in range(iterations):
        sample = []
        for _ in months:
            sample.extend(by_month[rng.choice(months)])
        if sample:
            estimates.append(statistics.mean(sample))
    return [percentile(estimates, 0.025), percentile(estimates, 0.975)]


def summarize_group(rows: list[dict], *, minimum_positions: int = 100,
                    minimum_per_direction: int = 20) -> dict:
    resolved = [row for row in rows if row.get("status") == "RESOLVED"]
    net_r = [float(row["net_r"]) for row in resolved]
    wins = sum(value > 0 for value in net_r)
    losses = sum(value < 0 for value in net_r)
    flats = len(net_r) - wins - losses
    positive = sum(value for value in net_r if value > 0)
    negative = abs(sum(value for value in net_r if value < 0))
    cumulative = peak = max_dd = 0.0
    for value in net_r:
        cumulative += value
        peak = max(peak, cumulative)
        max_dd = max(max_dd, peak - cumulative)
    directions = Counter(row.get("direction", "UNKNOWN") for row in resolved)
    n = len(net_r)
    return {
        "independent_positions": n,
        "wins_net": wins, "losses_net": losses, "flat_net": flats,
        "win_rate_net": wins / n if n else None,
        "win_rate_95_ci_wilson": wilson_interval(wins, n),
        "mean_net_r": statistics.mean(net_r) if n else None,
        "median_net_r": statistics.median(net_r) if n else None,
        "gross_win_rate": sum(float(row.get("gross_r", 0.0)) > 0 for row in resolved) / n if n else None,
        "mean_gross_r": statistics.mean(float(row.get("gross_r", 0.0)) for row in resolved) if n else None,
        "mean_cost_drag_r": statistics.mean(
            float(row.get("gross_r", 0.0)) - float(row.get("net_r", 0.0)) for row in resolved
        ) if n else None,
        "gross_profit_factor": (
            sum(float(row.get("gross_r", 0.0)) for row in resolved
                if float(row.get("gross_r", 0.0)) > 0)
            / abs(sum(float(row.get("gross_r", 0.0)) for row in resolved
                      if float(row.get("gross_r", 0.0)) < 0))
            if any(float(row.get("gross_r", 0.0)) < 0 for row in resolved)
            else (None if not any(float(row.get("gross_r", 0.0)) > 0 for row in resolved) else "INF")
        ),
        "net_r_95_ci_month_block_bootstrap": month_block_bootstrap_ci(resolved),
        "profit_factor_net": positive / negative if negative > 0 else (None if positive == 0 else "INF"),
        "max_drawdown_r": max_dd if n else None,
        "direction_counts": dict(directions),
        "outcome_counts": dict(Counter(row.get("outcome", "UNKNOWN") for row in resolved)),
        "minimum_positions_required": minimum_positions,
        "minimum_per_direction_required": minimum_per_direction,
        "sample_gate_passed": n >= minimum_positions,
        "direction_coverage_passed": directions.get("LONG", 0) >= minimum_per_direction
                                    and directions.get("SHORT", 0) >= minimum_per_direction,
    }


def barrier_diagnostics(rows: list[dict]) -> dict:
    resolved = [row for row in rows if row.get("status") == "RESOLVED"]
    fills = Counter(row.get("exit_fill_type", "UNKNOWN") for row in resolved)
    collisions = sum(bool(row.get("same_candle_tp_sl_collision")) for row in resolved)
    count = len(resolved)
    return {
        "resolved_positions": count,
        "same_candle_tp_sl_collisions": collisions,
        "same_candle_collision_rate": collisions / count if count else None,
        "stop_gap_fills": fills.get("STOP_GAP", 0),
        "stop_touch_fills": fills.get("STOP_TOUCH", 0),
        "target_gap_fills": fills.get("TARGET_GAP", 0),
        "target_touch_fills": fills.get("TARGET_TOUCH", 0),
        "timeout_close_fills": fills.get("TIMEOUT_CLOSE", 0),
        "exit_fill_type_counts": dict(fills),
    }


def to_indicator_bars(rows: list[dict], engine):
    return [engine.OHLCVBar(
        timestamp=int(row["close_time"]), open=float(row["open"]),
        high=float(row["high"]), low=float(row["low"]), close=float(row["close"]),
        volume=float(row["volume"]), quote_volume=float(row["quote_volume"]), closed=True,
    ) for row in rows]


def to_range_bars(rows: list[dict], range_engine):
    return [range_engine.OHLCVBar(
        timestamp=int(row["open_time"]), open=float(row["open"]),
        high=float(row["high"]), low=float(row["low"]), close=float(row["close"]),
        volume=float(row["volume"]), quote_volume=float(row["quote_volume"]), closed=True,
    ) for row in rows]


def make_candidate(*, event_id: str, family: str, group: str, variant: str | None,
                   version: str, direction: str, candidate_time: int, entry: float,
                   stop: float, target: float, regime: str, reasons: list[str],
                   evaluation_manifest_sha: str, source_manifest_sha: str,
                   generation_method: str, entry_reference_type: str) -> dict:
    if direction not in ("LONG", "SHORT") or not all(
        math.isfinite(float(x)) and float(x) > 0 for x in (entry, stop, target)
    ):
        return {}
    return {
        "schema": "hes_historical_candidate_v1",
        "candidate_event_id": event_id,
        "strategy_family_id": family,
        "independence_group_id": group,
        "strategy_variant_id": variant,
        "strategy_family_version": version,
        "candidate_time": int(candidate_time),
        "direction": direction,
        "entry": float(entry),
        "entry_reference_type": entry_reference_type,
        "stop_loss": float(stop),
        "take_profit": float(target),
        "quantity": 1.0,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": regime,
        "reason_codes": list(reasons),
        "source": "gateio_public_spot",
        "candidate_source_data_manifest_sha256": source_manifest_sha,
        "evaluation_data_manifest_sha256": evaluation_manifest_sha,
        "candidate_generation_method": generation_method,
        "research_only": True,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def normalize_precomputed_indicator(
    row: dict, evaluation_manifest_sha: str, expected_family_version: str,
    allowed_variants: set[str],
) -> dict:
    if (row.get("source") != "gateio_public_spot" or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != "15m" or row.get("research_only") is not True):
        raise ValueError("PRECOMPUTED_INDICATOR_SOURCE_OR_SCOPE_INVALID")
    for key in ("candidate_generation_authorized", "decision_authority",
                "risk_gate_bypass", "execution_enabled", "orders_placed"):
        if row.get(key) is not False:
            raise ValueError(f"PRECOMPUTED_INDICATOR_AUTHORITY_FLAG_INVALID:{key}")
    variant = str(row["strategy_variant_id"])
    if variant not in allowed_variants:
        raise ValueError(f"PRECOMPUTED_INDICATOR_VARIANT_NOT_ALLOWED:{variant}")
    if str(row.get("strategy_family_version")) != expected_family_version:
        raise ValueError("PRECOMPUTED_INDICATOR_FAMILY_VERSION_MISMATCH")
    return make_candidate(
        event_id=str(row["event_id"]), family="indicator_strategy",
        group="indicator_strategy:" + variant, variant=variant,
        version=str(row["strategy_family_version"]), direction=str(row["direction"]),
        candidate_time=int(row["entry_open_time"]), entry=float(row["entry"]),
        stop=float(row["stop_loss"]), target=float(row["take_profit"]),
        regime=str(row["market_regime"]), reasons=list(row.get("reason_codes", [])),
        evaluation_manifest_sha=evaluation_manifest_sha,
        source_manifest_sha=str(row["data_manifest_sha256"]),
        generation_method="PRECOMPUTED_FROZEN_INDICATOR_LEDGER",
        entry_reference_type="NEXT_OPEN",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--evaluator-path", type=Path, default=None)
    parser.add_argument("--cost-model", type=Path, required=True)
    parser.add_argument("--indicator-release-dir", type=Path, required=True)
    parser.add_argument("--precomputed-indicator-candidates", type=Path, required=True)
    parser.add_argument("--precomputed-range-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-bars", type=int, default=96)
    parser.add_argument("--minimum-independent", type=int, default=100)
    parser.add_argument("--minimum-per-direction", type=int, default=20)
    parser.add_argument("--allow-partial-window", action="store_true")
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    evaluator_path = (args.evaluator_path or
                      (repo_root / "research/historical_candidate_eval_v1.py")).resolve()
    evaluator = load_module("hes_historical_candidate_eval_v1", evaluator_path)
    release_dir = args.indicator_release_dir.resolve()
    indicator_engine, range_v2, indicator_family = load_active_release(release_dir)

    manifest_path = args.dataset_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sha = sha256_file(manifest_path)
    frames = {}
    for item in manifest["files"]:
        path = args.dataset_dir / item["path"]
        if sha256_file(path) != item["sha256"]:
            raise ValueError(f"DATA_FILE_HASH_MISMATCH:{item['timeframe']}")
        rows = read_jsonl(path)
        if len(rows) != int(item["rows"]):
            raise ValueError(f"DATA_FILE_ROW_COUNT_MISMATCH:{item['timeframe']}")
        frames[item["timeframe"]] = rows
    r15, r1, r4 = frames["15m"], frames["1h"], frames["4h"]
    for timeframe, rows in (("15m", r15), ("1h", r1), ("4h", r4)):
        validate_rows(rows, timeframe)

    start = int(manifest["start_open_time"])
    end = int(manifest["end_exclusive_time"])
    expected_start = int(datetime(2021, 1, 1, tzinfo=timezone.utc).timestamp())
    expected_end = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    if not args.allow_partial_window and (start != expected_start or end != expected_end):
        raise ValueError("DATASET_WINDOW_NOT_2021_2025")
    early_end = int(datetime(2023, 4, 1, tzinfo=timezone.utc).timestamp())

    cost_model = json.loads(args.cost_model.read_text(encoding="utf-8"))
    fee_bps = float(cost_model["fee"]["stress_fee_bps_per_side"])
    base_fee_bps = float(cost_model["fee"].get("base_fee_bps_per_side",
                                               cost_model["fee"]["official_product_fee_bps_per_side"]))
    slip_bps = float(cost_model["slippage"]["stress_bps_per_side"])
    conversion_bps = float(cost_model["currency_conversion"]["bps_per_side"])
    costs = {
        "instrument_type": cost_model["instrument_type"],
        "fee_bps_per_side": fee_bps,
        "slippage_bps_per_side": slip_bps,
        "conversion_bps_per_side": conversion_bps,
        "funding_coverage_complete": True,
        "funding_events": [],
        "execution_venue": cost_model["execution_venue"],
        "market": cost_model["market"],
        "fee_rate_status": cost_model["fee"]["status"],
        "slippage_status": cost_model["slippage"]["status"],
        "funding_model": cost_model["funding"]["model"],
        "cost_model_status": "UNVERIFIED_STRESS",
        "net_performance_eligible": False,
    }
    base_costs = {
        **costs,
        "fee_bps_per_side": base_fee_bps,
        "fee_rate_status": "PUBLISHED_10BPS_ACCOUNT_TIER_UNVERIFIED",
    }
    fee_only_costs = {
        **base_costs,
        "slippage_bps_per_side": float(
            cost_model["slippage"].get("zero_slippage_lower_bound_bps_per_side", 0.0)
        ),
        "slippage_status": cost_model["slippage"].get(
            "zero_slippage_lower_bound_status", "THEORETICAL_FEE_ONLY_LOWER_BOUND"
        ),
    }
    high_slippage_bps = float(cost_model["slippage"].get("high_sensitivity_bps_per_side", 10.0))
    high_slippage_costs = {
        **base_costs,
        "slippage_bps_per_side": high_slippage_bps,
        "slippage_status": cost_model["slippage"].get(
            "high_sensitivity_status", "UNVERIFIED_HIGH_SLIPPAGE_SENSITIVITY"
        ),
    }
    stress_fraction = 2.0 * (fee_bps + slip_bps + conversion_bps) / 10000.0

    close1 = [int(row["close_time"]) for row in r1]
    close4 = [int(row["close_time"]) for row in r4]
    close15 = [int(row["close_time"]) for row in r15]
    open_index = {int(row["open_time"]): i for i, row in enumerate(r15)}
    indicator_bars = {tf: to_indicator_bars(rows, indicator_engine)
                      for tf, rows in (("15m", r15), ("1h", r1), ("4h", r4))}
    range_bars = {tf: to_range_bars(rows, range_v2)
                  for tf, rows in (("15m", r15), ("1h", r1), ("4h", r4))}
    range_cost = range_v2.CostModel("TABDEAL_PRO_STRESS_32BPS", stress_fraction, False)
    indicator_cache = {}
    decision_counts: dict[str, Counter] = defaultdict(Counter)
    candidates: list[dict] = []

    def indicator_snapshot(tf: str, index: int):
        cached = indicator_cache.get(tf)
        if cached is not None and cached[0] == index:
            return cached[1]
        bars = indicator_bars[tf][max(0, index - 239):index + 1]
        snapshot = indicator_engine.build_snapshot(
            bars, venue="gateio", market="spot", symbol="BTC_USDT",
            timeframe=tf, volume_semantics_qualified=True,
        )
        indicator_cache[tf] = (index, snapshot)
        return snapshot

    def range_candidate_at(i: int):
        signal_time = int(r15[i]["close_time"])
        j1 = bisect.bisect_right(close1, signal_time) - 1
        j4 = bisect.bisect_right(close4, signal_time) - 1
        if j1 < 219 or j4 < 219:
            return None
        w15 = range_bars["15m"][max(0, i - 239):i + 1]
        w1 = range_bars["1h"][max(0, j1 - 239):j1 + 1]
        w4 = range_bars["4h"][max(0, j4 - 239):j4 + 1]
        if min(len(w15), len(w1), len(w4)) < 220:
            return None
        return range_v2.evaluate_range_strategy(
            source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
            observed_at=datetime.fromtimestamp(signal_time, timezone.utc),
            bars_15m=w15, bars_1h=w1, bars_4h=w4, cost_model=range_cost,
        )

    # Rebuild early history (2021-01 through 2023-03) from candles using frozen current-release predicates.
    early_limit = bisect.bisect_left(close15, early_end)
    for i in range(220, min(early_limit, len(r15) - 1)):
        signal = r15[i]
        signal_time = int(signal["close_time"])
        next_open = float(r15[i + 1]["open"])
        j1 = bisect.bisect_right(close1, signal_time) - 1
        j4 = bisect.bisect_right(close4, signal_time) - 1
        if j1 < 219 or j4 < 219:
            for variant in indicator_family.VARIANTS:
                decision_counts["indicator_strategy:" + variant]["INSUFFICIENT_WARMUP"] += 1
            decision_counts["range_mean_reversion_v2"]["INSUFFICIENT_WARMUP"] += 1
            continue

        s15 = indicator_snapshot("15m", i)
        s1 = indicator_snapshot("1h", j1)
        s4 = indicator_snapshot("4h", j4)
        indicator_candidates = indicator_family.evaluate_indicator_family(
            s15, s1, s4, close=float(signal["close"])
        )
        seen_variants = set()
        for candidate in indicator_candidates:
            variant = candidate.variant_id
            seen_variants.add(variant)
            geometry = indicator_family.geometry(candidate, next_open)
            decision_counts["indicator_strategy:" + variant]["CANDIDATE"] += 1
            if not geometry:
                decision_counts["indicator_strategy:" + variant]["INVALID_NEXT_OPEN_GEOMETRY"] += 1
                continue
            item = make_candidate(
                event_id=f"hist-indicator-{variant}-BTC_USDT-15m-{signal_time}",
                family="indicator_strategy", group="indicator_strategy:" + variant,
                variant=variant, version=candidate.family_version,
                direction=candidate.direction, candidate_time=signal_time,
                entry=float(geometry["entry"]), stop=float(geometry["stop_loss"]),
                target=float(geometry["take_profit"]), regime=candidate.regime,
                reasons=list(candidate.reason_codes),
                evaluation_manifest_sha=manifest_sha, source_manifest_sha=manifest_sha,
                generation_method="REPLAYED_EARLY_2021_2023Q1_SEGMENT",
                entry_reference_type="NEXT_OPEN",
            )
            if item:
                candidates.append(item)
        for variant in indicator_family.VARIANTS:
            if variant not in seen_variants:
                decision_counts["indicator_strategy:" + variant]["NO_CANDIDATE"] += 1

        range_candidate = range_candidate_at(i)
        if range_candidate is None:
            decision_counts["range_mean_reversion_v2"]["INSUFFICIENT_WARMUP"] += 1
        else:
            reason_key = "|".join(range_candidate.reason_codes) or range_candidate.state
            decision_counts["range_mean_reversion_v2"][reason_key] += 1
            if range_candidate.state == "RESEARCH_CANDIDATE":
                item = make_candidate(
                    event_id=f"hist-range-v2-BTC_USDT-15m-{signal_time}",
                    family="range_mean_reversion_v2", group="range_mean_reversion_v2",
                    variant="range_v2_boundary_sweep_reclaim",
                    version=range_candidate.family_version + ":" + range_candidate.policy_version,
                    direction=range_candidate.direction, candidate_time=signal_time,
                    entry=next_open,
                    stop=float(range_candidate.stop_loss), target=float(range_candidate.take_profit),
                    regime="RANGE", reasons=list(range_candidate.reason_codes),
                    evaluation_manifest_sha=manifest_sha, source_manifest_sha=manifest_sha,
                    generation_method="REPLAYED_EARLY_2021_2023Q1_SEGMENT",
                    entry_reference_type="NEXT_OPEN",
                )
                if item:
                    candidates.append(item)

    # Reuse the already frozen Indicator V1 candidate ledger for 2023-04 through 2025-12.
    precomputed_indicator_rows = read_jsonl(args.precomputed_indicator_candidates)
    precomputed_manifest_shas = {str(row["data_manifest_sha256"]) for row in precomputed_indicator_rows}
    if len(precomputed_manifest_shas) != 1:
        raise ValueError("PRECOMPUTED_INDICATOR_MANIFEST_MISMATCH")
    precomputed_source_manifest_sha = next(iter(precomputed_manifest_shas))
    precomputed_indicator_count = 0
    for row in precomputed_indicator_rows:
        candidate_time = int(row["entry_open_time"])
        if not (early_end <= candidate_time < end):
            continue
        if candidate_time not in open_index:
            raise ValueError(f"PRECOMPUTED_INDICATOR_ENTRY_CANDLE_MISSING:{row['event_id']}")
        candidates.append(normalize_precomputed_indicator(
            row, manifest_sha, indicator_family.FAMILY_VERSION,
            set(indicator_family.VARIANTS),
        ))
        precomputed_indicator_count += 1
        decision_counts["indicator_strategy:" + str(row["strategy_variant_id"])]["PRECOMPUTED_LEDGER"] += 1

    # Revalidate the previously recorded Range V2 seeds at the stricter 32 bps cost model.
    range_report = json.loads(args.precomputed_range_report.read_text(encoding="utf-8"))
    if range_report.get("data_manifest_sha256") != precomputed_source_manifest_sha:
        raise ValueError("PRECOMPUTED_RANGE_INDICATOR_SOURCE_MANIFEST_MISMATCH")
    precomputed_range_count = 0
    for seed in range_report.get("candidates", []):
        signal_time = int(datetime.fromisoformat(seed["observed_at"]).timestamp())
        if not (early_end <= signal_time < end):
            continue
        signal_open_time = signal_time - 900
        i = open_index.get(signal_open_time)
        if i is None:
            raise ValueError(f"PRECOMPUTED_RANGE_SIGNAL_CANDLE_MISSING:{seed['event_id']}")
        candidate = range_candidate_at(i)
        if candidate is None or candidate.state != "RESEARCH_CANDIDATE":
            decision_counts["range_mean_reversion_v2"]["PRECOMPUTED_REVALIDATION_REJECT"] += 1
            continue
        next_index = open_index.get(signal_time)
        if next_index is None or next_index + 1 > len(r15):
            raise ValueError(f"PRECOMPUTED_RANGE_NEXT_OPEN_MISSING:{seed['event_id']}")
        actual_next_open = float(r15[next_index]["open"])
        if not math.isclose(actual_next_open, float(seed["entry_next_15m_open"]),
                            rel_tol=1e-9, abs_tol=1e-7):
            raise ValueError(f"PRECOMPUTED_RANGE_ENTRY_PRICE_MISMATCH:{seed['event_id']}")
        item = make_candidate(
            event_id=str(seed["event_id"]), family="range_mean_reversion_v2",
            group="range_mean_reversion_v2", variant="range_v2_boundary_sweep_reclaim",
            version=candidate.family_version + ":" + candidate.policy_version,
            direction=candidate.direction, candidate_time=signal_time,
            entry=actual_next_open, stop=float(candidate.stop_loss),
            target=float(candidate.take_profit), regime="RANGE",
            reasons=list(candidate.reason_codes),
            evaluation_manifest_sha=manifest_sha, source_manifest_sha=precomputed_source_manifest_sha,
            generation_method="PRECOMPUTED_RANGE_V2_SEED_REVALIDATED_AT_32BPS",
            entry_reference_type="NEXT_OPEN",
        )
        if item:
            candidates.append(item)
            precomputed_range_count += 1

    event_ids = [item["candidate_event_id"] for item in candidates]
    if len(event_ids) != len(set(event_ids)):
        raise ValueError("DUPLICATE_HISTORICAL_CANDIDATE_EVENT_ID")
    candles_by_candidate = {}
    for item in candidates:
        index = open_index.get(int(item["candidate_time"]))
        if index is None:
            raise ValueError(f"CANDIDATE_ENTRY_CANDLE_MISSING:{item['candidate_event_id']}")
        if item.get("entry_reference_type") == "NEXT_OPEN":
            actual_open = float(r15[index]["open"])
            reference_open = float(item["entry"])
            if not math.isclose(actual_open, reference_open, rel_tol=1e-9, abs_tol=1e-7):
                raise ValueError(f"PRECOMPUTED_ENTRY_PRICE_MISMATCH:{item['candidate_event_id']}")
        candles_by_candidate[item["candidate_event_id"]] = (
            r15[index:index + args.max_bars] if index is not None else []
        )

    cohort = evaluator.evaluate_independent_cohort(
        candidates, candles_by_candidate, costs=costs,
        timeframe_seconds=900, max_bars=args.max_bars,
    )
    cohort_base = evaluator.evaluate_independent_cohort(
        candidates, candles_by_candidate, costs=base_costs,
        timeframe_seconds=900, max_bars=args.max_bars,
    )
    cohort_fee_only = evaluator.evaluate_independent_cohort(
        candidates, candles_by_candidate, costs=fee_only_costs,
        timeframe_seconds=900, max_bars=args.max_bars,
    )
    cohort_high_slippage = evaluator.evaluate_independent_cohort(
        candidates, candles_by_candidate, costs=high_slippage_costs,
        timeframe_seconds=900, max_bars=args.max_bars,
    )
    candidate_by_id = {item["candidate_event_id"]: item for item in candidates}
    outcomes = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                for row in cohort["evaluated"]]
    outcomes_base = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                     for row in cohort_base["evaluated"]]
    outcomes_fee_only = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                         for row in cohort_fee_only["evaluated"]]
    outcomes_high_slippage = [
        {**candidate_by_id.get(row.get("event_id"), {}), **row}
        for row in cohort_high_slippage["evaluated"]
    ]
    excluded = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                for row in cohort["excluded"]]
    excluded_base = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                     for row in cohort_base["excluded"]]
    excluded_fee_only = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                         for row in cohort_fee_only["excluded"]]
    excluded_high = [{**candidate_by_id.get(row.get("event_id"), {}), **row}
                     for row in cohort_high_slippage["excluded"]]
    exclusion_signature = lambda rows: [
        (x.get("event_id"), x.get("reason")) for x in rows
    ]
    if (exclusion_signature(excluded) != exclusion_signature(excluded_base)
            or exclusion_signature(excluded) != exclusion_signature(excluded_fee_only)
            or exclusion_signature(excluded) != exclusion_signature(excluded_high)):
        raise RuntimeError("COST_SCENARIOS_CHANGED_INDEPENDENT_COHORT")
    outcome_signature = lambda rows: [
        (x.get("event_id"), x.get("status"), x.get("outcome"), x.get("exit_timestamp"),
         x.get("exit_fill_type"), x.get("same_candle_tp_sl_collision"))
        for x in rows
    ]
    if (outcome_signature(outcomes) != outcome_signature(outcomes_base)
            or outcome_signature(outcomes) != outcome_signature(outcomes_fee_only)
            or outcome_signature(outcomes) != outcome_signature(outcomes_high_slippage)):
        raise RuntimeError("COST_SCENARIOS_CHANGED_MARKET_OUTCOMES")

    group_candidates = Counter(item["independence_group_id"] for item in candidates)
    group_status, group_outcomes = defaultdict(Counter), defaultdict(Counter)
    outcome_groups = defaultdict(list)
    for row in outcomes:
        group = row.get("independence_group_id") or row.get("strategy_family_id") or "UNKNOWN"
        group_status[group][row.get("status", "UNKNOWN")] += 1
        if row.get("outcome"):
            group_outcomes[group][row["outcome"]] += 1
        if row.get("status") == "RESOLVED":
            outcome_groups[group].append(row)
    excluded_counts = Counter(
        (row.get("independence_group_id") or row.get("strategy_family_id") or "UNKNOWN",
         row.get("reason", "UNKNOWN")) for row in excluded
    )

    def build_metrics(source_rows: list[dict], include_slices: bool):
        grouped = defaultdict(list)
        for row in source_rows:
            group = row.get("independence_group_id") or row.get("strategy_family_id") or "UNKNOWN"
            if row.get("status") == "RESOLVED":
                grouped[group].append(row)
        output = {}
        for group in sorted(set(group_candidates) | set(grouped)):
            rows = grouped.get(group, [])
            summary = summarize_group(
                rows, minimum_positions=args.minimum_independent,
                minimum_per_direction=args.minimum_per_direction,
            )
            family_rows = [item for item in candidates if item["independence_group_id"] == group]
            summary["strategy_family_id"] = family_rows[0]["strategy_family_id"] if family_rows else None
            summary["strategy_variant_id"] = family_rows[0]["strategy_variant_id"] if family_rows else None
            summary["candidate_count"] = group_candidates[group]
            summary["barrier_diagnostics"] = barrier_diagnostics(rows)
            summary["costs_verified"] = cost_model.get("net_performance_eligible") is True
            summary["performance_accepted"] = bool(
                summary["sample_gate_passed"] and summary["direction_coverage_passed"]
                and summary["costs_verified"] and summary["mean_net_r"] is not None
                and summary["mean_net_r"] > 0
                and summary["net_r_95_ci_month_block_bootstrap"] is not None
                and summary["net_r_95_ci_month_block_bootstrap"][0] > 0
            )
            if include_slices:
                years = defaultdict(list)
                for row in rows:
                    year = datetime.fromtimestamp(int(row["entry_timestamp"]), timezone.utc).year
                    years[str(year)].append(row)
                summary["yearly"] = {
                    year: summarize_group(part, minimum_positions=args.minimum_independent,
                                          minimum_per_direction=args.minimum_per_direction)
                    for year, part in sorted(years.items())
                }
                early = [row for row in rows if int(row["entry_timestamp"]) < early_end]
                later = [row for row in rows if int(row["entry_timestamp"]) >= early_end]
                summary["early_2021_to_2023q1"] = summarize_group(
                    early, minimum_positions=args.minimum_independent,
                    minimum_per_direction=args.minimum_per_direction)
                summary["later_2023q2_to_2025"] = summarize_group(
                    later, minimum_positions=args.minimum_independent,
                    minimum_per_direction=args.minimum_per_direction)
                summary["status_counts"] = dict(group_status[group])
                summary["outcome_counts_all"] = dict(group_outcomes[group])
                summary["overlap_excluded"] = sum(
                    count for (g, reason), count in excluded_counts.items()
                    if g == group and reason == "OVERLAPPING_POSITION_WITHIN_FAMILY"
                )
            output[group] = summary
        return output

    metrics_stress = build_metrics(outcomes, True)
    metrics_base = build_metrics(outcomes_base, False)
    metrics_fee_only = build_metrics(outcomes_fee_only, False)
    metrics_high_slippage = build_metrics(outcomes_high_slippage, False)

    def ranking(metrics):
        rows = [
            {"independence_group_id": group, "mean_net_r": data["mean_net_r"],
             "independent_positions": data["independent_positions"]}
            for group, data in metrics.items()
            if data["sample_gate_passed"] and data["direction_coverage_passed"]
            and data["mean_net_r"] is not None
        ]
        rows.sort(key=lambda item: item["mean_net_r"], reverse=True)
        return rows

    provisional_stress = ranking(metrics_stress)
    provisional_base = ranking(metrics_base)
    provisional_fee_only = ranking(metrics_fee_only)
    provisional_high_slippage = ranking(metrics_high_slippage)
    accepted = [group for group, data in metrics_stress.items() if data["performance_accepted"]]
    family_candidate_counts = Counter(item["strategy_family_id"] for item in candidates)
    family_resolved_counts = Counter(row.get("strategy_family_id", "UNKNOWN")
                                     for row in outcomes if row.get("status") == "RESOLVED")

    source_paths = {
        "range_strategy_engine_v2": release_dir / "forward/range_strategy_engine_v2.py",
        "indicator_strategy_family_v1": release_dir / "forward/indicator_strategy_family_v1.py",
        "universal_indicator_engine_v1": release_dir / "forward/universal_indicator_engine_v1.py",
        "historical_candidate_eval_v1": evaluator_path,
        "cost_model": args.cost_model,
        "precomputed_indicator_candidates": args.precomputed_indicator_candidates,
        "precomputed_range_report": args.precomputed_range_report,
        "historical_candidate_evaluation_runner_v1": Path(__file__).resolve(),
    }
    source_hashes = {name: sha256_file(path) for name, path in source_paths.items()}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    candidates_sha = write_jsonl(args.output_dir / "candidates.jsonl", candidates)
    outcomes_sha = write_jsonl(args.output_dir / "outcomes_stress_32bps.jsonl", outcomes)
    outcomes_base_sha = write_jsonl(
        args.output_dir / "outcomes_published_fee_plus_slippage_30bps.jsonl", outcomes_base)
    outcomes_fee_only_sha = write_jsonl(
        args.output_dir / "outcomes_fee_only_lower_bound_20bps.jsonl", outcomes_fee_only)
    outcomes_high_slippage_sha = write_jsonl(
        args.output_dir / "outcomes_high_slippage_40bps.jsonl", outcomes_high_slippage)
    excluded_sha = write_jsonl(args.output_dir / "excluded.jsonl", excluded)

    report = {
        "schema": "hes_historical_candidate_evaluation_report_v1",
        "status": "RESEARCH_ONLY_NO_EXECUTION",
        "data_source": manifest.get("source"),
        "symbol": "BTC_USDT", "timeframe": "15m",
        "data_window": manifest.get("data_window"),
        "data_manifest_sha256": manifest_sha,
        "data_quality": manifest.get("quality"),
        "source_code_sha256": source_hashes,
        "precomputed_source_data_manifest_sha256": precomputed_source_manifest_sha,
        "precomputed_indicator_candidate_count_used": precomputed_indicator_count,
        "precomputed_range_v2_candidate_count_revalidated": precomputed_range_count,
        "candidate_count": len(candidates),
        "independent_resolved_count": sum(1 for row in outcomes if row.get("status") == "RESOLVED"),
        "overlap_excluded_count": sum(1 for row in excluded
                                      if row.get("reason") == "OVERLAPPING_POSITION_WITHIN_FAMILY"),
        "candidate_count_by_family": dict(family_candidate_counts),
        "resolved_count_by_family": dict(family_resolved_counts),
        "candidate_count_by_independence_group": dict(group_candidates),
        "decision_counts_by_family_or_variant": {k: dict(v) for k, v in decision_counts.items()},
        "status_counts_by_independence_group": {k: dict(v) for k, v in group_status.items()},
        "outcome_counts_by_independence_group": {k: dict(v) for k, v in group_outcomes.items()},
        "barrier_diagnostics": barrier_diagnostics(outcomes),
        "barrier_diagnostics_by_independence_group": {
            group: barrier_diagnostics([row for row in outcomes
                                        if row.get("independence_group_id") == group])
            for group in sorted(group_candidates)
        },
        "metrics_by_independence_group_stress_32bps": metrics_stress,
        "metrics_by_independence_group_published_fee_plus_slippage_30bps": metrics_base,
        "metrics_by_independence_group_fee_only_lower_bound_20bps": metrics_fee_only,
        "metrics_by_independence_group_high_slippage_40bps": metrics_high_slippage,
        "provisional_ranking_under_unverified_stress_costs_32bps": provisional_stress,
        "provisional_ranking_under_published_fee_plus_slippage_30bps": provisional_base,
        "provisional_ranking_under_fee_only_lower_bound_20bps": provisional_fee_only,
        "provisional_ranking_under_high_slippage_40bps": provisional_high_slippage,
        "accepted_families": accepted,
        "final_winner": accepted[0] if accepted else None,
        "minimum_independent_positions": args.minimum_independent,
        "minimum_positions_per_direction": args.minimum_per_direction,
        "cost_model": cost_model,
        "costs_applied_stress_32bps": costs,
        "costs_applied_published_fee_plus_slippage_30bps": base_costs,
        "costs_applied_fee_only_lower_bound_20bps": fee_only_costs,
        "costs_applied_high_slippage_40bps": high_slippage_costs,
        "methodology": {
            "approved_families_ranked": [
                "range_mean_reversion_v2",
                "indicator_strategy:trend_confirmation",
                "indicator_strategy:momentum_breakout",
                "indicator_strategy:range_mean_reversion",
            ],
            "candidate_generation": "Replay frozen current-release predicates on the 2021-01 to 2023-03 segment; reuse hash-pinned frozen Indicator V1 and Range V2 candidate ledgers for 2023-04 to 2025-12. Range V2 seeds are revalidated at 32 bps before scoring.",
            "candidate_signal": "closed 15m candle only",
            "entry": "open of the next contiguous 15m candle",
            "same_candle_tp_sl": "STOP_FIRST",
            "stop_gap": "adverse next candle open fill",
            "target_gap": "target price fill; no favorable gap improvement",
            "maximum_holding_horizon_bars": args.max_bars,
            "timeout": "close of final horizon candle",
            "position_independence": "one non-overlapping open position per family/variant independence group; different families are separate cohorts",
            "funding": "Tabdeal Professional Leverage no-hourly-renewal product model; no Gate.io funding rates imported",
            "fee_and_slippage": "Fee-only theoretical lower bound: published 10 bps fee per side and zero slippage = 20 bps round trip; published fee + 5 bps slippage per side = 30 bps; stress fee 11 bps + 5 bps slippage per side = 32 bps; high-slippage sensitivity uses published 10 bps fee + 10 bps slippage per side = 40 bps. The zero-slippage case is a lower bound, not an executable assumption.",
            "pnl_semantics": "Tabdeal states that Professional Leverage PnL shown in its product UI is gross and excludes trading fees; this evaluator separately deducts round-trip fees, slippage, and conversion costs to calculate net PnL.",
            "assumed_leverage": cost_model.get("leverage_assumption", 1.0),
            "liquidation_model": "NOT_SIMULATED_1X_BASELINE; official product is cross-margin with 0.5% maintenance margin; higher leverage requires a separate liquidation replay.",
            "statistical_validation": "Wilson 95% win-rate interval and 500-iteration month-block bootstrap 95% CI for mean net R",
            "holdout_note": "2021-01 to 2023-03 is generated independently from candles; 2023-04 to 2025-12 reuses previously inspected, hash-pinned candidate ledgers and is exploratory rather than untouched OOS.",
        },
        "not_testable_families": {
            "trend_breakout_v2": "STRATEGY_LOCK_HISTORICAL_INPUTS_DISABLED; lock is respected and not bypassed",
            "hes_r3": "PERPETUAL_FUTURES_FAMILY_REQUIRES_SEPARATE_MARK_PRICE_AND_FUNDING_DATASET",
            "combined_indicator": "HISTORICAL_NEWS_AND_COMBINED_RULE_EVIDENCE_MISSING",
            "trend_pullback": "NO_FROZEN_INDEPENDENT_PREDICATE",
            "indicator_strategy_family_aggregate": "NO_FROZEN_CROSS_VARIANT_ARBITRATION_POLICY; variants are evaluated independently",
            "legacy_range_sweep_reclaim": "NOT_IN_CURRENT_APPROVED_FAMILY_MANIFEST",
            "legacy_range_band_reentry": "NOT_IN_CURRENT_APPROVED_FAMILY_MANIFEST",
        },
        "limitations": [
            "Gate.io Spot candles are the historical reference price path; Tabdeal FAPI historical OHLC/mark-price series was not available in the verified dataset.",
            "Tabdeal historical order-book depth/fill slippage is unavailable; 5 bps per side is the primary stress assumption and 10 bps per side is a high-slippage sensitivity, neither is measured historical slippage.",
            "Six existing Tabdeal fills show 10 bps per side, but the account-specific fee tier is not independently verified; 11 bps per side is used as a stress fee.",
            "Funding is modeled as zero because Tabdeal states that Professional Leverage has no hourly renewal fee; Gate.io funding rates are not imported.",
            "This comparison assumes 1x leverage and does not simulate cross-margin liquidation; Tabdeal documents a 0.5% maintenance-margin requirement.",
            "Historical replay is not proof of live performance and does not change Mother, Risk Gate, strategy authority, or execution state.",
        ],
        "safety": {
            "research_only": True, "production_files_modified": False,
            "active_observer_touched": False, "mother_authority_changed": False,
            "risk_gate_bypassed": False, "execution_enabled": False, "orders_placed": False,
        },
        "output_hashes": {
            "candidates_sha256": candidates_sha,
            "outcomes_stress_32bps_sha256": outcomes_sha,
            "outcomes_base_30bps_sha256": outcomes_base_sha,
            "outcomes_fee_only_20bps_sha256": outcomes_fee_only_sha,
            "outcomes_high_slippage_40bps_sha256": outcomes_high_slippage_sha,
            "excluded_sha256": excluded_sha,
        },
    }
    report_path = args.output_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
                            encoding="utf-8")
    print(json.dumps({
        "status": report["status"], "candidate_count": len(candidates),
        "independent_resolved_count": report["independent_resolved_count"],
        "overlap_excluded_count": report["overlap_excluded_count"],
        "metrics_by_independence_group_stress_32bps": {
            key: {k: value for k, value in data.items()
                  if k in ("candidate_count", "independent_positions", "mean_net_r",
                           "win_rate_net", "direction_counts", "sample_gate_passed",
                           "direction_coverage_passed", "performance_accepted")}
            for key, data in metrics_stress.items()
        },
        "provisional_ranking_stress": provisional_stress,
        "provisional_ranking_fee_only": provisional_fee_only,
        "provisional_ranking_high_slippage": provisional_high_slippage,
        "final_winner": report["final_winner"],
        "report": str(report_path), "safety": report["safety"],
    }, indent=2))


if __name__ == "__main__":
    main()
