from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import forward.strategy_family_paper_lane_v1 as lane
import forward.range_family_shadow_gates_v1 as range_gates
from forward.indicator_strategy_family_v1 import IndicatorCandidate
from forward.range_research_observer_v1 import build_range_observation_id


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _rows(tf):
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}[tf]
    return [{
        "open_time": 1_700_000_000 + i * seconds,
        "close_time": 1_700_000_000 + (i + 1) * seconds,
        "open": "100", "high": "102", "low": "98", "close": "101",
        "volume": "10", "quote_volume": "1000", "closed": True,
    } for i in range(220)]


def _inputs():
    return {
        "source": lane.SOURCE,
        "symbol": lane.SYMBOL,
        "timeframes": {tf: _rows(tf) for tf in lane.TIMEFRAMES},
    }


def _trend_candidate():
    return IndicatorCandidate(
        "indicator_strategy", "indicator-v1", "trend_confirmation", "SHORT",
        "BEARISH", 1_700_000_000, 10.0, 30.0,
        ("HTF_ALIGNMENT", "EMA_STACK"), {"adx_14": 25.0},
    )


def _range_observation():
    close_time = _inputs()["timeframes"]["15m"][-1]["close_time"]
    observed_at = datetime.fromtimestamp(close_time, timezone.utc).isoformat()
    hashes = {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64}
    return {
        "schema": "hes_range_research_observation_v1",
        "observer_status": "VERIFIED",
        "observation_id": build_range_observation_id(
            policy_version="2.0.0-research",
            observed_at=observed_at,
            input_window_sha256=hashes,
        ),
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_id": "HES_RANGE_BOUNDARY_SWEEP_RECLAIM_V2",
        "policy_version": "2.0.0-research",
        "source": lane.SOURCE,
        "symbol": lane.SYMBOL,
        "timeframe": "15m",
        "observed_at": observed_at,
        "input_window_sha256": hashes,
        "input_window_candles": {"15m": 240, "1h": 240, "4h": 240},
        "state": "RESEARCH_CANDIDATE",
        "direction": "LONG",
        "reason_codes": ["PERSISTENT_TWO_SIDED_RANGE", "BOUNDARY_SWEEP_AND_RECLAIM"],
        "feature_snapshot": {
            "range_width_atr": 6.0, "range_persistence": 0.9,
            "choppiness_14": 62.0, "efficiency_ratio_20": 0.12,
            "adx_14_15m": 18.0, "adx_14_1h": 20.0, "adx_14_4h": 21.0,
            "ema50_slope_atr_1h": 0.2, "ema50_slope_atr_4h": 0.2,
            "lower_boundary_touches": 3, "upper_boundary_touches": 3,
            "range_lower": 95.0, "range_upper": 110.0, "atr_14": 2.0,
            "signal_open": 96.0, "signal_high": 97.0, "signal_low": 93.0,
            "signal_close": 96.5, "rsi_14": 40.0, "rsi_14_previous": 44.0,
            "mfi_14": 45.0, "mfi_14_previous": 42.0,
        },
        "cost_model_verified": False,
        "research_only": True,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _patch_trend_lane(monkeypatch):
    monkeypatch.setattr(
        lane, "build_snapshot",
        lambda *a, **k: SimpleNamespace(regime=SimpleNamespace(label="BEARISH")),
    )
    monkeypatch.setattr(lane, "evaluate_indicator_family", lambda *a, **k: [_trend_candidate()])
    monkeypatch.setattr(lane, "geometry", lambda *a, **k: {
        "entry": 100.0, "stop_loss": 110.0, "take_profit": 70.0, "rr": 3.0,
    })
    check = SimpleNamespace(
        name="structural_event_present", state="PASS", evidence_ref="event:bearish",
    )
    confirmation = SimpleNamespace(
        state="CONFIRMED_SHORT", passed_count=3, required_count=3,
        reason_codes=("ALL_REQUIRED_CONFIRMATIONS_PASSED",), checks=(check,),
    )
    monkeypatch.setattr(
        lane, "evaluate_confirmation_evidence",
        lambda **kwargs: {"confirmation": confirmation},
    )


def test_mother_keeps_range_and_trend_isolated_under_simultaneous_news_and_risk_vetoes(monkeypatch):
    _patch_trend_lane(monkeypatch)
    range_risk_inputs = []
    trend_risk_inputs = []

    def reject_range_risk(**kwargs):
        range_risk_inputs.append(kwargs["confirmation"].state)
        return {"risk": SimpleNamespace(
            state="RISK_REJECTED",
            reason_codes=("CONFIRMATION_NOT_VALID",),
            checks=(),
        )}

    def reject_trend_risk(**kwargs):
        trend_risk_inputs.append(kwargs["confirmation"].state)
        return {
            "risk": SimpleNamespace(
                state="RISK_REJECTED",
                reason_codes=("CONFIRMATION_NOT_VALID",),
                checks=(),
            ),
            "sizing": None,
            "risk_context_ok": True,
            "geometry_ok": True,
            "rr_ok": True,
            "config": {},
        }

    monkeypatch.setattr(range_gates, "evaluate_risk_evidence", reject_range_risk)
    monkeypatch.setattr(lane, "evaluate_risk_evidence", reject_trend_risk)

    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=NOW,
        precision_entry_1m={"status": "READY"},
        news_context={
            "status": "READY",
            "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
        },
        range_research_observation=_range_observation(),
    )

    range_result = result["research_families"]["range_mean_reversion"]
    trend_result = result["selected_candidate"]

    assert range_result["status"] == "RESEARCH_CANDIDATE_OBSERVED"
    assert range_result["candidate_generation_authorized"] is False
    assert range_result["shadow_gates"]["confirmation"]["state"] == "UNCONFIRMED"
    assert range_result["shadow_gates"]["risk"]["state"] == "RISK_REJECTED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in range_result["shadow_gates"]["reason_codes"]

    assert result["candidate_count"] == 1
    assert trend_result["parent_family_id"] == "trend_breakout"
    assert result["status"] == "BLOCKED_NEWS_VETO"
    assert trend_result["confirmation"]["state"] == "UNCONFIRMED"
    assert trend_result["risk"]["state"] == "RISK_REJECTED"

    assert range_risk_inputs == ["UNCONFIRMED"]
    assert trend_risk_inputs == ["UNCONFIRMED"]
    assert all(item["parent_family_id"] != "range_mean_reversion" for item in result["candidates"])
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
    assert range_result["shadow_gates"]["execution_enabled"] is False
    assert range_result["shadow_gates"]["orders_placed"] is False


def test_range_research_candidate_cannot_replace_or_suppress_trend_candidate_without_news_veto(monkeypatch):
    _patch_trend_lane(monkeypatch)
    monkeypatch.setattr(range_gates, "evaluate_risk_evidence", lambda **kwargs: {
        "risk": SimpleNamespace(
            state="RISK_REJECTED",
            reason_codes=("RISK_REWARD_BELOW_MINIMUM_3R",),
            checks=(),
        )
    })
    monkeypatch.setattr(lane, "evaluate_risk_evidence", lambda **kwargs: {
        "risk": SimpleNamespace(
            state="RISK_APPROVED",
            reason_codes=("ALL_RISK_GATES_PASSED",),
            checks=(),
        ),
        "sizing": SimpleNamespace(approved=True, quantity=1.0, notional=100.0, risk_budget=0.5),
        "risk_context_ok": True,
        "geometry_ok": True,
        "rr_ok": True,
        "config": {},
    })

    result = lane.evaluate_strategy_family_paper_lane(
        data=_inputs(),
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=NOW,
        precision_entry_1m={"status": "READY"},
        news_context={"status": "READY", "veto_flags": []},
        range_research_observation=_range_observation(),
    )

    range_result = result["research_families"]["range_mean_reversion"]
    assert range_result["shadow_gates"]["risk"]["state"] == "RISK_REJECTED"
    assert "RISK_REWARD_BELOW_MINIMUM_3R" in range_result["shadow_gates"]["reason_codes"]
    assert result["candidate_count"] == 1
    assert result["selected_candidate"]["parent_family_id"] == "trend_breakout"
    assert result["status"] == "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
    assert result["selected_candidate"]["execution_enabled"] is False
    assert result["selected_candidate"]["orders_placed"] is False
