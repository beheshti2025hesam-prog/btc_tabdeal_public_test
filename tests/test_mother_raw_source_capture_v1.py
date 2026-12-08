from __future__ import annotations

import hashlib
import shutil

import pytest

from forward.mother_raw_source_capture_v1 import (
    RawSourceCaptureError,
    _read_source_file,
    _resolve_segment_package,
)
from forward.sealed_jsonl_segments_v1 import seal_hot_file
from forward.source_artifact_store_v1 import SourceArtifactError


pytestmark = pytest.mark.skipif(shutil.which("zstd") is None, reason="zstd CLI required")


def _line(event_id: str) -> bytes:
    import json
    return (json.dumps({"event_id": event_id}, sort_keys=True, separators=(",", ":")) + "\n").encode()


def test_segmented_source_capture_preserves_manifest_segments_and_hot_tail(tmp_path):
    source = tmp_path / "global_market_candles_v1.jsonl"
    first = _line("sealed-1") + _line("sealed-2")
    hot = _line("hot-3")
    source.write_bytes(first)
    sealed = seal_hot_file(source)
    assert sealed and sealed["record_count"] == 2
    with source.open("ab") as handle:
        handle.write(hot)

    artifact_root = tmp_path / "artifacts"
    logical, package = _read_source_file(
        source, artifact_root=artifact_root, timeframe="15m"
    )
    assert logical == first + hot
    assert package is not None
    assert package["schema"] == "hes_raw_jsonl_segment_package_v1"
    assert len(package["segments"]) == 1
    assert package["manifest_ref"]["kind"] == "market_segment_manifest"
    assert package["segments"][0]["compressed_ref"]["kind"] == "market_segment"
    assert package["hot_tail_ref"]["kind"] == "market_candles"
    assert package["logical_sha256"] == hashlib.sha256(first + hot).hexdigest()
    assert _resolve_segment_package(
        package, artifact_root=artifact_root, timeframe="15m"
    ) == first + hot


def test_segmented_source_replay_fails_closed_after_compressed_artifact_tamper(tmp_path):
    source = tmp_path / "global_market_candles_v1.jsonl"
    source.write_bytes(_line("sealed-1"))
    seal_hot_file(source)
    artifact_root = tmp_path / "artifacts"
    _logical, package = _read_source_file(
        source, artifact_root=artifact_root, timeframe="15m"
    )
    assert package is not None
    ref = package["segments"][0]["compressed_ref"]
    (artifact_root / ref["uri"]).write_bytes(b"tampered compressed segment")
    with pytest.raises(SourceArtifactError):
        _resolve_segment_package(
            package, artifact_root=artifact_root, timeframe="15m"
        )


def test_segmented_source_capture_rejects_corrupt_manifest(tmp_path):
    source = tmp_path / "global_market_candles_v1.jsonl"
    source.write_bytes(_line("hot"))
    segment_dir = source.with_name(source.name + ".segments")
    segment_dir.mkdir()
    (segment_dir / "manifest.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(RawSourceCaptureError, match="RAW_SOURCE_SEGMENT_PACKAGE_INVALID"):
        _read_source_file(
            source, artifact_root=tmp_path / "artifacts", timeframe="15m"
        )
