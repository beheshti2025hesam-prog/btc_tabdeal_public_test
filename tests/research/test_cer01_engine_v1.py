from __future__ import annotations

import json
import pytest

import research.cer01.engine as cer01_engine
from forward.universal_indicator_engine_v1 import OHLCVBar, calculate_atr_series, calculate_indicators, normalize_bars
from research.cer01.engine import (
    AUTHORITY, DetectionResult, ResearchEvent, append_detection_journal, append_research_journal, detect_events, detection_journal_records, jsonl_record, resolve_bar, resolve_event,
)


def bars(n=40):
    return [OHLCVBar(i * 900, 100.0, 101.0, 99.0, 100.0, closed=True) for i in range(n)]


def seeded_compression():
    # A wide range exits the prior Donchian window; compression is first
    # observable at index 21, not at the left edge of the supplied history.
    data = bars(22)
    data[0] = OHLCVBar(0, 100.0, 110.0, 90.0, 100.0, closed=True)
    return data


def quiet_after_seed(count):
    return [OHLCVBar((22 + i) * 900, 100.0, 101.0, 99.0, 100.0, closed=True)
            for i in range(count)]


def test_shared_normalizer_rejects_bad_ohlc():
    with pytest.raises(ValueError, match="invalid_ohlc"):
        normalize_bars([{"timestamp": 0, "open": 100, "high": 99,
                         "low": 98, "close": 100, "closed": True}])


def test_shared_normalizer_ignores_open_candle():
    data = bars(20) + [OHLCVBar(20 * 900, 100, 101, 99, 100, closed=False)]
    assert len(normalize_bars(data)) == 20


def test_detector_fails_closed_on_gap():
    from research.cer01.engine import detect_events
    data = bars(30)
    data[10] = OHLCVBar(10 * 900 + 1, 100, 101, 99, 100)
    with pytest.raises(ValueError, match="candle_gap_detected"):
        detect_events(data)


def test_stop_first_on_same_bar_long():
    b = OHLCVBar(0, 100, 111, 89, 100)
    assert resolve_bar("LONG", 90, 110, b) == {"outcome": "STOP", "fill": 90}


def test_stop_gap_fills_adversely_long_and_short():
    long_bar = OHLCVBar(0, 85, 92, 80, 90)
    short_bar = OHLCVBar(0, 115, 120, 108, 110)
    assert resolve_bar("LONG", 90, 110, long_bar)["fill"] == 85
    assert resolve_bar("SHORT", 110, 90, short_bar)["fill"] == 115


def test_target_gap_never_improves_fill():
    b = OHLCVBar(0, 115, 120, 112, 118)
    assert resolve_bar("LONG", 90, 110, b) == {"outcome": "TARGET", "fill": 110}


def test_journal_is_deterministic_and_authority_disabled(tmp_path):
    record = {"event_id": "x", "authority": {"execution_enabled": True}}
    first = jsonl_record(record)
    assert first == jsonl_record(record)
    payload = json.loads(first)
    assert payload["authority"] == AUTHORITY
    path = tmp_path / "research" / "events.jsonl"
    assert append_research_journal(path, [record]) == 1
    assert path.read_text().count("\n") == 1
    assert json.loads(path.read_text())["authority"]["orders_placed"] is False

def sample_event():
    return ResearchEvent(
        schema="hes.cer01.research_event.v1", engine_version="cer-01.1.0",
        episode_start_ts=0, expansion_ts=900, retest_ts=1800, entry_ts=2700,
        direction="LONG", boundary=100.0, entry=101.0, stop=99.0,
        target=105.0, risk=2.0,
    )


def test_32_bar_resolution_and_censoring():
    event = sample_event()
    quiet = [OHLCVBar(2700 + i * 900, 101, 102, 100, 101) for i in range(32)]
    result = resolve_event(event, quiet)
    assert result["outcome"] == "CENSORED"
    assert result["censored"] is True
    target_bar = OHLCVBar(2700, 101, 106, 100, 105)
    resolved = resolve_event(event, [target_bar])
    assert resolved["outcome"] == "TARGET"
    assert resolved["gross_r"] == 2.0


def test_resolution_rejects_non_frozen_horizon():
    with pytest.raises(ValueError, match="max_horizon_is_frozen"):
        resolve_event(sample_event(), [], max_bars=64)

def test_causal_compression_expansion_retest_and_next_open_entry():
    data = seeded_compression()
    data.extend([
        OHLCVBar(22 * 900, 100, 101.4, 99.8, 101.3),
        OHLCVBar(23 * 900, 101.2, 101.5, 101.0, 101.1),
        OHLCVBar(24 * 900, 101.2, 101.6, 101.1, 101.4),
    ])
    result = detect_events(data)
    assert len(result.events) == 1
    event = result.events[0]
    assert event.direction == "LONG"
    assert event.expansion_ts == 22 * 900
    assert event.retest_ts == 23 * 900
    assert event.entry_ts == 24 * 900
    assert event.entry == 101.2
    assert result.authority == AUTHORITY

def test_resolution_ignores_gap_after_frozen_32_bar_horizon():
    event = sample_event()
    quiet = [OHLCVBar(2700 + i * 900, 101, 102, 100, 101) for i in range(32)]
    quiet.append(OHLCVBar(2700 + 34 * 900, 101, 102, 100, 101))
    result = resolve_event(event, quiet)
    assert result["outcome"] == "CENSORED"
    assert result["bars_observed"] == 32


def test_resolution_rejects_invalid_risk_geometry():
    event = sample_event()
    invalid = ResearchEvent(
        schema=event.schema, engine_version=event.engine_version,
        episode_start_ts=event.episode_start_ts, expansion_ts=event.expansion_ts,
        retest_ts=event.retest_ts, entry_ts=event.entry_ts,
        direction=event.direction, boundary=event.boundary, entry=event.entry,
        stop=event.entry + 1, target=event.target, risk=event.risk,
    )
    with pytest.raises(ValueError, match="invalid_event_geometry"):
        resolve_event(invalid, [OHLCVBar(2700, 101, 102, 100, 101)])

def test_short_side_expansion_retest_and_next_open_entry():
    data = seeded_compression()
    data.extend([
        OHLCVBar(22 * 900, 100, 100.2, 98.6, 98.7),
        OHLCVBar(23 * 900, 98.8, 99.0, 98.5, 98.8),
        OHLCVBar(24 * 900, 98.7, 98.9, 98.4, 98.6),
    ])
    result = detect_events(data)
    assert len(result.events) == 1
    event = result.events[0]
    assert event.direction == "SHORT"
    assert event.expansion_ts == 22 * 900
    assert event.retest_ts == 23 * 900
    assert event.entry_ts == 24 * 900
    assert event.entry == 98.7
    assert event.target < event.entry < event.stop


def test_expansion_threshold_is_inclusive_and_future_append_does_not_rewrite_event():
    data = seeded_compression()
    data.extend([
        OHLCVBar(22 * 900, 100, 101.3, 99.8, 101.2),
        OHLCVBar(23 * 900, 101.2, 101.5, 101.0, 101.1),
        OHLCVBar(24 * 900, 101.2, 101.6, 101.1, 101.4),
    ])
    first = detect_events(data)
    extended = data + [
        OHLCVBar(25 * 900, 101.4, 102, 101, 101.8),
        OHLCVBar(26 * 900, 101.8, 102.2, 101.4, 102.0),
    ]
    second = detect_events(extended)
    assert len(first.events) == 1
    assert second.events[0] == first.events[0]


def test_short_stop_first_and_adverse_gap():
    same_bar = OHLCVBar(0, 100, 111, 89, 100)
    assert resolve_bar("SHORT", 110, 90, same_bar) == {"outcome": "STOP", "fill": 110}
    target_gap = OHLCVBar(0, 85, 88, 80, 84)
    assert resolve_bar("SHORT", 110, 90, target_gap) == {"outcome": "TARGET", "fill": 90}

def test_shared_atr_series_matches_existing_indicator_snapshots():
    data = bars(60)
    series = calculate_atr_series(data, 14)
    for end in (15, 16, 20, 32, 60):
        expected = calculate_indicators(data[:end])["atr_14"]
        assert expected.status == "READY"
        assert series[end - 1] == pytest.approx(expected.value)


def test_shared_atr_series_rejects_invalid_period():
    with pytest.raises(ValueError, match="invalid_atr_period"):
        calculate_atr_series(bars(20), 0)

def test_incomplete_expansion_and_retest_windows_are_censored():
    no_expansion_yet = detect_events(seeded_compression())
    assert no_expansion_yet.invalidations[0]["reason"] == "EXPANSION_WINDOW_INCOMPLETE"
    assert no_expansion_yet.invalidations[0]["status"] == "CENSORED"

    expansion_data = seeded_compression() + [
        OHLCVBar(22 * 900, 100, 101.4, 99.8, 101.3),
        OHLCVBar(23 * 900, 101.6, 101.7, 101.6, 101.65),
    ]
    pending_retest = detect_events(expansion_data)
    assert pending_retest.invalidations[0]["reason"] == "RETEST_WINDOW_INCOMPLETE"
    assert pending_retest.invalidations[0]["status"] == "CENSORED"


def test_completed_compression_without_expansion_is_invalidated():
    result = detect_events(seeded_compression() + quiet_after_seed(8))
    assert result.invalidations[0]["reason"] == "NO_EXPANSION_WITHIN_8_BARS"
    assert result.invalidations[0]["status"] == "INVALIDATED"

def test_outcome_before_later_gap_is_not_censored():
    event = sample_event()
    target = OHLCVBar(2700, 101, 106, 100, 105)
    later_gap = OHLCVBar(2700 + 2 * 900, 101, 102, 100, 101)
    result = resolve_event(event, [target, later_gap])
    assert result["outcome"] == "TARGET"
    assert result["bars_held"] == 1


def test_gap_before_any_outcome_is_censored():
    event = sample_event()
    first = OHLCVBar(2700, 101, 102, 100, 101)
    second = OHLCVBar(2700 + 900, 101, 102, 100, 101)
    gap = OHLCVBar(2700 + 3 * 900, 101, 106, 100, 105)
    result = resolve_event(event, [first, second, gap])
    assert result["outcome"] == "CENSORED"
    assert result["reason"] == "CANDLE_GAP"



def test_left_censored_compression_does_not_seed_an_episode():
    result = detect_events(bars(40))
    assert result.events == ()
    assert result.invalidations == ()



def test_detection_journal_persists_candidates_and_invalidations_idempotently(tmp_path):
    event = sample_event()
    result = DetectionResult(
        events=(event,),
        invalidations=(
            {"episode_start_ts": 3600, "reason": "NO_EXPANSION_WITHIN_8_BARS", "status": "INVALIDATED"},
            {"episode_start_ts": 4500, "reason": "RETEST_WINDOW_INCOMPLETE", "status": "CENSORED"},
        ),
        authority=dict(AUTHORITY),
    )
    records = detection_journal_records(result)
    assert [row["record_type"] for row in records].count("CANDIDATE") == 1
    assert [row["record_type"] for row in records].count("INVALIDATION") == 2
    assert all(row["authority"] == AUTHORITY for row in records)
    assert len({row["record_id"] for row in records}) == 3

    path = tmp_path / "cer01" / "research.jsonl"
    assert append_detection_journal(path, result) == 3
    assert append_detection_journal(path, result) == 0
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 3
    assert {row["status"] for row in rows if row["record_type"] == "INVALIDATION"} == {"INVALIDATED", "CENSORED"}


def test_detection_journal_fails_closed_on_corrupt_existing_file(tmp_path):
    path = tmp_path / "corrupt.jsonl"
    path.write_text("{not-json}\\n")
    result = DetectionResult(events=(sample_event(),), invalidations=(), authority=dict(AUTHORITY))
    with pytest.raises(ValueError, match="journal_corrupt_line:1"):
        append_detection_journal(path, result)



def test_overlapping_episode_windows_do_not_duplicate_same_breakout(monkeypatch):
    data = bars(32)
    data[25] = OHLCVBar(25 * 900, 100.0, 102.5, 100.0, 102.0)
    data[26] = OHLCVBar(26 * 900, 101.2, 101.6, 101.0, 101.3)
    data[27] = OHLCVBar(27 * 900, 101.3, 101.7, 101.2, 101.5)

    # Model two distinct compression onsets whose forward windows both see
    # the same close-confirmed breakout candle at index 25.
    ratios = {20: 4.0, 21: 2.0, 22: 4.0, 23: 2.0, 24: 4.0}
    monkeypatch.setattr(
        cer01_engine,
        "_compression_ratio_at",
        lambda _bars, _atr, index: ratios.get(index, 4.0),
    )

    result = detect_events(data)
    assert len(result.events) == 1
    assert result.events[0].expansion_ts == 25 * 900
    assert any(
        item["reason"] == "DUPLICATE_UNDERLYING_BREAKOUT_EPISODE"
        for item in result.invalidations
    )
