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
            timestamp=int(row["timestamp"]),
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


def evaluate_candidate(
    candidate: Mapping,
    candle_rows: Sequence[Mapping],
    *,
    costs: Mapping,
    timeframe_seconds: int = 900,
    max_bars: int = 32,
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
    bars_held = 0
    for index, bar in enumerate(bars, start=1):
        resolved = _resolve(direction, stop, target, bar)
        if resolved:
            exit_ts, bars_held = bar.timestamp, index
            break
    if resolved is None:
        return {"schema": SCHEMA, "event_id": event_id, "strategy_family_id": family_id, "status": "CENSORED", "reason": "HORIZON_UNRESOLVED", "bars_observed": len(bars), **AUTHORITY}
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
        "strategy_family_id": family_id, "status": "RESOLVED",
        "outcome": outcome, "direction": direction, "entry_timestamp": entry_ts,
        "exit_timestamp": exit_ts, "entry_price": entry, "exit_price": exit_price,
        "quantity": quantity, "gross_pnl_quote": gross_pnl,
        "fee_cost_quote": fee_cost, "slippage_cost_quote": slippage_cost,
        "conversion_cost_quote": conversion_cost, "funding_cost_quote": funding_cost,
        "total_cost_quote": total_cost, "net_pnl_quote": net_pnl,
        "gross_r": gross_pnl / risk_notional, "net_r": net_pnl / risk_notional,
        "bars_held": bars_held, "same_candle_collision_policy": "STOP_FIRST",
        "instrument_type": instrument, **AUTHORITY,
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
    rows = sorted(candidates, key=lambda x: (int(x["entry_timestamp"]), str(x.get("candidate_event_id") or x.get("event_id") or "")))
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
        previous_exit = last_exit_by_family.get(family)
        if previous_exit is not None and int(candidate["entry_timestamp"]) <= previous_exit:
            excluded.append({"event_id": event_id, "reason": "OVERLAPPING_POSITION_WITHIN_FAMILY"})
            continue
        bars = candles_by_candidate.get(event_id)
        if bars is None:
            scored.append({"event_id": event_id, "strategy_family_id": family, "status": "UNSCORABLE", "reason": "CANDLES_MISSING"})
            last_exit_by_family[family] = int(candidate["entry_timestamp"]) + (max_bars - 1) * timeframe_seconds
            continue
        result = evaluate_candidate(candidate, bars, costs=costs, timeframe_seconds=timeframe_seconds, max_bars=max_bars)
        scored.append(result)
        if result.get("status") == "RESOLVED":
            last_exit_by_family[family] = int(result["exit_timestamp"])
        else:
            # Unknown or censored duration reserves the full maximum horizon.
            last_exit_by_family[family] = int(candidate["entry_timestamp"]) + (max_bars - 1) * timeframe_seconds
    counts: dict[str, int] = {}
    for row in scored:
        family = row.get("strategy_family_id") or next((c.get("strategy_family_id") for c in rows if (c.get("candidate_event_id") or c.get("event_id")) == row.get("event_id")), "UNKNOWN")
        counts[family] = counts.get(family, 0) + (1 if row.get("status") == "RESOLVED" else 0)
    return {
        "schema": SCHEMA, "evaluated": scored, "excluded": excluded,
        "resolved_count_by_family": counts,
        "minimum_independent_positions": 100,
        "target_window_utc": ["2021-01-01T00:00:00Z", "2026-01-01T00:00:00Z"],
        "authority": dict(AUTHORITY),
    }
