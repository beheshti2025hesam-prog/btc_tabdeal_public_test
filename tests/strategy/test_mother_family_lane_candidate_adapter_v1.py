from datetime import datetime, timezone
from math import sin

import pytest

from forward.mother_family_evaluation_adapter_v1 import (
    build_family_input_manifest,
    evaluate_mother_family_results,
)
from forward.mother_family_lane_candidate_adapter_v1 import (
    VERSION,
    adapt_selected_lane_candidate,
)
from forward.mother_family_result_contract_v1 import validate_family_result
from forward.range_strategy_engine_v2 import CostModel
from core.orchestration.mother_runtime_specialists_v1 import LiveMarketContextV1
from core.orchestration.mother_v1 import AgentResult
from forward.mother_family_result_contract_v1 import build_family_result

OBSERVED = datetime.fromtimestamp(2_000_000_000, tz=timezone.utc)


def _rows(timeframe, count=240):
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}[timeframe]
    first = int(OBSERVED.timestamp()) - count * seconds
    result = []
    previous = 100.0
    for index in range(count):
        close = 100.0 + 5.0 * sin(index * 0.25)
        opened = first + index * seconds
        op = previous
        result.append({
            "open_time": opened, "close_time": opened + seconds,
            "open": op, "high": max(op, close) + 0.8,
            "low": min(op, close) - 0.8, "close": close,
            "volume": 10.0, "quote_volume": close * 10.0, "closed": True,
        })
        previous = close
    return result


def _data():
    return {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframes": {tf: _rows(tf) for tf in ("15m", "1h", "4h")},
    }


def _batch(data):
    return evaluate_mother_family_results(
        data=data, observed_at=OBSERVED,
        structure={"status": "OBSERVED", "regime": "UPTREND"},
        cost_model=CostModel("TABDEAL_FAPI_PROVISIONAL_30BP_UNVERIFIED", 0.003, False),
    )


def _lane(batch, *, direction="LONG"):
    confirmation_state = "CONFIRMED_" + direction
    if direction == "LONG":
        entry, stop, target = 100.0, 90.0, 130.0
        regime = "BULLISH"
    else:
        entry, stop, target = 100.0, 110.0, 70.0
        regime = "BEARISH"
    event_id = "family-paper:fixture-event"
    candidate = {
        "schema": "hes_strategy_family_paper_candidate_v1",
        "event_id": event_id,
        "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY",
        "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
        "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
        "lane_version": "hes-strategy-family-paper-lane-v1.1.0",
        "family_id": "indicator_strategy",
        "family_version": "hes-indicator-strategy-family-v1.0.0",
        "source_engine_research_only": True,
        "source_engine_candidate_generation_authorized": False,
        "parent_family_id": "trend_breakout",
        "variant_id": "trend_confirmation",
        "direction": direction,
        "market_regime": regime,
        "indicator_regimes": {"15m": regime, "1h": regime, "4h": regime},
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "setup_timeframe": "15m", "precision_timeframe": "1m",
        "observed_at": OBSERVED.isoformat(),
        "candidate_observed_at": int(OBSERVED.timestamp()) - 900,
        "reference_price": entry, "stop_loss": stop, "take_profit": target,
        "rr": 3.0, "reason_codes": ["FIXTURE_SETUP_PASSED"],
        "strategy_family_route": {
            "family_id": "trend_breakout",
            "paper_candidate_generation_authorized": True,
            "candidate_generation_authorized": False,
            "execution_enabled": False, "orders_placed": False,
        },
        "regime_consensus": {
            "status": "ALIGNED", "direction": direction,
            "reason_codes": [],
        },
        "confirmation": {
            "state": confirmation_state, "reason_codes": [],
            "checks": [{"name": "structure", "state": "PASS", "evidence_ref": "fixture:confirm"}],
        },
        "risk": {
            "state": "RISK_APPROVED", "reason_codes": [],
            "checks": [{"name": "risk", "state": "PASS", "evidence_ref": "fixture:risk"}],
            "simulation_only": True, "sizing": {"approved": True},
        },
        "news_context_status": "READY", "news_veto_flags": [],
        "precision_entry_1m_ready": True,
        "input_manifest_sha256": batch["input_manifest_sha256"],
        "paper_candidate_generation_authorized": True,
        "decision_authority": False, "risk_gate_bypass": False,
        "execution_enabled": False, "orders_placed": False,
    }
    return {
        "schema": "hes_strategy_family_paper_lane_v1",
        "lane_version": "hes-strategy-family-paper-lane-v1.1.0",
        "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY",
        "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
        "candidate_count": 1, "eligible_candidate_count": 1,
        "candidates": [candidate], "selected_candidate": candidate,
        "selected_candidate_id": event_id,
        "input_manifest_sha256": batch["input_manifest_sha256"],
        "paper_candidate_generation_authorized": True,
        "decision_authority": False, "execution_enabled": False, "orders_placed": False,
    }


def test_adapter_converts_only_fully_gated_paper_lane_candidate_to_immutable_result():
    data = _data()
    batch = _batch(data)
    manifest, digest, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    assert digest == batch["input_manifest_sha256"]
    result = adapt_selected_lane_candidate(lane=_lane(batch), batch=batch, input_manifest=manifest)
    assert validate_family_result(result) == (True, None)
    assert result["family_id"] == "strategy_family_paper_lane"
    assert result["parent_family_id"] == "trend_breakout"
    assert result["evidence"]["paper_candidate_generation_authorized"] is True
    assert result["evidence"]["candidate_generation_authorized"] is True
    assert result["evidence"]["engine_candidate_generation_authorized"] is False
    assert result["evidence"]["source_engine_research_only"] is True
    assert result["evidence"]["source_engine_candidate_generation_authorized"] is False
    assert result["evidence"]["paper_lane_scope_only"] is True
    assert result["evidence"]["live_signal_generation_authorized"] is False
    assert result["evidence"]["research_only"] is False
    assert result["mother_decision_authority"] is False
    assert result["confirmation_approved"] is False
    assert result["risk_approved"] is False
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_adapter_returns_none_when_lane_has_no_candidate():
    data = _data()
    batch = _batch(data)
    manifest, _, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    lane = {
        "schema": "hes_strategy_family_paper_lane_v1",
        "selected_candidate": None, "eligible_candidate_count": 0,
    }
    assert adapt_selected_lane_candidate(lane=lane, batch=batch, input_manifest=manifest) is None


@pytest.mark.parametrize("mutate,reason", [
    (lambda lane: lane["selected_candidate"].update(input_manifest_sha256="0" * 64),
     "MANIFEST_MISMATCH"),
    (lambda lane: lane["selected_candidate"].update(candidate_observed_at=123),
     "CANDLE_SNAPSHOT_MISMATCH"),
    (lambda lane: lane["selected_candidate"].update(news_veto_flags=["NEWS_SOURCE_COVERAGE_INCOMPLETE"]),
     "NEWS_VETO"),
    (lambda lane: lane["selected_candidate"]["confirmation"].update(state="UNCONFIRMED"),
     "CONFIRMATION_NOT_APPROVED"),
    (lambda lane: lane["selected_candidate"]["risk"].update(state="RISK_REJECTED"),
     "RISK_NOT_APPROVED"),
    (lambda lane: lane["selected_candidate"].update(precision_entry_1m_ready=False),
     "PRECISION_NOT_READY"),
    (lambda lane: lane["selected_candidate"]["confirmation"]["checks"][0].update(state="UNKNOWN"),
     "CONFIRMATION_CHECK_NOT_PASSED"),
    (lambda lane: lane["selected_candidate"].pop("source_engine_research_only"),
     "SOURCE_ENGINE_AUTHORITY_EVIDENCE_REQUIRED"),
    (lambda lane: lane["selected_candidate"]["strategy_family_route"].update(
        paper_candidate_generation_authorized=False),
     "ROUTER_PAPER_PERMISSION_INVALID"),
])
def test_adapter_rejects_stale_or_vetoed_lane_candidate(mutate, reason):
    data = _data()
    batch = _batch(data)
    manifest, _, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    lane = _lane(batch)
    mutate(lane)
    with pytest.raises(ValueError, match=reason):
        adapt_selected_lane_candidate(lane=lane, batch=batch, input_manifest=manifest)


def test_adapter_rejects_input_manifest_that_does_not_match_batch():
    data = _data()
    batch = _batch(data)
    manifest, _, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    manifest = dict(manifest)
    manifest["observed_at"] = "2026-12-20T00:00:00+00:00"
    with pytest.raises(ValueError, match="MANIFEST_DIGEST_MISMATCH"):
        adapt_selected_lane_candidate(lane=_lane(batch), batch=batch, input_manifest=manifest)


def test_runtime_arbitration_appends_lane_result_and_binds_its_confirmation_and_risk():
    data = _data()
    batch = _batch(data)
    manifest, _, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    lane = _lane(batch)
    market = LiveMarketContextV1(data_root="/tmp/hes-lane-adapter-test", observed_at=OBSERVED)
    market.mother_family_result_batch = batch
    market.mother_family_result_error = None
    market.family_paper_lane = lane
    market.precision_1m = {"status": "READY"}
    market.load = lambda: data
    market.ensure_family_paper_lane = lambda news: lane
    output = market.ensure_mother_family_arbitration({
        "news_context": {"status": "READY", "veto_flags": []},
    })
    decision = output["decision"]
    selected = decision["selected_family_result_sha256"]
    packet = output["arbitration_input"]
    assert decision["decision_class"] == "PAPER_CANDIDATE"
    assert len(packet["family_results"]) == len(batch["family_results"]) + 1
    assert selected == output["lane_candidate_adapter"]["result_sha256"]
    assert output["lane_candidate_adapter"]["status"] == "ADAPTED"
    assert decision["gate_evidence"]["confirmation"]["candidate_result_sha256"] == selected
    assert decision["gate_evidence"]["risk"]["candidate_result_sha256"] == selected
    assert decision["gate_evidence"]["confirmation"]["input_manifest_sha256"] == batch["input_manifest_sha256"]
    assert decision["gate_evidence"]["risk"]["input_manifest_sha256"] == batch["input_manifest_sha256"]
    assert decision["execution_enabled"] is False
    assert decision["orders_placed"] is False


def test_invalid_lane_candidate_does_not_erase_an_independent_authorized_family():
    data = _data()
    batch = _batch(data)
    manifest, _, _ = build_family_input_manifest(data=data, observed_at=OBSERVED)
    independent = build_family_result(
        family_id="independent_trend_family", family_version="v1",
        engine_id="independent_trend_engine", engine_version="v1",
        variant_id="independent_breakout", parent_family_id=None,
        source="gateio_public_spot", symbol="BTC_USDT", timeframe="15m",
        regime="UPTREND", observed_at=OBSERVED,
        input_manifest_sha256=batch["input_manifest_sha256"],
        state="CANDIDATE", direction="LONG", first_failure_gate="NONE",
        reason_codes=["INDEPENDENT_SETUP_PASSED"],
        evidence={"candidate_generation_authorized": True, "research_only": False},
        geometry={"entry": 100.0, "stop_loss": 90.0, "take_profit": 130.0, "rr": 3.0},
    )
    batch = dict(batch)
    batch["family_results"] = [*batch["family_results"], independent]
    batch["family_result_count"] = len(batch["family_results"])
    lane = _lane(batch)
    lane["selected_candidate"]["input_manifest_sha256"] = "0" * 64

    market = LiveMarketContextV1(data_root="/tmp/hes-lane-adapter-test", observed_at=OBSERVED)
    market.mother_family_result_batch = batch
    market.mother_family_result_error = None
    market.family_paper_lane = lane
    market.precision_1m = {"status": "READY"}
    market.load = lambda: data
    market.ensure_family_paper_lane = lambda news: lane
    confirmation = AgentResult(
        "confirmation", "PASS", (), (),
        {"upstream_state": "CONFIRMED_LONG",
         "candidate_result_sha256": independent["result_sha256"],
         "input_manifest_sha256": batch["input_manifest_sha256"]},
    )
    risk = AgentResult(
        "risk", "PASS", (), (),
        {"upstream_state": "RISK_APPROVED",
         "candidate_result_sha256": independent["result_sha256"],
         "input_manifest_sha256": batch["input_manifest_sha256"]},
    )
    output = market.ensure_mother_family_arbitration({
        "news_context": {"status": "READY", "veto_flags": []},
        "confirmation": confirmation, "risk": risk,
    })
    assert output["decision"]["decision_class"] == "PAPER_CANDIDATE"
    assert output["decision"]["selected_family_result_sha256"] == independent["result_sha256"]
    assert output["lane_candidate_adapter"]["status"] == "BLOCKED_INVALID_LANE_CANDIDATE"
    assert output["lane_candidate_adapter"]["result_sha256"] is None
    assert output["decision"]["execution_enabled"] is False
    assert output["decision"]["orders_placed"] is False


def test_decision_specialist_passes_adapted_lane_candidate_to_paper_gate():
    data = _data()
    batch = _batch(data)
    lane = _lane(batch)
    market = LiveMarketContextV1(data_root="/tmp/hes-lane-adapter-test", observed_at=OBSERVED)
    market.mother_family_result_batch = batch
    market.mother_family_result_error = None
    market.family_paper_lane = lane
    market.precision_1m = {"status": "READY"}
    market.load = lambda: data
    market.ensure_family_paper_lane = lambda news: lane
    market.ensure_final_gate = lambda: {
        "decision": "NO_TRADE", "direction": "NONE", "reasons": [],
        "execution_enabled": False, "orders_placed": False,
    }
    gate_args = {}
    def paper_gate(candidate=None, *, confirmation_state=None, risk_state=None):
        gate_args.update({
            "candidate": candidate,
            "confirmation_state": confirmation_state,
            "risk_state": risk_state,
        })
        return {
            "status": "READY", "ready": True,
            "execution_enabled": False, "orders_placed": False,
        }
    market.paper_execution_gate = paper_gate
    market.batch_refs = lambda: ("fixture:market-batch",)

    from core.orchestration.mother_runtime_specialists_v1 import DecisionSpecialistV1
    result = DecisionSpecialistV1(market).evaluate({
        "news_context": {"status": "READY", "veto_flags": []},
    })
    assert result.payload["mother_family_decision_class"] == "PAPER_CANDIDATE"
    assert result.payload["decision"] == "LONG"
    assert result.payload["direction"] == "LONG"
    assert result.payload["entry"] == 100.0
    assert gate_args["candidate"]["family_id"] == "strategy_family_paper_lane"
    assert gate_args["confirmation_state"] == "CONFIRMED_LONG"
    assert gate_args["risk_state"] == "RISK_APPROVED"
    assert result.payload["execution_enabled"] is False
    assert result.payload["orders_placed"] is False
