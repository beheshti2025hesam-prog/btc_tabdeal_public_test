from datetime import datetime, timezone
from types import SimpleNamespace

import forward.strategy_family_paper_lane_v1 as lane
import core.orchestration.mother_runtime_specialists_v1 as mother_runtime
from forward.indicator_strategy_family_v1 import IndicatorCandidate


BASE = (1_700_000_000 // 900) * 900


def _rows(tf, end_time):
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}[tf]
    last_close = (end_time // seconds) * seconds
    start = last_close - 220 * seconds
    return [{
        "open_time": start + i * seconds,
        "close_time": start + (i + 1) * seconds,
        "open": "100", "high": "102", "low": "98", "close": "101",
        "volume": "10", "quote_volume": "1000", "closed": True,
    } for i in range(220)]


def _inputs():
    observed_close = BASE + 220 * 900
    return {
        "source": lane.SOURCE,
        "symbol": lane.SYMBOL,
        "timeframes": {
            tf: _rows(tf, observed_close)
            for tf in lane.TIMEFRAMES
        },
    }


def _observed_at(data):
    close_time = data["timeframes"]["15m"][-1]["close_time"]
    return datetime.fromtimestamp(close_time, timezone.utc)


def _trend_candidate():
    return IndicatorCandidate(
        "indicator_strategy", "indicator-v1", "trend_confirmation", "SHORT",
        "BEARISH", BASE, 10.0, 30.0,
        ("HTF_ALIGNMENT", "EMA_STACK"), {"adx_14": 25.0},
    )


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


def _evaluate(monkeypatch, *, news, legacy_observer=None):
    _patch_trend_lane(monkeypatch)
    data = _inputs()
    result = lane.evaluate_strategy_family_paper_lane(
        data=data,
        structure={"status": "OBSERVED", "regime": "DOWNTREND", "events": ["BOS_BEARISH"]},
        observed_at=_observed_at(data),
        precision_entry_1m={"status": "READY"},
        news_context=news,
        range_research_observation=legacy_observer,
    )
    return result


def test_range_is_evaluated_from_shared_snapshot_and_news_veto_blocks_trend(monkeypatch):
    result = _evaluate(
        monkeypatch,
        news={
            "status": "READY",
            "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
        },
        legacy_observer={
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "state": "RESEARCH_CANDIDATE",
            "direction": "LONG",
            "reason_codes": ["STALE_PERSISTED_REPORT_MUST_BE_IGNORED"],
        },
    )

    range_result = result["research_families"]["range_mean_reversion"]
    trend_result = result["selected_candidate"]

    assert range_result["status"] == "NO_CANDIDATE_ON_SHARED_SNAPSHOT"
    assert range_result["candidate"]["state"] == "NO_CANDIDATE"
    assert range_result["observation"]["schema"] == "hes_range_direct_engine_evaluation_v1"
    assert range_result["observation"]["observer_status"] == "DIRECT_ENGINE"
    assert "STALE_PERSISTED_REPORT_MUST_BE_IGNORED" not in range_result["reason_codes"]
    assert range_result["snapshot_sha256"]
    assert set(range_result["input_window_sha256"]) == {"15m", "1h", "4h"}
    assert range_result["candidate_generation_authorized"] is False
    assert range_result["shadow_gates"]["execution_enabled"] is False
    assert range_result["shadow_gates"]["orders_placed"] is False

    assert result["candidate_count"] == 1
    assert trend_result["parent_family_id"] == "trend_breakout"
    assert result["status"] == "BLOCKED_NEWS_VETO"
    assert trend_result["confirmation"]["state"] == "UNCONFIRMED"
    assert trend_result["risk"]["state"] == "RISK_REJECTED"
    assert result["decision_authority"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False
    matrix = result["family_evaluation_matrix"]
    assert matrix["schema"] == "hes_family_evaluation_matrix_v1"
    assert matrix["shared_snapshot_sha256"] == range_result["snapshot_sha256"]
    assert matrix["families"]["trend_breakout"]["candidate_count"] == 1
    assert matrix["families"]["trend_breakout"]["candidates"][0]["confirmation"]["state"] == "UNCONFIRMED"
    assert matrix["families"]["trend_breakout"]["candidates"][0]["shared_snapshot_sha256"] == matrix["shared_snapshot_sha256"]
    assert matrix["families"]["range_mean_reversion"]["candidate_state"] == "NO_CANDIDATE"
    assert matrix["families"]["range_mean_reversion"]["candidate"]["state"] == "NO_CANDIDATE"
    assert matrix["families"]["range_mean_reversion"]["snapshot_sha256"] == matrix["shared_snapshot_sha256"]
    assert matrix["families"]["range_mean_reversion"]["confirmation"]["state"] == "NOT_APPLICABLE"
    assert matrix["families"]["range_mean_reversion"]["risk"]["state"] == "NOT_APPLICABLE"
    assert matrix["families"]["range_mean_reversion"]["mother_selection_eligible"] is False
    assert matrix["decision_authority"] is False


def test_range_direct_evaluation_does_not_replace_or_suppress_trend_candidate(monkeypatch):
    result = _evaluate(
        monkeypatch,
        news={"status": "READY", "veto_flags": []},
        legacy_observer={
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "state": "RESEARCH_CANDIDATE",
            "direction": "LONG",
            "reason_codes": ["STALE_REPORT"],
        },
    )

    range_result = result["research_families"]["range_mean_reversion"]
    assert range_result["candidate"]["state"] == "NO_CANDIDATE"
    assert range_result["observation"]["observer_status"] == "DIRECT_ENGINE"
    assert result["selected_candidate"]["risk"]["state"] == "RISK_APPROVED"
    assert all(check["state"] == "PASS" for check in result["selected_candidate"]["risk"]["checks"])
    assert result["candidate_count"] == 1
    assert result["selected_candidate"]["parent_family_id"] == "trend_breakout"
    assert result["status"] == "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
    assert result["selected_candidate"]["execution_enabled"] is False
    assert result["selected_candidate"]["orders_placed"] is False


def test_stored_observer_payload_cannot_change_range_result_or_snapshot_identity(monkeypatch):
    plain = _evaluate(
        monkeypatch,
        news={"status": "READY", "veto_flags": []},
        legacy_observer=None,
    )
    stale = _evaluate(
        monkeypatch,
        news={"status": "READY", "veto_flags": []},
        legacy_observer={
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "state": "RESEARCH_CANDIDATE",
            "direction": "SHORT",
            "reason_codes": ["INJECTED_STALE_OBSERVER_RESULT"],
            "entry_reference": 999999.0,
        },
    )

    a = plain["research_families"]["range_mean_reversion"]
    b = stale["research_families"]["range_mean_reversion"]
    assert a["snapshot_sha256"] == b["snapshot_sha256"]
    assert a["candidate"] == b["candidate"]
    assert a["reason_codes"] == b["reason_codes"]
    assert plain["selected_candidate"] == stale["selected_candidate"]



def test_live_mother_family_lane_never_reads_persisted_range_observer(monkeypatch):
    market = mother_runtime.LiveMarketContextV1.__new__(mother_runtime.LiveMarketContextV1)
    data = _inputs()
    market.snapshot_sha256 = "d" * 64
    market.observed_at = _observed_at(data)
    market.family_paper_lane = None
    market.family_paper_lane_news_hash = None
    market.precision_1m = {"status": "READY"}
    market.load = lambda: data
    market.ensure_structure = lambda: {"status": "OBSERVED", "regime": "RANGE"}
    market.ensure_range_research_observation = lambda: (_ for _ in ()).throw(
        AssertionError("persisted Observer must not be read by the family lane")
    )
    captured = {}

    def evaluate(**kwargs):
        captured.update(kwargs)
        return {"status": "NO_CANDIDATE", "candidate_count": 0}

    monkeypatch.setattr(mother_runtime, "evaluate_strategy_family_paper_lane", evaluate)
    result = market.ensure_family_paper_lane({"status": "READY", "veto_flags": []})

    assert result["status"] == "NO_CANDIDATE"
    assert captured["range_research_observation"] is None
    assert captured["data"] is data
    assert captured["observed_at"] == market.observed_at
