"""Idempotent append-only journal for IMR-01 research decisions."""
from __future__ import annotations
import fcntl
import json
from hashlib import sha256
from pathlib import Path
from typing import Iterable, Mapping


def _canonical(row: Mapping) -> bytes:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def append_imr01_events(path: str | Path, events: Iterable[Mapping]) -> dict:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_suffix(target.suffix + ".lock")
    appended = duplicates = 0
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        existing: dict[str, str] = {}
        if target.exists():
            with target.open("r", encoding="utf-8") as source:
                for line in source:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    event_id = row.get("event_id")
                    if not isinstance(event_id, str):
                        raise ValueError("IMR_JOURNAL_EXISTING_EVENT_ID_INVALID")
                    digest = sha256(_canonical(row)).hexdigest()
                    if event_id in existing and existing[event_id] != digest:
                        raise ValueError("IMR_JOURNAL_EXISTING_ID_CONFLICT")
                    existing[event_id] = digest
        with target.open("a", encoding="utf-8") as output:
            for event in events:
                row = dict(event)
                event_id = row.get("event_id")
                if not isinstance(event_id, str) or not event_id:
                    raise ValueError("IMR_JOURNAL_EVENT_ID_REQUIRED")
                digest = sha256(_canonical(row)).hexdigest()
                if event_id in existing:
                    if existing[event_id] != digest:
                        raise ValueError("IMR_JOURNAL_IDEMPOTENCY_CONFLICT")
                    duplicates += 1
                    continue
                output.write(_canonical(row).decode()+"\n")
                existing[event_id] = digest
                appended += 1
            output.flush()
            import os
            os.fsync(output.fileno())
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return {"appended": appended, "duplicates": duplicates, "total_unique_events": len(existing)}
