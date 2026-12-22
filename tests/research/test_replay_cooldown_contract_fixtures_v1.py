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


def test_range_early_exit_keeps_full_96_bar_cooldown_and_boundary_is_inclusive(monkeypatch):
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

    # Decision 219 enters at 220 and exits immediately, but Range remains locked
    # through decision 314. Decision 315 is the first allowed decision.
    assert [e["event_time"] for e in candidates] == [
        base + 220 * 900, base + 316 * 900,
    ]
    assert len(overlaps) == 95
    assert [e["exit_reason"] for e in outcomes] == ["STOP", "TARGET"]


def _sde_rows(count=100):
    base = 1_609_459_200
    rows = [{
        "open_time": base + i * 14_400, "closed": True,
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "quote_volume": 1000.0, "volume": 10.0,
    } for i in range(count)]
    # Candidate at decision 70 enters at 71 and stops on that candle.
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


def _install_sde_range_candidate(monkeypatch):
    from research import sde_wave02_evaluator_v2 as sde
    import research.sde_blackbox_replay_adapter_v1 as module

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
            ({"fixture_signal": True}, None) if t == 70 else (None, "FIXTURE_NO_SIGNAL")
        ),
    )

    def candidate_for(hid, signal, t, context, split_end_index):
        entry_index = t + 1
        return ({
            "candidate_event_id": f"censored-fixture-{t}",
            "direction": "LONG",
            "entry": 100.0,
            "stop_loss": 99.0,
            "take_profit": 110.0,
            "entry_timestamp": sde.ts(context[entry_index]),
        }, None)

    monkeypatch.setattr(sde, "candidate_for", candidate_for)


def test_sde_censored_at_split_boundary_is_not_resolved_from_next_split(monkeypatch):
    from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter

    rows = _sde_rows(100)
    _install_sde_range_candidate(monkeypatch)
    callback = build_sde_wave02_adapter(authorized_context_rows=rows)
    # The split ends at row 73; there are more authorized rows after the split.
    split = SimpleNamespace(end_open_time_exclusive=rows[73]["open_time"])
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
    }

    events = callback(rows, hypothesis, split)
    censored = [e for e in events if e["event_type"] == "CENSORED"]
    assert len(censored) == 1
    assert censored[0]["reason_code"] == "SPLIT_OR_DATA_END_BEFORE_RESOLUTION"
    assert censored[0]["candidate_event_id"] == "censored-fixture-70"
    assert not [e for e in events if e["event_type"] == "RESOLVED"]


def test_sde_censored_at_data_end_uses_same_ambiguous_reason_as_split_end(monkeypatch):
    from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter

    rows = _sde_rows(74)
    _install_sde_range_candidate(monkeypatch)
    callback = build_sde_wave02_adapter(authorized_context_rows=rows)
    split = SimpleNamespace(end_open_time_exclusive=rows[-1]["open_time"] + 14_400)
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
    }

    events = callback(rows, hypothesis, split)
    censored = [e for e in events if e["event_type"] == "CENSORED"]
    assert len(censored) == 1
    # Current schema conflates data exhaustion with split-boundary censoring.
    assert censored[0]["reason_code"] == "SPLIT_OR_DATA_END_BEFORE_RESOLUTION"
    assert not [e for e in events if e["event_type"] == "RESOLVED"]


def test_sde_decision_at_split_end_is_skipped_without_phantom_candidate(monkeypatch):
    from research.sde_blackbox_replay_adapter_v1 import build_sde_wave02_adapter

    rows = _sde_rows(100)
    _install_sde_range_candidate(monkeypatch)
    callback = build_sde_wave02_adapter(authorized_context_rows=rows)
    # Decision at row 70 closes at row 71 open, which is outside this split.
    split = SimpleNamespace(end_open_time_exclusive=rows[71]["open_time"])
    hypothesis = {
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
    }

    events = callback(rows, hypothesis, split)
    assert not [e for e in events if e["event_type"] in {"CANDIDATE", "ENTRY", "CENSORED"}]


def _install_range_candidate(monkeypatch):
    import research.blackbox_range_replay_adapter_v1 as module

    candidate = SimpleNamespace(
        state="RESEARCH_CANDIDATE", direction="LONG", reason_codes=(),
        feature_snapshot={
            "choppiness_14": 61.0,
            "ema50_slope_atr_1h": 0.1,
            "ema50_slope_atr_4h": 0.1,
        },
        entry_reference=100.0, stop_loss=99.0, take_profit=110.0,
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


def _run_range_censored_fixture(monkeypatch, rows15, split_end):
    from research.blackbox_range_replay_adapter_v1 import build_blackbox_range_v2_adapter

    base = rows15[0]["open_time"]
    _install_range_candidate(monkeypatch)
    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=_range_htf_rows(base, "1h", 3600),
        bars_4h_rows=_range_htf_rows(base, "4h", 14400),
    )
    hypothesis = {
        "hypothesis_id": "FIXTURE-RANGE-CENSORED",
        "adapter_id": "blackbox_range_v2",
        "definition": {
            "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q4",
            "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
        },
    }
    return callback(rows15, hypothesis, SimpleNamespace(end_open_time_exclusive=split_end))


def test_range_censored_at_split_end_does_not_consume_next_split_rows(monkeypatch):
    base = 1_700_000_000
    rows15 = _range_rows15(base, 230)
    split_end = base + 223 * 900
    events = _run_range_censored_fixture(monkeypatch, rows15, split_end)

    censored = [e for e in events if e["event_type"] == "CENSORED"]
    assert len(censored) == 1
    assert censored[0]["exit_reason"] == "INSUFFICIENT_FUTURE_BARS"
    assert censored[0]["event_time"] == base + 222 * 900
    assert not [e for e in events if e["event_type"] == "RESOLVED"]


def test_range_censored_at_data_end_is_indistinguishable_in_current_journal(monkeypatch):
    base = 1_700_000_000
    rows15 = _range_rows15(base, 223)
    # Split extends beyond available rows: the only boundary is data exhaustion.
    split_end = base + 230 * 900
    events = _run_range_censored_fixture(monkeypatch, rows15, split_end)

    censored = [e for e in events if e["event_type"] == "CENSORED"]
    assert len(censored) == 1
    assert censored[0]["exit_reason"] == "INSUFFICIENT_FUTURE_BARS"
    assert censored[0]["event_time"] == base + 222 * 900
    assert not [e for e in events if e["event_type"] == "RESOLVED"]
