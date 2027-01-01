"""SDE research-only causal Bull/Bear/Range labels on closed 4h candles."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Iterable, Mapping

TRACE_SCHEMA = "hes_sde_wave02_predicate_trace_v1"
TRACE_VERSION = "SDE-WAVE02-PREDICATE-TRACE-v1"


def _trace_branch_decision(trace_out, *, branch_id, controller_check_id=None, controller_result=None,
                           controller_witnesses=None, selected, evaluated_at, evidence, decision_index):
    """Record an actual short-circuit branch decision without inferring skipped checks."""
    if trace_out is None:
        return bool(selected)
    if not isinstance(trace_out, list):
        raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
    if type(selected) is not bool:
        raise ValueError("SDE_BRANCH_DECISION_INVALID")
    if controller_witnesses is None:
        if controller_result not in {"PASS", "FAIL"} or not isinstance(controller_check_id, str) or not controller_check_id:
            raise ValueError("SDE_BRANCH_DECISION_INVALID")
        identity = {
            "provenance_namespace": "STRATEGY_LOCAL_CHECK",
            "source_function": "CausalRegimeLabelerV2.label",
            "check_id": controller_check_id,
            "check_version": "v1",
        }
        witness_rows = None
    else:
        if controller_check_id is not None or controller_result is not None or not isinstance(controller_witnesses, list) or not controller_witnesses:
            raise ValueError("SDE_BRANCH_WITNESSES_INVALID")
        witness_rows = []
        for witness in controller_witnesses:
            if not isinstance(witness, Mapping) or set(witness) != {"check_id", "result"} or not isinstance(witness.get("check_id"), str) or witness.get("result") not in {"PASS", "FAIL"}:
                raise ValueError("SDE_BRANCH_WITNESS_ROW_INVALID")
            witness_rows.append({
                "identity": {
                    "provenance_namespace": "STRATEGY_LOCAL_CHECK",
                    "source_function": "CausalRegimeLabelerV2.label",
                    "check_id": witness["check_id"],
                    "check_version": "v1",
                },
                "result": witness["result"],
            })
        identity = None
    evidence_row = {
        "branch_id": branch_id,
        **({"controller_identity": identity, "controller_result": controller_result} if witness_rows is None else {"controller_witnesses": witness_rows}),
        "selected": selected, "decision_index": int(decision_index), **dict(evidence),
    }
    evidence_sha = hashlib.sha256(
        json.dumps(evidence_row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    event_id = hashlib.sha256(
        json.dumps({"source_version": VERSION, "evaluated_at": int(evaluated_at), **evidence_row},
                   sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()[:24]
    trace_out.append({
        "schema": "hes_sde_wave02_control_flow_v1", "event_type": "BRANCH_DECIDED",
        "event_ordinal": len(trace_out), "event_id": event_id,
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "CausalRegimeLabelerV2.label",
        "source_version": VERSION, "trace_contract_version": TRACE_VERSION,
        "evaluated_at": int(evaluated_at), "decision_index": int(decision_index),
        "branch_id": branch_id,
        **({"controller_identity": identity, "controller_result": controller_result} if witness_rows is None else {"controller_witnesses": witness_rows}),
        "selected": selected, "input_evidence_sha256": evidence_sha,
    })
    return bool(selected)


def _trace_applicability_decision(trace_out, *, check_id, controller_check_id,
                                  controller_result, evaluated_at, evidence, decision_index):
    if trace_out is None:
        return
    if not isinstance(trace_out, list):
        raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
    if controller_result not in {"PASS", "FAIL"}:
        raise ValueError("SDE_APPLICABILITY_CONTROLLER_RESULT_INVALID")
    controller_identity = {
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "CausalRegimeLabelerV2.label",
        "check_id": controller_check_id,
        "check_version": "v1",
    }
    evidence_row = {
        "check_id": check_id,
        "controller_identity": controller_identity,
        "controller_result": controller_result,
        "applicable": False,
        "decision_index": int(decision_index),
        **dict(evidence),
    }
    evidence_sha = hashlib.sha256(
        json.dumps(evidence_row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    event_id = hashlib.sha256(
        json.dumps({"source_version": VERSION, "evaluated_at": int(evaluated_at), **evidence_row},
                   sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()[:24]
    trace_out.append({
        "schema": "hes_sde_wave02_control_flow_v1", "event_type": "APPLICABILITY_DECIDED",
        "event_ordinal": len(trace_out), "event_id": event_id,
        "provenance_namespace": "STRATEGY_LOCAL_CHECK",
        "source_function": "CausalRegimeLabelerV2.label",
        "source_version": VERSION, "trace_contract_version": TRACE_VERSION,
        "evaluated_at": int(evaluated_at), "decision_index": int(decision_index),
        "check_id": check_id, "check_version": "v1", "applicable": False,
        "controller_identity": controller_identity, "controller_result": controller_result,
        "input_evidence_sha256": evidence_sha,
    })


def _trace_predicate(trace_out, *, check_id, passed, reason_code, evaluated_at, evidence, decision_index):
    if trace_out is None:
        return bool(passed)
    if not isinstance(trace_out, list):
        raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
    evidence_sha = hashlib.sha256(
        json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    trace_out.append({
        "schema": TRACE_SCHEMA, "trace_version": TRACE_VERSION,
        "provenance": "STRATEGY_LOCAL_CHECK", "check_id": check_id,
        "check_version": "v1", "evaluation_order": len(trace_out),
        "result": "PASS" if passed else "FAIL",
        "reason_code": None if passed else reason_code,
        "evaluated_at": int(evaluated_at), "input_evidence_sha256": evidence_sha,
        "source_function": "CausalRegimeLabelerV2.label", "source_version": VERSION,
        "decision_index": int(decision_index),
    })
    return bool(passed)


SCHEMA = "hes.sde_causal_regime_label.v2"
VERSION = "SDE-REGIME-02-v2"
BULL = "BULL"
BEAR = "BEAR"
RANGE = "RANGE"
TRANSITION = "TRANSITION"
INSUFFICIENT = "INSUFFICIENT_DATA"
AUTHORITY = {
    "research_only": True,
    "decision_authority": False,
    "candidate_generation_authorized": False,
    "risk_gate_bypass": False,
    "execution_enabled": False,
    "orders_placed": False,
}


@dataclass(frozen=True)
class RegimeLabel:
    schema: str
    version: str
    policy_sha256: str
    open_time: int
    decision_time: int
    label: str
    window_bars: int
    net_return: float | None
    efficiency_ratio: float | None
    authority: Mapping[str, bool]


def _finite_positive(value: object, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"INVALID_{field.upper()}")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"INVALID_{field.upper()}") from None
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"INVALID_{field.upper()}")
    return number


class CausalRegimeLabelerV2:
    """Frozen 55 x 4h trailing-window regime policy; no future data is consulted."""

    def __init__(
        self,
        *,
        window_bars: int = 55,
        interval_seconds: int = 14400,
        trend_return_threshold: float = 0.05,
        trend_efficiency_min: float = 0.20,
        range_return_max: float = 0.025,
        range_efficiency_max: float = 0.15,
    ) -> None:
        if isinstance(window_bars, bool) or not isinstance(window_bars, int) or window_bars < 3:
            raise ValueError("INVALID_WINDOW_BARS")
        if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, int) or interval_seconds <= 0:
            raise ValueError("INVALID_INTERVAL_SECONDS")
        thresholds = (trend_return_threshold, trend_efficiency_min, range_return_max, range_efficiency_max)
        if any(isinstance(x, bool) or not math.isfinite(float(x)) or float(x) < 0 for x in thresholds):
            raise ValueError("INVALID_THRESHOLD")
        if trend_return_threshold <= range_return_max:
            raise ValueError("TREND_RETURN_MUST_EXCEED_RANGE_RETURN")
        if trend_efficiency_min > 1 or range_efficiency_max > 1:
            raise ValueError("EFFICIENCY_THRESHOLD_OUT_OF_RANGE")
        if range_efficiency_max >= trend_efficiency_min:
            raise ValueError("RANGE_EFFICIENCY_MUST_BE_BELOW_TREND_EFFICIENCY")
        self.window_bars = window_bars
        self.interval_seconds = interval_seconds
        self.trend_return_threshold = float(trend_return_threshold)
        self.trend_efficiency_min = float(trend_efficiency_min)
        self.range_return_max = float(range_return_max)
        self.range_efficiency_max = float(range_efficiency_max)
        self.policy = {
            "schema": SCHEMA,
            "version": VERSION,
            "window_bars": self.window_bars,
            "interval_seconds": self.interval_seconds,
            "trend_return_threshold": self.trend_return_threshold,
            "trend_efficiency_min": self.trend_efficiency_min,
            "range_return_max": self.range_return_max,
            "range_efficiency_max": self.range_efficiency_max,
            "transition_policy": "all_other_warmed_up_observations",
        }
        self.policy_sha256 = hashlib.sha256(
            json.dumps(self.policy, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()

    def label(self, rows: Iterable[Mapping], trace_out: list[dict] | None = None,
              control_trace_out: list[dict] | None = None) -> list[RegimeLabel]:
        if trace_out is not None and not isinstance(trace_out, list):
            raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
        if control_trace_out is not None and not isinstance(control_trace_out, list):
            raise TypeError("SDE_CONTROL_TRACE_SINK_MUST_BE_LIST")
        bars = []
        previous = None
        for row in rows:
            try:
                timestamp = int(row["open_time"] if "open_time" in row else row["timestamp"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("INVALID_OPEN_TIME") from None
            if row.get("closed") is not True:
                raise ValueError("CANDLE_NOT_CLOSED")
            if previous is not None:
                delta = timestamp - previous
                if delta == 0:
                    raise ValueError("DUPLICATE_CANDLE")
                if delta < 0:
                    raise ValueError("CANDLES_NOT_SORTED")
                if delta != self.interval_seconds:
                    raise ValueError("CANDLE_GAP")
            opening = _finite_positive(row.get("open"), "open")
            high = _finite_positive(row.get("high"), "high")
            low = _finite_positive(row.get("low"), "low")
            close = _finite_positive(row.get("close"), "close")
            if low > min(opening, close) or high < max(opening, close) or low > high:
                raise ValueError("INVALID_OHLC_GEOMETRY")
            bars.append((timestamp, opening, high, low, close))
            previous = timestamp

        result = []
        for index, bar in enumerate(bars):
            timestamp = bar[0]
            start = index - self.window_bars + 1
            warmup_passed = _trace_predicate(trace_out, check_id="REGIME_WINDOW_WARMUP", passed=start >= 0,
                reason_code="REGIME_WARMUP_INSUFFICIENT", evaluated_at=timestamp + self.interval_seconds,
                evidence={"index":index,"window_start":start,"window_bars":self.window_bars}, decision_index=index)
            _trace_branch_decision(control_trace_out, branch_id="WARMUP_PASSED",
                controller_check_id="REGIME_WINDOW_WARMUP",
                controller_result="PASS" if warmup_passed else "FAIL", selected=warmup_passed,
                evaluated_at=timestamp + self.interval_seconds,
                evidence={"window_start":start,"window_bars":self.window_bars}, decision_index=index)
            if not warmup_passed:
                evidence = {"window_start":start,"window_bars":self.window_bars}
                _trace_applicability_decision(
                    control_trace_out, check_id="REGIME_BEAR_CLASSIFIER",
                    controller_check_id="REGIME_WINDOW_WARMUP", controller_result="FAIL",
                    evaluated_at=timestamp + self.interval_seconds,
                    evidence=evidence, decision_index=index,
                )
                for check_id, branch_id in (
                    ("REGIME_RANGE_BRANCH_SELECTED","RANGE_CLASSIFIER_BRANCH_SELECTED"),
                    ("REGIME_TRANSITION_BRANCH_SELECTED","TRANSITION_FALLBACK_SELECTED"),
                ):
                    _trace_predicate(trace_out, check_id=check_id, passed=False,
                        reason_code="REGIME_WARMUP_INSUFFICIENT", evaluated_at=timestamp + self.interval_seconds,
                        evidence=evidence, decision_index=index)
                    _trace_branch_decision(control_trace_out, branch_id=branch_id,
                        controller_check_id=check_id, controller_result="FAIL", selected=False,
                        evaluated_at=timestamp + self.interval_seconds,
                        evidence=evidence, decision_index=index)
                result.append(RegimeLabel(SCHEMA, VERSION, self.policy_sha256, timestamp,
                    timestamp + self.interval_seconds, INSUFFICIENT, min(index + 1, self.window_bars),
                    None, None, AUTHORITY))
                continue
            closes = [item[4] for item in bars[start:index + 1]]
            net_return = closes[-1] / closes[0] - 1.0
            path_length = sum(abs(right - left) for left, right in zip(closes, closes[1:]))
            efficiency = abs(closes[-1] - closes[0]) / path_length if path_length else 0.0
            evidence = {"net_return":net_return,"efficiency_ratio":efficiency}
            bull = net_return >= self.trend_return_threshold and efficiency >= self.trend_efficiency_min
            bull_passed = _trace_predicate(trace_out, check_id="REGIME_BULL_CLASSIFIER", passed=bull,
                reason_code="REGIME_BULL_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                evidence=evidence, decision_index=index)
            _trace_branch_decision(control_trace_out, branch_id="BULL_CLASSIFIER_FAILED",
                controller_check_id="REGIME_BULL_CLASSIFIER",
                controller_result="PASS" if bull_passed else "FAIL", selected=not bull_passed,
                evaluated_at=timestamp + self.interval_seconds,
                evidence=evidence, decision_index=index)
            if bull_passed:
                regime = BULL
                range_selected = False
            else:
                bear = net_return <= -self.trend_return_threshold and efficiency >= self.trend_efficiency_min
                bear_passed = _trace_predicate(trace_out, check_id="REGIME_BEAR_CLASSIFIER", passed=bear,
                    reason_code="REGIME_BEAR_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                    evidence=evidence, decision_index=index)
                if bear_passed:
                    regime = BEAR
                    range_selected = False
                else:
                    range_selected = True
            _trace_predicate(trace_out, check_id="REGIME_RANGE_BRANCH_SELECTED", passed=range_selected,
                reason_code="REGIME_RANGE_BRANCH_NOT_SELECTED", evaluated_at=timestamp + self.interval_seconds,
                evidence=evidence, decision_index=index)
            _trace_branch_decision(control_trace_out, branch_id="RANGE_CLASSIFIER_BRANCH_SELECTED",
                controller_check_id="REGIME_RANGE_BRANCH_SELECTED",
                controller_result="PASS" if range_selected else "FAIL", selected=range_selected,
                evaluated_at=timestamp + self.interval_seconds, evidence=evidence, decision_index=index)
            if range_selected:
                range_match = abs(net_return) <= self.range_return_max and efficiency <= self.range_efficiency_max
                range_passed = _trace_predicate(trace_out, check_id="REGIME_RANGE_CLASSIFIER", passed=range_match,
                    reason_code="REGIME_RANGE_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                    evidence=evidence, decision_index=index)
                regime = RANGE if range_passed else TRANSITION
            transition_selected = regime == TRANSITION
            _trace_predicate(trace_out, check_id="REGIME_TRANSITION_BRANCH_SELECTED", passed=transition_selected,
                reason_code="REGIME_TRANSITION_BRANCH_NOT_SELECTED", evaluated_at=timestamp + self.interval_seconds,
                evidence=evidence, decision_index=index)
            _trace_branch_decision(control_trace_out, branch_id="TRANSITION_FALLBACK_SELECTED",
                controller_check_id="REGIME_TRANSITION_BRANCH_SELECTED",
                controller_result="PASS" if transition_selected else "FAIL", selected=transition_selected,
                evaluated_at=timestamp + self.interval_seconds, evidence=evidence, decision_index=index)
            if transition_selected:
                _trace_predicate(trace_out, check_id="REGIME_TRANSITION_FALLBACK", passed=True,
                    reason_code=None, evaluated_at=timestamp + self.interval_seconds,
                    evidence=evidence, decision_index=index)
            result.append(RegimeLabel(
                SCHEMA, VERSION, self.policy_sha256, timestamp,
                timestamp + self.interval_seconds, regime, self.window_bars,
                net_return, efficiency, AUTHORITY,
            ))
        return result
