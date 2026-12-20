#!/usr/bin/env python3
"""Replay frozen HES strategy families on verified historical Gate.io Spot candles.

Research only: no Mother authority, no live candidate generation, no order placement,
no production journal writes. Each family/variant has its own non-overlapping cohort.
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


def load_release_package(release_dir: Path, alias: str):
    """Load current-release forward modules without colliding with the frozen Trend/Range package."""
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
    n = len(resolved)
    return {
        "independent_positions": n,
        "wins_net": wins, "losses_net": losses, "flat_net": flats,
        "win_rate_net": wins / n if n else None,
        "win_rate_95_ci_wilson": wilson_interval(wins, n),
        "mean_net_r": statistics.mean(net_r) if n else None,
        "median_net_r": statistics.median(net_r) if n else None,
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
                   version: str, direction: str, signal_time: int, entry: float,
                   stop: float, target: float, regime: str, reasons: list[str],
                   manifest_sha: str) -> dict:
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
        "candidate_time": int(signal_time),
        "direction": direction,
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target),
        "quantity": 1.0,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": regime,
        "reason_codes": list(reasons),
        "source": "gateio_public_spot",
        "data_manifest_sha256": manifest_sha,
        "research_only": True,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True,
                        help="Read-only checkout containing scripts/strategy_family_replay_v1.py.")
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--evaluator-path", type=Path, default=None,
                        help="Optional exact evaluator module path; defaults to repo-root research module.")
    parser.add_argument("--cost-model", type=Path, required=True)
    parser.add_argument("--indicator-release-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-bars", type=int, default=96)
    parser.add_argument("--minimum-independent", type=int, default=100)
    parser.add_argument("--minimum-per-direction", type=int, default=20)
    parser.add_argument("--allow-partial-window", action="store_true")
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    strategy_release_path = args.indicator_release_dir.resolve()
    if not strategy_release_path.is_dir():
        raise FileNotFoundError(f"STRATEGY_RELEASE_MISSING:{strategy_release_path}")
    sys.path.insert(0, str(strategy_release_path))
    sys.path.insert(0, str(repo_root))
    forward_package = load_package("forward", strategy_release_path / "forward")
    forward_package.__path__.append(str(repo_root / "forward"))
    core_package = load_package("core", strategy_release_path / "core")
    core_package.__path__.append(str(repo_root / "core"))
    load_package("scripts", repo_root / "scripts")
    family_replay = load_module(
        "scripts.strategy_family_replay_v1",
        repo_root / "scripts/strategy_family_replay_v1.py",
    )
    # The replay helper's default pin is historical; bind its imported family
    # interfaces to the explicit active release supplied for this research run.
    family_replay.RELEASE = strategy_release_path

    evaluator_path = (args.evaluator_path or (repo_root / "research/historical_candidate_eval_v1.py")).resolve()
    evaluator = load_module("hes_historical_candidate_eval_v1", evaluator_path)
    indicator_engine, range_v2, indicator_family = load_release_package(
        args.indicator_release_dir.resolve(), "hes_active_forward"
    )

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
        family_replay.validate_rows(rows, timeframe)
    start = int(manifest["start_open_time"])
    end = int(manifest["end_exclusive_time"])
    if not args.allow_partial_window:
        expected_start = int(datetime(2021, 1, 1, tzinfo=timezone.utc).timestamp())
        expected_end = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
        if start != expected_start or end != expected_end:
            raise ValueError("DATASET_WINDOW_NOT_2021_2025")

    cost_model = json.loads(args.cost_model.read_text(encoding="utf-8"))
    fee_bps = float(cost_model["fee"]["stress_fee_bps_per_side"])
    base_fee_bps = float(cost_model["fee"].get("base_fee_bps_per_side",
                                               cost_model["fee"]["official_product_fee_bps_per_side"]))
    slip_bps = float(cost_model["slippage"]["stress_bps_per_side"])
    conversion_bps = float(cost_model["currency_conversion"]["bps_per_side"])
    cost_status = "UNVERIFIED_STRESS"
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
        "cost_model_status": cost_status,
        "net_performance_eligible": False,
    }
    base_costs = {
        **costs,
        "fee_bps_per_side": base_fee_bps,
        "fee_rate_status": "PUBLISHED_10BPS_ACCOUNT_TIER_UNVERIFIED",
    }
    round_trip_cost_fraction = 2.0 * (fee_bps + slip_bps + conversion_bps) / 10000.0
    round_trip_base_cost_fraction = 2.0 * (base_fee_bps + slip_bps + conversion_bps) / 10000.0

    c15, c1, c4 = (family_replay.precompute(rows) for rows in (r15, r1, r4))
    structure_rows = family_replay.causal_structure_series(r15)
    close1 = [int(row["close_time"]) for row in r1]
    close4 = [int(row["close_time"]) for row in r4]
    open_index = {int(row["open_time"]): i for i, row in enumerate(r15)}
    candidates: list[dict] = []
    decision_counts: dict[str, Counter] = defaultdict(Counter)
    indicator_cache = {}
    indicator_bars = {tf: to_indicator_bars(rows, indicator_engine)
                      for tf, rows in (("15m", r15), ("1h", r1), ("4h", r4))}
    range_bars = {tf: to_range_bars(rows, range_v2)
                  for tf, rows in (("15m", r15), ("1h", r1), ("4h", r4))}
    range_cost = range_v2.CostModel("TABDEAL_PRO_STRESS_32BPS", round_trip_cost_fraction, False)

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

    for i in range(220, len(r15) - 1):
        signal = r15[i]
        signal_time = int(signal["close_time"])
        next_open = float(r15[i + 1]["open"])
        j1 = bisect.bisect_right(close1, signal_time) - 1
        j4 = bisect.bisect_right(close4, signal_time) - 1
        if j1 < 219 or j4 < 219:
            continue

        # Frozen Trend V2 proposal plus causal market-structure confirmation.
        features = family_replay.snapshot_at("15m", r15, c15, i)
        features["snapshot_1h"] = family_replay.snapshot_at("1h", r1, c1, j1)
        features["snapshot_4h"] = family_replay.snapshot_at("4h", r4, c4, j4)
        proposal = family_replay.evaluate_breakout(features)
        decision_counts["trend_breakout"][str(proposal.decision)] += 1
        structure = structure_rows[i]
        if (proposal.decision in ("LONG", "SHORT")
                and structure.get("direction") == proposal.direction
                and structure.get("event_ok")):
            item = make_candidate(
                event_id=f"hist-trend-breakout-BTC_USDT-15m-{signal_time}",
                family="trend_breakout", group="trend_breakout", variant=None,
                version=str(getattr(proposal, "policy_version", "strategy_policy_v2")),
                direction=proposal.direction, signal_time=signal_time,
                entry=float(proposal.entry), stop=float(proposal.stop_loss),
                target=float(proposal.take_profit), regime=str(structure.get("regime", "UNKNOWN")),
                reasons=list(getattr(proposal, "reason_codes", ())), manifest_sha=manifest_sha,
            )
            if item:
                candidates.append(item)
        elif proposal.decision in ("LONG", "SHORT"):
            decision_counts["trend_breakout"]["STRUCTURE_CONFIRMATION_REJECT"] += 1

        # Existing research Range Sweep/Reclaim and Band Re-entry predicates.
        pair = family_replay.range_features(
            r15, r1, r4, c15, c1, c4, i, j1, j4, round_trip_cost_fraction
        )
        if pair:
            for family_id, candidate in (
                ("range_sweep_reclaim", family_replay.evaluate_range_candidate(pair[0])),
                ("range_band_reentry", family_replay.evaluate_range_band_candidate(pair[1])),
            ):
                decision_counts[family_id][str(candidate.state)] += 1
                if candidate.state != "CANDIDATE":
                    continue
                item = make_candidate(
                    event_id=f"hist-{family_id}-BTC_USDT-15m-{signal_time}",
                    family=family_id, group=family_id, variant=None,
                    version=str(getattr(candidate, "policy_version",
                                        getattr(candidate, "engine_version", "range_research_v1"))),
                    direction=candidate.direction, signal_time=signal_time,
                    entry=float(candidate.entry_reference), stop=float(candidate.stop_loss),
                    target=float(candidate.take_profit), regime="RANGE",
                    reasons=list(getattr(candidate, "reason_codes", ())), manifest_sha=manifest_sha,
                )
                if item:
                    candidates.append(item)
        else:
            decision_counts["range_sweep_reclaim"]["NO_RANGE_FEATURES"] += 1
            decision_counts["range_band_reentry"]["NO_RANGE_FEATURES"] += 1

        # Current Range v2 policy, evaluated with the same explicit 32 bps stress cost.
        observed_at = datetime.fromtimestamp(signal_time, timezone.utc)
        w15 = range_bars["15m"][max(0, i - 239):i + 1]
        w1 = range_bars["1h"][max(0, j1 - 239):j1 + 1]
        w4 = range_bars["4h"][max(0, j4 - 239):j4 + 1]
        if len(w15) >= 220 and len(w1) >= 220 and len(w4) >= 220:
            range_candidate = range_v2.evaluate_range_strategy(
                source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
                observed_at=observed_at, bars_15m=w15, bars_1h=w1, bars_4h=w4,
                cost_model=range_cost,
            )
            reason_key = "|".join(range_candidate.reason_codes) or range_candidate.state
            decision_counts["range_mean_reversion_v2"][reason_key] += 1
            if range_candidate.state == "RESEARCH_CANDIDATE":
                item = make_candidate(
                    event_id=f"hist-range-v2-BTC_USDT-15m-{signal_time}",
                    family="range_mean_reversion", group="range_mean_reversion_v2",
                    variant="range_v2_boundary_sweep_reclaim",
                    version=range_candidate.family_version + ":" + range_candidate.policy_version,
                    direction=range_candidate.direction, signal_time=signal_time,
                    entry=float(range_candidate.entry_reference),
                    stop=float(range_candidate.stop_loss), target=float(range_candidate.take_profit),
                    regime="RANGE", reasons=list(range_candidate.reason_codes),
                    manifest_sha=manifest_sha,
                )
                if item:
                    candidates.append(item)
        else:
            decision_counts["range_mean_reversion_v2"]["INSUFFICIENT_WARMUP"] += 1

        # Frozen Indicator V1 variants. Geometry is defined from the next 15m open.
        s15 = indicator_snapshot("15m", i)
        s1 = indicator_snapshot("1h", j1)
        s4 = indicator_snapshot("4h", j4)
        indicator_candidates = indicator_family.evaluate_indicator_family(
            s15, s1, s4, close=float(signal["close"])
        )
        seen_variants = set()
        for indicator_candidate in indicator_candidates:
            variant = indicator_candidate.variant_id
            seen_variants.add(variant)
            geometry = indicator_family.geometry(indicator_candidate, next_open)
            decision_counts["indicator_strategy:" + variant]["CANDIDATE"] += 1
            if not geometry:
                decision_counts["indicator_strategy:" + variant]["INVALID_NEXT_OPEN_GEOMETRY"] += 1
                continue
            item = make_candidate(
                event_id=f"hist-indicator-{variant}-BTC_USDT-15m-{signal_time}",
                family="indicator_strategy", group="indicator_strategy:" + variant,
                variant=variant, version=indicator_candidate.family_version,
                direction=indicator_candidate.direction, signal_time=signal_time,
                entry=float(geometry["entry"]), stop=float(geometry["stop_loss"]),
                target=float(geometry["take_profit"]), regime=indicator_candidate.regime,
                reasons=list(indicator_candidate.reason_codes), manifest_sha=manifest_sha,
            )
            if item:
                candidates.append(item)
        for variant in indicator_family.VARIANTS:
            if variant not in seen_variants:
                decision_counts["indicator_strategy:" + variant]["NO_CANDIDATE"] += 1

    event_ids = [item["candidate_event_id"] for item in candidates]
    if len(event_ids) != len(set(event_ids)):
        raise ValueError("DUPLICATE_HISTORICAL_CANDIDATE_EVENT_ID")
    candles_by_candidate = {}
    for item in candidates:
        index = open_index.get(int(item["candidate_time"]))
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
    candidate_by_id = {item["candidate_event_id"]: item for item in candidates}
    outcomes = []
    for row in cohort["evaluated"]:
        original = candidate_by_id.get(row.get("event_id"), {})
        outcomes.append({**original, **row})
    outcomes_base = []
    for row in cohort_base["evaluated"]:
        original = candidate_by_id.get(row.get("event_id"), {})
        outcomes_base.append({**original, **row})
    excluded = []
    for row in cohort["excluded"]:
        original = candidate_by_id.get(row.get("event_id"), {})
        excluded.append({**original, **row})
    excluded_base = [
        {**candidate_by_id.get(row.get("event_id"), {}), **row}
        for row in cohort_base["excluded"]
    ]
    if [(x.get("event_id"), x.get("reason")) for x in excluded] != [
        (x.get("event_id"), x.get("reason")) for x in excluded_base
    ]:
        raise RuntimeError("COST_SCENARIOS_CHANGED_INDEPENDENT_COHORT")
    outcome_signature = lambda rows: [
        (x.get("event_id"), x.get("status"), x.get("outcome"), x.get("exit_timestamp"))
        for x in rows
    ]
    if outcome_signature(outcomes) != outcome_signature(outcomes_base):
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

    metrics = {}
    for group in sorted(set(group_candidates) | set(outcome_groups) | set(group_status)):
        group_rows = outcome_groups.get(group, [])
        summary = summarize_group(
            group_rows, minimum_positions=args.minimum_independent,
            minimum_per_direction=args.minimum_per_direction,
        )
        family_rows = [item for item in candidates if item["independence_group_id"] == group]
        sample_years = defaultdict(list)
        for row in group_rows:
            year = datetime.fromtimestamp(int(row["entry_timestamp"]), timezone.utc).year
            sample_years[str(year)].append(row)
        summary["yearly"] = {
            year: summarize_group(rows, minimum_positions=args.minimum_independent,
                                  minimum_per_direction=args.minimum_per_direction)
            for year, rows in sorted(sample_years.items())
        }
        early = [row for row in group_rows if int(row["entry_timestamp"]) < int(datetime(2023, 4, 1, tzinfo=timezone.utc).timestamp())]
        later = [row for row in group_rows if int(row["entry_timestamp"]) >= int(datetime(2023, 4, 1, tzinfo=timezone.utc).timestamp())]
        summary["previously_unseen_2021_to_2023q1"] = summarize_group(
            early, minimum_positions=args.minimum_independent,
            minimum_per_direction=args.minimum_per_direction,
        )
        summary["previously_inspected_2023q2_to_2025"] = summarize_group(
            later, minimum_positions=args.minimum_independent,
            minimum_per_direction=args.minimum_per_direction,
        )
        summary["strategy_family_id"] = family_rows[0]["strategy_family_id"] if family_rows else None
        summary["strategy_variant_id"] = family_rows[0]["strategy_variant_id"] if family_rows else None
        summary["strategy_family_version"] = family_rows[0]["strategy_family_version"] if family_rows else None
        summary["candidate_count"] = group_candidates[group]
        summary["status_counts"] = dict(group_status[group])
        summary["outcome_counts_all"] = dict(group_outcomes[group])
        summary["overlap_excluded"] = sum(
            count for (g, reason), count in excluded_counts.items()
            if g == group and reason == "OVERLAPPING_POSITION_WITHIN_FAMILY"
        )
        summary["costs_verified"] = cost_model.get("net_performance_eligible") is True
        summary["performance_accepted"] = bool(
            summary["sample_gate_passed"] and summary["direction_coverage_passed"]
            and summary["costs_verified"] and summary["mean_net_r"] is not None
            and summary["mean_net_r"] > 0
            and summary["net_r_95_ci_month_block_bootstrap"] is not None
            and summary["net_r_95_ci_month_block_bootstrap"][0] > 0
        )
        metrics[group] = summary

    base_outcome_groups = defaultdict(list)
    for row in outcomes_base:
        group = row.get("independence_group_id") or row.get("strategy_family_id") or "UNKNOWN"
        if row.get("status") == "RESOLVED":
            base_outcome_groups[group].append(row)
    metrics_base = {}
    for group in sorted(set(group_candidates) | set(base_outcome_groups)):
        base_summary = summarize_group(
            base_outcome_groups.get(group, []),
            minimum_positions=args.minimum_independent,
            minimum_per_direction=args.minimum_per_direction,
        )
        base_summary["candidate_count"] = group_candidates[group]
        base_summary["costs_verified"] = False
        base_summary["performance_accepted"] = False
        metrics_base[group] = base_summary

    provisional = [
        {"independence_group_id": group, "mean_net_r": data["mean_net_r"],
         "independent_positions": data["independent_positions"]}
        for group, data in metrics.items()
        if data["sample_gate_passed"] and data["direction_coverage_passed"]
        and data["mean_net_r"] is not None
    ]
    provisional.sort(key=lambda item: item["mean_net_r"], reverse=True)
    provisional_base = [
        {"independence_group_id": group, "mean_net_r": data["mean_net_r"],
         "independent_positions": data["independent_positions"]}
        for group, data in metrics_base.items()
        if data["sample_gate_passed"] and data["direction_coverage_passed"]
        and data["mean_net_r"] is not None
    ]
    provisional_base.sort(key=lambda item: item["mean_net_r"], reverse=True)
    accepted = [group for group, data in metrics.items() if data["performance_accepted"]]
    strategy_release = Path(family_replay.RELEASE)
    def imported_file(module_name: str) -> Path:
        module = sys.modules.get(module_name)
        module_path = getattr(module, "__file__", None) if module else None
        if not module_path:
            raise RuntimeError(f"IMPORTED_SOURCE_PATH_MISSING:{module_name}")
        return Path(module_path).resolve()

    source_paths = {
        "strategy_family_replay_v1": imported_file("scripts.strategy_family_replay_v1"),
        "analyze_gateio_snapshot_v1": imported_file("scripts.analyze_gateio_snapshot_v1"),
        "strategy_policy_v2": imported_file("forward.strategy_policy_v2"),
        "range_opportunity_policy_v1": imported_file("forward.range_opportunity_policy_v1"),
        "range_band_reversion_policy_v1": imported_file("forward.range_band_reversion_policy_v1"),
        "candle_normalizer_v1": imported_file("forward.candle_normalizer_v1"),
        "structure_policy_v1": imported_file("forward.structure_policy_v1"),
        "market_structure_v1": imported_file("forward.market_structure_v1"),
        "opportunity_policy_v1": imported_file("forward.opportunity_policy_v1"),
        "decimal_math": imported_file("core.risk.decimal_math"),
        "range_strategy_engine_v2": imported_file("hes_active_forward.range_strategy_engine_v2"),
        "indicator_strategy_family_v1": imported_file("hes_active_forward.indicator_strategy_family_v1"),
        "universal_indicator_engine_v1": imported_file("hes_active_forward.universal_indicator_engine_v1"),
        "historical_candidate_eval_v1": evaluator_path,
        "cost_model": args.cost_model,
        "historical_candidate_evaluation_runner_v1": Path(__file__).resolve(),
    }
    source_hashes = {name: sha256_file(path) for name, path in source_paths.items()}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    candidates_sha = write_jsonl(args.output_dir / "candidates.jsonl", candidates)
    outcomes_sha = write_jsonl(args.output_dir / "outcomes_stress_32bps.jsonl", outcomes)
    outcomes_base_sha = write_jsonl(args.output_dir / "outcomes_published_fee_plus_slippage_30bps.jsonl", outcomes_base)
    excluded_sha = write_jsonl(args.output_dir / "excluded.jsonl", excluded)
    family_candidate_counts = Counter(item["strategy_family_id"] for item in candidates)
    family_resolved_counts = Counter(row.get("strategy_family_id", "UNKNOWN")
                                     for row in outcomes if row.get("status") == "RESOLVED")
    report = {
        "schema": "hes_historical_candidate_evaluation_report_v1",
        "status": "RESEARCH_ONLY_NO_EXECUTION",
        "data_source": manifest.get("source"),
        "symbol": "BTC_USDT", "timeframe": "15m",
        "data_window": manifest.get("data_window"),
        "data_manifest_sha256": manifest_sha,
        "data_quality": manifest.get("quality"),
        "source_code_sha256": source_hashes,
        "dataset_builder_sha256": manifest.get("builder_script_sha256"),
        "strategy_release": str(strategy_release),
        "indicator_release": str(args.indicator_release_dir.resolve()),
        "candidate_count": len(candidates),
        "independent_resolved_count": sum(1 for row in outcomes if row.get("status") == "RESOLVED"),
        "overlap_excluded_count": sum(1 for row in excluded if row.get("reason") == "OVERLAPPING_POSITION_WITHIN_FAMILY"),
        "candidate_count_by_family": dict(family_candidate_counts),
        "resolved_count_by_family": dict(family_resolved_counts),
        "candidate_count_by_independence_group": dict(group_candidates),
        "decision_counts_by_family": {k: dict(v) for k, v in decision_counts.items()},
        "status_counts_by_independence_group": {k: dict(v) for k, v in group_status.items()},
        "outcome_counts_by_independence_group": {k: dict(v) for k, v in group_outcomes.items()},
        "overlap_exclusions_by_group_and_reason": {
            group: {reason: count for (g, reason), count in excluded_counts.items() if g == group}
            for group in sorted({g for g, _ in excluded_counts})
        },
        "metrics_by_independence_group_stress_32bps": metrics,
        "metrics_by_independence_group_published_fee_plus_slippage_30bps": metrics_base,
        "provisional_ranking_under_unverified_stress_costs_32bps": provisional,
        "provisional_ranking_under_published_fee_plus_slippage_30bps": provisional_base,
        "accepted_families": accepted,
        "final_winner": accepted[0] if accepted else None,
        "minimum_independent_positions": args.minimum_independent,
        "minimum_positions_per_direction": args.minimum_per_direction,
        "cost_model": cost_model,
        "costs_applied_stress_32bps": costs,
        "costs_applied_published_fee_plus_slippage_30bps": base_costs,
        "methodology": {
            "candidate_signal": "closed 15m candle only",
            "entry": "next contiguous 15m candle open; gap-through stop/target candidates are not entered",
            "same_candle_tp_sl": "STOP_FIRST",
            "stop_gap": "adverse next candle open fill",
            "target_gap": "target price fill; no favorable gap improvement",
            "maximum_holding_horizon_bars": args.max_bars,
            "timeout": "close of final horizon candle",
            "position_independence": "one non-overlapping open position per family/variant independence group",
            "family_comparison": "each frozen family/variant evaluated independently; variants do not block one another",
            "funding": "Tabdeal Professional Leverage no-hourly-renewal product model; no Gate.io funding rates imported",
            "fee_and_slippage": "Published fee scenario: 10 bps fee + 5 bps slippage per side = 30 bps round trip; stress scenario: 11 bps fee + 5 bps slippage per side = 32 bps. Slippage remains a stress assumption.",
            "assumed_leverage": cost_model.get("leverage_assumption", 1.0),
            "liquidation_model": "NOT_SIMULATED_1X_BASELINE; official product is cross-margin with 0.5% maintenance margin; higher leverage requires a separate liquidation replay.",
            "statistical_validation": "Wilson 95% win-rate interval and 500-iteration month-block bootstrap 95% CI for mean net R",
            "holdout_note": "2021-01 to 2023-03 was not present in the previously inspected 2023-2026 Spot replay; it is reported separately, not used to tune parameters",
        },
        "not_testable_families": {
            "trend_pullback": "NO_FROZEN_PREDICATE",
            "combined_indicator": "HISTORICAL_NEWS_AND_COMBINED_RULE_EVIDENCE_MISSING",
        },
        "limitations": [
            "Gate.io Spot candles are the historical reference price path; Tabdeal FAPI historical OHLC/mark-price series was not available in the verified dataset.",
            "Tabdeal historical order-book depth/fill slippage is unavailable; 5 bps per side is a stress assumption, not measured historical slippage.",
            "Six existing Tabdeal fills show 10 bps per side, but the user's account fee tier is not independently verified; 11 bps per side is used as a stress floor.",
            "Funding is not imported from Gate.io because the execution venue is Tabdeal Professional Leverage; the documented product has no hourly renewal fee.",
            "This comparison assumes 1x leverage and does not simulate cross-margin liquidation; Tabdeal documents a 0.5% maintenance-margin requirement, so higher leverage must not be inferred from these results.",
            "Historical replay is not proof of live performance and does not change Mother, Risk Gate, strategy authority, or execution state.",
        ],
        "safety": {
            "research_only": True, "production_files_modified": False,
            "active_observer_touched": False, "mother_authority_changed": False,
            "risk_gate_bypassed": False, "execution_enabled": False, "orders_placed": False,
        },
        "output_hashes": {"candidates_sha256": candidates_sha,
                          "outcomes_stress_32bps_sha256": outcomes_sha,
                          "outcomes_base_30bps_sha256": outcomes_base_sha,
                          "excluded_sha256": excluded_sha},
    }
    report_path = args.output_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"], "candidate_count": len(candidates),
        "independent_resolved_count": report["independent_resolved_count"],
        "overlap_excluded_count": report["overlap_excluded_count"],
        "metrics_by_independence_group_stress_32bps": {
            key: {k: value for k, value in data.items()
                  if k in ("candidate_count", "independent_positions", "mean_net_r",
                           "win_rate_net", "direction_counts", "sample_gate_passed",
                           "direction_coverage_passed", "performance_accepted")}
            for key, data in metrics.items()
        },
        "metrics_by_independence_group_base_30bps": {
            key: {k: value for k, value in data.items()
                  if k in ("candidate_count", "independent_positions", "mean_net_r",
                           "win_rate_net", "direction_counts", "sample_gate_passed",
                           "direction_coverage_passed", "performance_accepted")}
            for key, data in metrics_base.items()
        },
        "provisional_ranking_stress": provisional, "provisional_ranking_base": provisional_base,
        "final_winner": report["final_winner"],
        "report": str(report_path), "safety": report["safety"],
    }, indent=2))


if __name__ == "__main__":
    main()
