from __future__ import annotations

import hashlib
import os

import pytest

from forward.source_artifact_store_v1 import (
    SCHEMA,
    SourceArtifactError,
    resolve_source_artifact,
    store_source_artifact,
    create_confined_directory,
)


SCOPE = {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m"}
NEWS_SCOPE = {**SCOPE, "timeframe": None}
RUNTIME_SCOPE = {"source": "hes_mother_runtime", "symbol": "BTC_USDT", "timeframe": None}


def test_store_and_resolve_exact_original_bytes(tmp_path):
    raw = b'{"candles":[[1,2,3]]}\n'
    ref = store_source_artifact(raw, root=tmp_path / "artifacts",
                                kind="market_candles", scope=SCOPE)
    assert ref["schema"] == SCHEMA
    assert ref["sha256"] == hashlib.sha256(raw).hexdigest()
    assert ref["byte_length"] == len(raw)
    assert resolve_source_artifact(ref, root=tmp_path / "artifacts",
                                   expected_kind="market_candles",
                                   expected_scope=SCOPE) == raw


def test_repeated_store_is_idempotent_and_does_not_duplicate(tmp_path):
    root = tmp_path / "artifacts"
    raw = b"immutable\n"
    first = store_source_artifact(raw, root=root, kind="news_snapshot", scope=NEWS_SCOPE)
    second = store_source_artifact(raw, root=root, kind="news_snapshot", scope=NEWS_SCOPE)
    assert first == second
    assert len(list(root.rglob(first["sha256"]))) == 1


@pytest.mark.parametrize("bad_raw", [None, "", b""])
def test_store_rejects_missing_or_empty_bytes(tmp_path, bad_raw):
    with pytest.raises(SourceArtifactError):
        store_source_artifact(bad_raw, root=tmp_path / "artifacts",
                              kind="market_candles", scope=SCOPE)


@pytest.mark.parametrize("bad_kind", [None, [], {}, 1, "unknown"])
def test_store_rejects_malformed_or_unknown_kind_as_domain_error(tmp_path, bad_kind):
    with pytest.raises(SourceArtifactError, match="KIND_INVALID"):
        store_source_artifact(b"data", root=tmp_path / "a",
                              kind=bad_kind, scope=SCOPE)


def test_store_rejects_invalid_scope_and_missing_candle_timeframe(tmp_path):
    with pytest.raises(SourceArtifactError, match="SCOPE_INVALID"):
        store_source_artifact(b"data", root=tmp_path / "b",
                              kind="market_candles", scope={"symbol": "BTC_USDT"})
    with pytest.raises(SourceArtifactError, match="TIMEFRAME_REQUIRED"):
        store_source_artifact(b"data", root=tmp_path / "c",
                              kind="market_candles", scope=NEWS_SCOPE)


def test_news_snapshot_explicitly_allows_no_timeframe(tmp_path):
    ref = store_source_artifact(b"news", root=tmp_path / "news",
                                kind="news_snapshot", scope=NEWS_SCOPE)
    assert resolve_source_artifact(ref, root=tmp_path / "news") == b"news"


def test_resolver_rejects_wrong_scope_or_kind(tmp_path):
    root = tmp_path / "artifacts"
    ref = store_source_artifact(b"market", root=root,
                                kind="market_candles", scope=SCOPE)
    with pytest.raises(SourceArtifactError, match="KIND_MISMATCH"):
        resolve_source_artifact(ref, root=root, expected_kind="news_snapshot")
    with pytest.raises(SourceArtifactError, match="SCOPE_MISMATCH"):
        resolve_source_artifact(ref, root=root,
                                expected_scope={**SCOPE, "timeframe": "1h"})


def test_resolver_rejects_tampered_reference_and_bytes(tmp_path):
    root = tmp_path / "artifacts"
    ref = store_source_artifact(b"original", root=root,
                                kind="market_candles", scope=SCOPE)
    bad = dict(ref, byte_length=999)
    with pytest.raises(SourceArtifactError, match="LENGTH_MISMATCH"):
        resolve_source_artifact(bad, root=root)
    path = root / ref["uri"]
    path.write_bytes(b"tampered")
    with pytest.raises(SourceArtifactError, match="LENGTH_MISMATCH|DIGEST_MISMATCH"):
        resolve_source_artifact(ref, root=root)


def test_resolver_rejects_missing_artifact(tmp_path):
    ref = store_source_artifact(b"source", root=tmp_path / "artifacts",
                                kind="market_candles", scope=SCOPE)
    (tmp_path / "artifacts" / ref["uri"]).unlink()
    with pytest.raises(SourceArtifactError, match="NOT_FOUND"):
        resolve_source_artifact(ref, root=tmp_path / "artifacts")


def test_store_rejects_symlinked_root_and_symlinked_ancestor(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(SourceArtifactError, match="ROOT_UNSAFE"):
        store_source_artifact(b"data", root=link / "artifacts",
                              kind="market_candles", scope=SCOPE)
    ancestor = tmp_path / "ancestor-link"
    ancestor.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(SourceArtifactError, match="ROOT_UNSAFE"):
        store_source_artifact(b"data", root=ancestor / "nested" / "artifacts",
                              kind="market_candles", scope=SCOPE)


def test_resolver_rejects_symlinked_artifact_path(tmp_path):
    root = tmp_path / "artifacts"
    ref = store_source_artifact(b"source", root=root,
                                kind="market_candles", scope=SCOPE)
    path = root / ref["uri"]
    data = path.read_bytes()
    path.unlink()
    outside = tmp_path / "outside"
    outside.write_bytes(data)
    path.symlink_to(outside)
    with pytest.raises(SourceArtifactError, match="DIRECTORY_UNSAFE|TARGET_UNSAFE"):
        resolve_source_artifact(ref, root=root)


def test_store_rejects_symlinked_digest_directory(tmp_path):
    root = tmp_path / "artifacts"
    root.mkdir()
    (root / "sha256").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(SourceArtifactError, match="DIRECTORY_UNSAFE"):
        store_source_artifact(b"source", root=root,
                              kind="market_candles", scope=SCOPE)



@pytest.mark.parametrize("kind", ["runtime_config", "runtime_code"])
def test_runtime_inputs_are_typed_immutable_artifacts_without_market_timeframe(tmp_path, kind):
    raw = b"exact runtime input bytes\\n"
    ref = store_source_artifact(
        raw, root=tmp_path / "runtime-artifacts", kind=kind, scope=RUNTIME_SCOPE,
    )
    assert ref["kind"] == kind
    assert ref["byte_length"] == len(raw)
    assert resolve_source_artifact(
        ref, root=tmp_path / "runtime-artifacts",
        expected_kind=kind, expected_scope=RUNTIME_SCOPE,
    ) == raw



def test_confined_reader_rejects_symlinked_ancestor(tmp_path):
    from forward.source_artifact_store_v1 import read_confined_file

    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.bin").write_bytes(b"outside")
    (root / "nested").symlink_to(outside, target_is_directory=True)
    with pytest.raises(SourceArtifactError, match="DIRECTORY_UNSAFE"):
        read_confined_file(root, "nested/secret.bin")


def test_artifact_store_round_trips_payload_over_legacy_limit(tmp_path):
    raw = b"z" * (64 * 1024 * 1024 + 1)
    root = tmp_path / "large"
    ref = store_source_artifact(raw, root=root, kind="market_candles", scope=SCOPE)
    assert resolve_source_artifact(ref, root=root) == raw



def test_store_and_resolver_reject_fifo_without_blocking(tmp_path):
    root = tmp_path / "artifacts"
    raw = b"fifo-is-not-a-regular-artifact"
    ref = store_source_artifact(raw, root=root, kind="market_candles", scope=SCOPE)
    path = root / ref["uri"]
    path.unlink()
    os.mkfifo(path)

    # A FIFO at a digest path must be rejected promptly, not block the caller.
    with pytest.raises(SourceArtifactError, match="TARGET_UNSAFE"):
        resolve_source_artifact(ref, root=root)
    with pytest.raises(SourceArtifactError, match="TARGET_UNSAFE"):
        store_source_artifact(raw, root=root, kind="market_candles", scope=SCOPE)


def test_create_confined_directory_rejects_non_private_parent(tmp_path):
    parent = tmp_path / "shared-parent"
    parent.mkdir()
    parent.chmod(0o755)
    destination = parent / "restore"

    with pytest.raises(SourceArtifactError, match="PARENT_NOT_PRIVATE"):
        create_confined_directory(destination)

    assert not destination.exists()
