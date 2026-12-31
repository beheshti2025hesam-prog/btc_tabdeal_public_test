"""Append-only raw Tabdeal trade event journal with exact wire payload hashes."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path
from typing import Any

class RawTradeEventJournalV1:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        raw = record.get("raw_payload")
        if not isinstance(raw, str):
            raise ValueError("RAW_WIRE_PAYLOAD_REQUIRED")
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if record.get("raw_payload_sha256") != digest:
            raise ValueError("RAW_WIRE_PAYLOAD_HASH_MISMATCH")
        event = {
            "schema": "hes_raw_trade_event_v1",
            "market": record.get("symbol"),
            "received_at": record.get("received_at"),
            "event_timestamp": record.get("source_updated"),
            "connection_epoch": record.get("connection_epoch"),
            "receive_ordinal": record.get("receive_ordinal"),
            "trade_sequence_metadata": record.get("sequence"),
            "raw_payload_encoding": "utf-8",
            "raw_payload": raw,
            "raw_payload_sha256": digest,
            "sequence_semantics": "OPAQUE_METADATA_ONLY",
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, sort_keys=True, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return event
