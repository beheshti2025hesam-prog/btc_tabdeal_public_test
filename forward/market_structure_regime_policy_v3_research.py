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
    clean = []
    for item in labeled_swings:
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("STRUCTURE_V3_SWING_RECORD_INVALID")
        swing, label = item
        if not isinstance(swing, SwingPoint):
            raise ValueError("STRUCTURE_V3_SWING_RECORD_INVALID")
        if swing.kind not in _VALID_SWING_KINDS or label not in _VALID_LABELS:
            raise ValueError("STRUCTURE_V3_SWING_LABEL_INVALID")
        if (
            not isinstance(swing.candle_time, datetime)
            or swing.candle_time.tzinfo is None
            or swing.candle_time.utcoffset() is None
        ):
            raise ValueError("STRUCTURE_V3_SWING_TIME_INVALID")
        if swing.candle_time > observed_at:
            raise ValueError("STRUCTURE_V3_FUTURE_SWING")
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
        for event in directional_events:
            if not isinstance(event, StructureEvent):
                raise ValueError("STRUCTURE_V3_EVENT_RECORD_INVALID")
            if event.event not in ("BOS", "CHOCH") or event.direction not in ("BULLISH", "BEARISH"):
                continue
            if (
                not isinstance(event.reference_candle_time, datetime)
                or event.reference_candle_time.tzinfo is None
                or event.reference_candle_time.utcoffset() is None
            ):
                raise ValueError("STRUCTURE_V3_EVENT_TIME_INVALID")
            if event.reference_candle_time > observed_at:
                raise ValueError("STRUCTURE_V3_FUTURE_EVENT")
            if event.reference_candle_time >= episode_start:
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
