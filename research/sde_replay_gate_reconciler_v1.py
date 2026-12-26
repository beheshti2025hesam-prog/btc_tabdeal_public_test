"""Pure, fail-closed reconciliation of source gate events to Journal v2 rows.

This module is deliberately isolated from adapters and Journal writers. It consumes
an explicit v1 evidence envelope and returns rows in memory; it never infers source
execution from final disposition and never writes or mutates a Journal.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Sequence

CONTRACT_ID = "hes.replay_gate_reconciliation.v1"
EVENT_TYPES = frozenset({
    "PREDICATE_EVALUATED", "BRANCH_DECIDED",
    "LOOP_BOUNDARY", "APPLICABILITY_DECIDED",
})
PREDICATE_RESULTS = frozenset({"PASS", "FAIL"})
CARDINALITIES = frozenset({"ONE", "MANY"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MANIFEST_FIELDS = {
    "schema", "adapter_id", "adapter_version", "manifest_version", "entries",
}
_ENTRY_FIELDS = {
    "check_id", "check_version", "source_function", "source_version",
    "trace_contract_version", "provenance_namespace", "cardinality",
    "branch_id", "conditional", "flow_order", "ordinal",
    "branch_controller", "loop_id", "loop_index_order",
    "applicability_controller",
}
_IDENTITY_FIELDS = {
    "provenance_namespace", "source_function", "check_id", "check_version",
}
_EVENT_BASE_FIELDS = {
    "event_type", "event_id", "occurrence_key", "decision_candle_id",
    "evaluation_ordinal", "source_event_ordinal", "source_event_time_s",
    "source_function", "source_version", "trace_contract_version",
    "input_evidence_sha256",
}


class ReplayGateReconciliationError(ValueError):
    """Raised when source evidence cannot be reconciled without inference."""


def _fail(condition: bool, code: str) -> None:
    if not condition:
        raise ReplayGateReconciliationError(code)


def _sha(value: Any) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _digest(value: Any) -> str:
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ReplayGateReconciliationError("RECONCILIATION_CANONICAL_JSON_INVALID") from exc
    return hashlib.sha256(raw).hexdigest()


def _identity(value: Any) -> tuple[str, str, str, str]:
    _fail(isinstance(value, Mapping), "RECONCILIATION_IDENTITY_INVALID")
    fields = (value.get("provenance_namespace"), value.get("source_function"),
              value.get("check_id"), value.get("check_version"))
    _fail(all(isinstance(x, str) and x and x.strip() == x for x in fields),
          "RECONCILIATION_IDENTITY_INVALID")
    return fields  # type: ignore[return-value]


def _event_base(event: Mapping[str, Any], envelope: Mapping[str, Any],
                previous_ordinal: int, previous_time: int) -> tuple[int, int]:
    _fail(event.get("occurrence_key") == envelope.get("occurrence_key"),
          "RECONCILIATION_EVENT_OCCURRENCE_MISMATCH")
    _fail(event.get("decision_candle_id") == envelope.get("decision_candle_id"),
          "RECONCILIATION_EVENT_CANDLE_MISMATCH")
    _fail(event.get("evaluation_ordinal") == envelope.get("evaluation_ordinal"),
          "RECONCILIATION_EVENT_EVALUATION_MISMATCH")
    ordinal, timestamp = event.get("source_event_ordinal"), event.get("source_event_time_s")
    _fail(type(ordinal) is int and ordinal > previous_ordinal,
          "RECONCILIATION_EVENT_ORDINAL_NOT_INCREASING")
    _fail(type(timestamp) is int and timestamp >= previous_time,
          "RECONCILIATION_EVENT_TIME_NOT_MONOTONIC")
    _fail(isinstance(event.get("event_id"), str) and event["event_id"],
          "RECONCILIATION_EVENT_ID_REQUIRED")
    _fail(_sha(event.get("input_evidence_sha256")),
          "RECONCILIATION_EVIDENCE_DIGEST_INVALID")
    _fail(isinstance(event.get("source_function"), str) and event["source_function"],
          "RECONCILIATION_SOURCE_FUNCTION_REQUIRED")
    _fail(isinstance(event.get("source_version"), str) and event["source_version"],
          "RECONCILIATION_SOURCE_VERSION_REQUIRED")
    _fail(isinstance(event.get("trace_contract_version"), str)
          and event["trace_contract_version"],
          "RECONCILIATION_TRACE_VERSION_REQUIRED")
    return ordinal, timestamp


def _strict_identity(value: Any) -> tuple[str, str, str, str]:
    _fail(isinstance(value, Mapping) and set(value) == _IDENTITY_FIELDS,
          "RECONCILIATION_IDENTITY_FIELDS_INVALID")
    return _identity(value)


def _branch_controller_specs(entry: Mapping[str, Any]) -> list[tuple[tuple[str, str, str, str], Mapping[str, Any]]]:
    controller = entry.get("branch_controller")
    if controller is None:
        return []
    if "provenance_namespace" in controller:
        _fail(set(controller) == _IDENTITY_FIELDS | {"result_to_selected"},
              "RECONCILIATION_BRANCH_CONTROLLER_FIELDS_INVALID")
        identity = _identity(controller)
        mapping = controller.get("result_to_selected")
        _fail(isinstance(mapping, Mapping)
              and set(mapping) == PREDICATE_RESULTS
              and all(type(value) is bool for value in mapping.values())
              and len(set(mapping.values())) == 2,
              "RECONCILIATION_BRANCH_RESULT_MAPPING_INVALID")
        return [(identity, mapping)]
    _fail(set(controller) == {"mode", "controllers"} and controller.get("mode") == "ALL",
          "RECONCILIATION_BRANCH_CONTROLLER_EXPRESSION_INVALID")
    controllers = controller.get("controllers")
    _fail(isinstance(controllers, list) and bool(controllers),
          "RECONCILIATION_BRANCH_CONTROLLERS_REQUIRED")
    result = []
    for item in controllers:
        _fail(isinstance(item, Mapping)
              and set(item) == {"identity", "result_to_selected"},
              "RECONCILIATION_BRANCH_CONTROLLER_ITEM_INVALID")
        identity = _strict_identity(item.get("identity"))
        mapping = item.get("result_to_selected")
        _fail(isinstance(mapping, Mapping)
              and set(mapping) == PREDICATE_RESULTS
              and all(type(value) is bool for value in mapping.values())
              and len(set(mapping.values())) == 2,
              "RECONCILIATION_BRANCH_RESULT_MAPPING_INVALID")
        result.append((identity, mapping))
    identities = [identity for identity, _ in result]
    _fail(len(identities) == len(set(identities)),
          "RECONCILIATION_BRANCH_CONTROLLER_DUPLICATE")
    return result


def _entry_key(entry: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        entry.get("provenance_namespace"), entry.get("source_function"),
        entry.get("check_id"), entry.get("check_version"),
    )

def _applicability_controller_specs(
    controller: Any,
) -> tuple[str, list[tuple[tuple[str, str, str, str], Mapping[str, Any]]]]:
    """Return a versioned ALL/ANY applicability expression.

    The legacy single-controller mapping remains readable for existing manifests.
    New manifests use {version: "v2", mode: "ALL"|"ANY", controllers: [...]}.
    """
    if isinstance(controller, Mapping) and "provenance_namespace" in controller:
        _fail(set(controller) == _IDENTITY_FIELDS | {"result_to_applicable"},
              "RECONCILIATION_APPLICABILITY_CONTROLLER_FIELDS_INVALID")
        identity = _identity(controller)
        mapping = controller.get("result_to_applicable")
        _fail(isinstance(mapping, Mapping)
              and set(mapping) == PREDICATE_RESULTS
              and all(type(value) is bool for value in mapping.values()),
              "RECONCILIATION_APPLICABILITY_RESULT_MAPPING_INVALID")
        return "LEGACY_SINGLE", [(identity, mapping)]

    _fail(isinstance(controller, Mapping)
          and set(controller) == {"version", "mode", "controllers"}
          and controller.get("version") == "v2"
          and controller.get("mode") in {"ALL", "ANY"},
          "RECONCILIATION_APPLICABILITY_EXPRESSION_INVALID")
    rows = controller.get("controllers")
    _fail(isinstance(rows, list) and len(rows) >= 2,
          "RECONCILIATION_APPLICABILITY_CONTROLLERS_REQUIRED")
    result = []
    for row in rows:
        _fail(isinstance(row, Mapping)
              and set(row) == {"identity", "result_to_applicable"},
              "RECONCILIATION_APPLICABILITY_CONTROLLER_ITEM_INVALID")
        identity = _strict_identity(row.get("identity"))
        mapping = row.get("result_to_applicable")
        _fail(isinstance(mapping, Mapping)
              and set(mapping) == PREDICATE_RESULTS
              and all(type(value) is bool for value in mapping.values())
              and len(set(mapping.values())) == 2,
              "RECONCILIATION_APPLICABILITY_RESULT_MAPPING_INVALID")
        result.append((identity, mapping))
    identities = [identity for identity, _ in result]
    _fail(len(identities) == len(set(identities)),
          "RECONCILIATION_APPLICABILITY_CONTROLLER_DUPLICATE")
    return str(controller["mode"]), result


def _validate_manifest(manifest: Mapping[str, Any]) -> dict[tuple[str, str, str, str], Mapping[str, Any]]:
    _fail(set(manifest) == _MANIFEST_FIELDS,
          "RECONCILIATION_MANIFEST_FIELDS_INVALID")
    _fail(manifest.get("schema") == "hes.replay_adapter_gate_manifest.v1",
          "RECONCILIATION_MANIFEST_SCHEMA_INVALID")
    _fail(isinstance(manifest.get("adapter_id"), str) and manifest["adapter_id"],
          "RECONCILIATION_ADAPTER_ID_REQUIRED")
    _fail(isinstance(manifest.get("adapter_version"), str) and manifest["adapter_version"],
          "RECONCILIATION_ADAPTER_VERSION_REQUIRED")
    _fail(isinstance(manifest.get("manifest_version"), str) and manifest["manifest_version"],
          "RECONCILIATION_MANIFEST_VERSION_REQUIRED")
    entries = manifest.get("entries")
    _fail(isinstance(entries, list) and bool(entries),
          "RECONCILIATION_MANIFEST_ENTRIES_REQUIRED")
    result: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
    for ordinal, entry in enumerate(entries):
        _fail(isinstance(entry, Mapping), "RECONCILIATION_MANIFEST_ENTRY_INVALID")
        _fail(set(entry).issubset(_ENTRY_FIELDS)
              and {"check_id", "check_version", "source_function", "source_version",
                   "trace_contract_version", "provenance_namespace", "cardinality",
                   "branch_id", "conditional", "flow_order", "ordinal"}.issubset(entry),
              "RECONCILIATION_MANIFEST_ENTRY_FIELDS_INVALID")
        expected_conditional = (
            entry.get("branch_id") != "ALWAYS"
            or entry.get("applicability_controller") is not None
        )
        _fail(type(entry.get("conditional")) is bool
              and entry["conditional"] is expected_conditional,
              "RECONCILIATION_MANIFEST_CONDITIONAL_MISMATCH")
        _fail(type(entry.get("flow_order")) is int,
              "RECONCILIATION_MANIFEST_FLOW_ORDER_INVALID")
        key = _entry_key(entry)
        _fail(all(isinstance(x, str) and x for x in key),
              "RECONCILIATION_MANIFEST_IDENTITY_INVALID")
        _fail(key not in result, "RECONCILIATION_MANIFEST_DUPLICATE_ENTRY")
        _fail(entry.get("ordinal") == ordinal,
              "RECONCILIATION_MANIFEST_ORDER_INVALID")
        _fail(entry.get("cardinality") in CARDINALITIES,
              "RECONCILIATION_CARDINALITY_INVALID")
        _fail(isinstance(entry.get("source_version"), str) and entry["source_version"],
              "RECONCILIATION_MANIFEST_SOURCE_VERSION_REQUIRED")
        _fail(isinstance(entry.get("trace_contract_version"), str)
              and entry["trace_contract_version"],
              "RECONCILIATION_MANIFEST_TRACE_VERSION_REQUIRED")
        branch = entry.get("branch_id")
        _fail(isinstance(branch, str) and branch,
              "RECONCILIATION_MANIFEST_BRANCH_REQUIRED")
        if branch == "ALWAYS":
            _fail(entry.get("branch_controller") is None,
                  "RECONCILIATION_UNCONDITIONAL_HAS_CONTROLLER")
        else:
            controller = entry.get("branch_controller")
            _fail(isinstance(controller, Mapping),
                  "RECONCILIATION_BRANCH_CONTROLLER_REQUIRED")
            _fail(bool(_branch_controller_specs(entry)),
                  "RECONCILIATION_BRANCH_CONTROLLER_REQUIRED")
        if entry["cardinality"] == "MANY":
            _fail(isinstance(entry.get("loop_id"), str) and entry["loop_id"],
                  "RECONCILIATION_MANY_LOOP_ID_REQUIRED")
            _fail(entry.get("loop_index_order") in {"ASCENDING", "DESCENDING", "SOURCE"},
                  "RECONCILIATION_LOOP_INDEX_ORDER_REQUIRED")
        else:
            _fail(entry.get("loop_id") is None,
                  "RECONCILIATION_ONE_MUST_NOT_DECLARE_LOOP")
        result[key] = entry
    for entry in result.values():
        for controller_identity, _ in _branch_controller_specs(entry):
            _fail(controller_identity in result,
                  "RECONCILIATION_BRANCH_CONTROLLER_NOT_IN_MANIFEST")
        applicability_controller = entry.get("applicability_controller")
        if applicability_controller is not None:
            _, controller_specs = _applicability_controller_specs(applicability_controller)
            for controller_identity, _ in controller_specs:
                _fail(controller_identity in result,
                      "RECONCILIATION_APPLICABILITY_CONTROLLER_NOT_IN_MANIFEST")
    return result


def reconcile_source_events(
    events: Sequence[Mapping[str, Any]], *,
    manifest: Mapping[str, Any],
    envelope: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate a complete source event stream and derive Journal gate rows.

    The caller must supply a source-complete event stream for one occurrence. Missing
    unconditional predicates, missing branch/loop witnesses, and ambiguous evidence
    are hard failures. No I/O, Journal append, or state mutation occurs here.
    """
    _fail(isinstance(manifest, Mapping), "RECONCILIATION_MANIFEST_INVALID")
    _fail(isinstance(envelope, Mapping), "RECONCILIATION_ENVELOPE_INVALID")
    _fail(envelope.get("reconciliation_contract") == CONTRACT_ID,
          "RECONCILIATION_CONTRACT_ID_INVALID")
    for field in ("occurrence_key", "decision_candle_id"):
        _fail(isinstance(envelope.get(field), str) and envelope[field],
              "RECONCILIATION_ENVELOPE_IDENTITY_REQUIRED")
    _fail(type(envelope.get("evaluation_ordinal")) is int
          and envelope["evaluation_ordinal"] >= 0,
          "RECONCILIATION_ENVELOPE_ORDINAL_INVALID")
    _fail(type(envelope.get("source_event_time_s")) is int
          and envelope["source_event_time_s"] >= 0,
          "RECONCILIATION_ENVELOPE_TIME_INVALID")
    _fail(envelope.get("adapter_id") == manifest.get("adapter_id")
          and envelope.get("adapter_version") == manifest.get("adapter_version"),
          "RECONCILIATION_ADAPTER_BINDING_MISMATCH")
    _fail(envelope.get("manifest_version") == manifest.get("manifest_version"),
          "RECONCILIATION_MANIFEST_VERSION_MISMATCH")
    manifest_sha = _digest(manifest)
    _fail(envelope.get("manifest_sha256") == manifest_sha,
          "RECONCILIATION_MANIFEST_DIGEST_MISMATCH")
    entries = _validate_manifest(manifest)
    _fail(isinstance(events, Sequence) and not isinstance(events, (str, bytes)),
          "RECONCILIATION_EVENTS_NOT_SEQUENCE")

    by_type: dict[str, list[Mapping[str, Any]]] = {kind: [] for kind in EVENT_TYPES}
    event_ids: set[str] = set()
    previous_ordinal, previous_time = -1, -1
    for event in events:
        _fail(isinstance(event, Mapping), "RECONCILIATION_EVENT_INVALID")
        kind = event.get("event_type")
        _fail(kind in EVENT_TYPES, "RECONCILIATION_EVENT_TYPE_INVALID")
        allowed_fields = {
            "PREDICATE_EVALUATED": _EVENT_BASE_FIELDS | {
                "provenance_namespace", "check_id", "check_version",
                "result", "reason_code", "loop_index",
            },
            "BRANCH_DECIDED": _EVENT_BASE_FIELDS | {
                "branch_id", "controller_identity", "controller_result",
                "controller_witnesses", "selected",
            },
            "LOOP_BOUNDARY": _EVENT_BASE_FIELDS | {
                "provenance_namespace", "source_function", "check_id",
                "check_version", "loop_id", "marker",
                "declared_iteration_count", "iteration_indexes",
            },
            "APPLICABILITY_DECIDED": _EVENT_BASE_FIELDS | {
                "provenance_namespace", "check_id", "check_version",
                "applicable", "controller_identity", "controller_result",
                "controller_witnesses",
            },
        }[kind]
        _fail(set(event).issubset(allowed_fields)
              and _EVENT_BASE_FIELDS.issubset(event),
              "RECONCILIATION_EVENT_FIELDS_INVALID")
        if kind == "LOOP_BOUNDARY":
            _fail(
                (event.get("marker") == "START"
                 and "declared_iteration_count" not in event
                 and "iteration_indexes" not in event)
                or (event.get("marker") == "END"
                    and {"declared_iteration_count", "iteration_indexes"}.issubset(event)),
                "RECONCILIATION_LOOP_BOUNDARY_FIELDS_INVALID",
            )
        ordinal, timestamp = _event_base(event, envelope, previous_ordinal, previous_time)
        previous_ordinal, previous_time = ordinal, timestamp
        _fail(event["event_id"] not in event_ids, "RECONCILIATION_EVENT_ID_DUPLICATE")
        event_ids.add(event["event_id"])
        by_type[kind].append(event)

    predicates: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for event in by_type["PREDICATE_EVALUATED"]:
        key = _identity(event)
        spec = entries.get(key)
        _fail(spec is not None, "RECONCILIATION_PREDICATE_NOT_IN_MANIFEST")
        _fail(event.get("source_function") == spec["source_function"]
              and event.get("source_version") == spec["source_version"]
              and event.get("trace_contract_version") == spec["trace_contract_version"],
              "RECONCILIATION_PREDICATE_SOURCE_BINDING_MISMATCH")
        _fail(event.get("result") in PREDICATE_RESULTS,
              "RECONCILIATION_PREDICATE_RESULT_INVALID")
        _fail((event.get("reason_code") is None) if event["result"] == "PASS"
              else bool(event.get("reason_code")),
              "RECONCILIATION_PREDICATE_REASON_INVALID")
        if spec["cardinality"] == "MANY":
            _fail(type(event.get("loop_index")) is int and event["loop_index"] >= 0,
                  "RECONCILIATION_LOOP_INDEX_REQUIRED")
        else:
            _fail("loop_index" not in event,
                  "RECONCILIATION_ONE_HAS_LOOP_INDEX")
        predicates.setdefault(key, []).append(event)

    branch_witnesses: dict[tuple[str, tuple[tuple[str, str, str, str], ...]], Mapping[str, Any]] = {}
    for event in by_type["BRANCH_DECIDED"]:
        branch_id = event.get("branch_id")
        _fail(isinstance(branch_id, str) and branch_id,
              "RECONCILIATION_BRANCH_ID_INVALID")
        if "controller_witnesses" in event:
            witness_rows = event["controller_witnesses"]
            _fail(isinstance(witness_rows, list) and bool(witness_rows)
                  and "controller_identity" not in event and "controller_result" not in event,
                  "RECONCILIATION_BRANCH_WITNESSES_INVALID")
            controller_keys = []
            controller_results = []
            for witness in witness_rows:
                _fail(isinstance(witness, Mapping) and set(witness) == {"identity", "result"},
                      "RECONCILIATION_BRANCH_WITNESS_ROW_INVALID")
                controller_keys.append(_strict_identity(witness["identity"]))
                controller_results.append(witness["result"])
        else:
            _fail("controller_identity" in event and "controller_result" in event,
                  "RECONCILIATION_BRANCH_CONTROLLER_WITNESS_REQUIRED")
            controller_keys = [_strict_identity(event["controller_identity"])]
            controller_results = [event["controller_result"]]
        matching = [
            spec for spec in entries.values()
            if spec["branch_id"] == branch_id
            and tuple(identity for identity, _ in _branch_controller_specs(spec))
                == tuple(controller_keys)
        ]
        _fail(bool(matching), "RECONCILIATION_BRANCH_NOT_IN_MANIFEST")
        mapping_signatures = {
            tuple(sorted(mapping.items()))
            for spec in matching
            for _, mapping in _branch_controller_specs(spec)
        }
        _fail(len(mapping_signatures) == 1,
              "RECONCILIATION_BRANCH_MAPPING_CONFLICT")
        witness_key = (branch_id, tuple(controller_keys))
        _fail(witness_key not in branch_witnesses,
              "RECONCILIATION_BRANCH_WITNESS_DUPLICATE")
        controller_specs = [entries.get(key) for key in controller_keys]
        _fail(all(spec is not None for spec in controller_specs),
              "RECONCILIATION_BRANCH_CONTROLLER_NOT_IN_MANIFEST")
        source_bindings = {
            (spec["source_function"], spec["source_version"], spec["trace_contract_version"])
            for spec in controller_specs
        }
        _fail(len(source_bindings) == 1,
              "RECONCILIATION_BRANCH_CONTROLLERS_SOURCE_MISMATCH")
        expected_source = next(iter(source_bindings))
        _fail((event.get("source_function"), event.get("source_version"),
               event.get("trace_contract_version")) == expected_source,
              "RECONCILIATION_BRANCH_SOURCE_BINDING_MISMATCH")
        mapped = []
        previous_controller_ordinal = -1
        controller_specs_for_branch = _branch_controller_specs(matching[0])
        for index, controller_key in enumerate(controller_keys):
            controller_rows = predicates.get(controller_key, [])
            _fail(len(controller_rows) == 1,
                  "RECONCILIATION_BRANCH_CONTROLLER_PREDICATE_REQUIRED")
            controller_row = controller_rows[0]
            _fail(previous_controller_ordinal < controller_row["source_event_ordinal"]
                  < event["source_event_ordinal"],
                  "RECONCILIATION_BRANCH_CONTROLLER_ORDER_INVALID")
            previous_controller_ordinal = controller_row["source_event_ordinal"]
            _fail(controller_results[index] == controller_row["result"],
                  "RECONCILIATION_BRANCH_CONTROLLER_RESULT_MISMATCH")
            controller_map = controller_specs_for_branch[index][1]
            mapped.append(controller_map.get(controller_row["result"]))
        selected = all(value is True for value in mapped)
        _fail(all(type(value) is bool for value in mapped),
              "RECONCILIATION_BRANCH_RESULT_MAPPING_INVALID")
        _fail(type(event.get("selected")) is bool and event["selected"] is selected,
              "RECONCILIATION_BRANCH_SELECTION_MISMATCH")
        branch_witnesses[witness_key] = event
    loop_boundaries: dict[str, dict[str, Mapping[str, Any]]] = {}
    for event in by_type["LOOP_BOUNDARY"]:
        key = _identity(event)
        spec = entries.get(key)
        _fail(spec is not None and spec["cardinality"] == "MANY",
              "RECONCILIATION_LOOP_NOT_IN_MANY_MANIFEST")
        loop_id, marker = event.get("loop_id"), event.get("marker")
        _fail(loop_id == spec["loop_id"] and marker in {"START", "END"},
              "RECONCILIATION_LOOP_ID_OR_MARKER_INVALID")
        _fail(event.get("source_function") == spec["source_function"]
              and event.get("source_version") == spec["source_version"]
              and event.get("trace_contract_version") == spec["trace_contract_version"],
              "RECONCILIATION_LOOP_SOURCE_BINDING_MISMATCH")
        pair = loop_boundaries.setdefault(key, {})
        _fail(marker not in pair, "RECONCILIATION_LOOP_BOUNDARY_DUPLICATE")
        pair[marker] = event

    applicability: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
    for event in by_type["APPLICABILITY_DECIDED"]:
        key = _identity(event)
        spec = entries.get(key)
        _fail(spec is not None and isinstance(spec.get("applicability_controller"), Mapping),
              "RECONCILIATION_APPLICABILITY_NOT_ALLOWED")
        _fail(key not in applicability and event.get("applicable") is False,
              "RECONCILIATION_APPLICABILITY_WITNESS_INVALID")
        controller = spec["applicability_controller"]
        _fail(event.get("source_function") == spec["source_function"]
              and event.get("source_version") == spec["source_version"]
              and event.get("trace_contract_version") == spec["trace_contract_version"],
              "RECONCILIATION_APPLICABILITY_SOURCE_BINDING_MISMATCH")
        mode, controller_specs = _applicability_controller_specs(controller)
        if mode == "LEGACY_SINGLE" or (
            mode == "ANY"
            and "controller_identity" in event
            and "controller_result" in event
            and "controller_witnesses" not in event
        ):
            observed = [(_strict_identity(event.get("controller_identity")),
                         event.get("controller_result"))]
            if mode == "ANY":
                _fail(observed[0][0] in {identity for identity, _ in controller_specs},
                      "RECONCILIATION_APPLICABILITY_CONTROLLER_MISMATCH")
                controller_specs = [
                    spec for spec in controller_specs if spec[0] == observed[0][0]
                ]
        else:
            witnesses = event.get("controller_witnesses")
            expected_witness_count = len(controller_specs) if mode == "ALL" else 1
            _fail(isinstance(witnesses, list)
                  and len(witnesses) == expected_witness_count
                  and "controller_identity" not in event
                  and "controller_result" not in event,
                  "RECONCILIATION_APPLICABILITY_WITNESSES_INVALID")
            observed = []
            for witness in witnesses:
                _fail(isinstance(witness, Mapping)
                      and set(witness) == {"identity", "result"},
                      "RECONCILIATION_APPLICABILITY_WITNESS_ROW_INVALID")
                observed.append((_strict_identity(witness["identity"]), witness["result"]))
            if mode == "ALL":
                _fail(tuple(identity for identity, _ in observed)
                      == tuple(identity for identity, _ in controller_specs),
                      "RECONCILIATION_APPLICABILITY_CONTROLLER_MISMATCH")
            else:
                _fail(observed[0][0] in {identity for identity, _ in controller_specs},
                      "RECONCILIATION_APPLICABILITY_CONTROLLER_MISMATCH")
                controller_specs = [
                    spec for spec in controller_specs if spec[0] == observed[0][0]
                ]
        applicable_values = []
        for (identity, mapping), (observed_identity, observed_result) in zip(controller_specs, observed):
            _fail(identity == observed_identity,
                  "RECONCILIATION_APPLICABILITY_CONTROLLER_MISMATCH")
            controller_rows = predicates.get(identity, [])
            _fail(len(controller_rows) == 1
                  and controller_rows[0]["source_event_ordinal"] < event["source_event_ordinal"],
                  "RECONCILIATION_APPLICABILITY_CONTROLLER_PREDICATE_REQUIRED")
            _fail(observed_result == controller_rows[0]["result"]
                  and observed_result in mapping,
                  "RECONCILIATION_APPLICABILITY_CONTROLLER_RESULT_MISMATCH")
            applicable_values.append(mapping[observed_result])
        combined_applicable = (all(applicable_values) if mode in {"ALL", "LEGACY_SINGLE"}
                               else any(applicable_values))
        _fail(event.get("applicable") is combined_applicable
              and combined_applicable is False,
              "RECONCILIATION_APPLICABILITY_CONTROLLER_RESULT_MISMATCH")
        _fail(_sha(event.get("input_evidence_sha256")),
              "RECONCILIATION_APPLICABILITY_EVIDENCE_INVALID")
        applicability[key] = event

    previous_flow_order = -1
    for event in events:
        kind = event["event_type"]
        if kind == "BRANCH_DECIDED":
            if "controller_witnesses" in event:
                controller_keys = tuple(
                    _strict_identity(row["identity"])
                    for row in event["controller_witnesses"]
                )
            else:
                controller_keys = (_strict_identity(event["controller_identity"]),)
            matching = [
                spec for spec in entries.values()
                if spec["branch_id"] == event["branch_id"]
                and tuple(identity for identity, _ in _branch_controller_specs(spec))
                    == controller_keys
            ]
            _fail(bool(matching), "RECONCILIATION_BRANCH_FLOW_ENTRY_MISSING")
            # Branch witnesses have no standalone predicate flow slot: the
            # source emits them after their controllers and sometimes after
            # additional adapter checks. Preserve that observed position while
            # still requiring every declared controller to precede the witness.
            flow_order = max(
                previous_flow_order,
                max(entries[identity]["flow_order"] for identity in controller_keys),
            )
        else:
            spec = entries.get(_identity(event))
            _fail(spec is not None, "RECONCILIATION_EVENT_FLOW_ENTRY_MISSING")
            flow_order = spec["flow_order"]
        _fail(type(flow_order) is int and flow_order >= previous_flow_order,
              f"RECONCILIATION_SOURCE_FLOW_ORDER_REGRESSION:{previous_flow_order}->{flow_order}:{kind}:{event.get('branch_id', event.get('check_id', 'UNKNOWN'))}")
        previous_flow_order = flow_order

    output: list[dict[str, Any]] = []
    for key, spec in sorted(entries.items(), key=lambda item: item[1]["ordinal"]):
        rows = predicates.get(key, [])
        branch_id = spec["branch_id"]
        controller_keys = tuple(identity for identity, _ in _branch_controller_specs(spec))
        branch = (
            branch_witnesses.get((branch_id, controller_keys))
            if branch_id != "ALWAYS" else None
        )
        if branch_id != "ALWAYS" and key not in applicability:
            _fail(branch is not None, "RECONCILIATION_BRANCH_WITNESS_MISSING")
        if spec["cardinality"] == "ONE":
            _fail(len(rows) <= 1, "RECONCILIATION_ONE_DUPLICATED")
            if rows:
                _fail(key not in applicability,
                      "RECONCILIATION_APPLICABILITY_CONFLICTS_WITH_PREDICATE")
                _fail(branch is None or branch["selected"] is True,
                      "RECONCILIATION_PREDICATE_ON_UNSELECTED_BRANCH")
                if branch is not None:
                    _fail(branch["source_event_ordinal"] < rows[0]["source_event_ordinal"],
                          "RECONCILIATION_BRANCH_WITNESS_CHRONOLOGY_INVALID")
                event = rows[0]
                output.append(_journal_row(spec, event, "PASS" if event["result"] == "PASS" else "FAIL"))
            elif key in applicability:
                witness = applicability[key]
                output.append(_proof_row(spec, witness, "NOT_APPLICABLE", "applicability_witness_ref"))
            else:
                _fail(branch is not None and branch["selected"] is False,
                      f"RECONCILIATION_ONE_ABSENCE_UNPROVEN:{spec['check_id']}")
                output.append(_proof_row(spec, branch, "NOT_EVALUATED", "branch_witness_ref"))
        else:
            if key in applicability:
                _fail(not rows and key not in loop_boundaries,
                      "RECONCILIATION_APPLICABILITY_CONFLICTS_WITH_LOOP")
                witness = applicability[key]
                output.append(_proof_row(spec, witness, "NOT_APPLICABLE", "applicability_witness_ref"))
                continue
            if branch is not None and branch["selected"] is False:
                _fail(not rows, "RECONCILIATION_LOOP_ROWS_ON_UNSELECTED_BRANCH")
                _fail(key not in loop_boundaries,
                      "RECONCILIATION_LOOP_BOUNDARY_ON_UNSELECTED_BRANCH")
                output.append(_proof_row(spec, branch, "NOT_EVALUATED", "branch_witness_ref"))
                continue
            pair = loop_boundaries.get(key, {})
            _fail(set(pair) == {"START", "END"},
                  "RECONCILIATION_MANY_LOOP_BOUNDARY_INCOMPLETE")
            start, end = pair["START"], pair["END"]
            _fail(start["source_event_ordinal"] < end["source_event_ordinal"],
                  "RECONCILIATION_LOOP_BOUNDARY_CHRONOLOGY_INVALID")
            count, indexes = end.get("declared_iteration_count"), end.get("iteration_indexes")
            _fail(type(count) is int and count >= 0 and isinstance(indexes, list),
                  "RECONCILIATION_LOOP_DECLARATION_INVALID")
            _fail(count == len(rows) == len(indexes),
                  "RECONCILIATION_LOOP_COUNT_MISMATCH")
            actual_indexes = [row.get("loop_index") for row in rows]
            _fail(actual_indexes == indexes,
                  "RECONCILIATION_LOOP_INDEX_COVERAGE_MISMATCH")
            _fail(all(type(i) is int and i >= 0 for i in actual_indexes)
                  and len(actual_indexes) == len(set(actual_indexes)),
                  "RECONCILIATION_LOOP_INDEX_INVALID")
            order = spec["loop_index_order"]
            if order == "ASCENDING":
                _fail(actual_indexes == sorted(actual_indexes), "RECONCILIATION_LOOP_INDEX_ORDER_INVALID")
            elif order == "DESCENDING":
                _fail(actual_indexes == sorted(actual_indexes, reverse=True),
                      "RECONCILIATION_LOOP_INDEX_ORDER_INVALID")
            if rows:
                _fail(branch is None or branch["selected"] is True,
                      "RECONCILIATION_LOOP_ROWS_ON_UNSELECTED_BRANCH")
                for event in rows:
                    _fail(start["source_event_ordinal"] < event["source_event_ordinal"]
                          < end["source_event_ordinal"],
                          "RECONCILIATION_LOOP_EVENT_OUTSIDE_BOUNDARY")
                    output.append(_journal_row(spec, event,
                                               "PASS" if event["result"] == "PASS" else "FAIL"))
            else:
                output.append(_proof_row(spec, end, "NOT_EVALUATED", "loop_boundary_ref"))
    return {
        "valid": True,
        "contract": CONTRACT_ID,
        "manifest_sha256": manifest_sha,
        "occurrence_key": envelope["occurrence_key"],
        "journal_gate_rows": output,
        "source_event_count": len(events),
        "source_event_ids": [event["event_id"] for event in events],
        "scope": "SOURCE_EVENT_TO_JOURNAL_GATE_RECONCILIATION_ONLY",
        "not_certified": [
            "Journal hash-chain integrity or append operation",
            "Mother/Confirmation/News/Risk authority",
            "semantic correctness of predicate outcomes",
            "cost validity, outcome validity, or statistical eligibility",
        ],
    }


def _journal_row(spec: Mapping[str, Any], event: Mapping[str, Any], status: str) -> dict[str, Any]:
    row = {
        "check_id": spec["check_id"],
        "check_version": spec["check_version"],
        "ordinal": spec["ordinal"],
        "provenance_namespace": spec["provenance_namespace"],
        "status": status,
        "source_event_time_s": event["source_event_time_s"],
        "source_evaluation_ordinal": event["source_event_ordinal"],
        "source_trace_ref": event["event_id"],
        "input_evidence_sha256": event["input_evidence_sha256"],
        "not_evaluated_reason": None,
        "not_applicable_reason": None,
    }
    if spec["cardinality"] == "MANY":
        row["source_loop_index"] = event["loop_index"]
    return row


def _proof_row(spec: Mapping[str, Any], event: Mapping[str, Any],
               status: str, proof_field: str) -> dict[str, Any]:
    row = {
        "check_id": spec["check_id"],
        "check_version": spec["check_version"],
        "ordinal": spec["ordinal"],
        "provenance_namespace": spec["provenance_namespace"],
        "status": status,
        "source_event_time_s": event["source_event_time_s"],
        "source_evaluation_ordinal": event["source_event_ordinal"],
        "source_trace_ref": event["event_id"],
        "input_evidence_sha256": event["input_evidence_sha256"],
        "not_evaluated_reason": "SOURCE_PROOF_BACKED_ABSENCE" if status == "NOT_EVALUATED" else None,
        "not_applicable_reason": "SOURCE_APPLICABILITY_WITNESS" if status == "NOT_APPLICABLE" else None,
        proof_field: event["event_id"],
    }
    return row
