"""Independent historical Candidate evaluator. Research-only; never grants execution authority."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Mapping, Sequence

SCHEMA = "hes.historical_candidate_evaluation.v1"
AUTHORITY = {
    "mother_decision_authority": False,
    "candidate_generation_authority": False,
    "execution_enabled": False,
    "orders_placed": False,
}
REQUIRED_COST_FIELDS = (
    "instrument_type", "fee_bps_per_side", "slippage_bps_per_side",
    "conversion_bps_per_side",
)


@dataclass(frozen=True)
class Bar:
    timestamp: int
    open: float
    high: float
    low: float
    close: float


def _finite_positive(value: object, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"invalid_{field}")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid_{field}") from None
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"invalid_{field}")
    return result


def _bars(rows: Sequence[Mapping], timeframe_seconds: int) -> list[Bar]:
    if not isinstance(timeframe_seconds, int) or timeframe_seconds <= 0:
        raise ValueError("invalid_timeframe")
    result = []
    for row in rows:
        bar = Bar(
            timestamp=int(row.get("timestamp", row.get("open_time"))),
            open=_finite_positive(row["open"], "open"),
            high=_finite_positive(row["high"], "high"),
            low=_finite_positive(row["low"], "low"),
            close=_finite_positive(row["close"], "close"),
        )
        if bar.low > min(bar.open, bar.close) or bar.high < max(bar.open, bar.close) or bar.low > bar.high:
            raise ValueError("invalid_ohlc_geometry")
        result.append(bar)
    if any(b.timestamp - a.timestamp != timeframe_seconds for a, b in zip(result, result[1:])):
        raise ValueError("candle_gap_or_order_error")
    return result


def _validate_costs(costs: Mapping) -> tuple[str, float, float, float]:
    missing = [key for key in REQUIRED_COST_FIELDS if key not in costs]
    if missing:
        raise ValueError("missing_cost_fields:" + ",".join(missing))
    instrument = costs["instrument_type"]
    if instrument not in ("SPOT", "PERPETUAL"):
        raise ValueError("unsupported_instrument_type")
    values = []
    for key in REQUIRED_COST_FIELDS[1:]:
        value = costs[key]
        if isinstance(value, bool):
            raise ValueError(f"invalid_{key}")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"invalid_{key}")
        values.append(value)
    return instrument, *values


def _resolve(direction: str, stop: float, target: float, bar: Bar) -> tuple[str, float] | None:
    """OHLC ambiguity is stop-first. Stop gaps fill at the worse of open and stop."""
    if direction == "LONG":
        if bar.low <= stop:
            return "STOP", min(bar.open, stop)
        if bar.high >= target:
            return "TARGET", target
    else:
        if bar.high >= stop:
            return "STOP", max(bar.open, stop)
        if bar.low <= target:
            return "TARGET", target
    return None



def prepare_next_open_candidate(
    candidate_record: Mapping,
    candle_rows: Sequence[Mapping],
    *,
    timeframe_seconds: int = 900,
    max_bars: int = 96,
) -> dict:
    """Convert a closed-candle signal into a next-contiguous-open executable entry.

    HES candidate_time is the signal candle close time. The candle opening at that
    timestamp is the first permissible fill; the signal candle close is not a fill.
    If that next open has already crossed TP or SL, the candidate is not entered.
    """
    event_id = candidate_record.get("candidate_event_id") or candidate_record.get("event_id")
    family_id = candidate_record.get("strategy_family_id")
    direction = candidate_record.get("direction")
    signal_time = candidate_record.get("candidate_time")
    if signal_time is None:
        signal_time = candidate_record.get("input_15m_close_time")
    if not isinstance(event_id, str) or not event_id or not isinstance(family_id, str) or not family_id:
        return {"status": "UNSCORABLE", "reason": "CANDIDATE_ID_OR_FAMILY_MISSING", **AUTHORITY}
    if direction not in ("LONG", "SHORT") or signal_time is None:
        return {"status": "UNSCORABLE", "reason": "DIRECTION_OR_SIGNAL_TIME_MISSING", **AUTHORITY}
    try:
        signal_time = int(signal_time)
        stop = _finite_positive(candidate_record.get("stop_loss"), "stop_loss")
        target = _finite_positive(candidate_record.get("take_profit"), "take_profit")
        reference_entry = _finite_positive(candidate_record.get("entry"), "reference_entry")
        quantity = _finite_positive(candidate_record.get("quantity", 1.0), "quantity")
        bars = _bars(candle_rows[:max_bars], timeframe_seconds)
    except (ValueError, KeyError, TypeError) as exc:
        return {"status": "UNSCORABLE", "reason": str(exc), **AUTHORITY}
    index = next((i for i, bar in enumerate(bars) if bar.timestamp == signal_time), None)
    if index is None:
        return {"status": "CENSORED", "reason": "NEXT_OPEN_CANDLE_MISSING", "event_id": event_id, **AUTHORITY}
    entry_bar = bars[index]
    entry = entry_bar.open
    if direction == "LONG":
        if entry <= stop:
            return {"status": "UNSCORABLE", "reason": "ENTRY_GAP_THROUGH_STOP", "event_id": event_id, **AUTHORITY}
        if entry >= target:
            return {"status": "UNSCORABLE", "reason": "ENTRY_GAP_THROUGH_TARGET", "event_id": event_id, **AUTHORITY}
    else:
        if entry >= stop:
            return {"status": "UNSCORABLE", "reason": "ENTRY_GAP_THROUGH_STOP", "event_id": event_id, **AUTHORITY}
        if entry <= target:
            return {"status": "UNSCORABLE", "reason": "ENTRY_GAP_THROUGH_TARGET", "event_id": event_id, **AUTHORITY}
    prepared = {
        "candidate_event_id": event_id,
        "strategy_family_id": family_id,
        "independence_group_id": candidate_record.get("independence_group_id", family_id),
        "strategy_variant_id": candidate_record.get("strategy_variant_id"),
        "strategy_family_version": candidate_record.get("strategy_family_version"),
        "market_regime": candidate_record.get("market_regime"),
        "symbol": candidate_record.get("symbol", "BTC_USDT"),
        "timeframe": candidate_record.get("timeframe", "15m"),
        "source": candidate_record.get("source", "gateio_public_spot"),
        "data_manifest_sha256": candidate_record.get("data_manifest_sha256"),
        "direction": direction,
        "entry_timestamp": signal_time,
        "entry": entry,
        "stop_loss": stop,
        "take_profit": target,
        "quantity": quantity,
    }
    return {
        "status": "READY", "candidate": prepared, "candles": candle_rows[index:],
        "signal_timestamp": signal_time, "reference_entry": reference_entry,
        "entry_price": entry, "entry_gap_pct": round((entry / reference_entry - 1.0) * 100.0, 10),
        "entry_semantics": "NEXT_CONTIGUOUS_15M_OPEN_AFTER_CLOSED_SIGNAL",
        **AUTHORITY,
    }

def evaluate_candidate(
    candidate: Mapping,
    candle_rows: Sequence[Mapping],
    *,
    costs: Mapping,
    timeframe_seconds: int = 900,
    max_bars: int = 96,
) -> dict:
    """Score one immutable candidate against closed OHLC bars and explicit cost inputs.

    candle_rows must begin with the entry candle. No intrabar path is invented.
    PERPETUAL requires an explicit complete funding history; SPOT never charges funding.
    """
    if max_bars <= 0:
        raise ValueError("invalid_max_bars")
    event_id = candidate.get("candidate_event_id") or candidate.get("event_id")
    family_id = candidate.get("strategy_family_id")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("candidate_event_id_required")
    if not isinstance(family_id, str) or not family_id:
        raise ValueError("strategy_family_id_required")
    direction = candidate.get("direction")
    if direction not in ("LONG", "SHORT"):
        raise ValueError("invalid_direction")
    entry = _finite_positive(candidate.get("entry"), "entry")
    stop = _finite_positive(candidate.get("stop_loss"), "stop_loss")
    target = _finite_positive(candidate.get("take_profit"), "take_profit")
    quantity = _finite_positive(candidate.get("quantity", 1.0), "quantity")
    entry_ts = int(candidate["entry_timestamp"])
    risk = entry - stop if direction == "LONG" else stop - entry
    if risk <= 0 or (direction == "LONG" and target <= entry) or (direction == "SHORT" and target >= entry):
        raise ValueError("invalid_risk_geometry")
    instrument, fee_bps, slip_bps, conversion_bps = _validate_costs(costs)
    bars = _bars(candle_rows[:max_bars], timeframe_seconds)
    if not bars or bars[0].timestamp != entry_ts:
        return {"schema": SCHEMA, "event_id": event_id, "strategy_family_id": family_id, "status": "CENSORED", "reason": "ENTRY_CANDLE_MISSING", **AUTHORITY}
    funding_events = costs.get("funding_events")
    if instrument == "PERPETUAL":
        if costs.get("funding_coverage_complete") is not True or not isinstance(funding_events, list):
            return {"schema": SCHEMA, "event_id": event_id, "strategy_family_id": family_id, "status": "UNSCORABLE", "reason": "FUNDING_HISTORY_INCOMPLETE", **AUTHORITY}
    else:
        funding_events = []
    resolved = None
    exit_ts = None
    exit_candle_open_time = None
    bars_held = 0
    same_candle_collision = False
    exit_fill_type = None
    for index, bar in enumerate(bars, start=1):
        stop_touched = bar.low <= stop if direction == "LONG" else bar.high >= stop
        target_touched = bar.high >= target if direction == "LONG" else bar.low <= target
        resolved = _resolve(direction, stop, target, bar)
        if resolved:
            same_candle_collision = bool(stop_touched and target_touched)
            if resolved[0] == "STOP":
                stop_gap = ((direction == "LONG" and bar.open < stop)
                            or (direction == "SHORT" and bar.open > stop))
                exit_fill_type = "STOP_GAP" if stop_gap else "STOP_TOUCH"
            else:
                target_gap = ((direction == "LONG" and bar.open > target)
                              or (direction == "SHORT" and bar.open < target))
                exit_fill_type = "TARGET_GAP" if target_gap else "TARGET_TOUCH"
            exit_candle_open_time = bar.timestamp
            exit_ts, bars_held = bar.timestamp + timeframe_seconds, index
            break
    if resolved is None:
        if len(bars) < max_bars:
            return {"schema": SCHEMA, "event_id": event_id, "strategy_family_id": family_id,
                    "independence_group_id": candidate.get("independence_group_id", family_id),
                    "status": "CENSORED", "reason": "HORIZON_UNRESOLVED",
                    "bars_observed": len(bars), **AUTHORITY}
        outcome, exit_price = "TIMEOUT", bars[-1].close
        exit_fill_type = "TIMEOUT_CLOSE"
        same_candle_collision = False
        exit_candle_open_time = bars[-1].timestamp
        exit_ts, bars_held = bars[-1].timestamp + timeframe_seconds, max_bars
    else:
        outcome, exit_price = resolved
    signed_move = exit_price - entry if direction == "LONG" else entry - exit_price
    gross_pnl = signed_move * quantity
    entry_notional, exit_notional = entry * quantity, exit_price * quantity
    fee_cost = (entry_notional + exit_notional) * fee_bps / 10000.0
    slippage_cost = (entry_notional + exit_notional) * slip_bps / 10000.0
    conversion_cost = (entry_notional + exit_notional) * conversion_bps / 10000.0
    funding_cost = 0.0
    for event in funding_events:
        ts = int(event["timestamp"])
        rate = float(event["rate"])
        if not math.isfinite(rate):
            raise ValueError("invalid_funding_rate")
        if entry_ts < ts <= exit_ts:
            # Positive funding: longs pay, shorts receive. Negative funding reverses it.
            direction_sign = 1.0 if direction == "LONG" else -1.0
            funding_cost += entry_notional * rate * direction_sign
    total_cost = fee_cost + slippage_cost + conversion_cost + funding_cost
    risk_notional = risk * quantity
    net_pnl = gross_pnl - total_cost
    return {
        "schema": SCHEMA, "event_id": event_id, "candidate_event_id": event_id,
        "strategy_family_id": family_id,
        "independence_group_id": candidate.get("independence_group_id", family_id),
        "strategy_variant_id": candidate.get("strategy_variant_id"),
        "strategy_family_version": candidate.get("strategy_family_version"),
        "market_regime": candidate.get("market_regime"),
        "symbol": candidate.get("symbol", "BTC_USDT"), "timeframe": candidate.get("timeframe", "15m"),
        "status": "RESOLVED", "outcome": outcome, "direction": direction,
        "entry_timestamp": entry_ts, "exit_timestamp": exit_ts,
        "exit_candle_open_time": exit_candle_open_time,
        "entry_price": entry, "exit_price": exit_price,
        "quantity": quantity, "gross_pnl_quote": gross_pnl,
        "fee_cost_quote": fee_cost, "slippage_cost_quote": slippage_cost,
        "conversion_cost_quote": conversion_cost, "funding_cost_quote": funding_cost,
        "total_cost_quote": total_cost, "net_pnl_quote": net_pnl,
        "gross_r": gross_pnl / risk_notional, "net_r": net_pnl / risk_notional,
        "bars_held": bars_held, "same_candle_collision_policy": "STOP_FIRST",
        "same_candle_tp_sl_collision": same_candle_collision,
        "exit_fill_type": exit_fill_type,
        "instrument_type": instrument,
        "execution_venue": costs.get("execution_venue"),
        "execution_market": costs.get("market"),
        "fee_rate_status": costs.get("fee_rate_status", "UNVERIFIED"),
        "slippage_status": costs.get("slippage_status", "UNVERIFIED"),
        "funding_model": costs.get("funding_model", "UNVERIFIED"),
        "cost_model_status": costs.get("cost_model_status", "UNVERIFIED"),
        "net_performance_eligible": bool(costs.get("net_performance_eligible", False)),
        "round_trip_cost_bps_ex_funding": 2.0 * (fee_bps + slip_bps + conversion_bps),
        **AUTHORITY,
    }


def evaluate_independent_cohort(
    candidates: Iterable[Mapping],
    candles_by_candidate: Mapping[str, Sequence[Mapping]],
    *,
    costs: Mapping,
    timeframe_seconds: int = 900,
    max_bars: int = 32,
) -> dict:
    """Deduplicate IDs and remove overlapping positions within each family.

    Returns the full audit trail; skipped overlaps are not silently discarded.
    Independence is per family/symbol stream, not a claim of statistical independence
    between correlated market regimes or different families.
    """
    def _signal_time(row):
        return int(row.get("entry_timestamp", row.get("candidate_time", row.get("input_15m_close_time", 0))))
    rows = sorted(candidates, key=lambda x: (_signal_time(x), str(x.get("candidate_event_id") or x.get("event_id") or "")))
    seen: set[str] = set()
    last_exit_by_family: dict[str, int] = {}
    scored, excluded = [], []
    for candidate in rows:
        event_id = candidate.get("candidate_event_id") or candidate.get("event_id")
        family = candidate.get("strategy_family_id")
        if not isinstance(event_id, str) or not event_id:
            excluded.append({"event_id": event_id, "reason": "MISSING_ID"})
            continue
        if event_id in seen:
            excluded.append({"event_id": event_id, "reason": "DUPLICATE_CANDIDATE_ID"})
            continue
        seen.add(event_id)
        if not isinstance(family, str) or not family:
            excluded.append({"event_id": event_id, "reason": "MISSING_FAMILY_ID"})
            continue
        signal_time = _signal_time(candidate)
        group_id = candidate.get("independence_group_id", family)
        previous_exit = last_exit_by_family.get(group_id)
        if previous_exit is not None and signal_time <= previous_exit:
            excluded.append({"event_id": event_id, "reason": "OVERLAPPING_POSITION_WITHIN_FAMILY"})
            continue
        bars = candles_by_candidate.get(event_id)
        if bars is None:
            scored.append({"event_id": event_id, "strategy_family_id": family, "status": "UNSCORABLE", "reason": "CANDLES_MISSING"})
            last_exit_by_family[group_id] = signal_time + (max_bars - 1) * timeframe_seconds
            continue
        if "entry_timestamp" in candidate:
            prepared = {"status": "READY", "candidate": candidate, "candles": bars,
                        "reference_entry": candidate.get("entry"), "entry_price": candidate.get("entry"),
                        "entry_semantics": "EXPLICIT_ENTRY_FILL"}
        else:
            prepared = prepare_next_open_candidate(candidate, bars, timeframe_seconds=timeframe_seconds, max_bars=max_bars)
        if prepared.get("status") != "READY":
            scored.append({"schema": SCHEMA, "event_id": event_id, "strategy_family_id": family,
                           "independence_group_id": group_id,
                           "strategy_variant_id": candidate.get("strategy_variant_id"),
                           "status": prepared.get("status"), "reason": prepared.get("reason"),
                           "entry_semantics": prepared.get("entry_semantics"), **AUTHORITY})
            if prepared.get("reason") in ("NEXT_OPEN_CANDLE_MISSING", "CANDLES_MISSING"):
                last_exit_by_family[group_id] = signal_time + (max_bars - 1) * timeframe_seconds
            continue
        result = evaluate_candidate(prepared["candidate"], prepared["candles"], costs=costs,
                                    timeframe_seconds=timeframe_seconds, max_bars=max_bars)
        result["reference_entry"] = prepared.get("reference_entry")
        result["entry_gap_pct"] = prepared.get("entry_gap_pct", 0.0)
        result["entry_semantics"] = prepared.get("entry_semantics")
        scored.append(result)
        if result.get("status") == "RESOLVED":
            last_exit_by_family[group_id] = int(result["exit_timestamp"])
        else:
            # Unknown or censored duration reserves the full maximum horizon.
            last_exit_by_family[group_id] = signal_time + (max_bars - 1) * timeframe_seconds
    counts: dict[str, int] = {}
    group_counts: dict[str, int] = {}
    for row in scored:
        family_id = row.get("strategy_family_id") or "UNKNOWN"
        group_id = row.get("independence_group_id") or family_id
        resolved = 1 if row.get("status") == "RESOLVED" else 0
        counts[family_id] = counts.get(family_id, 0) + resolved
        group_counts[group_id] = group_counts.get(group_id, 0) + resolved
    return {
        "schema": SCHEMA, "evaluated": scored, "excluded": excluded,
        "resolved_count_by_family": counts,
        "resolved_count_by_independence_group": group_counts,
        "minimum_independent_positions": 100,
        "target_window_utc": ["2021-01-01T00:00:00Z", "2026-01-01T00:00:00Z"],
        "authority": dict(AUTHORITY),
    }
