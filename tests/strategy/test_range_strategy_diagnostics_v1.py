from __future__ import annotations

import pytest
from datetime import datetime, timezone
from math import sin

from forward.range_strategy_diagnostics_v1 import diagnose_range_candidate
from research.sde_source_event_order_v1 import SourceEventOrder, SourceEventOrderList, normalize_source_trace_events
from forward.range_strategy_engine_v2 import (
    BOUNDARY_HIGH_QUANTILE,
    BOUNDARY_LOW_QUANTILE,
    BOUNDARY_TOUCH_ATR,
    RangeCandidate,
    _percentile,
)
from forward.universal_indicator_engine_v1 import OHLCVBar


def _fixture():
    bars = []
    for index in range(239):
        center = 100.0 + 4.0 * sin(index * 0.35)
        close = center + 0.1
        bars.append(
            OHLCVBar(
                1_900_000_000 + index * 900,
                center,
                max(center, close) + 0.6,
                min(center, close) - 0.6,
                close,
                10.0,
                close * 10.0,
                True,
            )
        )

    prior = bars[-64:]
    lower = _percentile([bar.low for bar in prior], BOUNDARY_LOW_QUANTILE)
    upper = _percentile([bar.high for bar in prior], BOUNDARY_HIGH_QUANTILE)
    atr = 2.0
    current = OHLCVBar(
        1_900_000_000 + 239 * 900,
        lower + 0.3,
        lower + 0.7,
        lower - 0.6,
        lower + 0.5,
        10.0,
        (lower + 0.5) * 10.0,
        True,
    )
    bars.append(current)

    lower_positions = [
        index for index, bar in enumerate(prior)
        if bar.low <= lower + BOUNDARY_TOUCH_ATR * atr
    ]
    upper_positions = [
        index for index, bar in enumerate(prior)
        if bar.high >= upper - BOUNDARY_TOUCH_ATR * atr
    ]
    persistence = sum(
        lower - 0.25 * atr <= bar.close <= upper + 0.25 * atr
        for bar in prior
    ) / len(prior)
    width = upper - lower
    entry = current.close
    stop = current.low - 0.15 * atr
    target = (lower + upper) / 2.0
    cost = entry * 0.0015
    net_rr = (target - entry - cost) / (entry - stop + cost)

    features = {
        "range_lower": lower,
        "range_upper": upper,
        "range_midpoint": target,
        "range_width": width,
        "range_width_atr": width / atr,
        "lower_boundary_touches": len(lower_positions),
        "upper_boundary_touches": len(upper_positions),
        "range_persistence": persistence,
        "atr_14": atr,
        "adx_14_15m": 15.0,
        "adx_14_1h": 15.0,
        "adx_14_4h": 15.0,
        "choppiness_14": 65.0,
        "efficiency_ratio_20": 0.10,
        "ema50_slope_atr_1h": 0.20,
        "ema50_slope_atr_4h": 0.20,
        "rsi_14": 40.0,
        "rsi_14_previous": 35.0,
        "mfi_14": 48.0,
        "mfi_14_previous": 43.0,
        "net_rr_estimate": net_rr,
    }
    candidate = RangeCandidate(
        family_id="range_mean_reversion",
        family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_id="HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        policy_version="2.0.0-research",
        state="RESEARCH_CANDIDATE",
        direction="LONG",
        observed_at=datetime.fromtimestamp(
            current.timestamp + 900, tz=timezone.utc
        ).isoformat(),
        entry_reference=entry,
        stop_loss=stop,
        take_profit=target,
        gross_rr=(target - entry) / (entry - stop),
        net_rr_estimate=net_rr,
        cost_model_id="TEST",
        cost_model_verified=False,
        feature_snapshot=features,
        reason_codes=("RESEARCH_CANDIDATE",),
    )
    return bars, candidate, features


def test_diagnostics_accept_a_consistent_research_candidate_without_authority():
    bars, candidate, _ = _fixture()
    result = diagnose_range_candidate(candidate, bars)

    assert result["status"] == "COMPLETE"
    assert result["engine_first_failure_matches"] is True
    assert result["failed_reason_codes"] == []
    assert result["authority"] == {
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def test_diagnostics_reports_overlapping_failures_not_only_first_failure():
    bars, candidate, features = _fixture()
    features = dict(features)
    features["choppiness_14"] = 40.0
    features["adx_14_4h"] = 35.0
    features["ema50_slope_atr_4h"] = 0.80

    current = bars[-1]
    lower = features["range_lower"]
    bars[-1] = OHLCVBar(
        current.timestamp,
        lower + 0.4,
        lower + 1.0,
        lower + 0.2,
        lower + 0.7,
        current.volume,
        current.quote_volume,
        True,
    )
    failed = RangeCandidate(
        **{
            **candidate.__dict__,
            "state": "NO_CANDIDATE",
            "reason_codes": ("RANGE_CLASSIFIER_NOT_CONFIRMED",),
            "feature_snapshot": features,
        }
    )

    result = diagnose_range_candidate(failed, bars)

    assert result["status"] == "COMPLETE"
    assert result["engine_first_failure"] == "RANGE_CLASSIFIER_NOT_CONFIRMED"
    assert result["engine_first_failure_matches"] is True
    assert "RANGE_CLASSIFIER_NOT_CONFIRMED" in result["failed_reason_codes"]
    assert "TREND_STRENGTH_TOO_HIGH" in result["failed_reason_codes"]
    assert "HTF_DIRECTIONAL_PRESSURE" in result["failed_reason_codes"]
    assert "NO_UNAMBIGUOUS_SWEEP_RECLAIM_REVERSAL" in result["failed_reason_codes"]


def test_diagnostics_fails_closed_when_feature_snapshot_is_incomplete():
    bars, candidate, _ = _fixture()
    incomplete = RangeCandidate(
        **{**candidate.__dict__, "feature_snapshot": {}}
    )

    result = diagnose_range_candidate(incomplete, bars)

    assert result["status"] == "INCOMPLETE"
    assert result["reason_codes"] == ["RANGE_FEATURE_SNAPSHOT_OR_WINDOW_INCOMPLETE"]
    assert result["failed_reason_codes"] == []


def test_diagnostics_detects_feature_snapshot_input_window_mismatch():
    bars, candidate, features = _fixture()
    mismatched = dict(features)
    mismatched["range_lower"] += 0.25
    invalid = RangeCandidate(
        **{**candidate.__dict__, "feature_snapshot": mismatched}
    )

    result = diagnose_range_candidate(invalid, bars)

    assert result["status"] == "INCONSISTENT"
    assert result["reason_codes"] == [
        "FEATURE_SNAPSHOT_DOES_NOT_MATCH_CLOSED_15M_WINDOW"
    ]


def test_diagnostics_detects_first_failure_parity_drift():
    bars, candidate, _ = _fixture()
    invalid = RangeCandidate(
        **{
            **candidate.__dict__,
            "state": "NO_CANDIDATE",
            "reason_codes": ("RANGE_CLASSIFIER_NOT_CONFIRMED",),
        }
    )

    result = diagnose_range_candidate(invalid, bars)

    assert result["status"] == "INCONSISTENT"
    assert result["reason_codes"] == ["ENGINE_DIAGNOSTIC_PARITY_MISMATCH"]


def test_diagnostic_predicate_trace_is_observational_and_manifest_bound():
    from research.sde_replay_gate_manifests_v1 import (
        RANGE_V2_GATE_MANIFEST, validate_predicate_trace,
    )

    bars, candidate, _ = _fixture()
    plain = diagnose_range_candidate(candidate, bars)
    trace = []
    traced = diagnose_range_candidate(candidate, bars, trace_out=trace)
    assert traced == plain
    assert trace
    assert [row["evaluation_order"] for row in trace] == list(range(len(trace)))
    assert all(row["schema"] == "hes_range_diagnostic_predicate_trace_v1" for row in trace)
    assert all(row["provenance"] == "ADAPTER_EXECUTION_CHECK" for row in trace)
    assert all(row["source_function"] == "diagnose_range_candidate" for row in trace)
    assert trace[-1]["check_id"] == "DIAG_ENGINE_FIRST_FAILURE_PARITY"
    assert validate_predicate_trace(trace, manifest=RANGE_V2_GATE_MANIFEST)["valid"] is True



def test_diagnostics_emit_applicability_witness_for_unavailable_net_rr():
    bars, candidate, features = _fixture()
    features = dict(features)
    features["net_rr_estimate"] = None
    unavailable = RangeCandidate(**{
        **candidate.__dict__, "feature_snapshot": features, "net_rr_estimate": None
    })
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)
    plain = diagnose_range_candidate(unavailable, bars)
    traced = diagnose_range_candidate(
        unavailable, bars, trace_out=predicates, control_trace_out=controls
    )
    assert traced == plain
    normalized = normalize_source_trace_events(
        predicates, controls, occurrence_key="range-occurrence",
        decision_candle_id="range-candle", evaluation_ordinal=0,
    )
    applicability = [row for row in normalized if row["event_type"] == "APPLICABILITY_DECIDED"]
    assert [row["check_id"] for row in applicability] == [
        "DIAG_COST_ADJUSTED_RESEARCH_GEOMETRY"
    ]
    assert applicability[0]["applicable"] is False
    assert applicability[0]["controller_result"] == "FAIL"
    assert any(row["event_type"] == "PREDICATE_EVALUATED"
               and row["check_id"] == "DIAG_NET_RR_AVAILABLE"
               and row["result"] == "FAIL" for row in normalized)
    assert [row["source_event_ordinal"] for row in normalized] == list(range(len(normalized)))
    assert plain["status"] == "COMPLETE"



def test_touch_separation_is_marked_not_applicable_below_source_threshold(monkeypatch):
    import forward.range_strategy_diagnostics_v1 as diagnostics

    bars, candidate, _ = _fixture()
    monkeypatch.setattr(diagnostics, "MIN_TOUCHES_PER_SIDE", 10_000)
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)
    result = diagnostics.diagnose_range_candidate(
        candidate, bars, trace_out=predicates, control_trace_out=controls
    )
    assert result["checks"]["lower_boundary_touch_separation"]["status"] == "NOT_EVALUATED"
    assert result["checks"]["upper_boundary_touch_separation"]["status"] == "NOT_EVALUATED"
    normalized = normalize_source_trace_events(
        predicates, controls, occurrence_key="range-touch-occurrence",
        decision_candle_id="range-touch-candle", evaluation_ordinal=0,
    )
    applicability = {
        row["check_id"]: row for row in normalized
        if row["event_type"] == "APPLICABILITY_DECIDED"
    }
    assert set(applicability) == {
        "DIAG_LOWER_BOUNDARY_TOUCH_SEPARATION",
        "DIAG_UPPER_BOUNDARY_TOUCH_SEPARATION",
    }
    assert all(row["applicable"] is False for row in applicability.values())
    assert all(row["controller_result"] == "FAIL" for row in applicability.values())


def test_directional_diagnostic_geometry_emits_source_branch_witnesses():
    bars, candidate, _ = _fixture()
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)
    plain = diagnose_range_candidate(candidate, bars)
    traced = diagnose_range_candidate(
        candidate, bars, trace_out=predicates, control_trace_out=controls
    )
    assert traced == plain
    normalized = normalize_source_trace_events(
        predicates, controls, occurrence_key="range-geometry-occurrence",
        decision_candle_id="range-geometry-candle", evaluation_ordinal=0,
    )
    branch_events = [row for row in normalized if row["event_type"] == "BRANCH_DECIDED"]
    by_branch = {row["branch_id"]: row for row in branch_events}
    assert by_branch["LONG_SETUP_SELECTED"]["selected"] is True
    assert by_branch["SHORT_SETUP_SELECTED"]["selected"] is False
    assert by_branch["LONG_SETUP_SELECTED"]["controller_identity"]["check_id"] == "DIAG_LONG_SETUP_SELECTED"
    assert by_branch["SHORT_SETUP_SELECTED"]["controller_identity"]["check_id"] == "DIAG_SHORT_SETUP_SELECTED"
    assert [row["source_event_ordinal"] for row in normalized] == list(range(len(normalized)))


@pytest.mark.parametrize(
    ("failure", "expected_reason", "expected_last_check"),
    [
        ("candidate_type", "RANGE_CANDIDATE_TYPE_INVALID", "DIAG_CANDIDATE_TYPE_VALID"),
        ("features", "RANGE_FEATURE_SNAPSHOT_OR_WINDOW_INCOMPLETE", "DIAG_FEATURES_AND_WINDOW_AVAILABLE"),
        ("closed_window", "RANGE_DIAGNOSTIC_CLOSED_CANDLES_REQUIRED", "DIAG_CLOSED_15M_WINDOW_VALID"),
        ("atr", "RANGE_DIAGNOSTIC_ATR_INVALID", "DIAG_ATR_VALID"),
        ("snapshot", "FEATURE_SNAPSHOT_DOES_NOT_MATCH_CLOSED_15M_WINDOW", "DIAG_FEATURE_SNAPSHOT_MATCHES_WINDOW"),
    ],
)
def test_diagnostic_early_errors_emit_only_source_observed_prefix(failure, expected_reason, expected_last_check):
    bars, candidate, features = _fixture()
    if failure == "candidate_type":
        candidate = object()
    elif failure == "features":
        candidate = RangeCandidate(**{**candidate.__dict__, "feature_snapshot": {}})
    elif failure == "closed_window":
        current = bars[-1]
        bars[-1] = OHLCVBar(
            current.timestamp, current.open, current.high, current.low, current.close,
            current.volume, current.quote_volume, False,
        )
    elif failure == "atr":
        invalid = dict(features)
        invalid["atr_14"] = 0.0
        candidate = RangeCandidate(**{**candidate.__dict__, "feature_snapshot": invalid})
    elif failure == "snapshot":
        invalid = dict(features)
        invalid["range_lower"] += 0.25
        candidate = RangeCandidate(**{**candidate.__dict__, "feature_snapshot": invalid})

    plain = diagnose_range_candidate(candidate, bars)
    order = SourceEventOrder()
    predicates = SourceEventOrderList(order=order)
    controls = SourceEventOrderList(order=order)
    traced = diagnose_range_candidate(
        candidate, bars, trace_out=predicates, control_trace_out=controls,
    )

    assert traced == plain
    assert traced["status"] in {"INCOMPLETE", "INCONSISTENT"}
    assert traced["reason_codes"] == [expected_reason]
    assert predicates
    assert predicates[-1]["check_id"] == expected_last_check
    assert [row["source_event_ordinal"] for row in predicates] == list(range(len(predicates)))
    from forward.range_strategy_diagnostics_v1 import _DIAGNOSTIC_CHECK_ORDER
    skipped_checks = list(_DIAGNOSTIC_CHECK_ORDER[
        _DIAGNOSTIC_CHECK_ORDER.index(expected_last_check) + 1:
    ])
    assert [row["check_id"] for row in controls] == skipped_checks
    assert all(row["controller_identity"]["check_id"] == expected_last_check
               and row["controller_result"] == "FAIL"
               and row["applicable"] is False for row in controls)
    normalized = normalize_source_trace_events(
        predicates, controls, occurrence_key=f"range-diagnostic-{failure}",
        decision_candle_id="range-diagnostic-error-candle", evaluation_ordinal=0,
    )
    assert [row["source_event_ordinal"] for row in normalized] == list(range(len(normalized)))
    assert normalized[-1]["check_id"] == skipped_checks[-1]
    assert [row["check_id"] for row in normalized
            if row["event_type"] == "APPLICABILITY_DECIDED"] == skipped_checks
    assert all(row["event_type"] == "PREDICATE_EVALUATED"
               for row in normalized[:len(predicates)])
