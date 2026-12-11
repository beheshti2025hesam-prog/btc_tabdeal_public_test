"""Read-only, fail-closed Range Structure v3 forward-holdout snapshot consumer.

This module never produces market data, trade candidates, paper orders, or
production journal/learning writes. Capture is impossible without a separately
frozen registration and matching operator-created armed manifest.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import tempfile
from typing import Any, Mapping, Sequence
from decimal import Decimal

from .candle_normalizer_v1 import Candle15m
from .market_structure_regime_policy_v2 import assess_structure_regime_v2
from .market_structure_regime_policy_v3_research import (
    VERSION as POLICY_VERSION,
    assess_structure_regime_v3_research,
)
from .range_research_observer_v1 import build_range_input_window_provenance
from .sealed_jsonl_segments_v1 import (
    _load_manifest_unlocked,
    _manifest_path,
    _read_entries_unlocked,
)
from .structure_policy_v1 import (
    build_structure_events_v1,
    confirm_swings_v1,
    label_confirmed_swings_v1,
)

CONTRACT_VERSION = "hes-range-structure-v3-forward-holdout-collector-v1.0.0"
CAPTURE_SCHEMA = "hes_range_structure_v3_holdout_capture_v1"
SKIP_SCHEMA = "hes_range_structure_v3_holdout_skip_v1"
REGISTRATION_SCHEMA = "hes_range_structure_v3_holdout_registration_v3"
SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
TIMEFRAMES = ("15m", "1h", "4h")
SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
RELATIVE_INPUTS = {
    "15m": "data/forward/global_market_candles_v1.jsonl",
    "1h": "data/forward/global_market_candles_1h_v1.jsonl",
    "4h": "data/forward/global_market_candles_4h_v1.jsonl",
}
MIN_ROWS = 220
WINDOW_ROWS = 240
SCHEDULE_SECONDS = 900
CAPTURE_DELAY_SECONDS = 30
MAX_SOURCE_LINE_BYTES = 1024 * 1024
SOURCE_HASH_PATHS = {
    "collector": "forward/range_structure_v3_holdout_collector_v1.py",
    "policy": "forward/market_structure_regime_policy_v3_research.py",
    "audit_runner": "scripts/audit_range_mother_structure_alignment_v1.py",
    "contract": "docs/checkpoints/RANGE_STRUCTURE_V3_FORWARD_HOLDOUT_COLLECTOR_CONTRACT_V1_2026-12-06.md",
    "range_provenance": "forward/range_research_observer_v1.py",
    "structure_policy": "forward/structure_policy_v1.py",
    "segment_reader": "forward/sealed_jsonl_segments_v1.py",
}
FORBIDDEN_WRITE_PREFIXES = (
    "data/forward/",
    "data/training/",
    "logs/",
)


class CollectorError(ValueError):
    def __init__(self, reason_code: str, timeframe: str | None = None):
        self.reason_code = reason_code
        self.timeframe = timeframe
        super().__init__(reason_code if timeframe is None else f"{reason_code}:{timeframe}")


class IntegrityConflict(CollectorError):
    pass


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _idempotency_payload(record: Mapping[str, Any]) -> bytes:
    value = dict(record)
    value.pop("captured_at", None)
    if value.get("schema") == CAPTURE_SCHEMA:
        # The full source file and archive grow after each 15m observation.
        # The immutable snapshot is identified by its exact bounded windows.
        for timeframe in TIMEFRAMES:
            details = value.get("timeframes", {}).get(timeframe, {})
            for key in ("raw_file_sha256", "hot_file_sha256", "logical_source_sha256",
                        "logical_source_bytes", "source_logical_row_count",
                        "segment_manifest_sha256", "segment_count"):
                details.pop(key, None)
        value.pop("source_archives", None)
    return _canonical(value)


def _aware_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise CollectorError("TIMESTAMP_NOT_AWARE_UTC")
    return value.astimezone(timezone.utc)


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _decimal_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except Exception:
        return None
    return number if number.is_finite() else None


def _finite_number(value: Any) -> bool:
    return _decimal_number(value) is not None


def validate_candle_rows(timeframe: str, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if timeframe not in SECONDS or not isinstance(rows, (list, tuple)):
        raise CollectorError("CANDLE_COLLECTION_INVALID", timeframe)
    seconds = SECONDS[timeframe]
    clean: list[dict[str, Any]] = []
    previous_open: int | None = None
    for row in rows:
        if not isinstance(row, Mapping):
            raise CollectorError("CANDLE_RECORD_INVALID", timeframe)
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != SOURCE
            or row.get("symbol") != SYMBOL
            or row.get("timeframe") != timeframe
        ):
            raise CollectorError("SOURCE_IDENTITY_INVALID", timeframe)
        if row.get("closed") is not True:
            raise CollectorError("OPEN_CANDLE_REJECTED", timeframe)
        open_time, close_time = row.get("open_time"), row.get("close_time")
        if type(open_time) is not int or type(close_time) is not int:
            raise CollectorError("CANDLE_TIMESTAMP_INVALID", timeframe)
        if open_time < 0 or open_time % seconds or close_time != open_time + seconds:
            raise CollectorError("CANDLE_TIMESTAMP_ALIGNMENT_INVALID", timeframe)
        numeric = ("open", "high", "low", "close", "volume", "quote_volume")
        if any(not _finite_number(row.get(key)) for key in numeric):
            raise CollectorError("CANDLE_NUMERIC_VALUE_INVALID", timeframe)
        o, h, low, c, volume, quote_volume = (_decimal_number(row[key]) for key in numeric)
        if (
            min(o, h, low, c) <= 0
            or volume < 0
            or quote_volume < 0
            or h < max(o, c, low)
            or low > min(o, c, h)
        ):
            raise CollectorError("CANDLE_OHLCV_INVALID", timeframe)
        if previous_open is not None:
            if open_time == previous_open:
                raise CollectorError("DUPLICATE_CANDLE", timeframe)
            if open_time < previous_open:
                raise CollectorError("CANDLE_ORDER_INVALID", timeframe)
        previous_open = open_time
        clean.append(dict(row))
    return clean


def select_causal_windows(
    rows_by_timeframe: Mapping[str, Sequence[Mapping[str, Any]]],
    observed_at: datetime,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    observed = int(_aware_utc(observed_at).timestamp())
    if not isinstance(rows_by_timeframe, Mapping) or set(rows_by_timeframe) != set(TIMEFRAMES):
        raise CollectorError("TIMEFRAME_SET_INVALID")
    windows: dict[str, list[dict[str, Any]]] = {}
    future_excluded: dict[str, int] = {}
    for timeframe in TIMEFRAMES:
        rows = validate_candle_rows(timeframe, rows_by_timeframe[timeframe])
        eligible = [row for row in rows if row["close_time"] <= observed]
        future_excluded[timeframe] = len(rows) - len(eligible)
        if len(eligible) < MIN_ROWS:
            raise CollectorError("INSUFFICIENT_CLOSED_CANDLES", timeframe)
        if timeframe == "15m":
            if eligible[-1]["close_time"] != observed:
                raise CollectorError("15M_OBSERVATION_CANDLE_MISSING", timeframe)
        else:
            age = observed - eligible[-1]["close_time"]
            if age < 0 or age > SECONDS[timeframe]:
                raise CollectorError("CANDLE_FEED_STALE", timeframe)
        window = eligible[-WINDOW_ROWS:]
        if len(window) < MIN_ROWS:
            raise CollectorError("INSUFFICIENT_CAUSAL_WINDOW", timeframe)
        if any(
            window[index + 1]["open_time"] - window[index]["open_time"] != SECONDS[timeframe]
            for index in range(len(window) - 1)
        ):
            raise CollectorError("CANDLE_INTERVAL_GAP", timeframe)
        if any(row["close_time"] > observed for row in window):
            raise CollectorError("FUTURE_CANDLE_IN_WINDOW", timeframe)
        windows[timeframe] = window
    return windows, future_excluded


def _to_candle15m(row: Mapping[str, Any], index: int) -> Candle15m:
    opened = datetime.fromtimestamp(row["open_time"], timezone.utc)
    closed = datetime.fromtimestamp(row["close_time"], timezone.utc)
    return Candle15m(
        SYMBOL, "15m", opened, closed,
        Decimal(str(row["open"])),
        Decimal(str(row["high"])),
        Decimal(str(row["low"])),
        Decimal(str(row["close"])),
        Decimal(str(row["volume"])),
        0, index, index, opened, closed,
    )


def evaluate_structure_windows(
    rows_15m: Sequence[Mapping[str, Any]],
    observed_at: datetime,
) -> dict[str, Any]:
    observed = _aware_utc(observed_at)
    candles = tuple(_to_candle15m(row, index) for index, row in enumerate(rows_15m))
    swings = confirm_swings_v1(candles, observed_at=observed)
    labeled = label_confirmed_swings_v1(swings)
    events = build_structure_events_v1(swings, observed_at=observed)
    directional = tuple(
        event for event in events
        if getattr(event, "event", None) in ("BOS", "CHOCH")
        and getattr(event, "direction", None) in ("BULLISH", "BEARISH")
    )
    labels = [label for _swing, label in labeled if label != "UNCLASSIFIED"]
    event_names = [f"{event.event}_{event.direction}" for event in directional]
    v2 = assess_structure_regime_v2(labels, event_names)
    v3 = assess_structure_regime_v3_research(labeled, directional, observed_at=observed)
    latest_labeled = [(swing, label) for swing, label in labeled if label != "UNCLASSIFIED"][-8:]
    latest_eight = [
        {
            "kind": swing.kind,
            "label": label,
            "price": str(swing.price),
            "candle_time": swing.candle_time.astimezone(timezone.utc).isoformat(),
            "available_at": (swing.candle_time + timedelta(minutes=30)).astimezone(timezone.utc).isoformat(),
        }
        for swing, label in latest_labeled
    ]
    return {
        "v2": v2,
        "v3": v3,
        "latest_eight_labeled_swings": latest_eight,
        "swing_count": len(swings),
        "directional_event_count": len(directional),
        "in_episode_directional_events": list(v3.get("evidence", {}).get("active_directional_events", [])),
        "contraction_episode_start": v3.get("evidence", {}).get("contraction_episode_start"),
    }


def _timeframe_provenance(
    timeframe: str,
    rows: Sequence[Mapping[str, Any]],
    raw_facts: Mapping[str, Any] | None,
) -> dict[str, Any]:
    facts = dict((raw_facts or {}).get(timeframe, {}))
    return {
        "input_path": RELATIVE_INPUTS[timeframe],
        "closed_row_count": len(rows),
        "source_logical_row_count": facts.get("logical_row_count"),
        "used_range": {
            "first_open_time": rows[0]["open_time"],
            "first_close_time": rows[0]["close_time"],
            "last_open_time": rows[-1]["open_time"],
            "last_close_time": rows[-1]["close_time"],
        },
        "raw_file_sha256": facts.get("raw_file_sha256"),
        "hot_file_sha256": facts.get("hot_file_sha256"),
        "logical_source_sha256": facts.get("logical_source_sha256"),
        "logical_source_bytes": facts.get("logical_source_bytes"),
        "segment_manifest_sha256": facts.get("segment_manifest_sha256"),
        "segment_count": facts.get("segment_count"),
        "canonical_window_sha256": None,
    }


def build_capture_record(
    *,
    test_id: str,
    observed_at: datetime,
    captured_at: datetime,
    rows_by_timeframe: Mapping[str, Sequence[Mapping[str, Any]]],
    implementation_commit: str,
    raw_facts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    observed = _aware_utc(observed_at)
    captured = _aware_utc(captured_at)
    if int(observed.timestamp()) % SCHEDULE_SECONDS:
        raise CollectorError("OBSERVATION_CLOSE_NOT_ALIGNED")
    if captured.timestamp() < observed.timestamp() + CAPTURE_DELAY_SECONDS:
        raise CollectorError("CAPTURE_TOO_EARLY")
    if captured.timestamp() > observed.timestamp() + SCHEDULE_SECONDS + CAPTURE_DELAY_SECONDS:
        raise CollectorError("CAPTURE_TOO_LATE_NO_BACKFILL")
    if not isinstance(test_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", test_id):
        raise CollectorError("TEST_ID_INVALID")
    if not isinstance(implementation_commit, str) or len(implementation_commit) != 40 or any(
        char not in "0123456789abcdef" for char in implementation_commit
    ):
        raise CollectorError("IMPLEMENTATION_COMMIT_INVALID")
    windows, future_excluded = select_causal_windows(rows_by_timeframe, observed)
    provenance = build_range_input_window_provenance(windows, limit=WINDOW_ROWS)
    try:
        structure = evaluate_structure_windows(windows["15m"], observed)
    except ValueError as exc:
        raise CollectorError(str(exc) or "STRUCTURE_EVIDENCE_INVALID", "15m") from exc
    hashes = provenance["input_window_sha256"]
    identity = {
        "test_id": test_id,
        "observed_at": int(observed.timestamp()),
        "policy_version": POLICY_VERSION,
        "collector_contract_version": CONTRACT_VERSION,
        "input_window_sha256": {tf: hashes[tf] for tf in TIMEFRAMES},
    }
    snapshot_id = "hes-range-structure-v3-" + _sha256(_canonical(identity))
    event_id = "hes-range-structure-v3-capture-" + _sha256(snapshot_id.encode("utf-8"))
    timeframes = {
        tf: _timeframe_provenance(tf, windows[tf], raw_facts)
        for tf in TIMEFRAMES
    }
    for tf in TIMEFRAMES:
        timeframes[tf]["canonical_window_sha256"] = hashes[tf]
    return {
        "schema": CAPTURE_SCHEMA,
        "event_id": event_id,
        "test_id": test_id,
        "collector_contract_version": CONTRACT_VERSION,
        "policy_version": POLICY_VERSION,
        "implementation_commit": implementation_commit,
        "snapshot_id": snapshot_id,
        "observed_at": observed.isoformat(),
        "captured_at": captured.isoformat(),
        "source": SOURCE,
        "symbol": SYMBOL,
        "timeframes": timeframes,
        "input_window_sha256": hashes,
        "input_window_candles": provenance["input_window_candles"],
        "v2_regime": structure["v2"]["regime"],
        "v2_reason_codes": structure["v2"]["reason_codes"],
        "v3_regime": structure["v3"]["regime"],
        "v3_reason_codes": structure["v3"]["reason_codes"],
        "latest_eight_labeled_swings": structure["latest_eight_labeled_swings"],
        "swing_count": structure["swing_count"],
        "directional_event_count": structure["directional_event_count"],
        "contraction_episode_start": structure["contraction_episode_start"],
        "in_episode_directional_events": structure["in_episode_directional_events"],
        "snapshot_payload_sha256": _sha256(_canonical({
            "test_id": test_id,
            "collector_contract_version": CONTRACT_VERSION,
            "policy_version": POLICY_VERSION,
            "implementation_commit": implementation_commit,
            "snapshot_id": snapshot_id,
            "observed_at": observed.isoformat(),
            "input_window_sha256": hashes,
            "v2_regime": structure["v2"]["regime"],
            "v2_reason_codes": structure["v2"]["reason_codes"],
            "v3_regime": structure["v3"]["regime"],
            "v3_reason_codes": structure["v3"]["reason_codes"],
            "latest_eight_labeled_swings": structure["latest_eight_labeled_swings"],
            "contraction_episode_start": structure["contraction_episode_start"],
            "in_episode_directional_events": structure["in_episode_directional_events"],
        })),
        "validation_status": "VALID",
        "validation_counters": {
            "malformed": 0,
            "duplicate": 0,
            "gap": 0,
            "future_rows_excluded": future_excluded,
            "future_structure_evidence": 0,
            "rejected": 0,
        },
        "trading_authority": False,
        "mother_selection_eligible": False,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": False,
    }


def build_skip_record(
    *,
    test_id: str,
    scheduled_close: int,
    captured_at: datetime,
    affected_timeframes: Sequence[str],
    reason_codes: Sequence[str],
    source_file_hashes: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(test_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", test_id):
        raise CollectorError("TEST_ID_INVALID")
    if type(scheduled_close) is not int or scheduled_close % SCHEDULE_SECONDS:
        raise CollectorError("SKIP_CLOSE_NOT_ALIGNED")
    if not reason_codes or any(not isinstance(reason, str) or not reason for reason in reason_codes):
        raise CollectorError("SKIP_REASON_INVALID")
    if any(tf not in TIMEFRAMES for tf in affected_timeframes):
        raise CollectorError("SKIP_TIMEFRAME_INVALID")
    identity = {
        "schema": SKIP_SCHEMA,
        "test_id": test_id,
        "scheduled_close": int(scheduled_close),
        "collector_contract_version": CONTRACT_VERSION,
    }
    return {
        "schema": SKIP_SCHEMA,
        "event_id": "hes-range-structure-v3-skip-" + _sha256(_canonical(identity)),
        "test_id": test_id,
        "collector_contract_version": CONTRACT_VERSION,
        "policy_version": POLICY_VERSION,
        "scheduled_close": int(scheduled_close),
        "observed_at": _iso(int(scheduled_close)),
        "captured_at": _aware_utc(captured_at).isoformat(),
        "affected_timeframes": sorted(set(affected_timeframes)),
        "reason_codes": list(dict.fromkeys(reason_codes)),
        "source_file_hashes": dict(source_file_hashes),
        "skip_payload_sha256": _sha256(_canonical({
            "test_id": test_id,
            "scheduled_close": int(scheduled_close),
            "reason_codes": list(dict.fromkeys(reason_codes)),
            "source_file_hashes": dict(source_file_hashes),
            "affected_timeframes": sorted(set(affected_timeframes)),
        })),
        "trading_authority": False,
        "mother_selection_eligible": False,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": False,
    }


def _read_jsonl_strict(path: Path) -> list[dict[str, Any]]:
    if path.is_symlink():
        raise IntegrityConflict("EVIDENCE_LOG_SYMLINK")
    if not path.exists():
        return []
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise IntegrityConflict("EVIDENCE_LOG_PARTIAL_LINE")
    rows = []
    for line in raw.splitlines():
        if len(line) > MAX_SOURCE_LINE_BYTES:
            raise IntegrityConflict("EVIDENCE_LOG_RECORD_TOO_LARGE")
        if not line:
            raise IntegrityConflict("EVIDENCE_LOG_BLANK_LINE")
        try:
            item = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise IntegrityConflict("EVIDENCE_LOG_MALFORMED") from exc
        if not isinstance(item, dict):
            raise IntegrityConflict("EVIDENCE_LOG_RECORD_INVALID")
        rows.append(item)
    return rows


@contextmanager
def _exclusive_lock(path: Path):
    if path.parent.exists() and path.parent.is_symlink():
        raise IntegrityConflict("EVIDENCE_LOCK_PARENT_SYMLINK")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise IntegrityConflict("EVIDENCE_LOCK_SYMLINK")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def append_idempotent(
    path: Path,
    record: Mapping[str, Any],
    *,
    before_append=None,
) -> str:
    path = Path(path)
    event_id = record.get("event_id")
    if not isinstance(event_id, str) or not event_id:
        raise IntegrityConflict("EVIDENCE_EVENT_ID_REQUIRED")
    payload = _canonical(dict(record)) + b"\n"
    lock_path = path.with_name(path.name + ".lock")
    with _exclusive_lock(lock_path):
        for existing in _read_jsonl_strict(path):
            if existing.get("event_id") == event_id:
                if _idempotency_payload(existing) == _idempotency_payload(record):
                    return "DUPLICATE"
                raise IntegrityConflict("EVIDENCE_EVENT_ID_CONTENT_CONFLICT")
            if record.get("schema") == CAPTURE_SCHEMA and (
                existing.get("schema") == CAPTURE_SCHEMA
                and existing.get("observed_at") == record.get("observed_at")
            ):
                raise IntegrityConflict("SCHEDULED_CLOSE_CAPTURE_CONFLICT")
            if record.get("schema") == SKIP_SCHEMA and (
                existing.get("schema") == SKIP_SCHEMA
                and existing.get("scheduled_close") == record.get("scheduled_close")
            ):
                raise IntegrityConflict("SCHEDULED_CLOSE_SKIP_CONFLICT")
        if before_append is not None:
            before_append()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(
            path,
            os.O_CREAT | os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        start = os.lseek(fd, 0, os.SEEK_END)
        try:
            written = os.write(fd, payload)
            if written != len(payload):
                os.ftruncate(fd, start)
                os.fsync(fd)
                raise IntegrityConflict("EVIDENCE_APPEND_SHORT_WRITE")
            os.fsync(fd)
        except Exception:
            try:
                os.ftruncate(fd, start)
                os.fsync(fd)
            finally:
                os.close(fd)
            raise
        os.close(fd)
    return "APPENDED"


def ensure_schedule_close_unclaimed(
    evidence_dir: Path,
    scheduled_close: int,
    *,
    target_log: str,
) -> None:
    other_log = "skips.jsonl" if target_log == "captures.jsonl" else "captures.jsonl"
    for row in _read_jsonl_strict(Path(evidence_dir) / other_log):
        value = row.get("scheduled_close")
        if other_log == "captures.jsonl":
            observed = row.get("observed_at")
            if isinstance(observed, str):
                value = int(_aware_utc(datetime.fromisoformat(observed.replace("Z", "+00:00"))).timestamp())
        if value == scheduled_close:
            raise IntegrityConflict("SCHEDULED_CLOSE_CROSS_LOG_CONFLICT")


def validate_existing_log_scope(evidence_dir: Path, test_id: str) -> None:
    for name, schema in (("captures.jsonl", CAPTURE_SCHEMA), ("skips.jsonl", SKIP_SCHEMA)):
        for row in _read_jsonl_strict(Path(evidence_dir) / name):
            if row.get("test_id") != test_id or row.get("schema") != schema:
                raise IntegrityConflict("EVIDENCE_LOG_TEST_SCOPE_CONFLICT")
    final_manifest = Path(evidence_dir) / "final_manifest.json"
    if final_manifest.is_symlink():
        raise IntegrityConflict("FINAL_MANIFEST_SYMLINK")
    if final_manifest.exists():
        raise IntegrityConflict("COLLECTOR_ALREADY_FINALIZED")


def last_processed_close(evidence_dir: Path) -> int | None:
    values: list[int] = []
    for name, key in (("captures.jsonl", "observed_at"), ("skips.jsonl", "scheduled_close")):
        for row in _read_jsonl_strict(evidence_dir / name):
            value = row.get(key)
            if key == "observed_at" and isinstance(value, str):
                try:
                    value = int(_aware_utc(datetime.fromisoformat(value.replace("Z", "+00:00"))).timestamp())
                except ValueError as exc:
                    raise IntegrityConflict("EVIDENCE_OBSERVED_AT_INVALID") from exc
            if type(value) is int:
                values.append(value)
    return max(values) if values else None


def due_closes(
    *,
    start_epoch: int,
    end_epoch: int,
    last_close: int | None,
    now_epoch: int,
) -> list[int]:
    if start_epoch % SCHEDULE_SECONDS or end_epoch % SCHEDULE_SECONDS or end_epoch <= start_epoch:
        raise CollectorError("HOLDOUT_BOUNDARY_INVALID")
    if last_close is not None and (
        type(last_close) is not int or last_close % SCHEDULE_SECONDS
        or last_close < start_epoch or last_close >= end_epoch
    ):
        raise CollectorError("LAST_PROCESSED_CLOSE_INVALID")
    latest_due = min(
        end_epoch - SCHEDULE_SECONDS,
        ((now_epoch - CAPTURE_DELAY_SECONDS) // SCHEDULE_SECONDS) * SCHEDULE_SECONDS,
    )
    first = start_epoch if last_close is None else last_close + SCHEDULE_SECONDS
    if latest_due < first:
        return []
    return list(range(first, latest_due + 1, SCHEDULE_SECONDS))


def replay_schedule(
    *,
    start_epoch: int,
    end_epoch: int,
    available_closes: Sequence[int],
) -> dict[str, Any]:
    if len(set(available_closes)) != len(available_closes):
        raise CollectorError("REPLAY_DUPLICATE_CLOSE")
    if any(type(value) is not int or value % SCHEDULE_SECONDS or not start_epoch <= value < end_epoch
           for value in available_closes):
        raise CollectorError("REPLAY_CLOSE_OUTSIDE_INTERVAL")
    available = set(int(value) for value in available_closes)
    events = [
        {
            "scheduled_close": close,
            "status": "CAPTURED" if close in available else "SKIPPED",
            "reason_code": None if close in available else "FIXTURE_CLOSE_MISSING",
        }
        for close in range(start_epoch, end_epoch, SCHEDULE_SECONDS)
    ]
    return {
        "expected": len(events),
        "captured": sum(item["status"] == "CAPTURED" for item in events),
        "skipped": sum(item["status"] == "SKIPPED" for item in events),
        "events_sha256": _sha256(_canonical(events)),
    }


@contextmanager
def _shared_existing_source_lock(path: Path):
    lock_path = path.with_name(path.name + ".lock")
    if lock_path.is_symlink() or not lock_path.is_file():
        raise CollectorError("SOURCE_LOCK_MISSING_OR_INVALID")
    try:
        fd = os.open(lock_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise CollectorError("SOURCE_LOCK_UNAVAILABLE") from exc
    locked = False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        locked = True
        yield
    except OSError as exc:
        raise CollectorError("SOURCE_LOCK_UNAVAILABLE") from exc
    finally:
        if locked:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _source_hash_facts(
    entries: Sequence[tuple[dict[str, Any], bytes]],
    *,
    hot_raw: bytes,
    manifest_raw: bytes | None,
) -> dict[str, Any]:
    logical = b"".join(raw for _row, raw in entries)
    facts: dict[str, Any] = {
        # raw_file_sha256 is the exact logical uncompressed JSONL stream,
        # including sealed segments and the current hot tail.
        "raw_file_sha256": _sha256(logical),
        "hot_file_sha256": _sha256(hot_raw),
        "logical_source_sha256": _sha256(logical),
        "logical_source_bytes": len(logical),
        "logical_row_count": len(entries),
        "segment_manifest_sha256": _sha256(manifest_raw) if manifest_raw is not None else None,
        "segment_count": 0,
    }
    if manifest_raw is not None:
        try:
            facts["segment_count"] = len(json.loads(manifest_raw).get("segments", []))
        except (json.JSONDecodeError, AttributeError):
            raise CollectorError("SOURCE_SEGMENT_MANIFEST_INVALID")
    return facts


def _read_source_snapshot(path: Path) -> tuple[list[tuple[dict[str, Any], bytes]], dict[str, Any]]:
    if path.is_symlink() or not path.is_file():
        raise CollectorError("SOURCE_FILE_MISSING")
    with _shared_existing_source_lock(path):
        try:
            manifest = _load_manifest_unlocked(path)
            manifest_path = _manifest_path(path)
            manifest_raw = manifest_path.read_bytes() if manifest_path.is_file() else None
            entries = _read_entries_unlocked(path)
            hot_raw = path.read_bytes()
        except Exception as exc:
            raise CollectorError("SOURCE_FILE_UNREADABLE_OR_SEGMENT_INVALID") from exc
    return entries, _source_hash_facts(
        entries, hot_raw=hot_raw, manifest_raw=manifest_raw,
    )


def load_source_bundle(root: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, bytes], dict[str, Any]]:
    rows_by_tf: dict[str, list[dict[str, Any]]] = {}
    raw_by_tf: dict[str, bytes] = {}
    facts: dict[str, Any] = {}
    for timeframe in TIMEFRAMES:
        path = root / RELATIVE_INPUTS[timeframe]
        if path.is_symlink() or not path.is_file():
            raise CollectorError("SOURCE_FILE_MISSING", timeframe)
        try:
            entries, source_facts = _read_source_snapshot(path)
        except CollectorError as exc:
            raise CollectorError(exc.reason_code, timeframe) from exc
        rows_by_tf[timeframe] = [row for row, _raw in entries]
        raw_by_tf[timeframe] = b"".join(raw for _row, raw in entries)
        facts[timeframe] = source_facts
    return rows_by_tf, raw_by_tf, facts


def ensure_safe_evidence_path(root: Path, evidence_dir: Path) -> Path:
    root = Path(root).absolute()
    evidence_dir = Path(evidence_dir).absolute()
    current = evidence_dir
    while current != root and current != current.parent:
        if current.exists() and current.is_symlink():
            raise CollectorError("EVIDENCE_PATH_SYMLINK")
        current = current.parent
    resolved_root = root.resolve()
    resolved_path = evidence_dir.resolve()
    allowed = (resolved_root / "evidence" / "research").resolve()
    if not resolved_path.is_relative_to(allowed) or resolved_path == allowed:
        raise CollectorError("EVIDENCE_PATH_OUTSIDE_RESEARCH_ROOT")
    relative = resolved_path.relative_to(resolved_root).as_posix() + "/"
    if any(relative.startswith(prefix) for prefix in FORBIDDEN_WRITE_PREFIXES):
        raise CollectorError("EVIDENCE_PATH_FORBIDDEN")
    return resolved_path


def _reject_symlink_components(base: Path, target: Path, reason_code: str) -> None:
    base = Path(base).absolute()
    target = Path(target).absolute()
    try:
        relative = target.relative_to(base)
    except ValueError as exc:
        raise IntegrityConflict(reason_code) from exc
    current = base
    if current.is_symlink():
        raise IntegrityConflict(reason_code)
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise IntegrityConflict(reason_code)


def archive_source_streams(
    evidence_dir: Path,
    raw_by_tf: Mapping[str, bytes],
) -> dict[str, Any]:
    evidence_dir = Path(evidence_dir).absolute()
    archive_root = evidence_dir / "raw_sources"
    _reject_symlink_components(evidence_dir, archive_root, "SOURCE_ARCHIVE_DIRECTORY_SYMLINK")
    if archive_root.is_symlink():
        raise IntegrityConflict("SOURCE_ARCHIVE_DIRECTORY_SYMLINK")
    archive_root.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    for timeframe in TIMEFRAMES:
        path = archive_root / f"{timeframe}.jsonl"
        logical = raw_by_tf[timeframe]
        if path.is_symlink():
            raise IntegrityConflict("SOURCE_ARCHIVE_FILE_SYMLINK:" + timeframe)
        if not logical.endswith(b"\n"):
            raise IntegrityConflict("SOURCE_LOGICAL_STREAM_PARTIAL_LINE")
        with _exclusive_lock(path.with_name(path.name + ".lock")):
            if path.exists():
                existing = path.read_bytes()
                if len(logical) < len(existing) or not logical.startswith(existing):
                    raise IntegrityConflict("SOURCE_ARCHIVE_PREFIX_CONFLICT:" + timeframe)
                suffix = logical[len(existing):]
                if suffix:
                    fd = os.open(path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0))
                    try:
                        written = os.write(fd, suffix)
                        if written != len(suffix):
                            os.ftruncate(fd, len(existing))
                            os.fsync(fd)
                            raise IntegrityConflict("SOURCE_ARCHIVE_APPEND_SHORT_WRITE:" + timeframe)
                        os.fsync(fd)
                    finally:
                        os.close(fd)
            else:
                fd, temp_name = tempfile.mkstemp(prefix=f".{timeframe}-", suffix=".tmp", dir=archive_root)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(logical)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.chmod(temp_name, 0o600)
                    os.replace(temp_name, path)
                    dir_fd = os.open(archive_root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                    try:
                        os.fsync(dir_fd)
                    finally:
                        os.close(dir_fd)
                finally:
                    if os.path.exists(temp_name):
                        os.unlink(temp_name)
        result[timeframe] = {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": _sha256_file(path),
        }
    return result


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    if path.parent.exists() and path.parent.is_symlink():
        raise IntegrityConflict("MANIFEST_PARENT_SYMLINK")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise IntegrityConflict("MANIFEST_SYMLINK")
    payload = _canonical(dict(value)) + b"\n"
    if path.exists():
        if path.read_bytes() == payload:
            return
        raise IntegrityConflict("IMMUTABLE_MANIFEST_CONFLICT:" + path.name)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, path)
        dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def finalize_daily_archive(
    *,
    evidence_dir: Path,
    utc_date: str,
    interval_start: int,
    interval_end: int,
) -> dict[str, Any]:
    evidence_dir = Path(evidence_dir).absolute()
    daily_dir = evidence_dir / "daily" / utc_date
    _reject_symlink_components(evidence_dir, daily_dir, "DAILY_DIRECTORY_SYMLINK")
    if daily_dir.is_symlink():
        raise IntegrityConflict("DAILY_DIRECTORY_SYMLINK")
    daily_dir.mkdir(parents=True, exist_ok=True)
    source_archives: dict[str, Any] = {}
    raw_source_root = Path(evidence_dir) / "raw_sources"
    _reject_symlink_components(
        Path(evidence_dir), raw_source_root, "DAILY_SOURCE_DIRECTORY_SYMLINK"
    )
    for timeframe in TIMEFRAMES:
        source = raw_source_root / f"{timeframe}.jsonl"
        destination = daily_dir / f"{timeframe}.jsonl"
        if source.is_symlink() or destination.is_symlink():
            raise IntegrityConflict("DAILY_ARCHIVE_SYMLINK:" + timeframe)
        if not source.is_file():
            if destination.exists():
                raise IntegrityConflict("DAILY_SOURCE_ARCHIVE_ORPHAN:" + timeframe)
            continue
        if not destination.exists():
            fd, temp_name = tempfile.mkstemp(prefix=f".{timeframe}-", suffix=".tmp", dir=daily_dir)
            try:
                with os.fdopen(fd, "wb") as output, source.open("rb") as input_file:
                    shutil.copyfileobj(input_file, output, length=1024 * 1024)
                    output.flush()
                    os.fsync(output.fileno())
                os.chmod(temp_name, 0o600)
                os.replace(temp_name, destination)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        source_archives[timeframe] = {
            "path": destination.name,
            "size_bytes": destination.stat().st_size,
            "sha256": _sha256_file(destination),
        }
    start = datetime.fromisoformat(utc_date).replace(tzinfo=timezone.utc)
    day_start = int(start.timestamp())
    expected_closes = [
        close for close in range(day_start, day_start + 86400, SCHEDULE_SECONDS)
        if interval_start <= close < interval_end
    ]
    captures = [
        row for row in _read_jsonl_strict(Path(evidence_dir) / "captures.jsonl")
        if day_start <= int(_aware_utc(datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))).timestamp()) < day_start + 86400
    ]
    skips = [
        row for row in _read_jsonl_strict(Path(evidence_dir) / "skips.jsonl")
        if day_start <= int(row["scheduled_close"]) < day_start + 86400
    ]
    if captures and len(source_archives) != len(TIMEFRAMES):
        raise IntegrityConflict("DAILY_CAPTURE_ARCHIVE_INCOMPLETE")
    skip_reason_counts: dict[str, int] = {}
    for row in skips:
        for reason in row.get("reason_codes", []):
            skip_reason_counts[reason] = skip_reason_counts.get(reason, 0) + 1
    manifest = {
        "schema": "hes_range_structure_v3_holdout_daily_manifest_v1",
        "utc_date": utc_date,
        "expected_capture_count": len(expected_closes),
        "observed_capture_count": len(captures),
        "skip_count": len(skips),
        "unaccounted_count": max(0, len(expected_closes) - len(captures) - len(skips)),
        "capture_event_ids": sorted(row["event_id"] for row in captures),
        "skip_event_ids": sorted(row["event_id"] for row in skips),
        "skip_reason_counts": dict(sorted(skip_reason_counts.items())),
        "source_archives": source_archives,
    }
    manifest["manifest_sha256"] = _sha256(_canonical(manifest))
    _atomic_json(daily_dir / "manifest.json", manifest)
    return manifest


def verify_daily_archive(daily_dir: Path) -> dict[str, Any]:
    daily_dir = Path(daily_dir).absolute()
    if daily_dir.parent.name != "daily":
        raise IntegrityConflict("DAILY_DIRECTORY_PATH_INVALID")
    evidence_dir = daily_dir.parent.parent
    _reject_symlink_components(evidence_dir, daily_dir, "DAILY_DIRECTORY_SYMLINK")
    if daily_dir.is_symlink():
        raise IntegrityConflict("DAILY_DIRECTORY_SYMLINK")
    manifest_path = daily_dir / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise IntegrityConflict("DAILY_MANIFEST_MISSING_OR_SYMLINK")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded_manifest_hash = manifest.get("manifest_sha256")
    unsigned_manifest = dict(manifest)
    unsigned_manifest.pop("manifest_sha256", None)
    if recorded_manifest_hash != _sha256(_canonical(unsigned_manifest)):
        raise IntegrityConflict("DAILY_MANIFEST_HASH_MISMATCH")
    source_archives = manifest.get("source_archives", {})
    if not isinstance(source_archives, dict) or set(source_archives) - set(TIMEFRAMES):
        raise IntegrityConflict("DAILY_ARCHIVE_TIMEFRAME_SET_INVALID")
    if manifest.get("observed_capture_count", 0) and set(source_archives) != set(TIMEFRAMES):
        raise IntegrityConflict("DAILY_CAPTURE_ARCHIVE_INCOMPLETE")
    for timeframe, item in source_archives.items():
        if (
            not isinstance(item, Mapping)
            or item.get("path") != f"{timeframe}.jsonl"
            or type(item.get("size_bytes")) is not int
            or item.get("size_bytes") < 0
            or not isinstance(item.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
        ):
            raise IntegrityConflict("DAILY_ARCHIVE_PATH_OR_METADATA_INVALID:" + timeframe)
        source = daily_dir / f"{timeframe}.jsonl"
        if source.is_symlink() or not source.is_file() or source.stat().st_size != item["size_bytes"]:
            raise IntegrityConflict("DAILY_ARCHIVE_SIZE_MISMATCH:" + timeframe)
        if _sha256_file(source) != item["sha256"]:
            raise IntegrityConflict("DAILY_ARCHIVE_HASH_MISMATCH:" + timeframe)
        with tempfile.TemporaryDirectory(prefix="hes-range-restore-") as temp:
            restored = Path(temp) / source.name
            shutil.copyfile(source, restored)
            if restored.stat().st_size != item["size_bytes"] or _sha256_file(restored) != item["sha256"]:
                raise IntegrityConflict("DAILY_ARCHIVE_RESTORE_MISMATCH:" + timeframe)
    return {"status": "RESTORE_VERIFIED", "utc_date": manifest["utc_date"]}


def finalize_elapsed_days(
    *,
    evidence_dir: Path,
    interval_start: int,
    interval_end: int,
    now: datetime,
) -> list[dict[str, Any]]:
    now_epoch = int(_aware_utc(now).timestamp())
    start_day = datetime.fromtimestamp(interval_start, timezone.utc).date()
    end_day = datetime.fromtimestamp(interval_end - 1, timezone.utc).date()
    completed = []
    day = start_day
    while day <= end_day:
        day_start = int(datetime.combine(day, datetime.min.time(), timezone.utc).timestamp())
        day_end = min(day_start + 86400, interval_end)
        day_dir = Path(evidence_dir) / "daily" / day.isoformat()
        if now_epoch >= day_end + CAPTURE_DELAY_SECONDS and not (day_dir / "manifest.json").exists():
            completed.append(finalize_daily_archive(
                evidence_dir=evidence_dir, utc_date=day.isoformat(),
                interval_start=interval_start, interval_end=interval_end,
            ))
        day += timedelta(days=1)
    return completed


def finalize_run(
    *,
    evidence_dir: Path,
    registration: Mapping[str, Any],
) -> dict[str, Any]:
    start = int(_aware_utc(datetime.fromisoformat(registration["start_utc"].replace("Z", "+00:00"))).timestamp())
    end = int(_aware_utc(datetime.fromisoformat(registration["end_utc"].replace("Z", "+00:00"))).timestamp())
    capture_rows = _read_jsonl_strict(Path(evidence_dir) / "captures.jsonl")
    skip_rows = _read_jsonl_strict(Path(evidence_dir) / "skips.jsonl")
    if any(row.get("test_id") != registration["test_id"] for row in capture_rows + skip_rows):
        raise IntegrityConflict("FINAL_TEST_SCOPE_CONFLICT")
    captures = {
        int(_aware_utc(datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))).timestamp())
        for row in capture_rows
    }
    skips = {int(row["scheduled_close"]) for row in skip_rows}
    if any(value < start or value >= end for value in captures | skips):
        raise IntegrityConflict("FINAL_EVENT_OUTSIDE_INTERVAL")
    if len(captures) != len(capture_rows) or len(skips) != len(skip_rows) or captures.intersection(skips):
        raise IntegrityConflict("FINAL_SCHEDULE_EVENT_COLLISION")
    schedule = []
    for close in range(start, end, SCHEDULE_SECONDS):
        status = "CAPTURED" if close in captures else "SKIPPED" if close in skips else "MISSING"
        schedule.append({"scheduled_close": close, "status": status})
    daily_results = []
    per_timeframe_coverage = {}
    for timeframe in TIMEFRAMES:
        records = [
            row for row in capture_rows
            if timeframe in row.get("timeframes", {})
        ]
        per_timeframe_coverage[timeframe] = {
            "capture_count": len(records),
            "latest_canonical_window_sha256": (
                records[-1].get("timeframes", {}).get(timeframe, {}).get("canonical_window_sha256")
                if records else None
            ),
        }
    start_day = datetime.fromtimestamp(start, timezone.utc).date()
    end_day = datetime.fromtimestamp(end - 1, timezone.utc).date()
    day = start_day
    while day <= end_day:
        daily_dir = Path(evidence_dir) / "daily" / day.isoformat()
        if not (daily_dir / "manifest.json").exists():
            finalize_daily_archive(
                evidence_dir=evidence_dir, utc_date=day.isoformat(),
                interval_start=start, interval_end=end,
            )
        daily_results.append(verify_daily_archive(daily_dir))
        day += timedelta(days=1)
    files = {}
    for path in sorted(Path(evidence_dir).rglob("*")):
        if path.is_symlink():
            raise IntegrityConflict("FINAL_MANIFEST_SYMLINK_IN_EVIDENCE_TREE")
        if path.name.endswith(".tmp"):
            raise IntegrityConflict("FINAL_MANIFEST_TEMP_FILE_PRESENT")
        if not path.is_file() or path.name.endswith(".lock") or path.name == "final_manifest.json":
            continue
        rel = path.relative_to(evidence_dir).as_posix()
        files[rel] = {"size_bytes": path.stat().st_size, "sha256": _sha256_file(path)}
    manifest = {
        "schema": "hes_range_structure_v3_holdout_final_manifest_v1",
        "test_id": registration["test_id"],
        "collector_contract_version": CONTRACT_VERSION,
        "policy_version": POLICY_VERSION,
        "implementation_commit": registration["implementation_commit"],
        "interval": {"start_utc": registration["start_utc"], "end_utc_exclusive": registration["end_utc"]},
        "expected_capture_count": len(schedule),
        "captured_count": sum(item["status"] == "CAPTURED" for item in schedule),
        "skipped_count": sum(item["status"] == "SKIPPED" for item in schedule),
        "unaccounted_count": sum(item["status"] == "MISSING" for item in schedule),
        "schedule_replay_sha256": _sha256(_canonical(schedule)),
        "per_timeframe_coverage": per_timeframe_coverage,
        "daily_restore_verification": daily_results,
        "files": files,
        "trading_authority": False,
        "candidate_generation_authorized": False,
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": False,
    }
    manifest["manifest_sha256"] = _sha256(_canonical(manifest))
    _atomic_json(Path(evidence_dir) / "final_manifest.json", manifest)
    return manifest


def validate_arm_bundle(
    registration: Mapping[str, Any],
    armed_manifest: Mapping[str, Any],
    *,
    code_root: Path,
) -> None:
    if not isinstance(registration, Mapping) or registration.get("schema") != REGISTRATION_SCHEMA:
        raise CollectorError("REGISTRATION_SCHEMA_INVALID")
    if registration.get("status") != "REGISTERED":
        raise CollectorError("REGISTRATION_NOT_REGISTERED")
    if registration.get("collector_contract_version") != CONTRACT_VERSION:
        raise CollectorError("REGISTRATION_CONTRACT_VERSION_MISMATCH")
    if registration.get("policy_version") != POLICY_VERSION:
        raise CollectorError("REGISTRATION_POLICY_VERSION_MISMATCH")
    test_id = registration.get("test_id")
    commit = registration.get("implementation_commit")
    if (
        not isinstance(test_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", test_id)
        or not isinstance(commit, str) or len(commit) != 40
        or any(char not in "0123456789abcdef" for char in commit)
    ):
        raise CollectorError("REGISTRATION_IDENTITY_INVALID")
    try:
        registered_dt = _aware_utc(datetime.fromisoformat(registration["registered_at_utc"].replace("Z", "+00:00")))
        start_dt = _aware_utc(datetime.fromisoformat(registration["start_utc"].replace("Z", "+00:00")))
        end_dt = _aware_utc(datetime.fromisoformat(registration["end_utc"].replace("Z", "+00:00")))
        registered = int(registered_dt.timestamp())
        start = int(start_dt.timestamp())
        end = int(end_dt.timestamp())
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise CollectorError("REGISTRATION_BOUNDARY_INVALID") from exc
    if (
        start % SCHEDULE_SECONDS or end % SCHEDULE_SECONDS or end <= start
        or start <= registered or end - start != 30 * 86400
    ):
        raise CollectorError("REGISTRATION_BOUNDARY_INVALID")
    expected_hashes = {
        name: _sha256_file(Path(code_root) / relative)
        for name, relative in SOURCE_HASH_PATHS.items()
    }
    if registration.get("source_hashes") != expected_hashes:
        raise CollectorError("REGISTRATION_SOURCE_HASH_MISMATCH")
    if not isinstance(armed_manifest, Mapping) or armed_manifest.get("armed") is not True:
        raise CollectorError("COLLECTOR_NOT_ARMED")
    registration_hash = _sha256(_canonical(dict(registration)))
    required_gates = (
        "collector_acceptance_tests_passed",
        "exact_head_ci_passed",
        "exact_head_full_regression_passed",
        "archive_restore_verified",
        "independent_protocol_review_passed",
        "future_preregistration_frozen",
    )
    gates = armed_manifest.get("gates")
    evidence_refs = armed_manifest.get("evidence_refs")
    if (
        not isinstance(gates, Mapping)
        or any(gates.get(key) is not True for key in required_gates)
        or not isinstance(evidence_refs, Mapping)
        or any(not isinstance(evidence_refs.get(key), str) or not evidence_refs[key].strip()
               for key in ("exact_head_ci", "full_regression", "archive_restore", "independent_review"))
    ):
        raise CollectorError("ARMING_GATES_OR_EVIDENCE_INCOMPLETE")
    if (
        armed_manifest.get("test_id") != test_id
        or armed_manifest.get("implementation_commit") != commit
        or armed_manifest.get("registration_sha256") != registration_hash
        or armed_manifest.get("source_hashes") != expected_hashes
    ):
        raise CollectorError("ARMED_MANIFEST_IDENTITY_MISMATCH")


def _read_registration(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CollectorError("REGISTRATION_UNREADABLE") from exc
    if not isinstance(value, dict):
        raise CollectorError("REGISTRATION_INVALID")
    return value


def _raw_hashes_for_skip(facts: Mapping[str, Any]) -> dict[str, Any]:
    return {
        tf: {
            "raw_file_sha256": facts.get(tf, {}).get("raw_file_sha256"),
            "logical_source_sha256": facts.get(tf, {}).get("logical_source_sha256"),
        }
        for tf in TIMEFRAMES
    }


def capture_once(
    *,
    root: Path,
    registration_path: Path,
    armed_manifest_path: Path,
    evidence_dir: Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    root = Path(root).resolve()
    evidence_dir = ensure_safe_evidence_path(root, Path(evidence_dir))
    registration = _read_registration(registration_path)
    armed = _read_registration(armed_manifest_path)
    code_root = Path(__file__).resolve().parents[1]
    validate_arm_bundle(registration, armed, code_root=code_root)
    expected_evidence_name = "range_structure_v3_forward_holdout_" + registration["test_id"]
    if evidence_dir.name != expected_evidence_name:
        raise CollectorError("EVIDENCE_DIRECTORY_TEST_ID_MISMATCH")
    now_utc = _aware_utc(now or datetime.now(timezone.utc))
    start_epoch = int(datetime.fromisoformat(registration["start_utc"].replace("Z", "+00:00")).timestamp())
    end_epoch = int(datetime.fromisoformat(registration["end_utc"].replace("Z", "+00:00")).timestamp())
    evidence_dir.mkdir(parents=True, exist_ok=True)
    with _exclusive_lock(evidence_dir / "collector.lock"):
        validate_existing_log_scope(evidence_dir, registration["test_id"])
        last = last_processed_close(evidence_dir)
        due = due_closes(
            start_epoch=start_epoch, end_epoch=end_epoch,
            last_close=last, now_epoch=int(now_utc.timestamp()),
        )
        if not due:
            finalize_elapsed_days(
                evidence_dir=evidence_dir, interval_start=start_epoch,
                interval_end=end_epoch, now=now_utc,
            )
            if int(now_utc.timestamp()) >= end_epoch + CAPTURE_DELAY_SECONDS:
                final = finalize_run(evidence_dir=evidence_dir, registration=registration)
                return {"status": "FINALIZED", "manifest_sha256": final["manifest_sha256"]}
            return {"status": "NOT_DUE", "last_processed_close": last}
        test_id = registration["test_id"]
        try:
            rows_by_tf, raw_by_tf, facts = load_source_bundle(root)
        except CollectorError as exc:
            observed_hashes = {}
            for tf in TIMEFRAMES:
                source = root / RELATIVE_INPUTS[tf]
                observed_hashes[tf] = {
                    "raw_file_sha256": _sha256_file(source) if source.is_file() and not source.is_symlink() else None,
                    "logical_source_sha256": None,
                }
            outcome = "APPENDED"
            for close in due:
                reasons = (
                    (exc.reason_code,)
                    if close == due[-1]
                    else ("MISSED_SCHEDULE_NO_BACKFILL", exc.reason_code)
                )
                skip = build_skip_record(
                    test_id=test_id, scheduled_close=close, captured_at=now_utc,
                    affected_timeframes=(exc.timeframe,) if exc.timeframe else TIMEFRAMES,
                    reason_codes=reasons,
                    source_file_hashes=observed_hashes,
                )
                ensure_schedule_close_unclaimed(evidence_dir, close, target_log="skips.jsonl")
                outcome = append_idempotent(evidence_dir / "skips.jsonl", skip)
            finalize_elapsed_days(
                evidence_dir=evidence_dir, interval_start=start_epoch,
                interval_end=end_epoch, now=now_utc,
            )
            if int(now_utc.timestamp()) >= end_epoch + CAPTURE_DELAY_SECONDS:
                final = finalize_run(evidence_dir=evidence_dir, registration=registration)
                return {"status": "FINALIZED", "manifest_sha256": final["manifest_sha256"]}
            return {"status": "SKIPPED" if outcome == "APPENDED" else "DUPLICATE_SKIP",
                    "scheduled_close": due[-1], "reason_code": exc.reason_code}
        # Missed earlier closes are explicit skips, never retrospective captures.
        for close in due[:-1]:
            skip = build_skip_record(
                test_id=test_id, scheduled_close=close, captured_at=now_utc,
                affected_timeframes=TIMEFRAMES,
                reason_codes=("MISSED_SCHEDULE_NO_BACKFILL",),
                source_file_hashes=_raw_hashes_for_skip(facts),
            )
            ensure_schedule_close_unclaimed(evidence_dir, close, target_log="skips.jsonl")
            append_idempotent(evidence_dir / "skips.jsonl", skip)
        target_close = due[-1]
        try:
            record = build_capture_record(
                test_id=test_id,
                observed_at=datetime.fromtimestamp(target_close, timezone.utc),
                captured_at=now_utc,
                rows_by_timeframe=rows_by_tf,
                implementation_commit=registration["implementation_commit"],
                raw_facts=facts,
            )
            archives = archive_source_streams(evidence_dir, raw_by_tf)
            record["source_archives"] = archives
            ensure_schedule_close_unclaimed(evidence_dir, target_close, target_log="captures.jsonl")
            outcome = append_idempotent(evidence_dir / "captures.jsonl", record)
            status = "CAPTURED" if outcome == "APPENDED" else "DUPLICATE"
        except IntegrityConflict:
            # Hash/idempotency/archive conflicts halt the collector; they are
            # never converted into ordinary data skips.
            raise
        except CollectorError as exc:
            skip = build_skip_record(
                test_id=test_id, scheduled_close=target_close, captured_at=now_utc,
                affected_timeframes=(exc.timeframe,) if exc.timeframe else TIMEFRAMES,
                reason_codes=(exc.reason_code,),
                source_file_hashes=_raw_hashes_for_skip(facts),
            )
            outcome = append_idempotent(evidence_dir / "skips.jsonl", skip)
            status = "SKIPPED" if outcome == "APPENDED" else "DUPLICATE_SKIP"
        finalize_elapsed_days(
            evidence_dir=evidence_dir, interval_start=start_epoch,
            interval_end=end_epoch, now=now_utc,
        )
        if int(now_utc.timestamp()) >= end_epoch + CAPTURE_DELAY_SECONDS:
            final = finalize_run(evidence_dir=evidence_dir, registration=registration)
            return {"status": "FINALIZED", "manifest_sha256": final["manifest_sha256"]}
        return {"status": status, "scheduled_close": target_close, "outcome": outcome}


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Range Structure v3 holdout consumer")
    parser.add_argument("--root", type=Path, default=Path("/opt/hes-trade-agent"))
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--armed-manifest", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--capture-once", action="store_true")
    parser.add_argument("--verify-daily", type=Path)
    args = parser.parse_args()
    if args.verify_daily:
        print(json.dumps(verify_daily_archive(args.verify_daily), sort_keys=True))
        return 0
    if not args.capture_once:
        parser.error("select --capture-once or --verify-daily")
    if not args.registration or not args.armed_manifest or not args.evidence_dir:
        parser.error("--capture-once requires --registration, --armed-manifest and --evidence-dir")
    result = capture_once(
        root=args.root, registration_path=args.registration,
        armed_manifest_path=args.armed_manifest, evidence_dir=args.evidence_dir,
    )
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
