from __future__ import annotations

import importlib.util
import sys
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "research" / "sde_wave01_evaluator_v1.py"
spec = importlib.util.spec_from_file_location("sde_wave01_evaluator_v1", MODULE)
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
assert spec.loader is not None
spec.loader.exec_module(mod)

EVAL_PATH = ROOT / "deps" / "historical-evaluator" / "research" / "historical_candidate_eval_v1.py"


def candle(ts, o, h, l, c, interval=900):
    return {"open_time": ts, "open": o, "high": h, "low": l, "close": c, "closed": True}


def test_loads_shared_historical_evaluator_contract():
    evaluator = mod.load_historical_evaluator(EVAL_PATH)
    assert callable(evaluator.evaluate_candidate)
    assert callable(evaluator.evaluate_independent_cohort)


def test_wilder_atr14_is_causal_and_warmup_is_explicit():
    rows = [candle(i * 900, 100+i, 102+i, 99+i, 101+i) for i in range(20)]
    atr = mod.wilder_atr14(rows)
    assert atr[:13] == [None] * 13
    assert atr[13] is not None and atr[13] > 0
    prefix = mod.wilder_atr14(rows[:15])
    assert prefix == atr[:15]


def test_bull_structure_requires_higher_low_and_reclaim():
    rows = [candle(i*900, 100, 101, 99, 100) for i in range(30)]
    # Reference swing low = 95; pullback declines but remains above it.
    for i, close in zip(range(15, 18), (103, 102, 101)):
        rows[i] = candle(i*900, close+0.5, close+1, close-1, close)
    rows[18] = candle(18*900, 101, 105, 100.5, 104)
    atr = [2.0] * len(rows)
    # Force the reference period's low below the pullback low.
    rows[5] = candle(5*900, 96, 97, 94, 96)
    signal = mod.build_signal("BULL-STRUCTURE-01", rows, 18, "BULL", atr)
    assert signal is not None
    assert signal["direction"] == "LONG"
    assert signal["stop_loss"] < 100.5
    arrays = (
        [x["close"] for x in rows], [x["open"] for x in rows],
        [x["high"] for x in rows], [x["low"] for x in rows],
    )
    cached = mod.build_signal("BULL-STRUCTURE-01", rows, 18, "BULL", atr, price_arrays=arrays)
    assert cached == signal


def test_bear_structure_requires_lower_high_and_breakdown():
    rows = [candle(i*900, 100, 101, 99, 100) for i in range(30)]
    # Reference swing high = 106; pullback rises but stays below it.
    rows[5] = candle(5*900, 105, 107, 104, 105)
    for i, close in zip(range(15, 18), (97, 98, 99)):
        rows[i] = candle(i*900, close-0.5, close+1, close-1, close)
    rows[18] = candle(18*900, 99, 99.5, 95, 96)
    atr = [2.0] * len(rows)
    signal = mod.build_signal("BEAR-STRUCTURE-01", rows, 18, "BEAR", atr)
    assert signal is not None
    assert signal["direction"] == "SHORT"
    assert signal["stop_loss"] > 100


def test_range_failed_midpoint_short_and_long():
    rows = [candle(i*900, 100, 101, 99, 100) for i in range(20)]
    atr = [1.0] * len(rows)
    # Midpoint=100; cross above, two accepted closes, then fail below.
    closes = [99, 101, 102, 103, 99]
    for j, close in enumerate(closes, start=10):
        rows[j] = candle(j*900, close, max(close, 104), min(close, 98), close)
    short = mod.build_signal("RANGE-STRUCTURE-01", rows, 14, "RANGE", atr, range_bounds=(90, 110))
    assert short is not None and short["direction"] == "SHORT"
    # Mirror: cross below, two accepted closes, then reclaim above.
    closes = [101, 99, 98, 97, 101]
    for j, close in enumerate(closes, start=10):
        rows[j] = candle(j*900, close, max(close, 102), min(close, 96), close)
    long = mod.build_signal("RANGE-STRUCTURE-01", rows, 14, "RANGE", atr, range_bounds=(90, 110))
    assert long is not None and long["direction"] == "LONG"


def test_regime_mismatch_never_emits_signal():
    rows = [candle(i*900, 100, 101, 99, 100) for i in range(20)]
    assert mod.build_signal("BULL-STRUCTURE-01", rows, 18, "BEAR", [1.0]*20) is None


def test_candidate_entry_uses_next_open_and_two_r_from_actual_fill():
    entry = candle(900, 101, 102, 100, 101)
    signal = {"direction": "LONG", "stop_loss": 99.0, "target_mode": "TWO_R"}
    candidate = mod.make_candidate("BULL-STRUCTURE-01", 900, entry, signal, preregistration_sha256="abc")
    assert candidate["entry"] == 101
    assert candidate["take_profit"] == 105
    assert candidate["entry_timestamp"] == 900
    assert candidate["entry_semantics"] == "NEXT_CONTIGUOUS_15M_OPEN_AFTER_CLOSED_SIGNAL"


def test_candidate_rejects_next_open_gaps_through_stop_or_target():
    signal = {"direction": "LONG", "stop_loss": 99.0}
    try:
        mod.make_candidate("BULL-STRUCTURE-01", 900, candle(900, 98, 99, 97, 98), signal, preregistration_sha256="abc")
    except ValueError as exc:
        assert str(exc) == "ENTRY_GAP_THROUGH_STOP"
    else:
        raise AssertionError("stop gap must reject entry")
    fixed_target = {"direction": "SHORT", "stop_loss": 102.0, "take_profit": 98.0}
    try:
        mod.make_candidate("RANGE-STRUCTURE-01", 900, candle(900, 97, 99, 96, 97), fixed_target, preregistration_sha256="abc")
    except ValueError as exc:
        assert str(exc) == "ENTRY_GAP_THROUGH_TARGET"
    else:
        raise AssertionError("target gap must reject entry")


def test_cost_scenarios_are_explicit_and_unverified():
    assert 2*(mod.cost_model("primary_stress_32bps")["fee_bps_per_side"] + mod.cost_model("primary_stress_32bps")["slippage_bps_per_side"]) == 32
    assert mod.cost_model("primary_stress_32bps")["net_performance_eligible"] is False
    assert mod.cost_model("primary_stress_32bps")["funding_events"] == []


def test_holm_bonferroni_is_monotone_and_familywise():
    result = mod.holm_bonferroni({"a": 0.001, "b": 0.02, "c": 0.04})
    assert result["a"]["holm_adjusted_p_value"] == 0.003
    assert result["b"]["holm_adjusted_p_value"] == 0.04
    assert result["c"]["holm_adjusted_p_value"] == 0.04
    assert result["a"]["familywise_significant"] is True
    assert result["c"]["familywise_significant"] is True


def test_month_bootstrap_is_deterministic_and_reports_uncertainty():
    rows = []
    for month in range(1, 7):
        for day in range(1, 4):
            ts = 1704067200 + (month-1)*31*86400 + (day-1)*86400
            rows.append({"status":"RESOLVED","entry_timestamp":ts,"net_r":0.5})
    a = mod.month_block_bootstrap(rows, seed=123, iterations=200)
    b = mod.month_block_bootstrap(rows, seed=123, iterations=200)
    assert a == b
    assert a["ci_95"][0] == 0.5
    assert a["p_value_one_sided"] > 0


def test_validation_rejects_gap_and_open_candle():
    rows = [candle(0,100,101,99,100), candle(1800,100,101,99,100)]
    try:
        mod.validate_candles(rows, 900)
    except ValueError as exc:
        assert str(exc) == "CANDLE_GAP"
    else:
        raise AssertionError("gap must fail closed")
    try:
        mod.validate_candles([dict(rows[0], closed=False)], 900)
    except ValueError as exc:
        assert str(exc) == "CANDLE_NOT_CLOSED"
    else:
        raise AssertionError("open candle must fail closed")



def test_split_event_stream_records_no_trade_reason_for_every_bar():
    rows15 = [candle(i*900, 100, 101, 99, 100) for i in range(880)]
    rows4h = [
        {"open_time": i*14400, "open": 100, "high": 101, "low": 99,
         "close": 100, "closed": True}
        for i in range(55)
    ]
    labels = [
        SimpleNamespace(open_time=i*14400, decision_time=(i+1)*14400, label="BEAR")
        for i in range(55)
    ]
    events = list(mod.iter_split_events(
        "BULL-STRUCTURE-01", rows15, rows4h, labels, [1.0]*len(rows15),
        split_name="TEST", split_start=0, split_end_exclusive=792000,
        preregistration_sha256="pre", evaluator_sha256="eval",
        candle_15m_slice_sha256="slice15", candle_4h_slice_sha256="slice4h",
    ))
    assert len(events) == 878
    assert all(candidate is None and bars is None for _, candidate, bars in events)
    assert all(event["status"] == "NO_TRADE" for event, _, _ in events)
    assert all(event["reason"] == "REGIME_NOT_BULL" for event, _, _ in events)
    assert all(event["research_only"] is True for event, _, _ in events)
    assert all(event["candle_15m_slice_sha256"] == "slice15" for event, _, _ in events)
    assert all(event["candle_4h_slice_sha256"] == "slice4h" for event, _, _ in events)


def test_holm_keeps_underpowered_hypothesis_in_declared_family():
    result = mod.holm_bonferroni({"bull": 0.01, "bear": None, "range": 0.04})
    assert result["bull"]["holm_adjusted_p_value"] == 0.03
    assert result["range"]["holm_adjusted_p_value"] == 0.08
    assert result["bear"]["holm_adjusted_p_value"] == 1.0
    assert result["bear"]["familywise_significant"] is False
