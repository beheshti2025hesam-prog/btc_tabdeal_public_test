"""IMR-01: independent robust-centre mean-reversion research engine.

This engine is isolated from Range v2, H3-FA, Bollinger-band reversion,
Mother, Confirmation, Risk Gate, Paper, and all execution paths. It uses
closed OHLC candles only; no quote-volume or VWAP assumptions are made.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from statistics import median
from typing import Any, Mapping, Sequence

FAMILY_ID = "independent_mean_reversion"
FAMILY_VERSION = "hes-imr-01-robust-centre-reversion-v1.0.0-research"
HYPOTHESIS_ID = "IMR-01"
SOURCE = "gateio_public_spot_archive"
SYMBOL = "BTC_USDT"
TIMEFRAME = "1h"
BAR_SECONDS = 3600
WINDOW_BARS = 48
EXTREME_Z = 2.5
REENTRY_Z = 1.5
MAD_SCALE = 1.4826
ATR_SCALE_FLOOR = 0.25
STOP_BUFFER_ATR = 0.25
MAX_HOLDING_BARS = 24
COST_GRID_BPS = (5, 10, 15, 30)
MIN_RESOLVED_EVENTS = 100


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def _sha(value: Any) -> str:
    return sha256(_canonical(value)).hexdigest()


@dataclass(frozen=True)
class IMRBar:
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "IMRBar":
        if not isinstance(row, Mapping) or row.get("closed") is not True:
            raise ValueError("IMR_REQUIRES_CLOSED_CANDLES")
        if row.get("source") not in (SOURCE, "gateio_public_spot"):
            raise ValueError("IMR_SOURCE_IDENTITY_MISMATCH")
        if row.get("symbol") != SYMBOL or row.get("timeframe") != TIMEFRAME:
            raise ValueError("IMR_MARKET_IDENTITY_MISMATCH")
        try:
            values = {
                "timestamp": int(row["open_time"] if "open_time" in row else row["timestamp"]),
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row["volume"]),
            }
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("IMR_CANDLE_FIELDS_INVALID") from exc
        if not all(math.isfinite(v) for v in values.values()):
            raise ValueError("IMR_CANDLE_NON_FINITE")
        if min(values[k] for k in ("open", "high", "low", "close")) <= 0 or values["volume"] < 0:
            raise ValueError("IMR_CANDLE_NON_POSITIVE_PRICE_OR_VOLUME")
        if values["high"] < max(values["open"], values["close"], values["low"]):
            raise ValueError("IMR_CANDLE_HIGH_GEOMETRY_INVALID")
        if values["low"] > min(values["open"], values["close"], values["high"]):
            raise ValueError("IMR_CANDLE_LOW_GEOMETRY_INVALID")
        if values["timestamp"] < 0 or values["timestamp"] % BAR_SECONDS:
            raise ValueError("IMR_CANDLE_TIMESTAMP_ALIGNMENT_INVALID")
        if "close_time" in row and int(row["close_time"]) != values["timestamp"] + BAR_SECONDS:
            raise ValueError("IMR_CANDLE_CLOSE_TIME_INVALID")
        return cls(**values)


def validate_bars(rows: Sequence[Mapping[str, Any] | IMRBar]) -> list[IMRBar]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise ValueError("IMR_ROWS_MUST_BE_SEQUENCE")
    bars = [row if isinstance(row, IMRBar) else IMRBar.from_mapping(row) for row in rows]
    if len(bars) < WINDOW_BARS + 3:
        raise ValueError("IMR_INSUFFICIENT_CLOSED_CANDLES")
    for i in range(1, len(bars)):
        if bars[i].timestamp <= bars[i-1].timestamp:
            raise ValueError("IMR_CANDLE_ORDER_OR_DUPLICATE")
        if bars[i].timestamp - bars[i-1].timestamp != BAR_SECONDS:
            raise ValueError("IMR_CANDLE_INTERVAL_GAP")
    return bars


def _atr(bars: Sequence[IMRBar], end_exclusive: int, period: int = 14) -> float | None:
    start = max(1, end_exclusive - period)
    if end_exclusive - start < period:
        return None
    tr = []
    for i in range(start, end_exclusive):
        cur, prev = bars[i], bars[i-1]
        tr.append(max(cur.high-cur.low, abs(cur.high-prev.close), abs(cur.low-prev.close)))
    value = sum(tr) / len(tr)
    return value if math.isfinite(value) and value > 0 else None


def _centre_scale(prior_closes: Sequence[float], atr: float) -> tuple[float, float]:
    centre = float(median(prior_closes))
    mad = float(median([abs(value-centre) for value in prior_closes]))
    robust_scale = MAD_SCALE * mad
    scale = max(robust_scale, ATR_SCALE_FLOOR * atr)
    if not math.isfinite(centre) or not math.isfinite(scale) or scale <= 0:
        raise ValueError("IMR_ROBUST_SCALE_INVALID")
    return centre, scale


def _snapshot_hash(bars: Sequence[IMRBar], index: int) -> str:
    window = bars[max(0, index-WINDOW_BARS-1):index+1]
    return _sha([asdict(bar) for bar in window])


def _zscore(bars: Sequence[IMRBar], index: int) -> tuple[float, float, float, float]:
    if index < WINDOW_BARS:
        raise ValueError("IMR_WINDOW_NOT_READY")
    prior = bars[index-WINDOW_BARS:index]
    atr = _atr(bars, index)
    if atr is None:
        raise ValueError("IMR_ATR_NOT_READY")
    centre, scale = _centre_scale([bar.close for bar in prior], atr)
    return (bars[index].close-centre)/scale, centre, scale, atr


def _replay(bars: Sequence[IMRBar], signal_index: int, direction: str,
            stop: float, target: float) -> dict[str, Any]:
    entry_index = signal_index + 1
    if entry_index >= len(bars):
        return {"status": "CENSORED_NO_NEXT_BAR", "entry_index": None, "exit_index": None,
                "entry": None, "exit": None, "gross_pnl": None, "gross_r": None,
                "cost_sensitivity": {str(bps): None for bps in COST_GRID_BPS}}
    entry = bars[entry_index].open
    valid = (stop < entry < target) if direction == "LONG" else (target < entry < stop)
    if not valid:
        return {"status": "REJECTED_NEXT_OPEN_GEOMETRY", "entry_index": entry_index,
                "exit_index": None, "entry": entry, "exit": None, "gross_pnl": None,
                "gross_r": None, "cost_sensitivity": {str(bps): None for bps in COST_GRID_BPS}}
    risk = abs(entry-stop)
    last_allowed = entry_index + MAX_HOLDING_BARS - 1
    scan_end = min(last_allowed, len(bars)-1)
    for j in range(entry_index, scan_end+1):
        bar = bars[j]
        if direction == "LONG":
            stop_hit, target_hit = bar.low <= stop, bar.high >= target
            if stop_hit:
                exit_price = min(bar.open, stop) if bar.open < stop else stop
                status = "STOP"
            elif target_hit:
                exit_price, status = target, "TARGET"
            else:
                continue
            signed_pnl = exit_price-entry
        else:
            stop_hit, target_hit = bar.high >= stop, bar.low <= target
            if stop_hit:
                exit_price = max(bar.open, stop) if bar.open > stop else stop
                status = "STOP"
            elif target_hit:
                exit_price, status = target, "TARGET"
            else:
                continue
            signed_pnl = entry-exit_price
        gross_r = signed_pnl/risk
        costs = {}
        for bps in COST_GRID_BPS:
            cost = entry * (bps/10000.0)
            costs[str(bps)] = round((signed_pnl-cost)/(risk+cost), 8)
        return {"status": status, "entry_index": entry_index, "exit_index": j,
                "entry": entry, "exit": exit_price, "gross_pnl": round(signed_pnl, 8),
                "gross_r": round(gross_r, 8), "cost_sensitivity": costs,
                "stop_first_ambiguity": True}
    if last_allowed >= len(bars):
        return {"status": "CENSORED_END_OF_DATA", "entry_index": entry_index,
                "exit_index": len(bars)-1, "entry": entry, "exit": bars[-1].close,
                "gross_pnl": None, "gross_r": None,
                "cost_sensitivity": {str(bps): None for bps in COST_GRID_BPS}}
    bar = bars[last_allowed]
    signed_pnl = (bar.close-entry) if direction == "LONG" else (entry-bar.close)
    costs = {}
    for bps in COST_GRID_BPS:
        cost = entry*(bps/10000.0)
        costs[str(bps)] = round((signed_pnl-cost)/(risk+cost), 8)
    return {"status": "TIME_EXIT", "entry_index": entry_index,
            "exit_index": last_allowed, "entry": entry, "exit": bar.close,
            "gross_pnl": round(signed_pnl, 8), "gross_r": round(signed_pnl/risk, 8),
            "cost_sensitivity": costs, "stop_first_ambiguity": True}


def _metrics(records: list[dict[str, Any]], bps: int) -> dict[str, Any]:
    resolved = [row for row in records if row.get("outcome", {}).get("status") in ("STOP", "TARGET", "TIME_EXIT")]
    values = [float(row["outcome"]["cost_sensitivity"][str(bps)]) for row in resolved]
    if not values:
        return {"resolved_events": 0, "mean_net_r": None, "median_net_r": None,
                "win_rate_pct": None, "total_net_r": 0.0, "profit_factor": None,
                "max_drawdown_r": 0.0}
    gains = sum(x for x in values if x > 0)
    losses = -sum(x for x in values if x < 0)
    equity = peak = 0.0
    max_dd = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak-equity)
    return {"resolved_events": len(values), "mean_net_r": round(sum(values)/len(values), 8),
            "median_net_r": round(float(median(values)), 8),
            "win_rate_pct": round(100*sum(x > 0 for x in values)/len(values), 4),
            "total_net_r": round(sum(values), 8),
            "profit_factor": round(gains/losses, 8) if losses > 0 else (None if gains == 0 else "INF"),
            "max_drawdown_r": round(max_dd, 8)}


def run_imr01(rows: Sequence[Mapping[str, Any] | IMRBar]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bars = validate_bars(rows)
    config = {"window_bars": WINDOW_BARS, "extreme_z": EXTREME_Z, "reentry_z": REENTRY_Z,
              "mad_scale": MAD_SCALE, "atr_scale_floor": ATR_SCALE_FLOOR,
              "stop_buffer_atr": STOP_BUFFER_ATR, "max_holding_bars": MAX_HOLDING_BARS,
              "cost_grid_bps_round_trip": list(COST_GRID_BPS)}
    config_hash = _sha(config)
    decisions: list[dict[str, Any]] = []
    blocked_until = -1
    for i, current in enumerate(bars):
        snapshot_hash = _snapshot_hash(bars, i)
        event_id = "IMR01-" + _sha({"family_version": FAMILY_VERSION, "timestamp": current.timestamp,
                                    "snapshot_sha256": snapshot_hash, "config_sha256": config_hash})[:24]
        base = {"schema": "hes_imr_01_journal_event_v1", "event_id": event_id,
                "family_id": FAMILY_ID, "family_version": FAMILY_VERSION,
                "hypothesis_id": HYPOTHESIS_ID, "source": SOURCE, "symbol": SYMBOL,
                "timeframe": TIMEFRAME, "observed_at": datetime.fromtimestamp(current.timestamp+BAR_SECONDS, timezone.utc).isoformat(),
                "signal_open_time": current.timestamp, "snapshot_sha256": snapshot_hash,
                "config_sha256": config_hash, "research_only": True,
                "candidate_generation_authorized": False, "mother_selection_eligible": False,
                "confirmation_approved": False, "risk_approved": False,
                "execution_enabled": False, "orders_placed": False,
                "quote_volume_used": False, "vwap_used": False, "cost_model_verified": False}
        if i < WINDOW_BARS+1:
            decisions.append({**base, "decision": "NO_TRADE", "reason_codes": ["INSUFFICIENT_HISTORY"],
                              "candidate": None, "outcome": None})
            continue
        if i <= blocked_until:
            decisions.append({**base, "decision": "NO_TRADE", "reason_codes": ["NON_OVERLAPPING_EVENT_LOCK"],
                              "candidate": None, "outcome": None})
            continue
        try:
            previous_z, _, _, _ = _zscore(bars, i-1)
            current_z, centre, scale, atr = _zscore(bars, i)
        except ValueError as exc:
            decisions.append({**base, "decision": "NO_TRADE", "reason_codes": [str(exc)],
                              "candidate": None, "outcome": None})
            continue
        direction = "LONG" if previous_z <= -EXTREME_Z and current_z >= -REENTRY_Z else (
                    "SHORT" if previous_z >= EXTREME_Z and current_z <= REENTRY_Z else None)
        if direction is None:
            decisions.append({**base, "decision": "NO_TRADE", "reason_codes": ["NO_ROBUST_CENTRE_REENTRY"],
                              "candidate": None, "outcome": None,
                              "diagnostics": {"previous_z": round(previous_z, 6), "current_z": round(current_z, 6),
                                              "centre": round(centre, 8), "scale": round(scale, 8)}})
            continue
        event_extreme = min(bars[i-1].low, current.low) if direction == "LONG" else max(bars[i-1].high, current.high)
        stop = event_extreme - STOP_BUFFER_ATR*atr if direction == "LONG" else event_extreme + STOP_BUFFER_ATR*atr
        target = centre
        outcome = _replay(bars, i, direction, stop, target)
        candidate = {"direction": direction, "previous_z": round(previous_z, 8),
                     "reentry_z": round(current_z, 8), "robust_centre": round(centre, 8),
                     "robust_scale": round(scale, 8), "atr_14": round(atr, 8),
                     "event_extreme": round(event_extreme, 8), "entry_method": "NEXT_CONTIGUOUS_1H_OPEN",
                     "stop_loss": round(stop, 8), "take_profit": round(target, 8),
                     "outcome_horizon_bars": MAX_HOLDING_BARS}
        decisions.append({**base, "decision": "CANDIDATE_"+direction,
                          "reason_codes": ["ROBUST_CENTRE_EXTREME_REENTRY"],
                          "candidate": candidate, "outcome": outcome,
                          "diagnostics": {"previous_z": round(previous_z, 6), "current_z": round(current_z, 6)}})
        if outcome.get("exit_index") is not None:
            blocked_until = int(outcome["exit_index"])
    candidates = [row for row in decisions if row["decision"].startswith("CANDIDATE_")]
    metrics = {str(bps): _metrics(candidates, bps) for bps in COST_GRID_BPS}
    resolved_15 = metrics["15"]["resolved_events"]
    mean_15 = metrics["15"]["mean_net_r"]
    if resolved_15 < MIN_RESOLVED_EVENTS:
        gate = "INSUFFICIENT_DEVELOPMENT_EVENTS"
    elif mean_15 is None or mean_15 <= 0:
        gate = "DEVELOPMENT_EDGE_NOT_DEMONSTRATED"
    else:
        gate = "DEVELOPMENT_GATE_PASSED_PENDING_VALIDATION"
    report = {"schema": "hes_imr_01_development_report_v1", "hypothesis_id": HYPOTHESIS_ID,
              "family_version": FAMILY_VERSION, "source": SOURCE, "symbol": SYMBOL,
              "timeframe": TIMEFRAME, "input_candles": len(bars),
              "eligible_decision_events": len(decisions), "candidate_events": len(candidates),
              "no_trade_events": len(decisions)-len(candidates),
              "resolved_events_15bp": resolved_15, "cost_sensitivity": metrics,
              "minimum_resolved_events": MIN_RESOLVED_EVENTS, "development_gate": gate,
              "validation_run": False, "prospective_holdout_started": False,
              "quote_volume_used": False, "vwap_used": False,
              "candidate_generation_authorized": False, "mother_selection_eligible": False,
              "execution_enabled": False, "orders_placed": False,
              "config": config, "config_sha256": config_hash,
              "input_snapshot_sha256": _sha([asdict(bar) for bar in bars]),
              "limitations": ["Gate.io archive does not provide quote volume in this dataset; engine uses OHLC only.",
                              "5/10/15/30 bp are cost stress assumptions, not verified execution costs.",
                              "Development data only; no Validation or prospective holdout result is claimed."]}
    return decisions, report
