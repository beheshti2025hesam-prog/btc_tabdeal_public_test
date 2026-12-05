from __future__ import annotations

from forward.universal_indicator_engine_v1 import OHLCVBar
from scripts.research.evaluate_range_alt_archetypes_v1 import (
    build_boundary_rejection_signal,
    build_multi_candle_signal,
    cost_metrics,
    simulate_24h_outcome,
)


def _bar(timestamp, open_, high, low, close):
    return OHLCVBar(timestamp, open_, high, low, close, 10.0, 1000.0, True)


def _features():
    return {
        "range_lower": 100.0,
        "range_upper": 120.0,
        "range_width": 20.0,
        "atr_14": 2.0,
        "rsi_14": 42.0,
        "rsi_14_previous": 40.0,
        "mfi_14": 55.0,
        "mfi_14_previous": 50.0,
    }


def test_multi_candle_sweep_reclaim_requires_prior_sweep_and_current_reclaim():
    bars = [
        _bar(0, 102.0, 103.0, 101.0, 102.0),
        _bar(900, 101.0, 101.5, 98.0, 99.5),
        _bar(1800, 99.5, 100.5, 99.0, 100.0),
        _bar(2700, 100.5, 102.0, 99.8, 101.5),
    ]
    signal = build_multi_candle_signal(bars, _features())
    assert signal is not None
    assert signal["archetype"] == "MULTI_CANDLE_SWEEP_RECLAIM"
    assert signal["direction"] == "LONG"
    assert signal["feature_snapshot"]["sweep_candle_open_time"] == 1800
    assert signal["candidate_generation_authorized"] is False
    assert signal["execution_enabled"] is False


def test_boundary_rejection_requires_touch_without_sweep_and_reversal():
    bars = [_bar(0, 101.5, 103.0, 100.2, 102.0)]
    signal = build_boundary_rejection_signal(bars, _features())
    assert signal is not None
    assert signal["archetype"] == "BOUNDARY_REJECTION_ROTATION"
    assert signal["direction"] == "LONG"
    assert signal["stop_loss"] < signal["entry_reference"] < signal["take_profit"]
    assert signal["candidate_generation_authorized"] is False
    assert signal["execution_enabled"] is False


def test_boundary_rejection_does_not_accept_a_sweep_below_boundary():
    bars = [_bar(0, 101.5, 103.0, 99.8, 102.0)]
    assert build_boundary_rejection_signal(bars, _features()) is None


def test_cost_scenarios_apply_frozen_net_rr_floor():
    signal = {
        "direction": "LONG",
        "entry_reference": 100.0,
        "stop_loss": 95.0,
        "take_profit": 106.5,
    }
    low_cost = cost_metrics(signal, 5)
    high_cost = cost_metrics(signal, 30)
    assert low_cost["cost_pass"] is True
    assert high_cost["cost_pass"] is False
    assert low_cost["net_rr_estimate"] > high_cost["net_rr_estimate"]


def test_24h_outcome_marks_same_1m_candle_stop_target_as_ambiguous():
    signal = {
        "direction": "LONG",
        "observed_close_time": 0,
        "stop_loss": 95.0,
        "take_profit": 105.0,
    }
    bars = [_bar(index * 60, 100.0, 106.0 if index == 0 else 101.0,
                 94.0 if index == 0 else 99.0, 100.0) for index in range(1440)]
    result = simulate_24h_outcome(signal, bars, [bar.timestamp for bar in bars])
    assert result["outcome"] == "AMBIGUOUS_SAME_1M_CANDLE"


def test_24h_outcome_requires_exactly_1440_contiguous_closed_1m_candles():
    signal = {
        "direction": "SHORT",
        "observed_close_time": 0,
        "stop_loss": 105.0,
        "take_profit": 95.0,
    }
    bars = [_bar(index * 60, 100.0, 101.0, 99.0, 100.0) for index in range(1439)]
    result = simulate_24h_outcome(signal, bars, [bar.timestamp for bar in bars])
    assert result["outcome"] == "PENDING_24H_COVERAGE_INCOMPLETE"
