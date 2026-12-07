"""Exploratory timestamp-aware structural regime policy; not production authority.

Unlike policy v2, this research-only policy scopes BOS/CHOCH vetoes to the
current contracting-structure episode. It is a post-hoc diagnostic hypothesis,
not an accepted policy or validation result.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from .market_structure_v1 import SwingPoint, StructureEvent

VERSION = "hes-market-structure-regime-policy-v3-research.0.1.0"
_VALID_LABELS = {"HH", "HL", "LH", "LL"}
_VALID_SWING_KINDS = {"SWING_HIGH", "SWING_LOW"}
_VALID_STRUCTURE_LABELS = {"HH", "HL", "LH", "LL"}
_VALID_DIRECTIONAL_EVENT_NAMES = {"BOS", "CHOCH"}
_VALID_DIRECTIONS = {"BULLISH", "BEARISH"}
_VALID_INPUT_SWING_LABELS = _VALID_LABELS | {"UNCLASSIFIED"}


def _validate_directional_events(
    directional_events: Sequence[StructureEvent],
    *,
    observed_at: datetime,
) -> tuple[StructureEvent, ...]:
    """Validate the entire event collection before any regime branch can ignore it.

    The only supported non-directional forms are HH/HL/LH/LL labels paired
    with direction NONE. BOS/CHOCH must carry BULLISH or BEARISH direction.
    """
    if not isinstance(directional_events, Sequence) or isinstance(directional_events, (str, bytes)):
        raise ValueError("STRUCTURE_V3_EVENT_COLLECTION_INVALID")
    validated = []
    for event in directional_events:
        if not isinstance(event, StructureEvent):
            raise ValueError("STRUCTURE_V3_EVENT_RECORD_INVALID")
        kind = event.event
        direction = event.direction
        if not isinstance(kind, str) or not isinstance(direction, str):
            raise ValueError("STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID")
        if kind in _VALID_STRUCTURE_LABELS:
            if direction != "NONE":
                raise ValueError("STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID")
        elif kind in _VALID_DIRECTIONAL_EVENT_NAMES:
            if direction not in _VALID_DIRECTIONS:
                raise ValueError("STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID")
        else:
            raise ValueError("STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID")

        event_observed_at = event.observed_at
        if (
            not isinstance(event_observed_at, datetime)
            or event_observed_at.tzinfo is None
            or event_observed_at.utcoffset() is None
        ):
            raise ValueError("STRUCTURE_V3_EVENT_OBSERVED_AT_INVALID")
        if event_observed_at > observed_at:
            raise ValueError("STRUCTURE_V3_FUTURE_EVENT_OBSERVED_AT")

        reference_time = event.reference_candle_time
        if (
            not isinstance(reference_time, datetime)
            or reference_time.tzinfo is None
            or reference_time.utcoffset() is None
        ):
            raise ValueError("STRUCTURE_V3_EVENT_TIME_INVALID")
        if reference_time > observed_at:
            raise ValueError("STRUCTURE_V3_FUTURE_EVENT")
        validated.append(event)
    return tuple(validated)


def assess_structure_regime_v3_research(
    labeled_swings: Sequence[tuple[SwingPoint, str]],
    directional_events: Sequence[StructureEvent],
    *,
    observed_at: datetime,
) -> dict[str, Any]:
    """Classify current structure using timestamped events and a causal episode boundary.

    RANGE requires the latest same-kind structure to be contracting
    (latest high=LH, latest low=HL), with no directional BOS/CHOCH event
    at or after the earlier of those two latest swing timestamps.
    Older directional breaks belong to a prior structural episode and do not
    veto the new contraction. Future/invalid evidence fails closed.
    """
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("STRUCTURE_V3_OBSERVED_AT_MUST_BE_AWARE")
    validated_events = _validate_directional_events(
        directional_events, observed_at=observed_at,
    )
    if not isinstance(labeled_swings, Sequence) or isinstance(labeled_swings, (str, bytes)):
        raise ValueError("STRUCTURE_V3_SWING_COLLECTION_INVALID")
    clean = []
    for item in labeled_swings:
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("STRUCTURE_V3_SWING_RECORD_INVALID")
        swing, label = item
        if not isinstance(swing, SwingPoint):
            raise ValueError("STRUCTURE_V3_SWING_RECORD_INVALID")
        if not isinstance(swing.kind, str) or swing.kind not in _VALID_SWING_KINDS:
            raise ValueError("STRUCTURE_V3_SWING_KIND_INVALID")
        if not isinstance(label, str) or label not in _VALID_INPUT_SWING_LABELS:
            raise ValueError("STRUCTURE_V3_SWING_LABEL_INVALID")
        if (
            not isinstance(swing.candle_time, datetime)
            or swing.candle_time.tzinfo is None
            or swing.candle_time.utcoffset() is None
        ):
            raise ValueError("STRUCTURE_V3_SWING_TIME_INVALID")
        if swing.candle_time > observed_at:
            raise ValueError("STRUCTURE_V3_FUTURE_SWING")
        if label != "UNCLASSIFIED":
            clean.append((swing, label))
    clean.sort(key=lambda item: (item[0].candle_time, item[0].kind))
    recent = clean[-8:]
    highs = [(s, label) for s, label in recent if s.kind == "SWING_HIGH"]
    lows = [(s, label) for s, label in recent if s.kind == "SWING_LOW"]
    evidence = {
        "recent_labels": [label for _, label in recent],
        "recent_high_labels": [label for _, label in highs[-2:]],
        "recent_low_labels": [label for _, label in lows[-2:]],
        "high_swing_count": len(highs),
        "low_swing_count": len(lows),
    }
    if len(highs) < 2 or len(lows) < 2:
        return {"policy_version": VERSION, "regime": "UNKNOWN",
                "reason_codes": ["INSUFFICIENT_HIGH_LOW_SWING_EVIDENCE"], "evidence": evidence}
    latest_high, high_label = highs[-1]
    latest_low, low_label = lows[-1]
    if high_label == "HH" and low_label == "HL":
        regime, reason = "UPTREND", "CONFIRMED_HIGHER_HIGH_HIGHER_LOW_SWING_STRUCTURE"
    elif high_label == "LH" and low_label == "LL":
        regime, reason = "DOWNTREND", "CONFIRMED_LOWER_HIGH_LOWER_LOW_SWING_STRUCTURE"
    elif high_label == "LH" and low_label == "HL":
        episode_start = min(latest_high.candle_time, latest_low.candle_time)
        active = []
        for event in validated_events:
            if event.event in _VALID_DIRECTIONAL_EVENT_NAMES and event.reference_candle_time >= episode_start:
                active.append(event)
        evidence.update({
            "contraction_episode_start": episode_start.isoformat(),
            "active_directional_events": [
                {"event": event.event, "direction": event.direction,
                 "reference_candle_time": event.reference_candle_time.isoformat()}
                for event in active
            ],
        })
        if active:
            regime, reason = "UNKNOWN", "DIRECTIONAL_BREAK_DURING_CURRENT_CONTRACTION_EPISODE"
        else:
            regime, reason = "RANGE", "CONTRACTING_HIGH_LOW_STRUCTURE_WITH_NO_BREAK_IN_CURRENT_EPISODE"
    else:
        regime, reason = "UNKNOWN", "MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE"
    return {"policy_version": VERSION, "regime": regime,
            "reason_codes": [reason], "evidence": evidence}
