from datetime import datetime, timezone
import json

import pytest

from forward.range_strategy_engine_v3 import (
    CostModel,
    FAMILY_VERSION,
    RangeV3Config,
    _confirmed_pivots,
    evaluate_range_strategy_v3,
    frozen_grid_sha256,
    load_frozen_grid,
)
from forward.range_strategy_v3_journal import append_evaluation
from forward.universal_indicator_engine_v1 import OHLCVBar


def _bars(direction="LONG", breach_age=1, same_candle=False):
    count = 240
    start = 1_800_000_000
    rows = []
    high_pivots = {30, 60, 90, 120, 150, 180, 210}
    low_pivots = {45, 75, 105, 135, 165, 195, 225}
    for i in range(count):
        op, close, high, low = 100.0, 100.0, 102.0, 98.0
        if i in high_pivots:
            close, high, low = 100.5, 110.0, 99.0
        if i in low_pivots:
            close, high, low = 99.5, 101.0, 90.0
        rows.append(OHLCVBar(start + i * 900, op, high, low, close, 10.0, 1000.0, True))

    breach_index = count - 1 - breach_age
    if direction == "LONG":
        rows[breach_index] = OHLCVBar(start + breach_index*900, 100.0, 101.0, 88.0, 89.0, 10.0, 890.0, True)
        if same_candle:
            rows[breach_index] = OHLCVBar(start + breach_index*900, 100.0, 101.0, 88.0, 95.0, 10.0, 950.0, True)
        for i in range(breach_index + 1, count):
            rows[i] = OHLCVBar(start + i*900, 89.0, 96.0, 88.5, 95.0, 10.0, 950.0, True)
    else:
        rows[breach_index] = OHLCVBar(start + breach_index*900, 100.0, 112.0, 99.0, 111.0, 10.0, 1110.0, True)
        if same_candle:
            rows[breach_index] = OHLCVBar(start + breach_index*900, 100.0, 112.0, 99.0, 105.0, 10.0, 1050.0, True)
        for i in range(breach_index + 1, count):
            rows[i] = OHLCVBar(start + i*900, 111.0, 112.0, 104.0, 105.0, 10.0, 1050.0, True)
    return rows


def _evaluate(bars=None, direction="LONG", breach_age=1, same_candle=False, config=None):
    rows = bars if bars is not None else _bars(direction, breach_age, same_candle)
    observed = datetime.fromtimestamp(rows[-1].timestamp + 900, tz=timezone.utc)
    return evaluate_range_strategy_v3(
        source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
        observed_at=observed, bars_15m=rows,
        cost_model=CostModel("ASSUMED_15BP", 0.0015, False),
        config=config or RangeV3Config(64, 0.50, 0.10, 0.10),
    )


def test_frozen_grid_has_exactly_16_configs_and_expected_checksum():
    configs = load_frozen_grid()
    assert len(configs) == 16
    assert len({c.config_id for c in configs}) == 16
    assert frozen_grid_sha256() == "d30aeec5d5a8520e75dddb9596f6230271ad0f6a7ad08999f50079e5d871a1d4"


@pytest.mark.parametrize("direction", ["LONG", "SHORT"])
def test_multi_bar_failed_auction_emits_research_candidate(direction):
    result = _evaluate(direction=direction)
    assert result.state == "RESEARCH_CANDIDATE"
    assert result.direction == direction
    assert result.event_id.startswith("H3FA-EVENT-")
    assert result.entry_method == "NEXT_CONTIGUOUS_15M_OPEN_AFTER_REENTRY_CLOSE"
    assert result.entry_reference is None
    assert result.research_only is True
    assert result.candidate_generation_authorized is False
    assert result.confirmation_approved is False
    assert result.risk_approved is False
    assert result.mother_selection_eligible is False
    assert result.execution_enabled is False
    assert result.orders_placed is False
    json.dumps(result.as_dict(), allow_nan=False)


def test_same_candle_wick_reclaim_is_not_part_of_v3_hypothesis():
    result = _evaluate(breach_age=1, same_candle=True)
    assert result.state == "NO_CANDIDATE"


def test_reentry_after_three_bar_deadline_is_not_accepted():
    rows = _bars(breach_age=4)
    result = _evaluate(rows)
    assert result.state == "NO_CANDIDATE"


def test_pivot_is_not_available_until_both_right_confirmation_bars_close():
    rows = _bars()
    pivots = _confirmed_pivots(rows[:213], kind="HIGH", lookback=96)
    pivot = next(p for p in pivots if p.index == 210)
    assert pivot.available_at == rows[212].timestamp + 900
    assert pivot.available_at <= rows[212].timestamp + 900
    assert all(p.index + 2 < 213 for p in pivots)


def test_event_and_evaluation_ids_are_deterministic():
    a, b = _evaluate(), _evaluate()
    assert a.evaluation_id == b.evaluation_id
    assert a.event_id == b.event_id
    assert a.snapshot_sha256 == b.snapshot_sha256
    assert a.family_version == FAMILY_VERSION


def test_candle_gap_and_observation_clock_mismatch_fail_closed():
    rows = _bars()
    rows[100] = OHLCVBar(rows[100].timestamp + 1, rows[100].open, rows[100].high,
                         rows[100].low, rows[100].close, rows[100].volume,
                         rows[100].quote_volume, True)
    with pytest.raises(ValueError, match="RANGE_V3_CANDLE_GAP_OR_NONCANONICAL_CADENCE"):
        _evaluate(rows)
    rows = _bars()
    observed = datetime.fromtimestamp(rows[-1].timestamp + 1800, tz=timezone.utc)
    with pytest.raises(ValueError, match="RANGE_V3_OBSERVATION_NOT_BOUND_TO_LAST_15M_CLOSE"):
        evaluate_range_strategy_v3(source="gateio_public_spot", symbol="BTC_USDT",
            timeframe="15m", observed_at=observed, bars_15m=rows,
            cost_model=CostModel("ASSUMED_15BP", 0.0015, False),
            config=RangeV3Config(64, 0.50, 0.10, 0.10))


def test_grid_rejects_unregistered_parameter_value():
    with pytest.raises(ValueError, match="OUTSIDE_FROZEN_GRID"):
        RangeV3Config(80, 0.50, 0.10, 0.10)


def test_research_journal_is_idempotent_and_preserves_no_trade(tmp_path):
    result = _evaluate(breach_age=4)
    path = tmp_path / "research" / "range_v3_events.jsonl"
    assert append_evaluation(path, result) == "RECORDED"
    assert append_evaluation(path, result) == "DUPLICATE_NOOP"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["evaluation_id"] == result.evaluation_id
    assert rows[0]["state"] == "NO_CANDIDATE"
    assert rows[0]["record_sha256"]


def test_research_journal_rejects_non_research_path(tmp_path):
    result = _evaluate()
    with pytest.raises(ValueError, match="RANGE_V3_JOURNAL_PATH_NOT_RESEARCH"):
        append_evaluation(tmp_path / "production" / "events.jsonl", result)


def test_consecutive_outside_closes_are_one_event_anchored_to_first_breach():
    rows = _bars(breach_age=1)
    first_breach = len(rows) - 3
    rows[first_breach] = OHLCVBar(rows[first_breach].timestamp, 100.0, 101.0, 87.5, 88.5,
                                 10.0, 885.0, True)
    result = _evaluate(rows)
    assert result.state == "RESEARCH_CANDIDATE"
    assert result.feature_snapshot["breach_timestamp"] == rows[first_breach].timestamp


def test_zero_cost_model_is_forbidden():
    with pytest.raises(ValueError, match="RANGE_V3_ZERO_COST_MODEL_FORBIDDEN"):
        CostModel("ZERO", 0.0, False)


def test_candidate_pivots_were_all_available_before_breach():
    result = _evaluate()
    breach_ts = result.feature_snapshot["breach_timestamp"]
    assert all(t < breach_ts for t in result.feature_snapshot["upper_pivot_timestamps"])
    assert all(t < breach_ts for t in result.feature_snapshot["lower_pivot_timestamps"])
    assert all(t <= breach_ts for t in result.feature_snapshot["upper_pivot_available_at"])
    assert all(t <= breach_ts for t in result.feature_snapshot["lower_pivot_available_at"])


def test_engine_atr_matches_universal_indicator_engine():
    from forward.range_strategy_engine_v3 import _atr_before
    from forward.universal_indicator_engine_v1 import calculate_indicators
    rows = _bars()
    expected = calculate_indicators(rows[:-2], volume_semantics_qualified=False)["atr_14"].value
    actual = _atr_before(rows[:-2])
    assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12)


def test_frozen_grid_checksum_mismatch_is_rejected(tmp_path):
    path = tmp_path / "grid.json"
    path.write_text('{"schema":"hes_range_v3_parameter_grid_v1"}')
    with pytest.raises(ValueError, match="RANGE_V3_FROZEN_GRID_CHECKSUM_MISMATCH"):
        load_frozen_grid(path)


def test_boolean_and_float_lookback_values_are_not_accepted_as_integer_config():
    with pytest.raises(ValueError, match="RANGE_V3_CONFIG_LOOKBACK_OUTSIDE_FROZEN_GRID"):
        RangeV3Config(True, 0.50, 0.10, 0.10)
    with pytest.raises(ValueError, match="RANGE_V3_CONFIG_LOOKBACK_OUTSIDE_FROZEN_GRID"):
        RangeV3Config(64.0, 0.50, 0.10, 0.10)


def test_evaluation_dataclass_cannot_be_constructed_with_authority_enabled():
    from dataclasses import replace
    candidate = _evaluate()
    with pytest.raises(ValueError, match="RANGE_V3_AUTHORITY_FLAGS_MUST_REMAIN_DISABLED"):
        replace(candidate, execution_enabled=True)


def test_research_journal_detects_same_evaluation_id_with_changed_payload(tmp_path):
    from dataclasses import replace
    result = _evaluate()
    path = tmp_path / "research" / "range_v3_collision.jsonl"
    assert append_evaluation(path, result) == "RECORDED"
    changed = replace(result, feature_snapshot={**result.feature_snapshot, "tampered": True})
    with pytest.raises(ValueError, match="RANGE_V3_JOURNAL_ID_COLLISION"):
        append_evaluation(path, changed)


def test_latest_pivot_pair_skips_too_close_last_pivot_without_lowering_separation():
    from forward.range_strategy_engine_v3 import Pivot, _latest_separated_pair
    pivots = [
        Pivot(100, 1_800_000_000, 100.0, 1_800_002_700, "HIGH"),
        Pivot(110, 1_800_009_000, 101.0, 1_800_011_700, "HIGH"),
        Pivot(114, 1_800_012_600, 100.5, 1_800_015_300, "HIGH"),
    ]
    pair = _latest_separated_pair(pivots)
    assert pair == (pivots[0], pivots[2])
    assert pair[1].index-pair[0].index >= 8


def test_engine_uses_latest_earlier_separated_pivot_when_last_two_are_too_close():
    rows = _bars()
    rows[215] = OHLCVBar(rows[215].timestamp, 100.0, 110.0, 99.0, 100.5, 10.0, 1005.0, True)
    rows[230] = OHLCVBar(rows[230].timestamp, 100.0, 101.0, 90.0, 99.5, 10.0, 995.0, True)
    result = _evaluate(rows)
    assert result.state == "RESEARCH_CANDIDATE"
    assert result.feature_snapshot["upper_pivot_timestamps"] == [rows[180].timestamp, rows[215].timestamp]
    assert result.feature_snapshot["lower_pivot_timestamps"] == [rows[195].timestamp, rows[230].timestamp]


def test_research_journal_rejects_research_named_subdirectory_under_data(tmp_path):
    result = _evaluate()
    unsafe = tmp_path / "data" / "forward" / "research" / "events.jsonl"
    with pytest.raises(ValueError, match="RANGE_V3_JOURNAL_PATH_NOT_RESEARCH"):
        append_evaluation(unsafe, result)
