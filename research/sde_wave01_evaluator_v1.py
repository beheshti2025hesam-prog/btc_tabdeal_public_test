"""SDE Wave 01 research evaluator adapter.

Signal rules are frozen in the three preregistration documents. Trade outcome
resolution, cost accounting and chronological non-overlap are delegated to the
pinned historical_candidate_eval_v1 contract; this module does not fork it.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import statistics
import sys
from typing import Iterable, Mapping, Sequence

TIMEFRAME_SECONDS = 900
MAX_HOLD_BARS = 48
INSUFFICIENT = "INSUFFICIENT_DATA"
DATA_MANIFEST_SHA256 = "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
REGIME_POLICY_SHA256 = "fd7bb65c5264d6739b7ced53b80833a0b86b92568be65f324f1d7191937ebcb4"
AUTHORITY = {
    "research_only": True,
    "decision_authority": False,
    "candidate_generation_authorized": False,
    "risk_gate_bypass": False,
    "paper_activation": False,
    "execution_enabled": False,
    "orders_placed": False,
}
HYPOTHESES = {
    "BULL-STRUCTURE-01": {"regime": "BULL", "direction": "LONG"},
    "BEAR-STRUCTURE-01": {"regime": "BEAR", "direction": "SHORT"},
    "RANGE-STRUCTURE-01": {"regime": "RANGE", "direction": "LONG_SHORT"},
}
COST_SCENARIOS = {
    "fee_only_20bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 0.0},
    "published_30bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 5.0},
    "primary_stress_32bps": {"fee_bps_per_side": 11.0, "slippage_bps_per_side": 5.0},
    "high_slippage_40bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 10.0},
    "severe_stress_50bps": {"fee_bps_per_side": 15.0, "slippage_bps_per_side": 10.0},
}


def load_historical_evaluator(path: str | Path):
    """Load the pinned, shared historical outcome evaluator without copying it."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"historical evaluator dependency missing: {source}")
    spec = importlib.util.spec_from_file_location("hes_pinned_historical_candidate_eval_v1", source)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load historical candidate evaluator")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    required = ("evaluate_independent_cohort", "evaluate_candidate")
    if any(not callable(getattr(module, name, None)) for name in required):
        raise ImportError("historical evaluator contract is incomplete")
    return module


def _positive(value: object, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"INVALID_{field.upper()}")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"INVALID_{field.upper()}") from None
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"INVALID_{field.upper()}")
    return result


def validate_candles(rows: Sequence[Mapping], interval_seconds: int) -> None:
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or interval_seconds <= 0:
        raise ValueError("INVALID_INTERVAL")
    previous = None
    for row in rows:
        try:
            timestamp = int(row["open_time"] if "open_time" in row else row["timestamp"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("INVALID_OPEN_TIME") from None
        if row.get("closed") is not True:
            raise ValueError("CANDLE_NOT_CLOSED")
        if previous is not None:
            delta = timestamp - previous
            if delta == 0:
                raise ValueError("DUPLICATE_CANDLE")
            if delta < 0:
                raise ValueError("CANDLES_NOT_SORTED")
            if delta != interval_seconds:
                raise ValueError("CANDLE_GAP")
        opening = _positive(row.get("open"), "open")
        high = _positive(row.get("high"), "high")
        low = _positive(row.get("low"), "low")
        close = _positive(row.get("close"), "close")
        if low > min(opening, close) or high < max(opening, close) or low > high:
            raise ValueError("INVALID_OHLC_GEOMETRY")
        previous = timestamp


def wilder_atr14(rows: Sequence[Mapping]) -> list[float | None]:
    """Causal Wilder ATR(14), seeded with the first 14 true ranges."""
    if len(rows) < 14:
        return [None] * len(rows)
    tr_values: list[float] = []
    previous_close = None
    for row in rows:
        high = _positive(row["high"], "high")
        low = _positive(row["low"], "low")
        close = _positive(row["close"], "close")
        if previous_close is None:
            tr = high - low
        else:
            tr = max(high - low, abs(high - previous_close), abs(low - previous_close))
        tr_values.append(tr)
        previous_close = close
    result: list[float | None] = [None] * len(rows)
    if len(rows) >= 14:
        atr = sum(tr_values[:14]) / 14.0
        result[13] = atr
        for index in range(14, len(rows)):
            atr = (atr * 13.0 + tr_values[index]) / 14.0
            result[index] = atr
    return result


def _maximal_close_run(closes: Sequence[float], signal_index: int, direction: str) -> int:
    """Count maximal strictly monotonic closes immediately before signal candle."""
    count = 0
    index = signal_index - 1
    while index > 0:
        previous, current = closes[index - 1], closes[index]
        continues = current < previous if direction == "DOWN" else current > previous
        if not continues:
            break
        count += 1
        index -= 1
        if count > 6:
            break
    return count


def _range_crossing(
    closes: Sequence[float], signal_index: int, midpoint: float, direction: str
) -> int | None:
    """Return the most recent valid crossing index for a failed midpoint acceptance."""
    first = max(1, signal_index - 7)
    last = signal_index - 3
    for cross in range(last, first - 1, -1):
        if direction == "SHORT":
            crossed = closes[cross - 1] <= midpoint < closes[cross]
            accepted = closes[cross + 1] > midpoint and closes[cross + 2] > midpoint
            failed = closes[signal_index - 1] > midpoint and closes[signal_index] < midpoint
        else:
            crossed = closes[cross - 1] >= midpoint > closes[cross]
            accepted = closes[cross + 1] < midpoint and closes[cross + 2] < midpoint
            failed = closes[signal_index - 1] < midpoint and closes[signal_index] > midpoint
        if crossed and accepted and failed:
            return cross
    return None


def build_signal(
    hypothesis_id: str,
    rows_15m: Sequence[Mapping],
    signal_index: int,
    regime: str,
    atr_values: Sequence[float | None],
    *,
    range_bounds: tuple[float, float] | None = None,
    price_arrays: tuple[Sequence[float], Sequence[float], Sequence[float], Sequence[float]] | None = None,
) -> dict | None:
    """Build a frozen signal at a closed 15m bar; no entry or outcome is inferred."""
    if hypothesis_id not in HYPOTHESES:
        raise ValueError("UNKNOWN_HYPOTHESIS")
    if signal_index < 1 or signal_index >= len(rows_15m):
        raise ValueError("INVALID_SIGNAL_INDEX")
    spec = HYPOTHESES[hypothesis_id]
    if regime != spec["regime"]:
        return None
    atr = atr_values[signal_index]
    if atr is None or not math.isfinite(float(atr)) or atr <= 0:
        return None

    if price_arrays is None:
        closes = [float(row["close"]) for row in rows_15m]
        opens = [float(row["open"]) for row in rows_15m]
        highs = [float(row["high"]) for row in rows_15m]
        lows = [float(row["low"]) for row in rows_15m]
    else:
        closes, opens, highs, lows = price_arrays
    direction = spec["direction"]

    if hypothesis_id == "BULL-STRUCTURE-01":
        run = _maximal_close_run(closes, signal_index, "DOWN")
        if not 2 <= run <= 6:
            return None
        pullback_start = signal_index - run
        reference_start = pullback_start - 12
        if reference_start < 0:
            return None
        pullback_low = min(lows[pullback_start:signal_index])
        reference_low = min(lows[reference_start:pullback_start])
        if not (pullback_low > reference_low and closes[signal_index] > opens[signal_index]
                and closes[signal_index] > highs[signal_index - 1]):
            return None
        stop = pullback_low - 0.10 * float(atr)
        return {"direction": "LONG", "stop_loss": stop, "target_mode": "TWO_R",
                "pattern_start_index": pullback_start, "pattern_end_index": signal_index}

    if hypothesis_id == "BEAR-STRUCTURE-01":
        run = _maximal_close_run(closes, signal_index, "UP")
        if not 2 <= run <= 6:
            return None
        pullback_start = signal_index - run
        reference_start = pullback_start - 12
        if reference_start < 0:
            return None
        pullback_high = max(highs[pullback_start:signal_index])
        reference_high = max(highs[reference_start:pullback_start])
        if not (pullback_high < reference_high and closes[signal_index] < opens[signal_index]
                and closes[signal_index] < lows[signal_index - 1]):
            return None
        stop = pullback_high + 0.10 * float(atr)
        return {"direction": "SHORT", "stop_loss": stop, "target_mode": "TWO_R",
                "pattern_start_index": pullback_start, "pattern_end_index": signal_index}

    if range_bounds is None:
        return None
    range_low, range_high = map(float, range_bounds)
    if not (math.isfinite(range_low) and math.isfinite(range_high) and 0 < range_low < range_high):
        return None
    midpoint = (range_high + range_low) / 2.0
    upper_target = range_low + 0.75 * (range_high - range_low)
    lower_target = range_low + 0.25 * (range_high - range_low)
    short_cross = _range_crossing(closes, signal_index, midpoint, "SHORT")
    long_cross = _range_crossing(closes, signal_index, midpoint, "LONG")
    if short_cross is not None and (long_cross is None or short_cross > long_cross):
        stop = max(highs[short_cross:signal_index + 1]) + 0.10 * float(atr)
        return {"direction": "SHORT", "stop_loss": stop, "take_profit": lower_target,
                "target_mode": "LOWER_QUARTILE", "pattern_start_index": short_cross,
                "pattern_end_index": signal_index, "range_low": range_low,
                "range_high": range_high, "range_midpoint": midpoint}
    if long_cross is not None:
        stop = min(lows[long_cross:signal_index + 1]) - 0.10 * float(atr)
        return {"direction": "LONG", "stop_loss": stop, "take_profit": upper_target,
                "target_mode": "UPPER_QUARTILE", "pattern_start_index": long_cross,
                "pattern_end_index": signal_index, "range_low": range_low,
                "range_high": range_high, "range_midpoint": midpoint}
    return None


def make_candidate(
    hypothesis_id: str,
    signal_time: int,
    entry_row: Mapping,
    signal: Mapping,
    *,
    preregistration_sha256: str,
) -> dict:
    entry = _positive(entry_row["open"], "entry")
    entry_timestamp = int(entry_row["open_time"] if "open_time" in entry_row else entry_row["timestamp"])
    if entry_timestamp != int(signal_time):
        raise ValueError("NON_CONTIGUOUS_NEXT_OPEN")
    stop = _positive(signal["stop_loss"], "stop_loss")
    direction = signal["direction"]
    if direction == "LONG":
        if entry <= stop:
            raise ValueError("ENTRY_GAP_THROUGH_STOP")
        target = float(signal.get("take_profit", entry + 2.0 * (entry - stop)))
        if target <= entry:
            raise ValueError("ENTRY_GAP_THROUGH_TARGET")
    elif direction == "SHORT":
        if entry >= stop:
            raise ValueError("ENTRY_GAP_THROUGH_STOP")
        target = float(signal.get("take_profit", entry - 2.0 * (stop - entry)))
        if target <= 0 or target >= entry:
            raise ValueError("ENTRY_GAP_THROUGH_TARGET")
    else:
        raise ValueError("INVALID_DIRECTION")
    event_material = f"{hypothesis_id}|{signal_time}|{direction}".encode()
    event_id = hashlib.sha256(event_material).hexdigest()[:24]
    return {
        "schema": "hes_sde_wave01_candidate_v1",
        "candidate_event_id": event_id,
        "strategy_family_id": hypothesis_id,
        "independence_group_id": hypothesis_id,
        "strategy_variant_id": hypothesis_id,
        "strategy_family_version": "V1",
        "candidate_time": int(signal_time),
        "entry_timestamp": entry_timestamp,
        "entry": entry,
        "direction": direction,
        "stop_loss": stop,
        "take_profit": target,
        "quantity": 1.0,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "market_regime": HYPOTHESES[hypothesis_id]["regime"],
        "source": "gateio_official_spot_historical",
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "regime_policy_sha256": REGIME_POLICY_SHA256,
        "preregistration_sha256": preregistration_sha256,
        "entry_semantics": "NEXT_CONTIGUOUS_15M_OPEN_AFTER_CLOSED_SIGNAL",
        "research_only": True,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }



def iter_split_events(
    hypothesis_id: str,
    rows_15m: Sequence[Mapping],
    rows_4h: Sequence[Mapping],
    regime_labels: Sequence[object],
    atr_values: Sequence[float | None],
    *,
    split_name: str,
    split_start: int,
    split_end_exclusive: int,
    preregistration_sha256: str,
    evaluator_sha256: str,
    candle_15m_slice_sha256: str | None = None,
    candle_4h_slice_sha256: str | None = None,
):
    """Yield one SIGNAL/NO_TRADE event per in-split closed 15m candle.

    The caller streams each event to an append-only JSONL file and retains only
    actual candidates plus their bounded outcome candle windows in memory.
    """
    from bisect import bisect_left, bisect_right

    if hypothesis_id not in HYPOTHESES:
        raise ValueError("UNKNOWN_HYPOTHESIS")
    validate_candles(rows_15m, TIMEFRAME_SECONDS)
    validate_candles(rows_4h, 14400)
    if len(atr_values) != len(rows_15m):
        raise ValueError("ATR_LENGTH_MISMATCH")
    decision_times = [int(label.decision_time) for label in regime_labels]
    price_arrays = (
        [float(row["close"]) for row in rows_15m],
        [float(row["open"]) for row in rows_15m],
        [float(row["high"]) for row in rows_15m],
        [float(row["low"]) for row in rows_15m],
    )
    if any(b <= a for a, b in zip(decision_times, decision_times[1:])):
        raise ValueError("REGIME_DECISION_TIMES_NOT_STRICTLY_INCREASING")
    split_start_index = bisect_left(
        [int(row["open_time"]) for row in rows_15m], split_start
    )
    open_times = [int(row["open_time"]) for row in rows_15m]
    split_end_index = bisect_left(open_times, split_end_exclusive)
    signal_end_index = bisect_left(open_times, split_end_exclusive - TIMEFRAME_SECONDS)
    expected_regime = HYPOTHESES[hypothesis_id]["regime"]

    for index in range(max(1, split_start_index), signal_end_index):
        row = rows_15m[index]
        open_time = int(row["open_time"])
        signal_time = open_time + TIMEFRAME_SECONDS
        regime_index = bisect_right(decision_times, signal_time) - 1
        regime = regime_labels[regime_index].label if regime_index >= 0 else INSUFFICIENT
        event_base = {
            "schema": "hes_sde_wave01_event_v1",
            "hypothesis_id": hypothesis_id,
            "split": split_name,
            "signal_candle_open_time": open_time,
            "signal_time": signal_time,
            "market_regime": regime,
            "regime_decision_time": (
                int(regime_labels[regime_index].decision_time) if regime_index >= 0 else None
            ),
            "regime_policy_sha256": REGIME_POLICY_SHA256,
            "preregistration_sha256": preregistration_sha256,
            "evaluator_sha256": evaluator_sha256,
            "data_manifest_sha256": DATA_MANIFEST_SHA256,
            "candle_15m_slice_sha256": candle_15m_slice_sha256,
            "candle_4h_slice_sha256": candle_4h_slice_sha256,
            "status": "NO_TRADE",
            **AUTHORITY,
        }
        if regime != expected_regime:
            yield {**event_base, "reason": f"REGIME_NOT_{expected_regime}"}, None, None
            continue
        if atr_values[index] is None:
            yield {**event_base, "reason": "ATR14_WARMUP"}, None, None
            continue
        range_bounds = None
        if hypothesis_id == "RANGE-STRUCTURE-01":
            if regime_index < 54:
                yield {**event_base, "reason": "RANGE_CONTEXT_WARMUP"}, None, None
                continue
            context = rows_4h[regime_index - 54:regime_index + 1]
            range_bounds = (
                min(float(item["low"]) for item in context),
                max(float(item["high"]) for item in context),
            )
        signal = build_signal(
            hypothesis_id, rows_15m, index, regime, atr_values,
            range_bounds=range_bounds,
            price_arrays=price_arrays,
        )
        if signal is None:
            yield {**event_base, "reason": "PATTERN_NOT_PRESENT"}, None, None
            continue
        entry_index = index + 1
        if entry_index >= split_end_index:
            yield {**event_base, "reason": "NEXT_OPEN_OUTSIDE_SPLIT"}, None, None
            continue
        entry_row = rows_15m[entry_index]
        if int(entry_row["open_time"]) != signal_time:
            yield {**event_base, "reason": "NEXT_OPEN_NOT_CONTIGUOUS"}, None, None
            continue
        try:
            candidate = make_candidate(
                hypothesis_id, signal_time, entry_row, signal,
                preregistration_sha256=preregistration_sha256,
            )
        except ValueError as exc:
            yield {**event_base, "reason": str(exc)}, None, None
            continue
        candidate.update({
            "split": split_name,
            "regime_decision_time": event_base["regime_decision_time"],
            "evaluator_sha256": evaluator_sha256,
            "candle_15m_slice_sha256": candle_15m_slice_sha256,
            "candle_4h_slice_sha256": candle_4h_slice_sha256,
        })
        candle_window = rows_15m[entry_index:min(split_end_index, entry_index + MAX_HOLD_BARS)]
        yield {
            **event_base,
            "status": "SIGNAL",
            "reason": None,
            "candidate_event_id": candidate["candidate_event_id"],
            "direction": candidate["direction"],
            "entry_timestamp": candidate["entry_timestamp"],
            "entry": candidate["entry"],
            "stop_loss": candidate["stop_loss"],
            "take_profit": candidate["take_profit"],
            "pattern_start_index": signal["pattern_start_index"],
            "pattern_end_index": signal["pattern_end_index"],
            "candidate_record": candidate,
        }, candidate, candle_window


def cost_model(name: str) -> dict:
    if name not in COST_SCENARIOS:
        raise ValueError("UNKNOWN_COST_SCENARIO")
    costs = COST_SCENARIOS[name]
    return {
        "instrument_type": "PERPETUAL",
        "fee_bps_per_side": costs["fee_bps_per_side"],
        "slippage_bps_per_side": costs["slippage_bps_per_side"],
        "conversion_bps_per_side": 0.0,
        "funding_coverage_complete": True,
        "funding_events": [],
        "funding_model": "NO_HOURLY_RENEWAL_FEE",
        "execution_venue": "TABDEAL",
        "market": "BTC_USDT_PERPETUAL_FUTURES",
        "fee_rate_status": "UNVERIFIED_ACCOUNT_TIER_STRESS",
        "slippage_status": "UNVERIFIED_STRESS_ASSUMPTION",
        "cost_model_status": "UNVERIFIED_STRESS",
        "net_performance_eligible": False,
    }


def wilson_interval(wins: int, total: int, z: float = 1.959963984540054) -> list[float] | None:
    if total <= 0:
        return None
    p = wins / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = z * math.sqrt((p * (1.0 - p) / total) + (z * z / (4.0 * total * total))) / denom
    return [max(0.0, center - half), min(1.0, center + half)]


def _percentile(values: Sequence[float], p: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("EMPTY_PERCENTILE")
    position = (len(ordered) - 1) * p
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def month_block_bootstrap(rows: Sequence[Mapping], *, seed: int, iterations: int = 5000) -> dict:
    resolved = [row for row in rows if row.get("status") == "RESOLVED"]
    by_month: dict[str, list[float]] = defaultdict(list)
    for row in resolved:
        month = datetime.fromtimestamp(int(row["entry_timestamp"]), timezone.utc).strftime("%Y-%m")
        by_month[month].append(float(row["net_r"]))
    months = sorted(by_month)
    if len(months) < 3 or not resolved:
        return {"ci_95": None, "p_value_one_sided": None, "months": len(months), "iterations": iterations}
    observed = statistics.mean(float(row["net_r"]) for row in resolved)
    # Aggregate each intact month block once. Resampling block sums/counts is
    # mathematically identical to extending every trade row, but avoids O(N)
    # per bootstrap replicate on large cohorts.
    block_stats = {month: (sum(values), len(values)) for month, values in by_month.items()}
    rng = random.Random(seed)
    raw_means = []
    null_means = []
    for _ in range(iterations):
        sample_sum = 0.0
        null_sum = 0.0
        sample_count = 0
        for _ in months:
            block_sum, block_count = block_stats[rng.choice(months)]
            sample_sum += block_sum
            sample_count += block_count
            null_sum += block_sum - observed * block_count
        raw_means.append(sample_sum / sample_count)
        null_means.append(null_sum / sample_count)
    p_value = (1 + sum(value >= observed for value in null_means)) / (iterations + 1)
    return {
        "ci_95": [_percentile(raw_means, 0.025), _percentile(raw_means, 0.975)],
        "p_value_one_sided": p_value,
        "months": len(months),
        "iterations": iterations,
        "seed": seed,
    }


def summarize_outcomes(rows: Sequence[Mapping], *, seed: int, bootstrap_iterations: int | None = 5000) -> dict:
    resolved = [row for row in rows if row.get("status") == "RESOLVED"]
    net_r = [float(row["net_r"]) for row in resolved]
    gross_r = [float(row.get("gross_r", 0.0)) for row in resolved]
    wins = sum(value > 0 for value in net_r)
    losses = sum(value < 0 for value in net_r)
    positive = sum(value for value in net_r if value > 0)
    negative = abs(sum(value for value in net_r if value < 0))
    cumulative = peak = max_drawdown = 0.0
    for value in net_r:
        cumulative += value
        peak = max(peak, cumulative)
        max_drawdown = max(max_drawdown, peak - cumulative)
    bootstrap = (
        month_block_bootstrap(resolved, seed=seed, iterations=bootstrap_iterations)
        if bootstrap_iterations is not None else
        {"ci_95": None, "p_value_one_sided": None, "months": 0, "iterations": 0}
    )
    n = len(net_r)
    return {
        "independent_resolved_positions": n,
        "wins_net": wins,
        "losses_net": losses,
        "flats_net": n - wins - losses,
        "win_rate_net": wins / n if n else None,
        "win_rate_95_ci_wilson": wilson_interval(wins, n),
        "mean_net_r": statistics.mean(net_r) if n else None,
        "median_net_r": statistics.median(net_r) if n else None,
        "mean_gross_r": statistics.mean(gross_r) if n else None,
        "profit_factor_net": positive / negative if negative else (None if positive == 0 else "INF"),
        "max_drawdown_r_diagnostic": max_drawdown if n else None,
        "worst_net_r": min(net_r) if n else None,
        "month_block_bootstrap": bootstrap,
        "sample_gate_passed": n >= 100,
        "expectancy_gate_passed": bool(n and statistics.mean(net_r) > 0),
        "profit_factor_gate_passed": bool(positive > 0 and positive > negative),
        "bootstrap_gate_passed": bool(bootstrap["ci_95"] and bootstrap["ci_95"][0] > 0),
    }


def holm_bonferroni(p_values: Mapping[str, float | None], alpha: float = 0.05) -> dict:
    # Missing/underpowered hypotheses remain in the declared family with p=1.
    items = [(key, 1.0 if value is None else float(value), value) for key, value in p_values.items()]
    ordered = sorted(items, key=lambda item: (item[1], item[0]))
    m = len(ordered)
    adjusted = {}
    running = 0.0
    for rank, (key, p_value, _raw) in enumerate(ordered):
        value = min(1.0, (m - rank) * p_value)
        running = max(running, value)
        adjusted[key] = running
    return {
        key: {
            "raw_p_value": raw,
            "holm_adjusted_p_value": adjusted[key],
            "familywise_significant": raw is not None and adjusted[key] <= alpha,
        }
        for key, _p, raw in items
    }


def score_candidates(
    candidates: Sequence[Mapping],
    candles_by_candidate: Mapping[str, Sequence[Mapping]],
    historical_evaluator,
    *,
    cost_name: str,
) -> dict:
    """Use the shared historical evaluator for exits, costs, and non-overlap."""
    result = historical_evaluator.evaluate_independent_cohort(
        candidates,
        candles_by_candidate,
        costs=cost_model(cost_name),
        timeframe_seconds=TIMEFRAME_SECONDS,
        max_bars=MAX_HOLD_BARS,
    )
    outcomes = []
    for row in result.get("evaluated", []):
        outcomes.append({
            **row,
            "entry_semantics": "NEXT_CONTIGUOUS_15M_OPEN_AFTER_CLOSED_SIGNAL",
            "regime_policy_sha256": REGIME_POLICY_SHA256,
            "data_manifest_sha256": DATA_MANIFEST_SHA256,
            "cost_scenario": cost_name,
            **AUTHORITY,
        })
    for row in result.get("excluded", []):
        outcomes.append({
            **row,
            "status": "OVERLAP_EXCLUDED" if row.get("reason") == "OVERLAPPING_POSITION_WITHIN_FAMILY" else "REJECTED",
            "cost_scenario": cost_name,
            **AUTHORITY,
        })
    return {
        "outcomes": outcomes,
        "resolved_count": sum(row.get("status") == "RESOLVED" for row in outcomes),
        "source_evaluator_schema": getattr(historical_evaluator, "SCHEMA", None),
        "authority": dict(AUTHORITY),
    }
