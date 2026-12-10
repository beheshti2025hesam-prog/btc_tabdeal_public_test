"""Portable, immutable dependency-closure tests for Mother recovery replay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from forward.mother_raw_source_capture_v1 import (
    RawSourceCaptureError,
    capture_mother_recovery_dependency_closure_v1,
    restore_mother_recovery_dependency_closure_v1,
)


HEAD = "a" * 40
RECOVERY_FILES = {
    "sample_ledger": "data/forward/gateio_1m_recovery_24h/soak.jsonl",
    "candle_ledger": "data/forward/gateio_1m_recovery_24h/candles_1m.jsonl",
    "collector_log": "data/forward/gateio_1m_recovery_24h/collector_1m.log",
    "soak_wrapper": "data/forward/gateio_1m_recovery_24h/soak_wrapper.py",
    "candidate_collector_manifest": "data/forward/gateio_1m_recovery_24h/candidate_collector_manifest.json",
}
RELEASE_FILES = (
    "HES_RELEASE_MANIFEST_v1.json",
    "HES_RELEASE_MANIFEST_v1.sha256",
    "scripts/soak_gateio_feed_24h_v2.py",
    "forward/global_market_data_reader_v1.py",
    "scripts/run_global_market_data_gateio_service.py",
    "forward/global_market_data_gateio_v1.py",
)


def _write(root: Path, relative: str, raw: bytes) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def _fixture(tmp_path: Path):
    data_root = tmp_path / "data-root"
    artifact_root = tmp_path / "artifact-store"
    candidate_root = "data/forward/recovery_candidate"
    artifacts = {}
    for name, relative in RECOVERY_FILES.items():
        raw = (f"recovery:{name}\n").encode()
        _write(data_root, relative, raw)
        artifacts[name] = {"path": relative, "sha256": hashlib.sha256(raw).hexdigest()}
    candidate_1m = candidate_root + "/data/forward/global_market_candles_1m_v1.jsonl"
    candidate_raw = b'{"schema":"hes_global_candle_v1"}\n'
    _write(data_root, candidate_1m, candidate_raw)

    release_root = f"releases/{HEAD}"
    release_manifest = json.dumps({
        "commit_sha": HEAD,
        "files": [
            {"path": "scripts/soak_gateio_feed_24h_v2.py", "sha256": hashlib.sha256(b"soak").hexdigest()},
            {"path": "forward/global_market_data_reader_v1.py", "sha256": hashlib.sha256(b"reader").hexdigest()},
            {"path": "scripts/run_global_market_data_gateio_service.py", "sha256": hashlib.sha256(b"collector-script").hexdigest()},
            {"path": "forward/global_market_data_gateio_v1.py", "sha256": hashlib.sha256(b"collector-module").hexdigest()},
        ],
    }, sort_keys=True, separators=(",", ":")).encode()
    _write(data_root, release_root + "/HES_RELEASE_MANIFEST_v1.json", release_manifest)
    sidecar = hashlib.sha256(release_manifest).hexdigest().encode() + b"  HES_RELEASE_MANIFEST_v1.json\n"
    _write(data_root, release_root + "/HES_RELEASE_MANIFEST_v1.sha256", sidecar)
    release_bytes = {
        "scripts/soak_gateio_feed_24h_v2.py": b"soak",
        "forward/global_market_data_reader_v1.py": b"reader",
        "scripts/run_global_market_data_gateio_service.py": b"collector-script",
        "forward/global_market_data_gateio_v1.py": b"collector-module",
    }
    for relative, raw in release_bytes.items():
        _write(data_root, release_root + "/" + relative, raw)

    payload = {
        "schema": "hes_gateio_1m_recovery_24h_evidence_v1",
        "candidate_head": HEAD,
        "candidate_market_data_root": candidate_root,
        "release_manifest_sha256": hashlib.sha256(release_manifest).hexdigest(),
        "artifacts": artifacts,
    }
    return data_root, artifact_root, payload, candidate_1m, release_root


def test_recovery_dependency_closure_round_trips_all_exact_bytes(tmp_path):
    data_root, artifact_root, payload, candidate_1m, release_root = _fixture(tmp_path)
    closure = capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    assert closure["schema"] == "hes_mother_recovery_dependency_closure_v1"
    assert set(closure["recovery_artifacts"]) == set(RECOVERY_FILES)
    assert set(closure["release_files"]) == set(RELEASE_FILES)
    assert closure["candidate_1m"]["path"] == candidate_1m

    restored = tmp_path / "restored"
    result = restore_mother_recovery_dependency_closure_v1(
        closure, artifact_root=artifact_root, destination_root=restored,
    )
    assert result["status"] == "RESTORED"
    for relative in RECOVERY_FILES.values():
        assert (restored / relative).read_bytes() == (data_root / relative).read_bytes()
    assert (restored / candidate_1m).read_bytes() == (data_root / candidate_1m).read_bytes()
    for relative in RELEASE_FILES:
        assert (restored / release_root / relative).read_bytes() == (
            data_root / release_root / relative
        ).read_bytes()


def test_recovery_dependency_closure_fails_closed_on_missing_artifact(tmp_path):
    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    closure["recovery_artifacts"]["sample_ledger"]["artifact_ref"] = None
    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE"):
        restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root,
            destination_root=tmp_path / "restored",
        )
    assert not (tmp_path / "restored").exists()


def test_recovery_dependency_closure_rejects_path_traversal(tmp_path):
    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    payload["artifacts"]["sample_ledger"]["path"] = "../outside/soak.jsonl"
    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE"):
        capture_mother_recovery_dependency_closure_v1(
            data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
        )



def test_recovery_dependency_restore_rejects_symlinked_destination_parent(tmp_path):
    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(outside, target_is_directory=True)

    with pytest.raises(RawSourceCaptureError, match="DESTINATION_UNSAFE"):
        restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root,
            destination_root=linked_parent / "restored",
        )
    assert not (outside / "restored").exists()


def test_recovery_dependency_restore_cleans_partial_tree_after_mid_write_failure(tmp_path, monkeypatch):
    import forward.mother_raw_source_capture_v1 as capture

    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture.capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    destination = tmp_path / "restore-mid-failure"
    original_write = capture.write_confined_file
    writes = []

    def fail_after_first_success(root, relative_path, raw, *, mode=0o444):
        if len(writes) == 1:
            raise OSError("injected mid-restore disk failure")
        original_write(root, relative_path, raw, mode=mode)
        writes.append(str(relative_path))

    monkeypatch.setattr(capture, "write_confined_file", fail_after_first_success)
    with pytest.raises(RawSourceCaptureError, match="RESTORE_FAILED:injected mid-restore disk failure"):
        capture.restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root, destination_root=destination,
        )

    assert len(writes) == 1
    assert not destination.exists()


@pytest.mark.parametrize("candidate_root", ["outside/candidate", "data/forwardish/candidate"])
def test_recovery_dependency_restore_rejects_candidate_root_outside_canonical_prefix(
    tmp_path, candidate_root
):
    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    closure["candidate_market_data_root"] = candidate_root
    closure["candidate_1m"]["path"] = (
        candidate_root + "/data/forward/global_market_candles_1m_v1.jsonl"
    )
    destination = tmp_path / "restore-invalid-candidate-root"

    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE_CANDIDATE_ROOT_INVALID"):
        restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root, destination_root=destination,
        )
    assert not destination.exists()


def test_recovery_dependency_restore_rejects_recovery_artifact_outside_canonical_root(tmp_path):
    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    closure["recovery_artifacts"]["sample_ledger"]["path"] = "data/forward/unrelated/soak.jsonl"
    destination = tmp_path / "restore-invalid-scope"

    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE_ARTIFACT_PATH_INVALID"):
        restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root, destination_root=destination,
        )
    assert not destination.exists()



def test_recovery_dependency_restore_reports_cleanup_failure(tmp_path, monkeypatch):
    import forward.mother_raw_source_capture_v1 as capture

    data_root, artifact_root, payload, _, _ = _fixture(tmp_path)
    closure = capture.capture_mother_recovery_dependency_closure_v1(
        data_root=data_root, recovery_payload=payload, artifact_root=artifact_root,
    )
    destination = tmp_path / "restore-cleanup-failure"

    original_write = capture.write_confined_file
    write_calls = 0

    def fail_after_one_write(*args, **kwargs):
        nonlocal write_calls
        write_calls += 1
        if write_calls == 2:
            raise OSError("injected restore write failure")
        return original_write(*args, **kwargs)

    def fail_cleanup(*_args, **_kwargs):
        raise OSError("injected cleanup failure")

    monkeypatch.setattr(capture, "write_confined_file", fail_after_one_write)
    monkeypatch.setattr(capture.shutil, "rmtree", fail_cleanup)

    with pytest.raises(RawSourceCaptureError, match="RECOVERY_CLOSURE_CLEANUP_FAILED"):
        capture.restore_mother_recovery_dependency_closure_v1(
            closure, artifact_root=artifact_root, destination_root=destination,
        )

    # The helper reports that cleanup could not be proven; it must not claim
    # a clean restore or silently swallow the remaining partial destination.
    assert destination.exists()
    assert any(path.is_file() for path in destination.rglob("*"))
