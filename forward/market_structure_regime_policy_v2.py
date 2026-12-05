"""Versioned structural-regime policy using swing direction and confirmed BOS/CHOCH sequence."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

VERSION = "hes-market-structure-regime-policy-v2.0.0"
_VALID_LABELS = {"HH", "HL", "LH", "LL"}


def assess_structure_regime_v2(
    labels: Sequence[str],
    directional_events: Sequence[str],
) -> dict[str, Any]:
    """Classify directional structure without treating mixed HH/LL as a range.

    Directional states require both the latest same-kind swing labels and a
    recent BOS/CHOCH sequence with at least two of the last three events aligned
    and the latest event in the same direction. RANGE is reserved for a contracting
    high/low structure with no directional break event. Ambiguous/expanding
    structures remain UNKNOWN (fail closed).
    """
    clean_labels = [value for value in labels if isinstance(value, str) and value in _VALID_LABELS]
    recent_labels = clean_labels[-8:]
    high_labels = [value for value in recent_labels if value in ("HH", "LH")]
    low_labels = [value for value in recent_labels if value in ("HL", "LL")]

    directions = []
    for event in directional_events:
        if not isinstance(event, str):
            continue
        if event.endswith("_BULLISH"):
            directions.append("BULLISH")
        elif event.endswith("_BEARISH"):
            directions.append("BEARISH")
    recent_directions = directions[-3:]

    evidence = {
        "recent_labels": recent_labels,
        "recent_high_labels": high_labels[-2:],
        "recent_low_labels": low_labels[-2:],
        "recent_directional_events": recent_directions,
        "high_swing_count": len(high_labels),
        "low_swing_count": len(low_labels),
    }

    if len(high_labels) < 2 or len(low_labels) < 2:
        return {
            "policy_version": VERSION,
            "regime": "UNKNOWN",
            "reason_codes": ["INSUFFICIENT_HIGH_LOW_SWING_EVIDENCE"],
            "evidence": evidence,
        }

    latest_high = high_labels[-1]
    latest_low = low_labels[-1]

    if latest_high == "HH" and latest_low == "HL":
        if len(recent_directions) >= 3 and recent_directions[-1] == "BULLISH" and recent_directions.count("BULLISH") >= 2:
            return {
                "policy_version": VERSION,
                "regime": "UPTREND",
                "reason_codes": ["CONFIRMED_HIGHER_HIGH_HIGHER_LOW_AND_BULLISH_BREAK_CONSENSUS"],
                "evidence": evidence,
            }
        return {
            "policy_version": VERSION,
            "regime": "UNKNOWN",
            "reason_codes": ["BULLISH_SWING_STRUCTURE_WITHOUT_ALIGNED_BREAK_CONSENSUS"],
            "evidence": evidence,
        }

    if latest_high == "LH" and latest_low == "LL":
        if len(recent_directions) >= 3 and recent_directions[-1] == "BEARISH" and recent_directions.count("BEARISH") >= 2:
            return {
                "policy_version": VERSION,
                "regime": "DOWNTREND",
                "reason_codes": ["CONFIRMED_LOWER_HIGH_LOWER_LOW_AND_BEARISH_BREAK_CONSENSUS"],
                "evidence": evidence,
            }
        return {
            "policy_version": VERSION,
            "regime": "UNKNOWN",
            "reason_codes": ["BEARISH_SWING_STRUCTURE_WITHOUT_ALIGNED_BREAK_CONSENSUS"],
            "evidence": evidence,
        }

    if latest_high == "LH" and latest_low == "HL" and not recent_directions:
        return {
            "policy_version": VERSION,
            "regime": "RANGE",
            "reason_codes": ["CONTRACTING_HIGH_LOW_STRUCTURE_WITHOUT_DIRECTIONAL_BREAK"],
            "evidence": evidence,
        }

    return {
        "policy_version": VERSION,
        "regime": "UNKNOWN",
        "reason_codes": ["MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE"],
        "evidence": evidence,
    }


def infer_structure_regime_v2(
    labels: Sequence[str],
    directional_events: Sequence[str],
) -> str:
    """Convenience wrapper returning only the structural regime label."""
    return str(assess_structure_regime_v2(labels, directional_events)["regime"])
