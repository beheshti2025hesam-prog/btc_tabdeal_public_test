"""Immutable prospective per-family TRAIN/OOS preregistration and assignment verifier.

This module never labels historical outcomes after the fact. A protocol is frozen
after TRAIN ends and before OOS begins; each outcome is assigned from its
candidate timestamp, not from caller-supplied role flags.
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
    primary_metric: str = "paired_oos_net_R_minus_baseline",
) -> dict[str, Any]:
    """Freeze a protocol only after TRAIN ends and before the prospective OOS window."""
    if not isinstance(preregistration_id, str) or not preregistration_id.strip():
        raise ValueError("OOS_PREREGISTRATION_ID_REQUIRED")
    if family_id not in ("trend_breakout", "range_mean_reversion"):
        raise ValueError("OOS_FAMILY_NOT_SUPPORTED")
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
        if event.get("family_id") not in ("trend_breakout", "range_mean_reversion"):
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
) -> dict[str, Any]:
    """Validate a baseline adapter's result for one exact candidate timestamp."""
    if not isinstance(candidate_event_id, str) or not candidate_event_id.strip():
        raise ValueError("OOS_BASELINE_CANDIDATE_ID_REQUIRED")
    if family_id not in ("trend_breakout", "range_mean_reversion"):
        raise ValueError("OOS_BASELINE_FAMILY_INVALID")
    if not isinstance(family_version, str) or not family_version.strip():
        raise ValueError("OOS_BASELINE_FAMILY_VERSION_REQUIRED")
    if isinstance(candidate_time, bool) or not isinstance(candidate_time, (int, float)) or not math.isfinite(float(candidate_time)):
        raise ValueError("OOS_BASELINE_CANDIDATE_TIME_INVALID")
    if isinstance(baseline_net_R, bool) or not isinstance(baseline_net_R, (int, float)) or not math.isfinite(float(baseline_net_R)):
        raise ValueError("OOS_BASELINE_NET_R_INVALID")
    if not _sha(baseline_source_sha256):
        raise ValueError("OOS_BASELINE_SOURCE_HASH_INVALID")
    observed = datetime.fromtimestamp(float(candidate_time), tz=timezone.utc).isoformat()
    payload = {
        "schema": BASELINE_SCHEMA,
        "event_type": "MATCHED_BASELINE_OUTCOME",
        "event_id": "HES-BASELINE-" + hashlib.sha256(candidate_event_id.encode("utf-8")).hexdigest()[:24],
        "candidate_event_id": candidate_event_id,
        "baseline_match_id": candidate_event_id,
        "family_id": family_id,
        "family_version": family_version,
        "candidate_time": float(candidate_time),
        "baseline_observed_at": observed,
        "baseline_net_R": float(baseline_net_R),
        "baseline_source_sha256": baseline_source_sha256,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "execution_enabled": False,
        "orders_placed": False,
    }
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
        rebuilt = build_matched_baseline_event(
            candidate_event_id=event["candidate_event_id"],
            family_id=event["family_id"],
            family_version=event["family_version"],
            candidate_time=event["candidate_time"],
            baseline_net_R=event["baseline_net_R"],
            baseline_source_sha256=event["baseline_source_sha256"],
        )
        # created_at is an append-time fact and part of the stored digest.
        payload = {key: value for key, value in dict(event).items()
                   if key not in ("baseline_evidence_sha256",)}
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
        ).hexdigest()
        candidate_time = float(event["candidate_time"])
        created_at = _utc(event.get("created_at"))
        expected_observed = datetime.fromtimestamp(candidate_time, tz=timezone.utc).isoformat()
        return (
            event.get("event_id") == rebuilt.get("event_id")
            and event.get("baseline_match_id") == event.get("candidate_event_id")
            and event.get("baseline_observed_at") == expected_observed
            and created_at.timestamp() >= candidate_time
            and created_at <= datetime.now(timezone.utc)
            and event.get("baseline_evidence_sha256") == digest
        )
    except (KeyError, TypeError, ValueError, OverflowError):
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
    """Bind a newly generated candidate to exactly one frozen OOS protocol and matched baseline."""
    family_id = candidate.get("strategy_family_id", candidate.get("family_id"))
    family_version = candidate.get("strategy_family_version", candidate.get("family_version"))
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
    if candidate.get("source_manifest_sha256") != registration.get("source_manifest_sha256"):
        result = dict(candidate)
        result.update({"oos_assignment_status": "BLOCKED",
                       "oos_assignment_reason": "OOS_CANDIDATE_SOURCE_MANIFEST_MISMATCH"})
        return result
    result = dict(candidate)
    if role == "OOS":
        baseline = (baseline_events or {}).get(candidate_id) if isinstance(candidate_id, str) else None
        if baseline is not None:
            if not validate_matched_baseline_event(baseline):
                raise ValueError("OOS_MATCHED_BASELINE_EVENT_INVALID")
            if (
                baseline.get("family_id") != family_id
                or baseline.get("family_version") != family_version
                or baseline.get("baseline_source_sha256") != registration.get("baseline_source_sha256")
                or float(baseline.get("candidate_time")) != float(candidate.get("candidate_time"))
            ):
                raise ValueError("OOS_MATCHED_BASELINE_BINDING_MISMATCH")
            result.update({key: baseline[key] for key in (
                "baseline_match_id", "baseline_observed_at", "baseline_net_R",
                "baseline_source_sha256", "baseline_evidence_sha256"
            )})
        try:
            baseline_time = _utc(result.get("baseline_observed_at"))
            baseline_value = result.get("baseline_net_R")
            baseline_ready = (
                result.get("baseline_match_id") == candidate_id
                and baseline_time == timestamp
                and result.get("baseline_source_sha256") == registration.get("baseline_source_sha256")
                and _sha(result.get("baseline_evidence_sha256"))
                and isinstance(baseline_value, (int, float))
                and not isinstance(baseline_value, bool)
                and math.isfinite(float(baseline_value))
            )
        except (TypeError, ValueError, OverflowError):
            baseline_ready = False
        if not baseline_ready:
            result.update({"oos_assignment_status": "BLOCKED",
                           "oos_assignment_reason": "OOS_MATCHED_BASELINE_NOT_READY"})
            return result
    result.update({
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
    })
    return result

def verify_family_oos_assignment(
    outcome: Mapping[str, Any],
    candidate: Mapping[str, Any],
    registrations: Mapping[str, Mapping[str, Any]],
    baseline_events: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive and verify TRAIN/OOS role from frozen protocol and candidate time."""
    prereg_id = outcome.get("preregistration_id")
    registration = registrations.get(prereg_id) if isinstance(prereg_id, str) else None
    if not isinstance(registration, Mapping) or not validate_family_oos_preregistration(registration):
        return {"valid": False, "reason": "OOS_PREREGISTRATION_NOT_FOUND_OR_INVALID"}
    if (
        outcome.get("preregistration_sha256") != registration.get("preregistration_sha256")
        or outcome.get("source_manifest_sha256") != registration.get("source_manifest_sha256")
        or outcome.get("family_id") != registration.get("family_id")
        or outcome.get("family_version") != registration.get("family_version")
        or outcome.get("hypothesis_id") != registration.get("hypothesis_id")
        or outcome.get("multiple_testing_family") != registration.get("multiple_testing_family")
    ):
        return {"valid": False, "reason": "OOS_PREREGISTRATION_BINDING_MISMATCH"}
    if candidate.get("strategy_family_id", candidate.get("family_id")) != registration.get("family_id"):
        return {"valid": False, "reason": "OOS_CANDIDATE_FAMILY_MISMATCH"}
    if candidate.get("strategy_family_version", candidate.get("family_version")) != registration.get("family_version"):
        return {"valid": False, "reason": "OOS_CANDIDATE_VERSION_MISMATCH"}
    if outcome.get("candidate_event_id") not in (
        candidate.get("candidate_event_id"), candidate.get("event_id")
    ):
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
        or candidate.get("preregistered") is not True
        or candidate.get("hypothesis_status") != "PREREGISTERED"
        or candidate.get("independent_oos") is not (role == "OOS")
        or candidate.get("chronological_purged") is not True
    ):
        return {"valid": False, "reason": "OOS_CANDIDATE_NOT_BOUND_AT_GENERATION"}
    if role == "TRAIN" and outcome.get("independent_oos") is not False:
        return {"valid": False, "reason": "TRAIN_OUTCOME_MUST_NOT_CLAIM_INDEPENDENT_OOS"}
    if role == "OOS":
        if baseline_events is not None:
            baseline_event = baseline_events.get(str(candidate.get("candidate_event_id", candidate.get("event_id"))))
            if (
                not isinstance(baseline_event, Mapping)
                or not validate_matched_baseline_event(baseline_event)
                or baseline_event.get("baseline_evidence_sha256") != candidate.get("baseline_evidence_sha256")
                or baseline_event.get("baseline_evidence_sha256") != outcome.get("baseline_evidence_sha256")
                or baseline_event.get("baseline_net_R") != candidate.get("baseline_net_R")
                or baseline_event.get("baseline_source_sha256") != registration.get("baseline_source_sha256")
            ):
                return {"valid": False, "reason": "OOS_MATCHED_BASELINE_LEDGER_BINDING_INVALID"}
        if outcome.get("independent_oos") is not True:
            return {"valid": False, "reason": "OOS_INDEPENDENCE_FLAG_MISSING"}
        if (
            outcome.get("baseline_match_id") != candidate.get("candidate_event_id", candidate.get("event_id"))
            or _utc(outcome.get("baseline_observed_at")) != timestamp
            or outcome.get("baseline_source_sha256") != registration.get("baseline_source_sha256")
            or outcome.get("baseline_match_id") != candidate.get("baseline_match_id")
            or outcome.get("baseline_observed_at") != candidate.get("baseline_observed_at")
            or outcome.get("baseline_net_R") != candidate.get("baseline_net_R")
            or outcome.get("baseline_evidence_sha256") != candidate.get("baseline_evidence_sha256")
            or not _sha(candidate.get("baseline_evidence_sha256"))
            or not isinstance(outcome.get("baseline_net_R"), (int, float))
            or isinstance(outcome.get("baseline_net_R"), bool)
            or not math.isfinite(float(outcome.get("baseline_net_R")))
        ):
            return {"valid": False, "reason": "OOS_MATCHED_BASELINE_EVIDENCE_INVALID"}
    return {
        "valid": True,
        "sample_role": role,
        "independent_oos": role == "OOS",
        "chronological_purged": True,
        "preregistration_sha256": registration["preregistration_sha256"],
        "source_manifest_sha256": registration["source_manifest_sha256"],
        "baseline_source_sha256": registration["baseline_source_sha256"] if role == "OOS" else None,
        "hypothesis_id": registration["hypothesis_id"],
        "multiple_testing_family": registration["multiple_testing_family"],
    }
