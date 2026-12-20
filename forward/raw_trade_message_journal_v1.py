"""Append-only journal for exact raw Tabdeal trade messages.

Each received message is a separate event. trade.sequence is opaque metadata
and is never used for identity, ordering, deduplication, or gap detection.
"""
from __future__ import annotations
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
from typing import Any

class RawTradeMessageJournalV1:
    def __init__(self, path: str | Path, *, max_payload_bytes: int = 1_000_000) -> None:
        if max_payload_bytes <= 0:
            raise ValueError("max_payload_bytes must be positive")
        self.path = Path(path)
        self.max_payload_bytes = max_payload_bytes

    @staticmethod
    def _canonical(value: dict[str, Any]) -> bytes:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(event, dict):
            raise ValueError("event must be an object")
        encoded = event.get("raw_payload_b64")
        digest = event.get("raw_frame_sha256")
        if event.get("event_type") == "CONNECTION_DISCONTINUITY":
            if encoded is not None or digest is not None:
                raise ValueError("connection marker must not carry a raw payload")
        else:
            if not isinstance(encoded, str) or not isinstance(digest, str):
                raise ValueError("raw payload and digest are required")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except Exception as exc:
                raise ValueError("invalid raw payload base64") from exc
            if len(raw) > self.max_payload_bytes:
                raise ValueError("raw payload size outside bounds")
            actual = hashlib.sha256(raw).hexdigest()
            if actual != digest:
                raise ValueError("raw payload digest mismatch")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                previous = "0" * 64
                if self.path.exists():
                    with self.path.open("r", encoding="utf-8") as handle:
                        for line_number, line in enumerate(handle, 1):
                            try:
                                row = json.loads(line)
                            except json.JSONDecodeError as exc:
                                raise RuntimeError(f"invalid JSON at line {line_number}") from exc
                            supplied = row.pop("record_sha256", None)
                            if row.get("previous_record_sha256") != previous:
                                raise RuntimeError(f"broken hash chain at line {line_number}")
                            calculated = hashlib.sha256(self._canonical(row)).hexdigest()
                            if supplied != calculated:
                                raise RuntimeError(f"record digest mismatch at line {line_number}")
                            previous = supplied
                row = {
                    "schema": "hes_raw_trade_message_v1",
                    "previous_record_sha256": previous,
                    "event": event,
                }
                row["record_sha256"] = hashlib.sha256(self._canonical(row)).hexdigest()
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                return row
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
