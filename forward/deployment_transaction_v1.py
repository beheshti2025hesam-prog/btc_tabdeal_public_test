"""Atomic, fail-closed release-pointer transactions for HES."""
from __future__ import annotations

import os
from pathlib import Path
import uuid
from typing import Mapping

POINTER_NAMES = ("current", "precision-current", "dashboard-current")


class DeploymentTransactionError(RuntimeError):
    pass


def _release(root: Path, release_id: str) -> Path:
    root = Path(root).resolve(strict=True)
    releases = (root / "releases").resolve(strict=True)
    candidate = releases / release_id
    try:
        target = candidate.resolve(strict=True)
    except OSError as exc:
        raise DeploymentTransactionError("RELEASE_PATH_INVALID") from exc
    if target.parent != releases or target.name != release_id or not target.is_dir():
        raise DeploymentTransactionError("RELEASE_PATH_INVALID")
    from scripts.ops.build_release_manifest_v1 import verify_manifest
    try:
        verify_manifest(target)
    except Exception as exc:
        raise DeploymentTransactionError(f"RELEASE_MANIFEST_INVALID:{type(exc).__name__}") from exc
    return target


def snapshot_pointers(root: Path) -> dict[str, str]:
    root = Path(root).resolve(strict=True)
    releases = (root / "releases").resolve(strict=True)
    snapshot: dict[str, str] = {}
    for name in POINTER_NAMES:
        pointer = root / name
        if not pointer.is_symlink():
            raise DeploymentTransactionError(f"POINTER_NOT_SYMLINK:{name}")
        raw_target = os.readlink(pointer)
        target = (pointer.parent / raw_target).resolve(strict=True)
        if target.parent != releases or not target.is_dir():
            raise DeploymentTransactionError(f"POINTER_TARGET_INVALID:{name}")
        snapshot[name] = raw_target
    return snapshot


def _atomic_set(pointer: Path, target: Path) -> None:
    temp = pointer.with_name(f".{pointer.name}.{uuid.uuid4().hex}.tmp")
    try:
        os.symlink(str(target), temp)
        os.replace(temp, pointer)
        fd = os.open(pointer.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


APPLICATION_POINTER_NAMES = ("current", "precision-current")


def switch_application_release_pointers(
    root: Path,
    targets: Mapping[str, str],
) -> dict[str, str]:
    """Atomically switch selected application pointers without touching dashboard-current.

    The dashboard is an independently pinned visual release. Application promotion
    must preserve that pointer unless a separate dashboard release is explicitly
    reviewed and promoted through its own runbook.
    """
    root = Path(root).resolve(strict=True)
    if not isinstance(targets, Mapping) or not targets:
        raise DeploymentTransactionError("POINTER_TARGETS_EMPTY")
    unknown = set(targets) - set(APPLICATION_POINTER_NAMES)
    if unknown:
        raise DeploymentTransactionError("POINTER_NAME_NOT_ALLOWED")
    if any(not isinstance(release_id, str) or not release_id.strip() for release_id in targets.values()):
        raise DeploymentTransactionError("RELEASE_ID_INVALID")

    resolved_targets = {
        name: _release(root, release_id)
        for name, release_id in targets.items()
    }
    snapshot = snapshot_pointers(root)
    changed: list[str] = []
    try:
        for name in APPLICATION_POINTER_NAMES:
            if name not in resolved_targets:
                continue
            _atomic_set(root / name, resolved_targets[name])
            changed.append(name)
    except Exception:
        # Restore every pointer already changed to its exact pre-transaction target.
        for name in reversed(changed):
            old = Path(snapshot[name])
            if not old.is_absolute():
                old = (root / old).resolve(strict=True)
            else:
                old = old.resolve(strict=True)
            _atomic_set(root / name, old)
        raise
    return snapshot


def switch_release_pointers(root: Path, release_id: str) -> dict[str, str]:
    """Switch current and precision-current together; preserve dashboard-current."""
    return switch_application_release_pointers(
        root,
        {name: release_id for name in APPLICATION_POINTER_NAMES},
    )


def rollback_release_pointers(root: Path, rollback_release_id: str) -> dict[str, str]:
    """Rollback application pointers only; use restore_pointer_snapshot for exact mixed rollback."""
    return switch_application_release_pointers(
        root,
        {name: rollback_release_id for name in APPLICATION_POINTER_NAMES},
    )


def restore_pointer_snapshot(root: Path, snapshot: Mapping[str, str]) -> None:
    root = Path(root).resolve(strict=True)
    releases = (root / "releases").resolve(strict=True)
    if set(snapshot) != set(POINTER_NAMES):
        raise DeploymentTransactionError("POINTER_SNAPSHOT_INCOMPLETE")
    targets: dict[str, Path] = {}
    for name, raw in snapshot.items():
        pointer = root / name
        target = Path(raw)
        if not target.is_absolute():
            target = (pointer.parent / target).resolve(strict=True)
        else:
            target = target.resolve(strict=True)
        if target.parent != releases or not target.is_dir():
            raise DeploymentTransactionError(f"SNAPSHOT_TARGET_INVALID:{name}")
        targets[name] = target
    for name in POINTER_NAMES:
        _atomic_set(root / name, targets[name])
