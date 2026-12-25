"""Evaluation-scoped source event ordering and canonical trace normalization.

The list subclass allocates a single ordinal at the exact append/emission point.
Separate predicate/control sinks can share one SourceEventOrder instance.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence


class SourceEventOrder:
    def __init__(self, start: int = 0) -> None:
        if type(start) is not int or start < 0:
            raise ValueError("SOURCE_EVENT_ORDER_START_INVALID")
        self.next_ordinal = start

    def allocate(self, row: Mapping[str, Any]) -> dict[str, Any]:
        timestamp = row.get("evaluated_at")
        if type(timestamp) is not int or timestamp < 0:
            raise ValueError("SOURCE_EVENT_TIME_REQUIRED")
        if "source_event_ordinal" in row or "source_event_time_s" in row:
            raise ValueError("SOURCE_EVENT_ORDER_ALREADY_ASSIGNED")
        result = dict(row)
        result["source_event_ordinal"] = self.next_ordinal
        result["source_event_time_s"] = timestamp
        self.next_ordinal += 1
        return result


class SourceEventOrderList(list):
    """List-compatible trace sink; shared order object interleaves separate sinks."""

    def __init__(self, rows=(), *, order: SourceEventOrder | None = None,
                 order_by_key: dict[Any, SourceEventOrder] | None = None,
                 key_field: str = "decision_index") -> None:
        list.__init__(self, rows)
        if (order is None) == (order_by_key is None):
            raise ValueError("SOURCE_EVENT_ORDER_MODE_INVALID")
        self._order = order
        self._order_by_key = order_by_key
        self._key_field = key_field

    def append(self, row: Mapping[str, Any]) -> None:
        if not isinstance(row, Mapping):
            raise TypeError("SOURCE_TRACE_ROW_INVALID")
        order = self._order
        if self._order_by_key is not None:
            key = row.get(self._key_field)
            if type(key) is not int or key < 0:
                raise ValueError("SOURCE_EVENT_ORDER_KEY_REQUIRED")
            order = self._order_by_key.setdefault(key, SourceEventOrder())
        assert order is not None
        list.append(self, order.allocate(row))


def _sha(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def normalize_source_trace_events(
    predicate_trace: Sequence[Mapping[str, Any]],
    control_trace: Sequence[Mapping[str, Any]],
    *,
    occurrence_key: str,
    decision_candle_id: str,
    evaluation_ordinal: int,
) -> list[dict[str, Any]]:
    """Normalize actual emitted rows; never infer or repair missing order/identity."""
    if not isinstance(occurrence_key, str) or not occurrence_key:
        raise ValueError("SOURCE_EVENT_OCCURRENCE_KEY_REQUIRED")
    if not isinstance(decision_candle_id, str) or not decision_candle_id:
        raise ValueError("SOURCE_EVENT_CANDLE_ID_REQUIRED")
    if type(evaluation_ordinal) is not int or evaluation_ordinal < 0:
        raise ValueError("SOURCE_EVENT_EVALUATION_ORDINAL_INVALID")
    observations = []
    for row in (*predicate_trace, *control_trace):
        if not isinstance(row, Mapping):
            raise ValueError("SOURCE_EVENT_TRACE_ROW_INVALID")
        observations.append(row)
    observations.sort(key=lambda row: row.get("source_event_ordinal", -1))
    result: list[dict[str, Any]] = []
    previous_ordinal, previous_time = -1, -1
    seen_ids: set[str] = set()
    for row in observations:
        ordinal = row.get("source_event_ordinal")
        timestamp = row.get("source_event_time_s")
        if type(ordinal) is not int or ordinal <= previous_ordinal:
            raise ValueError("SOURCE_EVENT_ORDINAL_NOT_STRICTLY_INCREASING")
        if type(timestamp) is not int or timestamp < previous_time:
            raise ValueError("SOURCE_EVENT_TIME_NOT_MONOTONIC")
        previous_ordinal, previous_time = ordinal, timestamp
        kind = row.get("event_type")
        if kind == "BRANCH_DECIDED":
            event = {
                "event_type": kind,
                "branch_id": row.get("branch_id"),
                "selected": row.get("selected"),
            }
            if "controller_witnesses" in row:
                witnesses = row.get("controller_witnesses")
                if not isinstance(witnesses, list) or not witnesses:
                    raise ValueError("SOURCE_EVENT_BRANCH_WITNESSES_INVALID")
                normalized_witnesses = []
                for witness in witnesses:
                    if not isinstance(witness, Mapping) or set(witness) != {"identity", "result"}:
                        raise ValueError("SOURCE_EVENT_BRANCH_WITNESS_ROW_INVALID")
                    identity = witness.get("identity")
                    if (not isinstance(identity, Mapping) or set(identity) != {
                        "provenance_namespace", "source_function", "check_id", "check_version"
                    } or witness.get("result") not in {"PASS", "FAIL"}):
                        raise ValueError("SOURCE_EVENT_BRANCH_WITNESS_INVALID")
                    normalized_witnesses.append({"identity": dict(identity), "result": witness["result"]})
                event["controller_witnesses"] = normalized_witnesses
                if "controller_identity" in row or "controller_result" in row:
                    raise ValueError("SOURCE_EVENT_BRANCH_WITNESS_SHAPE_CONFLICT")
            else:
                event["controller_identity"] = dict(row.get("controller_identity") or {})
                event["controller_result"] = row.get("controller_result")
        elif kind == "LOOP_BOUNDARY":
            event = {
                "event_type": kind,
                "provenance_namespace": row.get("provenance_namespace"),
                "check_id": row.get("check_id"),
                "check_version": row.get("check_version"),
                "loop_id": row.get("loop_id"),
                "marker": row.get("marker"),
            }
            if row.get("marker") == "END":
                event["declared_iteration_count"] = row.get("declared_iteration_count")
                event["iteration_indexes"] = list(row.get("iteration_indexes") or [])
        elif kind == "APPLICABILITY_DECIDED":
            controller_identity = row.get("controller_identity")
            if (not isinstance(controller_identity, Mapping)
                    or set(controller_identity) != {
                        "provenance_namespace", "source_function", "check_id", "check_version"
                    }):
                raise ValueError("SOURCE_EVENT_APPLICABILITY_CONTROLLER_INVALID")
            if row.get("applicable") is not False:
                raise ValueError("SOURCE_EVENT_APPLICABILITY_DECISION_INVALID")
            if row.get("controller_result") not in {"PASS", "FAIL"}:
                raise ValueError("SOURCE_EVENT_APPLICABILITY_RESULT_INVALID")
            event = {
                "event_type": kind,
                "provenance_namespace": row.get("provenance_namespace", row.get("provenance")),
                "check_id": row.get("check_id", row.get("gate_id")),
                "check_version": row.get("check_version", "v1"),
                "applicable": False,
                "controller_identity": dict(controller_identity),
                "controller_result": row.get("controller_result"),
            }
        else:
            if kind not in (None, "PREDICATE_EVALUATED"):
                raise ValueError("SOURCE_EVENT_TYPE_UNSUPPORTED")
            provenance = row.get("provenance", row.get("provenance_namespace"))
            check_id = row.get("check_id", row.get("gate_id"))
            result_value = row.get("result")
            if result_value is None and type(row.get("passed")) is bool:
                result_value = "PASS" if row["passed"] else "FAIL"
            event = {
                "event_type": "PREDICATE_EVALUATED",
                "provenance_namespace": provenance,
                "check_id": check_id,
                "check_version": row.get("check_version", "v1"),
                "result": result_value,
                "reason_code": row.get("reason_code"),
            }
            loop_index = row.get("evaluation_index")
            if loop_index is None:
                loop_index = row.get("loop_index")
            if loop_index is not None:
                event["loop_index"] = loop_index
        source_function = row.get("source_function")
        source_version = row.get("source_version")
        trace_version = row.get("trace_contract_version", row.get("trace_version"))
        evidence_sha = row.get("input_evidence_sha256")
        if not all(isinstance(value, str) and value for value in
                   (source_function, source_version, trace_version, evidence_sha)):
            raise ValueError("SOURCE_EVENT_PROVENANCE_INCOMPLETE")
        event.update({
            "occurrence_key": occurrence_key,
            "decision_candle_id": decision_candle_id,
            "evaluation_ordinal": evaluation_ordinal,
            "source_event_ordinal": ordinal,
            "source_event_time_s": timestamp,
            "source_function": source_function,
            "source_version": source_version,
            "trace_contract_version": trace_version,
            "input_evidence_sha256": evidence_sha,
        })
        event["event_id"] = _sha(event)[:24]
        if event["event_id"] in seen_ids:
            raise ValueError("SOURCE_EVENT_ID_DUPLICATE")
        seen_ids.add(event["event_id"])
        result.append(event)
    return result
