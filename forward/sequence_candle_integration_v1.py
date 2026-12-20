"""Fail-closed boundary: opaque trade.sequence cannot authorize candle ordering."""
from __future__ import annotations
from datetime import datetime
from typing import Any, Iterable
from .candle_normalizer_v1 import Candle15m, IntervalGap
from .sequence_integrity_v1 import SequenceEvent

class SequenceCandleResult:
    def __init__(self, candles: tuple[Candle15m, ...], gaps: tuple[IntervalGap, ...], events: tuple[SequenceEvent, ...]) -> None:
        self.candles = candles
        self.gaps = gaps
        self.events = events

    @property
    def safe_for_decision(self) -> bool:
        return False

class SequenceAwareCandleIngestionV1:
    """Deprecated for Tabdeal trades until an authoritative ordering contract exists.

    Raw trade events must be journaled independently. Do not construct OHLC
    candles by sorting, deduplicating, or identifying trades with trade.sequence.
    Use authoritative exchange OHLCV candles for market-state decisions.
    """
    def __init__(self, *, max_sequence_records: int = 100_000) -> None:
        if max_sequence_records <= 0:
            raise ValueError("max_sequence_records must be positive")
        self.max_sequence_records = max_sequence_records

    def ingest(self, records: Iterable[dict[str, Any]], *, as_of: datetime) -> SequenceCandleResult:
        # Consume only enough to establish that input exists; never aggregate it.
        iterator = iter(records)
        try:
            first = next(iterator)
        except StopIteration:
            return SequenceCandleResult((), (), ())
        event = SequenceEvent(
            first.get("sequence") if isinstance(first, dict) else None,
            "REJECT_STREAM",
            "OPAQUE_SEQUENCE_UNSUPPORTED_FOR_CANDLE_AGGREGATION",
            {"reason": "exchange does not guarantee trade identity or ordering"},
        )
        return SequenceCandleResult((), (), (event,))
