from __future__ import annotations

import hashlib
import os

import pytest

from forward.source_artifact_store_v1 import (
    SCHEMA,
    SourceArtifactError,
    resolve_source_artifact,
    store_source_artifact,
)


SCOPE = {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m"}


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
    first = store_source_artifact(raw, root=root, kind="news_snapshot",
                                  scope={**SCOPE, "timeframe": None})
    second = store_source_artifact(raw, root=root, kind="news_snapshot",
                                   scope={**SCOPE, "timeframe": None})
    assert first == second
    assert len(list(root.rglob(first["sha256"]))) == 1


@pytest.mark.parametrize("bad_raw", [None, "", b""])
def test_store_rejects_missing_or_empty_bytes(tmp_path, bad_raw):
    with pytest.raises(SourceArtifactError):
        store_source_artifact(bad_raw, root=tmp_path / "artifacts",
                              kind="market_candles", scope=SCOPE)


def test_store_rejects_unknown_kind_and_invalid_scope(tmp_path):
    with pytest.raises(SourceArtifactError):
        store_source_artifact(b"data", root=tmp_path / "a",
                              kind="arbitrary", scope=SCOPE)
    with pytest.raises(SourceArtifactError):
        store_source_artifact(b"data", root=tmp_path / "b",
                              kind="market_candles", scope={"symbol": "BTC_USDT"})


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


def test_store_rejects_symlinked_artifact_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(SourceArtifactError, match="ROOT_SYMLINK"):
        store_source_artifact(b"data", root=link,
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
    with pytest.raises(SourceArtifactError, match="PATH_SYMLINK"):
        resolve_source_artifact(ref, root=root)
