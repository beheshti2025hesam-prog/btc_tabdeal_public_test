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
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_KIND_INVALID"):
        assess_structure_regime_v3_research(malformed, [], observed_at=NOW)



def test_supported_non_directional_structure_label_event_is_valid_and_does_not_veto_range():
    label_event = StructureEvent("HH", "NONE", NOW, NOW - timedelta(minutes=120), Decimal("101"), "LABEL")
    result = assess_structure_regime_v3_research(
        _contracting_swings(), [_event(150), label_event], observed_at=NOW,
    )
    assert result["regime"] == "RANGE"
    assert result["evidence"]["active_directional_events"] == []


def test_unknown_event_name_cannot_be_ignored_even_outside_contraction_episode():
    import pytest
    malformed = StructureEvent("SWEEP", "NONE", NOW, NOW - timedelta(minutes=150), Decimal("99"), "UNKNOWN")
    up = [
        _s("SWING_HIGH", "LH", 180), _s("SWING_LOW", "HL", 165),
        _s("SWING_HIGH", "HH", 90), _s("SWING_LOW", "HL", 60),
    ]
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(up, [malformed], observed_at=NOW)


def test_bos_or_choch_with_none_direction_is_rejected_on_contracting_swings():
    import pytest
    malformed = StructureEvent("BOS", "NONE", NOW, NOW - timedelta(minutes=150), Decimal("99"), "NO_DIRECTION")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_structure_label_with_directional_direction_is_rejected():
    import pytest
    malformed = StructureEvent("HH", "BULLISH", NOW, NOW - timedelta(minutes=150), Decimal("99"), "WRONG_PAIR")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_malformed_event_observed_at_is_rejected_before_classification():
    import pytest
    malformed = StructureEvent("BOS", "BEARISH", "not-a-datetime", NOW - timedelta(minutes=150), Decimal("99"), "BAD_TIME")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_OBSERVED_AT_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_naive_event_timestamp_is_rejected():
    import pytest
    malformed = StructureEvent("BOS", "BEARISH", NOW.replace(tzinfo=None), NOW - timedelta(minutes=150), Decimal("99"), "NAIVE_TIME")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_OBSERVED_AT_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_future_event_observed_at_is_rejected_even_when_reference_time_is_old():
    import pytest
    malformed = StructureEvent("BOS", "BEARISH", NOW + timedelta(minutes=1), NOW - timedelta(minutes=150), Decimal("99"), "FUTURE_EVENT_TIME")
    with pytest.raises(ValueError, match="STRUCTURE_V3_FUTURE_EVENT_OBSERVED_AT"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)



def test_unknown_event_name_on_contracting_swings_cannot_be_ignored_into_range():
    import pytest
    malformed = StructureEvent("SWEEP", "NONE", NOW, NOW - timedelta(minutes=45), Decimal("99"), "UNKNOWN")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_malformed_reference_candle_timestamp_is_rejected():
    import pytest
    malformed = StructureEvent("BOS", "BEARISH", NOW, "not-a-datetime", Decimal("99"), "BAD_REFERENCE_TIME")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_TIME_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_naive_reference_candle_timestamp_is_rejected():
    import pytest
    malformed = StructureEvent("BOS", "BEARISH", NOW, NOW.replace(tzinfo=None), Decimal("99"), "NAIVE_REFERENCE_TIME")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_TIME_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)



def test_unhashable_swing_kind_fails_closed_with_stable_error():
    import pytest
    malformed = _contracting_swings()
    swing, label = malformed[-1]
    malformed[-1] = (SwingPoint(["SWING_LOW"], Decimal("100"), NOW - timedelta(minutes=60), 60), label)
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_KIND_INVALID"):
        assess_structure_regime_v3_research(malformed, [], observed_at=NOW)


def test_unhashable_swing_label_fails_closed_with_stable_error():
    import pytest
    malformed = _contracting_swings()
    malformed[-1] = (malformed[-1][0], ["HL"])
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_LABEL_INVALID"):
        assess_structure_regime_v3_research(malformed, [], observed_at=NOW)


def test_unhashable_event_name_fails_closed_with_stable_error():
    import pytest
    malformed = StructureEvent(["BOS"], "BEARISH", NOW, NOW - timedelta(minutes=45), Decimal("99"), "MALFORMED")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_unhashable_event_direction_fails_closed_with_stable_error():
    import pytest
    malformed = StructureEvent("BOS", ["BEARISH"], NOW, NOW - timedelta(minutes=45), Decimal("99"), "MALFORMED")
    with pytest.raises(ValueError, match="STRUCTURE_V3_EVENT_KIND_DIRECTION_INVALID"):
        assess_structure_regime_v3_research(_contracting_swings(), [malformed], observed_at=NOW)


def test_unclassified_swing_is_explicitly_ignored_after_timestamp_validation():
    baseline = assess_structure_regime_v3_research(_contracting_swings(), [], observed_at=NOW)
    extra = _s("SWING_HIGH", "UNCLASSIFIED", 240)
    actual = assess_structure_regime_v3_research([extra, *_contracting_swings()], [], observed_at=NOW)
    assert actual == baseline


def test_invalid_swing_collection_fails_closed():
    import pytest
    with pytest.raises(ValueError, match="STRUCTURE_V3_SWING_COLLECTION_INVALID"):
        assess_structure_regime_v3_research(None, [], observed_at=NOW)
