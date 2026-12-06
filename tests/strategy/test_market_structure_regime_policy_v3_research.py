from datetime import datetime, timedelta, timezone
from decimal import Decimal

from forward.market_structure_v1 import SwingPoint, StructureEvent
from forward.market_structure_regime_policy_v3_research import (
    assess_structure_regime_v3_research,
)


NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _s(kind, label, minutes):
    return (SwingPoint(kind, Decimal("100"), NOW - timedelta(minutes=minutes), minutes), label)


def _event(minutes_ago):
    stamp = NOW - timedelta(minutes=minutes_ago)
    return StructureEvent("BOS", "BEARISH", NOW, stamp, Decimal("99"), "TEST")


def _contracting_swings():
    return [
        _s("SWING_HIGH", "HH", 180),
        _s("SWING_LOW", "LL", 165),
        _s("SWING_HIGH", "LH", 90),
        _s("SWING_LOW", "HL", 60),
    ]


def test_old_directional_break_before_contraction_episode_does_not_veto_range():
    result = assess_structure_regime_v3_research(
        _contracting_swings(), [_event(150)], observed_at=NOW,
    )
    assert result["regime"] == "RANGE"
    assert result["evidence"]["active_directional_events"] == []


def test_directional_break_inside_contraction_episode_blocks_range():
    result = assess_structure_regime_v3_research(
        _contracting_swings(), [_event(45)], observed_at=NOW,
    )
    assert result["regime"] == "UNKNOWN"
    assert result["reason_codes"] == [
        "DIRECTIONAL_BREAK_DURING_CURRENT_CONTRACTION_EPISODE"
    ]


def test_uptrend_and_downtrend_classification_remain_unchanged():
    up = [
        _s("SWING_HIGH", "LH", 180), _s("SWING_LOW", "HL", 165),
        _s("SWING_HIGH", "HH", 90), _s("SWING_LOW", "HL", 60),
    ]
    down = [
        _s("SWING_HIGH", "HH", 180), _s("SWING_LOW", "HL", 165),
        _s("SWING_HIGH", "LH", 90), _s("SWING_LOW", "LL", 60),
    ]
    assert assess_structure_regime_v3_research(up, [], observed_at=NOW)["regime"] == "UPTREND"
    assert assess_structure_regime_v3_research(down, [], observed_at=NOW)["regime"] == "DOWNTREND"


def test_future_directional_event_fails_closed():
    import pytest
    future = StructureEvent("BOS", "BULLISH", NOW, NOW + timedelta(minutes=15), Decimal("101"), "FUTURE")
    with pytest.raises(ValueError, match="STRUCTURE_V3_FUTURE_EVENT"):
        assess_structure_regime_v3_research(_contracting_swings(), [future], observed_at=NOW)


def test_invalid_swing_label_fails_closed_instead_of_silently_dropping_evidence():
    import pytest
    malformed = _contracting_swings()
    malformed[-1] = (malformed[-1][0], "NOT_A_STRUCTURE_LABEL")
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_LABEL_INVALID"):
        assess_structure_regime_v3_research(malformed, [], observed_at=NOW)


def test_invalid_swing_kind_fails_closed():
    import pytest
    malformed = _contracting_swings()
    malformed[-1] = (SwingPoint("NOT_A_SWING_KIND", Decimal("100"),
                                NOW - timedelta(minutes=60), 60), "HL")
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_LABEL_INVALID"):
        assess_structure_regime_v3_research(malformed, [], observed_at=NOW)
