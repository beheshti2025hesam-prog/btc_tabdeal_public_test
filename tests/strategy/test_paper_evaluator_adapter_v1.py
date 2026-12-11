from datetime import datetime, timezone
from decimal import Decimal

from forward.paper_evaluator_adapter_v1 import PaperEvaluatorAdapterV1
from forward.paper_lifecycle_bridge_v1 import PaperLifecycleBridgeV1
from forward.paper_next_bar_fill_v1 import PaperNextBarFillEngineV1
from forward.paper_position_ledger_v1 import PaperPositionLedgerV1


CONFIG = {
    "status": "SIMULATION_ONLY_NOT_LIVE_APPROVAL",
    "scope": {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m"},
    "initial_simulated_equity_usdt": 10000,
    "risk_fraction_per_trade": 0.005,
    "max_notional_fraction": 1.0,
    "fee_fraction_per_side": 0.001,
    "slippage_fraction_per_side": 0.0005,
    "rr_minimum": 3.0,
    "safety": {"live_execution_enabled": False, "orders_placed": False},
    "paper_fill_model": {"status": "ISOLATED_CANDIDATE_NOT_CONNECTED_TO_ACTIVE_EVALUATOR"},
    "portfolio_ledger": {
        "status": "ISOLATED_NOT_CONNECTED_TO_ACTIVE_DECISION_PATH",
        "max_open_positions": 1,
        "max_total_risk_fraction": 0.005,
        "max_gross_exposure_fraction": 1.0,
    },
}
T0 = 1700000000
OBS = datetime.fromtimestamp(T0 + 900, timezone.utc)


def _bar(open_time=T0, *, open_price="100", high="104.5", low="99.5", close="103.5"):
    return {
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "open_time": open_time, "close_time": open_time + 900, "closed": True,
        "open": open_price, "high": high, "low": low, "close": close,
        "volume": "1", "quote_volume": "100",
    }


def _candidate(candidate_time=T0):
    names = (
        "confirmation_valid", "risk_context_available",
        "entry_stop_target_geometry_valid", "risk_reward_gate_passed",
        "execution_disabled", "portfolio_exposure",
        "account_equity_and_sizing", "execution_cost_model",
    )
    checks = [{
        "name": name, "state": "PASS", "evidence_ref": "fixture:" + name,
        "observed_at": datetime.fromtimestamp(candidate_time, timezone.utc).isoformat(),
    } for name in names]
    return {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "candidate_event_id": "candidate-adapter-1",
        "event_id": "candidate-adapter-1",
        "candidate_time": candidate_time,
        "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m",
        "direction": "LONG", "entry": "100", "stop_loss": "99", "take_profit": "105",
        "rr": "5", "preapproval_paper_eligible": True,
        "execution_enabled": False, "orders_placed": False,
        "gate_evidence": {
            "structure": {"status": "OBSERVED", "regime": "UPTREND"},
            "confirmation": {"state": "CONFIRMED_LONG"},
            "risk": {"state": "RISK_APPROVED", "reason_codes": [], "checks": checks},
        },
    }


def _adapter(path, watermark=T0):
    ledger = PaperPositionLedgerV1(path)
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    bridge = PaperLifecycleBridgeV1(
        ledger, engine, initial_equity="10000", activation_watermark=watermark,
    )
    return ledger, PaperEvaluatorAdapterV1(
        ledger, bridge, initial_equity="10000", activation_watermark=watermark,
    )


def test_adapter_requires_explicit_matching_activation_watermark(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    bridge = PaperLifecycleBridgeV1(
        ledger, engine, initial_equity="10000", activation_watermark=T0,
    )
    try:
        PaperEvaluatorAdapterV1(
            ledger, bridge, initial_equity="10000", activation_watermark=T0 + 1,
        )
    except ValueError as exc:
        assert str(exc) == "PAPER_ADAPTER_WATERMARK_MISMATCH"
    else:
        raise AssertionError("mismatched watermark was accepted")


def test_only_fresh_post_watermark_eligible_candidate_can_create_paper_fill(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl")
    results = adapter.process([_candidate()], [_bar()], observed_at=OBS)
    assert len(results) == 1
    assert results[0].status == "TRACKING"
    snapshot = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "103.5"})
    assert snapshot.status == "VERIFIED"
    assert len(snapshot.open_positions) == 1
    assert snapshot.event_count == 1
    assert snapshot.open_positions[0].entry_price == Decimal("100.0500")


def test_candidate_before_activation_watermark_is_never_backfilled(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl", watermark=T0 + 900)
    results = adapter.process([_candidate()], [_bar()], observed_at=OBS)
    assert results == ()
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_adapter_waits_for_next_closed_bar_without_creating_a_fill(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl")
    results = adapter.process(
        [_candidate()], [_bar(open_time=T0 + 900)], observed_at=OBS,
    )
    assert results[0].status == "PENDING_NEXT_CLOSED_BAR"
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_actual_portfolio_unknown_rejects_candidate_before_fill(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl")
    candidate = _candidate()
    candidate["gate_evidence"]["risk"]["checks"][1]["state"] = "UNKNOWN"
    results = adapter.process([candidate], [_bar()], observed_at=OBS)
    assert results[0].status == "RISK_REJECTED"
    assert results[0].reason_codes == ("UNKNOWN_RISK_EVIDENCE",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_open_position_is_advanced_before_new_risk_checks_and_closes_on_stop(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl")
    first = adapter.process([_candidate()], [_bar()], observed_at=OBS)
    assert first[0].status == "TRACKING"

    second_bar = _bar(
        open_time=T0 + 900, open_price="98.5", high="100",
        low="98", close="98.7",
    )
    results = adapter.process(
        [_candidate()], [_bar(), second_bar],
        observed_at=datetime.fromtimestamp(T0 + 1800, timezone.utc),
    )
    assert results[0].status == "PAPER_POSITION_CLOSED"
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    assert snapshot.status == "VERIFIED"
    assert snapshot.open_positions == ()
    assert snapshot.event_count == 2



def test_existing_open_position_is_advanced_even_if_new_activation_watermark_moves_forward(tmp_path):
    path = tmp_path / "paper.jsonl"
    ledger1, adapter1 = _adapter(path, watermark=T0)
    first = adapter1.process([_candidate()], [_bar()], observed_at=OBS)
    assert first[0].status == "TRACKING"

    ledger2 = PaperPositionLedgerV1(path)
    engine2 = PaperNextBarFillEngineV1(ledger2, CONFIG)
    bridge2 = PaperLifecycleBridgeV1(
        ledger2, engine2, initial_equity="10000", activation_watermark=T0 + 900,
    )
    adapter2 = PaperEvaluatorAdapterV1(
        ledger2, bridge2, initial_equity="10000", activation_watermark=T0 + 900,
    )
    stop_bar = _bar(
        open_time=T0 + 900, open_price="98.5", high="100",
        low="98", close="98.7",
    )
    changed_candidate = _candidate()
    changed_candidate["preapproval_paper_eligible"] = False
    changed_candidate["execution_enabled"] = True
    results = adapter2.process(
        [changed_candidate], [_bar(), stop_bar],
        observed_at=datetime.fromtimestamp(T0 + 1800, timezone.utc),
    )
    assert results[0].status == "PAPER_POSITION_CLOSED"
    assert ledger2.replay(initial_equity="10000", mark_prices={}).event_count == 2



def test_stale_candidate_risk_evidence_is_rejected_before_fill(tmp_path):
    ledger, adapter = _adapter(tmp_path / "paper.jsonl")
    candidate = _candidate()
    stale = datetime.fromtimestamp(T0 - 901, timezone.utc).isoformat()
    for check in candidate["gate_evidence"]["risk"]["checks"]:
        check["observed_at"] = stale
    results = adapter.process(
        [candidate], [_bar()],
        observed_at=datetime.fromtimestamp(T0 + 1800, timezone.utc),
    )
    assert results[0].status == "BLOCKED"
    assert results[0].reason_codes == ("CANDIDATE_RISK_EVIDENCE_TIME_MISMATCH_OR_FUTURE",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0
