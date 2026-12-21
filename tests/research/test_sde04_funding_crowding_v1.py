import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "sde04"))
sys.path.insert(0, str(ROOT / "scripts"))

import funding_crowding_v1 as sde04
import run_sde04_funding_crowding_v1 as runner
import shared_r3_futures_simulator_v2 as simulator


def test_preregistration_hash_is_frozen_in_the_runner():
    prereg = ROOT / "docs/research/SDE04_FUNDING_CROWDING_PREREGISTRATION_V1_2026-12-21.md"
    import hashlib
    assert hashlib.sha256(prereg.read_bytes()).hexdigest() == runner.EXPECTED_PREREG_SHA256


def test_funding_zscore_requires_exact_prior_90_and_uses_population_std():
    assert sde04.funding_zscore(2.0, [0.0] * 89) is None
    assert sde04.funding_zscore(2.0, [1.0] * 90) is None
    prior = [float(i % 3) for i in range(90)]
    expected = (2.0 - np.mean(prior)) / np.std(prior, ddof=0)
    assert sde04.funding_zscore(2.0, prior) == expected


def test_funding_cadence_accepts_only_eight_hour_intervals_with_two_second_jitter():
    valid = pd.DatetimeIndex([
        "2026-01-01T00:00:00Z",
        "2026-01-01T08:00:01Z",
        "2026-01-01T16:00:00Z",
        "2026-01-02T00:00:02Z",
    ])
    sde04.validate_funding_cadence(valid)
    invalid = pd.DatetimeIndex([
        "2026-01-01T00:00:00Z",
        "2026-01-01T08:00:00Z",
        "2026-01-01T17:00:00Z",
    ])
    try:
        sde04.validate_funding_cadence(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("missing funding event interval must fail closed")


def test_contrarian_direction_is_frozen_and_symmetric():
    assert sde04.contrarian_direction(1.50, 0.005) == "SHORT"
    assert sde04.contrarian_direction(-1.50, -0.005) == "LONG"
    assert sde04.contrarian_direction(1.49, 0.02) is None
    assert sde04.contrarian_direction(-1.49, -0.02) is None
    assert sde04.contrarian_direction(2.0, -0.01) is None
    assert sde04.contrarian_direction(-2.0, 0.01) is None


def test_event_identity_is_deterministic_and_prereg_bound():
    a = sde04.event_id(1700000000, 0.0003, "a" * 64)
    assert a == sde04.event_id(1700000000, 0.0003, "a" * 64)
    assert a != sde04.event_id(1700000000, 0.0003, "b" * 64)
    assert a != sde04.event_id(1700000001, 0.0003, "a" * 64)


def test_frozen_split_boundaries_and_purge_days():
    assert sde04._split_for(pd.Timestamp("2024-12-30T23:59:00Z")) == "TRAIN"
    assert sde04._split_for(pd.Timestamp("2024-12-31T12:00:00Z")) is None
    assert sde04._split_for(pd.Timestamp("2025-01-01T12:00:00Z")) is None
    assert sde04._split_for(pd.Timestamp("2025-01-02T00:00:00Z")) == "VALIDATION"
    assert sde04._split_for(pd.Timestamp("2025-12-31T12:00:00Z")) is None
    assert sde04._split_for(pd.Timestamp("2026-01-02T00:00:00Z")) == "OOS"
    assert sde04._split_for(pd.Timestamp("2026-11-30T23:59:00Z")) == "OOS"
    assert sde04._split_for(pd.Timestamp("2026-12-01T00:00:00Z")) is None


def test_funding_timestamp_offsets_use_strict_buffered_15m_entry():
    signal_slot, entry_bar, last_hour, decision_time = sde04.funding_time_alignment(1704067202)
    assert signal_slot == pd.Timestamp("2024-01-01T00:00:00Z")
    assert entry_bar == pd.Timestamp("2024-01-01T00:15:00Z")
    assert last_hour == 1704063600
    assert decision_time == pd.Timestamp("2024-01-01T00:05:02Z")
    signal_slot2, entry_bar2, last_hour2, decision_time2 = sde04.funding_time_alignment(1704068099)
    assert signal_slot2 == pd.Timestamp("2024-01-01T00:15:00Z")
    assert entry_bar2 == pd.Timestamp("2024-01-01T00:30:00Z")
    assert last_hour2 == 1704063600
    assert decision_time2 == pd.Timestamp("2024-01-01T00:19:59Z")
    signal_slot3, entry_bar3, _, decision_time3 = sde04.funding_time_alignment(1704067800)
    assert signal_slot3 == pd.Timestamp("2024-01-01T00:15:00Z")
    assert entry_bar3 == pd.Timestamp("2024-01-01T00:30:00Z")
    assert decision_time3 == pd.Timestamp("2024-01-01T00:15:00Z")


def test_24h_horizon_rejects_missing_5m_bar():
    start = pd.Timestamp("2026-01-01T00:00:00Z")
    full = pd.date_range(start, periods=288, freq="5min")
    assert sde04._has_contiguous_horizon(full, start)
    assert not sde04._has_contiguous_horizon(full.delete(100), start)


def test_hourly_builder_drops_incomplete_hour():
    idx = pd.date_range("2026-01-01T00:00:00Z", periods=7, freq="15min")
    bars = pd.DataFrame({
        "open": np.arange(100, 107, dtype=float),
        "high": np.arange(101, 108, dtype=float),
        "low": np.arange(99, 106, dtype=float),
        "close": np.arange(100.5, 107.5, dtype=float),
    }, index=idx)
    hourly = sde04.build_hourly(bars)
    assert list(hourly.index) == [idx[0]]


def test_hash_chain_is_linked_and_tamper_evident():
    rows = sde04.hash_chain([{"event_id": "a"}, {"event_id": "b"}])
    assert rows[0]["previous_event_hash"] == "0" * 64
    assert rows[1]["previous_event_hash"] == rows[0]["event_hash"]
    assert rows[0]["event_hash"] != rows[1]["event_hash"]




def test_generate_decisions_uses_funding_latency_and_next_open_without_future_price():
    start = pd.Timestamp("2024-05-01T00:00:00Z")
    end = pd.Timestamp("2024-06-02T00:00:00Z")
    idx = pd.date_range(start, end - pd.Timedelta(minutes=5), freq="5min")
    prices = np.full(len(idx), 100.0)
    ramp_start = pd.Timestamp("2024-05-30T23:00:00Z")
    ramp_end = pd.Timestamp("2024-05-31T00:00:00Z")
    mask = (idx >= ramp_start) & (idx < ramp_end)
    prices[mask] = np.linspace(100.0, 101.0, int(mask.sum()))
    execution = pd.DataFrame({
        "open": prices, "high": prices * 1.004, "low": prices * 0.996,
        "close": prices, "volume": 1.0,
    }, index=idx)
    mark = execution[["open", "high", "low", "close"]].copy()
    signal15 = sde04.build_signal_bars(execution)
    funding_idx = pd.date_range(start, periods=91, freq="8h")
    rates = [0.00009 if i % 2 == 0 else 0.00011 for i in range(90)] + [0.001]
    funding = pd.DataFrame({"rate": rates}, index=funding_idx)

    events, candidates = sde04.generate_decisions(signal15, execution, mark, funding, "a" * 64)
    event = next(x for x in events if x["funding_timestamp"] == "2024-05-31T00:00:00+00:00")
    assert event["status"] == "CANDIDATE"
    assert event["direction"] == "SHORT"
    assert event["decision_time"] == "2024-05-31T00:05:00+00:00"
    assert event["signal_slot_time"] == "2024-05-31T00:00:00+00:00"
    assert event["entry_time"] == "2024-05-31T00:15:00+00:00"
    assert event["funding_zscore"] > 1.5
    assert event["prior_1h_return"] >= 0.005
    assert len(candidates["TRAIN"]) == 1


def test_shared_r3_simulator_preserves_candidate_identity_and_entry_time():
    n15 = 270
    idx15 = pd.date_range("2026-01-01T00:00:00Z", periods=n15, freq="15min")
    signal = pd.DataFrame({
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0
    }, index=idx15)
    idx5 = pd.date_range(idx15[0], periods=n15 * 3, freq="5min")
    execution = pd.DataFrame({
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0, "volume": 1.0
    }, index=idx5)
    entry_start = idx15[250]
    execution.loc[entry_start, "high"] = 102.0
    execution.loc[entry_start, "close"] = 101.0
    mark = execution[["open", "high", "low", "close"]].copy()
    funding = pd.DataFrame({"rate": []}, index=pd.DatetimeIndex([], tz="UTC"))
    candidate = {
        "direction": "LONG", "stop": 99.0, "target": 101.0,
        "regime": "funding_crowding_reversal", "family": sde04.FAMILY,
        "candidate_id": "candidate-identity-001",
        "signal_time": idx15[249].isoformat(),
    }
    cfg = simulator.Cfg(
        leverage=1.0, risk_pct=0.0025, fee=0.0001, slip=0.0001, mmr=0.003,
        atr_sl=1.0, tp_r=1.0, max_hold=96, min_stop_pct=0.001,
        daily_loss=1.0, max_consec_loss=1000, cooldown_bars=0, start_equity=1000.0,
    )
    trades, _ = simulator.backtest(
        signal, cfg, mark_df=mark, funding_df=funding,
        execution_df=execution, candidate_map={249: candidate},
    )
    assert len(trades) == 1
    trade = trades.iloc[0]
    assert trade["candidate_id"] == "candidate-identity-001"
    assert trade["signal_time"] == idx15[249].isoformat()
    assert pd.Timestamp(trade["entry_time"]) == entry_start
    assert trade["reason"] == "tp"
