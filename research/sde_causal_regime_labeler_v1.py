"""Causal, research-only three-regime labels for closed OHLCV bars.

This module has no imports from production decision, Mother, Risk Gate, or execution
paths. It labels each bar using only the trailing window ending at that bar.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Mapping


SCHEMA = "hes.sde_causal_regime_label.v1"
VERSION = "SDE-REGIME-01-v1"
AUTHORITY = {
    "research_only": True,
    "decision_authority": False,
    "candidate_generation_authorized": False,
    "risk_gate_bypass": False,
    "execution_enabled": False,
    "orders_placed": False,
}

BULL = "BULL"
BEAR = "BEAR"
RANGE = "RANGE"
TRANSITION = "TRANSITION"
INSUFFICIENT = "INSUFFICIENT_DATA"


@dataclass(frozen=True)
class RegimeLabel:
    schema: str
    version: str
    open_time: int
    decision_time: int
    label: str
    window_bars: int
    net_return: float | None
    efficiency_ratio: float | None
    authority: Mapping[str, bool]


def _positive_finite(value: object, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"INVALID_{field.upper()}")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"INVALID_{field.upper()}") from None
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"INVALID_{field.upper()}")
    return result


def _normalize(rows: Iterable[Mapping], interval_seconds: int) -> list[tuple[int, float, float, float, float]]:
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or interval_seconds <= 0:
        raise ValueError("INVALID_INTERVAL_SECONDS")
    normalized = []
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
        o = _positive_finite(row.get("open"), "open")
        h = _positive_finite(row.get("high"), "high")
        low = _positive_finite(row.get("low"), "low")
        close = _positive_finite(row.get("close"), "close")
        if low > min(o, close) or h < max(o, close) or low > h:
            raise ValueError("INVALID_OHLC_GEOMETRY")
        normalized.append((timestamp, o, h, low, close))
        previous = timestamp
    return normalized


class CausalRegimeLabeler:
    """Frozen trailing-window classifier; no centered windows or future observations."""

    def __init__(
        self,
        *,
        window_bars: int = 96,
        interval_seconds: int = 900,
        bull_bear_return_threshold: float = 0.015,
        trend_efficiency_min: float = 0.35,
        range_return_max: float = 0.0075,
        range_efficiency_max: float = 0.25,
    ) -> None:
        if isinstance(window_bars, bool) or not isinstance(window_bars, int) or window_bars < 3:
            raise ValueError("INVALID_WINDOW_BARS")
        if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or interval_seconds <= 0:
            raise ValueError("INVALID_INTERVAL_SECONDS")
        thresholds = (
            bull_bear_return_threshold, trend_efficiency_min,
            range_return_max, range_efficiency_max,
        )
        if any(not math.isfinite(float(x)) or float(x) < 0 for x in thresholds):
            raise ValueError("INVALID_THRESHOLD")
        if bull_bear_return_threshold <= range_return_max:
            raise ValueError("TREND_THRESHOLD_MUST_EXCEED_RANGE_THRESHOLD")
        if trend_efficiency_min > 1 or range_efficiency_max > 1:
            raise ValueError("EFFICIENCY_THRESHOLD_OUT_OF_RANGE")
        if range_efficiency_max >= trend_efficiency_min:
            raise ValueError("RANGE_EFFICIENCY_MUST_BE_BELOW_TREND_EFFICIENCY")
        self.window_bars = window_bars
        self.interval_seconds = interval_seconds
        self.bull_bear_return_threshold = float(bull_bear_return_threshold)
        self.trend_efficiency_min = float(trend_efficiency_min)
        self.range_return_max = float(range_return_max)
        self.range_efficiency_max = float(range_efficiency_max)

    def label(self, rows: Iterable[Mapping]) -> list[RegimeLabel]:
        bars = _normalize(rows, self.interval_seconds)
        result = []
        for index, (timestamp, *_rest) in enumerate(bars):
            start = index - self.window_bars + 1
            if start < 0:
                result.append(RegimeLabel(
                    SCHEMA, VERSION, timestamp, timestamp + self.interval_seconds,
                    INSUFFICIENT, min(index + 1, self.window_bars), None, None, AUTHORITY,
                ))
                continue
            window = bars[start:index + 1]
            closes = [bar[4] for bar in window]
            net_return = closes[-1] / closes[0] - 1.0
            path_length = sum(abs(right - left) for left, right in zip(closes, closes[1:]))
            efficiency = abs(closes[-1] - closes[0]) / path_length if path_length > 0 else 0.0

            if net_return >= self.bull_bear_return_threshold and efficiency >= self.trend_efficiency_min:
                regime = BULL
            elif net_return <= -self.bull_bear_return_threshold and efficiency >= self.trend_efficiency_min:
                regime = BEAR
            elif abs(net_return) <= self.range_return_max and efficiency <= self.range_efficiency_max:
                regime = RANGE
            else:
                regime = TRANSITION

            result.append(RegimeLabel(
                SCHEMA, VERSION, timestamp, timestamp + self.interval_seconds,
                regime, self.window_bars, net_return, efficiency, AUTHORITY,
            ))
        return result
