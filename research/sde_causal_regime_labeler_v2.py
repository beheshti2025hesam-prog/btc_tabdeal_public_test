"""SDE research-only causal Bull/Bear/Range labels on closed 4h candles."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Iterable, Mapping

TRACE_SCHEMA = "hes_sde_wave02_predicate_trace_v1"
TRACE_VERSION = "SDE-WAVE02-PREDICATE-TRACE-v1"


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

    def label(self, rows: Iterable[Mapping], trace_out: list[dict] | None = None) -> list[RegimeLabel]:
        if trace_out is not None and not isinstance(trace_out, list):
            raise TypeError("SDE_TRACE_SINK_MUST_BE_LIST")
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
            if not _trace_predicate(trace_out, check_id="REGIME_WINDOW_WARMUP", passed=start >= 0,
                reason_code="REGIME_WARMUP_INSUFFICIENT", evaluated_at=timestamp + self.interval_seconds,
                evidence={"index":index,"window_start":start,"window_bars":self.window_bars}, decision_index=index):
                result.append(RegimeLabel(SCHEMA, VERSION, self.policy_sha256, timestamp,
                    timestamp + self.interval_seconds, INSUFFICIENT, min(index + 1, self.window_bars),
                    None, None, AUTHORITY))
                continue
            closes = [item[4] for item in bars[start:index + 1]]
            net_return = closes[-1] / closes[0] - 1.0
            path_length = sum(abs(right - left) for left, right in zip(closes, closes[1:]))
            efficiency = abs(closes[-1] - closes[0]) / path_length if path_length else 0.0
            bull = net_return >= self.trend_return_threshold and efficiency >= self.trend_efficiency_min
            if _trace_predicate(trace_out, check_id="REGIME_BULL_CLASSIFIER", passed=bull,
                reason_code="REGIME_BULL_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                evidence={"net_return":net_return,"efficiency_ratio":efficiency}, decision_index=index):
                regime = BULL
            else:
                bear = net_return <= -self.trend_return_threshold and efficiency >= self.trend_efficiency_min
                if _trace_predicate(trace_out, check_id="REGIME_BEAR_CLASSIFIER", passed=bear,
                    reason_code="REGIME_BEAR_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                    evidence={"net_return":net_return,"efficiency_ratio":efficiency}, decision_index=index):
                    regime = BEAR
                else:
                    range_match = abs(net_return) <= self.range_return_max and efficiency <= self.range_efficiency_max
                    if _trace_predicate(trace_out, check_id="REGIME_RANGE_CLASSIFIER", passed=range_match,
                        reason_code="REGIME_RANGE_NOT_MATCHED", evaluated_at=timestamp + self.interval_seconds,
                        evidence={"net_return":net_return,"efficiency_ratio":efficiency}, decision_index=index):
                        regime = RANGE
                    else:
                        _trace_predicate(trace_out, check_id="REGIME_TRANSITION_FALLBACK", passed=True,
                            reason_code=None, evaluated_at=timestamp + self.interval_seconds,
                            evidence={"net_return":net_return,"efficiency_ratio":efficiency}, decision_index=index)
                        regime = TRANSITION
            result.append(RegimeLabel(
                SCHEMA, VERSION, self.policy_sha256, timestamp,
                timestamp + self.interval_seconds, regime, self.window_bars,
                net_return, efficiency, AUTHORITY,
            ))
        return result
