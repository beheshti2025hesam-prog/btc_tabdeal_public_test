"""Idempotent research-only JSONL journal for Range v3 evaluations."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
from hashlib import sha256

from .range_strategy_engine_v3 import RangeV3Evaluation, _canonical_json


def append_evaluation(path: Path, evaluation: RangeV3Evaluation) -> str:
    """Append one evaluation under a research/staging path; duplicate IDs are no-ops."""
    target = Path(path)
    resolved_parts = set(target.resolve().parts)
    if (not resolved_parts.intersection({"research", "staging"})
            or resolved_parts.intersection({"data", "production", "live", "paper"})):
        raise ValueError("RANGE_V3_JOURNAL_PATH_NOT_RESEARCH")
    if not isinstance(evaluation, RangeV3Evaluation):
        raise TypeError("RANGE_V3_EVALUATION_REQUIRED")
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "hes_range_v3_research_journal_event_v1",
        "evaluation_id": evaluation.evaluation_id,
        "event_id": evaluation.event_id,
        "state": evaluation.state,
        "evaluation": evaluation.as_dict(),
    }
    digest = sha256(_canonical_json(payload)).hexdigest()
    record = {**payload, "record_sha256": digest}
    line = json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"

    with target.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        for raw in handle:
            if not raw.strip():
                continue
            try:
                existing = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError("RANGE_V3_JOURNAL_CORRUPT") from exc
            if existing.get("evaluation_id") == evaluation.evaluation_id:
                if existing.get("record_sha256") != digest:
                    raise ValueError("RANGE_V3_JOURNAL_ID_COLLISION")
                return "DUPLICATE_NOOP"
        handle.seek(0, os.SEEK_END)
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())
        return "RECORDED"
