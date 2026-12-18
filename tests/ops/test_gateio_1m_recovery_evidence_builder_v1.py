from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

import importlib.util
import sys

_BUILDER_PATH = Path(__file__).resolve().parents[2] / "scripts/ops/build_gateio_1m_recovery_evidence_v1.py"
_SPEC = importlib.util.spec_from_file_location("hes_recovery_evidence_builder_test", _BUILDER_PATH)
builder = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = builder
_SPEC.loader.exec_module(builder)


def _fixture_records():
    start = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)
    services = sorted(builder.RECOVERY_REQUIRED_SERVICES)
    samples = []
    for index in range(1441):
        observed = start + timedelta(seconds=index * 60)
        close_time = int(observed.timestamp())
        samples.append({
            "schema": "hes_gateio_soak_sample_v3",
            "run_id": "same-official-soak-run-001",
            "sample": index + 1,
            "observed_at": observed.isoformat(),
            "timeframes": {"1m": {"last_close_time": close_time, "age_seconds": 30}},
            "services": {name: "active" for name in services},
        })
    finished = start + timedelta(seconds=86400)
    summary = {
        "schema": "hes_gateio_soak_summary_v3",
        "run_id": "same-official-soak-run-001",
        "passed": True,
        "execution_enabled": False,
        "orders_placed": False,
        "code_release_id": builder.EXPECTED_RECOVERY_CANDIDATE_HEAD,
        "release_manifest_sha256": "a" * 64,
        "soak_script_sha256": "b" * 64,
        "services": services,
        "samples": len(samples),
        "duration_seconds": 86400,
        "finished_at": finished.isoformat(),
    }
    return samples + [summary], int(finished.timestamp())


def test_rerun_uses_new_attempt_paths_and_preserves_prior_evidence(tmp_path, monkeypatch):
    data_root = tmp_path
    release_root = data_root / "releases" / builder.EXPECTED_RECOVERY_CANDIDATE_HEAD
    market_root = data_root / builder.RECOVERY_MARKET_DATA_ROOT
    release_root.mkdir(parents=True)
    market_root.mkdir(parents=True)
    soak_log = market_root / "data/forward/gateio_feed_soak_24h_pr498_candidate.jsonl"
    soak_log.parent.mkdir(parents=True)
    soak_log.write_text("fixture soak input\n", encoding="utf-8")
    wrapper = market_root / "run_candidate_soak.py"
    wrapper.write_text("fixture wrapper\n", encoding="utf-8")
    collector_manifest = market_root / "candidate_collector_unit_manifest.json"
    collector_manifest.write_text("{}\n", encoding="utf-8")

    legacy_artifact_dir = data_root / "data/forward/gateio_1m_recovery_24h"
    legacy_artifact_dir.mkdir(parents=True)
    old_artifact = legacy_artifact_dir / "soak.jsonl"
    old_artifact.write_bytes(b"prior immutable soak evidence\n")
    old_artifact.chmod(0o444)
    legacy_output = data_root / "data/forward/gateio_1m_recovery_24h_evidence.json"
    legacy_output.parent.mkdir(parents=True, exist_ok=True)
    legacy_output.write_bytes(b"prior immutable evidence document\n")
    legacy_output.chmod(0o444)
    before_artifact = old_artifact.read_bytes()
    before_output = legacy_output.read_bytes()
    run_scope = sha256("same-official-soak-run-001".encode("utf-8")).hexdigest()[:24]
    interrupted_dir = data_root / "data/forward" / f"gateio_1m_recovery_24h_{run_scope}"
    interrupted_dir.mkdir()
    interrupted_marker = interrupted_dir / "partial-attempt.marker"
    interrupted_marker.write_bytes(b"preserve interrupted prior attempt")
    interrupted_marker.chmod(0o444)
    interrupted_dir.chmod(0o555)
    before_interrupted = interrupted_marker.read_bytes()

    records, final_close = _fixture_records()
    release = {
        "code_release_id": builder.EXPECTED_RECOVERY_CANDIDATE_HEAD,
        "release_manifest_sha256": "a" * 64,
        "soak_script_sha256": "b" * 64,
        "collector_script_sha256": "c" * 64,
        "collector_module_sha256": "d" * 64,
    }

    class FakeReader:
        def read_closed_candles(self, timeframe, *, root, now, min_bars):
            return [{"open_time": final_close - (200 - i) * 60,
                     "close_time": final_close - (199 - i) * 60,
                     "close": 100.0} for i in range(200)]

    monkeypatch.setattr(builder, "_read_jsonl", lambda path: records)
    monkeypatch.setattr(builder, "_release_provenance_and_reader", lambda path: (release, FakeReader()))
    monkeypatch.setattr(builder, "_candidate_collector_manifest_error", lambda *a, **k: None)
    monkeypatch.setattr(builder, "_candidate_soak_wrapper_error", lambda *a, **k: None)
    monkeypatch.setattr(builder.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="HES_GLOBAL_MARKET_START\nHES_GLOBAL_MARKET_WS_SUBSCRIBED\n", stderr=""))
    fsync_kinds = []
    real_fsync = os.fsync
    real_link = os.link

    def tracked_fsync(fd):
        mode = os.fstat(fd).st_mode
        if stat.S_ISDIR(mode):
            fsync_kinds.append(("directory", True))
        else:
            fsync_kinds.append(("file", stat.S_IMODE(mode) & 0o222 == 0))
        return real_fsync(fd)

    def tracked_link(source, destination, *args, **kwargs):
        # Five immutable artifacts and the read-only evidence temp file, plus
        # both artifact directories, must be durable before publication.
        assert sum(kind == "file" for kind, _ in fsync_kinds) >= 7
        assert sum(kind == "file" and read_only for kind, read_only in fsync_kinds) >= 6
        assert sum(kind == "directory" for kind, _ in fsync_kinds) >= 2
        return real_link(source, destination, *args, **kwargs)

    monkeypatch.setattr(builder.os, "fsync", tracked_fsync)
    monkeypatch.setattr(builder.os, "link", tracked_link)
    monkeypatch.setattr(builder, "verify_gateio_1m_recovery_evidence", lambda path, **kwargs: {
        "status": "VERIFIED", "evidence_sha256": "e" * 64,
        "run_id": "same-official-soak-run-001", "samples": 1441,
        "duration_seconds": 86400, "new_closed_candles": 1440,
        "max_observed_candle_age_seconds": 30,
        "release_manifest_sha256": "a" * 64, "soak_script_sha256": "b" * 64,
        "artifacts": {},
    })

    result = builder.build_evidence(
        data_root=data_root,
        release_root=release_root,
        market_data_root=market_root,
        soak_log=soak_log,
        soak_wrapper_path=wrapper,
        candidate_collector_manifest_path=collector_manifest,
        output_path=legacy_output,
    )

    assert result["status"] == "VERIFIED"
    assert Path(result["evidence_path"]) != legacy_output
    assert ".attempt-2.json" in result["evidence_path"]
    assert old_artifact.read_bytes() == before_artifact
    assert legacy_output.read_bytes() == before_output
    assert interrupted_marker.read_bytes() == before_interrupted

    repeated = builder.build_evidence(
        data_root=data_root,
        release_root=release_root,
        market_data_root=market_root,
        soak_log=soak_log,
        soak_wrapper_path=wrapper,
        candidate_collector_manifest_path=collector_manifest,
        output_path=legacy_output,
    )
    assert repeated["evidence_path"] == result["evidence_path"]

    wrapper.write_text("changed wrapper input\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="prior evidence preserved"):
        builder.build_evidence(
            data_root=data_root,
            release_root=release_root,
            market_data_root=market_root,
            soak_log=soak_log,
            soak_wrapper_path=wrapper,
            candidate_collector_manifest_path=collector_manifest,
            output_path=legacy_output,
        )
    assert Path(result["evidence_path"]).read_bytes()
    assert old_artifact.read_bytes() == before_artifact
    assert legacy_output.read_bytes() == before_output
    assert interrupted_marker.read_bytes() == before_interrupted

    failed_run_id = "second-official-soak-run-002"
    for row in records:
        row["run_id"] = failed_run_id
    monkeypatch.setattr(builder, "verify_gateio_1m_recovery_evidence", lambda path, **kwargs: {
        "status": "BLOCKED", "reason": "fixture_self_verification_failure"
    })
    with pytest.raises(RuntimeError, match="self_verification_failed"):
        builder.build_evidence(
            data_root=data_root,
            release_root=release_root,
            market_data_root=market_root,
            soak_log=soak_log,
            soak_wrapper_path=wrapper,
            candidate_collector_manifest_path=collector_manifest,
            output_path=legacy_output,
        )
    failed_scope = sha256(failed_run_id.encode("utf-8")).hexdigest()[:24]
    failed_output = legacy_output.with_name(f"{legacy_output.stem}.{failed_scope}.json")
    failed_artifact_dir = data_root / "data/forward" / f"gateio_1m_recovery_24h_{failed_scope}"
    assert failed_output.is_file() and failed_output.stat().st_mode & 0o222 == 0
    assert failed_artifact_dir.is_dir() and failed_artifact_dir.stat().st_mode & 0o222 == 0


def test_verified_legacy_evidence_is_reused_without_rewriting(tmp_path, monkeypatch):
    data_root = tmp_path
    forward_root = data_root / "data/forward"
    forward_root.mkdir(parents=True)
    release_root = data_root / "releases" / builder.EXPECTED_RECOVERY_CANDIDATE_HEAD
    release_root.mkdir(parents=True)
    market_root = data_root / builder.RECOVERY_MARKET_DATA_ROOT
    market_root.mkdir(parents=True)
    soak_log = market_root / "data/forward/gateio_feed_soak_24h_pr498_candidate.jsonl"
    soak_log.parent.mkdir(parents=True)
    soak_log.write_text("same official soak input\n", encoding="utf-8")
    wrapper = market_root / "run_candidate_soak.py"
    wrapper.write_text("same wrapper input\n", encoding="utf-8")
    collector_manifest = market_root / "candidate_collector_unit_manifest.json"
    collector_manifest.write_text("{}\n", encoding="utf-8")
    records, _ = _fixture_records()
    run_id = records[-1]["run_id"]
    release = {
        "code_release_id": builder.EXPECTED_RECOVERY_CANDIDATE_HEAD,
        "release_manifest_sha256": "a" * 64,
        "soak_script_sha256": "b" * 64,
        "collector_script_sha256": "c" * 64,
        "collector_module_sha256": "d" * 64,
    }
    legacy_output = forward_root / "gateio_1m_recovery_24h_evidence.json"
    prior_payload = {
        "run_id": run_id,
        "candidate_head": builder.EXPECTED_RECOVERY_CANDIDATE_HEAD,
        "release_manifest_sha256": release["release_manifest_sha256"],
        "artifacts": {
            "sample_ledger": {"sha256": builder._file_sha256(soak_log)},
            "soak_wrapper": {"sha256": builder._file_sha256(wrapper)},
            "candidate_collector_manifest": {"sha256": builder._file_sha256(collector_manifest)},
        },
    }
    legacy_output.write_text(json.dumps(prior_payload), encoding="utf-8")
    legacy_output.chmod(0o444)
    before = legacy_output.read_bytes()
    verified = {
        "status": "VERIFIED",
        "evidence_sha256": "e" * 64,
        "run_id": run_id,
        "samples": 1441,
        "duration_seconds": 86400,
        "new_closed_candles": 1440,
        "max_observed_candle_age_seconds": 30,
        "release_manifest_sha256": "a" * 64,
        "soak_script_sha256": "b" * 64,
        "artifacts": {},
    }

    class UnusedReader:
        def read_closed_candles(self, *args, **kwargs):
            raise AssertionError("verified prior evidence should short-circuit the rebuild")

    monkeypatch.setattr(builder, "_read_jsonl", lambda path: records)
    monkeypatch.setattr(builder, "_release_provenance_and_reader", lambda path: (release, UnusedReader()))
    monkeypatch.setattr(builder, "_candidate_collector_manifest_error", lambda *a, **k: None)
    monkeypatch.setattr(builder, "_candidate_soak_wrapper_error", lambda *a, **k: None)
    monkeypatch.setattr(builder, "verify_gateio_1m_recovery_evidence", lambda *a, **k: verified)

    result = builder.build_evidence(
        data_root=data_root,
        release_root=release_root,
        market_data_root=market_root,
        soak_log=soak_log,
        soak_wrapper_path=wrapper,
        candidate_collector_manifest_path=collector_manifest,
        output_path=legacy_output,
    )

    assert result["status"] == "VERIFIED"
    assert Path(result["evidence_path"]) == legacy_output
    assert legacy_output.read_bytes() == before
    run_scope = sha256(run_id.encode("utf-8")).hexdigest()[:24]
    assert not (forward_root / f"gateio_1m_recovery_24h_{run_scope}").exists()


def test_malformed_existing_evidence_artifact_entries_fail_closed(tmp_path, monkeypatch):
    evidence = tmp_path / "existing-evidence.json"
    evidence.write_text(json.dumps({
        "run_id": "same-official-soak-run-001",
        "artifacts": {
            "sample_ledger": None,
            "soak_wrapper": None,
            "candidate_collector_manifest": None,
        },
    }), encoding="utf-8")
    evidence.chmod(0o444)
    monkeypatch.setattr(builder, "verify_gateio_1m_recovery_evidence", lambda *a, **k: {
        "status": "BLOCKED", "reason": "RECOVERY_EVIDENCE_ARTIFACTS_MISSING_OR_UNKNOWN"
    })
    source = tmp_path / "source.bin"
    source.write_bytes(b"source")

    result = builder._reuse_existing_attempt(
        evidence,
        run_id="same-official-soak-run-001",
        release={"release_manifest_sha256": "a" * 64},
        soak_log=source,
        soak_wrapper_path=source,
        candidate_collector_manifest_path=source,
        data_root=tmp_path,
    )

    assert result is None
    assert evidence.read_text(encoding="utf-8")
