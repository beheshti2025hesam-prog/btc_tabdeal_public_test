"""Strict, non-mutating validation for the independent Journal Evidence Contract V2.

V2 is an additive evidence envelope. It does not read, migrate, rewrite, or
reinterpret V1 journal rows and it grants no candidate, Paper, or execution
authority.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re
import json
import hashlib
from typing import Any, Mapping

SCHEMA = "hes_journal_evidence_contract_v2"
CONTRACT_VERSION = "2.0.0"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DECISIONS = {"APPROVED", "BLOCKED", "NO_TRADE"}
_OUTCOMES = {"TRADE_SUCCESS", "TRADE_FAILURE", "TRADE_NEUTRAL", "BLOCKED"}
_SPLIT_ROLES = {"TRAIN", "OOS", "QUARANTINED"}
_COST_STATES = {"VERIFIED", "UNVERIFIED", "NOT_APPLICABLE"}

CANDIDATE_REQUIRED = {
    "schema", "contract_version", "event_id", "event_type", "recorded_at",
    "observed_at", "symbol", "timeframe", "source", "family",
    "mother_decision", "gate_evidence", "market_snapshot", "raw_inputs",
    "cost_evidence", "dataset_assignment", "source_manifest_sha256",
}
OUTCOME_REQUIRED = {
    "schema", "contract_version", "event_id", "event_type", "recorded_at",
    "candidate_event_id", "candidate_record_sha256", "candidate_observed_at", "resolved_at",
    "outcome_class", "outcome_semantics", "paper_fill_confirmed",
    "performance_eligible", "training_label_eligible", "outcome_snapshot", "resolution_evidence",
    "cost_evidence", "dataset_assignment", "candidate_assignment_sha256",
    "source_manifest_sha256",
}
SNAPSHOT_REQUIRED = {"artifact_id", "sha256", "captured_at", "media_type", "locator"}
FAMILY_REQUIRED = {"family_id", "family_version", "variant_id"}
ASSIGNMENT_REQUIRED = {
    "role", "preregistration_id", "preregistration_sha256", "assigned_at",
    "window_start", "window_end", "purge_gap_seconds", "assignment_sha256",
    "evaluation_mode", "evaluation_started_at", "oos_window_start",
}
NO_TRADE_REQUIRED = {
    "schema", "contract_version", "event_id", "event_type", "recorded_at",
    "observed_at", "symbol", "timeframe", "source", "mother_decision",
    "gate_evidence", "market_snapshot", "raw_inputs", "cost_evidence",
    "dataset_assignment", "source_manifest_sha256",
}
COST_REQUIRED = {
    "status", "venue", "instrument", "method", "captured_at", "evidence_snapshot",
    "fee_schedule_sha256", "slippage_model_sha256",
}
GATE_NAMES = {"news", "confirmation", "risk"}


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label}:MUST_BE_OBJECT")
    return value


def _required(record: Mapping[str, Any], fields: set[str], label: str) -> None:
    missing = sorted(fields - set(record))
    if missing:
        raise ValueError(f"{label}:MISSING_FIELDS:{','.join(missing)}")


def _text(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}:REQUIRED_NONEMPTY_STRING")


def _hash(value: Any, label: str) -> None:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError(f"{label}:INVALID_SHA256")


def _time(value: Any, label: str) -> datetime:
    _text(value, label)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}:INVALID_TIMESTAMP") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label}:TIMEZONE_REQUIRED")
    return parsed


def _snapshot(value: Any, label: str, recorded_at: datetime) -> None:
    item = _require_mapping(value, label)
    _required(item, SNAPSHOT_REQUIRED, label)
    _text(item["artifact_id"], f"{label}.artifact_id")
    _hash(item["sha256"], f"{label}.sha256")
    _text(item["media_type"], f"{label}.media_type")
    _text(item["locator"], f"{label}.locator")
    captured = _time(item["captured_at"], f"{label}.captured_at")
    if captured > recorded_at:
        raise ValueError(f"{label}:CAPTURE_AFTER_RECORD")


def _assignment(
    value: Any, observed_at: datetime, recorded_at: datetime, label: str
) -> None:
    """Validate split membership without confusing market time with replay time.

    Live events must be assigned before their market observation. Historical
    TRAIN replay may be assigned after the historical candle timestamp, but
    only after preregistration and before both replay start and the future OOS
    boundary. OOS is always locked before its window begins.
    """
    item = _require_mapping(value, label)
    _required(item, ASSIGNMENT_REQUIRED, label)
    if item["role"] not in _SPLIT_ROLES:
        raise ValueError(f"{label}.role:INVALID")
    for key in ("preregistration_id",):
        _text(item[key], f"{label}.{key}")
    for key in ("preregistration_sha256", "assignment_sha256"):
        _hash(item[key], f"{label}.{key}")
    mode = item["evaluation_mode"]
    if mode not in {"LIVE_PROSPECTIVE", "HISTORICAL_REPLAY"}:
        raise ValueError(f"{label}.evaluation_mode:INVALID")
    assigned = _time(item["assigned_at"], f"{label}.assigned_at")
    evaluation_started = _time(item["evaluation_started_at"], f"{label}.evaluation_started_at")
    start = _time(item["window_start"], f"{label}.window_start")
    end = _time(item["window_end"], f"{label}.window_end")
    oos_start = _time(item["oos_window_start"], f"{label}.oos_window_start")
    if assigned > observed_at and mode == "LIVE_PROSPECTIVE":
        raise ValueError(f"{label}:ASSIGNMENT_NOT_PROSPECTIVE")
    if assigned > evaluation_started or evaluation_started > recorded_at:
        raise ValueError(f"{label}:ASSIGNMENT_OR_EVALUATION_TIME_INVALID")
    if assigned > oos_start:
        raise ValueError(f"{label}:ASSIGNMENT_NOT_PREREGISTERED_BEFORE_OOS")
    if start > end or not (start <= observed_at <= end):
        raise ValueError(f"{label}:OBSERVATION_OUTSIDE_ASSIGNED_WINDOW")
    if isinstance(item["purge_gap_seconds"], bool) or not isinstance(item["purge_gap_seconds"], int) or item["purge_gap_seconds"] < 0:
        raise ValueError(f"{label}.purge_gap_seconds:INVALID")
    if item["role"] == "OOS":
        if mode != "LIVE_PROSPECTIVE" or start != oos_start or evaluation_started > observed_at:
            raise ValueError(f"{label}:OOS_MUST_BE_LOCKED_BEFORE_PROSPECTIVE_WINDOW")
    elif item["role"] == "TRAIN":
        if mode == "HISTORICAL_REPLAY":
            if evaluation_started >= oos_start or end + timedelta(seconds=item["purge_gap_seconds"]) > oos_start:
                raise ValueError(f"{label}:HISTORICAL_TRAIN_REPLAY_LEAKAGE_OR_PURGE_GAP")
        elif evaluation_started > observed_at:
            raise ValueError(f"{label}:LIVE_TRAIN_EVALUATION_AFTER_OBSERVATION")
    elif mode == "HISTORICAL_REPLAY" and evaluation_started >= oos_start:
        raise ValueError(f"{label}:QUARANTINED_REPLAY_AFTER_OOS_START")


def _cost(value: Any, recorded_at: datetime, label: str) -> None:
    item = _require_mapping(value, label)
    _required(item, COST_REQUIRED, label)
    if item["status"] not in _COST_STATES:
        raise ValueError(f"{label}.status:INVALID")
    for key in ("venue", "instrument", "method"):
        _text(item[key], f"{label}.{key}")
    captured = _time(item["captured_at"], f"{label}.captured_at")
    if captured > recorded_at:
        raise ValueError(f"{label}:CAPTURE_AFTER_RECORD")
    _snapshot(item["evidence_snapshot"], f"{label}.evidence_snapshot", recorded_at)
    fee_hash, slip_hash = item["fee_schedule_sha256"], item["slippage_model_sha256"]
    if item["status"] == "VERIFIED":
        _hash(fee_hash, f"{label}.fee_schedule_sha256")
        _hash(slip_hash, f"{label}.slippage_model_sha256")
    elif fee_hash is not None or slip_hash is not None:
        raise ValueError(f"{label}:UNVERIFIED_COST_HASH_MUST_NOT_BE_CLAIMED")
    if item["status"] == "NOT_APPLICABLE":
        _text(item.get("not_applicable_reason"), f"{label}.not_applicable_reason")


def _envelope(record: Mapping[str, Any], label: str, required: set[str]) -> tuple[datetime, datetime]:
    _required(record, required, label)
    if record["schema"] != SCHEMA or record["contract_version"] != CONTRACT_VERSION:
        raise ValueError(f"{label}:SCHEMA_OR_VERSION_MISMATCH")
    _text(record["event_id"], f"{label}.event_id")
    if record["event_type"] != label:
        raise ValueError(f"{label}:EVENT_TYPE_MISMATCH")
    recorded = _time(record["recorded_at"], f"{label}.recorded_at")
    observed_key = "resolved_at" if label == "OUTCOME" else "observed_at"
    observed = _time(record[observed_key], f"{label}.{observed_key}")
    if observed > recorded:
        raise ValueError(f"{label}:EVIDENCE_AFTER_RECORD")
    if label in {"CANDIDATE", "NO_TRADE"}:
        _text(record["symbol"], f"{label}.symbol")
        _text(record["timeframe"], f"{label}.timeframe")
        _text(record["source"], f"{label}.source")
    _hash(record["source_manifest_sha256"], f"{label}.source_manifest_sha256")
    return recorded, observed


def validate_candidate_record(record: Mapping[str, Any]) -> None:
    item = _require_mapping(record, "CANDIDATE")
    recorded, observed = _envelope(item, "CANDIDATE", CANDIDATE_REQUIRED)
    family = _require_mapping(item["family"], "family")
    _required(family, FAMILY_REQUIRED, "family")
    for key in FAMILY_REQUIRED:
        _text(family[key], f"family.{key}")
    decision = _require_mapping(item["mother_decision"], "mother_decision")
    for key in ("decision_id", "decision_class", "decision_sha256"):
        if key not in decision:
            raise ValueError(f"mother_decision:MISSING_FIELDS:{key}")
    _text(decision["decision_id"], "mother_decision.decision_id")
    _hash(decision["decision_sha256"], "mother_decision.decision_sha256")
    if decision["decision_class"] not in _DECISIONS:
        raise ValueError("mother_decision.decision_class:INVALID")
    gates = _require_mapping(item["gate_evidence"], "gate_evidence")
    _required(gates, GATE_NAMES, "gate_evidence")
    for name in GATE_NAMES:
        gate = _require_mapping(gates[name], f"gate_evidence.{name}")
        if "status" not in gate or "evidence_snapshot" not in gate:
            raise ValueError(f"gate_evidence.{name}:STATUS_AND_SNAPSHOT_REQUIRED")
        _text(gate["status"], f"gate_evidence.{name}.status")
        _snapshot(gate["evidence_snapshot"], f"gate_evidence.{name}.evidence_snapshot", recorded)
    _snapshot(item["market_snapshot"], "market_snapshot", recorded)
    raw_inputs = item["raw_inputs"]
    if not isinstance(raw_inputs, list) or not raw_inputs:
        raise ValueError("raw_inputs:NONEMPTY_LIST_REQUIRED")
    for index, raw in enumerate(raw_inputs):
        _snapshot(raw, f"raw_inputs[{index}]", recorded)
    _cost(item["cost_evidence"], recorded, "cost_evidence")
    _assignment(item["dataset_assignment"], observed, recorded, "dataset_assignment")


def validate_no_trade_record(record: Mapping[str, Any]) -> None:
    """Validate a standalone Mother NO_TRADE decision, even without a family."""
    item = _require_mapping(record, "NO_TRADE")
    recorded, observed = _envelope(item, "NO_TRADE", NO_TRADE_REQUIRED)
    decision = _require_mapping(item["mother_decision"], "mother_decision")
    for key in ("decision_id", "decision_class", "decision_sha256"):
        if key not in decision:
            raise ValueError(f"mother_decision:MISSING_FIELDS:{key}")
    _text(decision["decision_id"], "mother_decision.decision_id")
    _hash(decision["decision_sha256"], "mother_decision.decision_sha256")
    if decision["decision_class"] != "NO_TRADE":
        raise ValueError("NO_TRADE:DECISION_CLASS_MUST_BE_NO_TRADE")
    gates = _require_mapping(item["gate_evidence"], "gate_evidence")
    _required(gates, GATE_NAMES, "gate_evidence")
    for name in GATE_NAMES:
        gate = _require_mapping(gates[name], f"gate_evidence.{name}")
        if "status" not in gate or "evidence_snapshot" not in gate:
            raise ValueError(f"gate_evidence.{name}:STATUS_AND_SNAPSHOT_REQUIRED")
        _text(gate["status"], f"gate_evidence.{name}.status")
        _snapshot(gate["evidence_snapshot"], f"gate_evidence.{name}.evidence_snapshot", recorded)
    _snapshot(item["market_snapshot"], "market_snapshot", recorded)
    raw_inputs = item["raw_inputs"]
    if not isinstance(raw_inputs, list) or not raw_inputs:
        raise ValueError("raw_inputs:NONEMPTY_LIST_REQUIRED")
    for index, raw in enumerate(raw_inputs):
        _snapshot(raw, f"raw_inputs[{index}]", recorded)
    _cost(item["cost_evidence"], recorded, "cost_evidence")
    _assignment(item["dataset_assignment"], observed, recorded, "dataset_assignment")


def canonical_record_sha256(record: Mapping[str, Any]) -> str:
    """Digest an exact event payload using stable canonical JSON serialization."""
    raw = json.dumps(
        dict(record), sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def validate_outcome_record(
    record: Mapping[str, Any], *, candidate_record: Mapping[str, Any]
) -> None:
    item = _require_mapping(record, "OUTCOME")
    recorded, resolved = _envelope(item, "OUTCOME", OUTCOME_REQUIRED)
    _text(item["candidate_event_id"], "candidate_event_id")
    _hash(item["candidate_record_sha256"], "candidate_record_sha256")
    candidate = _require_mapping(candidate_record, "candidate_record")
    validate_candidate_record(candidate)
    if item["candidate_event_id"] != candidate["event_id"]:
        raise ValueError("OUTCOME:CANDIDATE_EVENT_ID_MISMATCH")
    if item["candidate_record_sha256"] != canonical_record_sha256(candidate):
        raise ValueError("OUTCOME:CANDIDATE_RECORD_DIGEST_MISMATCH")
    if item["candidate_observed_at"] != candidate["observed_at"]:
        raise ValueError("OUTCOME:CANDIDATE_OBSERVATION_TIME_MISMATCH")
    _hash(item["candidate_assignment_sha256"], "candidate_assignment_sha256")
    candidate_observed = _time(item["candidate_observed_at"], "candidate_observed_at")
    if candidate_observed > resolved:
        raise ValueError("OUTCOME:RESOLVED_BEFORE_CANDIDATE")
    assignment = item["dataset_assignment"]
    _assignment(
        assignment, candidate_observed,
        _time(candidate["recorded_at"], "candidate_recorded_at"),
        "dataset_assignment",
    )
    if assignment["assignment_sha256"] != item["candidate_assignment_sha256"]:
        raise ValueError("OUTCOME:TRAIN_OOS_ASSIGNMENT_CHANGED")
    if assignment != candidate["dataset_assignment"]:
        raise ValueError("OUTCOME:TRAIN_OOS_ASSIGNMENT_PAYLOAD_CHANGED")
    _cost(item["cost_evidence"], recorded, "cost_evidence")
    if item["outcome_class"] not in _OUTCOMES:
        raise ValueError("outcome_class:INVALID")
    semantics = item["outcome_semantics"]
    if semantics not in {"PAPER_FILL_CONFIRMED", "SHADOW_OHLC_RESEARCH_PROXY", "COUNTERFACTUAL_RESEARCH_ONLY", "RESEARCH_OBSERVATION_ONLY"}:
        raise ValueError("outcome_semantics:INVALID")
    for key in ("paper_fill_confirmed", "performance_eligible", "training_label_eligible"):
        if type(item[key]) is not bool:
            raise ValueError(f"{key}:BOOLEAN_REQUIRED")
    if item["paper_fill_confirmed"] is True:
        if semantics != "PAPER_FILL_CONFIRMED":
            raise ValueError("OUTCOME:PAPER_FILL_SEMANTICS_MISMATCH")
        if item["cost_evidence"].get("status") != "VERIFIED":
            raise ValueError("OUTCOME:PAPER_FILL_REQUIRES_VERIFIED_COSTS")
    else:
        if item["performance_eligible"] or item["training_label_eligible"]:
            raise ValueError("OUTCOME:NON_PAPER_EVENT_CANNOT_QUALIFY")
    if item["outcome_class"] == "BLOCKED" and semantics != "COUNTERFACTUAL_RESEARCH_ONLY":
        raise ValueError("OUTCOME:BLOCKED_MUST_BE_COUNTERFACTUAL")
    if item["performance_eligible"] and (not item["paper_fill_confirmed"] or item["dataset_assignment"]["role"] != "OOS"):
        raise ValueError("OUTCOME:PERFORMANCE_REQUIRES_CONFIRMED_OOS_PAPER_FILL")
    if item["training_label_eligible"] and (not item["paper_fill_confirmed"] or item["dataset_assignment"]["role"] != "TRAIN"):
        raise ValueError("OUTCOME:TRAINING_LABEL_REQUIRES_CONFIRMED_TRAIN_PAPER_FILL")
    _snapshot(item["outcome_snapshot"], "outcome_snapshot", recorded)
    evidence = item["resolution_evidence"]
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("resolution_evidence:NONEMPTY_LIST_REQUIRED")
    for index, raw in enumerate(evidence):
        _snapshot(raw, f"resolution_evidence[{index}]", recorded)
