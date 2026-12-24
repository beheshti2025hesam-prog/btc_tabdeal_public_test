#!/usr/bin/env python3
"""Dependency-aware, fail-closed Smart Cleanup Manager (audit/planner only).

Consumes the existing IDLM v1 inventory. It has no delete, move, truncate,
compression, rotation, or service-mutation path. Unknown means KEEP.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import pwd
from pathlib import Path
import shutil
import shlex
import stat
import subprocess
import tempfile
import re
from typing import Any

PROJECT_ROOT = Path("/opt/hes-trade-agent")
ACTIVE_POINTERS = (PROJECT_ROOT / "current", PROJECT_ROOT / "current-before-4329a3df")
PROTECTED_PREFIXES = ("KEEP_",)
REVIEWABLE_CLASSES = {"REVIEW_STALE_TEMP", "REVIEW_TEMP", "REVIEW_REGENERABLE_CACHE", "REVIEW_SYSTEM_LOG_RETENTION", "REVIEW_LOG_POLICY"}


def _under(path: str, root: str) -> bool:
    try:
        return os.path.commonpath((os.path.abspath(path), os.path.abspath(root))) == os.path.abspath(root)
    except (ValueError, OSError):
        return False


def _proc_references() -> tuple[list[dict[str, Any]], int]:
    """Collect live process cwd/root/fd paths without following candidate symlinks."""
    refs: list[dict[str, Any]] = []
    errors = 0
    proc = Path("/proc")
    try:
        pids = [p for p in proc.iterdir() if p.name.isdigit()]
    except OSError:
        return refs, 1
    for entry in pids:
        pid = entry.name
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()[:120]
        except OSError:
            comm = "unknown"
        for kind in ("cwd", "root"):
            try:
                target = os.readlink(entry / kind)
                if target.startswith("/"):
                    refs.append({"pid": int(pid), "comm": comm, "kind": kind, "path": target.removesuffix(" (deleted)")})
            except FileNotFoundError:
                pass
            except PermissionError:
                errors += 1
            except OSError:
                pass
        fd_dir = entry / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except FileNotFoundError:
            continue
        except PermissionError:
            errors += 1
            continue
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(fd)
                if target.startswith("/"):
                    refs.append({"pid": int(pid), "comm": comm, "kind": "fd", "path": target.removesuffix(" (deleted)")})
            except FileNotFoundError:
                pass
            except PermissionError:
                errors += 1
            except OSError:
                pass
    return refs, errors


def _expand_systemd_path_reference(unit: str, key: str, value: str) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    if value.strip():
        refs.append({"unit": unit, "property": key, "value": value[:2000]})
    bases = {
        "StateDirectory": "/var/lib",
        "CacheDirectory": "/var/cache",
        "LogsDirectory": "/var/log",
        "RuntimeDirectory": "/run",
    }
    base = bases.get(key)
    if base:
        for raw_name in value.split():
            name = raw_name.split(":", 1)[0]
            if not name:
                continue
            resolved = name if name.startswith("/") else str(Path(base) / name)
            refs.append({"unit": unit, "property": key + "_resolved", "value": resolved})
    return refs


def _is_concrete_systemd_unit(unit: str) -> bool:
    return not unit.endswith(("@.service", "@.timer"))


def _systemd_references() -> tuple[list[dict[str, str]], int]:
    """Inspect running units and enabled service/timer declarations for path dependencies."""
    refs: list[dict[str, str]] = []
    errors = 0
    unit_names: set[str] = set()
    listing_commands = (
        ["systemctl", "list-units", "--type=service", "--state=running", "--no-legend", "--plain"],
        ["systemctl", "list-units", "--type=timer", "--state=active", "--no-legend", "--plain"],
        ["systemctl", "list-unit-files", "--type=service", "--state=enabled", "--no-legend", "--no-pager"],
        ["systemctl", "list-unit-files", "--type=timer", "--state=enabled", "--no-legend", "--no-pager"],
    )
    for command in listing_commands:
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired):
            errors += 1
            continue
        if result.returncode != 0:
            errors += 1
            continue
        for line in result.stdout.splitlines():
            fields = line.split()
            if fields and fields[0].endswith((".service", ".timer")) and _is_concrete_systemd_unit(fields[0]):
                unit_names.add(fields[0])
    properties = "ExecStart,ExecStartPre,ExecStartPost,WorkingDirectory,EnvironmentFiles,ReadWritePaths,ReadOnlyPaths,RequiresMountsFor,BindPaths,BindReadOnlyPaths,RootDirectory,RootImage,InaccessiblePaths,TemporaryFileSystem,ConditionPathExists,ConditionPathIsDirectory,StateDirectory,CacheDirectory,LogsDirectory,RuntimeDirectory"
    for unit in sorted(unit_names):
        try:
            result = subprocess.run(
                ["systemctl", "show", unit, f"--property={properties}"],
                capture_output=True, text=True, timeout=10, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            errors += 1
            continue
        if result.returncode != 0:
            errors += 1
            continue
        for prop in result.stdout.splitlines():
            key, _, value = prop.partition("=")
            refs.extend(_expand_systemd_path_reference(unit, key, value))
    return refs, errors


def _register_scheduled_file(
    path: Path, kind: str, home: str | None, username: str | None,
    files: dict[Path, tuple[str, str | None, str | None]], refs: list[dict[str, str]],
) -> int:
    """Register regular jobs and safely inspect symlinked cron/config entries."""
    try:
        if path.is_symlink():
            target = path.resolve(strict=True)
            if not target.is_file():
                refs.append({"unit": str(path), "property": kind + "_unresolved_symlink", "value": str(path)})
                return 1
            files[target] = (kind, home, username)
            refs.append({"unit": str(path), "property": kind + "_symlink_path", "value": str(path)})
            refs.append({"unit": str(path), "property": kind + "_symlink_target", "value": str(target)})
            return 0
        if path.is_file():
            files[path] = (kind, home, username)
        return 0
    except (OSError, RuntimeError):
        refs.append({"unit": str(path), "property": kind + "_unresolved_path", "value": str(path)})
        return 1


def _user_systemd_runtime_references(
    *, linger_dir: Path = Path("/var/lib/systemd/linger"),
) -> tuple[list[dict[str, str]], int]:
    """Inspect active and lingering user managers from logind and systemd state."""
    refs: list[dict[str, str]] = []
    errors = 0
    users: dict[str, str] = {}
    active_manager_uids: set[str] = set()

    try:
        listed = subprocess.run(
            ["loginctl", "list-users", "--no-legend", "--no-pager"],
            capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        listed = None
        errors += 1
    if listed is not None:
        if listed.returncode != 0:
            errors += 1
        else:
            for line in listed.stdout.splitlines():
                fields = line.split()
                if len(fields) < 2 or not fields[0].isdigit():
                    errors += 1
                    continue
                users[fields[0]] = fields[1]

    # loginctl list-users may omit a lingered account without an interactive
    # session. The linger registry is an independent source of user managers.
    try:
        linger_stat = linger_dir.lstat()
    except FileNotFoundError:
        linger_stat = None
    except OSError:
        linger_stat = None
        errors += 1
    if linger_stat is not None:
        if not stat.S_ISDIR(linger_stat.st_mode):
            errors += 1
        else:
            try:
                linger_entries = list(linger_dir.iterdir())
            except OSError:
                linger_entries = []
                errors += 1
            for entry in linger_entries:
                try:
                    entry_stat = entry.lstat()
                except OSError:
                    errors += 1
                    continue
                if not stat.S_ISREG(entry_stat.st_mode):
                    refs.append({"unit": entry.name, "property": "linger_entry_unexpected_type", "value": str(entry)})
                    errors += 1
                    continue
                username = entry.name
                try:
                    account = pwd.getpwnam(username)
                except KeyError:
                    refs.append({"unit": username, "property": "linger_user_unresolved", "value": str(entry)})
                    errors += 1
                    continue
                users[str(account.pw_uid)] = account.pw_name

    # Also inspect system user@UID.service units so a running manager is not
    # missed if logind's user list is temporarily incomplete.
    try:
        managers = subprocess.run(
            ["systemctl", "list-units", "--all", "--type=service", "--no-legend", "--plain", "--no-pager", "user@*.service"],
            capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        managers = None
        errors += 1
    if managers is not None:
        if managers.returncode != 0:
            errors += 1
        else:
            for line in managers.stdout.splitlines():
                fields = line.split()
                if len(fields) < 4 or not fields[0].startswith("user@") or not fields[0].endswith(".service"):
                    continue
                if fields[2] not in ("active", "activating", "reloading"):
                    continue
                uid = fields[0][5:-8]
                if not uid.isdigit():
                    errors += 1
                    continue
                active_manager_uids.add(uid)
                try:
                    account = pwd.getpwuid(int(uid))
                except KeyError:
                    refs.append({"unit": fields[0], "property": "system_user_manager_unresolved", "value": fields[0]})
                    errors += 1
                    continue
                users[uid] = account.pw_name

    properties = "ExecStart,ExecStartPre,ExecStartPost,WorkingDirectory,EnvironmentFiles,ReadWritePaths,ReadOnlyPaths,RequiresMountsFor,BindPaths,BindReadOnlyPaths,RootDirectory,RootImage,InaccessiblePaths,TemporaryFileSystem,ConditionPathExists,ConditionPathIsDirectory,StateDirectory,CacheDirectory,LogsDirectory,RuntimeDirectory"
    for uid, username in sorted(users.items(), key=lambda item: (item[1], item[0])):
        try:
            state_result = subprocess.run(
                ["loginctl", "show-user", username, "--property=State,Linger,RuntimePath", "--no-pager"],
                capture_output=True, text=True, timeout=10, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            errors += 1
            continue
        if state_result.returncode != 0:
            errors += 1
            continue
        state = {}
        for item in state_result.stdout.splitlines():
            key, _, value = item.partition("=")
            state[key] = value
        linger_file = (linger_dir / username).is_file()
        manager_active = uid in active_manager_uids
        if state.get("State") != "active" and state.get("Linger") != "yes" and not linger_file and not manager_active:
            continue
        if linger_file and state.get("Linger") != "yes":
            refs.append({"unit": username, "property": "linger_registry_logind_mismatch", "value": str(linger_dir / username)})
            errors += 1
            continue
        runtime = state.get("RuntimePath") or f"/run/user/{uid}"
        bus = Path(runtime) / "bus"
        if not bus.exists():
            errors += 1
            continue
        prefix = [
            "runuser", "-u", username, "--", "env",
            f"XDG_RUNTIME_DIR={runtime}",
            f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}",
            "systemctl", "--user",
        ]
        unit_names: set[str] = set()
        commands = (
            ["list-units", "--type=service", "--state=running", "--no-legend", "--plain", "--no-pager"],
            ["list-units", "--type=timer", "--state=active", "--no-legend", "--plain", "--no-pager"],
            ["list-unit-files", "--type=service", "--state=enabled", "--no-legend", "--no-pager"],
            ["list-unit-files", "--type=timer", "--state=enabled", "--no-legend", "--no-pager"],
        )
        for args in commands:
            try:
                result = subprocess.run(prefix + args, capture_output=True, text=True, timeout=20, check=False)
            except (OSError, subprocess.TimeoutExpired):
                errors += 1
                continue
            if result.returncode != 0:
                errors += 1
                continue
            for row in result.stdout.splitlines():
                unit_fields = row.split()
                if unit_fields and unit_fields[0].endswith((".service", ".timer")) and _is_concrete_systemd_unit(unit_fields[0]):
                    unit_names.add(unit_fields[0])
        for unit in sorted(unit_names):
            try:
                result = subprocess.run(
                    prefix + ["show", unit, f"--property={properties}"],
                    capture_output=True, text=True, timeout=10, check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                errors += 1
                continue
            if result.returncode != 0:
                errors += 1
                continue
            for prop in result.stdout.splitlines():
                key, _, value = prop.partition("=")
                refs.extend(_expand_systemd_path_reference(f"{username}:{unit}", key, value))
    return refs, errors


def _scheduled_job_references() -> tuple[list[dict[str, str]], int]:
    """Read cron, enabled user units, tmpfiles, logrotate and apt path declarations."""
    refs: list[dict[str, str]] = []
    errors = 0
    files: dict[Path, tuple[str, str | None, str | None]] = {}

    def add_file(path: Path, kind: str, home: str | None = None, username: str | None = None) -> None:
        nonlocal errors
        errors += _register_scheduled_file(path, kind, home, username, files, refs)

    add_file(Path("/etc/crontab"), "cron", None, None)
    for root in (Path("/etc/cron.d"), Path("/etc/cron.hourly"), Path("/etc/cron.daily"),
                 Path("/etc/cron.weekly"), Path("/etc/cron.monthly"),
                 Path("/var/spool/cron"), Path("/var/spool/cron/crontabs")):
        try:
            root_exists = root.is_dir()
        except OSError:
            errors += 1
            continue
        if not root_exists:
            continue
        try:
            for path in root.iterdir():
                add_file(path, "cron", None, None)
        except OSError:
            errors += 1

    for root in (Path("/etc/tmpfiles.d"), Path("/usr/lib/tmpfiles.d"), Path("/lib/tmpfiles.d"),
                 Path("/etc/logrotate.d"), Path("/etc/apt/apt.conf.d")):
        try:
            root_exists = root.is_dir()
        except OSError:
            errors += 1
            continue
        if not root_exists:
            continue
        try:
            for path in root.iterdir():
                add_file(path, "system_maintenance_config", None, None)
        except OSError:
            errors += 1
    add_file(Path("/etc/logrotate.conf"), "system_maintenance_config", None, None)

    user_roots: list[tuple[Path, str | None, str | None]] = [
        (Path("/etc/systemd/user"), None, None),
        (Path("/usr/lib/systemd/user"), None, None),
        (Path("/lib/systemd/user"), None, None),
        (Path("/root/.config/systemd/user"), "/root", "root"),
    ]
    home_root = Path("/home")
    try:
        home_root_exists = home_root.is_dir()
    except OSError:
        errors += 1
        home_root_exists = False
    if home_root_exists:
        try:
            for home in home_root.iterdir():
                if home.is_dir():
                    user_roots.append((home / ".config/systemd/user", str(home), home.name))
        except OSError:
            errors += 1
    for root, home, username in user_roots:
        try:
            root_exists = root.is_dir()
        except OSError:
            errors += 1
            continue
        if not root_exists:
            continue
        try:
            wants_dirs = [p for p in root.rglob("*.wants") if p.is_dir()]
            wants_dirs.extend(p for p in root.rglob("*.requires") if p.is_dir())
            for wants in wants_dirs:
                for link in wants.iterdir():
                    if not link.is_symlink():
                        continue
                    try:
                        target = link.resolve(strict=True)
                        add_file(link, "enabled_user_systemd_unit", home, username)
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1

    runtime_refs, runtime_errors = _user_systemd_runtime_references()
    refs.extend(runtime_refs)
    errors += runtime_errors

    for path, (kind, home, username) in files.items():
        try:
            if path.stat().st_size > 1024 * 1024:
                errors += 1
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            errors += 1
            continue
        for line_number, raw in enumerate(content.splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith(("#", "//")) or "/" not in line:
                continue
            if kind == "enabled_user_systemd_unit":
                if "%h" in line:
                    if home is None:
                        errors += 1
                        continue
                    line = line.replace("%h", home)
                if "%u" in line and username:
                    line = line.replace("%u", username)
                line = line.replace("%t", "/run/user")
                if "/opt/sentinelx-cloud-core" in line or "${HOME}" in line or "~/" in line:
                    if home is None:
                        errors += 1
                        continue
                    line = line.replace("/opt/sentinelx-cloud-core", home).replace("${HOME}", home).replace("~/", home + "/")
            elif "/opt/sentinelx-cloud-core" in line or "${HOME}" in line or "~/" in line:
                errors += 1
                continue
            refs.append({"unit": str(path), "property": kind, "value": line[:2000],
                         "line": str(line_number)})
    return refs, errors


def _active_targets() -> tuple[list[str], list[str]]:
    targets: list[str] = []
    errors: list[str] = []
    for pointer in ACTIVE_POINTERS:
        try:
            if pointer.is_symlink():
                targets.append(str(pointer.resolve(strict=True)))
            else:
                errors.append(f"pointer_missing_or_not_symlink:{pointer}")
        except OSError as exc:
            errors.append(f"pointer_unresolved:{pointer}:{type(exc).__name__}")
    return targets, errors


def _matches_process(path: str, refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matches = []
    for ref in refs:
        target = ref.get("path", "")
        if target and (_under(target, path) or os.path.abspath(target) == os.path.abspath(path)):
            matches.append(ref)
    return matches[:50]


_SYSTEMD_HEX_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{2})")
_GENERIC_PATH_ROOTS = {"/", "/tmp", "/var/tmp", "/var", "/usr", "/etc", "/home", "/opt", "/run", "/root"}
_BROAD_DIRECTORY_PROPERTIES = {
    "WorkingDirectory", "ReadWritePaths", "ReadOnlyPaths", "BindPaths", "BindReadOnlyPaths",
    "InaccessiblePaths", "TemporaryFileSystem", "StateDirectory_resolved", "CacheDirectory_resolved",
    "LogsDirectory_resolved", "RuntimeDirectory_resolved", "system_maintenance_config", "cron",
}


def _declared_paths(value: str) -> list[str] | None:
    """Parse declared paths; unresolved variables without a stable prefix fail closed."""
    protected = _SYSTEMD_HEX_ESCAPE.sub(lambda match: "__HES_HEX_" + match.group(1).upper() + "__", value)
    try:
        tokens = shlex.split(protected, posix=True)
    except ValueError:
        # Cron scripts contain shell continuations and control syntax. Recover
        # absolute path tokens rather than treating every shell line as a hit.
        tokens = re.findall(r"(?<![A-Za-z0-9_])/(?:[^\s\"'`|;&<>]+)", protected)
        if not tokens:
            if re.search(r"(?:\$[A-Za-z_{]|~/|%[A-Za-z])[^\s]*[/\\]", protected):
                return None
            return []
    tokens = [re.sub(r"__HES_HEX_([0-9A-F]{2})__", lambda match: chr(int(match.group(1), 16)), token) for token in tokens]
    paths: list[str] = []
    for token in tokens:
        token = token.strip("{};, ")
        if not token or token.startswith((".*", "./", "../", "/[", "/.*")):
            continue
        if token.startswith("PATH="):
            # PATH is an executable search list, not a declaration that every
            # file below those directories is a dependency.
            continue
        if "=" in token:
            key, candidate = token.split("=", 1)
            if key in {"path", "argv[]", "WorkingDirectory", "RootDirectory", "RootImage"}:
                token = candidate
        token = token.lstrip("-+!@").strip()
        if not token or token == "/":
            continue
        if token.startswith("/"):
            if "$" in token or "%" in token:
                prefix = re.split(r"[$%]", token, maxsplit=1)[0].rstrip("/")
                if prefix in ("", "/"):
                    return None
                if prefix not in paths:
                    paths.append(prefix if token[len(prefix):].startswith("/") else prefix + "*")
            else:
                normalized = os.path.normpath(token)
                if normalized not in paths:
                    paths.append(normalized)
        elif token.startswith(("~/", "${")):
            return None
        elif "/" in token and ("$" in token or "%" in token or any(char.isspace() for char in token)):
            extracted = re.findall(r"(?<![A-Za-z0-9_])/(?:[^\s\"'`|;&<>]+)", token)
            if not extracted:
                return None
            for item in extracted:
                if item not in paths and item != "/":
                    paths.append(os.path.normpath(item))
    return paths


def _paths_related(candidate: str, declared: str, property_name: str) -> bool:
    candidate_abs = os.path.normpath(os.path.abspath(candidate))
    if "*" in declared:
        return candidate_abs.startswith(declared.split("*", 1)[0])
    declared_abs = os.path.normpath(os.path.abspath(declared))
    # A referenced file beneath a candidate directory, or an exact path, is
    # always a dependency. Parent directories are contextual only for explicit
    # directory-access properties; generic roots are never blanket matches.
    if candidate_abs == declared_abs or _under(declared_abs, candidate_abs):
        return True
    if property_name in _BROAD_DIRECTORY_PROPERTIES and declared_abs not in _GENERIC_PATH_ROOTS:
        return _under(candidate_abs, declared_abs)
    return False


def _matches_unit(path: str, refs: list[dict[str, str]]) -> list[dict[str, str]]:
    matches = []
    for ref in refs:
        value = ref.get("value", "")
        declared = _declared_paths(value)
        if declared is None:
            matches.append({**ref, "match_reason": "UNPARSED_PATH_DECLARATION_FAIL_CLOSED"})
            continue
        property_name = ref.get("property", "")
        if any(_paths_related(path, target, property_name) for target in declared):
            matches.append({**ref, "match_reason": "NORMALIZED_PATH_TOKEN_MATCH"})
    return matches[:30]


def _select_latest_full_snapshot(snapshots: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any] | None:
    """Select only a current, non-future, exact-host/tag full-scope Restic snapshot."""
    now = now or datetime.now(timezone.utc)
    valid: list[tuple[datetime, dict[str, Any]]] = []
    for snapshot in snapshots:
        paths = set(snapshot.get("paths") or [])
        if snapshot.get("hostname") != "hes-vps-recovery-v1":
            continue
        if "hes-full-recovery-v1" not in (snapshot.get("tags") or []):
            continue
        if len(paths) != 43 or "/opt/hes-trade-agent" not in paths or "/srv/hes-evidence" not in paths:
            continue
        try:
            captured = datetime.fromisoformat(str(snapshot.get("time", "")).replace("Z", "+00:00"))
            if captured.tzinfo is None:
                captured = captured.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if captured <= now + timedelta(minutes=5):
            valid.append((captured, snapshot))
    return max(valid, key=lambda item: item[0])[1] if valid else None


def _restic_backup_status() -> dict[str, Any]:
    repo = Path("/var/backups/hes-trade-agent/restic-production-v1/repo")
    key = Path("/root/.config/hes-backup/passphrase")
    remote = "hesdropbox:HES Trade Agent Backups/restic-production-v1"
    reserve_bytes = 128 * 1024 * 1024
    result: dict[str, Any] = {
        "backup_backend": "restic",
        "local_latest": None,
        "local_latest_sidecar_verified": False,
        "local_evidence_store_covered": False,
        "offsite_latest": None,
        "offsite_latest_sidecar_verified": False,
        "offsite_evidence_store_covered": False,
        "dropbox_quota": None,
        "dropbox_quota_status": "NOT_RUN",
        "dropbox_remote_latest": None,
        "remote_size_status": "NOT_RUN",
        "dropbox_quota_guard": "INCOMPLETE",
        "remote_hash_check": "NOT_RUN",
        "full_restore_status": "NOT_PROVEN",
        "latest_full_restore_matches": False,
        "replacement_host_restore_status": "NOT_PROVEN",
    }
    if not repo.is_dir() or not key.is_file() or not shutil.which("restic"):
        result["restic_status"] = "PREREQUISITE_MISSING"
        return result

    env = dict(os.environ)
    env.update({
        "RESTIC_REPOSITORY": str(repo),
        "RESTIC_PASSWORD_FILE": str(key),
        "RESTIC_CACHE_DIR": "/run/hes-restic",
    })
    try:
        snapshots_run = subprocess.run(
            ["restic", "snapshots", "--json"], capture_output=True, text=True,
            timeout=90, check=False, env=env,
        )
        snapshots = json.loads(snapshots_run.stdout) if snapshots_run.returncode == 0 else []
        full = _select_latest_full_snapshot(snapshots)
        if full:
            paths = set(full.get("paths") or [])
            result["local_latest"] = {
                "snapshot_id": full.get("id"),
                "time": full.get("time"),
                "host": full.get("hostname"),
                "tags": full.get("tags") or [],
                "roots": len(paths),
                "size_bytes": None,
            }
            result["local_evidence_store_covered"] = "/srv/hes-evidence" in paths
        else:
            result["restic_status"] = "NO_VALID_43_ROOT_FULL_SNAPSHOT"

        local_bytes = 0
        local_files = 0
        for base, dirs, files in os.walk(repo, followlinks=False):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(base, d))]
            for name in files:
                path = os.path.join(base, name)
                try:
                    st = os.stat(path, follow_symlinks=False)
                except OSError:
                    continue
                if os.path.isfile(path) and not os.path.islink(path):
                    local_bytes += st.st_size
                    local_files += 1
        if result["local_latest"] is not None:
            result["local_latest"]["size_bytes"] = local_bytes
            result["local_latest"]["file_count"] = local_files
            result["offsite_latest"] = {
                "path": remote,
                "size_bytes": local_bytes,
                "file_count": local_files,
            }
            result["offsite_evidence_store_covered"] = result["local_evidence_store_covered"]

        local_check = subprocess.run(
            ["restic", "check", "--read-data-subset=1/20"],
            capture_output=True, text=True, timeout=240, check=False, env=env,
        )
        result["local_latest_sidecar_verified"] = local_check.returncode == 0
        result["local_integrity_check"] = "PASS" if local_check.returncode == 0 else "FAIL"
        result["local_integrity_detail"] = (local_check.stdout + local_check.stderr).strip()[-500:]

        quota = subprocess.run(
            ["rclone", "about", "hesdropbox:", "--json"],
            capture_output=True, text=True, timeout=45, check=False,
        )
        if quota.returncode == 0:
            q = json.loads(quota.stdout)
            total, used, free = (int(q.get(k, 0)) for k in ("total", "used", "free"))
            result["dropbox_quota"] = {
                "total_bytes": total, "used_bytes": used, "free_bytes": free,
                "used_percent": round(100 * used / total, 2) if total else None,
            }
            result["dropbox_quota_status"] = "PASS"
        else:
            result["dropbox_quota_status"] = "FAIL"
            result["dropbox_quota_detail"] = quota.stderr.strip()[-500:]

        remote_size = subprocess.run(
            ["rclone", "size", remote, "--json"],
            capture_output=True, text=True, timeout=90, check=False,
        )
        if remote_size.returncode == 0:
            remote_data = json.loads(remote_size.stdout)
            result["remote_size_status"] = "PASS"
            remote_bytes = int(remote_data.get("bytes", 0))
            remote_files = int(remote_data.get("count", 0))
            result["dropbox_remote_latest"] = {
                "size_bytes": remote_bytes, "file_count": remote_files,
            }
            result["remote_hash_check"] = "NOT_RUN"
            if result["local_latest"] is not None:
                check = subprocess.run(
                    ["rclone", "check", str(repo), remote, "--checkers", "4"],
                    capture_output=True, text=True, timeout=300, check=False,
                )
                result["remote_hash_check"] = "PASS" if check.returncode == 0 else "FAIL"
                result["remote_hash_check_detail"] = (check.stdout + check.stderr).strip()[-500:]
                result["offsite_latest_sidecar_verified"] = check.returncode == 0
                result["offsite_latest"]["remote_file_count"] = remote_files
                result["offsite_latest"]["remote_size_bytes"] = remote_bytes
        else:
            result["remote_size_status"] = "FAIL"
            result["remote_size_detail"] = remote_size.stderr.strip()[-500:]

        quota_data = result.get("dropbox_quota") or {}
        if result.get("local_latest") and result.get("dropbox_remote_latest"):
            free = int(quota_data.get("free_bytes", -1))
            remote_bytes = int(result["dropbox_remote_latest"].get("size_bytes", -1))
            required = int(result["local_latest"].get("size_bytes", -1))
            if free >= 0 and remote_bytes >= 0 and required >= 0:
                result["dropbox_quota_guard"] = (
                    "PASS" if free + remote_bytes >= required + reserve_bytes else "BLOCKED_INSUFFICIENT_CAPACITY"
                )

        # A same-host archive restore is recorded separately from replacement-host recovery.
        restore_evidence_candidates = (
            Path("/srv/hes-evidence/operations/backup-retention/restic-latest-full-restore-20261116.json"),
            Path("/srv/hes-evidence/operations/backup-retention/restore-drill-20261116.json"),
        )
        restore_evidence = next((path for path in restore_evidence_candidates if path.is_file()), None)
        if restore_evidence is not None:
            try:
                evidence = json.loads(restore_evidence.read_text(encoding="utf-8"))
                result["full_restore_status"] = evidence.get("result", "NOT_PROVEN")
                result["restore_drill_snapshot_id"] = evidence.get("snapshot_id")
                result["latest_full_restore_matches"] = bool(
                    evidence.get("result") == "PASS"
                    and evidence.get("restic_restore_verify") == "PASS"
                    and evidence.get("temporary_target_cleanup") == "PASS"
                    and evidence.get("snapshot_id")
                    and result.get("local_latest")
                    and evidence.get("snapshot_id") == result["local_latest"].get("snapshot_id")
                )
                result["restore_evidence_path"] = str(restore_evidence)
            except (OSError, ValueError, TypeError):
                result["full_restore_status"] = "EVIDENCE_UNREADABLE"
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError):
        result["restic_status"] = "UNAVAILABLE_OR_UNPARSEABLE"
    return result



def _compact_core_backup_status() -> dict[str, Any] | None:
    """Inspect the current encrypted compact-core object without treating it as a Restic mirror.

    A present-but-unreadable compact-core object is reported as a failed compact
    backend; it must never silently fall through to the legacy Restic mirror path.
    This function is strictly read-only and never authorizes cleanup or pruning.
    """
    remote = "hesdropbox:HES Trade Agent Backups/hes-recovery-core-latest.tar.zst.gpg"
    expected_name = "hes-recovery-core-latest.tar.zst.gpg"
    reserve_bytes = 500_000_000
    result: dict[str, Any] = {
        "backup_backend": "compact_core_gpg_zstd",
        "backup_backend_status": "NOT_VERIFIED",
        "local_latest": None,
        "local_latest_sidecar_verified": False,
        "local_evidence_store_covered": False,
        "offsite_latest": None,
        "offsite_latest_sidecar_verified": False,
        "offsite_evidence_store_covered": False,
        "dropbox_quota": None,
        "dropbox_quota_status": "NOT_RUN",
        "dropbox_remote_latest": None,
        "remote_size_status": "NOT_RUN",
        "dropbox_quota_guard": "INCOMPLETE",
        "remote_hash_check": "NOT_RUN",
        "full_restore_status": "NOT_PROVEN",
        "latest_full_restore_matches": False,
        "replacement_host_restore_status": "NOT_PROVEN",
        "compact_core_restore_status": "NOT_PROVEN",
        "cleanup_authorized": False,
        "prune_authorized": False,
    }

    def run(command: list[str], *, timeout: int = 45) -> subprocess.CompletedProcess[str]:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)

    try:
        listed = run(["rclone", "lsjson", remote], timeout=45)
    except (OSError, subprocess.TimeoutExpired) as exc:
        result["backup_backend_status"] = "REMOTE_INVENTORY_UNAVAILABLE"
        result["remote_inventory_detail"] = type(exc).__name__
        return result
    if listed.returncode != 0:
        result["backup_backend_status"] = "REMOTE_INVENTORY_FAILED"
        result["remote_inventory_detail"] = listed.stderr.strip()[-300:]
        return result
    try:
        entries = json.loads(listed.stdout)
    except (TypeError, ValueError):
        result["backup_backend_status"] = "REMOTE_INVENTORY_UNPARSEABLE"
        return result
    if not isinstance(entries, list):
        result["backup_backend_status"] = "REMOTE_INVENTORY_INVALID"
        return result
    if not entries:
        return None
    if len(entries) != 1 or not isinstance(entries[0], dict):
        result["backup_backend_status"] = "REMOTE_OBJECT_AMBIGUOUS"
        return result
    entry = entries[0]
    name = entry.get("Name") or entry.get("Path")
    try:
        remote_size = int(entry.get("Size", -1))
    except (TypeError, ValueError):
        remote_size = -1
    if name != expected_name or entry.get("IsDir") is True or remote_size <= 0:
        result["backup_backend_status"] = "REMOTE_OBJECT_METADATA_INVALID"
        return result

    result["offsite_latest"] = {"path": remote, "size_bytes": remote_size, "file_count": 1}
    result["dropbox_remote_latest"] = {"size_bytes": remote_size, "file_count": 1}
    result["remote_size_status"] = "PASS"

    try:
        sidecar = run(["rclone", "cat", remote + ".sha256"], timeout=30)
        manifest = run(["rclone", "cat", remote + ".manifest.txt"], timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        result["backup_backend_status"] = "SIDECAR_OR_MANIFEST_UNAVAILABLE"
        result["metadata_detail"] = type(exc).__name__
        return result
    if sidecar.returncode != 0:
        result["backup_backend_status"] = "SIDECAR_UNAVAILABLE"
        result["metadata_detail"] = sidecar.stderr.strip()[-300:]
        return result
    sidecar_parts = sidecar.stdout.strip().split()
    if len(sidecar_parts) != 2 or sidecar_parts[1] != expected_name:
        result["backup_backend_status"] = "SIDECAR_FORMAT_INVALID"
        return result
    expected_hash = sidecar_parts[0].lower()
    if len(expected_hash) != 64 or any(ch not in "0123456789abcdef" for ch in expected_hash):
        result["backup_backend_status"] = "SIDECAR_HASH_INVALID"
        return result
    if manifest.returncode != 0 or len(manifest.stdout.encode("utf-8")) > 128 * 1024:
        result["backup_backend_status"] = "MANIFEST_UNAVAILABLE_OR_OVERSIZED"
        return result

    result["compact_core_manifest"] = {
        "status": "READ_ONLY_METADATA_PARSED",
        "created_utc": None,
        "active_release": None,
        "rollback_release": None,
        "evidence_regular_file_bytes_archived": None,
        "claims_evidence_store_coverage": "Required evidence store: /srv/hes-evidence" in manifest.stdout,
        "manifest_sha256_sidecar": expected_hash,
    }
    for line in manifest.stdout.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if key == "Created UTC":
            result["compact_core_manifest"]["created_utc"] = value
        elif key == "Active release":
            result["compact_core_manifest"]["active_release"] = value
        elif key == "Rollback release":
            result["compact_core_manifest"]["rollback_release"] = value
        elif key == "Evidence regular-file bytes archived":
            try:
                result["compact_core_manifest"]["evidence_regular_file_bytes_archived"] = int(value)
            except ValueError:
                result["compact_core_manifest"]["evidence_regular_file_bytes_archived"] = None

    # Stream the encrypted archive to SHA-256; never buffer a 300+ MiB object in RAM.
    process: subprocess.Popen[bytes] | None = None
    digest = __import__("hashlib").sha256()
    streamed_bytes = 0
    try:
        process = subprocess.Popen(
            ["rclone", "cat", remote],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        if process.stdout is None:
            raise OSError("rclone stdout pipe unavailable")
        while True:
            block = process.stdout.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
            streamed_bytes += len(block)
        process.stdout.close()
        return_code = process.wait(timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if process is not None:
            process.kill()
            process.wait()
        result["backup_backend_status"] = "REMOTE_ARCHIVE_STREAM_FAILED"
        result["remote_hash_detail"] = type(exc).__name__
        return result

    actual_hash = digest.hexdigest()
    result["offsite_latest"].update({
        "streamed_size_bytes": streamed_bytes,
        "sha256": actual_hash,
        "manifest_created_utc": result["compact_core_manifest"]["created_utc"],
    })
    hash_matches = return_code == 0 and streamed_bytes == remote_size and actual_hash == expected_hash
    result["remote_hash_check"] = "PASS" if hash_matches else "FAIL"
    result["offsite_latest_sidecar_verified"] = hash_matches
    result["backup_backend_status"] = "REMOTE_ARCHIVE_HASH_VERIFIED" if hash_matches else "REMOTE_ARCHIVE_HASH_MISMATCH"
    result["remote_hash_detail"] = {
        "expected_sha256": expected_hash,
        "actual_sha256": actual_hash,
        "expected_bytes": remote_size,
        "streamed_bytes": streamed_bytes,
        "rclone_returncode": return_code,
    }

    try:
        quota = run(["rclone", "about", "hesdropbox:", "--json"], timeout=45)
        if quota.returncode == 0:
            q = json.loads(quota.stdout)
            total, used, free = (int(q.get(k, 0)) for k in ("total", "used", "free"))
            result["dropbox_quota"] = {
                "total_bytes": total,
                "used_bytes": used,
                "free_bytes": free,
                "used_percent": round(100 * used / total, 2) if total else None,
            }
            result["dropbox_quota_status"] = "PASS"
            result["dropbox_quota_guard"] = (
                "PASS" if free >= reserve_bytes else "BLOCKED_BELOW_RESERVE"
            )
        else:
            result["dropbox_quota_status"] = "FAIL"
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        result["dropbox_quota_status"] = "UNAVAILABLE_OR_UNPARSEABLE"

    # Manifest claims are descriptive only. Exact-archive restore, current evidence
    # coverage and replacement-host recovery must be independently re-proven.
    result["offsite_evidence_store_covered"] = False
    result["full_restore_status"] = "NOT_PROVEN"
    result["compact_core_restore_status"] = "NOT_PROVEN"
    result["replacement_host_restore_status"] = "NOT_PROVEN"
    result["cleanup_authorized"] = False
    result["prune_authorized"] = False
    return result

def _backup_status() -> dict[str, Any]:
    """Prefer the current compact-core remote; never mislabel it as a Restic mirror."""
    compact_core = _compact_core_backup_status()
    if compact_core is not None:
        return compact_core
    if Path("/var/backups/hes-trade-agent/restic-production-v1/repo").is_dir():
        return _restic_backup_status()

    local_dir = Path("/var/backups/hes-trade-agent/encrypted-local")
    offsite_dir = Path("/var/backups/hes-trade-agent/offsite-staging")
    result: dict[str, Any] = {
        "backup_backend": "legacy_gpg_archive",
        "local_latest": None, "local_latest_sidecar_verified": False,
        "local_evidence_store_covered": False, "offsite_latest": None,
        "offsite_latest_sidecar_verified": False, "offsite_evidence_store_covered": False,
        "dropbox_quota": None, "dropbox_remote_latest": None,
        "remote_hash_check": "NOT_RUN", "dropbox_quota_guard": "INCOMPLETE",
        "full_restore_status": "NOT_PROVEN", "latest_full_restore_matches": False,
        "replacement_host_restore_status": "NOT_PROVEN",
    }
    local = sorted(local_dir.glob("hes-full-*.tar.gz.gpg"), key=lambda p: p.name, reverse=True)
    if local:
        archive = local[0]
        sidecar = Path(str(archive) + ".sha256")
        result["local_latest"] = {"path": str(archive), "size_bytes": archive.stat().st_size, "sidecar_present": sidecar.is_file()}
        if sidecar.is_file():
            check = subprocess.run(["sha256sum", "-c", str(sidecar)], cwd=archive.parent, capture_output=True, text=True, timeout=180, check=False)
            result["local_latest_sidecar_verified"] = check.returncode == 0
    offsite = sorted(offsite_dir.glob("hes-offsite-core-*.tar.gz.gpg"), key=lambda p: p.name, reverse=True)
    if offsite:
        archive = offsite[0]
        sidecar = Path(str(archive) + ".sha256")
        result["offsite_latest"] = {"path": str(archive), "size_bytes": archive.stat().st_size, "sidecar_present": sidecar.is_file()}
        if sidecar.is_file():
            check = subprocess.run(["sha256sum", "-c", str(sidecar)], cwd=archive.parent, capture_output=True, text=True, timeout=60, check=False)
            result["offsite_latest_sidecar_verified"] = check.returncode == 0
    try:
        quota = subprocess.run(["rclone", "about", "hesdropbox:", "--json"], capture_output=True, text=True, timeout=45, check=False)
        if quota.returncode == 0:
            q = json.loads(quota.stdout)
            total, used, free = (int(q.get(k, 0)) for k in ("total", "used", "free"))
            result["dropbox_quota"] = {"total_bytes": total, "used_bytes": used, "free_bytes": free,
                                        "used_percent": round(100 * used / total, 2) if total else None}
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        result["dropbox_status"] = "UNAVAILABLE_OR_UNPARSEABLE"
    return result


def _source_audit_gate(audit: dict[str, Any], now: datetime) -> tuple[list[str], float | None]:
    errors: list[str] = []
    if audit.get("schema") != "hes_data_lifecycle_audit_v1":
        errors.append("unexpected_source_audit_schema")
    if audit.get("mode") != "READ_ONLY_DRY_RUN":
        errors.append("source_audit_mode_not_read_only")
    registry = audit.get("worktree_registry")
    if not isinstance(registry, dict):
        errors.append("worktree_registry_missing")
    else:
        if registry.get("error"):
            errors.append("worktree_registry_unverified")
        repo_root = registry.get("repo_root")
        if not isinstance(repo_root, str) or not Path(repo_root).is_absolute():
            errors.append("worktree_registry_repo_root_invalid")
        paths = registry.get("paths")
        if not isinstance(paths, list) or not all(isinstance(path, str) and Path(path).is_absolute() for path in paths):
            errors.append("worktree_registry_paths_invalid")

    scan = audit.get("scan_summary")
    if not isinstance(scan, dict):
        errors.append("source_scan_summary_missing")
    else:
        required_summary = (
            "item_count", "scan_errors", "logical_allocated_bytes",
            "unique_allocated_bytes", "shared_inode_path_bytes",
            "unclassified_temp_items", "unclassified_temp_bytes", "missing_roots",
            "global_inode_dedup",
        )
        for field in required_summary:
            if field not in scan:
                errors.append("source_scan_summary_field_missing:" + field)
        try:
            if int(scan.get("scan_errors", -1)) != 0:
                errors.append("source_scan_errors")
            if int(scan.get("unclassified_temp_items", -1)) < 0 or int(scan.get("unclassified_temp_bytes", -1)) < 0:
                errors.append("source_scan_unclassified_temp_invalid")
            if scan.get("missing_roots") != []:
                errors.append("source_scan_roots_incomplete")
            if scan.get("global_inode_dedup") is not True:
                errors.append("source_global_inode_accounting_missing")
        except (TypeError, ValueError):
            errors.append("source_scan_summary_invalid")

    source_items = audit.get("items")
    if not isinstance(source_items, list):
        errors.append("source_inventory_missing")
    else:
        for row in source_items:
            if not isinstance(row, dict):
                errors.append("source_inventory_row_invalid")
                continue
            required = (
                "path", "allocated_bytes", "logical_allocated_bytes",
                "unique_allocated_bytes", "shared_inode_path_bytes",
                "ownership_scope", "scan_errors",
            )
            if any(field not in row for field in required):
                errors.append("source_inventory_physical_fields_missing")
                continue
            try:
                logical = int(row["logical_allocated_bytes"])
                unique = int(row["unique_allocated_bytes"])
                shared = int(row["shared_inode_path_bytes"])
                row_errors = int(row["scan_errors"])
                if logical < 0 or unique < 0 or unique > logical or shared != logical - unique:
                    errors.append("source_inventory_physical_accounting_invalid")
                if row_errors != 0:
                    errors.append("source_inventory_scan_errors")
            except (TypeError, ValueError):
                errors.append("source_inventory_physical_accounting_invalid")

    age_seconds: float | None = None
    try:
        generated = datetime.fromisoformat(str(audit.get("generated_at", "")).replace("Z", "+00:00"))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        age_seconds = (now - generated).total_seconds()
        if age_seconds < -60 or age_seconds > 900:
            errors.append("source_audit_stale_or_future_dated")
    except (TypeError, ValueError):
        errors.append("source_audit_timestamp_invalid")
    return errors, age_seconds

def build_manager_report(audit: dict[str, Any], *, now: datetime | None = None,
                         proc_refs: list[dict[str, Any]] | None = None,
                         proc_errors: int | None = None,
                         unit_refs: list[dict[str, str]] | None = None,
                         unit_errors: int | None = None,
                         backup_status: dict[str, Any] | None = None,
                         active_targets: list[str] | None = None,
                         pointer_errors: list[str] | None = None,
                         scheduled_refs: list[dict[str, str]] | None = None,
                         scheduled_errors: int | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if proc_refs is None or proc_errors is None:
        proc_refs, proc_errors = _proc_references()
    if unit_refs is None or unit_errors is None:
        unit_refs, unit_errors = _systemd_references()
    source_audit_errors, source_audit_age = _source_audit_gate(audit, now)
    if scheduled_refs is None or scheduled_errors is None:
        discovered_scheduled_refs, discovered_scheduled_errors = _scheduled_job_references()
        if scheduled_refs is None:
            scheduled_refs = discovered_scheduled_refs
        if scheduled_errors is None:
            scheduled_errors = discovered_scheduled_errors
    if active_targets is None or pointer_errors is None:
        discovered_targets, discovered_errors = _active_targets()
        if active_targets is None:
            active_targets = discovered_targets
        if pointer_errors is None:
            pointer_errors = discovered_errors
    items = []
    for row in audit.get("items", []):
        path = str(row.get("path", ""))
        classification = str(row.get("classification", "KEEP_UNKNOWN"))
        process_matches = _matches_process(path, proc_refs)
        unit_matches = _matches_unit(path, unit_refs)
        scheduled_matches = _matches_unit(path, scheduled_refs)
        active_match = any(_under(target, path) or _under(path, target) for target in active_targets)
        registry = audit.get("worktree_registry", {})
        worktrees = registry.get("paths", []) if isinstance(registry, dict) else []
        primary_repo_root = str(Path(registry.get("repo_root", PROJECT_ROOT)).resolve())
        # The primary checkout is not a child worktree. Treating it as one
        # incorrectly marks every project directory as referenced.
        child_worktrees = [
            str(Path(root).resolve()) for root in worktrees
            if str(Path(root).resolve()) != primary_repo_root
        ]
        worktree_match = any(
            _under(path, root) or _under(root, path) for root in child_worktrees
        )
        dependency_errors = int(proc_errors or 0) + int(unit_errors or 0) + int(scheduled_errors or 0) + len(pointer_errors) + len(source_audit_errors)
        if process_matches or unit_matches or scheduled_matches or active_match or worktree_match:
            dependency_status = "BLOCKED_REFERENCED"
        elif dependency_errors:
            dependency_status = "UNKNOWN_FAIL_CLOSED"
        else:
            dependency_status = "NO_LIVE_REFERENCE_OBSERVED"
        protected = classification.startswith(PROTECTED_PREFIXES) or classification not in REVIEWABLE_CLASSES
        if protected or dependency_status != "NO_LIVE_REFERENCE_OBSERVED":
            decision = "KEEP"
        else:
            decision = "REVIEW_ONLY"
        items.append({
            "path": path,
            "classification": classification,
            "allocated_bytes": int(row.get("allocated_bytes", 0)),
            "logical_allocated_bytes": int(row.get("logical_allocated_bytes", row.get("allocated_bytes", 0))),
            "unique_allocated_bytes": int(row.get("unique_allocated_bytes", row.get("allocated_bytes", 0))),
            "shared_inode_path_bytes": int(row.get("shared_inode_path_bytes", 0)),
            "ownership_scope": str(row.get("ownership_scope", "UNKNOWN")),
            "scan_errors": int(row.get("scan_errors", 0)),
            "file_count": int(row.get("file_count", 0)),
            "directory_count": int(row.get("directory_count", 0)),
            "age_days": row.get("age_days"),
            "dependency_status": dependency_status,
            "process_references": process_matches,
            "systemd_references": unit_matches,
            "scheduled_job_references": scheduled_matches,
            "active_or_rollback_release_related": active_match,
            "registered_worktree_related": worktree_match,
            "decision": decision,
            "automatic_action": "NONE",
            "reason": "No destructive action exists in this manager; a clean dependency scan is not deletion authorization.",
        })
    disk = audit.get("disk", {})
    free_pct = disk.get("free_percent")
    if free_pct is None:
        pressure = "UNKNOWN"
    elif free_pct < 10:
        pressure = "CRITICAL"
    elif free_pct < 15:
        pressure = "WARN"
    else:
        pressure = "OK"
    backups = backup_status if backup_status is not None else _backup_status()
    remote_size_matches = bool(backups.get("offsite_latest") and backups.get("dropbox_remote_latest")
                               and int(backups["offsite_latest"].get("size_bytes", -1)) == int(backups["dropbox_remote_latest"].get("size_bytes", -2)))
    backup_gate = bool(
        backups.get("local_latest_sidecar_verified")
        and backups.get("local_evidence_store_covered")
        and backups.get("offsite_latest_sidecar_verified")
        and backups.get("offsite_evidence_store_covered")
        and backups.get("remote_hash_check") == "PASS"
        and remote_size_matches
        and backups.get("dropbox_quota")
        and backups.get("dropbox_quota_guard") == "PASS"
    )
    return {
        "schema": "hes_smart_cleanup_manager_v1",
        "generated_at": now.isoformat(),
        "mode": "READ_ONLY_DEPENDENCY_AWARE_DRY_RUN",
        "source_audit_schema": audit.get("schema"),
        "source_audit_generated_at": audit.get("generated_at"),
        "inventory_items": len(items),
        "source_audit_gate": {
            "status": "PASS" if not source_audit_errors else "FAIL_CLOSED",
            "age_seconds": round(source_audit_age, 2) if source_audit_age is not None else None,
            "errors": source_audit_errors,
            "maximum_age_seconds": 900,
        },
        "dependency_scan": {
            "process_reference_count": len(proc_refs), "process_scan_errors": proc_errors,
            "running_unit_reference_count": len(unit_refs), "unit_scan_errors": unit_errors,
            "scheduled_job_reference_count": len(scheduled_refs), "scheduled_job_scan_errors": scheduled_errors,
            "active_release_targets": active_targets, "active_pointer_errors": pointer_errors,
        },
        "disk_capacity": {**disk, "pressure": pressure},
        "backup_manager": backups,
        "recovery_gate": {
            "backup_integrity_gate": "PASS" if backup_gate else "INCOMPLETE",
            "archive_restore_gate": "PASS" if backups.get("latest_full_restore_matches") else "STALE_OR_NOT_PROVEN",
            "replacement_host_restore_gate": "NOT_PROVEN",
            "full_restore_gate": "BLOCKED_NOT_PROVEN",
            "cleanup_authorization": False,
            "reason": "Same-host archive restore and replacement-host recovery are separate gates; no deletion is authorized.",
        },
        "summary": {
            "keep": sum(x["decision"] == "KEEP" for x in items),
            "review_only": sum(x["decision"] == "REVIEW_ONLY" for x in items),
            "live_referenced": sum(x["dependency_status"] == "BLOCKED_REFERENCED" for x in items),
            "dependency_unknown": sum(x["dependency_status"] == "UNKNOWN_FAIL_CLOSED" for x in items),
            "delete_authorized": 0,
        },
        "items": items,
        "invariants": [
            "No delete, move, truncate, compress, rotate, prune, or service mutation is implemented.",
            "Unknown ownership/dependency/recovery state means KEEP.",
            "Preserve IDLM logical bytes, globally unique physical inode bytes, shared-inode path bytes, and ownership scope without mutation.",
            "Active and rollback release trees, registered worktrees, canonical market data, journals, evidence, backups, and unknown files remain protected.",
            "Gate.io remains the sole canonical market-data/chart/candle/indicator source; cleanup has no market-data or execution authority.",
            "Dropbox quota is monitored through the existing hesdropbox rclone remote; no credentials or passphrase are read into the report.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    audit = json.loads(args.audit_manifest.read_text(encoding="utf-8"))
    report = build_manager_report(audit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("SMART_CLEANUP_AUDIT_OK items={} keep={} review={} delete_authorized=0".format(report["inventory_items"], report["summary"]["keep"], report["summary"]["review_only"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())