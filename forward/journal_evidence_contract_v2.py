"""Strict, non-mutating validation for the independent Journal Evidence Contract V2.

V2 is an additive evidence envelope. It does not read, migrate, rewrite, or
reinterpret V1 journal rows and it grants no candidate, Paper, or execution
authority.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import json
import hashlib
import math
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
    "observed_at", "symbol", "timeframe", "source", "family", "candidate_evidence",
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
    "role", "preregistration_id", "preregistration_event_id",
    "preregistration_sha256", "assigned_at", "window_start", "window_end",
    "purge_gap_seconds", "assignment_sha256", "evaluation_mode",
    "evaluation_started_at", "oos_window_start",
}
PREREGISTRATION_REQUIRED = {
    "schema", "contract_version", "event_id", "event_type", "recorded_at",
    "preregistration_id", "preregistration", "preregistration_sha256",
}
PREREGISTRATION_PAYLOAD_REQUIRED = {
    "data_source", "execution_instrument", "families", "train_window",
    "oos_window", "purge_gap_seconds", "outcome_horizon_seconds",
    "entry_exit_semantics", "metrics",
}
NO_TRADE_REQUIRED = {
    "schema", "contract_version", "event_id", "event_type", "recorded_at",
    "observed_at", "symbol", "timeframe", "source", "mother_decision",
    "gate_evidence", "family_evaluations", "market_snapshot", "raw_inputs", "cost_evidence",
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
    for key in ("preregistration_id", "preregistration_event_id"):
        _text(item[key], f"{label}.{key}")
    for key in ("preregistration_sha256", "assignment_sha256"):
        _hash(item[key], f"{label}.{key}")
    assignment_payload = dict(item)
    assignment_digest = assignment_payload.pop("assignment_sha256")
    if canonical_record_sha256(assignment_payload) != assignment_digest:
        raise ValueError(f"{label}:ASSIGNMENT_DIGEST_MISMATCH")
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


# This writer-timestamped event anchors the split, roster, source manifest and cost model
# before the V2 writer accepts any Candidate or standalone Mother NO_TRADE record.
def validate_preregistration_record(record: Mapping[str, Any]) -> None:
    """Validate an immutable split/roster event before any Candidate or NO_TRADE."""
    item = _require_mapping(record, "PREREGISTRATION")
    _required(item, PREREGISTRATION_REQUIRED, "PREREGISTRATION")
    if item["schema"] != SCHEMA or item["contract_version"] != CONTRACT_VERSION:
        raise ValueError("PREREGISTRATION:SCHEMA_OR_VERSION_MISMATCH")
    if item["event_type"] != "PREREGISTRATION":
        raise ValueError("PREREGISTRATION:EVENT_TYPE_MISMATCH")
    _text(item["preregistration_id"], "PREREGISTRATION.preregistration_id")
    if item["event_id"] != f"preregistration-v2:{item['preregistration_id']}":
        raise ValueError("PREREGISTRATION:DETERMINISTIC_EVENT_ID_REQUIRED")
    recorded = _time(item["recorded_at"], "PREREGISTRATION.recorded_at")
    if recorded > datetime.now(timezone.utc) + timedelta(seconds=5):
        raise ValueError("PREREGISTRATION:RECORDED_AT_FUTURE")
    payload = _require_mapping(item["preregistration"], "preregistration")
    _required(payload, PREREGISTRATION_PAYLOAD_REQUIRED, "preregistration")

    data = _require_mapping(payload["data_source"], "preregistration.data_source")
    for key in ("venue", "product", "symbol", "source"):
        _text(data.get(key), f"preregistration.data_source.{key}")
    _hash(data.get("source_manifest_sha256"), "preregistration.data_source.source_manifest_sha256")
    timeframes = data.get("timeframes")
    if not isinstance(timeframes, list) or not timeframes or any(not isinstance(x, str) or not x.strip() for x in timeframes):
        raise ValueError("preregistration.data_source.timeframes:NONEMPTY_STRING_LIST_REQUIRED")

    execution = _require_mapping(payload["execution_instrument"], "preregistration.execution_instrument")
    for key in ("venue", "product", "symbol", "funding_treatment"):
        _text(execution.get(key), f"preregistration.execution_instrument.{key}")
    _required(
        execution,
        {
            "cost_status", "fee_schedule_sha256", "slippage_model_sha256",
            "fee_assumption_bps_per_side", "slippage_assumption_bps_per_side",
        },
        "preregistration.execution_instrument",
    )
    cost_status = execution["cost_status"]
    if cost_status not in _COST_STATES:
        raise ValueError("preregistration.execution_instrument.cost_status:INVALID")
    fee_hash = execution["fee_schedule_sha256"]
    slippage_hash = execution["slippage_model_sha256"]
    if cost_status == "VERIFIED":
        _hash(fee_hash, "preregistration.execution_instrument.fee_schedule_sha256")
        _hash(slippage_hash, "preregistration.execution_instrument.slippage_model_sha256")
    elif cost_status == "UNVERIFIED" and (fee_hash is not None or slippage_hash is not None):
        raise ValueError("preregistration.execution_instrument.UNVERIFIED_COST_HASH_MUST_NOT_BE_CLAIMED")
    elif cost_status == "NOT_APPLICABLE":
        _text(execution.get("not_applicable_reason"), "preregistration.execution_instrument.not_applicable_reason")
        if fee_hash is not None or slippage_hash is not None:
            raise ValueError("preregistration.execution_instrument.NOT_APPLICABLE_COST_HASH_MUST_NOT_BE_CLAIMED")
    for key in ("fee_assumption_bps_per_side", "slippage_assumption_bps_per_side"):
        value = execution.get(key)
        if value is None and cost_status in {"UNVERIFIED", "NOT_APPLICABLE"}:
            continue
        if (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(float(value)) or value < 0
        ):
            raise ValueError(f"preregistration.execution_instrument.{key}:INVALID")

    families = payload["families"]
    if not isinstance(families, list) or not families:
        raise ValueError("preregistration.families:NONEMPTY_LIST_REQUIRED")
    seen_families = set()
    for index, family_value in enumerate(families):
        family = _require_mapping(family_value, f"preregistration.families[{index}]")
        _required(family, {"family_id", "family_version", "variant_ids"}, f"preregistration.families[{index}]")
        for key in ("family_id", "family_version"):
            _text(family[key], f"preregistration.families[{index}].{key}")
        if family["family_id"] in seen_families:
            raise ValueError("preregistration.families:DUPLICATE_FAMILY_ID")
        seen_families.add(family["family_id"])
        variants = family["variant_ids"]
        if not isinstance(variants, list) or not variants or any(not isinstance(x, str) or not x.strip() for x in variants):
            raise ValueError(f"preregistration.families[{index}].variant_ids:NONEMPTY_STRING_LIST_REQUIRED")
        if len(variants) != len(set(variants)):
            raise ValueError("preregistration.families:DUPLICATE_VARIANT_ID")

    train = _require_mapping(payload["train_window"], "preregistration.train_window")
    oos = _require_mapping(payload["oos_window"], "preregistration.oos_window")
    _required(train, {"start", "end"}, "preregistration.train_window")
    _required(oos, {"start", "end"}, "preregistration.oos_window")
    train_start = _time(train["start"], "preregistration.train_window.start")
    train_end = _time(train["end"], "preregistration.train_window.end")
    oos_start = _time(oos["start"], "preregistration.oos_window.start")
    oos_end = _time(oos["end"], "preregistration.oos_window.end")
    if train_start >= train_end or oos_start >= oos_end:
        raise ValueError("PREREGISTRATION:WINDOW_BOUNDS_INVALID")
    purge = payload["purge_gap_seconds"]
    if isinstance(purge, bool) or not isinstance(purge, int) or purge < 0:
        raise ValueError("preregistration.purge_gap_seconds:INVALID")
    if recorded >= oos_start:
        raise ValueError("PREREGISTRATION:RECORDED_AFTER_OOS_START")
    if train_end + timedelta(seconds=purge) > oos_start:
        raise ValueError("PREREGISTRATION:TRAIN_OOS_PURGE_GAP_INVALID")
    horizon = payload["outcome_horizon_seconds"]
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        raise ValueError("preregistration.outcome_horizon_seconds:INVALID")
    _text(payload["entry_exit_semantics"], "preregistration.entry_exit_semantics")
    metrics = payload["metrics"]
    if not isinstance(metrics, list) or not metrics or any(not isinstance(x, str) or not x.strip() for x in metrics):
        raise ValueError("preregistration.metrics:NONEMPTY_STRING_LIST_REQUIRED")
    if canonical_record_sha256(payload) != item["preregistration_sha256"]:
        raise ValueError("PREREGISTRATION:PAYLOAD_DIGEST_MISMATCH")


def validate_candidate_record(record: Mapping[str, Any]) -> None:
    item = _require_mapping(record, "CANDIDATE")
    recorded, observed = _envelope(item, "CANDIDATE", CANDIDATE_REQUIRED)
    family = _require_mapping(item["family"], "family")
    _required(family, FAMILY_REQUIRED, "family")
    for key in FAMILY_REQUIRED:
        _text(family[key], f"family.{key}")
    candidate_evidence = _require_mapping(item["candidate_evidence"], "candidate_evidence")
    _required(
        candidate_evidence,
        {
            "event_id", "variant_id", "direction", "reference_price",
            "stop_loss", "take_profit", "rr", "entry_semantics",
            "confirmation", "risk", "regime_consensus", "strategy_family_route",
            "paper_candidate_generation_authorized", "decision_authority",
            "risk_gate_bypass", "execution_enabled", "orders_placed",
        },
        "candidate_evidence",
    )
    for key in ("event_id", "variant_id", "entry_semantics"):
        _text(candidate_evidence[key], f"candidate_evidence.{key}")
    if candidate_evidence["direction"] not in {"LONG", "SHORT"}:
        raise ValueError("candidate_evidence.direction:INVALID")
    if candidate_evidence["variant_id"] != family["variant_id"]:
        raise ValueError("candidate_evidence.VARIANT_ID_MISMATCH")
    for key in ("paper_candidate_generation_authorized",):
        if candidate_evidence[key] is not True:
            raise ValueError(f"candidate_evidence.{key}:MUST_BE_TRUE")
    for key in ("decision_authority", "risk_gate_bypass", "execution_enabled", "orders_placed"):
        if candidate_evidence[key] is not False:
            raise ValueError(f"candidate_evidence.{key}:MUST_BE_FALSE")
    for key in ("confirmation", "risk", "regime_consensus", "strategy_family_route"):
        _require_mapping(candidate_evidence[key], f"candidate_evidence.{key}")
    route = candidate_evidence["strategy_family_route"]
    if route.get("family_id") != family["family_id"] or route.get("family_version") != family["family_version"]:
        raise ValueError("candidate_evidence.ROUTE_FAMILY_IDENTITY_MISMATCH")
    if candidate_evidence.get("parent_family_id") not in (None, family["family_id"]):
        raise ValueError("candidate_evidence.PARENT_FAMILY_IDENTITY_MISMATCH")
    confirmation = candidate_evidence["confirmation"]
    risk = candidate_evidence["risk"]
    consensus = candidate_evidence["regime_consensus"]
    if confirmation.get("state") != f"CONFIRMED_{candidate_evidence['direction']}":
        raise ValueError("candidate_evidence.CONFIRMATION_NOT_CONFIRMED")
    if risk.get("state") != "RISK_APPROVED":
        raise ValueError("candidate_evidence.RISK_NOT_APPROVED")
    if consensus.get("status") != "ALIGNED":
        raise ValueError("candidate_evidence.REGIME_CONSENSUS_NOT_ALIGNED")
    if (
        route.get("paper_candidate_generation_authorized") is not True
        or route.get("candidate_generation_authorized") is not False
        or route.get("execution_enabled") is not False
        or route.get("orders_placed") is not False
    ):
        raise ValueError("candidate_evidence.ROUTE_AUTHORITY_BOUNDARY_INVALID")
    numeric = {}
    for key in ("reference_price", "stop_loss", "take_profit", "rr"):
        value = candidate_evidence[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0:
            raise ValueError(f"candidate_evidence.{key}:POSITIVE_FINITE_NUMBER_REQUIRED")
        numeric[key] = float(value)
    entry, stop, target = numeric["reference_price"], numeric["stop_loss"], numeric["take_profit"]
    if not ((stop < entry < target) if candidate_evidence["direction"] == "LONG" else (target < entry < stop)):
        raise ValueError("candidate_evidence.RISK_GEOMETRY_INVALID")
    expected_rr = abs(target - entry) / abs(entry - stop)
    if not math.isclose(numeric["rr"], expected_rr, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError("candidate_evidence.RR_GEOMETRY_MISMATCH")
    decision = _require_mapping(item["mother_decision"], "mother_decision")
    for key in ("decision_id", "decision_class", "decision_sha256", "evidence_snapshot"):
        if key not in decision:
            raise ValueError(f"mother_decision:MISSING_FIELDS:{key}")
    _text(decision["decision_id"], "mother_decision.decision_id")
    _hash(decision["decision_sha256"], "mother_decision.decision_sha256")
    _snapshot(decision["evidence_snapshot"], "mother_decision.evidence_snapshot", recorded)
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
    family_evaluations = _require_mapping(item["family_evaluations"], "family_evaluations")
    _required(
        family_evaluations,
        {"strategy_proposal", "paper_lane", "stage_attribution", "consensus", "evidence_snapshot"},
        "family_evaluations",
    )
    _require_mapping(family_evaluations["strategy_proposal"], "family_evaluations.strategy_proposal")
    _require_mapping(family_evaluations["paper_lane"], "family_evaluations.paper_lane")
    if not isinstance(family_evaluations["stage_attribution"], list):
        raise ValueError("family_evaluations.stage_attribution:MUST_BE_ARRAY")
    _require_mapping(family_evaluations["consensus"], "family_evaluations.consensus")
    _snapshot(family_evaluations["evidence_snapshot"], "family_evaluations.evidence_snapshot", recorded)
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
    for key in ("decision_id", "decision_class", "decision_sha256", "evidence_snapshot"):
        if key not in decision:
            raise ValueError(f"mother_decision:MISSING_FIELDS:{key}")
    _text(decision["decision_id"], "mother_decision.decision_id")
    _hash(decision["decision_sha256"], "mother_decision.decision_sha256")
    _snapshot(decision["evidence_snapshot"], "mother_decision.evidence_snapshot", recorded)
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
