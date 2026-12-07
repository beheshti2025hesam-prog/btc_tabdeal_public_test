from datetime import datetime, timedelta, timezone
from decimal import Decimal

from forward.market_structure_v1 import SwingPoint
from scripts.audit_range_mother_structure_alignment_v1 import build_causal_structure_evidence


def test_historical_replay_rebuilds_events_at_snapshot_observed_at():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    swings = (
        SwingPoint("SWING_HIGH", Decimal("100"), start, 1),
        SwingPoint("SWING_LOW", Decimal("90"), start + timedelta(minutes=15), 2),
        SwingPoint("SWING_HIGH", Decimal("105"), start + timedelta(minutes=30), 3),
        SwingPoint("SWING_LOW", Decimal("95"), start + timedelta(minutes=45), 4),
        SwingPoint("SWING_HIGH", Decimal("110"), start + timedelta(minutes=60), 5),
    )
    labeled = (
        (swings[0], "HH"),
        (swings[1], "HL"),
        (swings[2], "HH"),
        (swings[3], "HL"),
        (swings[4], "HH"),
    )
    available = tuple(swing.candle_time + timedelta(minutes=30) for swing in swings)
    snapshot_time = start + timedelta(minutes=90)

    causal_labeled, directional = build_causal_structure_evidence(
        swings, labeled, available, snapshot_time,
    )

    assert len(causal_labeled) == 5
    assert directional
    assert all(event.observed_at == snapshot_time for event in directional)
    assert all(event.reference_candle_time <= snapshot_time for event in directional)


def test_historical_replay_excludes_swings_not_yet_confirmed():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    swings = (
        SwingPoint("SWING_HIGH", Decimal("100"), start, 1),
        SwingPoint("SWING_LOW", Decimal("90"), start + timedelta(minutes=15), 2),
        SwingPoint("SWING_HIGH", Decimal("105"), start + timedelta(minutes=30), 3),
    )
    labeled = tuple((s, "HH" if s.kind == "SWING_HIGH" else "HL") for s in swings)
    available = tuple(swing.candle_time + timedelta(minutes=30) for swing in swings)
    snapshot_time = start + timedelta(minutes=45)

    causal_labeled, directional = build_causal_structure_evidence(
        swings, labeled, available, snapshot_time,
    )

    assert len(causal_labeled) == 2
    assert directional == ()
