"""Opaque trade-sequence handling for read-only forward observations.

Tabdeal does not guarantee trade.sequence uniqueness, ordering, contiguity,
or continuity across reconnects. This module never deduplicates, reorders,
or declares gaps based on that field.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

@dataclass(frozen=True)
class SequenceEvent:
    sequence: Any
    status: str
    reason: str | None = None
    diagnostic: dict[str, Any] | None = field(default=None, compare=False)

class SequenceIntegrityV1:
    """Bounded pass-through; sequence values are opaque metadata only."""
    def __init__(self, *, max_records: int = 100_000) -> None:
        if max_records <= 0:
            raise ValueError("max_records must be positive")
        self.max_records = max_records
        self.records_seen = 0

    def observe(self, record: dict[str, Any]) -> SequenceEvent:
        if not isinstance(record, dict):
            raise ValueError("record must be an object")
        sequence = record.get("sequence")
        if self.records_seen >= self.max_records:
            return SequenceEvent(sequence, "REJECT_STREAM", "OBSERVATION_STATE_BOUND_EXCEEDED", {"max_records": self.max_records})
        self.records_seen += 1
        return SequenceEvent(sequence, "ACCEPTED")

    def reset_for_reconnect(self) -> None:
        """Reset only the per-connection bound; never infer continuity."""
        self.records_seen = 0
