from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import forward.strategy_gate_pipeline_v1 as pipeline
from forward.market_structure_regime_policy_v2 import (
    VERSION,
    assess_structure_regime_v2,
    infer_structure_regime_v2,
)


CURRENT_BEARISH_LABELS = ["HH", "LL", "LH", "HH", "HL", "HH", "LH", "LL"]
CURRENT_BEARISH_EVENTS = ["CHOCH_BEARISH", "BOS_BEARISH", "CHOCH_BEARISH"]


def test_current_mother_swing_sequence_is_bearish_when_recent_breaks_confirm():
    result = assess_structure_regime_v2(CURRENT_BEARISH_LABELS, CURRENT_BEARISH_EVENTS)

    assert result["regime"] == "DOWNTREND"
    assert result["policy_version"] == VERSION
    assert result["reason_codes"] == [
        "CONFIRMED_LOWER_HIGH_LOWER_LOW_SWING_STRUCTURE"
    ]


def test_uptrend_requires_higher_high_higher_low_structure_with_separate_break_evidence():
    labels = ["LL", "HH", "HL", "LH", "HH", "HL"]
    events = ["BOS_BULLISH", "CHOCH_BULLISH", "BOS_BULLISH"]

    assert infer_structure_regime_v2(labels, events) == "UPTREND"


def test_contracting_range_requires_lower_high_higher_low_and_no_directional_break():
    labels = ["HH", "LL", "LH", "HL"]

    assert infer_structure_regime_v2(labels, []) == "RANGE"


def test_mixed_higher_high_lower_low_is_not_mislabelled_as_range():
    labels = ["HH", "LL", "HH", "LL"]

    result = assess_structure_regime_v2(labels, [])

    assert result["regime"] == "UNKNOWN"
    assert result["reason_codes"] == ["MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE"]


def test_bearish_swing_regime_is_separate_from_confirmation_events():
    labels = ["HH", "LL", "LH", "LL"]
    events = ["BOS_BULLISH", "CHOCH_BEARISH", "BOS_BULLISH"]

    result = assess_structure_regime_v2(labels, events)
    assert result["regime"] == "DOWNTREND"
    assert result["evidence"]["recent_directional_events"] == ["BULLISH", "BEARISH", "BULLISH"]


def test_bearish_swing_regime_does_not_require_bos_choch_to_be_repeated():
    labels = ["HH", "LL", "LH", "LL"]

    assert infer_structure_regime_v2(labels, []) == "DOWNTREND"


def test_insufficient_same_kind_swings_fail_closed():
    assert infer_structure_regime_v2(["HH", "LL"], ["BOS_BEARISH"]) == "UNKNOWN"


def test_inspect_structure_uses_v2_regime_policy(monkeypatch):
    labels = list(CURRENT_BEARISH_LABELS)
    fake_swings = [
        SimpleNamespace(kind="SWING_HIGH", price=Decimal("44950")),
        SimpleNamespace(kind="SWING_LOW", price=Decimal("42004.5")),
    ]
    reference_time = datetime(2026, 12, 5, 11, 30, tzinfo=timezone.utc)
    causal_time = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    fake_events = [
        SimpleNamespace(event="CHOCH", direction="BEARISH", reference_candle_time=reference_time,
                        causally_confirmed_at=causal_time, observed_at=datetime(2026, 12, 5, 12, 15, tzinfo=timezone.utc),
                        reference_price=Decimal("43000"), reason="TEST_FIXTURE"),
        SimpleNamespace(event="BOS", direction="BEARISH", reference_candle_time=reference_time,
                        causally_confirmed_at=causal_time, observed_at=datetime(2026, 12, 5, 12, 15, tzinfo=timezone.utc),
                        reference_price=Decimal("43000"), reason="TEST_FIXTURE"),
        SimpleNamespace(event="CHOCH", direction="BEARISH", reference_candle_time=reference_time,
                        causally_confirmed_at=causal_time, observed_at=datetime(2026, 12, 5, 12, 15, tzinfo=timezone.utc),
                        reference_price=Decimal("43000"), reason="TEST_FIXTURE"),
    ]
    monkeypatch.setattr(pipeline, "confirm_swings_v1", lambda candles, observed_at: fake_swings)
    monkeypatch.setattr(
        pipeline,
        "label_confirmed_swings_v1",
        lambda swings: [(swings[0], label) for label in labels],
    )
    monkeypatch.setattr(
        pipeline,
        "build_structure_events_v1",
        lambda swings, observed_at: fake_events,
    )

    close_time = 1_796_472_900
    rows = [{
        "open_time": close_time - 900,
        "close_time": close_time,
        "open": 43000.0,
        "high": 43100.0,
        "low": 42900.0,
        "close": 43050.0,
        "volume": 10.0,
        "closed": True,
    }]
    structure = pipeline.inspect_structure(
        rows, datetime.fromtimestamp(close_time, timezone.utc)
    )

    assert structure["status"] == "OBSERVED"
    assert structure["regime"] == "DOWNTREND"
    assert structure["regime_policy_version"] == VERSION
    assert structure["regime_evidence"]["evidence"]["recent_directional_events"] == [
        "BEARISH", "BEARISH", "BEARISH"
    ]
    assert structure["event_evidence"][0]["reference_candle_time"] == reference_time.isoformat()
    assert structure["event_evidence"][0]["causally_confirmed_at"] == causal_time.isoformat()
    assert structure["event_evidence"][0]["observed_at"] == datetime(2026, 12, 5, 12, 15, tzinfo=timezone.utc).isoformat()


def test_current_live_mixed_swing_sequence_with_breaks_fails_closed_as_unknown():
    labels = ["LL", "LH", "LL", "LH", "LL", "HH", "HL", "LH"]
    events = ["CHOCH_BEARISH", "BOS_BEARISH", "CHOCH_BULLISH"]

    result = assess_structure_regime_v2(labels, events)

    assert result["regime"] == "UNKNOWN"
    assert result["reason_codes"] == ["MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE"]
    assert result["evidence"]["recent_directional_events"] == ["BEARISH", "BEARISH", "BULLISH"]
