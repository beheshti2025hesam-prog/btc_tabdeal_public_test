"""Content-addressed immutable source artifacts for deterministic HES replay.

This module stores original source bytes outside Git and returns a small typed
reference suitable for a Journal evidence envelope. It deliberately does not
write to the decision journal or grant trading authority.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
from typing import Any, Mapping

SCHEMA = "hes_source_artifact_ref_v1"
_ALLOWED_KINDS = frozenset({
    "market_candles", "news_snapshot", "market_snapshot", "recovery_evidence",
})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_ARTIFACT_BYTES = 64 * 1024 * 1024


class SourceArtifactError(ValueError):
    """Raised when an artifact cannot be stored or resolved safely."""


def _digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def _validate_scope(scope: Any) -> dict[str, str | None]:
    if not isinstance(scope, Mapping):
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_INVALID")
    if set(scope) != {"source", "symbol", "timeframe"}:
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_INVALID")
    result: dict[str, str | None] = {}
    for key in ("source", "symbol"):
        value = scope.get(key)
        if not isinstance(value, str) or not value or value != value.strip() or len(value) > 128:
            raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_INVALID")
        result[key] = value
    timeframe = scope.get("timeframe")
    if timeframe is not None and (
        not isinstance(timeframe, str) or not timeframe or timeframe != timeframe.strip()
        or len(timeframe) > 32
    ):
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_INVALID")
    result["timeframe"] = timeframe
    return result


def _safe_root(root: str | Path, *, create: bool) -> Path:
    raw_root = Path(root).expanduser()
    if raw_root.exists() and raw_root.is_symlink():
        raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_SYMLINK")
    if not raw_root.exists():
        if not create:
            raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_MISSING")
        raw_root.mkdir(parents=True, mode=0o700)
    resolved = raw_root.resolve(strict=True)
    if not resolved.is_dir() or resolved.is_symlink():
        raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_INVALID")
    return resolved


def _ensure_real_directory(path: Path) -> None:
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    if path.is_symlink() or not path.is_dir():
        raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_UNSAFE")


def store_source_artifact(
    raw: bytes,
    *,
    root: str | Path,
    kind: str,
    scope: Mapping[str, Any],
) -> dict[str, Any]:
    """Persist exact bytes once and return a content-addressed, typed reference."""
    if not isinstance(raw, bytes):
        raise SourceArtifactError("SOURCE_ARTIFACT_BYTES_REQUIRED")
    if not raw or len(raw) > _MAX_ARTIFACT_BYTES:
        raise SourceArtifactError("SOURCE_ARTIFACT_SIZE_INVALID")
    if kind not in _ALLOWED_KINDS:
        raise SourceArtifactError("SOURCE_ARTIFACT_KIND_INVALID")
    safe_scope = _validate_scope(scope)
    base = _safe_root(root, create=True)
    digest = _digest(raw)
    relative = Path("sha256") / digest[:2] / digest[2:4] / digest
    parent = base / relative.parent
    current = base
    for part in relative.parent.parts:
        current = current / part
        _ensure_real_directory(current)
    target = base / relative

    # A pre-existing digest path is accepted only if it is a regular file
    # containing the exact bytes. Never replace or follow a symlink.
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise SourceArtifactError("SOURCE_ARTIFACT_TARGET_UNSAFE")
        existing = target.read_bytes()
        if _digest(existing) != digest or existing != raw:
            raise SourceArtifactError("SOURCE_ARTIFACT_CONTENT_COLLISION")
    else:
        temporary = parent / (".tmp-" + secrets.token_hex(16))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(temporary, flags, 0o600)
        try:
            with os.fdopen(fd, "wb", closefd=True) as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                # Hard-link is atomic and fails rather than overwriting a raced target.
                os.link(temporary, target, follow_symlinks=False)
            except FileExistsError:
                if target.is_symlink() or not target.is_file() or target.read_bytes() != raw:
                    raise SourceArtifactError("SOURCE_ARTIFACT_CONTENT_COLLISION")
            finally:
                temporary.unlink(missing_ok=True)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        if target.is_symlink() or not target.is_file() or _digest(target.read_bytes()) != digest:
            raise SourceArtifactError("SOURCE_ARTIFACT_POSTWRITE_DIGEST_MISMATCH")

    return {
        "schema": SCHEMA,
        "kind": kind,
        "sha256": digest,
        "byte_length": len(raw),
        "uri": "sha256/" + digest[:2] + "/" + digest[2:4] + "/" + digest,
        "scope": safe_scope,
    }


def resolve_source_artifact(
    reference: Mapping[str, Any],
    *,
    root: str | Path,
    expected_kind: str | None = None,
    expected_scope: Mapping[str, Any] | None = None,
) -> bytes:
    """Resolve and re-hash original bytes; any ambiguity or mismatch fails closed."""
    if not isinstance(reference, Mapping) or set(reference) != {
        "schema", "kind", "sha256", "byte_length", "uri", "scope",
    }:
        raise SourceArtifactError("SOURCE_ARTIFACT_REFERENCE_INVALID")
    if reference.get("schema") != SCHEMA:
        raise SourceArtifactError("SOURCE_ARTIFACT_SCHEMA_UNSUPPORTED")
    kind = reference.get("kind")
    if kind not in _ALLOWED_KINDS or (expected_kind is not None and kind != expected_kind):
        raise SourceArtifactError("SOURCE_ARTIFACT_KIND_MISMATCH")
    digest = reference.get("sha256")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise SourceArtifactError("SOURCE_ARTIFACT_DIGEST_INVALID")
    length = reference.get("byte_length")
    if isinstance(length, bool) or not isinstance(length, int) or not 0 < length <= _MAX_ARTIFACT_BYTES:
        raise SourceArtifactError("SOURCE_ARTIFACT_LENGTH_INVALID")
    expected_uri = "sha256/" + digest[:2] + "/" + digest[2:4] + "/" + digest
    if reference.get("uri") != expected_uri:
        raise SourceArtifactError("SOURCE_ARTIFACT_URI_MISMATCH")
    scope = _validate_scope(reference.get("scope"))
    if expected_scope is not None and scope != _validate_scope(expected_scope):
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_MISMATCH")

    base = _safe_root(root, create=False)
    path = base / expected_uri
    current = base
    for part in Path(expected_uri).parts:
        current = current / part
        if current.is_symlink():
            raise SourceArtifactError("SOURCE_ARTIFACT_PATH_SYMLINK")
    if not path.is_file():
        raise SourceArtifactError("SOURCE_ARTIFACT_NOT_FOUND")
    raw = path.read_bytes()
    if len(raw) != length:
        raise SourceArtifactError("SOURCE_ARTIFACT_LENGTH_MISMATCH")
    if _digest(raw) != digest:
        raise SourceArtifactError("SOURCE_ARTIFACT_DIGEST_MISMATCH")
    return raw
