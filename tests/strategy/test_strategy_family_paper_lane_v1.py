from datetime import datetime, timezone
from dataclasses import replace
from types import SimpleNamespace

import pytest

import forward.strategy_family_paper_lane_v1 as lane
from forward.indicator_strategy_family_v1 import IndicatorCandidate


def _rows(tf):
    return [{
        "open_time": 1_700_000_000 + i * {"15m": 900, "1h": 3600, "4h": 14400}[tf],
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
    assert research["status"] == "NO_RESEARCH_SETUP"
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
    assert result["status"] == "NO_CANDIDATE"
    assert result["selected_candidate"] is None
    assert result["candidate_count"] == 0
    assert result["research_families"]["range_mean_reversion"]["status"] == "RESEARCH_ONLY_NOT_PROMOTED"


def test_news_veto_overrides_confirmation_and_risk(monkeypatch):
    _patch_engines(monkeypatch)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"]},
    )
    candidate = result["selected_candidate"]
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
    assert "NEWS_CONTEXT_NOT_READY" in result["selected_candidate"]["news_veto_flags"]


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


def _range_candidate(state="NO_CANDIDATE"):
    is_candidate = state == "RESEARCH_CANDIDATE"
    return SimpleNamespace(
        state=state,
        family_id="range_mean_reversion",
        family_version="hes-range-mean-reversion-v2.0.0-research",
        policy_id="HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        policy_version="2.0.0-research",
        direction="LONG" if is_candidate else "NONE",
        observed_at="2023-11-14T22:13:20+00:00",
        entry_reference=100.0 if is_candidate else None,
        stop_loss=95.0 if is_candidate else None,
        take_profit=105.0 if is_candidate else None,
        gross_rr=1.0 if is_candidate else None,
        net_rr_estimate=0.9 if is_candidate else None,
        cost_model_id="HES_PAPER_RISK_CONTEXT_V1:1.0.0:UNVERIFIED",
        cost_model_verified=False,
        feature_snapshot={"range_width_atr": 4.0, "choppiness_14": 60.0},
        reason_codes=("BOUNDARY_SWEEP_RECLAIM_NOT_CONFIRMED",) if is_candidate
                     else ("RANGE_CLASSIFIER_NOT_CONFIRMED",),
    )


def test_range_v2_research_diagnostic_uses_same_snapshot_and_never_authorizes(monkeypatch):
    _patch_engines(monkeypatch)
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [])
    captured = {}

    def fake_range_engine(**kwargs):
        captured.update(kwargs)
        return _range_candidate()

    monkeypatch.setattr(lane, "evaluate_range_strategy", fake_range_engine)
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "RANGE", "events": []},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    research = result["research_families"]["range_mean_reversion"]
    assert captured["source"] == "gateio_public_spot"
    assert captured["symbol"] == "BTC_USDT"
    assert captured["timeframe"] == "15m"
    assert captured["observed_at"].timestamp() == _rows("15m")[-1]["open_time"] + 900
    assert len(captured["bars_15m"]) == len(captured["bars_1h"]) == len(captured["bars_4h"]) == 220
    assert captured["cost_model"].verified is False
    assert captured["cost_model"].round_trip_cost_fraction == pytest.approx(0.003)
    assert result["candidate_count"] == 0
    assert result["selected_candidate"] is None
    assert research["status"] == "NO_RESEARCH_SETUP"
    assert research["engine_state"] == "NO_CANDIDATE"
    assert research["reason_codes"] == ["RANGE_CLASSIFIER_NOT_CONFIRMED"]
    assert research["research_only"] is True
    assert research["candidate_generation_authorized"] is False
    assert research["paper_candidate_generation_authorized"] is False
    assert research["decision_authority"] is False
    assert research["confirmation_approved"] is False
    assert research["risk_approved"] is False
    assert research["execution_enabled"] is False and research["orders_placed"] is False


def test_range_v2_research_setup_is_exposed_but_never_added_to_paper_candidates(monkeypatch):
    _patch_engines(monkeypatch)
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [])
    candidate = _range_candidate("RESEARCH_CANDIDATE")
    monkeypatch.setattr(lane, "evaluate_range_strategy", lambda **kwargs: candidate)
    monkeypatch.setattr(
        lane, "build_range_family_context",
        lambda value: {
            "family_id": value.family_id,
            "candidate_generation_authorized": False,
            "execution_enabled": False,
            "orders_placed": False,
        },
    )
    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(), structure={"status": "OBSERVED", "regime": "RANGE", "events": []},
        observed_at=datetime.now(timezone.utc), precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
    )
    research = result["research_families"]["range_mean_reversion"]
    assert research["status"] == "RESEARCH_SETUP_OBSERVED_NOT_AUTHORIZED"
    assert research["engine_state"] == "RESEARCH_CANDIDATE"
    assert research["setup_observation"]["direction"] == "LONG"
    assert research["strategy_family_context"]["candidate_generation_authorized"] is False
    assert research["gate_path_status"] == "NOT_EVALUATED_FAMILY_RESEARCH_ONLY"
    assert result["candidate_count"] == 0
    assert result["candidates"] == []
    assert result["selected_candidate"] is None
    assert research["candidate_generation_authorized"] is False
    assert research["paper_candidate_generation_authorized"] is False
    assert research["decision_authority"] is False
    assert research["confirmation_approved"] is False
    assert research["risk_approved"] is False
    assert research["execution_enabled"] is False and research["orders_placed"] is False
