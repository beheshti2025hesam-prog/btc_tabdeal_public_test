from types import SimpleNamespace

from research.blackbox_range_replay_adapter_v1 import build_blackbox_range_v2_adapter
from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter


def _range_rows15(base, count):
    return [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": base + i * 900,
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(count)]


def _range_htf_rows(base, timeframe, seconds):
    return [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": timeframe,
        "closed": True, "open_time": base - seconds * (220 - i),
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]


def test_range_early_exit_releases_at_exit_close_and_time_exit_keeps_lock(monkeypatch):
    import research.blackbox_range_replay_adapter_v1 as module

    base = 1_700_000_000
    rows15 = _range_rows15(base, 318)
    # First eligible candidate is decision index 219 (220 warmup bars) and enters at 220.
    rows15[220]["low"] = 98.0
    # The first decision after the 96-bar lock boundary can resolve at target.
    rows15[317]["high"] = 102.0
    candidate = SimpleNamespace(
        state="RESEARCH_CANDIDATE", direction="LONG", reason_codes=(),
        feature_snapshot={
            "choppiness_14": 61.0,
            "ema50_slope_atr_1h": 0.1,
            "ema50_slope_atr_4h": 0.1,
        },
        entry_reference=100.0, stop_loss=99.0, take_profit=101.0,
        family_id="range_mean_reversion",
        family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_version="2.0.0-research",
    )
    monkeypatch.setattr(module, "evaluate_range_strategy", lambda **_: candidate)
    monkeypatch.setattr(module, "diagnose_range_candidate", lambda *_: {
        "status": "COMPLETE",
        "checks": {
            "range_classifier": {"status": "PASS"},
            "trend_strength": {"status": "PASS"},
            "higher_timeframe_directional_pressure": {"status": "PASS"},
        },
    })

    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=_range_htf_rows(base, "1h", 3600),
        bars_4h_rows=_range_htf_rows(base, "4h", 14400),
    )
    split = SimpleNamespace(end_open_time_exclusive=base + 318 * 900)
    hypothesis = {
        "hypothesis_id": "FIXTURE-RANGE-COOLDOWN",
        "adapter_id": "blackbox_range_v2",
        "definition": {
            "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q4",
            "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
        },
    }

    events = callback(rows15, hypothesis, split)
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    overlaps = [
        e for e in events
        if e["event_type"] == "REJECTED" and e.get("reason_code") == "OVERLAP_EXCLUDED"
    ]
    outcomes = [e for e in events if e["event_type"] == "RESOLVED"]

    # Decision 219 enters at 220 and exits immediately. Decision 220 is eligible
    # at that exit candle's close; its own trade then remains open through the
    # 96-bar maximum horizon and releases at decision 316's close.
    assert [e["event_time"] for e in candidates] == [
        base + 220 * 900, base + 221 * 900, base + 317 * 900,
    ]
    assert len(overlaps) == 95
    assert [e["exit_reason"] for e in outcomes] == ["STOP", "TIME", "TARGET"]


def _sde_rows(count=100):
    base = 1_609_459_200
    rows = [{
        "open_time": base + i * 14_400, "closed": True,
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "quote_volume": 1000.0, "volume": 10.0,
    } for i in range(count)]
    # Candidate at decision 70 enters at 71 and stops on that candle.
    if count > 71:
        rows[71]["low"] = 98.0
    return rows


def test_sde_early_exit_releases_cooldown_at_exit_candle_close(monkeypatch):
    from research import sde_wave02_evaluator_v2 as sde
    import research.sde_blackbox_replay_adapter_v1 as module

    rows = _sde_rows()
    monkeypatch.setattr(
        module, "CausalRegimeLabelerV2",
        lambda **_: SimpleNamespace(label=lambda values: [
            SimpleNamespace(label="RANGE") for _ in values
        ]),
    )
    monkeypatch.setattr(sde, "wilder_atr", lambda values: [1.0] * len(values))
    monkeypatch.setattr(
        sde, "range_signal",
        lambda values, t, regime, atr: (
            ({"fixture_signal": True}, None) if t >= 70 else (None, "FIXTURE_NO_SIGNAL")
        ),
    )

    def candidate_for(hid, signal, t, context, split_end_index):
        entry_index = t + 1
        return ({
            "candidate_event_id": f"fixture-{t}",
            "direction": "LONG",
            "entry": 100.0,
            "stop_loss": 99.0,
            "take_profit": 110.0,
            "entry_timestamp": sde.ts(context[entry_index]),
        }, None)

    monkeypatch.setattr(sde, "candidate_for", candidate_for)
    callback = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = SimpleNamespace(end_open_time_exclusive=rows[-1]["open_time"] + 14_400)
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
    }

    events = callback(rows, hypothesis, split)
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    resolved = [e for e in events if e["event_type"] == "RESOLVED"]

    # Decision 70 stops on bar 71. The adapter's t < busy_until rule permits
    # a new decision at t=71, immediately after that exit candle has closed.
    candidate_times = [e["event_time"] for e in candidates]
    assert rows[70]["open_time"] + 14_400 in candidate_times
    assert rows[71]["open_time"] + 14_400 in candidate_times
    assert resolved[0]["exit_reason"] == "STOP"


def test_sde_time_exit_releases_cooldown_at_exit_candle_close(monkeypatch):
    from research import sde_wave02_evaluator_v2 as sde
    import research.sde_blackbox_replay_adapter_v1 as module

    rows = _sde_rows(100)
    rows[71]["low"] = 99.5  # prevent the early STOP fixture; exercise the TIME horizon
    monkeypatch.setattr(
        module, "CausalRegimeLabelerV2",
        lambda **_: SimpleNamespace(label=lambda values: [
            SimpleNamespace(label="RANGE") for _ in values
        ]),
    )
    monkeypatch.setattr(sde, "wilder_atr", lambda values: [1.0] * len(values))
    monkeypatch.setattr(
        sde, "range_signal",
        lambda values, t, regime, atr: (
            ({"fixture_signal": True}, None) if t in {70, 82} else (None, "FIXTURE_NO_SIGNAL")
        ),
    )

    def candidate_for(hid, signal, t, context, split_end_index):
        entry_index = t + 1
        return ({
            "candidate_event_id": f"time-fixture-{t}",
            "direction": "LONG",
            "entry": 100.0,
            "stop_loss": 99.0,
            "take_profit": 110.0,
            "entry_timestamp": sde.ts(context[entry_index]),
        }, None)

    monkeypatch.setattr(sde, "candidate_for", candidate_for)
    callback = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = SimpleNamespace(end_open_time_exclusive=rows[-1]["open_time"] + 14_400)
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
    }

    events = callback(rows, hypothesis, split)
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    resolved = [e for e in events if e["event_type"] == "RESOLVED"]

    # The frozen RANGE Wave02 horizon is 12 bars. Entry is row 71;
    # TIME resolves on row 82 and closes at row 83's open timestamp.
    # A decision on that exact close is eligible at t=82.
    assert candidates[0]["event_time"] == rows[70]["open_time"] + 14_400
    assert candidates[1]["event_time"] == rows[82]["open_time"] + 14_400
    assert resolved[0]["exit_reason"] == "TIME"
    assert resolved[0]["exit_time"] == rows[83]["open_time"]
