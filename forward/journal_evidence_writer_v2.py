"""Append-only persistence adapter for Journal Evidence Contract V2.

Reuses the repository's canonical locked/fsync JSONL primitive while writing
only to the caller-supplied V2 journal path. It never opens or migrates V1 data.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .forward_journal_v1 import ForwardJournalV1
from .sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records
from .journal_evidence_contract_v2 import canonical_record_sha256
from .journal_evidence_contract_v2 import (
    validate_candidate_record,
    validate_no_trade_record,
    validate_outcome_record,
)


class JournalEvidenceWriterV2:
    """Persist validated V2 events in a separate append-only JSONL stream."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._journal = ForwardJournalV1(self.path)

    def append_candidate(self, record: Mapping[str, Any]) -> bool:
        """Validate and append a contemporaneous Candidate event."""
        validate_candidate_record(record)
        return self._journal.append_event(record)

    def append_no_trade(self, record: Mapping[str, Any]) -> bool:
        """Validate and append a standalone Mother NO_TRADE decision."""
        validate_no_trade_record(record)
        return self._journal.append_event(record)

    def append_outcome(
        self,
        record: Mapping[str, Any],
        *,
        candidate_record: Mapping[str, Any],
    ) -> bool:
        """Append one final Outcome event bound to its exact Candidate payload."""
        validate_outcome_record(record, candidate_record=candidate_record)
        if not self.path.exists() and not has_sealed_segments(self.path):
            raise ValueError("OUTCOME:CANDIDATE_NOT_APPENDED")
        persisted = read_jsonl_records(self.path)
        matching = [
            row for row in persisted
            if row.get("event_type") == "CANDIDATE"
            and row.get("event_id") == record["candidate_event_id"]
        ]
        if len(matching) != 1 or canonical_record_sha256(matching[0]) != canonical_record_sha256(candidate_record):
            raise ValueError("OUTCOME:PERSISTED_CANDIDATE_NOT_FOUND_OR_MUTATED")
        expected_event_id = f"outcome-v2:{record['candidate_event_id']}"
        if record["event_id"] != expected_event_id:
            raise ValueError("OUTCOME:DETERMINISTIC_EVENT_ID_REQUIRED")
        return self._journal.append_event(record)
