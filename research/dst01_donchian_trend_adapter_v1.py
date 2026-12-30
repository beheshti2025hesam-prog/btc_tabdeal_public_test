"""DST-01 frozen Donchian swing-trend adapter for the shared replay core.

This adapter contains no file access, exchange API, Mother, Risk Gate or execution
integration. The caller supplies one symbol's fully validated 4h rows and the
shared replay core owns immutable event-chain persistence.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

TIMEFRAME_SECONDS = 14_400
COST_SCENARIOS_BPS = (20.0, 32.0, 40.0, 50.0)
ADAPTER_ID = "dst01_donchian_trend_v1"


def _stamp(row: Mapping[str, Any]) -> int:
    value = row.get("open_time", row.get("timestamp"))
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("DST01_TIMESTAMP_INVALID")
    return value


def _number(row: Mapping[str, Any], key: str) -> float:
    value = row.get(key)
    if isinstance(value, bool):
        raise ValueError("DST01_OHLCV_INVALID")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError("DST01_OHLCV_INVALID") from None
    if not math.isfinite(result):
        raise ValueError("DST01_OHLCV_INVALID")
    return result


def _validate_rows(rows: Sequence[Mapping[str, Any]]) -> tuple[list[int], list[dict[str, float]]]:
    if len(rows) < 56:
        raise ValueError("DST01_DATASET_TOO_SHORT")
    symbol = rows[0].get("symbol")
    if not isinstance(symbol, str) or not symbol:
        raise ValueError("DST01_SYMBOL_REQUIRED")
    stamps: list[int] = []
    bars: list[dict[str, float]] = []
    previous = None
    for row in rows:
        if (row.get("source") != "gateio_public_spot" or row.get("symbol") != symbol
                or row.get("timeframe") != "4h" or row.get("closed") is not True):
            raise ValueError("DST01_DATA_SCOPE_OR_CLOSED_FLAG_MISMATCH")
        stamp = _stamp(row)
        if previous is not None and stamp - previous != TIMEFRAME_SECONDS:
            raise ValueError("DST01_GAP_DUPLICATE_OR_ORDER_FAILURE")
        values = {key: _number(row, key) for key in ("open", "high", "low", "close", "volume")}
        if (min(values["open"], values["high"], values["low"], values["close"]) <= 0
                or values["volume"] < 0
                or not (values["low"] <= min(values["open"], values["close"])
                        <= max(values["open"], values["close"]) <= values["high"])):
            raise ValueError("DST01_OHLCV_INVALID")
        stamps.append(stamp)
        bars.append(values)
        previous = stamp
    return stamps, bars


def _true_range(bar: Mapping[str, float], previous_close: float) -> float:
    return max(bar["high"] - bar["low"], abs(bar["high"] - previous_close),
               abs(bar["low"] - previous_close))


def _trade_id(hypothesis_id: str, symbol: str, signal_ts: int, entry_ts: int) -> str:
    payload = f"{hypothesis_id}|{symbol}|{signal_ts}|{entry_ts}".encode()
    return hashlib.sha256(payload).hexdigest()


def build_dst01_donchian_trend_v1_adapter(
    *, full_rows: Sequence[Mapping[str, Any]],
    cost_scenarios_bps: Sequence[float] = COST_SCENARIOS_BPS,
):
    """Build a deterministic callback for run_historical_replay.

    `full_rows` may include prior-split candles for indicator warm-up, but the
    callback only opens/resolves positions inside the supplied split. It never
    reads files and never requests or infers data outside the supplied sequence.
    """
    stamps, bars = _validate_rows(full_rows)
    symbol = str(full_rows[0]["symbol"])
    index_by_stamp = {stamp: index for index, stamp in enumerate(stamps)}
    scenarios = tuple(float(value) for value in cost_scenarios_bps)
    if (not scenarios or len(set(scenarios)) != len(scenarios)
            or any(not math.isfinite(value) or value < 0 for value in scenarios)):
        raise ValueError("DST01_COST_SCENARIO_INVALID")
    true_ranges: list[float | None] = [None]
    for index in range(1, len(bars)):
        true_ranges.append(_true_range(bars[index], bars[index - 1]["close"]))

    def adapter(selected: Sequence[Mapping[str, Any]], hypothesis: Mapping[str, Any], split):
        if hypothesis.get("adapter_id") != ADAPTER_ID:
            raise ValueError("DST01_ADAPTER_ID_MISMATCH")
        if hypothesis.get("definition") != {
            "entry": "DONCHIAN55_CLOSE_BREAKOUT_NEXT_OPEN",
            "stop": "FIXED_2X_SMA_TR20_FROM_ACTUAL_ENTRY",
            "exit": "OPPOSITE_DONCHIAN20_CLOSE_NEXT_OPEN",
            "collision": "STOP_FIRST_ADVERSE_GAP_OPEN",
            "position_policy": "ONE_POSITION_PER_SYMBOL_NO_PYRAMIDING",
        }:
            raise ValueError("DST01_FROZEN_DEFINITION_MISMATCH")
        split_stamps = [_stamp(row) for row in selected]
        if not split_stamps or any(stamp not in index_by_stamp for stamp in split_stamps):
            raise ValueError("DST01_SELECTED_ROWS_NOT_IN_SOURCE")
        if any(b - a != TIMEFRAME_SECONDS for a, b in zip(split_stamps, split_stamps[1:])):
            raise ValueError("DST01_SPLIT_ROWS_NOT_CONTIGUOUS")
        split_end = int(split.end_open_time_exclusive)
        events: list[dict[str, Any]] = []
        cursor = 0

        def emit(event_type: str, event_time: int, **payload: Any) -> None:
            events.append({"event_type": event_type, "event_time": event_time,
                           "split_id": split.split_id, **payload})

        while cursor < len(split_stamps):
            signal_ts = split_stamps[cursor]
            index = index_by_stamp[signal_ts]
            if index < 55 or any(value is None for value in true_ranges[index - 19:index + 1]):
                emit("DATA_EXCLUDED", signal_ts, reason_code="INSUFFICIENT_FROZEN_LOOKBACK")
                cursor += 1
                continue
            prior55 = bars[index - 55:index]
            upper55 = max(bar["high"] for bar in prior55)
            lower55 = min(bar["low"] for bar in prior55)
            close = bars[index]["close"]
            direction = "LONG" if close > upper55 else "SHORT" if close < lower55 else None
            if direction is None:
                emit("NO_TRADE", signal_ts, reason_code="NO_DONCHIAN55_CLOSE_BREAKOUT")
                cursor += 1
                continue
            atr20 = sum(float(value) for value in true_ranges[index - 19:index + 1]) / 20.0
            risk = 2.0 * atr20
            entry_index = index + 1
            expected_entry_ts = signal_ts + TIMEFRAME_SECONDS
            trade_id = _trade_id(str(hypothesis.get("hypothesis_id", "DST01")), symbol,
                                 signal_ts, expected_entry_ts)
            emit("CANDIDATE", signal_ts, trade_id=trade_id, symbol=symbol, direction=direction,
                 signal_close_time=expected_entry_ts, donchian55_upper=upper55,
                 donchian55_lower=lower55, atr20=atr20, expected_entry_time=expected_entry_ts,
                 initial_risk=risk)
            if not math.isfinite(risk) or risk <= 0:
                emit("REJECTED", signal_ts, reason_code="INVALID_INITIAL_RISK",
                     trade_id=trade_id, direction=direction)
                cursor += 1
                continue
            if (entry_index >= len(bars) or stamps[entry_index] != expected_entry_ts
                    or stamps[entry_index] >= split_end):
                emit("REJECTED", signal_ts, reason_code="NEXT_OPEN_OUTSIDE_SPLIT",
                     trade_id=trade_id, direction=direction, atr20=atr20)
                cursor += 1
                continue
            entry_ts = stamps[entry_index]
            entry = bars[entry_index]["open"]
            stop = entry - risk if direction == "LONG" else entry + risk
            emit("ENTRY", entry_ts, trade_id=trade_id, symbol=symbol, direction=direction,
                 entry_time=entry_ts, entry_price=entry, initial_risk=risk, stop_price=stop)

            exit_index = None
            exit_price = None
            exit_reason = None
            censor_reason = None
            j = entry_index
            while j < len(stamps) and stamps[j] < split_end:
                bar = bars[j]
                if j > entry_index:
                    emit("WINDOW_EVALUATED", stamps[j], trade_id=trade_id,
                         reason_code="POSITION_ALREADY_OPEN", symbol=symbol)
                stop_hit = bar["low"] <= stop if direction == "LONG" else bar["high"] >= stop
                if stop_hit:
                    if direction == "LONG":
                        exit_price = bar["open"] if bar["open"] < stop else stop
                    else:
                        exit_price = bar["open"] if bar["open"] > stop else stop
                    exit_index, exit_reason = j, "STOP"
                    break
                if j >= 20:
                    prior20 = bars[j - 20:j]
                    exit_level = (min(item["low"] for item in prior20) if direction == "LONG"
                                  else max(item["high"] for item in prior20))
                    channel_exit = (bar["close"] < exit_level if direction == "LONG"
                                    else bar["close"] > exit_level)
                    if channel_exit:
                        next_index = j + 1
                        if (next_index >= len(stamps) or stamps[next_index] != stamps[j] + TIMEFRAME_SECONDS
                                or stamps[next_index] >= split_end):
                            censor_reason = "DONCHIAN20_EXIT_NEXT_OPEN_OUTSIDE_SPLIT"
                            break
                        exit_index = next_index
                        exit_price = bars[next_index]["open"]
                        exit_reason = "DONCHIAN20_EXIT"
                        break
                j += 1

            if exit_index is None or exit_price is None:
                last_index = index_by_stamp[split_stamps[-1]]
                last_ts = stamps[last_index]
                emit("CENSORED", last_ts, trade_id=trade_id, symbol=symbol,
                     direction=direction, entry_time=entry_ts, entry_price=entry,
                     stop_price=stop, censor_reason=censor_reason or "SPLIT_END_POSITION_OPEN")
                cursor = next((k for k, stamp in enumerate(split_stamps) if stamp > last_ts), len(split_stamps))
                continue

            exit_ts = stamps[exit_index]
            pnl = (exit_price - entry) * (1.0 if direction == "LONG" else -1.0)
            gross_r = pnl / risk
            net_by_cost = {str(int(cost)): gross_r - (cost / 10_000.0) * entry / risk
                           for cost in scenarios}
            emit("RESOLVED", exit_ts, trade_id=trade_id, symbol=symbol, direction=direction,
                 signal_time=signal_ts, entry_time=entry_ts, entry_price=entry,
                 exit_open_time=exit_ts, exit_time=exit_ts + TIMEFRAME_SECONDS,
                 exit_price=exit_price, exit_reason=exit_reason, initial_risk=risk,
                 gross_r=gross_r, net_r_by_cost_bps=net_by_cost,
                 cost_status="UNVERIFIED_STRESS_ASSUMPTION")
            cursor = next((k for k, stamp in enumerate(split_stamps) if stamp > exit_ts), len(split_stamps))

        events.sort(key=lambda item: (item["event_time"],
                                     {"CANDIDATE": 0, "ENTRY": 1, "WINDOW_EVALUATED": 2,
                                      "NO_TRADE": 3, "DATA_EXCLUDED": 3, "REJECTED": 3,
                                      "CENSORED": 4, "RESOLVED": 5}.get(item["event_type"], 9)))
        return events

    return adapter
