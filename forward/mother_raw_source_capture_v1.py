"""Capture and verify exact Mother market/news source bytes for Journal replay."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import shutil
from pathlib import Path
import tempfile
from datetime import datetime, timezone
from typing import Any, Mapping

from .global_market_data_reader_v1 import canonical_market_batch_sha256
from .source_artifact_store_v1 import (
    SourceArtifactError,
    create_confined_directory,
    write_confined_file,
    read_confined_file,
    resolve_source_artifact,
    store_source_artifact,
)

SCHEMA = "hes_mother_raw_source_capture_v1"
_MARKET_FILES = {
    "15m": "data/forward/global_market_candles_v1.jsonl",
    "1h": "data/forward/global_market_candles_1h_v1.jsonl",
    "4h": "data/forward/global_market_candles_4h_v1.jsonl",
}
_PRECISION_FILE = "data/forward/global_market_candles_1m_v1.jsonl"
_SOURCE_FILES = {**_MARKET_FILES, "1m": _PRECISION_FILE}


class RawSourceCaptureError(ValueError):
    """Raised when exact raw source bytes cannot be bound to the Mother event."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_MAX_SEGMENT_SOURCE_BYTES = 512 * 1024 * 1024
_MAX_LOGICAL_SOURCE_BYTES = 1024 * 1024 * 1024
_MAX_JOURNAL_PROJECTION_BYTES = 2 * 1024 * 1024
_ZSTD_DECOMPRESSION_TIMEOUT_SECONDS = 60


def _decompress_zstd_bounded(compressed: bytes, expected_bytes: Any) -> bytes:
    """Decompress to a bounded temporary file, enforcing size and wall-clock limits."""
    if (
        not isinstance(compressed, bytes)
        or type(expected_bytes) is not int
        or not 0 < expected_bytes <= _MAX_SEGMENT_SOURCE_BYTES
    ):
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_DECOMPRESSED_SIZE_LIMIT")

    def _limit_child_output_file() -> None:
        # The project runtime is Linux/POSIX (fcntl + dirfd are required elsewhere).
        # RLIMIT_FSIZE prevents a hostile compressed stream from filling the disk.
        import resource
        resource.setrlimit(resource.RLIMIT_FSIZE, (expected_bytes, expected_bytes))

    try:
        with tempfile.TemporaryFile(mode="w+b") as output:
            try:
                result = subprocess.run(
                    ["zstd", "-q", "-d", "-c"], input=compressed,
                    stdout=output, stderr=subprocess.DEVNULL, check=False,
                    timeout=_ZSTD_DECOMPRESSION_TIMEOUT_SECONDS,
                    preexec_fn=_limit_child_output_file,
                )
            except subprocess.TimeoutExpired as exc:
                raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_DECOMPRESSION_TIMEOUT") from exc
            actual_size = os.fstat(output.fileno()).st_size
            if result.returncode != 0 or actual_size != expected_bytes:
                raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_DECOMPRESSION_SIZE_OR_FORMAT_INVALID")
            output.seek(0)
            raw = output.read(expected_bytes + 1)
            if len(raw) != expected_bytes:
                raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_DECOMPRESSION_SIZE_MISMATCH")
            return raw
    except OSError as exc:
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_DECOMPRESSION_FAILED") from exc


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


def _safe_source_bytes(path: Path, source_root: Path | None = None) -> bytes:
    """Read a source beneath its declared root; never silently widen that root."""
    if source_root is None:
        root = path.parent
        relative = Path(path.name)
    else:
        root = Path(source_root)
        try:
            relative = path.relative_to(root)
        except ValueError as exc:
            raise RawSourceCaptureError("RAW_SOURCE_PATH_OUTSIDE_DECLARED_ROOT") from exc
    try:
        return read_confined_file(root, relative)
    except SourceArtifactError as exc:
        raise RawSourceCaptureError("RAW_SOURCE_FILE_MISSING_OR_UNSAFE:" + str(path.name) + ":" + str(exc)) from exc


def _read_source_file(
    path: Path, *, artifact_root: Path, timeframe: str, source_root: Path | None = None
) -> tuple[bytes, dict[str, Any] | None]:
    """Read exact source bytes with no-follow traversal for source and segment paths."""
    root = Path(source_root) if source_root is not None else path.parent
    # Avoid creating a lock sidecar/parent directory when the source itself is absent.
    if not path.exists():
        _safe_source_bytes(path, root)
    segment_dir = path.with_name(path.name + ".segments")
    manifest_path = segment_dir / "manifest.json"

    from .sealed_jsonl_segments_v1 import JsonlSegmentError, _locked, _segment_dir

    scope = {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe}
    try:
        with _locked(path, exclusive=False):
            # Lock every source read, including the unsegmented hot-file case.
            # Otherwise a concurrent append could produce a torn/non-repeatable snapshot.
            raw_source = _safe_source_bytes(path, root)
            try:
                manifest_raw = _safe_source_bytes(manifest_path, root)
            except RawSourceCaptureError as exc:
                if "SOURCE_ARTIFACT_DIRECTORY_MISSING" in str(exc):
                    return raw_source, None
                if "SOURCE_ARTIFACT_NOT_FOUND" in str(exc):
                    # An existing segment directory without its manifest is ambiguous:
                    # it may hide a committed segment whose manifest was removed.
                    if segment_dir.exists():
                        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_MISSING") from exc
                    return raw_source, None
                raise
            manifest = json.loads(manifest_raw.decode("utf-8", errors="strict"))
            if (
                not isinstance(manifest, dict)
                or manifest.get("schema") != "hes_jsonl_segment_manifest_v1"
                or manifest.get("version") != 1
                or manifest.get("source_name") != path.name
                or not isinstance(manifest.get("segments"), list)
            ):
                raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_INVALID")
            previous_seq = 0
            seen_names: set[str] = set()
            for entry in manifest["segments"]:
                if not isinstance(entry, dict):
                    raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_ENTRY_INVALID")
                seq, filename = entry.get("seq"), entry.get("file")
                if (
                    type(seq) is not int or seq != previous_seq + 1
                    or entry.get("compression") != "zstd"
                    or type(entry.get("level")) is not int or entry.get("level") != 9
                    or not isinstance(filename, str) or Path(filename).name != filename
                    or not filename.endswith(".jsonl.zst") or filename in seen_names
                    or any(
                        not isinstance(entry.get(key), str) or len(entry[key]) != 64
                        or any(ch not in "0123456789abcdef" for ch in entry[key])
                        for key in ("source_sha256", "compressed_sha256")
                    )
                    or any(
                        type(entry.get(key)) is not int or entry[key] < 1
                        for key in ("source_bytes", "compressed_bytes", "record_count")
                    )
                    or any(
                        type(entry.get(key)) is not int or entry[key] < 0
                        for key in ("source_dev", "source_ino")
                    )
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_ENTRY_INVALID")
                previous_seq = seq
                seen_names.add(filename)
            entries = manifest["segments"]
            if not entries:
                return raw_source, None
            manifest_ref = store_source_artifact(
                manifest_raw, root=artifact_root, kind="market_segment_manifest", scope=scope
            )
            logical_parts: list[bytes] = []
            logical_size = 0
            segment_refs: list[dict[str, Any]] = []
            for item in entries:
                compressed_path = _segment_dir(path) / item["file"]
                compressed_raw = _safe_source_bytes(compressed_path, root)
                if (
                    _sha(compressed_raw) != item["compressed_sha256"]
                    or len(compressed_raw) != item["compressed_bytes"]
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_COMPRESSED_SEGMENT_HASH_MISMATCH")
                source_raw = _decompress_zstd_bounded(
                    compressed_raw, item["source_bytes"]
                )
                if (
                    _sha(source_raw) != item["source_sha256"]
                    or len(source_raw) != item["source_bytes"]
                    or len(source_raw.splitlines()) != item["record_count"]
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_RECORD_COUNT_OR_HASH_MISMATCH")
                logical_size += len(source_raw)
                if logical_size > _MAX_LOGICAL_SOURCE_BYTES:
                    raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_STREAM_SIZE_LIMIT")
                logical_parts.append(source_raw)
                compressed_ref = store_source_artifact(
                    compressed_raw, root=artifact_root, kind="market_segment", scope=scope
                )
                segment_refs.append({
                    "seq": item["seq"],
                    "file": item["file"],
                    "source_sha256": item["source_sha256"],
                    "source_bytes": item["source_bytes"],
                    "record_count": item["record_count"],
                    "compressed_ref": compressed_ref,
                })
            # Read the hot tail through the same no-follow path reader. Fail closed
            # if the old sealed prefix cannot be proven in the captured bytes.
            hot_all = raw_source
            skip = 0
            if entries:
                last = entries[-1]
                prefix_size = last["source_bytes"]
                try:
                    hot_stat = path.stat()
                except OSError as exc:
                    raise RawSourceCaptureError("RAW_SOURCE_HOT_FILE_STAT_FAILED") from exc
                same_source_inode = (
                    hot_stat.st_dev == last["source_dev"]
                    and hot_stat.st_ino == last["source_ino"]
                )
                if len(hot_all) < prefix_size:
                    if same_source_inode:
                        raise RawSourceCaptureError("RAW_SOURCE_HOT_PREFIX_TRUNCATED")
                elif _sha(hot_all[:prefix_size]) == last["source_sha256"]:
                    skip = prefix_size
                elif same_source_inode:
                    raise RawSourceCaptureError("RAW_SOURCE_HOT_PREFIX_MISMATCH")
            hot_raw = hot_all[skip:]
            logical_size += len(hot_raw)
            if logical_size > _MAX_LOGICAL_SOURCE_BYTES:
                raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_STREAM_SIZE_LIMIT")
            hot_ref = (
                store_source_artifact(
                    hot_raw, root=artifact_root, kind="market_candles", scope=scope
                )
                if hot_raw else None
            )
            logical_parts.append(hot_raw)
            logical_raw = b"".join(logical_parts)
            package = {
                "schema": "hes_raw_jsonl_segment_package_v1",
                "source_name": path.name,
                "manifest_ref": manifest_ref,
                "segments": segment_refs,
                "hot_tail_ref": hot_ref,
                "logical_sha256": _sha(logical_raw),
                "logical_byte_length": len(logical_raw),
            }
            return logical_raw, package
    except JsonlSegmentError as exc:
        raise RawSourceCaptureError(
            "RAW_SOURCE_FILE_MISSING_OR_UNSAFE:" + str(path.name) + ":" + str(exc)
        ) from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SourceArtifactError) as exc:
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_PACKAGE_INVALID:" + str(exc)[:120]) from exc


def _read_plain_source_file(path: Path, *, source_root: Path | None = None) -> bytes:
    try:
        return _safe_source_bytes(path, source_root)
    except RawSourceCaptureError:
        raise


def _evaluation_journal_projection_sha256_v1(journal_view: Mapping[str, Any]) -> str:
    events = journal_view.get("events")
    if not isinstance(events, list):
        events = []
    payload = {
        "record_count": journal_view.get("count", 0),
        "decision_count": journal_view.get("decision_count", 0),
        "event_hashes": [
            event.get("event_sha256") for event in events if isinstance(event, Mapping)
        ],
    }
    return hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def _capture_decision_journal_input_v1(
    *,
    journal_path: Path,
    data_root: Path,
    storage_root: Path,
    evaluation_stages: list[Mapping[str, Any]] | None,
    observed_at: str | datetime | None,
) -> dict[str, Any]:
    if journal_path.is_symlink():
        return {"status": "UNSAFE_PATH"}
    if not journal_path.exists():
        return {"status": "MISSING"}
    if not journal_path.is_file():
        return {"status": "UNSAFE_PATH"}
    before = journal_path.stat(follow_symlinks=False)
    journal_raw = _read_plain_source_file(journal_path, source_root=data_root)
    if len(journal_raw) != before.st_size:
        raise RawSourceCaptureError("DECISION_JOURNAL_SOURCE_SIZE_CHANGED_DURING_CAPTURE")
    try:
        from forward.trade_journal_view_v1 import read_decision_journal
        from forward.strategy_policy_v2 import POLICY_VERSION

        replay_clock = (
            observed_at if isinstance(observed_at, datetime)
            else datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
            if observed_at is not None else datetime.now(timezone.utc)
        )
        if replay_clock.tzinfo is None or replay_clock.utcoffset() is None:
            raise ValueError("timezone required")
        replay_clock = replay_clock.astimezone(timezone.utc)
        journal_view = read_decision_journal(
            journal_path,
            limit=100,
            now=replay_clock,
            expected_source="gateio_public_spot",
            expected_symbol="BTC_USDT",
            expected_policy_version=POLICY_VERSION,
            require_execution_off=True,
            _raw_bytes=journal_raw,
        )
    except Exception as exc:
        raise RawSourceCaptureError(
            "DECISION_JOURNAL_INPUT_UNVERIFIABLE:" + str(exc)[:160]
        ) from exc
    after = journal_path.stat(follow_symlinks=False)
    if (
        before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns
    ) != (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
    ):
        raise RawSourceCaptureError("DECISION_JOURNAL_CHANGED_DURING_CAPTURE")
    if not isinstance(journal_view, Mapping) or journal_view.get("status") not in {"VERIFIED", "EMPTY"}:
        raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_STATUS_INVALID")
    events = journal_view.get("events")
    if not isinstance(events, list):
        raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_EVENTS_INVALID")
    projection_raw = _canonical(dict(journal_view))
    if not projection_raw or len(projection_raw) > _MAX_JOURNAL_PROJECTION_BYTES:
        raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_SIZE_LIMIT")
    evaluation_projection_sha256 = _evaluation_journal_projection_sha256_v1(journal_view)
    if evaluation_stages is not None:
        evaluation_rows = [
            stage for stage in evaluation_stages
            if isinstance(stage, Mapping) and stage.get("agent") == "evaluation"
        ]
        if len(evaluation_rows) != 1:
            raise RawSourceCaptureError("DECISION_JOURNAL_EVALUATION_STAGE_MISSING")
        refs = evaluation_rows[0].get("evidence_refs")
        expected_refs = [
            str(ref).split(":", 1)[1]
            for ref in (refs if isinstance(refs, (list, tuple)) else [])
            if str(ref).startswith("decision_journal_projection_sha256:")
        ]
        if len(expected_refs) != 1 or expected_refs[0] != evaluation_projection_sha256:
            raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_DOES_NOT_MATCH_MOTHER_EVALUATION")
    compressed_result = subprocess.run(
        ["zstd", "-q", "-9", "-T1", "-c"],
        input=projection_raw,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if compressed_result.returncode != 0 or not compressed_result.stdout:
        raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_COMPRESSION_FAILED")
    compressed = compressed_result.stdout
    if len(compressed) > _MAX_JOURNAL_PROJECTION_BYTES:
        raise RawSourceCaptureError("DECISION_JOURNAL_PROJECTION_COMPRESSED_SIZE_LIMIT")
    projection_ref = store_source_artifact(
        compressed,
        root=storage_root,
        kind="decision_journal_projection_zstd",
        scope={"source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None},
    )
    projection_status = str(journal_view.get("status"))
    return {
        "status": "EMPTY" if projection_status == "EMPTY" else "PRESENT",
        "raw_file_sha256": _sha(journal_raw),
        "byte_length": len(journal_raw),
        "projection_schema": journal_view.get("schema"),
        "projection_status": projection_status,
        "projection_compression": "zstd",
        "projection_artifact_ref": projection_ref,
        "projection_sha256": _sha(projection_raw),
        "projection_byte_length": len(projection_raw),
        "projection_compressed_byte_length": len(compressed),
        "evaluation_projection_sha256": evaluation_projection_sha256,
        "record_count": journal_view.get("count", 0),
        "decision_count": journal_view.get("decision_count", 0),
        "event_count": len(events),
        "truncated": journal_view.get("truncated") is True,
    }


def _resolve_decision_journal_projection_v1(
    detail: Mapping[str, Any], *, artifact_root: str | Path
) -> dict[str, Any] | None:
    status = detail.get("status")
    if status not in {"PRESENT", "EMPTY"}:
        if detail.get("projection_artifact_ref") is not None:
            raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_UNEXPECTED_PROJECTION")
        return None
    projection_length = detail.get("projection_byte_length")
    raw_file_length = detail.get("byte_length")
    raw_file_sha256 = detail.get("raw_file_sha256")
    if (
        detail.get("projection_compression") != "zstd"
        or detail.get("projection_schema") != "hes.trade_journal_view.v1"
        or type(projection_length) is not int
        or not 0 < projection_length <= _MAX_JOURNAL_PROJECTION_BYTES
        or type(raw_file_length) is not int
        or raw_file_length < 0
        or not isinstance(raw_file_sha256, str)
        or len(raw_file_sha256) != 64
        or any(ch not in "0123456789abcdef" for ch in raw_file_sha256)
    ):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_PROJECTION_METADATA_INVALID")
    if status == "PRESENT" and (raw_file_length <= 0 or detail.get("projection_status") != "VERIFIED"):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_PRESENT_STATE_INVALID")
    if status == "EMPTY" and (
        raw_file_length != 0 or raw_file_sha256 != _sha(b"")
        or detail.get("projection_status") != "EMPTY"
    ):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_EMPTY_STATE_INVALID")
    compressed = resolve_source_artifact(
        detail.get("projection_artifact_ref"),
        root=artifact_root,
        expected_kind="decision_journal_projection_zstd",
        expected_scope={"source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None},
    )
    if len(compressed) != detail.get("projection_compressed_byte_length"):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_COMPRESSED_SIZE_MISMATCH")
    projection_raw = _decompress_zstd_bounded(compressed, projection_length)
    if len(projection_raw) != projection_length or _sha(projection_raw) != detail.get("projection_sha256"):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_PROJECTION_HASH_MISMATCH")
    try:
        projection = json.loads(projection_raw.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_PROJECTION_JSON_INVALID") from exc
    if (
        not isinstance(projection, dict)
        or projection.get("schema") != "hes.trade_journal_view.v1"
        or projection.get("status") != detail.get("projection_status")
        or projection.get("status") not in {"VERIFIED", "EMPTY"}
        or not isinstance(projection.get("events"), list)
        or type(projection.get("count")) is not int
        or type(projection.get("decision_count")) is not int
        or projection.get("execution_enabled", False) is not False
        or projection.get("outcomes_inferred", False) is not False
        or projection.get("count") != detail.get("record_count")
        or projection.get("decision_count") != detail.get("decision_count")
        or len(projection.get("events", [])) != detail.get("event_count")
        or (projection.get("truncated") is True) != detail.get("truncated")
        or _evaluation_journal_projection_sha256_v1(projection) != detail.get("evaluation_projection_sha256")
    ):
        raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_PROJECTION_CONTENT_INVALID")
    return projection


def _resolve_segment_package(
    package: Mapping[str, Any], *, artifact_root: str | Path, timeframe: str
) -> bytes:
    import subprocess

    if package.get("schema") != "hes_raw_jsonl_segment_package_v1":
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_PACKAGE_SCHEMA_INVALID")
    scope = {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe}
    manifest_raw = resolve_source_artifact(
        package.get("manifest_ref"), root=artifact_root,
        expected_kind="market_segment_manifest", expected_scope=scope,
    )
    manifest = json.loads(manifest_raw.decode("utf-8", errors="strict"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != "hes_jsonl_segment_manifest_v1"
        or manifest.get("version") != 1
        or manifest.get("source_name") != package.get("source_name")
        or package.get("source_name") != Path(_SOURCE_FILES[timeframe]).name
        or not isinstance(manifest.get("segments"), list)
    ):
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_INVALID")
    package_segments = package.get("segments")
    if not isinstance(package_segments, list) or len(package_segments) != len(manifest["segments"]):
        raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_SET_MISMATCH")
    logical_parts: list[bytes] = []
    logical_size = 0
    seen_filenames: set[str] = set()
    for index, (item, saved) in enumerate(zip(manifest["segments"], package_segments), start=1):
        if (
            not isinstance(item, dict) or not isinstance(saved, Mapping)
            or type(item.get("seq")) is not int or item["seq"] != index
            or item.get("compression") != "zstd" or type(item.get("level")) is not int or item.get("level") != 9
            or not isinstance(item.get("file"), str) or Path(item["file"]).name != item["file"]
            or not item["file"].endswith(".jsonl.zst")
            or item["file"] in seen_filenames
            or any(not isinstance(item.get(key), str) or len(item[key]) != 64
                   or any(ch not in "0123456789abcdef" for ch in item[key])
                   for key in ("source_sha256", "compressed_sha256"))
            or any(type(item.get(key)) is not int or item[key] < 1
                   for key in ("source_bytes", "compressed_bytes", "record_count"))
            or any(type(item.get(key)) is not int or item[key] < 0
                   for key in ("source_dev", "source_ino"))
            or item.get("seq") != saved.get("seq")
            or item.get("file") != saved.get("file")
            or item.get("source_sha256") != saved.get("source_sha256")
            or item.get("source_bytes") != saved.get("source_bytes")
            or item.get("record_count") != saved.get("record_count")
        ):
            raise RawSourceCaptureError("RAW_SOURCE_SEGMENT_MANIFEST_ENTRY_MISMATCH")
        seen_filenames.add(item["file"])
        compressed = resolve_source_artifact(
            saved.get("compressed_ref"), root=artifact_root,
            expected_kind="market_segment", expected_scope=scope,
        )
        if (
            _sha(compressed) != item.get("compressed_sha256")
            or len(compressed) != item.get("compressed_bytes")
        ):
            raise RawSourceCaptureError("RAW_SOURCE_COMPRESSED_SEGMENT_HASH_MISMATCH")
        source_raw = _decompress_zstd_bounded(
            compressed, item["source_bytes"]
        )
        if (
            _sha(source_raw) != item.get("source_sha256")
            or len(source_raw) != item.get("source_bytes")
            or len(source_raw.splitlines()) != item.get("record_count")
        ):
            raise RawSourceCaptureError("RAW_SOURCE_DECOMPRESSED_SEGMENT_MISMATCH")
        logical_size += len(source_raw)
        if logical_size > _MAX_LOGICAL_SOURCE_BYTES:
            raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_STREAM_SIZE_LIMIT")
        logical_parts.append(source_raw)
    hot_ref = package.get("hot_tail_ref")
    if hot_ref is not None:
        hot_raw = resolve_source_artifact(
            hot_ref, root=artifact_root, expected_kind="market_candles", expected_scope=scope
        )
        logical_size += len(hot_raw)
        if logical_size > _MAX_LOGICAL_SOURCE_BYTES:
            raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_STREAM_SIZE_LIMIT")
        logical_parts.append(hot_raw)
    logical_raw = b"".join(logical_parts)
    if (
        _sha(logical_raw) != package.get("logical_sha256")
        or len(logical_raw) != package.get("logical_byte_length")
    ):
        raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_STREAM_HASH_MISMATCH")
    return logical_raw

_MOTHER_RUNTIME_CODE_FILES = (
    "core/orchestration/mother_runtime_specialists_v1.py",
    "core/orchestration/mother_decision_replay_v1.py",
    "forward/mother_raw_source_capture_v1.py",
    "forward/source_artifact_store_v1.py",
    "forward/forward_journal_v1.py",
    "forward/sealed_jsonl_segments_v1.py",
    "scripts/ops/mother_decision_journal_writer_v1.py",
    "forward/range_research_observer_v1.py",
    "scripts/analyze_gateio_snapshot_v1.py",
    "scripts/runtime_paths_v1.py",
    "forward/activation_gate_v1.py",
    "forward/integration_gate_v1.py",
    "forward/decision_gate_firewall_v1.py",
    "core/orchestration/mother_v1.py",
    "core/orchestration/mother_consensus_v1.py",
    "core/orchestration/witness_v1.py",
    "web/mother_runtime_dashboard_view.py",
    "forward/global_market_data_reader_v1.py",
    "forward/strategy_policy_v2.py",
    "forward/strategy_gate_pipeline_v1.py",
    "forward/strategy_policy_gate_v1.py",
    "forward/strategy_family_paper_lane_v1.py",
    "forward/strategy_family_router_v1.py",
    "forward/range_strategy_engine_v2.py",
    "forward/universal_indicator_engine_v1.py",
    "forward/indicator_strategy_family_v1.py",
    "forward/range_family_shadow_gates_v1.py",
    "forward/market_structure_regime_policy_v2.py",
    "forward/candle_normalizer_v1.py",
    "forward/structure_policy_v1.py",
    "forward/opportunity_policy_v1.py",
    "forward/opportunity_detector_v1.py",
    "forward/confirmation_engine_v1.py",
    "forward/confirmation_policy_v1.py",
    "forward/risk_gate_v1.py",
    "forward/risk_policy_v1.py",
    "forward/strategy_family_context_v1.py",
    "forward/agent_disagreement_resolver_v1.py",
    "forward/trade_journal_view_v1.py",
    "scripts/analyze_gateio_snapshot_v1.py",
    "core/market_intelligence/news_education_v1.py",
    "core/paper/strategy_v2_execution_gate.py",
    "core/risk/position_sizing.py",
)
_MOTHER_RUNTIME_CONFIG_FILES = (
    "forward/strategy_policy_v2_activation.json",
    "forward/strategy_policy_v2_ruleset.json",
)


def _capture_mother_runtime_inputs_v1(
    *, data_root: Path, artifact_root: Path,
) -> dict[str, Any]:
    """Bind the exact evaluator code and effective runtime policy inputs."""
    scope = {"source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None}
    code_root = Path(__file__).resolve().parents[1]
    code_refs: dict[str, Any] = {}
    for relative in _MOTHER_RUNTIME_CODE_FILES:
        raw = _recovery_read_confined(code_root, relative)
        ref = store_source_artifact(
            raw, root=artifact_root, kind="runtime_code", scope=scope,
        )
        code_refs[relative] = {
            "artifact_ref": ref, "sha256": _sha(raw), "byte_length": len(raw),
        }

    configs: dict[str, Any] = {}
    for relative in _MOTHER_RUNTIME_CONFIG_FILES:
        path = data_root / relative
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != data_root.parent):
            configs[relative] = {"status": "UNSAFE_PATH"}
        elif not path.exists():
            configs[relative] = {"status": "MISSING"}
        elif not path.is_file():
            configs[relative] = {"status": "UNSAFE_PATH"}
        else:
            raw = _recovery_read_confined(data_root, relative)
            if not raw:
                configs[relative] = {"status": "EMPTY", "byte_length": 0}
            else:
                ref = store_source_artifact(
                    raw, root=artifact_root, kind="runtime_config", scope=scope,
                )
                configs[relative] = {
                    "status": "PRESENT", "artifact_ref": ref,
                    "sha256": _sha(raw), "byte_length": len(raw),
                }
    interval = os.environ.get("HES_NEWS_MONITOR_INTERVAL_SECONDS")
    return {
        "schema": "hes_mother_runtime_inputs_v1",
        "code_root_identity": "repository_source_tree",
        "code_files": code_refs,
        "policy_config_files": configs,
        "news_monitor_interval_seconds": interval if interval is not None else "300",
        "news_monitor_interval_source": "ENVIRONMENT" if interval is not None else "DEFAULT",
    }


def capture_mother_raw_sources_v1(
    *,
    data_root: str | Path,
    market_data_provenance: Mapping[str, Any],
    news_context: Mapping[str, Any],
    precision_entry_context: Mapping[str, Any] | None = None,
    recovery_evidence_context: Mapping[str, Any] | None = None,
    artifact_root: str | Path | None = None,
    news_snapshot_path: str | Path | None = None,
    evaluation_stages: list[Mapping[str, Any]] | None = None,
    observed_at: str | datetime | None = None,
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
        raw, segment_package = _read_source_file(
            path, artifact_root=storage_root, timeframe=timeframe, source_root=root
        )
        rows = _read_jsonl(raw, timeframe)
        detail = timeframes.get(timeframe)
        if not isinstance(detail, Mapping):
            raise RawSourceCaptureError("MARKET_PROVENANCE_TIMEFRAME_MISSING:" + timeframe)
        expected_batch = detail.get("input_batch_sha256")
        actual_batch = canonical_market_batch_sha256(rows)
        if not isinstance(expected_batch, str) or actual_batch != expected_batch:
            raise RawSourceCaptureError("MARKET_RAW_BATCH_HASH_MISMATCH:" + timeframe)
        reference = (
            store_source_artifact(
                raw,
                root=storage_root,
                kind="market_candles",
                scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe},
            )
            if segment_package is None else None
        )
        receive_times = [row["observed_at"] for row in rows]
        market_sources[timeframe] = {
            "artifact_ref": reference,
            "source_package": segment_package,
            "logical_source_sha256": _sha(raw),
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

    precision_source: dict[str, Any] = {"status": "NOT_PROVIDED"}
    if isinstance(precision_entry_context, Mapping):
        precision_status = precision_entry_context.get("status")
        if precision_status == "READY":
            expected_precision_hash = precision_entry_context.get("input_batch_sha256")
            if not isinstance(expected_precision_hash, str) or len(expected_precision_hash) != 64:
                raise RawSourceCaptureError("PRECISION_1M_PROVENANCE_HASH_MISSING")
            precision_path = root / _PRECISION_FILE
            precision_raw, precision_package = _read_source_file(
                precision_path, artifact_root=storage_root, timeframe="1m", source_root=root
            )
            precision_rows = _read_jsonl(precision_raw, "1m")
            actual_precision_hash = canonical_market_batch_sha256(precision_rows)
            if actual_precision_hash != expected_precision_hash:
                raise RawSourceCaptureError("PRECISION_1M_RAW_BATCH_HASH_MISMATCH")
            precision_ref = (
                store_source_artifact(
                    precision_raw, root=storage_root, kind="market_candles",
                    scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
                )
                if precision_package is None else None
            )
            precision_source = {
                "status": "READY",
                "artifact_ref": precision_ref,
                "source_package": precision_package,
                "logical_source_sha256": _sha(precision_raw),
                "input_batch_sha256": actual_precision_hash,
                "record_count": len(precision_rows),
                "sequence_semantics": "opaque_uninterpreted",
            }
        else:
            precision_source = {
                "status": str(precision_status or "BLOCKED"),
                "reason": str(precision_entry_context.get("reason") or "PRECISION_1M_NOT_READY")[:160],
                "input_batch_sha256": precision_entry_context.get("input_batch_sha256"),
            }
            # A blocked precision feed is still a decision input: preserve its
            # exact bytes (even when stale, short, or malformed) so replay can
            # reproduce why the production reader blocked it.
            precision_path = root / _PRECISION_FILE
            if (
                precision_path.is_symlink()
                or any(parent.is_symlink() for parent in precision_path.parents if parent != root.parent)
            ):
                raise RawSourceCaptureError("PRECISION_1M_BLOCKED_SOURCE_UNSAFE_PATH")
            if precision_path.exists():
                if not precision_path.is_file():
                    raise RawSourceCaptureError("PRECISION_1M_BLOCKED_SOURCE_NOT_REGULAR")
                precision_raw, precision_package = _read_source_file(
                    precision_path, artifact_root=storage_root, timeframe="1m", source_root=root,
                )
                precision_ref = (
                    store_source_artifact(
                        precision_raw, root=storage_root, kind="market_candles",
                        scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
                    )
                    if precision_package is None else None
                )
                precision_source.update({
                    "source_file_state": "PRESENT",
                    "artifact_ref": precision_ref,
                    "source_package": precision_package,
                    "raw_source_sha256": _sha(precision_raw),
                    "byte_length": len(precision_raw),
                })
            else:
                precision_source["source_file_state"] = "MISSING"

    recovery_source: dict[str, Any] = {
        "status": str(recovery_evidence_context.get("status") or "NOT_PROVIDED")
        if isinstance(recovery_evidence_context, Mapping) else "NOT_PROVIDED",
        "artifact_ref": None,
    }
    recovery_path = root / "data/forward/gateio_1m_recovery_24h_evidence.json"
    if recovery_path.exists():
        recovery_raw = _read_plain_source_file(recovery_path, source_root=root)
        recovery_ref = store_source_artifact(
            recovery_raw, root=storage_root, kind="recovery_evidence",
            scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
        )
        recovery_source.update({
            "artifact_ref": recovery_ref,
            "raw_file_sha256": _sha(recovery_raw),
        })
        try:
            recovery_payload = json.loads(recovery_raw.decode("utf-8", errors="strict"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            recovery_payload = None
        if isinstance(recovery_payload, Mapping):
            recovery_source["evidence_sha256"] = recovery_payload.get("evidence_sha256")
            recovery_source["run_id"] = recovery_payload.get("run_id")
            if (
                isinstance(recovery_evidence_context, Mapping)
                and recovery_evidence_context.get("status") == "VERIFIED"
                and recovery_payload.get("evidence_sha256") != recovery_evidence_context.get("evidence_sha256")
            ):
                raise RawSourceCaptureError("RECOVERY_EVIDENCE_RAW_HASH_BINDING_MISMATCH")
            if (
                isinstance(recovery_evidence_context, Mapping)
                and recovery_evidence_context.get("status") == "VERIFIED"
            ):
                recovery_source["dependency_closure"] = capture_mother_recovery_dependency_closure_v1(
                    data_root=root, recovery_payload=recovery_payload,
                    artifact_root=storage_root,
                )
    elif recovery_source["status"] == "VERIFIED":
        raise RawSourceCaptureError("RECOVERY_EVIDENCE_FILE_MISSING")

    journal_input_path = root / "data/forward/trade_journal_v2.jsonl"
    decision_journal_input = _capture_decision_journal_input_v1(
        journal_path=journal_input_path,
        data_root=root,
        storage_root=storage_root,
        evaluation_stages=evaluation_stages,
        observed_at=observed_at,
    )

    if news_snapshot_path is None:
        configured = os.environ.get("HES_NEWS_MONITOR_SNAPSHOT")
        news_path = Path(configured) if configured else root / "news/news_brief_latest.json"
    else:
        news_path = Path(news_snapshot_path)
    news_raw = _read_plain_source_file(news_path, source_root=root if news_path.is_relative_to(root) else news_path.parent)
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
    runtime_inputs = _capture_mother_runtime_inputs_v1(
        data_root=root, artifact_root=storage_root,
    )
    return {
        "schema": SCHEMA,
        "market_sources": market_sources,
        "precision_source": precision_source,
        "precision_entry_context": dict(precision_entry_context)
        if isinstance(precision_entry_context, Mapping) else {"status": "NOT_PROVIDED"},
        "recovery_evidence_context": dict(recovery_evidence_context)
        if isinstance(recovery_evidence_context, Mapping) else {"status": "NOT_PROVIDED"},
        "recovery_source": recovery_source,
        "decision_journal_input": decision_journal_input,
        "runtime_inputs": runtime_inputs,
        "news_source": {
            "artifact_ref": news_reference,
            "snapshot_sha256": snapshot_hash,
            "brief_sha256": brief_hash,
            "last_poll_at": monitor.get("last_poll_at"),
        },
    }



def _recovery_replay_path_context_v1(restored_root: Path) -> dict[str, str]:
    """Read the exact archived absolute paths needed to validate a relocated recovery bundle."""
    manifest_relative = (
        "data/forward/gateio_1m_recovery_24h/candidate_collector_manifest.json"
    )
    try:
        manifest = json.loads(
            _recovery_read_confined(restored_root, manifest_relative).decode("utf-8", errors="strict")
        )
    except (OSError, UnicodeError, json.JSONDecodeError, RawSourceCaptureError) as exc:
        raise RawSourceCaptureError("RECOVERY_REPLAY_COLLECTOR_MANIFEST_INVALID") from exc
    properties = manifest.get("properties") if isinstance(manifest, Mapping) else None
    if not isinstance(properties, Mapping):
        raise RawSourceCaptureError("RECOVERY_REPLAY_COLLECTOR_PROPERTIES_MISSING")
    market_root = manifest.get("candidate_root")
    release_root = properties.get("WorkingDirectory")
    if not isinstance(market_root, str) or not isinstance(release_root, str):
        raise RawSourceCaptureError("RECOVERY_REPLAY_RECORDED_PATHS_MISSING")
    return {
        "recorded_market_data_root": market_root,
        "recorded_release_dir": release_root,
    }

def verify_mother_raw_sources_v1(
    evidence: Mapping[str, Any],
    *,
    artifact_root: str | Path,
    observed_at: str | datetime | None = None,
    evaluation_stages: list[Mapping[str, Any]] | None = None,
    journal_event: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve raw sources; with a Journal event, replay the complete live Mother pipeline."""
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
            package = detail.get("source_package")
            if package is not None:
                if reference is not None:
                    raise RawSourceCaptureError("RAW_SOURCE_MARKET_REFERENCE_AMBIGUOUS:" + timeframe)
                raw = _resolve_segment_package(
                    package, artifact_root=artifact_root, timeframe=timeframe
                )
            else:
                if not isinstance(reference, Mapping):
                    raise RawSourceCaptureError("RAW_SOURCE_MARKET_ARTIFACT_MISSING:" + timeframe)
                raw = resolve_source_artifact(
                    reference, root=artifact_root, expected_kind="market_candles",
                    expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe},
                )
            source_digest = _sha(raw)
            if source_digest != detail.get("logical_source_sha256"):
                raise RawSourceCaptureError("RAW_SOURCE_LOGICAL_HASH_MISMATCH:" + timeframe)
            rows = _read_jsonl(raw, timeframe)
            if canonical_market_batch_sha256(rows) != detail.get("input_batch_sha256"):
                raise RawSourceCaptureError("RAW_SOURCE_REPLAY_BATCH_HASH_MISMATCH:" + timeframe)
            if len(rows) != detail.get("record_count"):
                raise RawSourceCaptureError("RAW_SOURCE_REPLAY_RECORD_COUNT_MISMATCH:" + timeframe)
            expected_event_range = {
                "first_open_time": rows[0]["open_time"],
                "last_close_time": rows[-1]["close_time"],
            }
            expected_receive_range = {
                "first_observed_at": rows[0]["observed_at"],
                "last_observed_at": rows[-1]["observed_at"],
            }
            if detail.get("event_time_range") != expected_event_range:
                raise RawSourceCaptureError("RAW_SOURCE_EVENT_TIME_RANGE_MISMATCH:" + timeframe)
            if detail.get("receive_time_range") != expected_receive_range:
                raise RawSourceCaptureError("RAW_SOURCE_RECEIVE_TIME_RANGE_MISMATCH:" + timeframe)
            if detail.get("sequence_semantics") != "opaque_uninterpreted":
                raise RawSourceCaptureError("RAW_SOURCE_SEQUENCE_POLICY_INVALID")
            verified[timeframe] = source_digest
        precision = evidence.get("precision_source", {"status": "NOT_PROVIDED"})
        precision_digest = None
        if not isinstance(precision, Mapping):
            raise RawSourceCaptureError("RAW_SOURCE_PRECISION_CONTEXT_INVALID")
        precision_context = evidence.get("precision_entry_context")
        if isinstance(precision_context, Mapping) and precision_context.get("status") != precision.get("status"):
            raise RawSourceCaptureError("RAW_SOURCE_PRECISION_CONTEXT_STATUS_MISMATCH")
        if precision.get("status") == "READY":
            precision_ref = precision.get("artifact_ref")
            precision_package = precision.get("source_package")
            if precision_package is not None:
                precision_raw = _resolve_segment_package(
                    precision_package, artifact_root=artifact_root, timeframe="1m"
                )
            else:
                precision_raw = resolve_source_artifact(
                    precision_ref, root=artifact_root, expected_kind="market_candles",
                    expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
                )
            precision_rows = _read_jsonl(precision_raw, "1m")
            precision_digest = _sha(precision_raw)
            if (
                precision_digest != precision.get("logical_source_sha256")
                or canonical_market_batch_sha256(precision_rows) != precision.get("input_batch_sha256")
                or len(precision_rows) != precision.get("record_count")
                or precision.get("sequence_semantics") != "opaque_uninterpreted"
                or (
                    isinstance(precision_context, Mapping)
                    and precision_context.get("input_batch_sha256") != precision.get("input_batch_sha256")
                )
            ):
                raise RawSourceCaptureError("RAW_SOURCE_PRECISION_1M_REPLAY_MISMATCH")
        elif precision.get("status") == "BLOCKED":
            source_state = precision.get("source_file_state", "NOT_CAPTURED_LEGACY")
            if source_state == "PRESENT":
                blocked_package = precision.get("source_package")
                blocked_raw = (
                    _resolve_segment_package(
                        blocked_package, artifact_root=artifact_root, timeframe="1m",
                    )
                    if blocked_package is not None else resolve_source_artifact(
                        precision.get("artifact_ref"), root=artifact_root,
                        expected_kind="market_candles",
                        expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
                    )
                )
                if (
                    _sha(blocked_raw) != precision.get("raw_source_sha256")
                    or len(blocked_raw) != precision.get("byte_length")
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_BLOCKED_PRECISION_BYTES_MISMATCH")
                precision_digest = _sha(blocked_raw)
            elif source_state == "MISSING":
                if precision.get("artifact_ref") is not None:
                    raise RawSourceCaptureError("RAW_SOURCE_BLOCKED_PRECISION_UNEXPECTED_ARTIFACT")
            elif source_state == "NOT_CAPTURED_LEGACY":
                if precision.get("artifact_ref") is not None:
                    raise RawSourceCaptureError("RAW_SOURCE_BLOCKED_PRECISION_LEGACY_ARTIFACT_INVALID")
            else:
                raise RawSourceCaptureError("RAW_SOURCE_BLOCKED_PRECISION_FILE_STATE_INVALID")
        elif precision.get("status") == "NOT_PROVIDED":
            if precision.get("artifact_ref") is not None:
                raise RawSourceCaptureError("RAW_SOURCE_PRECISION_UNEXPECTED_ARTIFACT")
        else:
            raise RawSourceCaptureError("RAW_SOURCE_PRECISION_STATUS_INVALID")
        recovery_closure_result: dict[str, Any] = {"status": "NOT_REQUIRED"}
        recovery = evidence.get("recovery_evidence_context", {"status": "NOT_PROVIDED"})
        recovery_context = evidence.get("recovery_evidence_context")
        if (
            not isinstance(recovery, Mapping)
            or recovery.get("status") not in {"VERIFIED", "BLOCKED", "NOT_PROVIDED"}
            or (
                isinstance(recovery_context, Mapping)
                and recovery_context.get("status") != recovery.get("status")
            )
        ):
            raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_CONTEXT_INVALID")
        recovery_source = evidence.get("recovery_source", {"status": "NOT_PROVIDED", "artifact_ref": None})
        if not isinstance(recovery_source, Mapping):
            raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_ARTIFACT_INVALID")
        if recovery_source.get("status") != recovery.get("status"):
            raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_STATUS_MISMATCH")
        recovery_ref = recovery_source.get("artifact_ref")
        if recovery_ref is not None:
            recovery_raw = resolve_source_artifact(
                recovery_ref, root=artifact_root, expected_kind="recovery_evidence",
                expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
            )
            if _sha(recovery_raw) != recovery_source.get("raw_file_sha256"):
                raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_FILE_HASH_MISMATCH")
            try:
                recovery_payload = json.loads(recovery_raw.decode("utf-8", errors="strict"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_FILE_INVALID") from exc
            if not isinstance(recovery_payload, Mapping):
                raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_PAYLOAD_INVALID")
            unsigned_recovery = dict(recovery_payload)
            recovery_digest = unsigned_recovery.pop("evidence_sha256", None)
            computed_recovery_digest = hashlib.sha256(json.dumps(
                unsigned_recovery, sort_keys=True, separators=(",", ":"),
                ensure_ascii=True, allow_nan=False,
            ).encode("utf-8")).hexdigest()
            if (
                recovery_digest != computed_recovery_digest
                or recovery_payload.get("evidence_sha256") != recovery_source.get("evidence_sha256")
                or recovery_payload.get("run_id") != recovery_source.get("run_id")
            ):
                raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_PAYLOAD_MISMATCH")
            recovery_context = evidence.get("recovery_evidence_context")
            if (
                isinstance(recovery_context, Mapping)
                and recovery_context.get("status") == "VERIFIED"
                and recovery_context.get("evidence_sha256") != recovery_source.get("evidence_sha256")
            ):
                raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_CONTEXT_HASH_MISMATCH")
            if recovery_source.get("status") == "VERIFIED" and journal_event is None:
                closure = recovery_source.get("dependency_closure")
                if not isinstance(closure, Mapping):
                    raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_DEPENDENCY_CLOSURE_MISSING")
                if observed_at is None:
                    raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_REPLAY_CLOCK_MISSING")
                try:
                    replay_clock = (
                        observed_at if isinstance(observed_at, datetime)
                        else datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
                    )
                    if replay_clock.tzinfo is None or replay_clock.utcoffset() is None:
                        raise ValueError("timezone required")
                except (TypeError, ValueError) as exc:
                    raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_REPLAY_CLOCK_INVALID") from exc
                with tempfile.TemporaryDirectory(prefix="hes-mother-recovery-replay-") as temp_dir:
                    restored_root = Path(temp_dir) / "restored"
                    restore_mother_recovery_dependency_closure_v1(
                        closure, artifact_root=artifact_root,
                        destination_root=restored_root,
                    )
                    evidence_path = restored_root / "data/forward/gateio_1m_recovery_24h_evidence.json"
                    evidence_path.parent.mkdir(parents=True, exist_ok=True)
                    evidence_path.write_bytes(recovery_raw)
                    os.chmod(evidence_path, 0o444)
                    recovery_artifact_dir = restored_root / "data/forward/gateio_1m_recovery_24h"
                    release_dir = restored_root / "releases" / str(closure.get("candidate_head"))
                    replay_path_context = _recovery_replay_path_context_v1(restored_root)
                    os.chmod(recovery_artifact_dir, 0o555)
                    os.chmod(release_dir, 0o555)
                    try:
                        from core.paper.strategy_v2_execution_gate import verify_gateio_1m_recovery_evidence
                        verified_recovery = verify_gateio_1m_recovery_evidence(
                            evidence_path, data_root=restored_root, now=replay_clock,
                            replay_path_context=replay_path_context,
                        )
                    finally:
                        for directory in sorted(
                            (item for item in restored_root.rglob("*") if item.is_dir()),
                            key=lambda item: len(item.parts), reverse=True,
                        ):
                            try:
                                os.chmod(directory, 0o755)
                            except OSError:
                                pass
                        try:
                            os.chmod(restored_root, 0o755)
                        except OSError:
                            pass
                    expected_artifact_hashes = {
                        name: item.get("sha256")
                        for name, item in recovery_payload.get("artifacts", {}).items()
                        if isinstance(item, Mapping)
                    }
                    if (
                        verified_recovery.get("status") != "VERIFIED"
                        or verified_recovery.get("evidence_sha256") != recovery_source.get("evidence_sha256")
                        or verified_recovery.get("run_id") != recovery_source.get("run_id")
                        or verified_recovery.get("candidate_head") != closure.get("candidate_head")
                        or verified_recovery.get("release_manifest_sha256") != closure.get("release_manifest_sha256")
                        or verified_recovery.get("artifacts") != expected_artifact_hashes
                    ):
                        raise RawSourceCaptureError(
                            "RAW_SOURCE_RECOVERY_REPLAY_MISMATCH:"
                            + str(verified_recovery.get("reason", verified_recovery.get("status", "UNKNOWN")))
                        )
                    recovery_closure_result = {
                        "status": "VERIFIED",
                        "run_id": verified_recovery.get("run_id"),
                        "evidence_sha256": verified_recovery.get("evidence_sha256"),
                        "candidate_head": verified_recovery.get("candidate_head"),
                        "release_manifest_sha256": verified_recovery.get("release_manifest_sha256"),
                        "artifact_hashes": verified_recovery.get("artifacts"),
                    }
        elif recovery_source.get("status") == "VERIFIED":
            raise RawSourceCaptureError("RAW_SOURCE_RECOVERY_ARTIFACT_MISSING")
        decision_journal_input = evidence.get(
            "decision_journal_input", {"status": "NOT_PROVIDED"}
        )
        if not isinstance(decision_journal_input, Mapping) or decision_journal_input.get("status") not in {
            "PRESENT", "MISSING", "EMPTY", "UNSAFE_PATH", "NOT_PROVIDED"
        }:
            raise RawSourceCaptureError("RAW_SOURCE_DECISION_JOURNAL_INPUT_INVALID")
        journal_projection_context = _resolve_decision_journal_projection_v1(
            decision_journal_input, artifact_root=artifact_root
        )
        evaluation_replay_status = "DEFERRED_TO_FULL_RUNTIME_REPLAY" if journal_event is not None else "NOT_PRESENT"
        stage_rows = evaluation_stages if isinstance(evaluation_stages, list) else []
        evaluation_stage_rows = [
            stage for stage in stage_rows
            if isinstance(stage, Mapping) and stage.get("agent") == "evaluation"
        ]
        if journal_event is None and decision_journal_input.get("status") != "NOT_PROVIDED" and evaluation_stage_rows:
            if len(evaluation_stage_rows) != 1 or observed_at is None:
                raise RawSourceCaptureError("RAW_SOURCE_EVALUATION_REPLAY_CONTEXT_MISSING")
            try:
                replay_clock = (
                    observed_at if isinstance(observed_at, datetime)
                    else datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
                )
                if replay_clock.tzinfo is None or replay_clock.utcoffset() is None:
                    raise ValueError("timezone required")
            except (TypeError, ValueError) as exc:
                raise RawSourceCaptureError("RAW_SOURCE_EVALUATION_REPLAY_CLOCK_INVALID") from exc
            with tempfile.TemporaryDirectory(prefix="hes-mother-journal-replay-") as temp_dir:
                replay_journal_path = Path(temp_dir) / "data/forward/trade_journal_v2.jsonl"
                status = decision_journal_input.get("status")
                if status in {"PRESENT", "EMPTY"}:
                    replay_journal_path.parent.mkdir(parents=True, exist_ok=True)
                elif status == "UNSAFE_PATH":
                    replay_journal_path.parent.mkdir(parents=True, exist_ok=True)
                    replay_journal_path.mkdir()
                from core.orchestration.mother_runtime_specialists_v1 import (
                    EvaluationSpecialistV1, LiveMarketContextV1,
                )
                replay_market = LiveMarketContextV1(
                    data_root=temp_dir, observed_at=replay_clock,
                    journal_path=replay_journal_path,
                    journal_projection_context=journal_projection_context,
                )
                replay_result = EvaluationSpecialistV1(replay_market).evaluate({})
                expected_stage = evaluation_stage_rows[0]
                actual_stage = {
                    "agent": replay_result.agent,
                    "agent_version": replay_result.agent_version,
                    "state": replay_result.state,
                    "reason_codes": list(replay_result.reason_codes),
                    "evidence_refs": list(replay_result.evidence_refs),
                }
                expected_projection = {
                    key: expected_stage.get(key)
                    for key in ("agent", "agent_version", "state", "reason_codes", "evidence_refs")
                }
                if actual_stage != expected_projection:
                    raise RawSourceCaptureError("RAW_SOURCE_EVALUATION_STAGE_REPLAY_MISMATCH")
                evaluation_replay_status = "VERIFIED"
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
        runtime_inputs = evidence.get("runtime_inputs")
        runtime_inputs_status = "NOT_PRESENT_LEGACY_EVENT"
        runtime_code_sha256 = None
        if runtime_inputs is not None:
            if (
                not isinstance(runtime_inputs, Mapping)
                or runtime_inputs.get("schema") != "hes_mother_runtime_inputs_v1"
                or runtime_inputs.get("code_root_identity") != "repository_source_tree"
                or not isinstance(runtime_inputs.get("code_files"), Mapping)
                or set(runtime_inputs["code_files"]) != set(_MOTHER_RUNTIME_CODE_FILES)
                or not isinstance(runtime_inputs.get("policy_config_files"), Mapping)
                or set(runtime_inputs["policy_config_files"]) != set(_MOTHER_RUNTIME_CONFIG_FILES)
            ):
                raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_INPUTS_SCHEMA_INVALID")
            runtime_scope = {
                "source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None,
            }
            code_root = Path(__file__).resolve().parents[1]
            code_digests: dict[str, str] = {}
            for relative, item in runtime_inputs["code_files"].items():
                if not isinstance(item, Mapping):
                    raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CODE_ENTRY_INVALID")
                stored_code = resolve_source_artifact(
                    item.get("artifact_ref"), root=artifact_root,
                    expected_kind="runtime_code", expected_scope=runtime_scope,
                )
                current_code = _recovery_read_confined(code_root, relative)
                if (
                    _sha(stored_code) != item.get("sha256")
                    or len(stored_code) != item.get("byte_length")
                    or current_code != stored_code
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CODE_IDENTITY_MISMATCH:" + relative)
                code_digests[relative] = item["sha256"]
            for relative, item in runtime_inputs["policy_config_files"].items():
                if not isinstance(item, Mapping) or item.get("status") not in {
                    "PRESENT", "MISSING", "EMPTY", "UNSAFE_PATH",
                }:
                    raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CONFIG_ENTRY_INVALID")
                status = item.get("status")
                config_ref = item.get("artifact_ref")
                if status == "PRESENT":
                    config_raw = resolve_source_artifact(
                        config_ref, root=artifact_root,
                        expected_kind="runtime_config", expected_scope=runtime_scope,
                    )
                    if (
                        _sha(config_raw) != item.get("sha256")
                        or len(config_raw) != item.get("byte_length")
                    ):
                        raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CONFIG_DIGEST_MISMATCH")
                elif config_ref is not None:
                    raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CONFIG_UNEXPECTED_ARTIFACT")
                if status == "UNSAFE_PATH":
                    raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_CONFIG_ORIGIN_UNSAFE")
            interval = runtime_inputs.get("news_monitor_interval_seconds")
            if not isinstance(interval, str) or not interval or interval.strip() != interval:
                raise RawSourceCaptureError("RAW_SOURCE_RUNTIME_NEWS_INTERVAL_INVALID")
            runtime_code_sha256 = _sha(_canonical(code_digests))
            runtime_inputs_status = "VERIFIED"

        full_runtime_replay: dict[str, Any] | None = None
        if journal_event is not None:
            full_runtime_replay = replay_mother_runtime_pipeline_v1(
                evidence, journal_event=journal_event, artifact_root=artifact_root,
            )
            if full_runtime_replay.get("status") != "VERIFIED":
                raise RawSourceCaptureError(
                    "RAW_SOURCE_FULL_MOTHER_REPLAY_"
                    + str(full_runtime_replay.get("reason_code", "UNVERIFIABLE"))
                )
            if recovery.get("status") == "VERIFIED":
                if (
                    full_runtime_replay.get("recovery_status") != "VERIFIED"
                    or full_runtime_replay.get("recovery_evidence_sha256") != recovery_source.get("evidence_sha256")
                    or full_runtime_replay.get("recovery_dependency_closure_status") != "VERIFIED"
                    or not isinstance(full_runtime_replay.get("recovery_dependency_closure"), Mapping)
                ):
                    raise RawSourceCaptureError("RAW_SOURCE_FULL_REPLAY_RECOVERY_PROJECTION_MISMATCH")
                recovery_closure_result = dict(full_runtime_replay["recovery_dependency_closure"])
            evaluation_replay_status = "VERIFIED"

        return {
            "status": "VERIFIED",
            "market_artifact_sha256": verified,
            "news_artifact_sha256": news_ref["sha256"],
            "precision_source_status": precision.get("status"),
            "precision_source_file_state": precision.get("source_file_state", "NOT_CAPTURED_LEGACY"),
            "precision_source_sha256": precision_digest,
            "recovery_evidence_status": recovery.get("status"),
            "recovery_evidence_file_sha256": recovery_source.get("raw_file_sha256"),
            "recovery_dependency_closure_status": recovery_closure_result.get("status"),
            "recovery_dependency_closure": recovery_closure_result,
            "decision_journal_input_status": decision_journal_input.get("status"),
            "decision_journal_input_sha256": decision_journal_input.get("raw_file_sha256"),
            "evaluation_replay_status": evaluation_replay_status,
            "runtime_inputs_status": runtime_inputs_status,
            "runtime_code_sha256": runtime_code_sha256,
            "full_mother_replay_status": full_runtime_replay.get("status")
            if full_runtime_replay else "NOT_REQUESTED",
            "recomputed_stage_agents": full_runtime_replay.get("stage_agents")
            if full_runtime_replay else [],
            "recomputed_trace_id": full_runtime_replay.get("trace_id")
            if full_runtime_replay else None,
            "recomputed_audit_sha256": full_runtime_replay.get("audit_sha256")
            if full_runtime_replay else None,
        }
    except (SourceArtifactError, RawSourceCaptureError, KeyError, TypeError, ValueError, OSError) as exc:
        return {
            "status": "UNVERIFIABLE",
            "reason_code": str(exc)[:160] or "RAW_SOURCE_REPLAY_INVALID",
        }



def _restore_runtime_source_file_v1(
    detail: Mapping[str, Any], *, timeframe: str, artifact_root: str | Path,
    destination_root: Path, relative_path: str,
) -> bytes:
    """Restore one market source with descriptor-relative, no-follow writes."""
    relative = Path(relative_path)
    if (
        relative.is_absolute() or not relative.parts
        or chr(92) in os.fspath(relative_path)
        or any(part in ("", ".", "..") for part in relative.parts)
    ):
        raise RawSourceCaptureError("FULL_REPLAY_DESTINATION_PATH_INVALID")
    scope = {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframe": timeframe,
    }
    package = detail.get("source_package")

    def _write_confined(path: Path, raw: bytes) -> None:
        try:
            write_confined_file(destination_root, path, raw, mode=0o444)
        except SourceArtifactError as exc:
            raise RawSourceCaptureError("FULL_REPLAY_DESTINATION_UNSAFE:" + str(exc)) from exc

    if package is None:
        raw = resolve_source_artifact(
            detail.get("artifact_ref"), root=artifact_root,
            expected_kind="market_candles", expected_scope=scope,
        )
        _write_confined(relative, raw)
        return raw

    logical_raw = _resolve_segment_package(
        package, artifact_root=artifact_root, timeframe=timeframe
    )
    if package.get("source_name") != relative.name:
        raise RawSourceCaptureError("FULL_REPLAY_SEGMENT_SOURCE_NAME_MISMATCH")
    manifest_raw = resolve_source_artifact(
        package.get("manifest_ref"), root=artifact_root,
        expected_kind="market_segment_manifest", expected_scope=scope,
    )
    segment_dir = relative.with_name(relative.name + ".segments")
    _write_confined(segment_dir / "manifest.json", manifest_raw)
    for item in package.get("segments", []):
        if not isinstance(item, Mapping):
            raise RawSourceCaptureError("FULL_REPLAY_SEGMENT_ENTRY_INVALID")
        filename = item.get("file")
        if (
            not isinstance(filename, str) or not filename
            or Path(filename).name != filename or filename in {".", ".."}
        ):
            raise RawSourceCaptureError("FULL_REPLAY_SEGMENT_FILENAME_INVALID")
        compressed = resolve_source_artifact(
            item.get("compressed_ref"), root=artifact_root,
            expected_kind="market_segment", expected_scope=scope,
        )
        _write_confined(segment_dir / filename, compressed)
    hot_ref = package.get("hot_tail_ref")
    hot_raw = resolve_source_artifact(
        hot_ref, root=artifact_root, expected_kind="market_candles",
        expected_scope=scope,
    ) if hot_ref is not None else b""
    _write_confined(relative, hot_raw)
    if _resolve_segment_package(package, artifact_root=artifact_root, timeframe=timeframe) != logical_raw:
        raise RawSourceCaptureError("FULL_REPLAY_SEGMENT_LOGICAL_STREAM_CHANGED")
    return logical_raw


def replay_mother_runtime_pipeline_v1(
    evidence: Mapping[str, Any], *, journal_event: Mapping[str, Any],
    artifact_root: str | Path,
) -> dict[str, Any]:
    """Rebuild the original persisted inputs and execute the real seven-agent Mother path."""
    try:
        if not isinstance(journal_event, Mapping):
            raise RawSourceCaptureError("FULL_REPLAY_JOURNAL_EVENT_INVALID")
        observed_value = journal_event.get("observed_at")
        observed = (
            observed_value if isinstance(observed_value, datetime)
            else datetime.fromisoformat(str(observed_value).replace("Z", "+00:00"))
        )
        if observed.tzinfo is None or observed.utcoffset() is None:
            raise RawSourceCaptureError("FULL_REPLAY_CLOCK_NOT_TIMEZONE_AWARE")
        observed = observed.astimezone(timezone.utc)

        runtime_inputs = evidence.get("runtime_inputs")
        if not isinstance(runtime_inputs, Mapping):
            raise RawSourceCaptureError("FULL_REPLAY_RUNTIME_INPUTS_MISSING")
        precision = evidence.get("precision_source")
        if not isinstance(precision, Mapping) or precision.get("status") not in {"READY", "BLOCKED"}:
            raise RawSourceCaptureError("FULL_REPLAY_PRECISION_SOURCE_NOT_REPRODUCIBLE")
        journal_input = evidence.get("decision_journal_input")
        if not isinstance(journal_input, Mapping) or journal_input.get("status") not in {
            "PRESENT", "MISSING", "EMPTY", "UNSAFE_PATH",
        }:
            raise RawSourceCaptureError("FULL_REPLAY_PRIOR_JOURNAL_STATE_NOT_REPRODUCIBLE")
        journal_projection_context = _resolve_decision_journal_projection_v1(
            journal_input, artifact_root=artifact_root
        )

        with tempfile.TemporaryDirectory(prefix="hes-mother-full-replay-") as temp_dir:
            root = Path(temp_dir) / "runtime-root"
            recovery = evidence.get("recovery_source", {})
            recovery_raw = None
            recovery_path_context = None
            recovery_protected_dirs: list[Path] = []
            if isinstance(recovery, Mapping) and recovery.get("artifact_ref") is not None:
                recovery_raw = resolve_source_artifact(
                    recovery.get("artifact_ref"), root=artifact_root,
                    expected_kind="recovery_evidence",
                    expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
                )
            if isinstance(recovery, Mapping) and recovery.get("status") == "VERIFIED":
                closure = recovery.get("dependency_closure")
                if not isinstance(closure, Mapping):
                    raise RawSourceCaptureError("FULL_REPLAY_RECOVERY_CLOSURE_MISSING")
                restore_mother_recovery_dependency_closure_v1(
                    closure, artifact_root=artifact_root, destination_root=root,
                )
                recovery_path_context = _recovery_replay_path_context_v1(root)
            else:
                root.mkdir(parents=True, exist_ok=False)

            market = evidence.get("market_sources")
            if not isinstance(market, Mapping) or set(market) != set(_MARKET_FILES):
                raise RawSourceCaptureError("FULL_REPLAY_MARKET_SOURCES_INVALID")
            for timeframe, relative in _MARKET_FILES.items():
                detail = market.get(timeframe)
                if not isinstance(detail, Mapping):
                    raise RawSourceCaptureError("FULL_REPLAY_MARKET_SOURCE_MISSING:" + timeframe)
                _restore_runtime_source_file_v1(
                    detail, timeframe=timeframe, artifact_root=artifact_root,
                    destination_root=root, relative_path=relative,
                )

            precision_path = root / _PRECISION_FILE
            if precision.get("status") == "READY":
                _restore_runtime_source_file_v1(
                    precision, timeframe="1m", artifact_root=artifact_root,
                    destination_root=root, relative_path=_PRECISION_FILE,
                )
            elif precision.get("source_file_state") == "PRESENT":
                _restore_runtime_source_file_v1(
                    precision, timeframe="1m", artifact_root=artifact_root,
                    destination_root=root, relative_path=_PRECISION_FILE,
                )
            elif precision.get("source_file_state") == "MISSING":
                pass
            else:
                raise RawSourceCaptureError("FULL_REPLAY_BLOCKED_PRECISION_STATE_NOT_REPRODUCIBLE")

            if recovery_raw is not None:
                recovery_path = root / "data/forward/gateio_1m_recovery_24h_evidence.json"
                recovery_path.parent.mkdir(parents=True, exist_ok=True)
                recovery_path.write_bytes(recovery_raw)
                os.chmod(recovery_path, 0o444)

            news = evidence.get("news_source")
            if not isinstance(news, Mapping):
                raise RawSourceCaptureError("FULL_REPLAY_NEWS_SOURCE_MISSING")
            news_raw = resolve_source_artifact(
                news.get("artifact_ref"), root=artifact_root,
                expected_kind="news_snapshot",
                expected_scope={"source": "hes_news_monitor", "symbol": "GLOBAL", "timeframe": None},
            )
            news_path = root / "news/news_brief_latest.json"
            news_path.parent.mkdir(parents=True, exist_ok=True)
            news_path.write_bytes(news_raw)

            journal_path = root / "data/forward/trade_journal_v2.jsonl"
            journal_status = journal_input.get("status")
            if journal_status in {"PRESENT", "EMPTY"}:
                # The exact Evaluation input is restored from its compact immutable projection.
                journal_path.parent.mkdir(parents=True, exist_ok=True)
            elif journal_status == "UNSAFE_PATH":
                journal_path.parent.mkdir(parents=True, exist_ok=True)
                journal_path.mkdir()
            # MISSING is represented by the absence of the exact journal path.

            runtime_scope = {
                "source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None,
            }
            for relative, item in runtime_inputs.get("policy_config_files", {}).items():
                if not isinstance(item, Mapping):
                    raise RawSourceCaptureError("FULL_REPLAY_POLICY_CONFIG_ENTRY_INVALID")
                status = item.get("status")
                config_path = root / relative
                if status == "PRESENT":
                    config_raw = resolve_source_artifact(
                        item.get("artifact_ref"), root=artifact_root,
                        expected_kind="runtime_config", expected_scope=runtime_scope,
                    )
                    config_path.parent.mkdir(parents=True, exist_ok=True)
                    config_path.write_bytes(config_raw)
                elif status == "EMPTY":
                    config_path.parent.mkdir(parents=True, exist_ok=True)
                    config_path.write_bytes(b"")
                elif status == "MISSING":
                    pass
                else:
                    raise RawSourceCaptureError("FULL_REPLAY_POLICY_CONFIG_STATE_UNSAFE")

            env_keys = (
                "HES_NEWS_MONITOR_SNAPSHOT",
                "HES_NEWS_MONITOR_INTERVAL_SECONDS",
                "HES_TRADE_JOURNAL_PATH",
            )
            previous_env = {key: os.environ.get(key) for key in env_keys}
            try:
                os.environ["HES_NEWS_MONITOR_SNAPSHOT"] = str(news_path)
                os.environ["HES_NEWS_MONITOR_INTERVAL_SECONDS"] = str(
                    runtime_inputs.get("news_monitor_interval_seconds")
                )
                os.environ["HES_TRADE_JOURNAL_PATH"] = str(journal_path)
                if recovery_path_context is not None:
                    recovery_protected_dirs = [
                        root / "data/forward/gateio_1m_recovery_24h",
                        root / "releases" / str(recovery.get("dependency_closure", {}).get("candidate_head")),
                    ]
                    for directory in recovery_protected_dirs:
                        os.chmod(directory, 0o555)
                from web.mother_runtime_dashboard_view import read_mother_runtime_dashboard
                payload = read_mother_runtime_dashboard(
                    data_root=root, journal_path=journal_path, now=observed,
                    recovery_replay_path_context=recovery_path_context,
                    journal_projection_context=journal_projection_context,
                )
            finally:
                for key, value in previous_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
                for directory in recovery_protected_dirs:
                    try:
                        os.chmod(directory, 0o755)
                    except OSError:
                        pass

            stored_evidence = journal_event.get("gate_evidence")
            if not isinstance(stored_evidence, Mapping):
                raise RawSourceCaptureError("FULL_REPLAY_STORED_EVIDENCE_INVALID")
            stored_recovery_projection = stored_evidence.get("recovery_evidence")
            recomputed_recovery_projection = payload.get("recovery_evidence")
            if recomputed_recovery_projection != stored_recovery_projection:
                actual_recovery = recomputed_recovery_projection if isinstance(recomputed_recovery_projection, Mapping) else {}
                expected_recovery = stored_recovery_projection if isinstance(stored_recovery_projection, Mapping) else {}
                differing_recovery_fields = sorted(
                    key for key in set(actual_recovery) | set(expected_recovery)
                    if actual_recovery.get(key) != expected_recovery.get(key)
                )
                raise RawSourceCaptureError(
                    "FULL_REPLAY_RECOVERY_PROJECTION_MISMATCH:"
                    + str(actual_recovery.get("status")) + ":" + str(actual_recovery.get("reason"))
                    + ":" + ",".join(differing_recovery_fields[:8])
                )
            from scripts.ops.mother_decision_journal_writer_v1 import build_mother_journal_record
            recomputed = build_mother_journal_record(payload)
            stored_evidence = journal_event.get("gate_evidence")
            if not isinstance(stored_evidence, Mapping):
                raise RawSourceCaptureError("FULL_REPLAY_STORED_EVIDENCE_INVALID")
            expected_evidence = {
                key: value for key, value in stored_evidence.items()
                if key != "raw_source_artifacts"
            }
            if recomputed.get("gate_evidence") != expected_evidence:
                actual_evidence = recomputed.get("gate_evidence", {})
                for key, value in actual_evidence.items():
                    if expected_evidence.get(key) != value:
                        if key == "audit_sha256":
                            actual_stages = actual_evidence.get("stages", [])
                            expected_stages = expected_evidence.get("stages", [])
                            if isinstance(actual_stages, list) and isinstance(expected_stages, list):
                                for actual_stage, expected_stage in zip(actual_stages, expected_stages):
                                    if actual_stage != expected_stage:
                                        agent = str(actual_stage.get("agent", "unknown"))
                                        differing = sorted(
                                            field for field in set(actual_stage) | set(expected_stage)
                                            if actual_stage.get(field) != expected_stage.get(field)
                                        )
                                        if "evidence_refs" in differing:
                                            actual_refs = actual_stage.get("evidence_refs", [])
                                            expected_refs = expected_stage.get("evidence_refs", [])
                                            actual_set = set(actual_refs) if isinstance(actual_refs, list) else set()
                                            expected_set = set(expected_refs) if isinstance(expected_refs, list) else set()
                                            ref_delta = sorted(actual_set ^ expected_set)
                                            raise RawSourceCaptureError(
                                                "FULL_REPLAY_STAGE_EVIDENCE_REFS_MISMATCH:"
                                                + agent + ":" + "|".join(ref_delta[:6])
                                            )
                                        raise RawSourceCaptureError(
                                            "FULL_REPLAY_STAGE_PROJECTION_MISMATCH:"
                                            + agent + ":" + ",".join(differing)
                                        )
                            raise RawSourceCaptureError(
                                "FULL_REPLAY_AUDIT_HASH_MISMATCH:"
                                + str(actual_evidence.get("trace_id")) + ":"
                                + str(expected_evidence.get("trace_id"))
                            )
                        raise RawSourceCaptureError("FULL_REPLAY_EVIDENCE_PROJECTION_MISMATCH:" + str(key))
                raise RawSourceCaptureError("FULL_REPLAY_EVIDENCE_PROJECTION_SET_MISMATCH")

            # The writer wraps the deterministic base ID with the complete
            # raw-source envelope hash after capture. Reconstruct that exact
            # second-stage identity here; comparing only the base ID is wrong.
            raw_source_digest = hashlib.sha256(json.dumps(
                evidence, sort_keys=True, separators=(",", ":"),
                ensure_ascii=True, allow_nan=False,
            ).encode("utf-8")).hexdigest()
            if journal_event.get("source_artifacts_sha256") != raw_source_digest:
                raise RawSourceCaptureError("FULL_REPLAY_RAW_SOURCE_ENVELOPE_HASH_MISMATCH")
            expected_event_id = "hes-mother-" + _sha(_canonical({
                "prior_event_id": recomputed.get("event_id"),
                "raw_source_artifacts_sha256": raw_source_digest,
            }))
            if journal_event.get("event_id") != expected_event_id:
                raise RawSourceCaptureError("FULL_REPLAY_JOURNAL_PROJECTION_MISMATCH:event_id")
            excluded = {
                "event_id", "gate_evidence", "gate_evidence_sha256",
                "event_sha256", "source_hashes",
            }
            for key, value in recomputed.items():
                if key in excluded:
                    continue
                if journal_event.get(key) != value:
                    raise RawSourceCaptureError("FULL_REPLAY_JOURNAL_PROJECTION_MISMATCH:" + key)
            stored_hashes = journal_event.get("source_hashes")
            if not isinstance(stored_hashes, Mapping):
                raise RawSourceCaptureError("FULL_REPLAY_SOURCE_HASHES_INVALID")
            for key, value in recomputed.get("source_hashes", {}).items():
                if stored_hashes.get(key) != value:
                    raise RawSourceCaptureError("FULL_REPLAY_SOURCE_HASH_MISMATCH:" + key)

            return {
                "status": "VERIFIED",
                "stage_agents": list(payload.get("executed_specialists", [])),
                "trace_id": payload.get("trace_id"),
                "audit_sha256": payload.get("audit_sha256"),
                "snapshot_sha256": payload.get("snapshot_sha256"),
                "decision": payload.get("decision"),
                "recovery_status": (payload.get("recovery_evidence") or {}).get("status")
                if isinstance(payload.get("recovery_evidence"), Mapping) else None,
                "recovery_evidence_sha256": (payload.get("recovery_evidence") or {}).get("evidence_sha256")
                if isinstance(payload.get("recovery_evidence"), Mapping) else None,
                "recovery_dependency_closure_status": (
                    "VERIFIED"
                    if recovery_path_context is not None
                    and isinstance(payload.get("recovery_evidence"), Mapping)
                    and payload["recovery_evidence"].get("status") == "VERIFIED"
                    else "NOT_REQUIRED"
                ),
                "recovery_dependency_closure": {
                    "status": "VERIFIED",
                    "run_id": payload["recovery_evidence"].get("run_id"),
                    "evidence_sha256": payload["recovery_evidence"].get("evidence_sha256"),
                    "candidate_head": payload["recovery_evidence"].get("candidate_head"),
                    "release_manifest_sha256": payload["recovery_evidence"].get("release_manifest_sha256"),
                    "artifact_hashes": payload["recovery_evidence"].get("artifacts"),
                } if recovery_path_context is not None
                and isinstance(payload.get("recovery_evidence"), Mapping)
                and payload["recovery_evidence"].get("status") == "VERIFIED" else {"status": "NOT_REQUIRED"},
            }
    except (SourceArtifactError, RawSourceCaptureError, KeyError, TypeError, ValueError, OSError) as exc:
        return {"status": "UNVERIFIABLE", "reason_code": str(exc)[:180] or "FULL_MOTHER_REPLAY_INVALID"}


_RECOVERY_ARTIFACT_NAMES = (
    "candle_ledger", "sample_ledger", "collector_log", "soak_wrapper",
    "candidate_collector_manifest",
)
_RECOVERY_ARTIFACT_PATHS = {
    "sample_ledger": "data/forward/gateio_1m_recovery_24h/soak.jsonl",
    "candle_ledger": "data/forward/gateio_1m_recovery_24h/candles_1m.jsonl",
    "collector_log": "data/forward/gateio_1m_recovery_24h/collector_1m.log",
    "soak_wrapper": "data/forward/gateio_1m_recovery_24h/soak_wrapper.py",
    "candidate_collector_manifest": "data/forward/gateio_1m_recovery_24h/candidate_collector_manifest.json",
}
_RECOVERY_RELEASE_FILES = (
    "HES_RELEASE_MANIFEST_v1.json",
    "HES_RELEASE_MANIFEST_v1.sha256",
    "scripts/soak_gateio_feed_24h_v2.py",
    "forward/global_market_data_reader_v1.py",
    "scripts/run_global_market_data_gateio_service.py",
    "forward/global_market_data_gateio_v1.py",
)


def _recovery_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise RawSourceCaptureError("RECOVERY_CLOSURE_PATH_INVALID")
    candidate = Path(value)
    if candidate.is_absolute() or any(part in ("", ".", "..") for part in candidate.parts):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_PATH_INVALID")
    return candidate.as_posix()


def _recovery_read_confined(root: Path, relative: str) -> bytes:
    """Use the same descriptor-relative no-follow reader for recovery dependencies."""
    safe_relative = _recovery_relative_path(relative)
    try:
        return read_confined_file(root, safe_relative)
    except SourceArtifactError as exc:
        raise RawSourceCaptureError("RECOVERY_CLOSURE_READ_REJECTED:" + str(exc)) from exc


def _recovery_store_file(
    data_root: Path, artifact_root: Path, relative: str, *, label: str
) -> dict[str, Any]:
    raw = _recovery_read_confined(data_root, relative)
    reference = store_source_artifact(
        raw, root=artifact_root, kind="recovery_evidence",
        scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
    )
    return {
        "path": relative,
        "artifact_ref": reference,
        "sha256": _sha(raw),
        "byte_length": len(raw),
    }


def capture_mother_recovery_dependency_closure_v1(
    *, data_root: str | Path, recovery_payload: Mapping[str, Any],
    artifact_root: str | Path,
) -> dict[str, Any]:
    """Bind all exact recovery, candidate-ledger, and release bytes to immutable refs."""
    if not isinstance(recovery_payload, Mapping):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_PAYLOAD_INVALID")
    candidate_head = recovery_payload.get("candidate_head")
    if (
        not isinstance(candidate_head, str) or len(candidate_head) != 40
        or any(char not in "0123456789abcdef" for char in candidate_head)
    ):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_HEAD_INVALID")
    artifacts = recovery_payload.get("artifacts")
    if not isinstance(artifacts, Mapping) or set(artifacts) != set(_RECOVERY_ARTIFACT_NAMES):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_SET_INVALID")
    root = Path(data_root)
    storage = Path(artifact_root)
    recovery_refs: dict[str, Any] = {}
    for name in _RECOVERY_ARTIFACT_NAMES:
        item = artifacts.get(name)
        if not isinstance(item, Mapping):
            raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_ENTRY_INVALID:" + name)
        relative = _recovery_relative_path(item.get("path"))
        if relative != _RECOVERY_ARTIFACT_PATHS[name]:
            raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_PATH_INVALID:" + name)
        saved = _recovery_store_file(root, storage, relative, label=name)
        if saved["sha256"] != item.get("sha256"):
            raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_HASH_MISMATCH:" + name)
        recovery_refs[name] = saved

    candidate_root = _recovery_relative_path(recovery_payload.get("candidate_market_data_root"))
    if not candidate_root.startswith("data/forward/"):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_ROOT_INVALID")
    candidate_path = candidate_root + "/data/forward/global_market_candles_1m_v1.jsonl"
    candidate_ref = _recovery_store_file(root, storage, candidate_path, label="candidate_1m")

    release_root = "releases/" + candidate_head
    release_refs: dict[str, Any] = {}
    for relative in _RECOVERY_RELEASE_FILES:
        saved = _recovery_store_file(
            root, storage, release_root + "/" + relative, label=relative
        )
        release_refs[relative] = saved

    release_manifest = _recovery_read_confined(
        root, release_root + "/HES_RELEASE_MANIFEST_v1.json"
    )
    expected_manifest_sha = recovery_payload.get("release_manifest_sha256")
    if _sha(release_manifest) != expected_manifest_sha:
        raise RawSourceCaptureError("RECOVERY_CLOSURE_RELEASE_MANIFEST_HASH_MISMATCH")
    return {
        "schema": "hes_mother_recovery_dependency_closure_v1",
        "candidate_head": candidate_head,
        "candidate_market_data_root": candidate_root,
        "recovery_artifacts": recovery_refs,
        "candidate_1m": candidate_ref,
        "release_files": release_refs,
        "release_manifest_sha256": _sha(release_manifest),
    }


def restore_mother_recovery_dependency_closure_v1(
    closure: Mapping[str, Any], *, artifact_root: str | Path,
    destination_root: str | Path,
) -> dict[str, Any]:
    """Restore a verified closure into a fresh isolated root; never overwrite files."""
    if (
        not isinstance(closure, Mapping)
        or closure.get("schema") != "hes_mother_recovery_dependency_closure_v1"
        or not isinstance(closure.get("recovery_artifacts"), Mapping)
        or set(closure["recovery_artifacts"]) != set(_RECOVERY_ARTIFACT_NAMES)
        or not isinstance(closure.get("release_files"), Mapping)
        or set(closure["release_files"]) != set(_RECOVERY_RELEASE_FILES)
    ):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_SCHEMA_OR_SET_INVALID")
    candidate_head = closure.get("candidate_head")
    if (
        not isinstance(candidate_head, str) or len(candidate_head) != 40
        or any(char not in "0123456789abcdef" for char in candidate_head)
    ):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_HEAD_INVALID")
    refs: list[tuple[str, str, Mapping[str, Any]]] = []
    for name, item in closure["recovery_artifacts"].items():
        if not isinstance(item, Mapping):
            raise RawSourceCaptureError("RECOVERY_CLOSURE_REF_INVALID:" + str(name))
        expected_path = _RECOVERY_ARTIFACT_PATHS[name]
        if item.get("path") != expected_path:
            raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_PATH_INVALID:" + name)
        refs.append((expected_path, expected_path, item))
    candidate_item = closure.get("candidate_1m")
    if not isinstance(candidate_item, Mapping):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_REF_INVALID")
    candidate_root = _recovery_relative_path(closure.get("candidate_market_data_root"))
    if not candidate_root.startswith("data/forward/"):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_ROOT_INVALID")
    expected_candidate_path = candidate_root + "/data/forward/global_market_candles_1m_v1.jsonl"
    refs.append((expected_candidate_path, expected_candidate_path, candidate_item))
    if candidate_item.get("path") != expected_candidate_path:
        raise RawSourceCaptureError("RECOVERY_CLOSURE_CANDIDATE_PATH_BINDING_MISMATCH")
    release_root = "releases/" + candidate_head
    for relative_value, item in closure["release_files"].items():
        relative = _recovery_relative_path(relative_value)
        if not isinstance(item, Mapping):
            raise RawSourceCaptureError("RECOVERY_CLOSURE_RELEASE_REF_INVALID")
        refs.append((release_root + "/" + relative, release_root + "/" + relative, item))

    manifest_item = closure["release_files"]["HES_RELEASE_MANIFEST_v1.json"]
    if manifest_item.get("sha256") != closure.get("release_manifest_sha256"):
        raise RawSourceCaptureError("RECOVERY_CLOSURE_RELEASE_MANIFEST_BINDING_MISMATCH")
    destination = Path(os.path.abspath(os.path.expanduser(os.fspath(destination_root))))
    try:
        create_confined_directory(destination)
    except SourceArtifactError as exc:
        if str(exc) == "SOURCE_ARTIFACT_DIRECTORY_ALREADY_EXISTS":
            raise RawSourceCaptureError("RECOVERY_CLOSURE_DESTINATION_NOT_FRESH") from exc
        raise RawSourceCaptureError("RECOVERY_CLOSURE_DESTINATION_UNSAFE") from exc

    written: list[str] = []
    try:
        for relative_value, expected_item_path, item in refs:
            relative = _recovery_relative_path(relative_value)
            if item.get("path") != expected_item_path:
                raise RawSourceCaptureError("RECOVERY_CLOSURE_PATH_BINDING_MISMATCH")
            raw = resolve_source_artifact(
                item.get("artifact_ref"), root=artifact_root,
                expected_kind="recovery_evidence",
                expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
            )
            if _sha(raw) != item.get("sha256") or len(raw) != item.get("byte_length"):
                raise RawSourceCaptureError("RECOVERY_CLOSURE_ARTIFACT_DIGEST_MISMATCH")
            write_confined_file(destination, relative, raw, mode=0o444)
            written.append(relative)
    except Exception as exc:
        # The destination parent is owner-controlled and not group/other
        # writable; cleanup therefore cannot be redirected by another user.
        # Do not hide cleanup failures: a partial restore must never be reported
        # as safely removed when that cannot be proven.
        try:
            shutil.rmtree(destination)
        except FileNotFoundError:
            pass
        except OSError as cleanup_exc:
            raise RawSourceCaptureError(
                "RECOVERY_CLOSURE_CLEANUP_FAILED:" + str(cleanup_exc)[:100]
            ) from cleanup_exc
        if isinstance(exc, RawSourceCaptureError):
            raise
        if isinstance(exc, (OSError, SourceArtifactError)):
            raise RawSourceCaptureError("RECOVERY_CLOSURE_RESTORE_FAILED:" + str(exc)[:100]) from exc
        raise
    return {"status": "RESTORED", "files": sorted(written), "file_count": len(written)}
