"""Frozen source-predicate inventories for the two existing replay adapters.

Entries are ordinally frozen in source-flow order; MANY preserves every loop evaluation.
This module is a manifest/reconciliation contract only. It does not write Journals,
infer skipped gates, grant semantic approval, or create Mother/Risk evidence.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, Sequence

MANIFEST_SCHEMA = "hes.replay_adapter_gate_manifest.v1"
TRACE_RESULT_VALUES = frozenset({"PASS", "FAIL", "NOT_EVALUATED"})


def _entry(check_id: str, source_function: str, source_version: str,
           trace_contract_version: str, provenance_namespace: str, *,
           cardinality: str = "ONE", branch_id: str = "ALWAYS",
           loop_id: str | None = None, loop_index_order: str | None = None,
           branch_controller: Mapping[str, Any] | None = None,
           applicability_controller: Mapping[str, Any] | None = None,
           flow_order: int) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "check_version": "v1",
        "source_function": source_function,
        "source_version": source_version,
        "trace_contract_version": trace_contract_version,
        "provenance_namespace": provenance_namespace,
        "cardinality": cardinality,
        "branch_id": branch_id,
        "conditional": branch_id != "ALWAYS" or applicability_controller is not None,
        "flow_order": flow_order,
        **({"branch_controller": dict(branch_controller)} if branch_controller is not None else {}),
        **({"applicability_controller": dict(applicability_controller)} if applicability_controller is not None else {}),
        **({"loop_id": loop_id, "loop_index_order": loop_index_order}
           if cardinality == "MANY" else {}),
    }


_RANGE_ENGINE = "evaluate_range_strategy"
_RANGE_ENGINE_VERSION = "hes-range-mean-reversion-v2.0.0-research"
_RANGE_ENGINE_TRACE = "RANGE-ENGINE-PREDICATE-TRACE-v1"
_RANGE_ADAPTER = "build_blackbox_range_v2_adapter"
_RANGE_ADAPTER_VERSION = "blackbox_range_v2"
_RANGE_ADAPTER_TRACE = "RANGE-ADAPTER-PREDICATE-TRACE-v1"
_RANGE_DIAGNOSTIC = "diagnose_range_candidate"
_RANGE_DIAGNOSTIC_VERSION = "hes-range-multi-failure-diagnostics-v1.1.0"
_RANGE_DIAGNOSTIC_TRACE = "RANGE-DIAGNOSTIC-PREDICATE-TRACE-v1"
_LOCAL = "STRATEGY_LOCAL_CHECK"
_ADAPTER = "ADAPTER_EXECUTION_CHECK"

RANGE_V2_GATE_MANIFEST = {
    "schema": MANIFEST_SCHEMA,
    "adapter_id": "blackbox_range_v2",
    "adapter_version": _RANGE_ADAPTER_VERSION,
    "manifest_version": "RANGE-GATE-MANIFEST-v2",
    "entries": [
        _entry("INPUT_SCOPE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=100),
        _entry("OBSERVATION_TIME_AWARE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=110),
        _entry("COST_MODEL_PRESENT", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=120),
        _entry("SERIES_15M_VALID", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=130),
        _entry("SERIES_1H_VALID", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=140),
        _entry("SERIES_4H_VALID", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=150),
        _entry("OBSERVATION_BOUND_TO_LAST_15M_CLOSE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=160),
        _entry("CORE_RANGE_FEATURES_AVAILABLE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=170),
        _entry("RANGE_WIDTH_BOUNDS", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=180),
        _entry("RANGE_PERSISTENCE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=190),
        _entry("TWO_SIDED_BOUNDARY_TOUCHES", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=200),
        _entry("BOUNDARY_TOUCH_PERSISTENCE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=210),
        _entry("RANGE_CLASSIFIER", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=220),
        _entry("TREND_STRENGTH", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=230),
        _entry("HTF_DIRECTIONAL_PRESSURE", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=240),
        _entry("UNAMBIGUOUS_SWEEP_RECLAIM", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL, flow_order=250),
        _entry("LONG_SETUP_SELECTED", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               branch_id="UNAMBIGUOUS_SWEEP_RECLAIM_PASSED",
               branch_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}}, flow_order=260),
        _entry("SHORT_SETUP_SELECTED", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               branch_id="UNAMBIGUOUS_SWEEP_RECLAIM_PASSED",
               branch_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}}, flow_order=261),
        _entry("LONG_RANGE_GEOMETRY", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               branch_id="LONG_SETUP_SELECTED",
               branch_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"LONG_SETUP_SELECTED","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}},
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=270),
        _entry("SHORT_RANGE_GEOMETRY", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               branch_id="SHORT_SETUP_SELECTED",
               branch_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"SHORT_SETUP_SELECTED","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}},
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=270),
        _entry("POSITIVE_PRICE_AND_NONNEGATIVE_COST", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=270),
        _entry("FINITE_COST_ADJUSTED_GEOMETRY", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=280),
        _entry("COST_ADJUSTED_NET_RR_FLOOR", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=290),
        _entry("RESEARCH_CANDIDATE_FINALIZED", _RANGE_ENGINE, _RANGE_ENGINE_VERSION, _RANGE_ENGINE_TRACE, _LOCAL,
               applicability_controller={"provenance_namespace":_LOCAL,"source_function":_RANGE_ENGINE,
                   "check_id":"UNAMBIGUOUS_SWEEP_RECLAIM","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=300),

        _entry("DIAG_CANDIDATE_TYPE_VALID", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=400),
        _entry("DIAG_FEATURES_AND_WINDOW_AVAILABLE", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=410),
        _entry("DIAG_CLOSED_15M_WINDOW_VALID", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=420),
        _entry("DIAG_ATR_VALID", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=430),
        _entry("DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=440),
        _entry("DIAG_RANGE_WIDTH", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=450),
        _entry("DIAG_RANGE_PERSISTENCE", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=460),
        _entry("DIAG_TWO_SIDED_BOUNDARY_INTERACTION", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=470),
        _entry("DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=480),
        _entry("DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_DIAGNOSTIC,
                   "check_id":"DIAG_LOWER_TOUCH_COUNT_AT_LEAST_TWO","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=481),
        _entry("DIAG_UPPER_TOUCH_COUNT_AT_LEAST_TWO", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=490),
        _entry("DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_DIAGNOSTIC,
                   "check_id":"DIAG_UPPER_TOUCH_COUNT_AT_LEAST_TWO","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=491),
        _entry("DIAG_BOUNDARY_TOUCH_PERSISTENCE", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=500),
        _entry("DIAG_RANGE_CLASSIFIER", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=510),
        _entry("DIAG_TREND_STRENGTH", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=520),
        _entry("DIAG_HIGHER_TIMEFRAME_DIRECTIONAL_PRESSURE", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=530),
        _entry("DIAG_BOUNDARY_SWEEP_RECLAIM_REVERSAL", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=540),
        _entry("DIAG_LONG_SETUP_SELECTED", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=545),
        _entry("DIAG_SHORT_SETUP_SELECTED", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=546),
        _entry("DIAG_LONG_ENTRY_STOP_TARGET_GEOMETRY", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER,
               branch_id="LONG_SETUP_SELECTED",
               branch_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_DIAGNOSTIC,
                   "check_id":"DIAG_LONG_SETUP_SELECTED","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}}, flow_order=550),
        _entry("DIAG_SHORT_ENTRY_STOP_TARGET_GEOMETRY", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER,
               branch_id="SHORT_SETUP_SELECTED",
               branch_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_DIAGNOSTIC,
                   "check_id":"DIAG_SHORT_SETUP_SELECTED","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}}, flow_order=560),
        _entry("DIAG_NET_RR_AVAILABLE", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=570),
        _entry("DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_DIAGNOSTIC,
                   "check_id":"DIAG_NET_RR_AVAILABLE","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=571),
        _entry("DIAG_ENGINE_FIRST_FAILURE_PARITY", _RANGE_DIAGNOSTIC, _RANGE_DIAGNOSTIC_VERSION, _RANGE_DIAGNOSTIC_TRACE, _ADAPTER, flow_order=580),
        _entry("CAUSAL_MULTITIMEFRAME_WARMUP", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER, flow_order=0),
        _entry("RANGE_DIAGNOSTIC_COMPLETE", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER, flow_order=600),
        _entry("RANGE_REGIME_CLASSIFICATION", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER,
               branch_id="DIAGNOSTIC_COMPLETE",
               branch_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_ADAPTER,
                   "check_id":"RANGE_DIAGNOSTIC_COMPLETE","check_version":"v1",
                   "result_to_selected":{"PASS":True,"FAIL":False}}, flow_order=605),
        _entry("DISCOVERED_MOTIF_MATCH", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER, flow_order=610),
        _entry("ENGINE_RESEARCH_CANDIDATE", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER, flow_order=620),
        _entry("SPOT_LONG_DIRECTION_AUTHORIZED", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_ADAPTER,
                   "check_id":"ENGINE_RESEARCH_CANDIDATE","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=630),
        _entry("NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_ADAPTER,
                   "check_id":"ENGINE_RESEARCH_CANDIDATE","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=640),
        _entry("ADAPTER_OVERLAP_LOCK_CLEAR", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_ADAPTER,
                   "check_id":"ENGINE_RESEARCH_CANDIDATE","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=650),
        _entry("NEXT_OPEN_LONG_GEOMETRY_VALID", _RANGE_ADAPTER, _RANGE_ADAPTER_VERSION, _RANGE_ADAPTER_TRACE, _ADAPTER,
               applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_RANGE_ADAPTER,
                   "check_id":"ENGINE_RESEARCH_CANDIDATE","check_version":"v1",
                   "result_to_applicable":{"PASS":True,"FAIL":False}}, flow_order=660),
    ],
}

# Diagnostic early exits are alternative, source-proven reasons that later
# diagnostic checks were not applicable. A single observed failed controller
# selects exactly one path from this versioned ANY expression.
_EARLY_DIAGNOSTIC_CONTROLLER_ROWS = (
    ("DIAG_CANDIDATE_TYPE_VALID", 400),
    ("DIAG_FEATURES_AND_WINDOW_AVAILABLE", 410),
    ("DIAG_CLOSED_15M_WINDOW_VALID", 420),
    ("DIAG_ATR_VALID", 430),
    ("DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW", 440),
)
for _entry_row in RANGE_V2_GATE_MANIFEST["entries"]:
    _order = _entry_row["flow_order"]
    if _entry_row["source_function"] != _RANGE_DIAGNOSTIC or not 400 < _order <= 580:
        continue
    _controllers = [
        {
            "identity": {
                "provenance_namespace": _ADAPTER,
                "source_function": _RANGE_DIAGNOSTIC,
                "check_id": _check_id,
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        }
        for _check_id, _controller_order in _EARLY_DIAGNOSTIC_CONTROLLER_ROWS
        if _controller_order < _order
    ]
    _existing = _entry_row.get("applicability_controller")
    if _existing is not None:
        if "provenance_namespace" in _existing:
            _existing_identity = {
                key: _existing[key] for key in (
                    "provenance_namespace", "source_function", "check_id", "check_version",
                )
            }
            _controllers.append({
                "identity": _existing_identity,
                "result_to_applicable": dict(_existing["result_to_applicable"]),
            })
        else:
            _controllers.extend(_existing["controllers"])
    if len(_controllers) == 1:
        _entry_row["applicability_controller"] = {
            **_controllers[0]["identity"],
            "result_to_applicable": dict(_controllers[0]["result_to_applicable"]),
        }
        _entry_row["conditional"] = True
    elif _controllers:
        _entry_row["applicability_controller"] = {
            "version": "v2", "mode": "ANY", "controllers": _controllers,
        }
        _entry_row["conditional"] = True

# Adapter checks after the diagnostic gate have two source-proven early
# exit paths: an incomplete Diagnostic, or a completed Diagnostic with no
# engine research candidate. Each APPLICABILITY_DECIDED row selects one path.
for _entry_row in RANGE_V2_GATE_MANIFEST["entries"]:
    _order = _entry_row["flow_order"]
    if (
        _entry_row["source_function"] != _RANGE_ADAPTER
        or _order <= 600
        or _entry_row["check_id"] == "RANGE_REGIME_CLASSIFICATION"
    ):
        continue
    _controllers = [{
        "identity": {
            "provenance_namespace": _ADAPTER,
            "source_function": _RANGE_ADAPTER,
            "check_id": "RANGE_DIAGNOSTIC_COMPLETE",
            "check_version": "v1",
        },
        "result_to_applicable": {"PASS": True, "FAIL": False},
    }]
    _existing = _entry_row.get("applicability_controller")
    if _existing is not None:
        if "provenance_namespace" in _existing:
            _controllers.append({
                "identity": {
                    key: _existing[key] for key in (
                        "provenance_namespace", "source_function", "check_id", "check_version",
                    )
                },
                "result_to_applicable": dict(_existing["result_to_applicable"]),
            })
        else:
            _controllers.extend(_existing["controllers"])
    _adapter_alternatives = {
        "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT": ("SPOT_LONG_DIRECTION_AUTHORIZED",),
        "ADAPTER_OVERLAP_LOCK_CLEAR": (
            "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
        ),
        "NEXT_OPEN_LONG_GEOMETRY_VALID": (
            "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
            "ADAPTER_OVERLAP_LOCK_CLEAR",
        ),
    }
    for _check_id in _adapter_alternatives.get(_entry_row["check_id"], ()):
        _controllers.append({
            "identity": {
                "provenance_namespace": _ADAPTER,
                "source_function": _RANGE_ADAPTER,
                "check_id": _check_id,
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        })
    if len(_controllers) == 1:
        _entry_row["applicability_controller"] = {
            **_controllers[0]["identity"],
            "result_to_applicable": dict(_controllers[0]["result_to_applicable"]),
        }
    else:
        _entry_row["applicability_controller"] = {
            "version": "v2", "mode": "ANY", "controllers": _controllers,
        }
    _entry_row["conditional"] = True

# Adapter warmup is an earlier, independent short-circuit than Engine and
# Diagnostic execution. Every later manifest gate accepts this real Adapter
# predicate as an alternative reason for NOT_APPLICABLE.
_WARMUP_IDENTITY = {
    "provenance_namespace": _ADAPTER,
    "source_function": _RANGE_ADAPTER,
    "check_id": "CAUSAL_MULTITIMEFRAME_WARMUP",
    "check_version": "v1",
}
for _entry_row in RANGE_V2_GATE_MANIFEST["entries"]:
    if _entry_row["check_id"] == "CAUSAL_MULTITIMEFRAME_WARMUP":
        continue
    _warmup_controller = {
        "identity": dict(_WARMUP_IDENTITY),
        "result_to_applicable": {"PASS": True, "FAIL": False},
    }
    _existing = _entry_row.get("applicability_controller")
    if _existing is None:
        _entry_row["applicability_controller"] = {
            **_WARMUP_IDENTITY,
            "result_to_applicable": {"PASS": True, "FAIL": False},
        }
    else:
        if "provenance_namespace" in _existing:
            _controllers = [{
                "identity": {
                    key: _existing[key] for key in (
                        "provenance_namespace", "source_function", "check_id", "check_version",
                    )
                },
                "result_to_applicable": dict(_existing["result_to_applicable"]),
            }]
        else:
            _controllers = list(_existing["controllers"])
        if all(row["identity"] != _WARMUP_IDENTITY for row in _controllers):
            _controllers.append(_warmup_controller)
        _entry_row["applicability_controller"] = {
            "version": "v2", "mode": "ANY", "controllers": _controllers,
        }
    _entry_row["conditional"] = True

RANGE_V2_GATE_MANIFEST["manifest_version"] = "RANGE-GATE-MANIFEST-v7"
RANGE_V2_GATE_MANIFEST["entries"].sort(key=lambda row: row["flow_order"])
for _ordinal, _row in enumerate(RANGE_V2_GATE_MANIFEST["entries"]):
    _row["ordinal"] = _ordinal

_WAVE_REGIME = "CausalRegimeLabelerV2.label"
_WAVE_REGIME_VERSION = "SDE-REGIME-02-v2"
_WAVE_FUNCTION_VERSION = "SDE-WAVE02-v2"
_WAVE_TRACE = "SDE-WAVE02-PREDICATE-TRACE-v1"
_WAVE_SIGNAL_COMP = "compression_signal"
_WAVE_SIGNAL_RANGE = "range_signal"
_WAVE_CANDIDATE = "candidate_for"
_WAVE_ADAPTER = "sde_wave02_adapter"
_WAVE_ADAPTER_VERSION = "sde_wave02_v2"
_WAVE_COMPRESSION_ENGINE_APPLICABILITY = {
    "provenance_namespace": _ADAPTER,
    "source_function": _WAVE_ADAPTER,
    "check_id": "COMPRESSION_ENGINE_APPLICABLE",
    "check_version": "v1",
    "result_to_applicable": {"PASS": True, "FAIL": False},
}
_WAVE_RANGE_ENGINE_APPLICABILITY = {
    "provenance_namespace": _ADAPTER,
    "source_function": _WAVE_ADAPTER,
    "check_id": "RANGE_ENGINE_APPLICABLE",
    "check_version": "v1",
    "result_to_applicable": {"PASS": True, "FAIL": False},
}
_WAVE_SIGNAL_AVAILABLE_APPLICABILITY = {
    "provenance_namespace": _ADAPTER,
    "source_function": _WAVE_ADAPTER,
    "check_id": "SIGNAL_AVAILABLE",
    "check_version": "v1",
    "result_to_applicable": {"PASS": True, "FAIL": False},
}
_WAVE_COMPRESSION_REFERENCE_LOOP_APPLICABILITY = {
    "version": "v2",
    "mode": "ANY",
    "controllers": [
        {
            "identity": {
                "provenance_namespace": _ADAPTER,
                "source_function": _WAVE_ADAPTER,
                "check_id": "COMPRESSION_ENGINE_APPLICABLE",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
        {
            "identity": {
                "provenance_namespace": _LOCAL,
                "source_function": _WAVE_SIGNAL_COMP,
                "check_id": "REFERENCE_WINDOWS_COMPLETE",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
    ],
}

_WAVE_COMPRESSION_ANY_REFERENCE_LOOP_APPLICABILITY = {
    "version": "v2",
    "mode": "ANY",
    "controllers": [
        {
            "identity": {
                "provenance_namespace": _ADAPTER,
                "source_function": _WAVE_ADAPTER,
                "check_id": "COMPRESSION_ENGINE_APPLICABLE",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
        {
            "identity": {
                "provenance_namespace": _LOCAL,
                "source_function": _WAVE_SIGNAL_COMP,
                "check_id": "COMPRESSION_RANGE_AT_OR_BELOW_Q20",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
        {
            "identity": {
                "provenance_namespace": _LOCAL,
                "source_function": _WAVE_SIGNAL_COMP,
                "check_id": "REFERENCE_WINDOWS_COMPLETE",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
    ],
}

_WAVE_COMPRESSION_ANY_APPLICABILITY = {
    "version": "v2",
    "mode": "ANY",
    "controllers": [
        {
            "identity": {
                "provenance_namespace": _ADAPTER,
                "source_function": _WAVE_ADAPTER,
                "check_id": "COMPRESSION_ENGINE_APPLICABLE",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
        {
            "identity": {
                "provenance_namespace": _LOCAL,
                "source_function": _WAVE_SIGNAL_COMP,
                "check_id": "COMPRESSION_RANGE_AT_OR_BELOW_Q20",
                "check_version": "v1",
            },
            "result_to_applicable": {"PASS": True, "FAIL": False},
        },
    ],
}

_WAVE_ENTRIES = []
def _wave(check_id, function, namespace, order, *, cardinality="ONE", branch="ALWAYS",
          loop_id=None, loop_index_order=None, branch_controller=None,
          applicability_controller=None):
    source_version = _WAVE_REGIME_VERSION if function == _WAVE_REGIME else _WAVE_FUNCTION_VERSION
    _WAVE_ENTRIES.append(_entry(check_id, function, source_version, _WAVE_TRACE,
                                namespace, cardinality=cardinality, branch_id=branch,
                                loop_id=loop_id, loop_index_order=loop_index_order,
                                branch_controller=branch_controller,
                                applicability_controller=applicability_controller,
                                flow_order=order))

# Causal regime labeler: ordered classifier cascade. Only the reached branches trace.
_wave("REGIME_WINDOW_WARMUP", _WAVE_REGIME, _LOCAL, 10)
_wave("REGIME_BULL_CLASSIFIER", _WAVE_REGIME, _LOCAL, 20, branch="WARMUP_PASSED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_REGIME,
          "check_id":"REGIME_WINDOW_WARMUP","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}})
_wave("REGIME_BEAR_CLASSIFIER", _WAVE_REGIME, _LOCAL, 30, branch="BULL_CLASSIFIER_FAILED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_REGIME,
          "check_id":"REGIME_BULL_CLASSIFIER","check_version":"v1",
          "result_to_selected":{"PASS":False,"FAIL":True}},
      applicability_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_REGIME,
          "check_id":"REGIME_WINDOW_WARMUP","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("REGIME_RANGE_BRANCH_SELECTED", _WAVE_REGIME, _LOCAL, 35)
_wave("REGIME_RANGE_CLASSIFIER", _WAVE_REGIME, _LOCAL, 40, branch="RANGE_CLASSIFIER_BRANCH_SELECTED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_REGIME,
          "check_id":"REGIME_RANGE_BRANCH_SELECTED","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}})
_wave("REGIME_TRANSITION_BRANCH_SELECTED", _WAVE_REGIME, _LOCAL, 45)
_wave("REGIME_TRANSITION_FALLBACK", _WAVE_REGIME, _LOCAL, 50, branch="TRANSITION_FALLBACK_SELECTED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_REGIME,
          "check_id":"REGIME_TRANSITION_BRANCH_SELECTED","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}})

# Adapter's per-hypothesis branch before signal evaluation.
_wave("HYPOTHESIS_IS_RANGE", _WAVE_ADAPTER, _ADAPTER, 55)
_wave("HYPOTHESIS_IS_BULL_OR_BEAR", _WAVE_ADAPTER, _ADAPTER, 56)
_wave("REGIME_LABEL_AVAILABLE", _WAVE_ADAPTER, _ADAPTER, 60)
_wave("RANGE_SIGNAL_WARMUP_APPLICABLE", _WAVE_ADAPTER, _ADAPTER, 61)
_wave("SIGNAL_WARMUP_APPLICABLE", _WAVE_ADAPTER, _ADAPTER, 62)
_wave("RANGE_ENGINE_APPLICABLE", _WAVE_ADAPTER, _ADAPTER, 63)
_wave("COMPRESSION_ENGINE_APPLICABLE", _WAVE_ADAPTER, _ADAPTER, 64)
_wave("RANGE_REGIME_MATCH", _WAVE_ADAPTER, _ADAPTER, 70, branch="RANGE_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"HYPOTHESIS_IS_RANGE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"REGIME_LABEL_AVAILABLE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}}]})
_wave("RANGE_SIGNAL_WARMUP", _WAVE_ADAPTER, _ADAPTER, 80, branch="RANGE_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"HYPOTHESIS_IS_RANGE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"REGIME_LABEL_AVAILABLE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_SIGNAL_WARMUP_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("EXPECTED_REGIME_MATCH", _WAVE_ADAPTER, _ADAPTER, 70, branch="BULL_OR_BEAR_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"HYPOTHESIS_IS_BULL_OR_BEAR","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"REGIME_LABEL_AVAILABLE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}}]})
_wave("SIGNAL_WARMUP", _WAVE_ADAPTER, _ADAPTER, 80, branch="BULL_OR_BEAR_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"HYPOTHESIS_IS_BULL_OR_BEAR","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"REGIME_LABEL_AVAILABLE","check_version":"v1"},
           "result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"SIGNAL_WARMUP_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})

# Compression hypothesis predicates.
_wave("EXPECTED_REGIME", _WAVE_SIGNAL_COMP, _LOCAL, 90,
      applicability_controller=_WAVE_COMPRESSION_ENGINE_APPLICABILITY)
_wave("SIGNAL_WARMUP_AND_ATR", _WAVE_SIGNAL_COMP, _LOCAL, 100, branch="COMPRESSION_REGIME_MATCH",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"EXPECTED_REGIME","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_ENGINE_APPLICABILITY)
_wave("REFERENCE_WINDOW_COMPLETE", _WAVE_SIGNAL_COMP, _LOCAL, 110, cardinality="MANY", branch="COMPRESSION_REFERENCE_LOOP", loop_id="COMPRESSION_REFERENCE_WINDOWS", loop_index_order="DESCENDING",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"SIGNAL_WARMUP_AND_ATR","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_ENGINE_APPLICABILITY)
_wave("REFERENCE_WINDOWS_COMPLETE", _WAVE_SIGNAL_COMP, _LOCAL, 115,
      applicability_controller=_WAVE_COMPRESSION_ENGINE_APPLICABILITY)
_wave("COMPRESSION_RANGE_AT_OR_BELOW_Q20", _WAVE_SIGNAL_COMP, _LOCAL, 120, branch="REFERENCE_LOOP_COMPLETE",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"REFERENCE_WINDOWS_COMPLETE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_ENGINE_APPLICABILITY)
_wave("BULL_HYPOTHESIS_SELECTED", _WAVE_SIGNAL_COMP, _LOCAL, 125, branch="COMPRESSION_PASSED_FOR_HYPOTHESES",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_REFERENCE_LOOP_APPLICABILITY)
_wave("BEAR_HYPOTHESIS_SELECTED", _WAVE_SIGNAL_COMP, _LOCAL, 126, branch="COMPRESSION_PASSED_FOR_HYPOTHESES",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_REFERENCE_LOOP_APPLICABILITY)
_wave("QUOTE_VOLUME_SPIKE", _WAVE_SIGNAL_COMP, _LOCAL, 130, branch="COMPRESSION_RANGE_PASSED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,
          "check_id":"COMPRESSION_RANGE_AT_OR_BELOW_Q20","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_COMPRESSION_REFERENCE_LOOP_APPLICABILITY)
_wave("BULL_BREAKOUT", _WAVE_SIGNAL_COMP, _LOCAL, 140, branch="BULL_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,"check_id":"BULL_HYPOTHESIS_SELECTED","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,"check_id":"QUOTE_VOLUME_SPIKE","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller=_WAVE_COMPRESSION_ANY_REFERENCE_LOOP_APPLICABILITY)
_wave("BEAR_BREAKDOWN", _WAVE_SIGNAL_COMP, _LOCAL, 140, branch="BEAR_HYPOTHESIS",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,"check_id":"BEAR_HYPOTHESIS_SELECTED","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_COMP,"check_id":"QUOTE_VOLUME_SPIKE","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller=_WAVE_COMPRESSION_ANY_REFERENCE_LOOP_APPLICABILITY)

# Range volume-profile hypothesis predicates; cross checks are loop cardinality.
_wave("EXPECTED_RANGE_REGIME", _WAVE_SIGNAL_RANGE, _LOCAL, 150,
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("RANGE_SIGNAL_WARMUP_AND_ATR", _WAVE_SIGNAL_RANGE, _LOCAL, 160, branch="RANGE_REGIME_MATCH",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"EXPECTED_RANGE_REGIME","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("VALUE_AREA_AVAILABLE", _WAVE_SIGNAL_RANGE, _LOCAL, 170, branch="RANGE_WARMUP_PASSED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"RANGE_SIGNAL_WARMUP_AND_ATR","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("VALUE_AREA_UPPER_CROSS", _WAVE_SIGNAL_RANGE, _LOCAL, 180, cardinality="MANY", branch="VALUE_AREA_CROSS_SCAN", loop_id="VALUE_AREA_CROSS_SCAN", loop_index_order="ASCENDING",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"VALUE_AREA_AVAILABLE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("VALUE_AREA_LOWER_CROSS", _WAVE_SIGNAL_RANGE, _LOCAL, 180, cardinality="MANY", branch="VALUE_AREA_CROSS_SCAN", loop_id="VALUE_AREA_CROSS_SCAN", loop_index_order="ASCENDING",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"VALUE_AREA_AVAILABLE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("VALUE_AREA_CROSS_SCAN_COMPLETE", _WAVE_SIGNAL_RANGE, _LOCAL, 190,
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("SHORT_VALUE_AREA_REENTRY", _WAVE_SIGNAL_RANGE, _LOCAL, 200, branch="SHORT_CROSS_SCAN_COMPLETE",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"VALUE_AREA_CROSS_SCAN_COMPLETE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("SHORT_POC_TARGET_VALID", _WAVE_SIGNAL_RANGE, _LOCAL, 210, branch="SHORT_REENTRY_PASSED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"SHORT_VALUE_AREA_REENTRY","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("LONG_REENTRY_PATH_SELECTED", _WAVE_SIGNAL_RANGE, _LOCAL, 215,
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("LONG_VALUE_AREA_REENTRY", _WAVE_SIGNAL_RANGE, _LOCAL, 220, branch="LONG_REENTRY_PATH_SELECTED",
      branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_SIGNAL_RANGE,
          "check_id":"LONG_REENTRY_PATH_SELECTED","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"RANGE_ENGINE_APPLICABLE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})

# Candidate construction and adapter execution checks.
_wave("SIGNAL_AVAILABLE", _WAVE_ADAPTER, _ADAPTER, 225)
_wave("NEXT_OPEN_WITHIN_SPLIT", _WAVE_CANDIDATE, _LOCAL, 240)
_wave("NEXT_OPEN_CONTIGUOUS", _WAVE_CANDIDATE, _LOCAL, 250)
_wave("SIGNAL_DIRECTION_VALID", _WAVE_CANDIDATE, _LOCAL, 230)
_wave("SIGNAL_DIRECTION_IS_LONG", _WAVE_CANDIDATE, _LOCAL, 231)
_wave("SIGNAL_DIRECTION_IS_SHORT", _WAVE_CANDIDATE, _LOCAL, 232)
_wave("LONG_RISK_POSITIVE", _WAVE_CANDIDATE, _LOCAL, 260, branch="LONG_SIGNAL",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"SIGNAL_DIRECTION_IS_LONG","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"NEXT_OPEN_CONTIGUOUS","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]})
_wave("LONG_TARGET_ABOVE_ENTRY", _WAVE_CANDIDATE, _LOCAL, 270, branch="LONG_SIGNAL",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"SIGNAL_DIRECTION_IS_LONG","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"NEXT_OPEN_CONTIGUOUS","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,
          "check_id":"LONG_RISK_POSITIVE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("SHORT_RISK_POSITIVE", _WAVE_CANDIDATE, _LOCAL, 260, branch="SHORT_SIGNAL",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"SIGNAL_DIRECTION_IS_SHORT","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"NEXT_OPEN_CONTIGUOUS","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]})
_wave("SHORT_TARGET_BELOW_ENTRY", _WAVE_CANDIDATE, _LOCAL, 270, branch="SHORT_SIGNAL",
      branch_controller={"mode":"ALL","controllers":[
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"SIGNAL_DIRECTION_IS_SHORT","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"NEXT_OPEN_CONTIGUOUS","check_version":"v1"},"result_to_selected":{"PASS":True,"FAIL":False}}]},
      applicability_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,
          "check_id":"SHORT_RISK_POSITIVE","check_version":"v1",
          "result_to_applicable":{"PASS":True,"FAIL":False}})
_wave("CANDIDATE_GEOMETRY_PASSED", _WAVE_CANDIDATE, _LOCAL, 275)
_wave("CANDIDATE_RECORD_CONSTRUCTED", _WAVE_CANDIDATE, _LOCAL, 280, branch="GEOMETRY_PASSED", branch_controller={"provenance_namespace":_LOCAL,"source_function":_WAVE_CANDIDATE,"check_id":"CANDIDATE_GEOMETRY_PASSED","check_version":"v1","result_to_selected":{"PASS":True,"FAIL":False}})
_wave("CANDIDATE_CONSTRUCTION_ATTEMPTED", _WAVE_ADAPTER, _ADAPTER, 285,
      branch="SIGNAL_AVAILABLE",
      branch_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"SIGNAL_AVAILABLE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}})
_wave("ADAPTER_OVERLAP_LOCK_CLEAR", _WAVE_ADAPTER, _ADAPTER, 290, branch="CANDIDATE_CONSTRUCTED",
      branch_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"CANDIDATE_CONSTRUCTION_ATTEMPTED","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller=_WAVE_SIGNAL_AVAILABLE_APPLICABILITY)
_wave("ADAPTER_NEXT_OPEN_RISK_POSITIVE", _WAVE_ADAPTER, _ADAPTER, 300, branch="OVERLAP_LOCK_CLEAR",
      branch_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"ADAPTER_OVERLAP_LOCK_CLEAR","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"version":"v2","mode":"ANY","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"SIGNAL_AVAILABLE","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"CANDIDATE_CONSTRUCTION_ATTEMPTED","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}}]})
_wave("ADAPTER_OUTCOME_EVALUATION_STARTED", _WAVE_ADAPTER, _ADAPTER, 310, branch="NEXT_OPEN_RISK_POSITIVE",
      branch_controller={"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
          "check_id":"ADAPTER_NEXT_OPEN_RISK_POSITIVE","check_version":"v1",
          "result_to_selected":{"PASS":True,"FAIL":False}},
      applicability_controller={"version":"v2","mode":"ANY","controllers":[
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"SIGNAL_AVAILABLE","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"CANDIDATE_CONSTRUCTION_ATTEMPTED","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"ADAPTER_OVERLAP_LOCK_CLEAR","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}},
          {"identity":{"provenance_namespace":_ADAPTER,"source_function":_WAVE_ADAPTER,
              "check_id":"ADAPTER_NEXT_OPEN_RISK_POSITIVE","check_version":"v1"},
           "result_to_applicable":{"PASS":True,"FAIL":False}}]})

# Every candidate-family predicate is conditional on an actual signal reaching candidate_for.
for _candidate_entry in _WAVE_ENTRIES:
    if _candidate_entry["source_function"] != _WAVE_CANDIDATE:
        continue
    _existing_applicability = _candidate_entry.get("applicability_controller")
    if _existing_applicability is None:
        _candidate_entry["applicability_controller"] = _WAVE_SIGNAL_AVAILABLE_APPLICABILITY
    else:
        _candidate_entry["applicability_controller"] = {
            "version": "v2", "mode": "ANY",
            "controllers": [
                {"identity": {
                    "provenance_namespace": _ADAPTER,
                    "source_function": _WAVE_ADAPTER,
                    "check_id": "SIGNAL_AVAILABLE",
                    "check_version": "v1",
                }, "result_to_applicable": {"PASS": True, "FAIL": False}},
                {"identity": {
                    "provenance_namespace": _existing_applicability["provenance_namespace"],
                    "source_function": _existing_applicability["source_function"],
                    "check_id": _existing_applicability["check_id"],
                    "check_version": _existing_applicability["check_version"],
                }, "result_to_applicable": _existing_applicability["result_to_applicable"]},
            ],
        }
    _candidate_entry["conditional"] = True

WAVE02_V2_GATE_MANIFEST = {
    "schema": MANIFEST_SCHEMA,
    "adapter_id": "sde_wave02_v2",
    "adapter_version": _WAVE_ADAPTER_VERSION,
    "manifest_version": "SDE-WAVE02-GATE-MANIFEST-v23",
    "entries": sorted(_WAVE_ENTRIES, key=lambda row: row["flow_order"]),
}
for _ordinal, _row in enumerate(WAVE02_V2_GATE_MANIFEST["entries"]):
    _row["ordinal"] = _ordinal


class GateManifestTraceError(ValueError):
    """Raised when source predicate trace rows do not match the frozen manifest."""


def gate_manifest_digest(manifest: Mapping[str, Any]) -> str:
    import json
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def validate_predicate_trace(trace: Sequence[Mapping[str, Any]], *,
                             manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Validate only observed trace rows; absent checks are not inferred or fabricated."""
    if not isinstance(manifest, Mapping) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise GateManifestTraceError("GATE_MANIFEST_SCHEMA_INVALID")
    if not isinstance(trace, Sequence) or isinstance(trace, (str, bytes)):
        raise GateManifestTraceError("PREDICATE_TRACE_NOT_SEQUENCE")
    if not trace:
        raise GateManifestTraceError("PREDICATE_TRACE_EMPTY")
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise GateManifestTraceError("GATE_MANIFEST_ENTRIES_REQUIRED")
    index = {(e["provenance_namespace"], e["source_function"], e["check_id"]): e for e in entries}
    if len(index) != len(entries):
        raise GateManifestTraceError("GATE_MANIFEST_DUPLICATE_ENTRY")
    for ordinal, entry in enumerate(entries):
        if entry.get("ordinal") != ordinal or type(entry.get("conditional")) is not bool:
            raise GateManifestTraceError("GATE_MANIFEST_ORDER_OR_CONDITIONAL_INVALID")
        expected_conditional = (
            entry.get("branch_id") != "ALWAYS"
            or entry.get("applicability_controller") is not None
        )
        if entry.get("conditional") != expected_conditional:
            raise GateManifestTraceError("GATE_MANIFEST_BRANCH_FLAG_MISMATCH")
    seen_single: set[tuple[str, str, str]] = set()
    seen_many: dict[tuple[str, str, str], list[int]] = {}
    last_flow_order = -1
    for ordinal, row in enumerate(trace):
        if not isinstance(row, Mapping):
            raise GateManifestTraceError("PREDICATE_TRACE_ROW_INVALID")
        key = (row.get("provenance"), row.get("source_function"), row.get("check_id"))
        spec = index.get(key)
        if spec is None:
            raise GateManifestTraceError("PREDICATE_TRACE_CHECK_NOT_IN_MANIFEST")
        expected_schema = (
            "hes_range_engine_predicate_trace_v1" if spec["trace_contract_version"] == _RANGE_ENGINE_TRACE
            else "hes_range_adapter_predicate_trace_v1" if spec["trace_contract_version"] == _RANGE_ADAPTER_TRACE
            else "hes_range_diagnostic_predicate_trace_v1" if spec["trace_contract_version"] == _RANGE_DIAGNOSTIC_TRACE
            else "hes_sde_wave02_predicate_trace_v1"
        )
        if row.get("schema") != expected_schema or row.get("trace_version") != spec["trace_contract_version"]:
            raise GateManifestTraceError("PREDICATE_TRACE_CONTRACT_VERSION_MISMATCH")
        if row.get("check_version") != spec["check_version"]:
            raise GateManifestTraceError("PREDICATE_TRACE_CHECK_VERSION_MISMATCH")
        if row.get("source_version") != spec["source_version"]:
            raise GateManifestTraceError("PREDICATE_TRACE_SOURCE_VERSION_MISMATCH")
        if row.get("result") not in TRACE_RESULT_VALUES:
            raise GateManifestTraceError("PREDICATE_TRACE_RESULT_INVALID")
        if type(row.get("evaluation_order")) is not int or row["evaluation_order"] != ordinal:
            raise GateManifestTraceError("PREDICATE_TRACE_ORDER_INVALID")
        if type(row.get("evaluated_at")) is not int or row["evaluated_at"] < 0:
            raise GateManifestTraceError("PREDICATE_TRACE_TIME_INVALID")
        digest = row.get("input_evidence_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise GateManifestTraceError("PREDICATE_TRACE_EVIDENCE_DIGEST_INVALID")
        if row["result"] == "FAIL" and not row.get("reason_code"):
            raise GateManifestTraceError("PREDICATE_TRACE_FAILURE_REASON_REQUIRED")
        if row["result"] == "NOT_EVALUATED" and not (isinstance(row.get("reason_code"), str) and row["reason_code"].startswith("BRANCH_NOT_ENTERED:")):
            raise GateManifestTraceError("PREDICATE_TRACE_NOT_EVALUATED_REASON_INVALID")
        if row["result"] == "PASS" and row.get("reason_code") is not None:
            raise GateManifestTraceError("PREDICATE_TRACE_PASS_REASON_MUST_BE_NULL")
        if spec["cardinality"] == "ONE":
            if key in seen_single:
                raise GateManifestTraceError("PREDICATE_TRACE_SINGLETON_DUPLICATED")
            seen_single.add(key)
        elif spec["cardinality"] == "MANY":
            ix = row.get("evaluation_index")
            if type(ix) is not int or ix < 0:
                raise GateManifestTraceError("PREDICATE_TRACE_LOOP_INDEX_REQUIRED")
            seen_many.setdefault(key, []).append(ix)
        else:
            raise GateManifestTraceError("GATE_MANIFEST_CARDINALITY_INVALID")
        if spec["flow_order"] < last_flow_order:
            raise GateManifestTraceError("PREDICATE_TRACE_FLOW_ORDER_REGRESSION")
        last_flow_order = spec["flow_order"]
    for indices in seen_many.values():
        if len(indices) != len(set(indices)):
            raise GateManifestTraceError("PREDICATE_TRACE_LOOP_INDEX_NOT_UNIQUE")
    return {
        "valid": True,
        "manifest_version": manifest["manifest_version"],
        "manifest_sha256": gate_manifest_digest(manifest),
        "observed_trace_rows": len(trace),
        "observed_check_ids": sorted({row["check_id"] for row in trace}),
        "scope": "OBSERVED_SOURCE_TRACE_TO_FROZEN_MANIFEST_ONLY",
        "not_certified": [
            "absence/short-circuit explanation for unobserved checks",
            "semantic correctness of predicate result",
            "Mother or central Risk Gate authority",
            "Journal occurrence/gate coverage",
            "cost or statistical eligibility",
        ],
    }
