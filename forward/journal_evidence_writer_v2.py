"""Append-only persistence adapter for Journal Evidence Contract V2.

Reuses the repository's canonical locked/fsync JSONL primitive while writing
only to the caller-supplied V2 journal path. It never opens or migrates V1 data.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .forward_journal_v1 import ForwardJournalV1
from .sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records
from .journal_evidence_contract_v2 import canonical_record_sha256
from .journal_evidence_contract_v2 import (
    validate_candidate_record,
    validate_no_trade_record,
    validate_outcome_record,
    validate_preregistration_record,
)


class JournalEvidenceWriterV2:
    """Persist validated V2 events in a separate append-only JSONL stream."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._journal = ForwardJournalV1(self.path)

    def _read_events(self) -> list[dict[str, Any]]:
        if not self.path.exists() and not has_sealed_segments(self.path):
            return []
        return read_jsonl_records(self.path)

    @staticmethod
    def _parse_time(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    def append_preregistration(
        self,
        preregistration_id: str,
        preregistration: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Append a writer-timestamped preregistration before its research events."""
        if not isinstance(preregistration_id, str) or not preregistration_id.strip():
            raise ValueError("PREREGISTRATION:ID_REQUIRED")
        payload = dict(preregistration)
        payload_sha256 = canonical_record_sha256(payload)
        persisted = self._read_events()
        existing = [
            row for row in persisted
            if row.get("event_type") == "PREREGISTRATION"
            and row.get("preregistration_id") == preregistration_id
        ]
        if existing:
            if len(existing) == 1:
                validate_preregistration_record(existing[0])
                if canonical_record_sha256(existing[0].get("preregistration", {})) == payload_sha256:
                    return existing[0]
            raise ValueError("PREREGISTRATION:ID_CONFLICT")
        record = {
            "schema": "hes_journal_evidence_contract_v2",
            "contract_version": "2.0.0",
            "event_id": f"preregistration-v2:{preregistration_id}",
            "event_type": "PREREGISTRATION",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "preregistration_id": preregistration_id,
            "preregistration": payload,
            "preregistration_sha256": payload_sha256,
        }
        validate_preregistration_record(record)
        if any(
            row.get("event_type") in {"CANDIDATE", "NO_TRADE", "OUTCOME"}
            and isinstance(row.get("dataset_assignment"), Mapping)
            and row["dataset_assignment"].get("preregistration_id") == preregistration_id
            for row in persisted
        ):
            raise ValueError("PREREGISTRATION:RETROACTIVE_EVENT_ORDER")
        self._journal.append_event(record)
        return record

    def _require_persisted_preregistration(self, record: Mapping[str, Any]) -> None:
        assignment = record["dataset_assignment"]
        persisted = self._read_events()
        matching = [
            row for row in persisted
            if row.get("event_type") == "PREREGISTRATION"
            and row.get("event_id") == assignment["preregistration_event_id"]
        ]
        if len(matching) != 1:
            raise ValueError("EVENT:PREREGISTRATION_NOT_APPENDED")
        prereg = matching[0]
        validate_preregistration_record(prereg)
        if (
            assignment["preregistration_id"] != prereg["preregistration_id"]
            or assignment["preregistration_sha256"] != prereg["preregistration_sha256"]
        ):
            raise ValueError("EVENT:PREREGISTRATION_ID_OR_DIGEST_MISMATCH")
        prereg_time = self._parse_time(prereg["recorded_at"])
        assigned = self._parse_time(assignment["assigned_at"])
        evaluation_started = self._parse_time(assignment["evaluation_started_at"])
        if assigned < prereg_time or evaluation_started < prereg_time:
            raise ValueError("EVENT:ASSIGNMENT_OR_REPLAY_PRECEDES_PERSISTED_PREREGISTRATION")
        payload = prereg["preregistration"]
        if record.get("event_type") == "CANDIDATE":
            family = record.get("family")
            if not isinstance(family, Mapping) or not any(
                item.get("family_id") == family.get("family_id")
                and item.get("family_version") == family.get("family_version")
                and family.get("variant_id") in item.get("variant_ids", [])
                for item in payload.get("families", [])
                if isinstance(item, Mapping)
            ):
                raise ValueError("EVENT:FAMILY_VARIANT_NOT_IN_PREREGISTERED_ROSTER")
        data_source = payload["data_source"]
        if record.get("source_manifest_sha256") != data_source["source_manifest_sha256"]:
            raise ValueError("EVENT:SOURCE_MANIFEST_DIFFERS_FROM_PREREGISTRATION")
        if "source" in record and record["source"] != data_source["source"]:
            raise ValueError("EVENT:SOURCE_IDENTITY_DIFFERS_FROM_PREREGISTRATION")
        if "symbol" in record and record["symbol"] != data_source["symbol"]:
            raise ValueError("EVENT:SYMBOL_DIFFERS_FROM_PREREGISTRATION")
        if "timeframe" in record and record["timeframe"] not in data_source["timeframes"]:
            raise ValueError("EVENT:TIMEFRAME_DIFFERS_FROM_PREREGISTRATION")
        cost = record.get("cost_evidence")
        execution = payload["execution_instrument"]
        if isinstance(cost, Mapping):
            expected_instrument = f"{execution['symbol']}_{execution['product']}"
            if (
                cost.get("venue") != execution["venue"]
                or cost.get("instrument") != expected_instrument
                or cost.get("status") != execution["cost_status"]
                or cost.get("fee_schedule_sha256") != execution["fee_schedule_sha256"]
                or cost.get("slippage_model_sha256") != execution["slippage_model_sha256"]
                or (
                    execution["cost_status"] == "NOT_APPLICABLE"
                    and cost.get("not_applicable_reason") != execution.get("not_applicable_reason")
                )
            ):
                raise ValueError("EVENT:COST_EVIDENCE_DIFFERS_FROM_PREREGISTRATION")
        if assignment["oos_window_start"] != payload["oos_window"]["start"]:
            raise ValueError("EVENT:OOS_WINDOW_DIFFERS_FROM_PREREGISTRATION")
        if assignment["purge_gap_seconds"] != payload["purge_gap_seconds"]:
            raise ValueError("EVENT:PURGE_GAP_DIFFERS_FROM_PREREGISTRATION")
        role_window = payload["train_window"] if assignment["role"] == "TRAIN" else payload["oos_window"] if assignment["role"] == "OOS" else None
        if role_window is not None:
            if (
                self._parse_time(assignment["window_start"]) != self._parse_time(role_window["start"])
                or self._parse_time(assignment["window_end"]) != self._parse_time(role_window["end"])
            ):
                raise ValueError("EVENT:ASSIGNED_WINDOW_DIFFERS_FROM_PREREGISTRATION")

    def append_candidate(self, record: Mapping[str, Any]) -> bool:
        """Validate and append a contemporaneous Candidate event."""
        validate_candidate_record(record)
        self._require_persisted_preregistration(record)
        return self._journal.append_event(record)

    def append_no_trade(self, record: Mapping[str, Any]) -> bool:
        """Validate and append a standalone Mother NO_TRADE decision."""
        validate_no_trade_record(record)
        self._require_persisted_preregistration(record)
        return self._journal.append_event(record)

    def append_outcome(
        self,
        record: Mapping[str, Any],
        *,
        candidate_record: Mapping[str, Any],
    ) -> bool:
        """Append one final Outcome event bound to its exact Candidate payload."""
        validate_outcome_record(record, candidate_record=candidate_record)
        self._require_persisted_preregistration(candidate_record)
        self._require_persisted_preregistration(record)
        if not self.path.exists() and not has_sealed_segments(self.path):
            raise ValueError("OUTCOME:CANDIDATE_NOT_APPENDED")
        persisted = read_jsonl_records(self.path)
        matching = [
            row for row in persisted
            if row.get("event_type") == "CANDIDATE"
            and row.get("event_id") == record["candidate_event_id"]
        ]
        if not matching:
            raise ValueError("OUTCOME:CANDIDATE_NOT_APPENDED")
        if len(matching) != 1 or canonical_record_sha256(matching[0]) != canonical_record_sha256(candidate_record):
            raise ValueError("OUTCOME:PERSISTED_CANDIDATE_NOT_FOUND_OR_MUTATED")
        expected_event_id = f"outcome-v2:{record['candidate_event_id']}"
        if record["event_id"] != expected_event_id:
            raise ValueError("OUTCOME:DETERMINISTIC_EVENT_ID_REQUIRED")
        return self._journal.append_event(record)
