from __future__ import annotations

import hashlib
import json
import shutil

import pytest

from forward.mother_raw_source_capture_v1 import (
    RawSourceCaptureError,
    _canonical,
    _sha,
    capture_mother_raw_sources_v1,
    verify_mother_raw_sources_v1,
    _read_source_file,
    _read_plain_source_file,
    _restore_runtime_source_file_v1,
    _resolve_segment_package,
    _decompress_zstd_bounded,
    _MAX_SEGMENT_SOURCE_BYTES,
)
from forward.sealed_jsonl_segments_v1 import seal_hot_file
from forward.source_artifact_store_v1 import SourceArtifactError, store_source_artifact


pytestmark = pytest.mark.skipif(shutil.which("zstd") is None, reason="zstd CLI required")


def _line(event_id: str) -> bytes:
    import json
    return (json.dumps({"event_id": event_id}, sort_keys=True, separators=(",", ":")) + "\n").encode()


def test_unsegmented_source_capture_reads_under_shared_lock(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import forward.mother_raw_source_capture_v1 as capture_module
    import forward.sealed_jsonl_segments_v1 as segments

    source = tmp_path / "global_market_candles_v1.jsonl"
    original = _line("unsegmented")
    source.write_bytes(original)
    original_lock = segments._locked
    lock_held = False
    original_read = capture_module._safe_source_bytes

    @contextmanager
    def tracked_lock(path, *, exclusive):
        nonlocal lock_held
        with original_lock(path, exclusive=exclusive):
            lock_held = True
            try:
                yield
            finally:
                lock_held = False

    def read_only_while_locked(path, root):
        assert lock_held is True
        return original_read(path, root)

    monkeypatch.setattr(segments, "_locked", tracked_lock)
    monkeypatch.setattr(capture_module, "_safe_source_bytes", read_only_while_locked)

    logical, package = _read_source_file(
        source, artifact_root=tmp_path / "artifacts", timeframe="15m", source_root=tmp_path
    )
    assert logical == original
    assert package is None


def test_missing_unsegmented_source_does_not_create_parent_or_lock_sidecar(tmp_path):
    missing_parent = tmp_path / "not-created"
    source = missing_parent / "global_market_candles_v1.jsonl"
    with pytest.raises(RawSourceCaptureError, match="MISSING_OR_UNSAFE"):
        _read_source_file(
            source,
            artifact_root=tmp_path / "artifacts",
            timeframe="15m",
            source_root=tmp_path,
        )
    assert not missing_parent.exists()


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


def test_segmented_source_capture_fails_closed_when_manifest_is_missing(tmp_path):
    source = tmp_path / "global_market_candles_v1.jsonl"
    source.write_bytes(_line("source-bytes"))
    source.with_name(source.name + ".segments").mkdir()
    with pytest.raises(RawSourceCaptureError, match="RAW_SOURCE_SEGMENT_MANIFEST_MISSING"):
        _read_source_file(
            source,
            artifact_root=tmp_path / "artifacts",
            timeframe="15m",
            source_root=tmp_path,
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


def test_full_segmented_market_sources_verify_through_capture_and_replay(tmp_path):
    root = tmp_path / "data"
    artifact_root = root / "data/forward/source_artifacts"
    specs = {
        "15m": ("global_market_candles_v1.jsonl", 900),
        "1h": ("global_market_candles_1h_v1.jsonl", 3600),
        "4h": ("global_market_candles_4h_v1.jsonl", 14400),
    }
    provenance_timeframes = {}
    for timeframe, (filename, seconds) in specs.items():
        path = root / "data/forward" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        for index in range(2):
            rows.append({
                "schema": "hes_global_candle_v1",
                "source": "gateio_public_spot",
                "symbol": "BTC_USDT",
                "timeframe": timeframe,
                "open_time": seconds * index,
                "close_time": seconds * (index + 1),
                "observed_at": f"2026-12-08T15:00:0{index}+00:00",
                "closed": True,
                "open": 100.0 + index,
                "high": 102.0 + index,
                "low": 99.0 + index,
                "close": 101.0 + index,
                "volume": 10.0,
                "quote_volume": 1010.0,
            })
        first_line = (json.dumps(rows[0], sort_keys=True, separators=(",", ":")) + "\n").encode()
        hot_line = (json.dumps(rows[1], sort_keys=True, separators=(",", ":")) + "\n").encode()
        path.write_bytes(first_line)
        seal_hot_file(path)
        with path.open("ab") as handle:
            handle.write(hot_line)
        from forward.global_market_data_reader_v1 import canonical_market_batch_sha256
        provenance_timeframes[timeframe] = {
            "input_batch_sha256": canonical_market_batch_sha256(rows)
        }

    brief = {"articles": [], "status": "READY"}
    brief_hash = _sha(_canonical(brief))
    unsigned_snapshot = {
        "brief": brief,
        "brief_sha256": brief_hash,
        "monitor": {"last_poll_at": "2026-12-08T15:00:00+00:00"},
    }
    snapshot_hash = _sha(_canonical(unsigned_snapshot))
    snapshot = {**unsigned_snapshot, "snapshot_sha256": snapshot_hash}
    news_dir = root / "news"
    news_dir.mkdir(parents=True)
    (news_dir / "news_brief_latest.json").write_text(
        json.dumps(snapshot, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )

    journal_input_path = root / "data/forward/trade_journal_v2.jsonl"
    from forward.strategy_policy_v2 import POLICY_VERSION
    prior_rows = []
    for index in range(200):
        prior_rows.append({
            "event_id": f"prior-mother-event-{index:04d}",
            "decision": "NO_TRADE",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "policy_version": POLICY_VERSION,
            "execution_enabled": False,
            "orders_placed": False,
            "outcome": None,
            "closed_at": None,
            "observed_at": "2026-12-08T15:00:00+00:00",
            "evidence_source": "gateio_public_spot",
            "reason_codes": ["PROJECTION_COMPRESSION_FIXTURE"],
            "gate_evidence": {"padding": "x" * 4096},
        })
    journal_input_raw = b"".join(
        (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
        for row in prior_rows
    )
    journal_input_path.write_bytes(journal_input_raw)

    # The in-memory path must be byte-for-byte equivalent to the canonical
    # file reader, while retaining full-file validation and trailing-line checks.
    from forward.trade_journal_view_v1 import JournalProjectionError, read_decision_journal
    disk_projection = read_decision_journal(
        journal_input_path, limit=100, expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT", expected_policy_version=POLICY_VERSION,
        require_execution_off=True,
    )
    memory_projection = read_decision_journal(
        journal_input_path, limit=100, expected_source="gateio_public_spot",
        expected_symbol="BTC_USDT", expected_policy_version=POLICY_VERSION,
        require_execution_off=True, _raw_bytes=journal_input_raw,
    )
    assert memory_projection == disk_projection
    malformed_tail = journal_input_raw[:-1] + b"x"
    with pytest.raises(JournalProjectionError, match="partial_trailing_record"):
        read_decision_journal(journal_input_path, _raw_bytes=malformed_tail)
    journal_symlink = journal_input_path.with_name("journal-link.jsonl")
    journal_symlink.symlink_to(journal_input_path)
    with pytest.raises(JournalProjectionError, match="journal_not_a_regular_file"):
        read_decision_journal(journal_symlink, _raw_bytes=journal_input_raw)

    evidence = capture_mother_raw_sources_v1(
        data_root=root,
        market_data_provenance={
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframes": provenance_timeframes,
        },
        news_context={
            "status": "READY",
            "snapshot_sha256": snapshot_hash,
            "brief_sha256": brief_hash,
        },
        artifact_root=artifact_root,
    )
    assert all(
        item["source_package"] is not None and item["artifact_ref"] is None
        for item in evidence["market_sources"].values()
    )
    journal_input = evidence["decision_journal_input"]
    assert journal_input["status"] == "PRESENT"
    assert "artifact_ref" not in journal_input
    assert journal_input["projection_artifact_ref"]["kind"] == "decision_journal_projection_zstd"
    assert journal_input["byte_length"] == len(journal_input_raw)
    assert journal_input["record_count"] == 200
    assert journal_input["event_count"] == 100
    assert journal_input["truncated"] is True
    assert journal_input["projection_byte_length"] < journal_input["byte_length"]
    assert journal_input["projection_compressed_byte_length"] < journal_input["byte_length"] // 2
    replay = verify_mother_raw_sources_v1(evidence, artifact_root=artifact_root)
    assert replay["status"] == "VERIFIED", replay
    assert set(replay["market_artifact_sha256"]) == {"15m", "1h", "4h"}


def test_blocked_precision_capture_preserves_exact_present_source_bytes(tmp_path):
    root = tmp_path / "data"
    data_dir = root / "data/forward"
    data_dir.mkdir(parents=True)
    from forward.global_market_data_reader_v1 import canonical_market_batch_sha256

    provenance_timeframes = {}
    specs = {
        "15m": ("global_market_candles_v1.jsonl", 900),
        "1h": ("global_market_candles_1h_v1.jsonl", 3600),
        "4h": ("global_market_candles_4h_v1.jsonl", 14400),
    }
    for timeframe, (filename, seconds) in specs.items():
        rows = []
        for index in range(2):
            rows.append({
                "schema": "hes_global_candle_v1",
                "source": "gateio_public_spot",
                "symbol": "BTC_USDT",
                "timeframe": timeframe,
                "open_time": seconds * index,
                "close_time": seconds * (index + 1),
                "observed_at": f"2026-12-08T15:00:0{index}+00:00",
                "closed": True,
                "open": 100.0 + index,
                "high": 102.0 + index,
                "low": 99.0 + index,
                "close": 101.0 + index,
                "volume": 10.0,
                "quote_volume": 1010.0,
            })
        (data_dir / filename).write_bytes(b"".join(
            (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
            for row in rows
        ))
        provenance_timeframes[timeframe] = {
            "input_batch_sha256": canonical_market_batch_sha256(rows)
        }

    blocked_1m = b'{"not":"a canonical candle ledger"}\n'
    precision_path = data_dir / "global_market_candles_1m_v1.jsonl"
    precision_path.write_bytes(blocked_1m)
    sealed_precision = seal_hot_file(precision_path)
    assert sealed_precision and sealed_precision["record_count"] == 1

    brief = {"articles": [], "status": "READY"}
    brief_hash = _sha(_canonical(brief))
    unsigned_snapshot = {
        "brief": brief,
        "brief_sha256": brief_hash,
        "monitor": {"last_poll_at": "2026-12-08T15:00:00+00:00"},
    }
    snapshot_hash = _sha(_canonical(unsigned_snapshot))
    snapshot = {**unsigned_snapshot, "snapshot_sha256": snapshot_hash}
    news_dir = root / "news"
    news_dir.mkdir()
    (news_dir / "news_brief_latest.json").write_text(
        json.dumps(snapshot, sort_keys=True, separators=(",", ":")), encoding="utf-8"
    )

    artifact_root = root / "data/forward/source_artifacts"
    evidence = capture_mother_raw_sources_v1(
        data_root=root,
        market_data_provenance={
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframes": provenance_timeframes,
        },
        news_context={
            "status": "READY",
            "snapshot_sha256": snapshot_hash,
            "brief_sha256": brief_hash,
        },
        precision_entry_context={
            "status": "BLOCKED",
            "reason": "PRECISION_1M_SCHEMA_INVALID",
            "direction_authority": False,
        },
        artifact_root=artifact_root,
    )

    precision = evidence["precision_source"]
    assert precision["status"] == "BLOCKED"
    assert precision["source_file_state"] == "PRESENT"
    assert precision["raw_source_sha256"] == _sha(blocked_1m)
    assert precision["byte_length"] == len(blocked_1m)
    assert precision["source_package"] is not None
    assert precision["artifact_ref"] is None
    restored = __import__(
        "forward.source_artifact_store_v1", fromlist=["resolve_source_artifact"]
    ).resolve_source_artifact(
        precision["source_package"]["segments"][0]["compressed_ref"],
        root=artifact_root,
        expected_kind="market_segment",
        expected_scope={"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1m"},
    )
    assert restored
    from forward.mother_raw_source_capture_v1 import _resolve_segment_package
    assert _resolve_segment_package(
        precision["source_package"], artifact_root=artifact_root, timeframe="1m"
    ) == blocked_1m
    compressed_ref = precision["source_package"]["segments"][0]["compressed_ref"]
    compressed_path = artifact_root / compressed_ref["uri"]
    compressed_bytes = compressed_path.read_bytes()
    compressed_path.unlink()
    try:
        assert verify_mother_raw_sources_v1(
            evidence, artifact_root=artifact_root
        )["status"] == "UNVERIFIABLE"
    finally:
        compressed_path.parent.mkdir(parents=True, exist_ok=True)
        compressed_path.write_bytes(compressed_bytes)
    replay = verify_mother_raw_sources_v1(evidence, artifact_root=artifact_root)
    assert replay["status"] == "VERIFIED", replay
    assert replay["precision_source_file_state"] == "PRESENT"
    assert replay["precision_source_sha256"] == _sha(blocked_1m)

    # Direct (non-segmented) market refs must bind the logical byte digest and
    # the event/receive time ranges, not merely the canonical candle batch hash.
    detail = evidence["market_sources"]["15m"]
    original_logical_hash = detail["logical_source_sha256"]
    detail["logical_source_sha256"] = "0" * 64
    invalid = verify_mother_raw_sources_v1(evidence, artifact_root=artifact_root)
    assert invalid["status"] == "UNVERIFIABLE"
    assert "LOGICAL_HASH_MISMATCH" in invalid["reason_code"]
    detail["logical_source_sha256"] = original_logical_hash

    original_event_range = detail["event_time_range"]
    detail["event_time_range"] = {"first_open_time": 1, "last_close_time": 2}
    invalid = verify_mother_raw_sources_v1(evidence, artifact_root=artifact_root)
    assert invalid["status"] == "UNVERIFIABLE"
    assert "EVENT_TIME_RANGE_MISMATCH" in invalid["reason_code"]
    detail["event_time_range"] = original_event_range

    original_receive_range = detail["receive_time_range"]
    detail["receive_time_range"] = {
        "first_observed_at": "tampered", "last_observed_at": "tampered",
    }
    invalid = verify_mother_raw_sources_v1(evidence, artifact_root=artifact_root)
    assert invalid["status"] == "UNVERIFIABLE"
    assert "RECEIVE_TIME_RANGE_MISMATCH" in invalid["reason_code"]
    detail["receive_time_range"] = original_receive_range


def test_runtime_code_identity_manifest_covers_imported_mother_dependencies():
    from forward.mother_raw_source_capture_v1 import _MOTHER_RUNTIME_CODE_FILES

    required_dependencies = {
        "forward/range_research_observer_v1.py",
        "scripts/analyze_gateio_snapshot_v1.py",
        "scripts/runtime_paths_v1.py",
        "forward/activation_gate_v1.py",
        "forward/integration_gate_v1.py",
        "forward/decision_gate_firewall_v1.py",
    }
    assert required_dependencies <= set(_MOTHER_RUNTIME_CODE_FILES)



def test_market_capture_rejects_symlinked_parent_directory(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "global_market_candles_v1.jsonl").write_bytes(_line("outside"))
    (root / "data").symlink_to(outside, target_is_directory=True)
    with pytest.raises(RawSourceCaptureError, match="MISSING_OR_UNSAFE"):
        _read_source_file(
            root / "data/global_market_candles_v1.jsonl",
            artifact_root=tmp_path / "artifacts",
            timeframe="15m",
            source_root=root,
        )


def test_plain_capture_rejects_symlinked_parent_directory(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "news.json").write_text("{}", encoding="utf-8")
    (root / "news").symlink_to(outside, target_is_directory=True)
    with pytest.raises(RawSourceCaptureError, match="MISSING_OR_UNSAFE"):
        _read_plain_source_file(root / "news/news.json", source_root=root)



def test_recovery_dependency_reader_rejects_symlinked_parent(tmp_path):
    from forward.mother_raw_source_capture_v1 import _recovery_read_confined

    root = tmp_path / "restore"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.json").write_text('{"secret":true}', encoding="utf-8")
    (root / "data").symlink_to(outside, target_is_directory=True)
    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE_READ_REJECTED"):
        _recovery_read_confined(root, "data/secret.json")



def test_zstd_decompression_enforces_declared_output_limit(tmp_path):
    import subprocess

    expanded = b"x" * (2 * 1024 * 1024)
    encoded = subprocess.run(
        ["zstd", "-q", "-c"], input=expanded,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    ).stdout
    assert len(encoded) < 64 * 1024
    with pytest.raises(RawSourceCaptureError, match="DECOMPRESSION_SIZE_OR_FORMAT_INVALID"):
        _decompress_zstd_bounded(encoded, 1024)


def test_zstd_decompression_rejects_untrusted_declared_size_before_execution(monkeypatch):
    import forward.mother_raw_source_capture_v1 as capture

    def forbidden_run(*args, **kwargs):
        raise AssertionError("zstd must not start for an oversized declared output")

    monkeypatch.setattr(capture.subprocess, "run", forbidden_run)
    with pytest.raises(RawSourceCaptureError, match="DECOMPRESSED_SIZE_LIMIT"):
        _decompress_zstd_bounded(b"small-compressed-input", _MAX_SEGMENT_SOURCE_BYTES + 1)



def test_source_reader_rejects_path_outside_declared_root(tmp_path):
    declared_root = tmp_path / "declared"
    declared_root.mkdir()
    outside_root = tmp_path / "outside"
    outside_root.mkdir()
    outside_file = outside_root / "private.json"
    outside_file.write_bytes(b"must-not-be-read\\n")

    with pytest.raises(
        RawSourceCaptureError, match="RAW_SOURCE_PATH_OUTSIDE_DECLARED_ROOT"
    ):
        _read_plain_source_file(outside_file, source_root=declared_root)


def test_runtime_replay_restore_rejects_symlinked_destination_parent(tmp_path):
    artifact_root = tmp_path / "artifacts"
    raw = _line("must-stay-confined")
    reference = store_source_artifact(
        raw,
        root=artifact_root,
        kind="market_candles",
        scope={
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "15m",
        },
    )
    destination = tmp_path / "destination"
    destination.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (destination / "data").symlink_to(outside, target_is_directory=True)

    with pytest.raises(
        RawSourceCaptureError, match="FULL_REPLAY_DESTINATION_UNSAFE"
    ):
        _restore_runtime_source_file_v1(
            {"artifact_ref": reference},
            timeframe="15m",
            artifact_root=artifact_root,
            destination_root=destination,
            relative_path="data/forward/global_market_candles_v1.jsonl",
        )

    assert not (outside / "forward" / "global_market_candles_v1.jsonl").exists()
