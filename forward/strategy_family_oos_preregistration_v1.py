"""Immutable prospective per-family TRAIN/OOS preregistration and assignment verifier.

This module never labels historical outcomes after the fact. A protocol is frozen
before TRAIN begins; each outcome is assigned from its candidate timestamp, not
from caller-supplied role flags.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "hes_strategy_family_oos_preregistration_v1"
LEDGER_NAME = "strategy_family_oos_preregistrations_v1.jsonl"
BASELINE_LEDGER_NAME = "strategy_family_matched_baseline_v1.jsonl"
BASELINE_SCHEMA = "hes_strategy_family_matched_baseline_v1"
INDICATOR_STRATEGY_VARIANTS = frozenset({
    "trend_confirmation", "momentum_breakout", "range_mean_reversion",
})
TREND_BREAKOUT_VARIANTS = frozenset({"strategy_v2_core", "strategy_v2_cost_adjusted", "trend_confirmation", "momentum_breakout"})
NO_TRADE_BASELINE_POLICY_ID = "HES_NO_TRADE_ZERO_R_V1"
# Release-pinned SHA-256 of forward/baselines/no_trade_zero_r_v1.json (exact 199 bytes).
NO_TRADE_BASELINE_SOURCE_EXPECTED_SHA256 = "3ee9f02ba6c8eb4755e03f4a2397e3821c9c063d44ce08ead229e65a59b7708b"


def _assert_no_symlink_components(path: Path) -> None:
    """Fail closed if any component of a trusted source path is a symlink."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    current = Path(absolute.anchor)
    for component in absolute.parts[1:]:
        current = current / component
        try:
            if current.is_symlink():
                raise ValueError("OOS_BASELINE_SOURCE_SYMLINK_FORBIDDEN")
        except OSError as exc:
            raise ValueError("OOS_BASELINE_SOURCE_PATH_INVALID") from exc


def _resolve_no_trade_baseline_source() -> dict[str, Any]:
    """Resolve and hash the exact immutable zero-R policy artifact shipped with this release."""
    module_file = Path(os.path.abspath(__file__))
    _assert_no_symlink_components(module_file)
    if not module_file.is_file():
        raise ValueError("OOS_BASELINE_SOURCE_MODULE_MISSING")
    module_dir = module_file.parent
    source_path = module_dir / "baselines" / "no_trade_zero_r_v1.json"
    _assert_no_symlink_components(source_path)
    try:
        resolved_root = module_dir.resolve(strict=True)
        resolved_source = source_path.resolve(strict=True)
        expected_source = resolved_root / "baselines" / "no_trade_zero_r_v1.json"
        if resolved_source != expected_source or not resolved_source.is_file():
            raise ValueError("OOS_BASELINE_SOURCE_PATH_INVALID")
        raw = resolved_source.read_bytes()
    except OSError as exc:
        raise ValueError("OOS_BASELINE_SOURCE_MISSING_OR_UNREADABLE") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("OOS_BASELINE_SOURCE_CONTENT_INVALID") from exc
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if actual_sha256 != NO_TRADE_BASELINE_SOURCE_EXPECTED_SHA256:
        raise ValueError("OOS_BASELINE_SOURCE_HASH_MISMATCH")
    expected = {
        "schema": "hes_no_trade_baseline_source_v1",
        "policy_id": NO_TRADE_BASELINE_POLICY_ID,
        "benchmark": "NO_TRADE",
        "baseline_net_R": 0.0,
        "execution_enabled": False,
        "orders_placed": False,
    }
    if (
        not isinstance(payload, dict)
        or set(payload) != set(expected)
        or payload.get("schema") != expected["schema"]
        or payload.get("policy_id") != expected["policy_id"]
        or payload.get("benchmark") != expected["benchmark"]
        or type(payload.get("baseline_net_R")) is not float
        or payload.get("baseline_net_R") != 0.0
        or payload.get("execution_enabled") is not False
        or payload.get("orders_placed") is not False
    ):
        raise ValueError("OOS_BASELINE_SOURCE_CONTENT_INVALID")
    return {
        "path": str(resolved_source),
        "sha256": actual_sha256,
        "payload": payload,
    }


def _no_trade_baseline_source_sha256() -> str:
    return str(_resolve_no_trade_baseline_source()["sha256"])


# Compatibility export; validators re-resolve the artifact instead of trusting this cached value.
NO_TRADE_BASELINE_SOURCE_SHA256 = _no_trade_baseline_source_sha256()


def _validate_family_variant(family_id: Any, strategy_variant_id: Any) -> str | None:
    if family_id == "trend_breakout":
        if strategy_variant_id in (None, ""):
            return None  # legacy family-level preregistration; new variant runs must name their variant
        if strategy_variant_id not in TREND_BREAKOUT_VARIANTS:
            raise ValueError("OOS_TREND_BREAKOUT_VARIANT_INVALID")
        return str(strategy_variant_id)
    if family_id == "range_mean_reversion":
        if strategy_variant_id not in (None, ""):
            raise ValueError("OOS_STRATEGY_VARIANT_NOT_ALLOWED")
        return None
    if family_id == "indicator_strategy":
        if strategy_variant_id not in INDICATOR_STRATEGY_VARIANTS:
            raise ValueError("OOS_INDICATOR_VARIANT_REQUIRED_OR_INVALID")
        return str(strategy_variant_id)
    raise ValueError("OOS_FAMILY_NOT_SUPPORTED")


def _utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("OOS_TIMESTAMP_REQUIRED")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("OOS_TIMESTAMP_MUST_BE_TIMEZONE_AWARE")
    return parsed.astimezone(timezone.utc)


def _sha(value: Any) -> bool:
    return (
        isinstance(value, str) and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def canonical_sha256(value: Mapping[str, Any]) -> str:
    payload = {key: item for key, item in dict(value).items()
               if key != "preregistration_sha256"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_family_oos_preregistration(
    *,
    preregistration_id: str,
    family_id: str,
    family_version: str,
    train_start_at: str,
    train_end_at: str,
    oos_start_at: str,
    oos_end_at: str,
    purge_seconds: int,
    source_manifest_sha256: str,
    baseline_source_sha256: str,
    hypothesis_id: str,
    multiple_testing_family: str,
    strategy_variant_id: str | None = None,
    primary_metric: str = "paired_oos_net_R_minus_baseline",
) -> dict[str, Any]:
    """Freeze a protocol before TRAIN begins and the prospective OOS window."""
    if not isinstance(preregistration_id, str) or not preregistration_id.strip():
        raise ValueError("OOS_PREREGISTRATION_ID_REQUIRED")
    strategy_variant_id = _validate_family_variant(family_id, strategy_variant_id)
    no_trade_baseline = baseline_source_sha256 == _no_trade_baseline_source_sha256()
    if family_id == "indicator_strategy" and not no_trade_baseline:
        raise ValueError("OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R")
    if not isinstance(family_version, str) or not family_version.strip():
        raise ValueError("OOS_FAMILY_VERSION_REQUIRED")
    if type(purge_seconds) is not int or purge_seconds < 0:
        raise ValueError("OOS_PURGE_SECONDS_INVALID")
    if not all(_sha(x) for x in (source_manifest_sha256, baseline_source_sha256)):
        raise ValueError("OOS_SOURCE_HASH_INVALID")
    if not all(isinstance(x, str) and x.strip() for x in
               (hypothesis_id, multiple_testing_family, primary_metric)):
        raise ValueError("OOS_HYPOTHESIS_IDENTITY_REQUIRED")
    prereg = datetime.now(timezone.utc)
    train_start, train_end = _utc(train_start_at), _utc(train_end_at)
    oos_start, oos_end = _utc(oos_start_at), _utc(oos_end_at)
    if not prereg < train_start < train_end < oos_start < oos_end:
        raise ValueError("OOS_PREREGISTRATION_MUST_PRECEDE_TRAIN_AND_OOS")
    actual_gap = (oos_start - train_end).total_seconds()
    if actual_gap < purge_seconds:
        raise ValueError("OOS_PURGE_GAP_TOO_SHORT")
    event = {
        "schema": SCHEMA,
        "event_type": "FAMILY_OOS_PREREGISTRATION",
        "preregistration_id": preregistration_id,
        "family_id": family_id,
        "family_version": family_version,
        "preregistered_at": prereg.isoformat(),
        "train_start_at": train_start.isoformat(),
        "train_end_at": train_end.isoformat(),
        "oos_start_at": oos_start.isoformat(),
        "oos_end_at": oos_end.isoformat(),
        "purge_seconds": purge_seconds,
        "actual_purge_seconds": int(actual_gap),
        "source_manifest_sha256": source_manifest_sha256,
        "baseline_source_sha256": baseline_source_sha256,
        "hypothesis_id": hypothesis_id,
        "multiple_testing_family": multiple_testing_family,
        "primary_metric": primary_metric,
        "execution_enabled": False,
        "orders_placed": False,
    }
    if strategy_variant_id is not None:
        event["strategy_variant_id"] = strategy_variant_id
    if no_trade_baseline:
        event["baseline_policy_id"] = NO_TRADE_BASELINE_POLICY_ID
    event["preregistration_sha256"] = canonical_sha256(event)
    return event


def validate_family_oos_preregistration(event: Mapping[str, Any]) -> bool:
    try:
        if not isinstance(event, Mapping) or event.get("schema") != SCHEMA:
            return False
        if event.get("event_type") != "FAMILY_OOS_PREREGISTRATION":
            return False
        if event.get("execution_enabled") is not False or event.get("orders_placed") is not False:
            return False
        _validate_family_variant(event.get("family_id"), event.get("strategy_variant_id"))
        no_trade_source_sha256 = _no_trade_baseline_source_sha256()
        if event.get("family_id") == "indicator_strategy" and (
            event.get("baseline_policy_id") != NO_TRADE_BASELINE_POLICY_ID
            or event.get("baseline_source_sha256") != no_trade_source_sha256
        ):
            return False
        if event.get("baseline_policy_id") is not None and (
            event.get("baseline_policy_id") != NO_TRADE_BASELINE_POLICY_ID
            or event.get("baseline_source_sha256") != no_trade_source_sha256
        ):
            return False
        if not _sha(event.get("source_manifest_sha256")) or not _sha(event.get("baseline_source_sha256")):
            return False
        if not _sha(event.get("preregistration_sha256")):
            return False
        prereg = _utc(event["preregistered_at"])
        train_start, train_end = _utc(event["train_start_at"]), _utc(event["train_end_at"])
        oos_start, oos_end = _utc(event["oos_start_at"]), _utc(event["oos_end_at"])
        purge = event["purge_seconds"]
        if type(purge) is not int or purge < 0:
            return False
        gap = (oos_start - train_end).total_seconds()
        if not (prereg < train_start < train_end < oos_start < oos_end):
            return False
        if gap < purge or event.get("actual_purge_seconds") != int(gap):
            return False
        if not all(isinstance(event.get(key), str) and event[key].strip() for key in
                   ("preregistration_id", "family_version", "hypothesis_id",
                    "multiple_testing_family", "primary_metric")):
            return False
        return canonical_sha256(event) == event.get("preregistration_sha256")
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def append_family_oos_preregistration(path: str | Path, event: Mapping[str, Any]) -> None:
    """Append once; conflicting reuse of a preregistration ID fails closed."""
    if not validate_family_oos_preregistration(event):
        raise ValueError("OOS_PREREGISTRATION_INVALID")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.seek(0)
        existing: dict[str, str] = {}
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not validate_family_oos_preregistration(row):
                raise ValueError(f"OOS_PREREGISTRATION_LEDGER_CORRUPT:{line_no}")
            key = row["preregistration_id"]
            digest = row["preregistration_sha256"]
            if key in existing and existing[key] != digest:
                raise ValueError("OOS_PREREGISTRATION_ID_COLLISION")
            existing[key] = digest
        key = event["preregistration_id"]
        digest = event["preregistration_sha256"]
        if key in existing:
            if existing[key] != digest:
                raise ValueError("OOS_PREREGISTRATION_ID_CONTENT_CONFLICT")
            return
        stream.seek(0, os.SEEK_END)
        stream.write(json.dumps(dict(event), sort_keys=True, ensure_ascii=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def load_family_oos_preregistrations(path: str | Path) -> dict[str, dict[str, Any]]:
    target = Path(path)
    if not target.exists():
        return {}
    result: dict[str, dict[str, Any]] = {}
    for line_no, line in enumerate(target.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        event = json.loads(line)
        if not validate_family_oos_preregistration(event):
            raise ValueError(f"OOS_PREREGISTRATION_LEDGER_INVALID:{line_no}")
        key = event["preregistration_id"]
        prior = result.get(key)
        if prior is not None and prior.get("preregistration_sha256") != event.get("preregistration_sha256"):
            raise ValueError("OOS_PREREGISTRATION_ID_COLLISION")
        result[key] = event
    return result


def _candidate_timestamp(candidate: Mapping[str, Any]) -> datetime:
    value = candidate.get("candidate_time")
    if isinstance(value, bool):
        raise ValueError("OOS_CANDIDATE_TIME_INVALID")
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str):
        return _utc(value)
    raise ValueError("OOS_CANDIDATE_TIME_INVALID")




def build_matched_baseline_event(
    *,
    candidate_event_id: str,
    family_id: str,
    family_version: str,
    candidate_time: int | float,
    baseline_net_R: int | float,
    baseline_source_sha256: str,
    baseline_observed_at: str,
    strategy_variant_id: str | None = None,
) -> dict[str, Any]:
    """Record a matched baseline only with an explicit matured-outcome timestamp."""
    if not isinstance(candidate_event_id, str) or not candidate_event_id.strip():
        raise ValueError("OOS_BASELINE_CANDIDATE_ID_REQUIRED")
    strategy_variant_id = _validate_family_variant(family_id, strategy_variant_id)
    no_trade_baseline = baseline_source_sha256 == _no_trade_baseline_source_sha256()
    if family_id == "indicator_strategy" and not no_trade_baseline:
        raise ValueError("OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R")
    if not isinstance(family_version, str) or not family_version.strip():
        raise ValueError("OOS_BASELINE_FAMILY_VERSION_REQUIRED")
    if isinstance(candidate_time, bool) or not isinstance(candidate_time, (int, float)) or not math.isfinite(float(candidate_time)):
        raise ValueError("OOS_BASELINE_CANDIDATE_TIME_INVALID")
    if isinstance(baseline_net_R, bool) or not isinstance(baseline_net_R, (int, float)) or not math.isfinite(float(baseline_net_R)):
        raise ValueError("OOS_BASELINE_NET_R_INVALID")
    if (family_id == "indicator_strategy" or no_trade_baseline) and float(baseline_net_R) != 0.0:
        raise ValueError(
            "OOS_INDICATOR_BASELINE_MUST_BE_NO_TRADE_ZERO_R"
            if family_id == "indicator_strategy"
            else "OOS_NO_TRADE_BASELINE_MUST_BE_ZERO_R"
        )
    if not _sha(baseline_source_sha256):
        raise ValueError("OOS_BASELINE_SOURCE_HASH_INVALID")
    candidate_dt = datetime.fromtimestamp(float(candidate_time), tz=timezone.utc)
    observed_dt = _utc(baseline_observed_at)
    created_dt = datetime.now(timezone.utc)
    if observed_dt < candidate_dt or observed_dt > created_dt:
        raise ValueError("OOS_BASELINE_OUTCOME_NOT_MATURED")
    payload = {
        "schema": BASELINE_SCHEMA,
        "event_type": "MATCHED_BASELINE_OUTCOME",
        "event_id": "HES-BASELINE-" + hashlib.sha256(candidate_event_id.encode("utf-8")).hexdigest()[:24],
        "candidate_event_id": candidate_event_id,
        "baseline_match_id": candidate_event_id,
        "family_id": family_id,
        "family_version": family_version,
        "candidate_time": float(candidate_time),
        "baseline_observed_at": observed_dt.isoformat(),
        "baseline_net_R": float(baseline_net_R),
        "baseline_source_sha256": baseline_source_sha256,
        "created_at": created_dt.isoformat(),
        "execution_enabled": False,
        "orders_placed": False,
    }
    if strategy_variant_id is not None:
        payload["strategy_variant_id"] = strategy_variant_id
    if no_trade_baseline:
        payload["baseline_policy_id"] = NO_TRADE_BASELINE_POLICY_ID
    payload["baseline_evidence_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    return payload


def validate_matched_baseline_event(event: Mapping[str, Any]) -> bool:
    try:
        if not isinstance(event, Mapping) or event.get("schema") != BASELINE_SCHEMA:
            return False
        if event.get("event_type") != "MATCHED_BASELINE_OUTCOME":
            return False
        if event.get("execution_enabled") is not False or event.get("orders_placed") is not False:
            return False
        candidate_id = event["candidate_event_id"]
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            return False
        if event.get("event_id") != "HES-BASELINE-" + hashlib.sha256(candidate_id.encode("utf-8")).hexdigest()[:24]:
            return False
        if event.get("baseline_match_id") != candidate_id:
            return False
        _validate_family_variant(event.get("family_id"), event.get("strategy_variant_id"))
        no_trade_source_sha256 = _no_trade_baseline_source_sha256()
        if event.get("family_id") == "indicator_strategy" and (
            event.get("baseline_policy_id") != NO_TRADE_BASELINE_POLICY_ID
            or event.get("baseline_source_sha256") != no_trade_source_sha256
        ):
            return False
        if event.get("baseline_policy_id") is not None and (
            event.get("baseline_policy_id") != NO_TRADE_BASELINE_POLICY_ID
            or event.get("baseline_source_sha256") != no_trade_source_sha256
        ):
            return False
        if not isinstance(event.get("family_version"), str) or not event["family_version"].strip():
            return False
        if not _sha(event.get("baseline_source_sha256")) or not _sha(event.get("baseline_evidence_sha256")):
            return False
        raw_candidate_time = event.get("candidate_time")
        raw_baseline_net_r = event.get("baseline_net_R")
        if (
            isinstance(raw_candidate_time, bool)
            or not isinstance(raw_candidate_time, (int, float))
            or not math.isfinite(float(raw_candidate_time))
            or isinstance(raw_baseline_net_r, bool)
            or not isinstance(raw_baseline_net_r, (int, float))
            or not math.isfinite(float(raw_baseline_net_r))
        ):
            return False
        if (event.get("family_id") == "indicator_strategy" or event.get("baseline_source_sha256") == no_trade_source_sha256) and float(raw_baseline_net_r) != 0.0:
            return False
        if event.get("family_id") == "indicator_strategy":
            horizon = event.get("evaluation_horizon_minutes")
            if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 0:
                return False
            if _utc(event.get("evaluation_end_at")) != _utc(event.get("baseline_observed_at")):
                return False
        candidate_time = float(raw_candidate_time)
        candidate_dt = datetime.fromtimestamp(candidate_time, tz=timezone.utc)
        observed_dt = _utc(event.get("baseline_observed_at"))
        created_dt = _utc(event.get("created_at"))
        if observed_dt < candidate_dt or created_dt < observed_dt or created_dt > datetime.now(timezone.utc):
            return False
        payload = {key: value for key, value in dict(event).items() if key != "baseline_evidence_sha256"}
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
        ).hexdigest()
        return event.get("baseline_evidence_sha256") == digest
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return False


def append_matched_baseline_event(path: str | Path, event: Mapping[str, Any]) -> None:
    if not validate_matched_baseline_event(event):
        raise ValueError("OOS_MATCHED_BASELINE_EVENT_INVALID")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.seek(0)
        existing: dict[str, str] = {}
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not validate_matched_baseline_event(row):
                raise ValueError(f"OOS_MATCHED_BASELINE_LEDGER_CORRUPT:{line_no}")
            key = row["candidate_event_id"]
            digest = row["baseline_evidence_sha256"]
            if key in existing and existing[key] != digest:
                raise ValueError("OOS_MATCHED_BASELINE_CANDIDATE_CONFLICT")
            existing[key] = digest
        key = event["candidate_event_id"]
        digest = event["baseline_evidence_sha256"]
        if key in existing:
            if existing[key] != digest:
                raise ValueError("OOS_MATCHED_BASELINE_CONTENT_CONFLICT")
            return
        stream.seek(0, os.SEEK_END)
        stream.write(json.dumps(dict(event), sort_keys=True, ensure_ascii=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def load_matched_baseline_events(path: str | Path) -> dict[str, dict[str, Any]]:
    target = Path(path)
    if not target.exists():
        return {}
    result: dict[str, dict[str, Any]] = {}
    for line_no, line in enumerate(target.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        event = json.loads(line)
        if not validate_matched_baseline_event(event):
            raise ValueError(f"OOS_MATCHED_BASELINE_LEDGER_INVALID:{line_no}")
        key = event["candidate_event_id"]
        prior = result.get(key)
        if prior is not None and prior.get("baseline_evidence_sha256") != event.get("baseline_evidence_sha256"):
            raise ValueError("OOS_MATCHED_BASELINE_CANDIDATE_CONFLICT")
        result[key] = event
    return result

def assign_family_oos_candidate(
    candidate: Mapping[str, Any],
    registrations: Mapping[str, Mapping[str, Any]],
    baseline_events: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Freeze TRAIN/OOS role at candidate time; baseline evidence may mature later."""
    family_id = candidate.get("strategy_family_id", candidate.get("family_id"))
    family_version = candidate.get("strategy_family_version", candidate.get("family_version"))
    if family_id not in ("trend_breakout", "range_mean_reversion", "indicator_strategy"):
        return dict(candidate)
    try:
        strategy_variant_id = _validate_family_variant(
            family_id, candidate.get("strategy_variant_id")
        )
    except ValueError as exc:
        blocked = dict(candidate)
        blocked["oos_assignment_status"] = "BLOCKED"
        blocked["oos_assignment_reason"] = str(exc)
        return blocked
    try:
        timestamp = _candidate_timestamp(candidate)
        observed_at = _utc(candidate.get("observed_at"))
    except (TypeError, ValueError, OverflowError, OSError):
        raise ValueError("OOS_CANDIDATE_TIMESTAMP_INVALID")
    delay = (observed_at - timestamp).total_seconds()
    if delay < 0 or delay > 900:
        raise ValueError("OOS_CANDIDATE_TIMESTAMP_FIELDS_DISAGREE")
    active = []
    for registration in registrations.values():
        if not validate_family_oos_preregistration(registration):
            raise ValueError("OOS_PREREGISTRATION_INVALID")
        if (
            registration.get("family_id") != family_id
            or registration.get("family_version") != family_version
            or registration.get("strategy_variant_id") != strategy_variant_id
        ):
            continue
        in_train = _utc(registration["train_start_at"]) <= timestamp <= _utc(registration["train_end_at"])
        in_oos = _utc(registration["oos_start_at"]) <= timestamp <= _utc(registration["oos_end_at"])
        if in_train or in_oos:
            active.append((registration, "TRAIN" if in_train else "OOS"))
    if not active:
        return dict(candidate)
    if len(active) != 1:
        raise ValueError("OOS_MULTIPLE_ACTIVE_PREREGISTRATIONS")
    registration, role = active[0]
    candidate_id = candidate.get("candidate_event_id", candidate.get("event_id"))
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("OOS_CANDIDATE_ID_REQUIRED")
    result = dict(candidate)
    if candidate.get("source_manifest_sha256") != registration.get("source_manifest_sha256"):
        result.update({
            "oos_assignment_status": "BLOCKED",
            "oos_assignment_reason": "OOS_CANDIDATE_SOURCE_MANIFEST_MISMATCH",
        })
        return result

    baseline = (baseline_events or {}).get(candidate_id)
    baseline_status = "PENDING" if role == "OOS" else "NOT_REQUIRED"
    if baseline is not None:
        if not validate_matched_baseline_event(baseline):
            raise ValueError("OOS_MATCHED_BASELINE_EVENT_INVALID")
        if (
            baseline.get("candidate_event_id") != candidate_id
            or baseline.get("family_id") != family_id
            or baseline.get("family_version") != family_version
            or baseline.get("strategy_variant_id") != strategy_variant_id
            or float(baseline.get("candidate_time")) != float(candidate.get("candidate_time"))
        ):
            raise ValueError("OOS_MATCHED_BASELINE_BINDING_MISMATCH")
        if role == "OOS" and (
            baseline.get("baseline_source_sha256") != registration.get("baseline_source_sha256")
            or baseline.get("baseline_policy_id") != registration.get("baseline_policy_id")
        ):
            raise ValueError("OOS_MATCHED_BASELINE_BINDING_MISMATCH")
        result.update({
            "baseline_match_id": baseline["baseline_match_id"],
            "baseline_observed_at": baseline["baseline_observed_at"],
            "baseline_net_R": baseline["baseline_net_R"],
            "baseline_source_sha256": baseline["baseline_source_sha256"],
            "baseline_policy_id": baseline.get("baseline_policy_id"),
            "baseline_evidence_sha256": baseline["baseline_evidence_sha256"],
        })
        baseline_status = "MATCHED"

    result.update({
        "family_id": family_id,
        "family_version": family_version,
        "preregistration_id": registration["preregistration_id"],
        "preregistration_sha256": registration["preregistration_sha256"],
        "source_manifest_sha256": registration["source_manifest_sha256"],
        "hypothesis_id": registration["hypothesis_id"],
        "multiple_testing_family": registration["multiple_testing_family"],
        "sample_role": role,
        "preregistered": True,
        "hypothesis_status": "PREREGISTERED",
        "independent_oos": role == "OOS",
        "chronological_purged": True,
        "oos_assignment_status": "ASSIGNED",
        "oos_assignment_reason": None,
        "baseline_evidence_status": baseline_status,
        "baseline_policy_id": registration.get("baseline_policy_id"),
    })
    return result


def verify_family_oos_assignment(
    outcome: Mapping[str, Any],
    candidate: Mapping[str, Any],
    registrations: Mapping[str, Mapping[str, Any]],
    baseline_events: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    observation_only: bool = False,
) -> dict[str, Any]:
    """Verify immutable candidate-time role binding and, separately, matured baseline evidence."""
    prereg_id = outcome.get("preregistration_id")
    registration = registrations.get(prereg_id) if isinstance(prereg_id, str) else None
    if not isinstance(registration, Mapping) or not validate_family_oos_preregistration(registration):
        return {"valid": False, "reason": "OOS_PREREGISTRATION_NOT_FOUND_OR_INVALID"}
    if (
        outcome.get("preregistration_sha256") != registration.get("preregistration_sha256")
        or outcome.get("source_manifest_sha256") != registration.get("source_manifest_sha256")
        or outcome.get("family_id") != registration.get("family_id")
        or outcome.get("family_version") != registration.get("family_version")
        or outcome.get("strategy_variant_id") != registration.get("strategy_variant_id")
        or outcome.get("baseline_policy_id") != registration.get("baseline_policy_id")
        or outcome.get("hypothesis_id") != registration.get("hypothesis_id")
        or outcome.get("multiple_testing_family") != registration.get("multiple_testing_family")
    ):
        return {"valid": False, "reason": "OOS_PREREGISTRATION_BINDING_MISMATCH"}
    if candidate.get("strategy_family_id", candidate.get("family_id")) != registration.get("family_id"):
        return {"valid": False, "reason": "OOS_CANDIDATE_FAMILY_MISMATCH"}
    if candidate.get("strategy_family_version", candidate.get("family_version")) != registration.get("family_version"):
        return {"valid": False, "reason": "OOS_CANDIDATE_VERSION_MISMATCH"}
    if candidate.get("strategy_variant_id") != registration.get("strategy_variant_id"):
        return {"valid": False, "reason": "OOS_CANDIDATE_VARIANT_MISMATCH"}
    candidate_id = str(candidate.get("candidate_event_id", candidate.get("event_id", "")))
    if not candidate_id or outcome.get("candidate_event_id") != candidate_id:
        return {"valid": False, "reason": "OOS_CANDIDATE_LINK_MISMATCH"}
    if candidate.get("source_manifest_sha256") != registration.get("source_manifest_sha256"):
        return {"valid": False, "reason": "OOS_CANDIDATE_SOURCE_MANIFEST_MISMATCH"}
    try:
        timestamp = _candidate_timestamp(candidate)
        observed_at = _utc(candidate.get("observed_at"))
        train_start, train_end = _utc(registration["train_start_at"]), _utc(registration["train_end_at"])
        oos_start, oos_end = _utc(registration["oos_start_at"]), _utc(registration["oos_end_at"])
        delay = (observed_at - timestamp).total_seconds()
        if delay < 0 or delay > 900:
            return {"valid": False, "reason": "OOS_CANDIDATE_TIMESTAMP_FIELDS_DISAGREE"}
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return {"valid": False, "reason": "OOS_TIMESTAMP_OR_WINDOW_INVALID"}
    if train_start <= timestamp <= train_end:
        role = "TRAIN"
    elif oos_start <= timestamp <= oos_end:
        role = "OOS"
    else:
        return {"valid": False, "reason": "OOS_CANDIDATE_OUTSIDE_FROZEN_WINDOWS"}
    if outcome.get("sample_role") != role:
        return {"valid": False, "reason": "OOS_CALLER_ROLE_DIFFERS_FROM_CHRONOLOGICAL_ASSIGNMENT"}
    if (
        candidate.get("preregistration_id") != prereg_id
        or candidate.get("preregistration_sha256") != registration.get("preregistration_sha256")
        or candidate.get("hypothesis_id") != registration.get("hypothesis_id")
        or candidate.get("multiple_testing_family") != registration.get("multiple_testing_family")
        or candidate.get("sample_role") != role
        or candidate.get("oos_assignment_status") != "ASSIGNED"
        or candidate.get("baseline_policy_id") != registration.get("baseline_policy_id")
        or candidate.get("preregistered") is not True
        or candidate.get("hypothesis_status") != "PREREGISTERED"
        or candidate.get("independent_oos") is not (role == "OOS")
        or candidate.get("chronological_purged") is not True
    ):
        return {"valid": False, "reason": "OOS_CANDIDATE_NOT_BOUND_AT_GENERATION"}
    if role == "TRAIN" and outcome.get("independent_oos") is not False:
        return {"valid": False, "reason": "TRAIN_OUTCOME_MUST_NOT_CLAIM_INDEPENDENT_OOS"}

    baseline_event = None
    if role == "OOS":
        # Trend OOS is permitted only against the release-pinned no-trade policy.
        # A caller-supplied digest plus a self-hashed row is not source authenticity.
        # Range remains observation-only until its own baseline artifact is pinned.
        if observation_only:
            # This exception is only for the isolated Range shadow-research audit.
            # It must never qualify a Paper/performance outcome or another family.
            if (
                registration.get("family_id") != "range_mean_reversion"
                or outcome.get("event_type") != "SHADOW_OUTCOME"
                or outcome.get("outcome_semantics") != "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL"
                or outcome.get("paper_fill_confirmed") is not False
                or outcome.get("performance_eligible") is not False
                or outcome.get("execution_enabled") is not False
                or outcome.get("orders_placed") is not False
                or candidate.get("event_type") != "SHADOW_CANDIDATE"
                or candidate.get("preapproval_paper_eligible") is not False
                or candidate.get("execution_enabled") is not False
                or candidate.get("orders_placed") is not False
            ):
                return {"valid": False, "reason": "OOS_OBSERVATION_ONLY_SCOPE_INVALID"}
        elif registration.get("family_id") != "indicator_strategy":
            trend_no_trade_baseline = (
                registration.get("family_id") == "trend_breakout"
                and registration.get("baseline_source_sha256") == _no_trade_baseline_source_sha256()
                and registration.get("baseline_policy_id") == NO_TRADE_BASELINE_POLICY_ID
            )
            if not trend_no_trade_baseline:
                return {"valid": False, "reason": "OOS_BASELINE_SOURCE_NOT_VERIFIED"}
        if baseline_events is not None:
            baseline_event = baseline_events.get(candidate_id)
            if not isinstance(baseline_event, Mapping) or not validate_matched_baseline_event(baseline_event):
                return {"valid": False, "reason": "OOS_MATCHED_BASELINE_EVENT_NOT_READY"}
            try:
                baseline_candidate_time = float(baseline_event.get("candidate_time"))
                baseline_observed_at = _utc(baseline_event.get("baseline_observed_at"))
                baseline_created_at = _utc(baseline_event.get("created_at"))
            except (TypeError, ValueError, OverflowError):
                return {"valid": False, "reason": "OOS_MATCHED_BASELINE_EVENT_INVALID"}
            if (
                baseline_event.get("candidate_event_id") != candidate_id
                or baseline_event.get("family_id") != registration.get("family_id")
                or baseline_event.get("family_version") != registration.get("family_version")
                or baseline_event.get("strategy_variant_id") != registration.get("strategy_variant_id")
                or baseline_event.get("baseline_source_sha256") != registration.get("baseline_source_sha256")
                or baseline_event.get("baseline_policy_id") != registration.get("baseline_policy_id")
                or baseline_candidate_time != timestamp.timestamp()
                or baseline_observed_at < timestamp
                or baseline_created_at < baseline_observed_at
                or (
                    registration.get("family_id") == "indicator_strategy"
                    and (
                        baseline_event.get("evaluation_horizon_minutes") != outcome.get("hold_minutes")
                        or baseline_event.get("evaluation_end_at") != datetime.fromtimestamp(
                            int(outcome.get("exit_candle_close_time")), tz=timezone.utc
                        ).isoformat()
                        or baseline_observed_at != _utc(baseline_event.get("evaluation_end_at"))
                    )
                )
            ):
                return {"valid": False, "reason": "OOS_MATCHED_BASELINE_BINDING_INVALID"}
            baseline_fields = {
                "baseline_match_id": baseline_event["baseline_match_id"],
                "baseline_observed_at": baseline_event["baseline_observed_at"],
                "baseline_net_R": baseline_event["baseline_net_R"],
                "baseline_source_sha256": baseline_event["baseline_source_sha256"],
                "baseline_evidence_sha256": baseline_event["baseline_evidence_sha256"],
            }
            if any(outcome.get(key) != value for key, value in baseline_fields.items()):
                return {"valid": False, "reason": "OOS_MATCHED_BASELINE_OUTCOME_LINK_INVALID"}
            for key, value in baseline_fields.items():
                if key in candidate and candidate.get(key) != value:
                    return {"valid": False, "reason": "OOS_MATCHED_BASELINE_CANDIDATE_LINK_INVALID"}
        else:
            # An inline digest is not provenance: acceptance requires the
            # validated append-only baseline ledger and a recomputed event hash.
            return {"valid": False, "reason": "OOS_MATCHED_BASELINE_LEDGER_REQUIRED"}
        if outcome.get("independent_oos") is not True:
            return {"valid": False, "reason": "OOS_INDEPENDENCE_FLAG_MISSING"}

    return {
        "valid": True,
        "sample_role": role,
        "independent_oos": role == "OOS",
        "chronological_purged": True,
        "preregistration_sha256": registration["preregistration_sha256"],
        "source_manifest_sha256": registration["source_manifest_sha256"],
        "baseline_source_sha256": registration["baseline_source_sha256"] if role == "OOS" else None,
        "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256") if baseline_event else outcome.get("baseline_evidence_sha256"),
        "hypothesis_id": registration["hypothesis_id"],
        "multiple_testing_family": registration["multiple_testing_family"],
    }
