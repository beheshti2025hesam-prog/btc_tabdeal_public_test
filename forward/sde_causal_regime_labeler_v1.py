"""Research-only causal multi-timeframe regime labels; no strategy authority."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Mapping

from .universal_indicator_engine_v1 import (
    ENGINE_VERSION,
    REGIME_POLICY,
    build_snapshot,
)

VERSION = "hes-sde-causal-regime-labeler-v1.2.0"
CONSENSUS_POLICY = {
    "anchor_timeframe": "4h",
    "decision_time_anchor": "latest_closed_15m_close",
    "lookback_bars_per_timeframe": 240,
    "minimum_closed_bars_per_timeframe": 220,
    "secondary_timeframes": ["1h", "15m"],
    "directional_secondary_role": "must_not_show_opposite_directional_label",
    "lower_timeframe_role": "1h_and_15m_non_opposition_not_unanimous_confirmation",
    "directional_anchor_labels": ["BULLISH", "BEARISH"],
    "directional_lower_timeframe_allowed": ["BULLISH", "RANGE", "TRANSITION"],
    "directional_opposing_lower_timeframe_blocks": True,
    "range_anchor_labels": ["RANGE", "TRANSITION"],
    "range_lower_timeframe_allowed": ["RANGE", "TRANSITION"],
    "unknown_when_anchor_is_transition_or_unknown": True,
}
SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400}
LOOKBACK_BARS = 240
MINIMUM_BARS = int(REGIME_POLICY["minimum_bars"])


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _decision_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("SDE_DECISION_TIME_MUST_BE_TIMEZONE_AWARE")
    return value.astimezone(timezone.utc)


def _causal_closed_window(
    rows: Any, *, timeframe: str, decision_epoch: int,
) -> list[dict[str, Any]]:
    seconds = TIMEFRAME_SECONDS[timeframe]
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("SDE_CLOSED_CANDLES_REQUIRED:" + timeframe)
    selected: list[dict[str, Any]] = []
    previous_open: int | None = None
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("SDE_CANDLE_ROW_INVALID:" + timeframe)
        if row.get("source") != SOURCE or row.get("symbol") != SYMBOL or row.get("timeframe") != timeframe:
            raise ValueError("SDE_CANDLE_IDENTITY_MISMATCH:" + timeframe)
        opened, closed_at = row.get("open_time"), row.get("close_time")
        if (isinstance(opened, bool) or not isinstance(opened, int)
                or isinstance(closed_at, bool) or not isinstance(closed_at, int)):
            raise ValueError("SDE_CANDLE_TIMESTAMP_INVALID:" + timeframe)
        if opened % seconds != 0 or closed_at != opened + seconds:
            raise ValueError("SDE_CANDLE_TIME_BOUNDARY_INVALID:" + timeframe)
        if previous_open is not None and opened <= previous_open:
            raise ValueError("SDE_CANDLE_ORDER_INVALID:" + timeframe)
        previous_open = opened
        if closed_at > decision_epoch:
            continue
        if row.get("closed") is not True:
            raise ValueError("SDE_UNCLOSED_CANDLE_AT_DECISION:" + timeframe)
        if selected and opened != selected[-1]["open_time"] + seconds:
            raise ValueError("SDE_CANDLE_GAP_OR_DUPLICATE:" + timeframe)
        normalized = dict(row)
        for key in ("open", "high", "low", "close"):
            try:
                value = float(row.get(key))
            except (TypeError, ValueError) as exc:
                raise ValueError("SDE_CANDLE_OHLC_INVALID:" + timeframe) from exc
            if not math.isfinite(value) or value <= 0:
                raise ValueError("SDE_CANDLE_OHLC_INVALID:" + timeframe)
            normalized[key] = value
        for key in ("volume", "quote_volume"):
            raw_value = row.get(key)
            if raw_value is None:
                normalized[key] = None
                continue
            try:
                value = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError("SDE_CANDLE_VOLUME_INVALID:" + timeframe) from exc
            if not math.isfinite(value) or value < 0:
                raise ValueError("SDE_CANDLE_VOLUME_INVALID:" + timeframe)
            normalized[key] = value
        selected.append(normalized)
    if len(selected) < MINIMUM_BARS:
        raise ValueError("SDE_INSUFFICIENT_CLOSED_CANDLES:" + timeframe)
    if timeframe == "15m" and selected[-1]["close_time"] != decision_epoch:
        raise ValueError("SDE_DECISION_TIME_NOT_15M_CLOSE")
    return selected[-LOOKBACK_BARS:]


def label_causal_regime(
    *,
    data: Mapping[str, Any],
    decision_time: datetime,
) -> dict[str, Any]:
    """Label BULL/BEAR/RANGE only when all three causal timeframe assessments agree.

    The existing Universal Indicator Engine is reused without changing its
    frozen REGIME_POLICY. Mixed/transitioning evidence is UNKNOWN, not forced
    into a tradable regime.
    """
    decision = _decision_datetime(decision_time)
    decision_epoch = int(decision.timestamp())
    if not isinstance(data, Mapping) or data.get("source") != SOURCE or data.get("symbol") != SYMBOL:
        raise ValueError("SDE_CANONICAL_MARKET_IDENTITY_REQUIRED")
    timeframe_rows = data.get("timeframes")
    if not isinstance(timeframe_rows, Mapping):
        raise ValueError("SDE_TIMEFRAME_SNAPSHOT_REQUIRED")

    snapshots = {}
    manifest_rows = {}
    for timeframe in ("15m", "1h", "4h"):
        window = _causal_closed_window(
            timeframe_rows.get(timeframe),
            timeframe=timeframe,
            decision_epoch=decision_epoch,
        )
        manifest_rows[timeframe] = [{
            "open_time": row["open_time"],
            "close_time": row["close_time"],
            "open": row["open"], "high": row["high"], "low": row["low"],
            "close": row["close"], "volume": row.get("volume"),
            "quote_volume": row.get("quote_volume"), "closed": row["closed"],
        } for row in window]
        snapshots[timeframe] = build_snapshot(
            window,
            venue="gateio",
            market="spot",
            symbol=SYMBOL,
            timeframe=timeframe,
            regime_policy=dict(REGIME_POLICY),
            volume_semantics_qualified=False,
        )

    raw_labels = {timeframe: snapshots[timeframe].regime.label for timeframe in ("15m", "1h", "4h")}
    anchor = raw_labels["4h"]
    confirm = raw_labels["1h"]
    trigger = raw_labels["15m"]
    lower = (confirm, trigger)
    if anchor == "BULLISH" and all(value in ("BULLISH", "RANGE", "TRANSITION") for value in lower):
        label = "BULL"
        reasons = ["4H_BULLISH_ANCHOR", "NO_LOWER_TIMEFRAME_BEARISH_VETO"]
    elif anchor == "BEARISH" and all(value in ("BEARISH", "RANGE", "TRANSITION") for value in lower):
        label = "BEAR"
        reasons = ["4H_BEARISH_ANCHOR", "NO_LOWER_TIMEFRAME_BULLISH_VETO"]
    elif anchor in ("RANGE", "TRANSITION") and all(
        value in ("RANGE", "TRANSITION") for value in lower
    ):
        label = "RANGE"
        reasons = ["4H_NON_DIRECTIONAL_ANCHOR", "LOWER_TIMEFRAMES_NON_DIRECTIONAL"]
    elif "UNKNOWN" in raw_labels.values():
        label = "UNKNOWN"
        reasons = ["REGIME_FEATURES_UNAVAILABLE"]
    elif anchor == "TRANSITION":
        label = "UNKNOWN"
        reasons = ["4H_REGIME_TRANSITION"]
    elif anchor == "RANGE" and any(value in ("BULLISH", "BEARISH") for value in lower):
        label = "UNKNOWN"
        reasons = ["LOWER_TIMEFRAME_DIRECTIONAL_CONFLICT_WITH_4H_RANGE"]
    elif anchor == "BULLISH" and "BEARISH" in lower:
        label = "UNKNOWN"
        reasons = ["LOWER_TIMEFRAME_BEARISH_VETO"]
    elif anchor == "BEARISH" and "BULLISH" in lower:
        label = "UNKNOWN"
        reasons = ["LOWER_TIMEFRAME_BULLISH_VETO"]
    else:
        label = "UNKNOWN"
        reasons = ["REGIME_EVIDENCE_UNRESOLVED"]

    timeframe_evidence = {}
    for timeframe, snapshot in snapshots.items():
        last_bar = manifest_rows[timeframe][-1]
        timeframe_evidence[timeframe] = {
            "label": snapshot.regime.label,
            "evidence_confidence": snapshot.regime.evidence_confidence,
            "scores": dict(snapshot.regime.scores),
            "reason_codes": list(snapshot.regime.reason_codes),
            "candle_count": snapshot.candle_count,
            "first_open_time": manifest_rows[timeframe][0]["open_time"],
            "last_closed_open_time": last_bar["open_time"],
            "last_closed_close_time": last_bar["close_time"],
        }

    policy = dict(REGIME_POLICY)
    consensus_policy = dict(CONSENSUS_POLICY)
    return {
        "schema": "hes.sde_causal_regime_label.v1",
        "labeler_version": VERSION,
        "decision_time": decision.isoformat(),
        "source": SOURCE,
        "symbol": SYMBOL,
        "label": label,
        "reason_codes": reasons,
        "timeframe_evidence": timeframe_evidence,
        "indicator_regime_policy": policy,
        "indicator_regime_policy_sha256": _canonical_sha256(policy),
        "consensus_policy": consensus_policy,
        "consensus_policy_sha256": _canonical_sha256(consensus_policy),
        "indicator_engine_version": ENGINE_VERSION,
        "input_sha256": _canonical_sha256({
            "source": SOURCE, "symbol": SYMBOL,
            "decision_time": decision.isoformat(),
            "timeframes": manifest_rows,
        }),
        "causality": {
            "closed_candles_only": True,
            "future_rows_ignored": True,
            "decision_time_filter": "close_time <= decision_time",
            "uses_strategy_outcomes": False,
            "uses_volume_for_regime": False,
        },
        "is_predictive_probability": False,
        "research_only": True,
        "production_authority": False,
        "mother_decision_authority": False,
        "signal_generation_enabled": False,
        "risk_gate_bypass": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
