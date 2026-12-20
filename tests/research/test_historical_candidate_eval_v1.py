from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "research" / "historical_candidate_eval_v1.py"
spec = importlib.util.spec_from_file_location("historical_candidate_eval_v1", MODULE)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


def candidate(event_id="c1", family="range", direction="LONG", entry_ts=0):
    return {
        "candidate_event_id": event_id, "strategy_family_id": family,
        "direction": direction, "entry_timestamp": entry_ts,
        "entry": 100.0,
        "stop_loss": 98.0 if direction == "LONG" else 102.0,
        "take_profit": 104.0 if direction == "LONG" else 96.0,
        "quantity": 1.0,
    }


def bar(ts, o=100, h=101, l=99, c=100):
    return {"timestamp": ts, "open": o, "high": h, "low": l, "close": c}


def spot_costs(**overrides):
    result = {
        "instrument_type": "SPOT", "fee_bps_per_side": 10,
        "slippage_bps_per_side": 5, "conversion_bps_per_side": 2,
    }
    result.update(overrides)
    return result


def test_same_candle_stop_and_target_collision_is_conservatively_stop_first():
    result = mod.evaluate_candidate(
        candidate(), [bar(0, h=105, l=97)], costs=spot_costs()
    )
    assert result["outcome"] == "STOP"
    assert result["exit_price"] == 98
    assert result["same_candle_collision_policy"] == "STOP_FIRST"
    assert result["same_candle_tp_sl_collision"] is True
    assert result["exit_fill_type"] == "STOP_TOUCH"


def test_stop_gap_fills_at_worse_open_not_ideal_stop():
    result = mod.evaluate_candidate(
        candidate(), [bar(0, o=95, h=101, l=94, c=96)], costs=spot_costs()
    )
    assert result["exit_price"] == 95
    assert result["gross_pnl_quote"] == -5
    assert result["same_candle_tp_sl_collision"] is False
    assert result["exit_fill_type"] == "STOP_GAP"


def test_target_gap_fills_at_target_without_favorable_gap_improvement():
    result = mod.evaluate_candidate(
        candidate(), [bar(0, o=105, h=106, l=104.5, c=105.5)], costs=spot_costs()
    )
    assert result["outcome"] == "TARGET"
    assert result["exit_price"] == 104
    assert result["exit_fill_type"] == "TARGET_GAP"
    assert result["same_candle_tp_sl_collision"] is False


def test_net_result_includes_fee_slippage_and_conversion_costs():
    result = mod.evaluate_candidate(
        candidate(), [bar(0, h=105, l=99)], costs=spot_costs()
    )
    assert result["outcome"] == "TARGET"
    assert result["fee_cost_quote"] > 0
    assert result["slippage_cost_quote"] > 0
    assert result["conversion_cost_quote"] > 0
    assert result["net_pnl_quote"] < result["gross_pnl_quote"]


def test_perpetual_requires_complete_funding_history_and_charges_directionally():
    incomplete = mod.evaluate_candidate(
        candidate(), [bar(0, h=105, l=99)], costs={
            **spot_costs(), "instrument_type": "PERPETUAL"
        }
    )
    assert incomplete["status"] == "UNSCORABLE"
    complete = mod.evaluate_candidate(
        candidate(), [bar(0), bar(900, h=105, l=99)], costs={
            **spot_costs(), "instrument_type": "PERPETUAL",
            "funding_coverage_complete": True,
            "funding_events": [{"timestamp": 450, "rate": 0.001}],
        }
    )
    assert complete["funding_cost_quote"] == 0.1
    short = mod.evaluate_candidate(candidate(direction="SHORT"), [bar(0), bar(900, h=101, l=95)], costs={
            **spot_costs(), "instrument_type": "PERPETUAL",
            "funding_coverage_complete": True,
            "funding_events": [{"timestamp": 450, "rate": 0.001}],
        }
    )
    assert short["funding_cost_quote"] < 0


def test_spot_does_not_apply_funding_even_if_metadata_is_present():
    result = mod.evaluate_candidate(
        candidate(), [bar(0, h=105, l=99)], costs={
            **spot_costs(), "funding_events": [{"timestamp": 1, "rate": 0.01}]
        }
    )
    assert result["funding_cost_quote"] == 0


def test_candle_gaps_fail_closed():
    try:
        mod.evaluate_candidate(
            candidate(), [bar(0), bar(1800)], costs=spot_costs()
        )
    except ValueError as exc:
        assert str(exc) == "candle_gap_or_order_error"
    else:
        raise AssertionError("gap must not be bridged")


def test_cohort_deduplicates_ids_and_excludes_overlapping_positions():
    first = candidate("first", "range", entry_ts=0)
    overlap = candidate("overlap", "range", entry_ts=900)
    duplicate = candidate("first", "range", entry_ts=1800)
    later = candidate("later", "range", entry_ts=3600)
    bars = {
        "first": [bar(0), bar(900, h=105, l=99)],
        "overlap": [bar(900, h=105, l=99)],
        "later": [bar(3600, h=105, l=99)],
    }
    report = mod.evaluate_independent_cohort(
        [first, overlap, duplicate, later], bars, costs=spot_costs()
    )
    reasons = {row["event_id"]: row["reason"] for row in report["excluded"]}
    assert reasons["overlap"] == "OVERLAPPING_POSITION_WITHIN_FAMILY"
    assert reasons["first"] == "DUPLICATE_CANDIDATE_ID"
    assert report["resolved_count_by_family"]["range"] == 2


def test_missing_cost_inputs_are_not_silently_zeroed():
    try:
        mod.evaluate_candidate(candidate(), [bar(0)], costs={"instrument_type": "SPOT"})
    except ValueError as exc:
        assert str(exc).startswith("missing_cost_fields:")
    else:
        raise AssertionError("missing costs must fail closed")


def signal_record(event_id="sig1", family="range", direction="LONG", signal_time=0):
    return {
        "candidate_event_id": event_id, "strategy_family_id": family,
        "direction": direction, "candidate_time": signal_time,
        "entry": 100.0,
        "stop_loss": 98.0 if direction == "LONG" else 102.0,
        "take_profit": 104.0 if direction == "LONG" else 96.0,
    }


def test_hes_signal_uses_next_contiguous_open_not_signal_close_as_fill():
    prepared = mod.prepare_next_open_candidate(
        signal_record(), [bar(0, o=101, h=102, l=99), bar(900, h=105, l=100)]
    )
    assert prepared["status"] == "READY"
    assert prepared["candidate"]["entry"] == 101
    assert prepared["entry_semantics"] == "NEXT_CONTIGUOUS_15M_OPEN_AFTER_CLOSED_SIGNAL"
    assert prepared["entry_gap_pct"] == 1.0
    result = mod.evaluate_candidate(prepared["candidate"], prepared["candles"], costs=spot_costs())
    assert result["outcome"] == "TARGET"


def test_next_open_gap_through_stop_or_target_is_not_entered():
    stop_gap = mod.prepare_next_open_candidate(
        signal_record(), [bar(0, o=97, h=99, l=96, c=98)]
    )
    target_gap = mod.prepare_next_open_candidate(
        signal_record(), [bar(0, o=105, h=106, l=104, c=105)]
    )
    assert stop_gap["status"] == "UNSCORABLE"
    assert stop_gap["reason"] == "ENTRY_GAP_THROUGH_STOP"
    assert target_gap["status"] == "UNSCORABLE"
    assert target_gap["reason"] == "ENTRY_GAP_THROUGH_TARGET"


def test_short_candidate_uses_next_open_and_keeps_directional_geometry():
    prepared = mod.prepare_next_open_candidate(
        signal_record(direction="SHORT"), [bar(0, o=99, h=101, l=98)]
    )
    assert prepared["status"] == "READY"
    assert prepared["candidate"]["entry"] == 99
    result = mod.evaluate_candidate(prepared["candidate"], prepared["candles"], costs=spot_costs())
    assert result["status"] == "CENSORED"


def test_cohort_accepts_raw_hes_candidate_time_and_enforces_overlap():
    first = signal_record("first", "range", signal_time=0)
    overlap = signal_record("overlap", "range", signal_time=900)
    later = signal_record("later", "range", signal_time=3600)
    bars = {
        "first": [bar(0), bar(900, h=105, l=99)],
        "overlap": [bar(900, h=105, l=99)],
        "later": [bar(3600, h=105, l=99)],
    }
    report = mod.evaluate_independent_cohort(
        [first, overlap, later], bars, costs=spot_costs()
    )
    assert any(x["event_id"] == "overlap" and x["reason"] == "OVERLAPPING_POSITION_WITHIN_FAMILY"
               for x in report["excluded"])
    assert report["resolved_count_by_family"]["range"] == 2


def test_full_horizon_without_stop_or_target_is_a_resolved_timeout():
    result = mod.evaluate_candidate(
        candidate(), [bar(0), bar(900)], costs=spot_costs(), max_bars=2
    )
    assert result["status"] == "RESOLVED"
    assert result["outcome"] == "TIMEOUT"
    assert result["exit_price"] == 100
    assert result["exit_timestamp"] == 1800
    assert result["bars_held"] == 2
    assert result["exit_fill_type"] == "TIMEOUT_CLOSE"
    assert result["same_candle_tp_sl_collision"] is False


def test_indicator_variants_have_separate_independence_cohorts():
    trend = signal_record("trend", "indicator_strategy", signal_time=0)
    trend["independence_group_id"] = "indicator_strategy:trend_confirmation"
    trend["strategy_variant_id"] = "trend_confirmation"
    momentum = signal_record("momentum", "indicator_strategy", signal_time=0)
    momentum["independence_group_id"] = "indicator_strategy:momentum_breakout"
    momentum["strategy_variant_id"] = "momentum_breakout"
    bars = {
        "trend": [bar(0, h=105, l=99)],
        "momentum": [bar(0, h=105, l=99)],
    }
    report = mod.evaluate_independent_cohort(
        [trend, momentum], bars, costs=spot_costs()
    )
    assert report["resolved_count_by_family"]["indicator_strategy"] == 2
    assert report["resolved_count_by_independence_group"] == {
        "indicator_strategy:momentum_breakout": 1,
        "indicator_strategy:trend_confirmation": 1,
    }
    assert report["excluded"] == []


def test_canonical_open_time_candle_rows_are_accepted():
    rows = [
        {"open_time": 0, "open": 101, "high": 102, "low": 99, "close": 101},
        {"open_time": 900, "open": 101, "high": 105, "low": 100, "close": 104},
    ]
    prepared = mod.prepare_next_open_candidate(signal_record(), rows)
    assert prepared["status"] == "READY"
    assert prepared["candidate"]["entry"] == 101
