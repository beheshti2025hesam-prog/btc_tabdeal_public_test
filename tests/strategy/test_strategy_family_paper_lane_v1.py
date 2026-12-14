from datetime import datetime, timezone
from dataclasses import replace
from types import SimpleNamespace

import pytest

import forward.strategy_family_paper_lane_v1 as lane
from forward.range_research_observer_v1 import build_range_observation_id
from forward.indicator_strategy_family_v1 import IndicatorCandidate
from forward.market_structure_regime_policy_v2 import (
    VERSION as STRUCTURE_POLICY_VERSION,
    assess_structure_regime_v2,
)


def _rows(tf):
    return [{
        "open_time": 1_700_000_000 + i * {"15m": 900, "1h": 3600, "4h": 14400}[tf],
        "close_time": 1_700_000_000 + (i + 1) * {"15m": 900, "1h": 3600, "4h": 14400}[tf],
        "open": "100", "high": "102", "low": "98", "close": "101",
        "volume": "10", "quote_volume": "1000", "closed": True,
    } for i in range(220)]


def _inputs():
    return {
        "source": lane.SOURCE, "symbol": lane.SYMBOL,
        "timeframes": {tf: _rows(tf) for tf in lane.TIMEFRAMES},
    }


def _candidate():
    return IndicatorCandidate(
        "indicator_strategy", "indicator-v1", "trend_confirmation", "SHORT",
        "BEARISH", 1_700_000_000, 10.0, 30.0,
        ("HTF_ALIGNMENT", "EMA_STACK"), {"adx_14": 25.0},
    )


def _patch_engines(monkeypatch, *, confirmation_state="CONFIRMED_SHORT", risk_state="RISK_APPROVED"):
    monkeypatch.setattr(lane, "build_snapshot", lambda *a, **k: SimpleNamespace(regime=SimpleNamespace(label="BEARISH")))
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [_candidate()])
    monkeypatch.setattr(lane, "geometry", lambda *a, **k: {
        "entry": 100.0, "stop_loss": 110.0, "take_profit": 70.0, "rr": 3.0,
    })
    check = SimpleNamespace(name="structural_event_present", state="PASS", evidence_ref="event:bearish")
    confirmation = SimpleNamespace(
        state=confirmation_state, passed_count=3, required_count=3,
        reason_codes=("ALL_REQUIRED_CONFIRMATIONS_PASSED",), checks=(check,),
    )
    captured = {}
    def fake_confirmation(**kwargs):
        captured["proposal"] = kwargs["proposal"]
        return {"confirmation": confirmation}
    monkeypatch.setattr(lane, "evaluate_confirmation_evidence", fake_confirmation)
    risk_check = SimpleNamespace(name="risk_reward_gate_passed", state="PASS", evidence_ref="risk:3R")
    risk = SimpleNamespace(state=risk_state, reason_codes=("ALL_RISK_GATES_PASSED",) if risk_state == "RISK_APPROVED" else ("CONFIRMATION_NOT_VALID",), checks=(risk_check,))
    sizing = SimpleNamespace(approved=True, quantity=1.0, notional=100.0, risk_budget=0.5)
    def fake_risk(**kwargs):
        effective = risk
        if kwargs["confirmation"].state not in ("CONFIRMED_LONG", "CONFIRMED_SHORT"):
            effective = SimpleNamespace(state="RISK_REJECTED", reason_codes=("CONFIRMATION_NOT_VALID",), checks=(risk_check,))
        return {"risk": effective, "sizing": sizing, "risk_context_ok": True,
                "geometry_ok": True, "rr_ok": True, "config": {}}
    monkeypatch.setattr(lane, "evaluate_risk_evidence", fake_risk)
    return captured


def test_family_paper_lane_generates_candidate_but_never_execution(monkeypatch):
    captured = _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    candidate = result["selected_candidate"]
    assert captured["proposal"].quality_score is None
    assert result["status"] == "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
    assert candidate["direction"] == "SHORT" and candidate["rr"] == 3.0
    assert candidate["parent_family_id"] == "trend_breakout"
    assert candidate["paper_lane_activation_state"] == "PAPER_SHADOW_ACTIVE"
    assert candidate["live_activation_state"] == "CANDIDATE_LOCKED_NOT_ACTIVE"
    assert result["paper_lane_activation_state"] == "PAPER_SHADOW_ACTIVE"
    assert candidate["entry_semantics"] == "CLOSED_15M_REFERENCE_NOT_EXECUTION_FILL"
    assert candidate["paper_candidate_generation_authorized"] is True
    assert candidate["decision_authority"] is False
    assert candidate["execution_enabled"] is False and candidate["orders_placed"] is False


def test_legacy_range_variant_never_enters_mother_candidate_lane(monkeypatch):
    _patch_engines(monkeypatch)
    trend = _candidate()
    legacy_range = replace(trend, variant_id="range_mean_reversion", direction="LONG", regime="RANGE")
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [trend, legacy_range])
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    assert result["candidate_count"] == 1
    assert result["selected_candidate"]["variant_id"] == "trend_confirmation"
    research = result["research_families"]["range_mean_reversion"]
    assert research["status"] == "OBSERVER_UNAVAILABLE"
    assert research["legacy_indicator_variant_observed"] is True
    assert research["candidate_generation_authorized"] is False
    assert research["decision_authority"] is False
    assert research["execution_enabled"] is False


def test_range_only_indicator_candidate_does_not_become_signal(monkeypatch):
    _patch_engines(monkeypatch)
    legacy_range = replace(_candidate(), variant_id="range_mean_reversion", direction="LONG", regime="RANGE")
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [legacy_range])
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "RANGE", "events": []},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert result["selected_candidate"] is None
    assert result["candidate_count"] == 0
    assert "STRUCTURE_INDICATOR_REGIME_DISAGREEMENT" in result["reason_codes"]
    assert result["research_families"]["range_mean_reversion"]["status"] == "OBSERVER_UNAVAILABLE"


def test_news_veto_overrides_confirmation_and_risk(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"]},
    )
    candidate = result["candidates"][0]
    assert result["selected_candidate"] is None
    assert result["selection_policy"] == "SINGLE_CANDIDATE_DIAGNOSTIC_ONLY"
    assert result["status"] == "BLOCKED_NEWS_VETO"
    assert candidate["confirmation"]["state"] == "UNCONFIRMED"
    assert candidate["risk"]["state"] == "RISK_REJECTED"
    assert candidate["execution_enabled"] is False


def test_missing_news_context_and_precision_remain_fail_closed(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "BLOCKED"},
        news_context=None,
    )
    assert result["status"] == "BLOCKED_NEWS_VETO"
    assert result["selected_candidate"] is None
    assert "NEWS_CONTEXT_NOT_READY" in result["candidates"][0]["news_veto_flags"]


def test_noncanonical_source_and_missing_history_block(monkeypatch):
    data = _inputs(); data["source"] = "other"
    result = lane.evaluate_strategy_family_paper_lane(
        data=data, structure={}, observed_at=datetime.now(timezone.utc),
        precision_entry_1m={}, news_context={"status": "READY", "veto_flags": []},
    )
    assert result["status"] == "BLOCKED"
    assert result["reason_codes"] == ["NON_CANONICAL_MARKET_IDENTITY"]
    data = _inputs(); data["timeframes"]["15m"] = data["timeframes"]["15m"][:219]
    result = lane.evaluate_strategy_family_paper_lane(
        data=data, structure={}, observed_at=datetime.now(timezone.utc),
        precision_entry_1m={}, news_context={"status": "READY", "veto_flags": []},
    )
    assert result["status"] == "BLOCKED"
    assert "INSUFFICIENT_CLOSED_CANDLES" in result["reason_codes"][0]

def test_family_paper_lane_requires_structure_regime_consensus(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "UPTREND", "events": ["BOS_BULLISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert result["candidate_count"] == 0
    assert "STRUCTURE_INDICATOR_REGIME_DISAGREEMENT" in result["reason_codes"]


def test_family_paper_lane_router_grants_only_paper_shadow_authority(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    route = result["selected_candidate"]["strategy_family_route"]
    assert route["family_id"] == "trend_breakout"
    assert route["paper_candidate_generation_authorized"] is True
    assert route["candidate_generation_authorized"] is False
    assert route["execution_enabled"] is False and route["orders_placed"] is False
    assert result["regime_consensus"]["status"] == "ALIGNED"


def test_verified_range_observation_is_exposed_only_as_research_not_candidate(monkeypatch):
    _patch_engines(monkeypatch)
    close_time = _inputs()["timeframes"]["15m"][-1]["close_time"]
    observed_at = datetime.fromtimestamp(close_time, timezone.utc).isoformat()
    input_hashes = {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64}
    observation = {
        "schema": "hes_range_research_observation_v1",
        "observer_status": "VERIFIED",
        "observation_id": build_range_observation_id(
            policy_version="2.0.0-research",
            observed_at=observed_at,
            input_window_sha256=input_hashes,
        ),
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_id": "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        "policy_version": "2.0.0-research",
        "source": lane.SOURCE,
        "symbol": lane.SYMBOL,
        "timeframe": "15m",
        "observed_at": observed_at,
        "input_window_sha256": input_hashes,
        "input_window_candles": {"15m": 240, "1h": 240, "4h": 240},
        "state": "RESEARCH_CANDIDATE",
        "direction": "LONG",
        "reason_codes": ["PERSISTENT_TWO_SIDED_RANGE", "BOUNDARY_SWEEP_AND_RECLAIM"],
        "feature_snapshot": {"adx_14_15m": 18.0},
        "cost_model_verified": False,
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    observed_at = datetime.now(timezone.utc)
    structure_labels = ["LH", "HL", "LH", "LL"]
    structure_events = ["BOS_BEARISH"]
    structure_evidence = assess_structure_regime_v2(structure_labels, structure_events)
    structure = {
        "observed_at": observed_at.isoformat(),
        "status": "OBSERVED",
        "regime": structure_evidence["regime"],
        "regime_policy_version": STRUCTURE_POLICY_VERSION,
        "regime_evidence": structure_evidence,
        "labels": structure_labels,
        "events": structure_events,
    }
    observation.update({
        "entry_reference": 96.5,
        "stop_loss": 92.7,
        "take_profit": 102.5,
        "net_rr_estimate": 1.45,
    })
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure=structure,
        observed_at=observed_at,
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
        range_research_observation=observation,
    )
    research = result["research_families"]["range_mean_reversion"]
    assert research["status"] == "RESEARCH_CANDIDATE_OBSERVED"
    assert research["observation"]["observation_id"] == observation["observation_id"]
    assert research["candidate_generation_authorized"] is False
    assert research["paper_candidate_generation_authorized"] is False
    assert research["confirmation_approved"] is False
    assert research["risk_approved"] is False
    assert research["execution_enabled"] is False
    assert research["orders_placed"] is False
    shadow = research["shadow_gates"]
    assert shadow["schema"] == "hes_range_family_shadow_gates_v2"
    assert shadow["mother_structure_alignment"]["state"] == "FAIL"
    assert shadow["confirmation"]["state"] == "UNCONFIRMED"
    assert shadow["paper_candidate_generation_authorized"] is False
    assert shadow["execution_enabled"] is False and shadow["orders_placed"] is False
    assert result["candidate_count"] == 1
    assert result["selected_candidate"]["parent_family_id"] == "trend_breakout"
    assert all(item["parent_family_id"] != "range_mean_reversion" for item in result["candidates"])


def test_unverified_range_observation_fails_closed_and_never_changes_candidates(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
        range_research_observation={
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "source": lane.SOURCE,
            "symbol": lane.SYMBOL,
            "timeframe": "15m",
            "state": "RESEARCH_CANDIDATE",
            "candidate_generation_authorized": True,
        },
    )
    research = result["research_families"]["range_mean_reversion"]
    assert research["status"] == "OBSERVER_UNAVAILABLE"
    assert research["candidate_generation_authorized"] is False
    assert research["observation"]["observer_status"] == "BLOCKED"
    assert result["candidate_count"] == 1
    assert result["selected_candidate"]["parent_family_id"] == "trend_breakout"


def test_range_observation_wrong_identity_or_candle_close_is_not_trusted(monkeypatch):
    _patch_engines(monkeypatch)
    observation = {
        "schema": "hes_range_research_observation_v1",
        "observer_status": "VERIFIED",
        "observation_id": "hes-range-observation-" + "a" * 64,
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_id": "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        "policy_version": "2.0.0-research",
        "source": lane.SOURCE,
        "symbol": lane.SYMBOL,
        "timeframe": "15m",
        "observed_at": datetime.fromtimestamp(1_700_000_000, timezone.utc).isoformat(),
        "input_window_sha256": {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64},
        "input_window_candles": {"15m": 240, "1h": 240, "4h": 240},
        "state": "NO_CANDIDATE",
        "direction": "NONE",
        "reason_codes": ["TREND_STRENGTH_TOO_HIGH"],
        "feature_snapshot": {},
        "cost_model_verified": False,
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
        range_research_observation=observation,
    )
    assert result["research_families"]["range_mean_reversion"]["status"] == "OBSERVER_UNAVAILABLE"
    assert result["candidate_count"] == 1



def _multi_candidate_lane(monkeypatch, *, rr_values):
    _patch_engines(monkeypatch)
    trend = _candidate()
    momentum = replace(trend, variant_id="momentum_breakout")
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [trend, momentum])
    def fake_geometry(candidate, _close):
        rr = rr_values[candidate.variant_id]
        return {
            "entry": 100.0, "stop_loss": 110.0, "take_profit": 70.0,
            "rr": rr,
        }
    monkeypatch.setattr(lane, "geometry", fake_geometry)
    def fake_risk(**kwargs):
        approved = kwargs["proposal"].rr >= 3.0
        state = "RISK_APPROVED" if approved else "RISK_REJECTED"
        reasons = ("ALL_RISK_GATES_PASSED",) if approved else ("RISK_REWARD_BELOW_MINIMUM",)
        check = SimpleNamespace(
            name="risk_reward_gate_passed",
            state="PASS" if approved else "FAIL",
            evidence_ref="risk:rr",
        )
        sizing = SimpleNamespace(approved=approved, quantity=1.0, notional=100.0, risk_budget=0.5)
        return {
            "risk": SimpleNamespace(state=state, reason_codes=reasons, checks=(check,)),
            "sizing": sizing, "risk_context_ok": True, "geometry_ok": True,
            "rr_ok": approved, "config": {},
        }
    monkeypatch.setattr(lane, "evaluate_risk_evidence", fake_risk)
    return lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )


def test_mother_selects_unique_fully_gated_candidate_without_variant_priority(monkeypatch):
    result = _multi_candidate_lane(
        monkeypatch,
        rr_values={"trend_confirmation": 3.5, "momentum_breakout": 2.0},
    )
    assert result["candidate_count"] == 2
    assert result["eligible_candidate_count"] == 1
    assert result["selected_candidate"]["variant_id"] == "trend_confirmation"
    assert result["selection_policy"] == "UNIQUE_FULLY_GATED_CANDIDATE"
    assert result["selection_reason_codes"] == ["ONLY_ONE_CANDIDATE_PASSED_ALL_GATES"]


def test_mother_blocks_when_multiple_candidates_pass_every_gate(monkeypatch):
    result = _multi_candidate_lane(
        monkeypatch,
        rr_values={"trend_confirmation": 3.5, "momentum_breakout": 3.25},
    )
    assert result["candidate_count"] == 2
    assert result["eligible_candidate_count"] == 2
    assert result["selected_candidate"] is None
    assert result["selected_candidate_id"] is None
    assert result["selection_policy"] == "AMBIGUOUS_MULTIPLE_FULLY_GATED_CANDIDATES"
    assert result["status"] == "MULTIPLE_ELIGIBLE_CANDIDATES_REVIEW_REQUIRED"
    assert result["reason_codes"] == ["MULTIPLE_ELIGIBLE_CANDIDATES_REVIEW_REQUIRED"]


def test_single_candidate_waiting_for_precision_is_diagnostic_not_selected(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "BLOCKED"},
        news_context={"status": "READY", "veto_flags": []},
    )
    assert result["candidate_count"] == 1
    assert result["eligible_candidate_count"] == 0
    assert result["candidates"][0]["status"] == "WAITING_FOR_1M_PRECISION"
    assert result["selected_candidate"] is None
    assert result["selected_candidate_id"] is None
    assert result["selection_policy"] == "SINGLE_CANDIDATE_DIAGNOSTIC_ONLY"

def _evaluate_empty_trend_lane(monkeypatch, regimes, structure):
    monkeypatch.setattr(
        lane, "build_snapshot",
        lambda *a, **k: SimpleNamespace(regime=SimpleNamespace(label=regimes[k["timeframe"]])),
    )
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [])
    return lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure=structure, observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )


def test_no_candidate_reports_transition_and_timeframe_disagreement(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "TRANSITION", "1h": "BEARISH", "4h": "BEARISH"},
        {"status": "OBSERVED", "regime": "DOWNTREND", "events": []},
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert result["candidate_count"] == 0
    assert result["selected_candidate"] is None
    assert "15M_REGIME_NOT_DIRECTIONAL" in result["reason_codes"]
    assert "MULTI_TIMEFRAME_REGIME_DISAGREEMENT" in result["reason_codes"]
    assert result["regime_consensus"]["status"] == "CONFLICT"
    assert result["execution_enabled"] is False and result["orders_placed"] is False


def test_aligned_directional_regime_without_setup_is_diagnostic_not_blocked(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "BEARISH", "1h": "BEARISH", "4h": "BEARISH"},
        {"status": "OBSERVED", "regime": "DOWNTREND", "events": []},
    )
    assert result["status"] == "NO_CANDIDATE"
    assert "NO_TREND_FAMILY_SETUP" in result["reason_codes"]
    assert "NO_TREND_FAMILY_CANDIDATE" in result["reason_codes"]
    assert result["regime_consensus"]["status"] == "ALIGNED"
    assert result["selected_candidate"] is None


def test_no_candidate_reports_structure_regime_conflict(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "BULLISH", "1h": "BULLISH", "4h": "BULLISH"},
        {"status": "OBSERVED", "regime": "DOWNTREND", "events": []},
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert "STRUCTURE_INDICATOR_REGIME_DISAGREEMENT" in result["reason_codes"]
    assert result["regime_consensus"]["status"] == "CONFLICT"


def test_aligned_range_remains_research_only_and_not_a_trend_blocker(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "RANGE", "1h": "RANGE", "4h": "RANGE"},
        {"status": "OBSERVED", "regime": "RANGE", "events": []},
    )
    assert result["status"] == "NO_CANDIDATE"
    assert "RANGE_FAMILY_RESEARCH_ONLY_NOT_PROMOTED" in result["reason_codes"]
    assert result["research_families"]["range_mean_reversion"]["status"] == "OBSERVER_UNAVAILABLE"
    assert result["execution_enabled"] is False and result["orders_placed"] is False


def test_no_candidate_reports_unavailable_market_structure(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "BULLISH", "1h": "BULLISH", "4h": "BULLISH"},
        {"status": "UNAVAILABLE", "regime": "UNKNOWN", "events": []},
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert "MARKET_STRUCTURE_REGIME_UNAVAILABLE" in result["reason_codes"]
    assert result["regime_consensus"]["status"] == "CONFLICT"
    assert result["selected_candidate"] is None
    assert result["execution_enabled"] is False and result["orders_placed"] is False


def test_candidate_without_valid_geometry_reports_geometry_blocker(monkeypatch):
    _patch_engines(monkeypatch)
    monkeypatch.setattr(lane, "geometry", lambda *a, **k: None)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": []},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    assert result["status"] == "NO_CANDIDATE"
    assert result["candidate_count"] == 0
    assert "NO_VALID_TREND_FAMILY_GEOMETRY" in result["reason_codes"]
    assert result["selected_candidate"] is None
    assert result["execution_enabled"] is False and result["orders_placed"] is False



def test_observed_unknown_structure_reports_policy_ambiguity_not_unavailable(monkeypatch):
    result = _evaluate_empty_trend_lane(
        monkeypatch,
        {"15m": "BEARISH", "1h": "BEARISH", "4h": "BEARISH"},
        {
            "status": "OBSERVED",
            "regime": "UNKNOWN",
            "regime_evidence": {
                "policy_version": "hes-market-structure-regime-policy-v2.0.0",
                "reason_codes": ["MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE"],
            },
            "events": [],
        },
    )
    assert result["status"] == "BLOCKED_REGIME_CONSENSUS"
    assert "MARKET_STRUCTURE_REGIME_UNCLASSIFIED" in result["reason_codes"]
    assert "MIXED_OR_EXPANDING_STRUCTURE_NOT_CLASSIFIED_AS_RANGE" in result["reason_codes"]
    assert "MARKET_STRUCTURE_REGIME_UNAVAILABLE" not in result["reason_codes"]
    assert result["selected_candidate"] is None
    assert result["execution_enabled"] is False and result["orders_placed"] is False



@pytest.mark.parametrize(
    "veto_flags",
    [["UNRECOGNIZED_VETO"], "not-a-list", [None]],
)
def test_malformed_or_unknown_news_veto_evidence_fails_closed(monkeypatch, veto_flags):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc),
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": veto_flags},
    )
    assert result["status"] == "BLOCKED_NEWS_VETO"
    assert result["selected_candidate"] is None
    assert "NEWS_VETO_EVIDENCE_INVALID" in result["candidates"][0]["news_veto_flags"]
    assert result["candidates"][0]["confirmation"]["state"] == "UNCONFIRMED"
    assert result["candidates"][0]["risk"]["state"] == "RISK_REJECTED"
    assert result["execution_enabled"] is False and result["orders_placed"] is False
