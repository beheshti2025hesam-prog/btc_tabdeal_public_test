"""Forward-only market structure measurement primitives.

This module intentionally does not generate trading signals.
It exposes deterministic swing/structure records from already normalized
15-minute candles. Any production swing confirmation policy must be supplied
explicitly as a versioned policy; this reference layer does not invent one.
"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence
from datetime import datetime
from .candle_normalizer_v1 import Candle15m

Regime = Literal["UPTREND","DOWNTREND","RANGE","UNKNOWN"]
StructureLabel = Literal["HH","HL","LH","LL"]

@dataclass(frozen=True)
class SwingPoint:
    kind: Literal["SWING_HIGH","SWING_LOW"]
    price: Decimal
    candle_time: object
    sequence: int
    causally_confirmed_at: datetime | None = None

@dataclass(frozen=True)
class StructureEvent:
    event: StructureLabel | Literal["BOS","CHOCH"] | None
    direction: Literal["BULLISH","BEARISH","NONE"]
    observed_at: object
    reference_candle_time: object
    reference_price: Decimal
    reason: str
    causally_confirmed_at: datetime | None = None

@dataclass(frozen=True)
class StructureSnapshot:
    observed_at: object
    regime: Regime
    last_high: SwingPoint | None
    last_low: SwingPoint | None
    labels: tuple[StructureLabel, ...]
    events: tuple[StructureEvent, ...]

def classify_swing_labels(previous: Sequence[SwingPoint], current: SwingPoint) -> tuple[StructureLabel, ...]:
    same = [x for x in previous if x.kind == current.kind]
    if not same:
        return ()
    prior = same[-1]
    if current.kind == "SWING_HIGH":
        return ("HH",) if current.price > prior.price else ("LH",)
    return ("HL",) if current.price > prior.price else ("LL",)

def infer_regime(labels: Sequence[StructureLabel]) -> Regime:
    labels = tuple(labels)
    if len(labels) < 2:
        return "UNKNOWN"
    recent = labels[-4:]
    if "HH" in recent and "HL" in recent and "LL" not in recent:
        return "UPTREND"
    if "LL" in recent and "LH" in recent and "HH" not in recent:
        return "DOWNTREND"
    if ("HH" in recent and "LL" in recent) or len(set(recent)) == 1:
        return "RANGE"
    return "UNKNOWN"

def _assert_not_future(observed_at: datetime, value: object, field: str) -> None:
    if not isinstance(observed_at, datetime):
        raise TypeError("observed_at must be a datetime")
    if not isinstance(value, datetime):
        raise TypeError(f"{field} must be a datetime")
    if observed_at.tzinfo is None or value.tzinfo is None:
        raise ValueError("observed_at and structure timestamps must be timezone-aware")
    if value > observed_at:
        raise ValueError(f"{field} is after observed_at")


def build_snapshot(
    observed_at,
    swings: Sequence[SwingPoint],
    labels: Sequence[StructureLabel],
    events: Sequence[StructureEvent],
) -> StructureSnapshot:
    if not isinstance(observed_at, datetime):
        raise TypeError("observed_at must be a datetime")
    if observed_at.tzinfo is None:
        raise ValueError("observed_at must be timezone-aware")

    for swing in swings:
        _assert_not_future(observed_at, swing.candle_time, "swing.candle_time")
        if swing.causally_confirmed_at is not None:
            _assert_not_future(observed_at, swing.causally_confirmed_at, "swing.causally_confirmed_at")
            _assert_not_future(swing.causally_confirmed_at, swing.candle_time, "swing.candle_time")
    for event in events:
        _assert_not_future(observed_at, event.observed_at, "event.observed_at")
        _assert_not_future(observed_at, event.reference_candle_time, "event.reference_candle_time")
        if event.causally_confirmed_at is not None:
            _assert_not_future(observed_at, event.causally_confirmed_at, "event.causally_confirmed_at")
            _assert_not_future(event.causally_confirmed_at, event.reference_candle_time, "event.reference_candle_time")

    highs = [x for x in swings if x.kind == "SWING_HIGH"]
    lows = [x for x in swings if x.kind == "SWING_LOW"]
    return StructureSnapshot(
        observed_at=observed_at,
        regime=infer_regime(labels),
        last_high=highs[-1] if highs else None,
        last_low=lows[-1] if lows else None,
        labels=tuple(labels),
        events=tuple(events),
    )
