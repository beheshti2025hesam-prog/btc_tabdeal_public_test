"""Fail-closed dashboard baseline and time-limited fallback authorization guard.

The production ExecStartPre wrapper may install this file as
/usr/local/sbin/hes-dashboard-release-guard.py. It performs read-only checks
and emits a structured JSON audit record to stdout (captured by systemd journal).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from typing import Any

BASELINE_SCHEMA = "hes_dashboard_protected_baseline_v1"
RELEASE_MANIFEST_SCHEMA = "hes_dashboard_release_manifest_v1"
AUTHORIZATION_SCHEMA = "hes_dashboard_fallback_authorization_v1"
DEFAULT_ROOT = Path("/opt/hes-trade-agent")
DEFAULT_BASELINE = Path("docs/checkpoints/HES_DASHBOARD_PROTECTED_BASELINE_2026-12-13.json")
DEFAULT_AUTHORIZATION = Path("docs/checkpoints/HES_DASHBOARD_FALLBACK_AUTHORIZATION_v1.json")
MAX_AUTHORIZATION_LIFETIME = timedelta(days=7)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RELEASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class DashboardReleaseGuardError(RuntimeError):
    """Stable fail-closed error code for the dashboard release guard."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_protected_json(
    path: Path,
    *,
    expected_owner_uid: int | None,
    error_code: str,
) -> dict[str, Any]:
    try:
        info = path.lstat()
    except OSError as exc:
        raise DashboardReleaseGuardError(error_code) from exc
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise DashboardReleaseGuardError(error_code)
    # Group/world writable authorization or baseline records are not trusted.
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError(error_code)
    if expected_owner_uid is not None and info.st_uid != expected_owner_uid:
        raise DashboardReleaseGuardError(error_code)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DashboardReleaseGuardError(error_code) from exc
    if not isinstance(value, dict):
        raise DashboardReleaseGuardError(error_code)
    return value


def _release_path(root: Path, release_id: str, *, expected_owner_uid: int | None) -> Path:
    if not isinstance(release_id, str) or not _RELEASE_ID.fullmatch(release_id):
        raise DashboardReleaseGuardError("RELEASE_ID_INVALID")
    releases = root / "releases"
    if releases.is_symlink() or not releases.is_dir():
        raise DashboardReleaseGuardError("RELEASES_ROOT_INVALID")
    releases_info = releases.stat()
    if (expected_owner_uid is not None and releases_info.st_uid != expected_owner_uid) or releases_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError("RELEASES_ROOT_UNTRUSTED")
    releases_real = releases.resolve(strict=True)
    candidate = releases / release_id
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise DashboardReleaseGuardError("RELEASE_PATH_INVALID") from exc
    if candidate.is_symlink() or resolved.parent != releases_real or resolved.name != release_id or not resolved.is_dir():
        raise DashboardReleaseGuardError("RELEASE_PATH_INVALID")
    target_info = resolved.stat()
    if (expected_owner_uid is not None and target_info.st_uid != expected_owner_uid) or target_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError("RELEASE_PATH_UNTRUSTED")
    return resolved


def _verify_file_entries(target: Path, entries: Any, *, expected_count: int | None = None, expected_owner_uid: int | None) -> None:
    if not isinstance(entries, list) or not entries:
        raise DashboardReleaseGuardError("RELEASE_FILESET_INVALID")
    if expected_count is not None and (type(expected_count) is not int or expected_count != len(entries)):
        raise DashboardReleaseGuardError("RELEASE_FILE_COUNT_MISMATCH")
    seen: set[str] = set()
    target_real = target.resolve(strict=True)
    for entry in entries:
        if not isinstance(entry, dict):
            raise DashboardReleaseGuardError("RELEASE_FILESET_INVALID")
        rel = entry.get("path")
        expected_hash = entry.get("sha256")
        expected_size = entry.get("size_bytes")
        if (
            not isinstance(rel, str)
            or not rel
            or not isinstance(expected_hash, str)
            or not _SHA256.fullmatch(expected_hash)
            or (expected_size is not None and (type(expected_size) is not int or expected_size < 0))
            or rel in seen
        ):
            raise DashboardReleaseGuardError("RELEASE_FILESET_INVALID")
        seen.add(rel)
        relative = PurePosixPath(rel)
        if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
            raise DashboardReleaseGuardError("RELEASE_FILE_PATH_INVALID")
        candidate = target
        for part in relative.parts:
            candidate = candidate / part
            if candidate.is_symlink():
                raise DashboardReleaseGuardError("RELEASE_FILE_SYMLINK")
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(target_real)
            info = candidate.stat()
        except (OSError, ValueError) as exc:
            raise DashboardReleaseGuardError("RELEASE_FILE_MISSING_OR_OUTSIDE") from exc
        if not stat.S_ISREG(info.st_mode):
            raise DashboardReleaseGuardError("RELEASE_FILE_SIZE_OR_TYPE_MISMATCH")
        if (expected_owner_uid is not None and info.st_uid != expected_owner_uid) or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise DashboardReleaseGuardError("RELEASE_FILE_NOT_PROTECTED")
        if expected_size is not None and info.st_size != expected_size:
            raise DashboardReleaseGuardError("RELEASE_FILE_SIZE_OR_TYPE_MISMATCH")
        if _sha256(candidate) != expected_hash:
            raise DashboardReleaseGuardError("RELEASE_FILE_HASH_MISMATCH")


def _verify_release_manifest(
    target: Path,
    *,
    expected_sha256: str,
    expected_release_id: str,
    expected_owner_uid: int | None,
) -> dict[str, Any]:
    manifest_path = target / "HES_RELEASE_MANIFEST_v1.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_MISSING")
    manifest_info = manifest_path.stat()
    if (expected_owner_uid is not None and manifest_info.st_uid != expected_owner_uid) or manifest_info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_NOT_PROTECTED")
    if not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_EXPECTATION_INVALID")
    if _sha256(manifest_path) != expected_sha256:
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_HASH_MISMATCH")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_INVALID") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != RELEASE_MANIFEST_SCHEMA
        or manifest.get("release_id") != expected_release_id
    ):
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_IDENTITY_MISMATCH")
    _verify_file_entries(
        target,
        manifest.get("files"),
        expected_count=manifest.get("file_count"),
        expected_owner_uid=expected_owner_uid,
    )
    return manifest


def _parse_utc(value: Any, code: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise DashboardReleaseGuardError(code)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DashboardReleaseGuardError(code) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DashboardReleaseGuardError(code)
    return parsed.astimezone(timezone.utc)


def _verify_approval_evidence(
    root: Path,
    relative_path: str,
    expected_sha256: str,
    *,
    expected_owner_uid: int | None,
) -> None:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_PATH_INVALID")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    try:
        info = path.lstat()
    except OSError as exc:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    if expected_owner_uid is not None and info.st_uid != expected_owner_uid:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    if _sha256(path) != expected_sha256:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_HASH_MISMATCH")


def _verify_approval_evidence(
    root: Path,
    relative_path: str,
    expected_sha256: str,
    *,
    expected_owner_uid: int | None,
) -> None:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_PATH_INVALID")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    try:
        info = path.lstat()
    except OSError as exc:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    if expected_owner_uid is not None and info.st_uid != expected_owner_uid:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_UNTRUSTED")
    if _sha256(path) != expected_sha256:
        raise DashboardReleaseGuardError("FALLBACK_APPROVAL_EVIDENCE_HASH_MISMATCH")


def _verify_fallback_authorization(
    authorization_path: Path,
    *,
    root: Path,
    expected_owner_uid: int | None,
    baseline: dict[str, Any],
    baseline_manifest: dict[str, Any],
    target_release: str,
    target_manifest_sha256: str,
    now: datetime,
) -> dict[str, Any]:
    auth = _read_protected_json(
        authorization_path,
        expected_owner_uid=expected_owner_uid,
        error_code="FALLBACK_AUTHORIZATION_UNTRUSTED_OR_MISSING",
    )
    required_text = (
        "authorization_id",
        "reason",
        "target_release",
        "target_manifest_sha256",
        "source_baseline_release",
        "source_baseline_manifest_sha256",
        "approved_by",
        "approval_ref",
        "approval_evidence_path",
        "approval_evidence_sha256",
    )
    if auth.get("schema") != AUTHORIZATION_SCHEMA or auth.get("status") != "APPROVED":
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_SCHEMA_INVALID")
    if any(not isinstance(auth.get(key), str) or not auth[key].strip() for key in required_text):
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_FIELDS_MISSING")
    if len(auth["reason"].strip()) < 20 or not _SHA256.fullmatch(auth["approval_evidence_sha256"]):
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_EVIDENCE_INVALID")
    if not _SHA256.fullmatch(auth["target_manifest_sha256"]) or not _SHA256.fullmatch(auth["source_baseline_manifest_sha256"]):
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_HASH_INVALID")
    if auth["target_release"] != target_release or auth["target_manifest_sha256"] != target_manifest_sha256:
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_TARGET_MISMATCH")
    if (
        auth["source_baseline_release"] != baseline.get("baseline_release")
        or auth["source_baseline_manifest_sha256"] != baseline.get("release_manifest_sha256")
    ):
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_SOURCE_MISMATCH")
    _verify_approval_evidence(
        root,
        auth["approval_evidence_path"],
        auth["approval_evidence_sha256"],
        expected_owner_uid=expected_owner_uid,
    )
    created = _parse_utc(auth.get("created_at_utc"), "FALLBACK_AUTHORIZATION_TIME_INVALID")
    expires = _parse_utc(auth.get("expires_at_utc"), "FALLBACK_AUTHORIZATION_TIME_INVALID")
    now_utc = now.astimezone(timezone.utc)
    if created > now_utc + timedelta(minutes=5) or expires <= now_utc or expires <= created:
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_EXPIRED_OR_INVALID")
    if expires - created > MAX_AUTHORIZATION_LIFETIME:
        raise DashboardReleaseGuardError("FALLBACK_AUTHORIZATION_LIFETIME_TOO_LONG")
    # Only the immediate parent of the protected baseline can be authorized.
    if baseline_manifest.get("parent_release") != target_release:
        raise DashboardReleaseGuardError("FALLBACK_NOT_IMMEDIATE_PARENT")
    return {
        "authorization_id": auth["authorization_id"],
        "reason": auth["reason"],
        "approved_by": auth["approved_by"],
        "approval_ref": auth["approval_ref"],
        "approval_evidence_path": auth["approval_evidence_path"],
        "approval_evidence_sha256": auth["approval_evidence_sha256"],
        "authorization_record_sha256": _sha256(authorization_path),
        "target_manifest_sha256": target_manifest_sha256,
        "created_at_utc": created.isoformat(),
        "expires_at_utc": expires.isoformat(),
    }


def verify_dashboard_pointer(
    root: Path = DEFAULT_ROOT,
    *,
    baseline_record_path: Path | None = None,
    authorization_record_path: Path | None = None,
    expected_owner_uid: int | None = 0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify the active dashboard pointer against baseline or approved immediate parent.

    This function is read-only. It never changes symlinks, manifests, authorization
    records, services, timers, or application data.
    """
    root = Path(root).resolve(strict=True)
    baseline_path = baseline_record_path or (root / DEFAULT_BASELINE)
    auth_path = authorization_record_path or (root / DEFAULT_AUTHORIZATION)
    baseline = _read_protected_json(
        baseline_path,
        expected_owner_uid=expected_owner_uid,
        error_code="PROTECTED_BASELINE_UNTRUSTED_OR_MISSING",
    )
    if baseline.get("schema") != BASELINE_SCHEMA:
        raise DashboardReleaseGuardError("PROTECTED_BASELINE_SCHEMA_INVALID")
    baseline_release = baseline.get("baseline_release")
    baseline_target = _release_path(root, baseline_release, expected_owner_uid=expected_owner_uid)
    try:
        recorded_baseline_path = Path(str(baseline.get("baseline_path", ""))).resolve(strict=True)
    except OSError as exc:
        raise DashboardReleaseGuardError("PROTECTED_BASELINE_PATH_MISMATCH") from exc
    if recorded_baseline_path != baseline_target:
        raise DashboardReleaseGuardError("PROTECTED_BASELINE_PATH_MISMATCH")
    baseline_manifest_sha = baseline.get("release_manifest_sha256")
    baseline_manifest = _verify_release_manifest(
        baseline_target,
        expected_sha256=baseline_manifest_sha,
        expected_release_id=baseline_release,
        expected_owner_uid=expected_owner_uid,
    )
    _verify_file_entries(baseline_target, baseline.get("files"), expected_owner_uid=expected_owner_uid)
    pointer = root / "dashboard-current"
    if not pointer.is_symlink():
        raise DashboardReleaseGuardError("DASHBOARD_POINTER_NOT_SYMLINK")
    try:
        actual_raw = pointer.resolve(strict=True)
        actual = _release_path(root, actual_raw.name, expected_owner_uid=expected_owner_uid)
        if actual != actual_raw:
            raise DashboardReleaseGuardError("DASHBOARD_POINTER_TARGET_INVALID")
    except (OSError, ValueError) as exc:
        raise DashboardReleaseGuardError("DASHBOARD_POINTER_TARGET_INVALID") from exc
    if actual == baseline_target:
        return {
            "status": "OK",
            "mode": "PROTECTED_BASELINE",
            "release_id": baseline_release,
            "manifest_sha256": baseline_manifest_sha,
        }
    target_release = actual.name
    target_manifest_path = actual / "HES_RELEASE_MANIFEST_v1.json"
    if target_manifest_path.is_symlink() or not target_manifest_path.is_file():
        raise DashboardReleaseGuardError("RELEASE_MANIFEST_MISSING")
    target_manifest_sha = _sha256(target_manifest_path)
    auth_details = _verify_fallback_authorization(
        auth_path,
        root=root,
        expected_owner_uid=expected_owner_uid,
        baseline=baseline,
        baseline_manifest=baseline_manifest,
        target_release=target_release,
        target_manifest_sha256=target_manifest_sha,
        now=now or datetime.now(timezone.utc),
    )
    _verify_release_manifest(
        actual,
        expected_sha256=target_manifest_sha,
        expected_release_id=target_release,
        expected_owner_uid=expected_owner_uid,
    )
    return {
        "status": "OK",
        "mode": "APPROVED_FALLBACK",
        "release_id": target_release,
        "manifest_sha256": target_manifest_sha,
        "authorization": auth_details,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--baseline-record", type=Path, default=None)
    parser.add_argument("--authorization-record", type=Path, default=None)
    parser.add_argument("--expected-owner-uid", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        result = verify_dashboard_pointer(
            args.root,
            baseline_record_path=args.baseline_record,
            authorization_record_path=args.authorization_record,
            expected_owner_uid=args.expected_owner_uid,
        )
    except DashboardReleaseGuardError as exc:
        print(json.dumps({"status": "BLOCKED", "error": exc.code}, sort_keys=True))
        return 41 if exc.code.startswith("FALLBACK_") else 43 if "MANIFEST" in exc.code or "BASELINE" in exc.code or "RELEASE_FILE" in exc.code else 42
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
