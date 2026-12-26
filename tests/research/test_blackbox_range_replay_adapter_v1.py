from types import SimpleNamespace

import pytest

from research.blackbox_range_replay_adapter_v1 import (
    _motif_matches, _resolve_long, build_blackbox_range_v2_adapter,
)
from forward.universal_indicator_engine_v1 import OHLCVBar


def test_motif_predicate_is_bounded_and_fail_closed():
    assert _motif_matches({"choppiness_14": 61.0}, {
        "feature": "choppiness_14", "operator": "gte", "value": 58,
    })
    assert not _motif_matches({"choppiness_14": 57.0}, {
        "feature": "choppiness_14", "operator": "gte", "value": 58,
    })
    assert not _motif_matches({"choppiness_14": 61.0}, {
        "feature": "choppiness_14", "operator": "python", "value": 58,
    })


def test_motif_between_checks_both_bounds():
    definition = {"feature": "range_width_atr", "operator": "between", "value": [3.0, 14.0]}
    assert _motif_matches({"range_width_atr": 8.0}, definition)
    assert not _motif_matches({"range_width_atr": 15.0}, definition)


def test_long_resolution_is_stop_first_when_both_levels_touch():
    bars = [OHLCVBar(1_700_000_000, 100, 112, 88, 101, 1, 1, True)]
    result = _resolve_long(100, 90, 110, bars)
    assert result["status"] == "RESOLVED"
    assert result["exit_reason"] == "STOP"
    assert result["exit_price"] == 90


def test_range_adapter_requires_closed_canonical_multitimeframe_inputs():
    try:
        build_blackbox_range_v2_adapter(
            bars_1h_rows=[{"open_time": 1, "closed": False}],
            bars_4h_rows=[],
        )
    except ValueError as exc:
        assert "CLOSED_GATEIO_CANDLE_REQUIRED" in str(exc)
    else:
        raise AssertionError("unclosed input must fail closed")


def test_canonical_blackbox_quartile_motif_uses_frozen_cutoffs_and_regime():
    definition = {
        "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q4",
        "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
    }
    assert _motif_matches({"choppiness_14": 61.0}, definition, "RANGE")
    assert not _motif_matches({"choppiness_14": 59.0}, definition, "RANGE")
    assert not _motif_matches({"choppiness_14": 61.0}, definition, "NO_TRADE")


def test_range_adapter_emits_regime_bound_no_trade_events_with_real_candle_windows(monkeypatch):
    import research.blackbox_range_replay_adapter_v1 as adapter_module

    base = 1_700_000_000
    # 15m decision windows begin after the full 220-bar higher-timeframe warmup.
    observed = base + 220 * 900
    rows15 = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": observed - 220 * 900 + i * 900,
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(222)]
    rows1h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h",
        "closed": True, "open_time": observed - 3600 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    rows4h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h",
        "closed": True, "open_time": observed - 14400 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    fake_candidate = SimpleNamespace(
        state="NO_CANDIDATE", direction="NONE", reason_codes=("TEST_ENGINE_NO_CANDIDATE",),
        feature_snapshot={
            "choppiness_14": 61.0, "ema50_slope_atr_1h": 0.1, "ema50_slope_atr_4h": 0.1,
        },
        entry_reference=None, stop_loss=None, take_profit=None,
        family_id="range_mean_reversion", family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_version="2.0.0-research",
    )
    engine_calls = []
    hash_calls = []
    original_window_hash = adapter_module.range_input_window_sha256
    def counted_window_hash(bars):
        hash_calls.append(len(bars))
        return original_window_hash(bars)
    monkeypatch.setattr(adapter_module, "range_input_window_sha256", counted_window_hash)
    monkeypatch.setattr(adapter_module, "evaluate_range_strategy", lambda **_: (engine_calls.append(1) or fake_candidate))
    monkeypatch.setattr(adapter_module, "diagnose_range_candidate", lambda *_, **__: {
        "status": "COMPLETE",
        "checks": {
            "range_classifier": {"status": "PASS"},
            "trend_strength": {"status": "PASS"},
            "higher_timeframe_directional_pressure": {"status": "PASS"},
        },
    })
    discovery_rows = []
    evaluation_cache = {}
    window_cache = {}
    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h, discovery_sink=discovery_rows,
        evaluation_cache=evaluation_cache, window_cache=window_cache,
    )
    split = SimpleNamespace(end_open_time_exclusive=observed + 10_000)
    selection_policy = {
        "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
        "decision_timeframe": "15m", "stride_bars": 1,
        "ordinal_order": "CHRONOLOGICAL",
        "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
        "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
        "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
    }
    hypothesis = {"adapter_id": "blackbox_range_v2", "feature_definition": {
        "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q4",
        "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
    }, "_replay_context": {
        "run_id": "range-occurrence-fixture",
        "dataset_manifest_sha256": "a" * 64,
        "selection_policy": selection_policy,
    }}
    events = callback(rows15, hypothesis, split)
    assert events
    assert all(event["event_type"] == "NO_TRADE" for event in events)
    evaluated = [event for event in events if event.get("reason_code") == "TEST_ENGINE_NO_CANDIDATE"]
    assert len(evaluated) == 3
    assert all(event["market_regime"] == "RANGE" for event in evaluated)
    assert all(len(event["candidate_occurrence_key"]) == 64 for event in events)
    assert all(len(event["evaluation_selection_manifest_sha256"]) == 64 for event in events)
    assert [event["evaluation_ordinal"] for event in evaluated] == [219, 220, 221]
    assert [event["decision_candle_id"] for event in evaluated] == [
        str(base + index * 900) for index in (219, 220, 221)
    ]
    assert len(discovery_rows) == 3
    assert all(row["schema"] == "hes_blackbox_range_feature_snapshot_v1" for row in discovery_rows)
    assert all(row["research_only"] is True and row["outcomes_used_for_discovery"] is False for row in discovery_rows)
    assert all(row["training_eligible"] is False and row["execution_enabled"] is False for row in discovery_rows)
    assert all(row["input_window_sha256"].keys() == {"15m", "1h", "4h"} for row in discovery_rows)
    assert all("net_r" not in row and "outcome" not in row for row in discovery_rows)
    assert len(engine_calls) == 3
    second_hypothesis = {"adapter_id": "blackbox_range_v2", "feature_definition": {
        "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q3",
        "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
    }}
    callback(rows15, second_hypothesis, split)
    assert len(engine_calls) == 3
    assert len(hash_calls) == 9
    assert len(discovery_rows) == 3


def test_range_replay_coarse_stride_is_explicit_and_bounded():
    import research.blackbox_range_replay_adapter_v1 as adapter_module

    base = 1_700_000_000
    observed = base + 220 * 900
    rows15 = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": observed - 220 * 900 + i * 900,
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(222)]
    rows1h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h",
        "closed": True, "open_time": observed - 3600 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    rows4h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h",
        "closed": True, "open_time": observed - 14400 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    fake_candidate = SimpleNamespace(
        state="NO_CANDIDATE", direction="NONE", reason_codes=("TEST_ENGINE_NO_CANDIDATE",),
        feature_snapshot={"choppiness_14": 61.0, "ema50_slope_atr_1h": 0.1, "ema50_slope_atr_4h": 0.1},
        entry_reference=None, stop_loss=None, take_profit=None,
        family_id="range_mean_reversion", family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_version="2.0.0-research",
    )
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(adapter_module, "evaluate_range_strategy", lambda **_: fake_candidate)
    monkeypatch.setattr(adapter_module, "diagnose_range_candidate", lambda *_: {
        "status": "COMPLETE",
        "checks": {
            "range_classifier": {"status": "PASS"},
            "trend_strength": {"status": "PASS"},
            "higher_timeframe_directional_pressure": {"status": "PASS"},
        },
    })
    try:
        callback = build_blackbox_range_v2_adapter(
            bars_1h_rows=rows1h, bars_4h_rows=rows4h, bars_15m_context_rows=rows15,
        )
        split = SimpleNamespace(end_open_time_exclusive=observed + 10_000)
        hypothesis = {"adapter_id": "blackbox_range_v2", "definition": {
            "regime": "RANGE", "feature": "choppiness_14", "operator": "gte", "value": 0.0,
            "evaluation_stride_bars": 4,
        }}
        events = callback(rows15[220:], hypothesis, split)
        evaluated = [e for e in events if e.get("reason_code") == "TEST_ENGINE_NO_CANDIDATE"]
        assert len(evaluated) == 1
        assert evaluated[0]["evaluation_stride_bars"] == 4
    finally:
        monkeypatch.undo()


def test_range_candidate_entry_and_resolved_events_share_candidate_identity(monkeypatch):
    import research.blackbox_range_replay_adapter_v1 as adapter_module

    base = 1_700_000_000
    rows15 = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": base + i * 900,
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(222)]
    rows1h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h",
        "closed": True, "open_time": base - 3600 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    rows4h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h",
        "closed": True, "open_time": base - 14400 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    candidate = SimpleNamespace(
        state="RESEARCH_CANDIDATE", direction="LONG", reason_codes=(),
        feature_snapshot={"choppiness_14": 61.0, "ema50_slope_atr_1h": 0.1, "ema50_slope_atr_4h": 0.1},
        entry_reference=100.0, stop_loss=99.0, take_profit=105.0,
        family_id="range_mean_reversion", family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_version="2.0.0-research",
    )
    monkeypatch.setattr(adapter_module, "evaluate_range_strategy", lambda **_: candidate)
    monkeypatch.setattr(adapter_module, "diagnose_range_candidate", lambda *_: {
        "status": "COMPLETE",
        "checks": {
            "range_classifier": {"status": "PASS"},
            "trend_strength": {"status": "PASS"},
            "higher_timeframe_directional_pressure": {"status": "PASS"},
        },
    })
    callback = build_blackbox_range_v2_adapter(bars_1h_rows=rows1h, bars_4h_rows=rows4h)
    split = SimpleNamespace(end_open_time_exclusive=base + 221 * 900)
    hypothesis = {"hypothesis_id": "TEST-RANGE-HYP", "adapter_id": "blackbox_range_v2",
                  "definition": {"regime": "RANGE", "feature": "choppiness_14",
                                 "bucket": "Q4", "quantile_cutoffs_frozen_on_discovery_window": [40, 50, 60]}}
    events = callback(rows15, hypothesis, split)
    candidate_events = [e for e in events if e["event_type"] == "CANDIDATE"]
    entry_events = [e for e in events if e["event_type"] == "ENTRY"]
    resolved_events = [e for e in events if e["event_type"] == "RESOLVED"]
    assert len(candidate_events) == len(entry_events) == len(resolved_events) == 1
    linked_id = candidate_events[0]["candidate_event_id"]
    assert linked_id and entry_events[0]["candidate_event_id"] == linked_id
    assert resolved_events[0]["candidate_event_id"] == linked_id
    assert resolved_events[0]["exit_reason"] == "STOP"
    assert resolved_events[0]["exit_time"] is not None
    assert len(resolved_events[0]["outcome_window_sha256"]) == 64
    assert resolved_events[0]["costs_verified"] is False


def _cooldown_fixture(monkeypatch, *, candidate_indices, split_end_index,
                      low_overrides=None, high_overrides=None, trace_enabled=False):
    import research.blackbox_range_replay_adapter_v1 as adapter_module

    base = 1_700_000_000
    low_overrides = low_overrides or {}
    high_overrides = high_overrides or {}
    rows15 = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": base + i * 900,
        "open": 100.0, "high": high_overrides.get(i, 101.0),
        "low": low_overrides.get(i, 100.0), "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(split_end_index + 2)]
    rows1h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h",
        "closed": True, "open_time": base - 3600 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    rows4h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h",
        "closed": True, "open_time": base - 14400 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    candidate = SimpleNamespace(
        state="RESEARCH_CANDIDATE", direction="LONG", reason_codes=(),
        feature_snapshot={"choppiness_14": 61.0, "ema50_slope_atr_1h": 0.1,
                          "ema50_slope_atr_4h": 0.1},
        entry_reference=100.0, stop_loss=99.5, take_profit=105.5,
        family_id="range_mean_reversion", family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_version="2.0.0-research",
    )
    no_candidate = SimpleNamespace(
        state="NO_CANDIDATE", direction="NONE", reason_codes=("TEST_NO_CANDIDATE",),
        feature_snapshot=candidate.feature_snapshot, entry_reference=None,
        stop_loss=None, take_profit=None, family_id=candidate.family_id,
        family_version=candidate.family_version, policy_version=candidate.policy_version,
    )
    def evaluate(*, observed_at, **_):
        index = int((observed_at.timestamp() - base - 900) // 900)
        return candidate if index in set(candidate_indices) else no_candidate
    monkeypatch.setattr(adapter_module, "evaluate_range_strategy", evaluate)
    monkeypatch.setattr(adapter_module, "diagnose_range_candidate", lambda *_, **__: {
        "status": "COMPLETE",
        "checks": {
            "range_classifier": {"status": "PASS"},
            "trend_strength": {"status": "PASS"},
            "higher_timeframe_directional_pressure": {"status": "PASS"},
        },
    })
    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h, trace_enabled=trace_enabled,
    )
    split = SimpleNamespace(end_open_time_exclusive=base + split_end_index * 900)
    hypothesis = {
        "hypothesis_id": "TEST-COOLDOWN", "adapter_id": "blackbox_range_v2",
        "definition": {"regime": "RANGE", "feature": "choppiness_14",
                       "operator": "gte", "value": 0.0},
    }
    if trace_enabled:
        hypothesis["_replay_context"] = {
            "run_id": "range-cooldown-trace",
            "dataset_manifest_sha256": "e" * 64,
            "selection_policy": {
                "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
                "decision_timeframe": "15m", "stride_bars": 1,
                "ordinal_order": "CHRONOLOGICAL",
                "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
                "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
                "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
            },
        }
    return base, callback(rows15, hypothesis, split)


@pytest.mark.parametrize(
    ("low_overrides", "high_overrides", "expected_exit"),
    [({221: 99.0}, {}, "STOP"), ({}, {221: 106.0}, "TARGET")],
)
def test_range_cooldown_releases_at_actual_early_exit_close(
    monkeypatch, low_overrides, high_overrides, expected_exit
):
    base, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[220, 221], split_end_index=225,
        low_overrides=low_overrides, high_overrides=high_overrides,
    )
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    resolved = [e for e in events if e["event_type"] == "RESOLVED"]
    assert len(candidates) == 2
    assert [e["event_time"] for e in candidates] == [base + 221 * 900, base + 222 * 900]
    assert resolved[0]["exit_reason"] == expected_exit


def test_range_cooldown_blocks_until_time_exit_then_releases_on_exit_close(monkeypatch):
    base, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[220, 315, 316], split_end_index=320,
    )
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    overlaps = [e for e in events if e.get("reason_code") == "OVERLAP_EXCLUDED"]
    assert len(candidates) == 2
    assert candidates[-1]["event_time"] == base + 317 * 900
    assert any(e["event_time"] == base + 316 * 900 for e in overlaps)
    assert any(e.get("exit_reason") == "TIME" for e in events)


def test_range_cooldown_remains_locked_when_outcome_is_censored_at_split(monkeypatch):
    _, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[220, 221, 222], split_end_index=225,
    )
    assert len([e for e in events if e["event_type"] == "CANDIDATE"]) == 1
    assert len([e for e in events if e.get("reason_code") == "OVERLAP_EXCLUDED"]) == 2


def test_range_split_is_half_open_for_decision_close_and_next_open_entry(monkeypatch):
    base, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[221, 222], split_end_index=223,
    )
    candidates = [e for e in events if e["event_type"] == "CANDIDATE"]
    entries = [e for e in events if e["event_type"] == "ENTRY"]
    assert len(candidates) == len(entries) == 1
    assert candidates[0]["event_time"] == base + 222 * 900
    assert entries[0]["event_time"] == base + 222 * 900
    assert all(e["event_time"] < base + 223 * 900 for e in events)


def test_range_adapter_trace_is_opt_in_and_binds_real_engine_trace_to_occurrence():
    base = 1_700_000_000
    rows15 = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "closed": True, "open_time": base + i * 900,
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(222)]
    observed = base + 220 * 900
    rows1h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h",
        "closed": True, "open_time": observed - 3600 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    rows4h = [{
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "4h",
        "closed": True, "open_time": observed - 14400 * (220 - i),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
        "volume": 10.0, "quote_volume": 1000.0,
    } for i in range(220)]
    selection_policy = {
        "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
        "decision_timeframe": "15m", "stride_bars": 1,
        "ordinal_order": "CHRONOLOGICAL",
        "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
        "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
        "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
    }
    hypothesis = {
        "adapter_id": "blackbox_range_v2",
        "hypothesis_id": "RANGE-TRACE-REAL-ENGINE",
        "definition": {"family_id": "range_mean_reversion", "regime": "RANGE",
            "feature": "choppiness_14", "operator": "gte", "value": 0.0},
        "_replay_context": {"run_id": "range-trace-real-engine",
            "dataset_manifest_sha256": "b" * 64, "selection_policy": selection_policy},
    }
    split = SimpleNamespace(
        start_open_time=rows15[220]["open_time"],
        end_open_time_exclusive=observed + 10_000,
        split_id="range-trace-fixture",
    )
    common = dict(bars_1h_rows=rows1h, bars_4h_rows=rows4h, bars_15m_context_rows=rows15)
    plain_callback = build_blackbox_range_v2_adapter(**common)
    traced_callback = build_blackbox_range_v2_adapter(**common, trace_enabled=True)
    plain_events = plain_callback([rows15[220]], hypothesis, split)
    traced_events = traced_callback([rows15[220]], hypothesis, split)
    assert plain_events
    assert all("predicate_trace" not in event for event in plain_events)
    assert [{k: v for k, v in event.items() if k not in {"predicate_trace", "control_flow_trace", "source_events"}} for event in traced_events] == plain_events
    traced_decisions = [event for event in traced_events if "predicate_trace" in event]
    assert traced_decisions
    assert "control_flow_trace" in traced_decisions[0]
    # Diagnostic branch evidence is emitted from the diagnostic's own source predicates.
    # This adapter fixture has no selected reversal direction; both source branches are false.
    diagnostic_branches = {
        row["branch_id"]: row for row in traced_decisions[0]["control_flow_trace"]
        if row["event_type"] == "BRANCH_DECIDED"
    }
    assert diagnostic_branches["LONG_SETUP_SELECTED"]["selected"] is False
    assert diagnostic_branches["SHORT_SETUP_SELECTED"]["selected"] is False
    assert any(row.get("event_type") == "BRANCH_DECIDED"
               and row.get("branch_id") == "DIAGNOSTIC_COMPLETE"
               and row.get("selected") is True
               for row in traced_decisions[0]["control_flow_trace"])
    assert any(row["event_type"] == "APPLICABILITY_DECIDED"
               and row["check_id"] == "DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY"
               for row in traced_decisions[0]["control_flow_trace"])
    assert any(row["event_type"] == "APPLICABILITY_DECIDED"
               for row in traced_decisions[0]["source_events"])
    assert not any(row["check_id"] == "UNAMBIGUOUS_SWEEP_RECLAIM"
                   for row in traced_decisions[0]["predicate_trace"])
    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST, validate_predicate_trace
    trace = traced_decisions[0]["predicate_trace"]
    source_events = traced_decisions[0]["source_events"]
    assert source_events
    assert [row["source_event_ordinal"] for row in source_events] == list(range(len(source_events)))
    assert all(row["occurrence_key"] == traced_decisions[0]["candidate_occurrence_key"] for row in source_events)
    assert all(row["decision_candle_id"] == traced_decisions[0]["decision_candle_id"] for row in source_events)
    assert all(row["evaluation_ordinal"] == traced_decisions[0]["evaluation_ordinal"] for row in source_events)
    assert validate_predicate_trace(trace, manifest=RANGE_V2_GATE_MANIFEST)["valid"] is True
    assert trace
    assert [row["evaluation_order"] for row in trace] == list(range(len(trace)))
    assert all(row["evaluated_at"] == traced_decisions[0]["event_time"] for row in trace)
    assert all(row["input_evidence_sha256"] for row in trace)
    assert any(row["schema"] == "hes_range_engine_predicate_trace_v1"
               and row["provenance"] == "STRATEGY_LOCAL_CHECK" for row in trace)
    assert any(row["schema"] == "hes_range_adapter_predicate_trace_v1"
               and row["provenance"] == "ADAPTER_EXECUTION_CHECK" for row in trace)
    assert any(row["check_id"] == "RANGE_REGIME_CLASSIFICATION" for row in trace)
    assert traced_decisions[0]["decision_candle_id"] == str(rows15[220]["open_time"])
    assert len(traced_decisions[0]["candidate_occurrence_key"]) == 64



def test_range_real_candidate_full_manifest_reconciles_to_journal_v2(monkeypatch, tmp_path):
    import math
    import forward.range_strategy_engine_v2 as engine
    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST, gate_manifest_digest
    from research.sde_replay_gate_reconciler_v1 import (
        CONTRACT_ID, ReplayGateReconciliationError, reconcile_source_events,
    )
    from sde_replay_journal_v2_test_support import (
        validate_reconciled_gate_rows_with_journal_v2,
        validate_reconciled_occurrences_with_journal_v2,
    )

    observed = 2_000_000_000

    def series(count, seconds, base=100.0):
        first = observed - count * seconds
        output, previous = [], base
        for index in range(count):
            close = base + 5.0 * math.sin(index * 0.25)
            opening = previous
            high, low = max(opening, close) + 0.8, min(opening, close) - 0.8
            output.append(OHLCVBar(
                first + index * seconds, opening, high, low, close,
                10.0, close * 10.0, True,
            ))
            previous = close
        return output

    bars15 = series(240, 900)
    prior = bars15[-65:-1]
    lower = engine._percentile(
        [bar.low for bar in prior], engine.BOUNDARY_LOW_QUANTILE,
    )
    entry = lower + 1.0
    bars15[-1] = OHLCVBar(
        bars15[-1].timestamp, lower + 0.5, lower + 1.3, lower - 0.5,
        entry, 10.0, entry * 10.0, True,
    )
    bars15.append(OHLCVBar(
        observed, entry, entry + 1.0, entry - 1.0, entry + 0.2,
        10.0, (entry + 0.2) * 10.0, True,
    ))
    bars1h = series(240, 3600)
    bars4h = series(240, 14400)

    def fake_indicators(bars, volume_semantics_qualified=True):
        step = bars[1].timestamp - bars[0].timestamp
        if step == 900:
            stamp = bars[-1].timestamp
            rsi_value, mfi_value = (
                (42.0, 52.0) if stamp == observed
                else (40.0, 48.0) if stamp == observed - 900
                else (35.0, 43.0)
            )
            values = {
                "atr_14": 2.0, "adx_14": 15.0, "choppiness_14": 65.0,
                "efficiency_ratio_20": 0.10,
                "rsi_14": rsi_value, "mfi_14": mfi_value,
            }
        else:
            values = {"atr_14": 2.0, "adx_14": 15.0, "ema_50": 100.0}
        return {key: SimpleNamespace(value=value) for key, value in values.items()}

    monkeypatch.setattr(engine, "calculate_indicators", fake_indicators)

    def as_rows(bars, timeframe):
        return [{
            "source": "gateio_public_spot", "symbol": "BTC_USDT",
            "timeframe": timeframe, "closed": True, "open_time": bar.timestamp,
            "open": bar.open, "high": bar.high, "low": bar.low, "close": bar.close,
            "volume": bar.volume, "quote_volume": bar.quote_volume,
        } for bar in bars]

    rows15 = as_rows(bars15, "15m")
    rows1h = as_rows(bars1h, "1h")
    rows4h = as_rows(bars4h, "4h")
    selected = rows15[239]
    run_id = "range-full-manifest"
    selection_policy = {
        "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
        "decision_timeframe": "15m", "stride_bars": 1,
        "ordinal_order": "CHRONOLOGICAL",
        "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
        "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
        "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
    }
    hypothesis = {
        "adapter_id": "blackbox_range_v2",
        "hypothesis_id": "RANGE-FULL-MANIFEST-LONG-CANDIDATE",
        "definition": {
            "family_id": "range_mean_reversion", "regime": "RANGE",
            "feature": "choppiness_14", "operator": "gte", "value": 0.0,
        },
        "_replay_context": {
            "run_id": run_id, "dataset_manifest_sha256": "c" * 64,
            "selection_policy": selection_policy,
        },
    }
    split = SimpleNamespace(
        start_open_time=selected["open_time"],
        end_open_time_exclusive=observed + 9000,
        split_id="range-full-manifest-dev",
    )
    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h,
        bars_15m_context_rows=rows15, trace_enabled=True,
    )
    events = callback([selected], hypothesis, split)
    occurrence = next((row for row in events if row.get("event_type") == "CANDIDATE"
                       and row.get("source_events")), None)
    assert occurrence is not None, [(row.get("event_type"), row.get("reason_code")) for row in events]
    assert occurrence["candidate_occurrence_key"]
    source_events = occurrence["source_events"]
    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": occurrence["candidate_occurrence_key"],
        "decision_candle_id": occurrence["decision_candle_id"],
        "evaluation_ordinal": occurrence["evaluation_ordinal"],
        "source_event_time_s": source_events[0]["source_event_time_s"],
    }
    reconciled = reconcile_source_events(
        source_events, manifest=RANGE_V2_GATE_MANIFEST, envelope=envelope,
    )
    assert reconciled["valid"] is True
    assert len(reconciled["journal_gate_rows"]) == len(RANGE_V2_GATE_MANIFEST["entries"])

    from research.historical_replay_journal_writer_v1 import (
        ReplayJournalWriterV2, build_journal_v2_run_manifest,
    )
    v2_manifest = build_journal_v2_run_manifest(
        run_id=run_id, adapter_gate_manifest=RANGE_V2_GATE_MANIFEST,
        selection_manifest_sha256=occurrence["evaluation_selection_manifest_sha256"],
        selected_decision_candle_ids=[occurrence["decision_candle_id"]],
    )
    candidate_id = occurrence["candidate_event_id"]
    lifecycle = [
        row for row in events
        if row.get("candidate_event_id") == candidate_id
        and row.get("event_type") in {"ENTRY", "RESOLVED", "CENSORED"}
    ]
    journal_path = tmp_path / "range-candidate-journal-v2.jsonl"
    with ReplayJournalWriterV2(
        path=journal_path, run_manifest=v2_manifest,
        started_at_event_time_s=split.start_open_time,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        persisted = writer.record_occurrence(
            event=occurrence, source_events=source_events,
            adapter_gate_manifest=RANGE_V2_GATE_MANIFEST,
            lifecycle_events=lifecycle,
        )
        completed = writer.complete(event_time_s=split.end_open_time_exclusive)
    readback = ReplayJournalWriterV2.read_back_validate(
        journal_path, run_manifest=v2_manifest,
    )
    assert persisted["valid"] is True
    assert completed["candidate_count"] == readback["candidate_count"] == 1
    assert readback["occurrence_count"] == 1
    journal = validate_reconciled_gate_rows_with_journal_v2(
        occurrence, RANGE_V2_GATE_MANIFEST, reconciled["journal_gate_rows"],
        source_events, run_id=run_id,
    )
    assert journal["valid"] is True
    assert journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"

    # Inject each real Diagnostic early return at its source boundary. The
    # adapter must preserve the failed controller and prove every skipped gate.
    import research.blackbox_range_replay_adapter_v1 as range_adapter_module
    from dataclasses import replace
    original_diagnostic = range_adapter_module.diagnose_range_candidate
    early_cases = (
        ("candidate_type", "DIAG_CANDIDATE_TYPE_VALID"),
        ("features", "DIAG_FEATURES_AND_WINDOW_AVAILABLE"),
        ("closed_window", "DIAG_CLOSED_15M_WINDOW_VALID"),
        ("atr", "DIAG_ATR_VALID"),
        ("snapshot", "DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW"),
    )
    for failure, failed_controller in early_cases:
        def diagnostic_early_failure(candidate, bars, *, _failure=failure, **kwargs):
            if _failure == "candidate_type":
                candidate = object()
            elif _failure == "features":
                candidate = replace(candidate, feature_snapshot={})
            elif _failure == "closed_window":
                bars = list(bars)
                current = bars[-1]
                bars[-1] = OHLCVBar(
                    current.timestamp, current.open, current.high, current.low,
                    current.close, current.volume, current.quote_volume, False,
                )
            elif _failure == "atr":
                features = dict(candidate.feature_snapshot)
                features["atr_14"] = 0.0
                candidate = replace(candidate, feature_snapshot=features)
            elif _failure == "snapshot":
                features = dict(candidate.feature_snapshot)
                features["range_lower"] += 0.25
                candidate = replace(candidate, feature_snapshot=features)
            return original_diagnostic(candidate, bars, **kwargs)

        monkeypatch.setattr(
            range_adapter_module, "diagnose_range_candidate", diagnostic_early_failure,
        )
        early_events = callback([selected], hypothesis, split)
        early_occurrence = next(
            (row for row in early_events if row.get("event_type") == "DATA_EXCLUDED"
             and row.get("source_events")), None,
        )
        assert early_occurrence is not None, failure
        early_source_events = early_occurrence["source_events"]
        assert any(row["event_type"] == "PREDICATE_EVALUATED"
                   and row.get("check_id") == failed_controller
                   and row.get("result") == "FAIL" for row in early_source_events)
        assert any(row["event_type"] == "APPLICABILITY_DECIDED"
                   and row.get("controller_identity", {}).get("check_id") == failed_controller
                   for row in early_source_events)
        early_envelope = {
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
            "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
            "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
            "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
            "occurrence_key": early_occurrence["candidate_occurrence_key"],
            "decision_candle_id": early_occurrence["decision_candle_id"],
            "evaluation_ordinal": early_occurrence["evaluation_ordinal"],
            "source_event_time_s": early_source_events[0]["source_event_time_s"],
        }
        early_reconciled = reconcile_source_events(
            early_source_events, manifest=RANGE_V2_GATE_MANIFEST,
            envelope=early_envelope,
        )
        assert early_reconciled["valid"] is True, failure
        early_rows = {
            row["check_id"]: row for row in early_reconciled["journal_gate_rows"]
        }
        assert early_rows["DIAG_ENGINE_FIRST_FAILURE_PARITY"]["status"] == "NOT_APPLICABLE"
        assert early_rows["DISCOVERED_MOTIF_MATCH"]["status"] == "NOT_APPLICABLE"
        assert early_rows["ENGINE_RESEARCH_CANDIDATE"]["status"] == "NOT_APPLICABLE"
        early_journal = validate_reconciled_gate_rows_with_journal_v2(
            early_occurrence, RANGE_V2_GATE_MANIFEST,
            early_reconciled["journal_gate_rows"], early_source_events,
            run_id=run_id,
        )
        assert early_journal["valid"] is True, failure
        assert early_journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"
    monkeypatch.setattr(
        range_adapter_module, "diagnose_range_candidate", original_diagnostic,
    )

    # Split boundary: the decision candle is selected, but no next-open row
    # exists inside the split context. Downstream overlap/geometry are N/A only
    # because the actual split-contiguity predicate failed.
    split_callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h,
        bars_15m_context_rows=rows15[:-1], trace_enabled=True,
    )
    split_events = split_callback([selected], hypothesis, split)
    split_occurrence = next(
        (row for row in split_events if row.get("event_type") == "REJECTED"
         and row.get("reason_code") == "NEXT_OPEN_NOT_CONTIGUOUS_OR_OUTSIDE_SPLIT"
         and row.get("source_events")), None,
    )
    assert split_occurrence is not None, [
        (row.get("event_type"), row.get("reason_code"), bool(row.get("source_events")))
        for row in split_events
    ]
    split_source_events = split_occurrence["source_events"]
    split_envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": split_occurrence["candidate_occurrence_key"],
        "decision_candle_id": split_occurrence["decision_candle_id"],
        "evaluation_ordinal": split_occurrence["evaluation_ordinal"],
        "source_event_time_s": split_source_events[0]["source_event_time_s"],
    }
    split_reconciled = reconcile_source_events(
        split_source_events, manifest=RANGE_V2_GATE_MANIFEST,
        envelope=split_envelope,
    )
    split_rows = {row["check_id"]: row for row in split_reconciled["journal_gate_rows"]}
    assert split_rows["NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT"]["status"] == "FAIL"
    assert split_rows["ADAPTER_OVERLAP_LOCK_CLEAR"]["status"] == "NOT_APPLICABLE"
    assert split_rows["NEXT_OPEN_LONG_GEOMETRY_VALID"]["status"] == "NOT_APPLICABLE"
    split_journal = validate_reconciled_gate_rows_with_journal_v2(
        split_occurrence, RANGE_V2_GATE_MANIFEST,
        split_reconciled["journal_gate_rows"], split_source_events, run_id=run_id,
    )
    assert split_journal["valid"] is True

    # Geometry: keep the real engine candidate and alter only the next-open
    # candle so its open invalidates the candidate's actual stop/target geometry.
    geometry_rows15 = [dict(row) for row in rows15]
    geometry_rows15[240].update({
        "open": 1_000_000.0, "high": 1_000_001.0,
        "low": 999_999.0, "close": 1_000_000.0,
    })
    geometry_callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h,
        bars_15m_context_rows=geometry_rows15, trace_enabled=True,
    )
    geometry_events = geometry_callback([selected], hypothesis, split)
    geometry_occurrence = next(
        (row for row in geometry_events if row.get("event_type") == "REJECTED"
         and row.get("reason_code") == "NEXT_OPEN_INVALIDATES_LONG_GEOMETRY"
         and row.get("source_events")), None,
    )
    assert geometry_occurrence is not None
    geometry_source_events = geometry_occurrence["source_events"]
    geometry_envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": geometry_occurrence["candidate_occurrence_key"],
        "decision_candle_id": geometry_occurrence["decision_candle_id"],
        "evaluation_ordinal": geometry_occurrence["evaluation_ordinal"],
        "source_event_time_s": geometry_source_events[0]["source_event_time_s"],
    }
    geometry_reconciled = reconcile_source_events(
        geometry_source_events, manifest=RANGE_V2_GATE_MANIFEST,
        envelope=geometry_envelope,
    )
    geometry_rows = {
        row["check_id"]: row for row in geometry_reconciled["journal_gate_rows"]
    }
    assert geometry_rows["NEXT_OPEN_LONG_GEOMETRY_VALID"]["status"] == "FAIL"
    geometry_journal = validate_reconciled_gate_rows_with_journal_v2(
        geometry_occurrence, RANGE_V2_GATE_MANIFEST,
        geometry_reconciled["journal_gate_rows"], geometry_source_events,
        run_id=run_id,
    )
    assert geometry_journal["valid"] is True

    # A second real engine candidate inside the first candidate's unresolved
    # position must be rejected by the overlap lock and still reconcile every
    # manifest gate through Journal v2.
    second_lower = engine._percentile(
        [bar.low for bar in bars15[176:240]], engine.BOUNDARY_LOW_QUANTILE,
    )
    first_stop = rows15[239]["low"] - engine.STOP_BUFFER_ATR * 2.0
    second_low = max(
        first_stop + 0.05,
        min(second_lower - 0.1, rows15[239]["open"] - 0.8),
    )
    assert first_stop < second_low < second_lower
    overlap_rows15 = [
        *rows15[:240],
        {
            **rows15[239], "open_time": observed,
            "low": second_low,
        },
        {
            **rows15[239], "open_time": observed + 900,
            "open": entry + 0.1, "high": entry + 1.0,
            "low": second_lower - 0.2, "close": entry + 0.2,
        },
    ]
    overlap_callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h,
        bars_15m_context_rows=overlap_rows15, trace_enabled=True,
    )
    overlap_events = overlap_callback(
        [selected, overlap_rows15[240]], hypothesis, split,
    )
    overlap_occurrence = next(
        (row for row in overlap_events if row.get("event_type") == "REJECTED"
         and row.get("reason_code") == "OVERLAP_EXCLUDED"
         and row.get("source_events")), None,
    )
    assert overlap_occurrence is not None, [
        (row.get("event_type"), row.get("reason_code"))
        for row in overlap_events
    ]
    overlap_source_events = overlap_occurrence["source_events"]
    overlap_envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": overlap_occurrence["candidate_occurrence_key"],
        "decision_candle_id": overlap_occurrence["decision_candle_id"],
        "evaluation_ordinal": overlap_occurrence["evaluation_ordinal"],
        "source_event_time_s": overlap_source_events[0]["source_event_time_s"],
    }
    overlap_reconciled = reconcile_source_events(
        overlap_source_events, manifest=RANGE_V2_GATE_MANIFEST,
        envelope=overlap_envelope,
    )
    assert overlap_reconciled["valid"] is True
    overlap_rows = {
        row["check_id"]: row for row in overlap_reconciled["journal_gate_rows"]
    }
    assert overlap_rows["ADAPTER_OVERLAP_LOCK_CLEAR"]["status"] == "FAIL"
    assert overlap_rows["NEXT_OPEN_LONG_GEOMETRY_VALID"]["status"] == "NOT_APPLICABLE"
    first_overlap_candidate = next(
        row for row in overlap_events
        if row.get("event_type") == "CANDIDATE" and row.get("source_events")
    )
    first_overlap_source_events = first_overlap_candidate["source_events"]
    first_overlap_reconciled = reconcile_source_events(
        first_overlap_source_events, manifest=RANGE_V2_GATE_MANIFEST,
        envelope={
            "reconciliation_contract": CONTRACT_ID,
            "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
            "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
            "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
            "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
            "occurrence_key": first_overlap_candidate["candidate_occurrence_key"],
            "decision_candle_id": first_overlap_candidate["decision_candle_id"],
            "evaluation_ordinal": first_overlap_candidate["evaluation_ordinal"],
            "source_event_time_s": first_overlap_source_events[0]["source_event_time_s"],
        },
    )
    overlap_journal = validate_reconciled_occurrences_with_journal_v2(
        [
            {
                "event": first_overlap_candidate,
                "gate_rows": first_overlap_reconciled["journal_gate_rows"],
                "source_events": first_overlap_source_events,
            },
            {
                "event": overlap_occurrence,
                "gate_rows": overlap_reconciled["journal_gate_rows"],
                "source_events": overlap_source_events,
            },
        ],
        RANGE_V2_GATE_MANIFEST, run_id=run_id,
    )
    assert overlap_journal["valid"] is True
    assert overlap_journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"

    # Removing a real unconditional source event must fail closed at Reconciler.
    hostile = [row for row in source_events if not (
        row["event_type"] == "PREDICATE_EVALUATED" and row.get("check_id") == "INPUT_SCOPE"
    )]
    with pytest.raises(ReplayGateReconciliationError):
        reconcile_source_events(hostile, manifest=RANGE_V2_GATE_MANIFEST, envelope=envelope)


def test_range_no_sweep_short_circuit_full_manifest_reconciles_to_journal_v2(monkeypatch):
    import math
    import forward.range_strategy_engine_v2 as engine
    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST, gate_manifest_digest
    from research.sde_replay_gate_reconciler_v1 import (
        CONTRACT_ID, ReplayGateReconciliationError, reconcile_source_events,
    )
    from sde_replay_journal_v2_test_support import validate_reconciled_gate_rows_with_journal_v2

    observed = 2_000_000_000

    def series(count, seconds, base=100.0):
        first = observed - count * seconds
        output, previous = [], base
        for index in range(count):
            close = base + 5.0 * math.sin(index * 0.25)
            opening = previous
            output.append(OHLCVBar(
                first + index * seconds, opening,
                max(opening, close) + 0.8, min(opening, close) - 0.8,
                close, 10.0, close * 10.0, True,
            ))
            previous = close
        return output

    bars15 = series(240, 900)
    prior = bars15[-65:-1]
    lower = engine._percentile(
        [bar.low for bar in prior], engine.BOUNDARY_LOW_QUANTILE,
    )
    entry = lower + 1.0
    # Deliberately keep the decision candle inside the range: neither side sweeps.
    bars15[-1] = OHLCVBar(
        bars15[-1].timestamp, entry, entry + 0.5, entry - 0.5,
        entry + 0.1, 10.0, (entry + 0.1) * 10.0, True,
    )
    bars15.append(OHLCVBar(
        observed, entry + 0.1, entry + 0.6, entry - 0.4,
        entry + 0.2, 10.0, (entry + 0.2) * 10.0, True,
    ))
    bars1h, bars4h = series(240, 3600), series(240, 14400)

    def fake_indicators(bars, volume_semantics_qualified=True):
        step = bars[1].timestamp - bars[0].timestamp
        if step == 900:
            current = bars[-1].timestamp == observed - 900
            values = {
                "atr_14": 2.0, "adx_14": 15.0, "choppiness_14": 65.0,
                "efficiency_ratio_20": 0.10,
                "rsi_14": 40.0 if current else 35.0,
                "mfi_14": 48.0 if current else 43.0,
            }
        else:
            values = {"atr_14": 2.0, "adx_14": 15.0, "ema_50": 100.0}
        return {key: SimpleNamespace(value=value) for key, value in values.items()}

    monkeypatch.setattr(engine, "calculate_indicators", fake_indicators)

    def as_rows(bars, timeframe):
        return [{
            "source": "gateio_public_spot", "symbol": "BTC_USDT",
            "timeframe": timeframe, "closed": True, "open_time": bar.timestamp,
            "open": bar.open, "high": bar.high, "low": bar.low, "close": bar.close,
            "volume": bar.volume, "quote_volume": bar.quote_volume,
        } for bar in bars]

    rows15, rows1h, rows4h = (
        as_rows(bars15, "15m"), as_rows(bars1h, "1h"), as_rows(bars4h, "4h")
    )
    selected = rows15[239]
    run_id = "range-no-sweep-short-circuit"
    selection_policy = {
        "selection_mode": "CHRONOLOGICAL_SPLIT_ROWS_AFTER_ADAPTER_STRIDE_AND_DECISION_CLOSE_FILTER",
        "decision_timeframe": "15m", "stride_bars": 1,
        "ordinal_order": "CHRONOLOGICAL",
        "ordinal_scope": "BEFORE_WARMUP_DIAGNOSTIC_MOTIF_CANDIDATE_OR_OUTCOME_FILTERING",
        "decision_candle_id": "SOURCE_OPEN_TIME_EPOCH_SECONDS",
        "decision_close_policy": "STRICTLY_BEFORE_SPLIT_END",
    }
    hypothesis = {
        "adapter_id": "blackbox_range_v2",
        "hypothesis_id": "RANGE-NO-SWEEP-SHORT-CIRCUIT",
        "definition": {
            "family_id": "range_mean_reversion", "regime": "RANGE",
            "feature": "choppiness_14", "operator": "gte", "value": 0.0,
        },
        "_replay_context": {
            "run_id": run_id, "dataset_manifest_sha256": "d" * 64,
            "selection_policy": selection_policy,
        },
    }
    split = SimpleNamespace(
        start_open_time=selected["open_time"],
        end_open_time_exclusive=observed + 9000,
        split_id="range-no-sweep-dev",
    )
    callback = build_blackbox_range_v2_adapter(
        bars_1h_rows=rows1h, bars_4h_rows=rows4h,
        bars_15m_context_rows=rows15, trace_enabled=True,
    )
    events = callback([selected], hypothesis, split)
    occurrence = next((row for row in events if row.get("source_events")), None)
    assert occurrence is not None, [(row.get("event_type"), row.get("reason_code")) for row in events]
    assert occurrence["event_type"] == "NO_TRADE"
    source_events = occurrence["source_events"]
    assert any(row["check_id"] == "UNAMBIGUOUS_SWEEP_RECLAIM"
               and row["result"] == "FAIL" for row in source_events
               if row["event_type"] == "PREDICATE_EVALUATED")
    assert {
        row["check_id"] for row in source_events if row["event_type"] == "APPLICABILITY_DECIDED"
    } >= {
        "LONG_RANGE_GEOMETRY", "SHORT_RANGE_GEOMETRY",
        "POSITIVE_PRICE_AND_NONNEGATIVE_COST", "FINITE_COST_ADJUSTED_GEOMETRY",
        "COST_ADJUSTED_NET_RR_FLOOR", "RESEARCH_CANDIDATE_FINALIZED",
        "SPOT_LONG_DIRECTION_AUTHORIZED", "NEXT_OPEN_CONTIGUOUS_WITHIN_SPLIT",
        "ADAPTER_OVERLAP_LOCK_CLEAR", "NEXT_OPEN_LONG_GEOMETRY_VALID",
    }
    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": occurrence["candidate_occurrence_key"],
        "decision_candle_id": occurrence["decision_candle_id"],
        "evaluation_ordinal": occurrence["evaluation_ordinal"],
        "source_event_time_s": source_events[0]["source_event_time_s"],
    }
    reconciled = reconcile_source_events(
        source_events, manifest=RANGE_V2_GATE_MANIFEST, envelope=envelope,
    )
    assert reconciled["valid"] is True
    assert len(reconciled["journal_gate_rows"]) == len(RANGE_V2_GATE_MANIFEST["entries"])
    rows = {row["check_id"]: row for row in reconciled["journal_gate_rows"]}
    assert rows["LONG_SETUP_SELECTED"]["status"] == "NOT_EVALUATED"
    assert rows["SHORT_SETUP_SELECTED"]["status"] == "NOT_EVALUATED"
    assert rows["LONG_RANGE_GEOMETRY"]["status"] == "NOT_APPLICABLE"
    assert rows["SHORT_RANGE_GEOMETRY"]["status"] == "NOT_APPLICABLE"
    assert rows["SPOT_LONG_DIRECTION_AUTHORIZED"]["status"] == "NOT_APPLICABLE"
    journal = validate_reconciled_gate_rows_with_journal_v2(
        occurrence, RANGE_V2_GATE_MANIFEST, reconciled["journal_gate_rows"],
        source_events, run_id=run_id,
    )
    assert journal["valid"] is True

    # Each source applicability witness is necessary: removing it must not
    # silently turn an unobserved downstream gate into an accepted absence.
    for missing_check_id in ("LONG_RANGE_GEOMETRY", "SPOT_LONG_DIRECTION_AUTHORIZED"):
        hostile = [
            row for row in source_events
            if not (
                row["event_type"] == "APPLICABILITY_DECIDED"
                and row.get("check_id") == missing_check_id
            )
        ]
        with pytest.raises(ReplayGateReconciliationError):
            reconcile_source_events(
                hostile, manifest=RANGE_V2_GATE_MANIFEST, envelope=envelope,
            )
    assert journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"



def test_range_overlap_short_circuit_emits_exact_geometry_applicability_witness(monkeypatch):
    _, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[220, 221], split_end_index=225,
        trace_enabled=True,
    )
    overlap = next(
        event for event in events
        if event.get("reason_code") == "OVERLAP_EXCLUDED" and event.get("source_events")
    )
    source_events = overlap["source_events"]
    assert any(row["event_type"] == "PREDICATE_EVALUATED"
               and row.get("check_id") == "ADAPTER_OVERLAP_LOCK_CLEAR"
               and row.get("result") == "FAIL" for row in source_events)
    geometry_applicability = next(
        row for row in source_events
        if row["event_type"] == "APPLICABILITY_DECIDED"
        and row.get("check_id") == "NEXT_OPEN_LONG_GEOMETRY_VALID"
    )
    assert geometry_applicability["applicable"] is False
    assert geometry_applicability["controller_identity"]["check_id"] == "ADAPTER_OVERLAP_LOCK_CLEAR"
    assert geometry_applicability["controller_result"] == "FAIL"
    assert [row["source_event_ordinal"] for row in source_events] == list(range(len(source_events)))



def test_range_warmup_rejection_reconciles_full_manifest_and_journal_v2(monkeypatch):
    from research.sde_replay_gate_manifests_v1 import RANGE_V2_GATE_MANIFEST, gate_manifest_digest
    from research.sde_replay_gate_reconciler_v1 import CONTRACT_ID, reconcile_source_events
    from sde_replay_journal_v2_test_support import validate_reconciled_gate_rows_with_journal_v2

    _, events = _cooldown_fixture(
        monkeypatch, candidate_indices=[], split_end_index=225, trace_enabled=True,
    )
    warmup = next(
        event for event in events
        if event.get("reason_code") == "INSUFFICIENT_CAUSAL_WARMUP"
        and event.get("source_events")
    )
    source_events = warmup["source_events"]
    assert source_events[0]["event_type"] == "PREDICATE_EVALUATED"
    assert source_events[0]["check_id"] == "CAUSAL_MULTITIMEFRAME_WARMUP"
    assert source_events[0]["result"] == "FAIL"
    assert source_events[0]["source_function"] == "build_blackbox_range_v2_adapter"
    assert sum(row["event_type"] == "APPLICABILITY_DECIDED" for row in source_events) == (
        len(RANGE_V2_GATE_MANIFEST["entries"]) - 1
    )

    envelope = {
        "reconciliation_contract": CONTRACT_ID,
        "adapter_id": RANGE_V2_GATE_MANIFEST["adapter_id"],
        "adapter_version": RANGE_V2_GATE_MANIFEST["adapter_version"],
        "manifest_version": RANGE_V2_GATE_MANIFEST["manifest_version"],
        "manifest_sha256": gate_manifest_digest(RANGE_V2_GATE_MANIFEST),
        "occurrence_key": warmup["candidate_occurrence_key"],
        "decision_candle_id": warmup["decision_candle_id"],
        "evaluation_ordinal": warmup["evaluation_ordinal"],
        "source_event_time_s": source_events[0]["source_event_time_s"],
    }
    reconciled = reconcile_source_events(
        source_events, manifest=RANGE_V2_GATE_MANIFEST, envelope=envelope,
    )
    assert reconciled["valid"] is True
    rows = {row["check_id"]: row for row in reconciled["journal_gate_rows"]}
    assert len(rows) == len(RANGE_V2_GATE_MANIFEST["entries"])
    assert rows["CAUSAL_MULTITIMEFRAME_WARMUP"]["status"] == "FAIL"
    assert all(
        row["status"] == "NOT_APPLICABLE"
        for check_id, row in rows.items()
        if check_id != "CAUSAL_MULTITIMEFRAME_WARMUP"
    )
    journal = validate_reconciled_gate_rows_with_journal_v2(
        warmup, RANGE_V2_GATE_MANIFEST, reconciled["journal_gate_rows"],
        source_events, run_id="range-cooldown-trace",
    )
    assert journal["valid"] is True
    assert journal["scope"] == "STRUCTURAL_JOURNAL_V2_ONLY"
