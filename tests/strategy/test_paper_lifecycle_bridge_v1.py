from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from forward.paper_lifecycle_bridge_v1 import (
    PaperLifecycleBridgeV1,
    build_portfolio_exposure_check,
)
from forward.paper_position_ledger_v1 import PaperPositionLedgerV1
from forward.paper_next_bar_fill_v1 import PaperNextBarFillEngineV1
from forward.risk_gate_v1 import RiskCheck, RiskGateV1
from forward.risk_policy_v1 import RiskPolicyV1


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


def _route():
    return {
        "family_id": "trend_breakout",
        "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
        "paper_candidate_generation_authorized": True,
        "candidate_generation_authorized": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _candidate(*, candidate_id="candidate-1", side="LONG", candidate_time=1700000000):
    return {
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "source": "gateio_public_spot",
        "direction": side,
        "entry": "100",
        "stop_loss": "99" if side == "LONG" else "101",
        "take_profit": "105" if side == "LONG" else "95",
        "preapproval_paper_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
        "gate_evidence": {
            "structure": {"status": "OBSERVED", "regime": "UPTREND" if side == "LONG" else "DOWNTREND"},
            "risk": {"state": "RISK_APPROVED"},
            "confirmation": {"state": "CONFIRMED_" + side},
            "strategy_family_route": _route(),
        },
    }


def _bar(*, open_time=1700000000, open_price="100", high="104.5", low="99.5", close="103.5", symbol="BTC_USDT", timeframe="15m"):
    return {
        "open_time": open_time,
        "close_time": open_time + 900,
        "closed": True,
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "symbol": symbol,
        "timeframe": timeframe,
    }


def _bridge(path, *, activation_watermark=1699999999):
    ledger = PaperPositionLedgerV1(path)
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    return ledger, PaperLifecycleBridgeV1(
        ledger, engine, initial_equity="10000",
        activation_watermark=activation_watermark,
    )


def _risk_checks(portfolio_check, observed_at):
    names = (
        "confirmation_valid", "risk_context_available",
        "entry_stop_target_geometry_valid", "risk_reward_gate_passed",
        "execution_disabled", "account_equity_and_sizing",
        "execution_cost_model",
    )
    return tuple(
        RiskCheck(name, "PASS", "test:" + name, observed_at)
        for name in names
    ) + (portfolio_check,)


def test_entry_candle_is_evaluated_immediately_and_stop_is_recorded(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    entry_bar = _bar(high="104", low="98.5", close="100.5")

    result = bridge.process_candidate(_candidate(), [entry_bar])

    assert result.status == "PAPER_POSITION_CLOSED"
    assert result.processed_bars == 1
    assert result.fill_price == Decimal("100.0500")
    assert result.exit_price == Decimal("98.9505")
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    assert snapshot.status == "VERIFIED"
    assert snapshot.open_positions == ()
    assert snapshot.realized_pnl < 0
    assert snapshot.event_count == 2


def test_target_on_a_later_contiguous_bar_closes_using_modeled_costs(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    bars = [
        _bar(),
        _bar(open_time=1700000900, open_price="103", high="106", low="102", close="105.2"),
    ]

    result = bridge.process_candidate(_candidate(), bars)

    assert result.status == "PAPER_POSITION_CLOSED"
    assert result.processed_bars == 2
    assert result.exit_price == Decimal("104.9475")
    assert ledger.replay(initial_equity="10000", mark_prices={}).open_positions == ()


def test_restart_replay_resumes_open_position_and_suppresses_duplicate_events(tmp_path):
    path = tmp_path / "paper.jsonl"
    ledger1, bridge1 = _bridge(path)
    entry_bar = _bar()
    first = bridge1.process_candidate(_candidate(), [entry_bar])
    assert first.status == "TRACKING"
    assert ledger1.replay(initial_equity="10000", mark_prices={"BTC_USDT": "103.5"}).event_count == 1

    ledger2, bridge2 = _bridge(path)
    target_bar = _bar(open_time=1700000900, open_price="103", high="106", low="102", close="105")
    resumed = bridge2.process_candidate(_candidate(), [entry_bar, target_bar])
    assert resumed.status == "PAPER_POSITION_CLOSED"

    ledger3, bridge3 = _bridge(path)
    replayed = bridge3.process_candidate(_candidate(), [entry_bar, target_bar])
    assert replayed.status == "ALREADY_RESOLVED"
    assert ledger3.replay(initial_equity="10000", mark_prices={}).event_count == 2


def test_pre_activation_candidate_is_rejected_without_ledger_mutation(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl", activation_watermark=1700000900)

    result = bridge.process_candidate(_candidate(), [_bar()])

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PRE_ACTIVATION_CANDIDATE_REJECTED",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_missing_next_bar_blocks_before_creating_a_fill(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")

    result = bridge.process_candidate(
        _candidate(), [_bar(open_time=1700000900)]
    )

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("NEXT_BAR_CONTIGUITY_INVALID",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_gap_after_entry_leaves_position_open_and_risk_check_unknown(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    bars = [_bar(), _bar(open_time=1700002700)]

    result = bridge.process_candidate(_candidate(), bars)

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_BAR_SEQUENCE_GAP",)
    assert len(result.snapshot.open_positions) == 1
    check = build_portfolio_exposure_check(
        result.snapshot, observed_at=datetime.fromtimestamp(1700000900, timezone.utc),
        market_data_observed_at=datetime.fromtimestamp(1700000900, timezone.utc),
        lifecycle_status=result.status,
    )
    assert check.state == "UNKNOWN"


def test_symbol_or_timeframe_mismatch_is_rejected_before_fill(tmp_path):
    for kwargs in ({"symbol": "ETH_USDT"}, {"timeframe": "1h"}):
        ledger, bridge = _bridge(tmp_path / (str(kwargs) + ".jsonl"))
        result = bridge.process_candidate(_candidate(), [_bar(**kwargs)])
        assert result.status == "BLOCKED"
        assert result.reason_codes == ("PAPER_BAR_IDENTITY_MISMATCH",)
        assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_out_of_order_bars_are_rejected_before_fill(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    bars = [_bar(), _bar(open_time=1700001800), _bar(open_time=1700000900)]

    result = bridge.process_candidate(_candidate(), bars)

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_BAR_ORDER_INVALID",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_verified_portfolio_check_can_be_consumed_by_existing_risk_gate(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper.jsonl")
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    observed = datetime.now(timezone.utc)
    portfolio = build_portfolio_exposure_check(
        snapshot, observed_at=observed, market_data_observed_at=observed
    )
    assert portfolio.name == "portfolio_exposure"
    assert portfolio.state == "PASS"

    result = RiskGateV1(RiskPolicyV1()).evaluate(
        observed_at=observed,
        confirmation=SimpleNamespace(state="CONFIRMED_LONG"),
        checks=_risk_checks(portfolio, observed),
    )
    assert result.state == "RISK_APPROVED"


def test_corrupt_ledger_forces_unknown_portfolio_evidence_and_no_trade(tmp_path):
    path = tmp_path / "paper.jsonl"
    path.write_text('{"schema":"wrong","event_type":"PAPER_POSITION_OPENED","event_id":"x"}\n')
    ledger = PaperPositionLedgerV1(path)
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    observed = datetime.now(timezone.utc)
    portfolio = build_portfolio_exposure_check(
        snapshot, observed_at=observed, market_data_observed_at=observed
    )

    assert snapshot.status == "BLOCKED"
    assert portfolio.state == "UNKNOWN"
    result = RiskGateV1(RiskPolicyV1()).evaluate(
        observed_at=observed,
        confirmation=SimpleNamespace(state="CONFIRMED_LONG"),
        checks=_risk_checks(portfolio, observed),
    )
    assert result.state == "RISK_REJECTED"
    assert result.reason_codes == ("UNKNOWN_RISK_EVIDENCE",)


def test_portfolio_risk_above_cap_is_fail_not_pass(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper.jsonl")
    ledger.record_open(
        event_id="open-1", position_id="position-1",
        opened_at="2026-12-11T10:00:00+00:00",
        symbol="BTC_USDT", timeframe="15m", side="LONG",
        quantity="30", entry_price="100", stop_price="98",
        take_profit="106", source_event_id="candidate-1",
    )
    snapshot = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100"})
    observed = datetime.now(timezone.utc)
    check = build_portfolio_exposure_check(
        snapshot, observed_at=observed, market_data_observed_at=observed
    )
    assert snapshot.status == "VERIFIED"
    assert check.state == "FAIL"

    
def test_closed_candidate_replay_without_bars_is_idempotent(tmp_path):
    path = tmp_path / "paper.jsonl"
    ledger1, bridge1 = _bridge(path)
    first = bridge1.process_candidate(
        _candidate(), [_bar(high="104", low="98.5", close="100.5")]
    )
    assert first.status == "PAPER_POSITION_CLOSED"

    ledger2, bridge2 = _bridge(path)
    replayed = bridge2.process_candidate(_candidate(), [])
    assert replayed.status == "ALREADY_RESOLVED"
    assert replayed.position_id == first.position_id
    assert ledger2.replay(initial_equity="10000", mark_prices={}).event_count == 2


def test_missing_or_stale_market_data_timestamp_never_passes_portfolio_check(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper.jsonl")
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    observed = datetime.now(timezone.utc)

    missing = build_portfolio_exposure_check(snapshot, observed_at=observed)
    stale = build_portfolio_exposure_check(
        snapshot, observed_at=observed,
        market_data_observed_at=observed - timedelta(seconds=901),
    )
    assert missing.state == "UNKNOWN"
    assert stale.state == "UNKNOWN"

    
def test_market_bars_without_embedded_identity_use_candidate_identity(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    bar = _bar()
    bar.pop("symbol")
    bar.pop("timeframe")

    result = bridge.process_candidate(_candidate(), [bar])

    assert result.status == "TRACKING"
    assert result.snapshot.status == "VERIFIED"
    assert result.market_data_observed_at == datetime.fromtimestamp(1700000900, timezone.utc)


def test_freshness_boundary_of_nine_hundred_seconds_is_accepted(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper.jsonl")
    snapshot = ledger.replay(initial_equity="10000", mark_prices={})
    observed = datetime.now(timezone.utc)
    check = build_portfolio_exposure_check(
        snapshot, observed_at=observed,
        market_data_observed_at=observed - timedelta(seconds=900),
    )
    assert check.state == "PASS"


def test_lifecycle_lock_symlink_fails_closed(tmp_path):
    path = tmp_path / "paper.jsonl"
    lock = tmp_path / "paper.jsonl.lifecycle.lock"
    target = tmp_path / "outside"
    target.write_text("do not touch")
    lock.symlink_to(target)
    ledger, bridge = _bridge(path)

    result = bridge.process_candidate(_candidate(), [_bar()])

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_LIFECYCLE_LOCK_FAILED",)
    assert target.read_text() == "do not touch"
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_closed_candidate_id_collision_is_rejected_without_relabeling_outcome(tmp_path):
    path = tmp_path / "paper.jsonl"
    ledger, bridge = _bridge(path)
    original = bridge.process_candidate(
        _candidate(), [_bar(high="104", low="98.5", close="100.5")]
    )
    assert original.status == "PAPER_POSITION_CLOSED"

    replay = bridge.process_candidate(
        {**_candidate(), "stop_loss": "98"}, []
    )

    assert replay.status == "BLOCKED"
    assert replay.reason_codes == ("CANDIDATE_ID_COLLISION",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 2


def test_candidate_must_match_configured_source_symbol_and_timeframe_scope(tmp_path):
    cases = (
        ({**_candidate(), "symbol": "ETH_USDT"}, _bar(symbol="ETH_USDT"), None),
        ({**_candidate(), "source": "untrusted_source"}, _bar(), None),
        (_candidate(), _bar(), {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "1h"}),
    )
    for index, (candidate, bar, scope) in enumerate(cases):
        ledger, bridge = _bridge(tmp_path / f"paper-{index}.jsonl")
        if scope is not None:
            bridge.engine.config["scope"] = scope
        result = bridge.process_candidate(candidate, [bar])
        assert result.status == "BLOCKED"
        assert result.reason_codes == ("PAPER_CANDIDATE_SCOPE_MISMATCH",)
        assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_activation_watermark_is_exclusive_at_equal_timestamp(tmp_path):
    ledger, bridge = _bridge(
        tmp_path / "paper.jsonl", activation_watermark=1700000000
    )
    result = bridge.process_candidate(_candidate(), [_bar()])
    snapshot = ledger.replay(
        initial_equity="10000", mark_prices={}, require_marks=False
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PRE_ACTIVATION_CANDIDATE_REJECTED",)
    assert snapshot.event_count == 0


def test_bridge_rejects_authority_and_riskgate_bypass_flags(tmp_path):
    for field in ("decision_authority", "risk_gate_bypass"):
        case_dir = tmp_path / field
        case_dir.mkdir()
        ledger, bridge = _bridge(case_dir / "paper.jsonl")
        candidate = _candidate()
        candidate[field] = True

        result = bridge.process_candidate(candidate, [_bar()])
        snapshot = ledger.replay(
            initial_equity="10000", mark_prices={}, require_marks=False
        )

        assert result.status == "BLOCKED"
        assert result.reason_codes == ("PAPER_AUTHORITY_FLAGS_INVALID",)
        assert snapshot.event_count == 0


def test_bridge_rejects_candidate_without_explicit_family_paper_authorization(tmp_path):
    ledger, bridge = _bridge(tmp_path / "paper.jsonl")
    candidate = _candidate()
    candidate["gate_evidence"].pop("strategy_family_route")

    result = bridge.process_candidate(candidate, [_bar()])

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_FAMILY_ROUTE_NOT_AUTHORIZED",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0