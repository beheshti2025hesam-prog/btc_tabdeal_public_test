"""No-mock behavioral checks for the real Trend family path and central gates."""
from datetime import datetime, timezone
import math
from types import SimpleNamespace

from core.orchestration.mother_runtime_specialists_v1 import SignalSpecialistV1

from forward.strategy_gate_pipeline_v1 import (
    evaluate_confirmation_evidence,
    evaluate_risk_evidence,
    inspect_structure,
)
from forward.strategy_family_paper_lane_v1 import evaluate_strategy_family_paper_lane


SOURCE = "gateio_public_spot"
SYMBOL = "BTC_USDT"
BASE = 1_700_000_000


def _market():
    data = {"source": SOURCE, "symbol": SYMBOL, "timeframes": {}}
    for timeframe, seconds in (("15m", 900), ("1h", 3600), ("4h", 14400)):
        rows = []
        for index in range(240):
            # Deterministic accelerating bullish trend with pullbacks that keep
            # RSI inside the production Trend confirmation band.
            close = 100 + 0.04 * index + 0.00008 * index * index + 4 * math.sin(index * 0.22)
            open_ = close - 0.04
            rows.append({
                "open_time": BASE + index * seconds,
                "close_time": BASE + (index + 1) * seconds,
                "open": open_,
                "high": max(open_, close) + 0.35,
                "low": min(open_, close) - 0.35,
                "close": close,
                "volume": 10 + index % 5,
                "quote_volume": 1000,
                "closed": True,
            })
        data["timeframes"][timeframe] = rows
    observed_at = datetime.fromtimestamp(
        data["timeframes"]["15m"][-1]["close_time"], timezone.utc
    )
    return data, observed_at


def _evaluate(news):
    data, observed_at = _market()
    structure = inspect_structure(data["timeframes"]["15m"], observed_at)
    result = evaluate_strategy_family_paper_lane(
        data=data,
        structure=structure,
        observed_at=observed_at,
        precision_entry_1m={"status": "READY"},
        news_context=news,
        range_research_observation=None,
    )
    return result, structure, observed_at


def test_real_trend_candidate_confirmation_and_risk_use_closed_market_candles():
    result, structure, _ = _evaluate({"status": "READY", "veto_flags": []})

    assert structure["status"] == "OBSERVED"
    assert structure["regime"] == "UPTREND"
    assert result["candidate_count"] == 1
    candidate = result["selected_candidate"]
    assert candidate["parent_family_id"] == "trend_breakout"
    assert candidate["variant_id"] == "trend_confirmation"
    assert candidate["direction"] == "LONG"
    assert candidate["confirmation"]["state"] == "CONFIRMED_LONG"
    assert candidate["confirmation"]["passed_count"] == candidate["confirmation"]["required_count"]
    assert candidate["risk"]["state"] == "RISK_APPROVED"
    assert "quality_score" not in candidate
    assert candidate["decision_authority"] is False
    assert candidate["risk_gate_bypass"] is False
    assert candidate["execution_enabled"] is False
    assert candidate["orders_placed"] is False
    assert candidate["shared_snapshot_sha256"] == result["family_evaluation_matrix"]["shared_snapshot_sha256"]
    assert result["family_evaluation_matrix"]["families"]["trend_breakout"]["candidates"][0]["shared_snapshot_sha256"] == result["family_evaluation_matrix"]["shared_snapshot_sha256"]
    assert result["family_evaluation_matrix"]["families"]["range_mean_reversion"]["candidate"]["state"] == "NO_CANDIDATE"
    assert result["family_evaluation_matrix"]["families"]["range_mean_reversion"]["snapshot_sha256"] == result["family_evaluation_matrix"]["shared_snapshot_sha256"]
    assert all(item["parent_family_id"] != "range_mean_reversion" for item in result["candidates"])


def test_real_news_veto_blocks_confirmation_and_risk_without_mutating_trend_candidate():
    result, _, _ = _evaluate({
        "status": "READY",
        "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"],
    })

    assert result["candidate_count"] == 1
    candidate = result["selected_candidate"]
    assert candidate["parent_family_id"] == "trend_breakout"
    assert candidate["direction"] == "LONG"
    assert candidate["confirmation"]["state"] == "UNCONFIRMED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in candidate["confirmation"]["reason_codes"]
    assert candidate["risk"]["state"] == "RISK_REJECTED"
    assert candidate["execution_enabled"] is False
    assert candidate["orders_placed"] is False


def test_real_central_risk_gate_rejects_sub_three_r_even_with_confirmed_structure():
    data, observed_at = _market()
    structure = inspect_structure(data["timeframes"]["15m"], observed_at)
    proposal = SimpleNamespace(
        decision="LONG",
        direction="LONG",
        entry=100.0,
        stop_loss=99.0,
        take_profit=102.0,
        rr=2.0,
        reasons=("ADVERSARIAL_SUB_THREE_R_FIXTURE",),
        checks={},
        policy_version="test-real-risk-gate",
    )
    confirmation_bundle = evaluate_confirmation_evidence(
        proposal=proposal,
        structure=structure,
        source=SOURCE,
        symbol=SYMBOL,
        observed_at=observed_at,
    )
    assert confirmation_bundle["confirmation"].state == "CONFIRMED_LONG"

    risk_bundle = evaluate_risk_evidence(
        proposal=proposal,
        confirmation=confirmation_bundle["confirmation"],
        observed_at=observed_at,
    )
    assert risk_bundle["risk"].state == "RISK_REJECTED"
    assert any(
        check.name == "risk_reward_gate_passed" and check.state == "FAIL"
        for check in risk_bundle["risk"].checks
    )


def test_mother_signal_specialist_does_not_fabricate_family_quality_score():
    proposal = SimpleNamespace(
        decision="NO_TRADE", direction="NONE", quality_score=None,
        entry=None, stop_loss=None, take_profit=None, rr=None,
        checks={}, reasons=("LEGACY_NO_TRADE",),
        as_dict=lambda: {"decision": "NO_TRADE", "direction": "NONE"},
    )
    selected = {
        "direction": "LONG", "reference_price": 100.0,
        "stop_loss": 98.0, "take_profit": 106.0, "rr": 3.0,
        "reason_codes": ["REAL_FAMILY_CANDIDATE"],
    }
    lane = {"selected_candidate": selected, "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY"}
    market = SimpleNamespace(
        ensure_proposal=lambda: proposal,
        ensure_family_paper_lane=lambda news: lane,
        batch_refs=lambda: ("market_batch:test",),
    )
    result = SignalSpecialistV1(market).evaluate({"news_context": {"status": "READY"}})
    assert result.payload["decision"] == "LONG"
    assert result.payload["quality_score"] is None
    assert result.payload["strategy_family_paper_lane"] is lane
