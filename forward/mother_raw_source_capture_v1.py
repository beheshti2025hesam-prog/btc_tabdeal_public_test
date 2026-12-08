"""Capture and verify exact Mother market/news source bytes for Journal replay."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping

from .global_market_data_reader_v1 import canonical_market_batch_sha256
from .source_artifact_store_v1 import (
    SourceArtifactError,
    resolve_source_artifact,
    store_source_artifact,
)

SCHEMA = "hes_mother_raw_source_capture_v1"
_MARKET_FILES = {
    "15m": "data/forward/global_market_candles_v1.jsonl",
    "1h": "data/forward/global_market_candles_1h_v1.jsonl",
    "4h": "data/forward/global_market_candles_4h_v1.jsonl",
}


class RawSourceCaptureError(ValueError):
    """Raised when exact raw source bytes cannot be bound to the Mother event."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_jsonl(raw: bytes, timeframe: str) -> list[dict[str, Any]]:
    try:
        lines = raw.splitlines()
        if not lines:
            raise ValueError("empty")
        rows = [json.loads(line.decode("utf-8", errors="strict")) for line in lines]
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise RawSourceCaptureError("RAW_MARKET_JSONL_INVALID:" + timeframe) from exc
    if any(not isinstance(row, dict) for row in rows):
        raise RawSourceCaptureError("RAW_MARKET_ROW_INVALID:" + timeframe)
    for row in rows:
        if (
            row.get("schema") != "hes_global_candle_v1"
            or row.get("source") != "gateio_public_spot"
            or row.get("symbol") != "BTC_USDT"
            or row.get("timeframe") != timeframe
            or row.get("closed") is not True
        ):
            raise RawSourceCaptureError("RAW_MARKET_SCOPE_OR_CLOSED_STATE_INVALID:" + timeframe)
        if type(row.get("open_time")) is not int or type(row.get("close_time")) is not int:
            raise RawSourceCaptureError("RAW_MARKET_EVENT_TIME_INVALID:" + timeframe)
        if not isinstance(row.get("observed_at"), str) or not row["observed_at"]:
            raise RawSourceCaptureError("RAW_MARKET_RECEIVE_TIME_MISSING:" + timeframe)
    return rows


def _read_source_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise RawSourceCaptureError("RAW_SOURCE_FILE_MISSING_OR_UNSAFE:" + str(path.name))
    # Segmented source feeds require preserving their manifest and every
    # compressed segment as a single logical source package. Fail closed
    # rather than silently capturing only the hot tail.
    manifest = path.with_name(path.name + ".segments") / "manifest.json"
    if manifest.exists():
        try:
            value = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_INVALID") from exc
        if not isinstance(value, dict) or value.get("segments"):
            raise RawSourceCaptureError("RAW_SOURCE_SEGMENTED_CAPTURE_NOT_YET_SUPPORTED")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise RawSourceCaptureError("RAW_SOURCE_READ_FAILED:" + path.name) from exc


def capture_mother_raw_sources_v1(
    *,
    data_root: str | Path,
    market_data_provenance: Mapping[str, Any],
    news_context: Mapping[str, Any],
    artifact_root: str | Path | None = None,
    news_snapshot_path: str | Path | None = None,
) -> dict[str, Any]:
    """Store exact source bytes and bind their refs to the existing Mother batch hashes."""
    if not isinstance(market_data_provenance, Mapping):
        raise RawSourceCaptureError("MARKET_PROVENANCE_MISSING")
    if (
        market_data_provenance.get("source") != "gateio_public_spot"
        or market_data_provenance.get("symbol") != "BTC_USDT"
    ):
        raise RawSourceCaptureError("MARKET_PROVENANCE_SCOPE_INVALID")
    timeframes = market_data_provenance.get("timeframes")
    if not isinstance(timeframes, Mapping) or set(timeframes) != set(_MARKET_FILES):
        raise RawSourceCaptureError("MARKET_PROVENANCE_TIMEFRAME_SET_INVALID")
    if not isinstance(news_context, Mapping) or news_context.get("status") != "READY":
        raise RawSourceCaptureError("NEWS_CONTEXT_NOT_READY")

    root = Path(data_root)
    storage_root = Path(artifact_root) if artifact_root is not None else root / "data/forward/source_artifacts"
    market_sources: dict[str, Any] = {}
    for timeframe, relative in _MARKET_FILES.items():
        path = root / relative
        raw = _read_source_file(path)
        rows = _read_jsonl(raw, timeframe)
        detail = timeframes.get(timeframe)
        if not isinstance(detail, Mapping):
            raise RawSourceCaptureError("MARKET_PROVENANCE_TIMEFRAME_MISSING:" + timeframe)
        expected_batch = detail.get("input_batch_sha256")
        actual_batch = canonical_market_batch_sha256(rows)
        if not isinstance(expected_batch, str) or actual_batch != expected_batch:
            raise RawSourceCaptureError("MARKET_RAW_BATCH_HASH_MISMATCH:" + timeframe)
        reference = store_source_artifact(
            raw,
            root=storage_root,
            kind="market_candles",
            scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe},
        )
        receive_times = [row["observed_at"] for row in rows]
        market_sources[timeframe] = {
            "artifact_ref": reference,
            "input_batch_sha256": actual_batch,
            "record_count": len(rows),
            "event_time_range": {
                "first_open_time": rows[0]["open_time"],
                "last_close_time": rows[-1]["close_time"],
            },
            "receive_time_range": {
                "first_observed_at": receive_times[0],
                "last_observed_at": receive_times[-1],
            },
            # A sequence-like field, if present in the exact bytes, remains
            # opaque metadata; no ordering, uniqueness, gap, or dedup rule is inferred.
            "sequence_semantics": "opaque_uninterpreted",
        }

    if news_snapshot_path is None:
        configured = os.environ.get("HES_NEWS_MONITOR_SNAPSHOT")
        news_path = Path(configured) if configured else root / "news/news_brief_latest.json"
    else:
        news_path = Path(news_snapshot_path)
    news_raw = _read_source_file(news_path)
    try:
        snapshot = json.loads(news_raw.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RawSourceCaptureError("NEWS_RAW_SNAPSHOT_INVALID") from exc
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("brief"), dict):
        raise RawSourceCaptureError("NEWS_RAW_SNAPSHOT_SCHEMA_INVALID")
    snapshot_hash = snapshot.get("snapshot_sha256")
    brief_hash = snapshot.get("brief_sha256")
    unsigned_snapshot = dict(snapshot)
    unsigned_snapshot.pop("snapshot_sha256", None)
    if (
        _sha(_canonical(unsigned_snapshot)) != snapshot_hash
        or _sha(_canonical(snapshot["brief"])) != brief_hash
        or snapshot_hash != news_context.get("snapshot_sha256")
        or brief_hash != news_context.get("brief_sha256")
    ):
        raise RawSourceCaptureError("NEWS_RAW_SNAPSHOT_DIGEST_MISMATCH")
    news_reference = store_source_artifact(
        news_raw,
        root=storage_root,
        kind="news_snapshot",
        scope={"source": "hes_news_monitor", "symbol": "GLOBAL", "timeframe": None},
    )
    monitor = snapshot.get("monitor") if isinstance(snapshot.get("monitor"), dict) else {}
    return {
        "schema": SCHEMA,
        "market_sources": market_sources,
        "news_source": {
            "artifact_ref": news_reference,
            "snapshot_sha256": snapshot_hash,
            "brief_sha256": brief_hash,
            "last_poll_at": monitor.get("last_poll_at"),
        },
    }


def verify_mother_raw_sources_v1(
    evidence: Mapping[str, Any],
    *,
    artifact_root: str | Path,
) -> dict[str, Any]:
    """Resolve and revalidate every immutable raw source referenced by Journal evidence."""
    if not isinstance(evidence, Mapping) or evidence.get("schema") != SCHEMA:
        return {"status": "UNVERIFIABLE", "reason_code": "RAW_SOURCE_EVIDENCE_SCHEMA_INVALID"}
    market = evidence.get("market_sources")
    if not isinstance(market, Mapping) or set(market) != set(_MARKET_FILES):
        return {"status": "UNVERIFIABLE", "reason_code": "RAW_SOURCE_MARKET_SET_INVALID"}
    verified: dict[str, str] = {}
    try:
        for timeframe, detail in market.items():
            if not isinstance(detail, Mapping):
                raise RawSourceCaptureError("RAW_SOURCE_MARKET_DETAIL_INVALID")
            reference = detail.get("artifact_ref")
            raw = resolve_source_artifact(
                reference, root=artifact_root, expected_kind="market_candles",
                expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe},
            )
            rows = _read_jsonl(raw, timeframe)
            if canonical_market_batch_sha256(rows) != detail.get("input_batch_sha256"):
                raise RawSourceCaptureError("RAW_SOURCE_REPLAY_BATCH_HASH_MISMATCH:" + timeframe)
            if len(rows) != detail.get("record_count"):
                raise RawSourceCaptureError("RAW_SOURCE_REPLAY_RECORD_COUNT_MISMATCH:" + timeframe)
            if detail.get("sequence_semantics") != "opaque_uninterpreted":
                raise RawSourceCaptureError("RAW_SOURCE_SEQUENCE_POLICY_INVALID")
            verified[timeframe] = reference["sha256"]
        news = evidence.get("news_source")
        if not isinstance(news, Mapping):
            raise RawSourceCaptureError("RAW_SOURCE_NEWS_MISSING")
        news_ref = news.get("artifact_ref")
        news_raw = resolve_source_artifact(
            news_ref, root=artifact_root, expected_kind="news_snapshot",
            expected_scope={"source": "hes_news_monitor", "symbol": "GLOBAL", "timeframe": None},
        )
        snapshot = json.loads(news_raw.decode("utf-8", errors="strict"))
        unsigned_snapshot = dict(snapshot)
        unsigned_snapshot.pop("snapshot_sha256", None)
        if (
            _sha(_canonical(unsigned_snapshot)) != news.get("snapshot_sha256")
            or _sha(_canonical(snapshot["brief"])) != news.get("brief_sha256")
            or snapshot.get("snapshot_sha256") != news.get("snapshot_sha256")
            or snapshot.get("brief_sha256") != news.get("brief_sha256")
        ):
            raise RawSourceCaptureError("RAW_SOURCE_REPLAY_NEWS_HASH_MISMATCH")
        return {
            "status": "VERIFIED",
            "market_artifact_sha256": verified,
            "news_artifact_sha256": news_ref["sha256"],
        }
    except (SourceArtifactError, RawSourceCaptureError, KeyError, TypeError, ValueError) as exc:
        return {
            "status": "UNVERIFIABLE",
            "reason_code": str(exc)[:160] or "RAW_SOURCE_REPLAY_INVALID",
        }
