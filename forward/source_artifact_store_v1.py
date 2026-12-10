"""Content-addressed immutable source artifacts for deterministic HES replay.

The store persists exact source bytes outside Git and returns a typed reference
for a Journal evidence envelope. All filesystem traversal is descriptor-relative
and rejects symlinks; this module never writes the decision Journal.
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Any, Mapping

SCHEMA = "hes_source_artifact_ref_v1"
_ALLOWED_KINDS = frozenset({
    "market_candles", "news_snapshot", "market_snapshot", "recovery_evidence",
    "market_segment", "market_segment_manifest", "decision_journal", "decision_journal_projection_zstd",
    "runtime_config", "runtime_code",
})
_TIMEFRAME_REQUIRED_KINDS = frozenset({"market_candles", "market_snapshot"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_ARTIFACT_BYTES = 512 * 1024 * 1024
_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_FILE_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


class SourceArtifactError(ValueError):
    """Raised when an artifact cannot be stored or resolved safely."""


def _digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def _validate_kind(kind: Any) -> str:
    if not isinstance(kind, str) or kind not in _ALLOWED_KINDS:
        raise SourceArtifactError("SOURCE_ARTIFACT_KIND_INVALID")
    return kind


def _validate_scope(scope: Any, *, kind: str) -> dict[str, str | None]:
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
    required = kind in _TIMEFRAME_REQUIRED_KINDS
    if required and (not isinstance(timeframe, str) or not timeframe or timeframe != timeframe.strip()):
        raise SourceArtifactError("SOURCE_ARTIFACT_TIMEFRAME_REQUIRED")
    if timeframe is not None and (
        not isinstance(timeframe, str) or not timeframe or timeframe != timeframe.strip()
        or len(timeframe) > 32
    ):
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_INVALID")
    result["timeframe"] = timeframe
    return result


def _require_dirfd_support() -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise SourceArtifactError("SOURCE_ARTIFACT_SECURE_DIRFD_UNAVAILABLE")


def _open_absolute_directory(path: str | Path, *, create: bool) -> int:
    """Open every component without following symlinks, optionally creating it."""
    _require_dirfd_support()
    absolute = Path(os.path.abspath(os.path.expanduser(os.fspath(path))))
    if not absolute.is_absolute():
        raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_INVALID")
    fd = os.open("/", _DIR_FLAGS)
    try:
        for part in absolute.parts[1:]:
            if part in ("", ".", ".."):
                raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_INVALID")
            try:
                child = os.open(part, _DIR_FLAGS, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_MISSING")
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
                try:
                    child = os.open(part, _DIR_FLAGS, dir_fd=fd)
                except OSError as exc:
                    raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_UNSAFE") from exc
            except OSError as exc:
                raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_UNSAFE") from exc
            os.close(fd)
            fd = child
        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            raise SourceArtifactError("SOURCE_ARTIFACT_ROOT_INVALID")
        return fd
    except Exception:
        os.close(fd)
        raise


def _open_child_directory(parent_fd: int, name: str, *, create: bool) -> int:
    try:
        return os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        if not create:
            raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_MISSING")
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent_fd)
            os.fsync(parent_fd)
        except FileExistsError:
            pass
        try:
            return os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
        except OSError as exc:
            raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_UNSAFE") from exc
    except OSError as exc:
        raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_UNSAFE") from exc


def _open_artifact_parent(root_fd: int, digest: str, *, create: bool) -> int:
    current = os.dup(root_fd)
    try:
        for part in ("sha256", digest[:2], digest[2:4]):
            child = _open_child_directory(current, part, create=create)
            os.close(current)
            current = child
        return current
    except Exception:
        os.close(current)
        raise


def _read_regular_file(parent_fd: int, name: str, *, max_bytes: int | None = None) -> bytes:
    """Read a regular file in bounded chunks; reject oversize and growth during read."""
    limit = _MAX_ARTIFACT_BYTES if max_bytes is None else max_bytes
    try:
        fd = os.open(name, _FILE_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError as exc:
        raise SourceArtifactError("SOURCE_ARTIFACT_NOT_FOUND") from exc
    except OSError as exc:
        raise SourceArtifactError("SOURCE_ARTIFACT_TARGET_UNSAFE") from exc
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode):
            raise SourceArtifactError("SOURCE_ARTIFACT_TARGET_UNSAFE")
        if metadata.st_size < 0 or metadata.st_size > limit:
            raise SourceArtifactError("SOURCE_ARTIFACT_SIZE_INVALID")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, min(1024 * 1024, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise SourceArtifactError("SOURCE_ARTIFACT_SIZE_INVALID")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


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
    kind = _validate_kind(kind)
    safe_scope = _validate_scope(scope, kind=kind)
    root_fd = _open_absolute_directory(root, create=True)
    digest = _digest(raw)
    parent_fd = -1
    try:
        parent_fd = _open_artifact_parent(root_fd, digest, create=True)
        target = digest
        try:
            existing = _read_regular_file(parent_fd, target)
        except SourceArtifactError as exc:
            if str(exc) != "SOURCE_ARTIFACT_NOT_FOUND":
                raise
            temporary = ".tmp-" + secrets.token_hex(16)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            temp_fd = os.open(temporary, flags, 0o600, dir_fd=parent_fd)
            try:
                try:
                    view = memoryview(raw)
                    while view:
                        written = os.write(temp_fd, view)
                        if written <= 0:
                            raise SourceArtifactError("SOURCE_ARTIFACT_WRITE_FAILED")
                        view = view[written:]
                    os.fsync(temp_fd)
                finally:
                    os.close(temp_fd)
            except Exception:
                try:
                    os.unlink(temporary, dir_fd=parent_fd)
                    os.fsync(parent_fd)
                except FileNotFoundError:
                    pass
                raise
            try:
                try:
                    os.link(
                        temporary, target,
                        src_dir_fd=parent_fd, dst_dir_fd=parent_fd,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    raced = _read_regular_file(parent_fd, target)
                    if raced != raw:
                        raise SourceArtifactError("SOURCE_ARTIFACT_CONTENT_COLLISION")
                os.unlink(temporary, dir_fd=parent_fd)
                # Persist both publication and temporary-name removal.
                os.fsync(parent_fd)
            except Exception:
                try:
                    os.unlink(temporary, dir_fd=parent_fd)
                    os.fsync(parent_fd)
                except FileNotFoundError:
                    pass
                raise
            existing = _read_regular_file(parent_fd, target)
        if len(existing) != len(raw) or _digest(existing) != digest or existing != raw:
            raise SourceArtifactError("SOURCE_ARTIFACT_CONTENT_COLLISION")
    finally:
        if parent_fd >= 0:
            os.close(parent_fd)
        os.close(root_fd)

    return {
        "schema": SCHEMA,
        "kind": kind,
        "sha256": digest,
        "byte_length": len(raw),
        "uri": "sha256/" + digest[:2] + "/" + digest[2:4] + "/" + digest,
        "scope": safe_scope,
    }




def read_confined_file(
    root: str | Path, relative_path: str | Path, *, max_bytes: int = _MAX_ARTIFACT_BYTES,
) -> bytes:
    """Read one regular file beneath root without following any path component."""
    relative = Path(relative_path)
    if relative.is_absolute() or not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
        raise SourceArtifactError("SOURCE_ARTIFACT_RELATIVE_PATH_INVALID")
    root_fd = _open_absolute_directory(root, create=False)
    parent_fd = os.dup(root_fd)
    try:
        for part in relative.parts[:-1]:
            child = _open_child_directory(parent_fd, part, create=False)
            os.close(parent_fd)
            parent_fd = child
        return _read_regular_file(parent_fd, relative.parts[-1], max_bytes=max_bytes)
    finally:
        os.close(parent_fd)
        os.close(root_fd)


def create_confined_directory(path: str | Path) -> None:
    """Atomically create one fresh directory below a no-follow parent."""
    _require_dirfd_support()
    absolute = Path(os.path.abspath(os.path.expanduser(os.fspath(path))))
    if not absolute.is_absolute() or not absolute.name or absolute.name in (".", ".."):
        raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_PATH_INVALID")
    parent_fd = _open_absolute_directory(absolute.parent, create=False)
    try:
        parent_info = os.fstat(parent_fd)
        if (
            not stat.S_ISDIR(parent_info.st_mode)
            or parent_info.st_uid != os.geteuid()
            or parent_info.st_mode & 0o022
        ):
            raise SourceArtifactError("SOURCE_ARTIFACT_PARENT_NOT_PRIVATE")
        try:
            os.mkdir(absolute.name, mode=0o700, dir_fd=parent_fd)
        except FileExistsError as exc:
            raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_ALREADY_EXISTS") from exc
        os.fsync(parent_fd)
    except OSError as exc:
        raise SourceArtifactError("SOURCE_ARTIFACT_DIRECTORY_CREATE_FAILED") from exc
    finally:
        os.close(parent_fd)


def write_confined_file(
    root: str | Path, relative_path: str | Path, raw: bytes, *, mode: int = 0o444,
) -> None:
    """Create one new file beneath root using no-follow dirfd traversal."""
    _require_dirfd_support()
    relative = Path(relative_path)
    if (
        relative.is_absolute() or not relative.parts
        or chr(92) in os.fspath(relative_path)
        or any(part in ("", ".", "..") for part in relative.parts)
    ):
        raise SourceArtifactError("SOURCE_ARTIFACT_RELATIVE_PATH_INVALID")
    if not isinstance(raw, bytes) or len(raw) > _MAX_ARTIFACT_BYTES:
        raise SourceArtifactError("SOURCE_ARTIFACT_SIZE_INVALID")
    if type(mode) is not int or mode < 0 or mode > 0o777:
        raise SourceArtifactError("SOURCE_ARTIFACT_MODE_INVALID")

    root_fd = _open_absolute_directory(root, create=False)
    parent_fd = os.dup(root_fd)
    try:
        for part in relative.parts[:-1]:
            child = _open_child_directory(parent_fd, part, create=True)
            os.close(parent_fd)
            parent_fd = child
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(relative.parts[-1], flags, 0o600, dir_fd=parent_fd)
        except FileExistsError as exc:
            raise SourceArtifactError("SOURCE_ARTIFACT_RESTORE_COLLISION") from exc
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise SourceArtifactError("SOURCE_ARTIFACT_RESTORE_TARGET_UNSAFE")
            view = memoryview(raw)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise SourceArtifactError("SOURCE_ARTIFACT_RESTORE_WRITE_FAILED")
                view = view[written:]
            os.fchmod(fd, mode)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)
        os.close(root_fd)


def resolve_source_artifact(
    reference: Mapping[str, Any],
    *,
    root: str | Path,
    expected_kind: str | None = None,
    expected_scope: Mapping[str, Any] | None = None,
) -> bytes:
    """Resolve and re-hash original bytes; ambiguity or mismatch fails closed."""
    if not isinstance(reference, Mapping) or set(reference) != {
        "schema", "kind", "sha256", "byte_length", "uri", "scope",
    }:
        raise SourceArtifactError("SOURCE_ARTIFACT_REFERENCE_INVALID")
    if reference.get("schema") != SCHEMA:
        raise SourceArtifactError("SOURCE_ARTIFACT_SCHEMA_UNSUPPORTED")
    kind = _validate_kind(reference.get("kind"))
    if expected_kind is not None and _validate_kind(expected_kind) != kind:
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
    scope = _validate_scope(reference.get("scope"), kind=kind)
    if expected_scope is not None and scope != _validate_scope(expected_scope, kind=kind):
        raise SourceArtifactError("SOURCE_ARTIFACT_SCOPE_MISMATCH")

    root_fd = _open_absolute_directory(root, create=False)
    parent_fd = -1
    try:
        parent_fd = _open_artifact_parent(root_fd, digest, create=False)
        raw = _read_regular_file(parent_fd, digest)
    finally:
        if parent_fd >= 0:
            os.close(parent_fd)
        os.close(root_fd)
    if len(raw) != length:
        raise SourceArtifactError("SOURCE_ARTIFACT_LENGTH_MISMATCH")
    if _digest(raw) != digest:
        raise SourceArtifactError("SOURCE_ARTIFACT_DIGEST_MISMATCH")
    return raw
