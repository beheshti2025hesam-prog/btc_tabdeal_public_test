from decimal import Decimal

from forward.paper_position_ledger_v1 import PaperPositionLedgerV1
from forward.paper_next_bar_fill_v1 import PaperNextBarFillEngineV1


CONFIG = {
    "status": "SIMULATION_ONLY_NOT_LIVE_APPROVAL",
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


def _candidate(*, candidate_id="candidate-1", side="LONG", target="105", stop="99", candidate_time=1700000000):
    return {
        "candidate_event_id": candidate_id,
        "candidate_time": candidate_time,
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "direction": side,
        "entry": "100",
        "stop_loss": stop,
        "take_profit": target,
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


def _bar(*, open_time=1700000000, open_price="100", high="104.5", low="99.5", close="103.5"):
    return {
        "open_time": open_time, "close_time": open_time + 900, "closed": True,
        "open": open_price, "high": high, "low": low, "close": close,
    }


def test_next_bar_open_creates_explicit_paper_position_with_adverse_slippage(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    assert result.status == "PAPER_POSITION_OPENED"
    assert result.fill_price == Decimal("100.0500")
    assert result.quantity > 0
    assert result.net_rr >= Decimal("3")
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100.5"})
    assert snap.status == "VERIFIED"
    assert len(snap.open_positions) == 1
    assert snap.open_positions[0].source_event_id == "candidate-1"


def test_gross_three_r_but_net_below_three_r_is_rejected(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(
        candidate=_candidate(target="103"), next_bar=_bar(high="102.5", close="102")
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("POST_FILL_NET_RR_BELOW_POLICY",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).open_positions == ()


def test_candidate_or_next_bar_mismatch_never_creates_a_fill(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(
        candidate=_candidate(), next_bar=_bar(open_time=1700000002)
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("NEXT_BAR_CONTIGUITY_INVALID",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_unapproved_or_live_enabled_candidate_is_rejected(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    blocked = engine.open_from_candidate(
        candidate={**_candidate(), "preapproval_paper_eligible": False}, next_bar=_bar()
    )
    assert blocked.status == "BLOCKED"
    assert blocked.reason_codes == ("CANDIDATE_NOT_PAPER_ELIGIBLE",)
    live = engine.open_from_candidate(
        candidate={**_candidate(candidate_id="candidate-live"), "execution_enabled": True},
        next_bar=_bar(),
    )
    assert live.status == "BLOCKED"
    assert live.reason_codes == ("PAPER_SAFETY_INVARIANT_NOT_CONFIRMED",)


def test_next_bar_gap_through_stop_blocks_fill(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(
        candidate=_candidate(), next_bar=_bar(open_price="98", low="97.5")
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("POST_FILL_LONG_GEOMETRY_INVALID",)


def test_second_open_is_blocked_by_single_position_portfolio_limit(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    first = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    assert first.status == "PAPER_POSITION_OPENED"
    second_candidate = _candidate(candidate_id="candidate-2", candidate_time=1700000900)
    second_bar = _bar(open_time=1700000900)
    second = engine.open_from_candidate(
        candidate=second_candidate, next_bar=second_bar, mark_prices={"BTC_USDT": "100.5"}
    )
    assert second.status == "BLOCKED"
    assert "MAX_OPEN_POSITIONS_REACHED" in second.reason_codes[0]


def test_short_next_bar_fill_and_conservative_same_candle_close(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    candidate = _candidate(side="SHORT", target="94", stop="101")
    result = engine.open_from_candidate(
        candidate=candidate,
        next_bar=_bar(open_price="100", high="100.5", low="99.5", close="100"),
    )
    assert result.status == "PAPER_POSITION_OPENED", result.reason_codes
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100"})
    position = snap.open_positions[0]
    closed = engine.close_on_bar(
        position=position,
        bar=_bar(open_time=1700000900, open_price="100", high="102", low="93", close="99"),
    )
    assert closed.status == "PAPER_POSITION_CLOSED"
    assert closed.reason == "STOP_AND_TARGET_SAME_CANDLE_CONSERVATIVE_LOSS"
    assert closed.exit_price > position.stop_price
    final = ledger.replay(initial_equity="10000", mark_prices={})
    assert final.status == "VERIFIED"
    assert final.open_positions == ()


def test_close_engine_tracks_until_a_stop_target_or_timeout(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    position = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100.5"}).open_positions[0]
    tracking = engine.close_on_bar(
        position=position,
        bar=_bar(open_time=1700000900, open_price="103", high="104", low="102", close="103"),
    )
    assert tracking.status == "TRACKING"
    timeout = engine.close_on_bar(
        position=position,
        bar=_bar(open_time=1700086400, open_price="103", high="104", low="102", close="103"),
    )
    assert timeout.status == "PAPER_POSITION_CLOSED"
    assert timeout.reason == "MAX_HOLD_TIMEOUT"


def test_next_bar_fill_rejects_unverified_timeframe(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(
        candidate={**_candidate(), "timeframe": "1h"}, next_bar=_bar()
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_FILL_TIMEFRAME_UNSUPPORTED",)


def test_exact_decimal_notional_cap_is_respected(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    config = {**CONFIG, "max_notional_fraction": 0.2}
    engine = PaperNextBarFillEngineV1(ledger, config)
    result = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    assert result.status == "PAPER_POSITION_OPENED"
    assert result.notional <= Decimal("2000")


def test_stop_and_target_touch_on_entry_bar_resolve_conservatively(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    bar = _bar(open_price="100", high="106", low="98.5", close="102")
    opened = engine.open_from_candidate(candidate=_candidate(), next_bar=bar)
    assert opened.status == "PAPER_POSITION_OPENED"
    position = ledger.replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "100"}
    ).open_positions[0]
    closed = engine.close_on_bar(position=position, bar=bar)
    assert closed.status == "PAPER_POSITION_CLOSED"
    assert closed.reason == "STOP_AND_TARGET_SAME_CANDLE_CONSERVATIVE_LOSS"


def test_next_bar_fill_requires_matching_confirmation_and_risk_gate(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    bad_confirmation = engine.open_from_candidate(
        candidate={
            **_candidate(),
            "gate_evidence": {
                "structure": {"status": "OBSERVED", "regime": "UPTREND"},
                "risk": {"state": "RISK_APPROVED"},
                "confirmation": {"state": "CONFIRMED_SHORT"},
                    "strategy_family_route": _route(),
            },
        },
        next_bar=_bar(),
    )
    assert bad_confirmation.status == "BLOCKED"
    assert bad_confirmation.reason_codes == ("CONFIRMATION_NOT_VALID",)
    bad_risk = engine.open_from_candidate(
        candidate={
            **_candidate(candidate_id="candidate-risk"),
            "gate_evidence": {
                "structure": {"status": "OBSERVED", "regime": "UPTREND"},
                "risk": {"state": "RISK_REJECTED"},
                "confirmation": {"state": "CONFIRMED_LONG"},
                    "strategy_family_route": _route(),
            },
        },
        next_bar=_bar(),
    )
    assert bad_risk.status == "BLOCKED"
    assert bad_risk.reason_codes == ("RISK_GATE_NOT_APPROVED",)


def test_fill_engine_refuses_non_isolated_config(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    bad = {**CONFIG, "paper_fill_model": {"status": "ACTIVE"}}
    import pytest
    with pytest.raises(ValueError, match="PAPER_FILL_MODEL_NOT_ISOLATED"):
        PaperNextBarFillEngineV1(ledger, bad)


def test_next_bar_fill_requires_observed_non_unknown_structure(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    result = engine.open_from_candidate(
        candidate={
            **_candidate(),
            "gate_evidence": {
                "structure": {"status": "UNKNOWN", "regime": "UNKNOWN"},
                "risk": {"state": "RISK_APPROVED"},
                "confirmation": {"state": "CONFIRMED_LONG"},
                "strategy_family_route": _route(),
            },
        },
        next_bar=_bar(),
    )
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("STRUCTURE_EVIDENCE_NOT_VALID",)


def test_next_bar_fill_rejects_non_15m_bar_duration(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    bar = {**_bar(), "close_time": 1700000000 + 3600}
    result = engine.open_from_candidate(candidate=_candidate(), next_bar=bar)
    assert result.status == "BLOCKED"
    assert result.reason_codes == ("NEXT_BAR_CONTIGUITY_INVALID",)


def test_long_stop_gap_uses_adverse_bar_open_not_stop_price(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    opened = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    assert opened.status == "PAPER_POSITION_OPENED"
    position = ledger.replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "100"}
    ).open_positions[0]

    gap_bar = _bar(
        open_time=1700000900, open_price="98", high="99",
        low="97", close="98.5",
    )
    closed = engine.close_on_bar(position=position, bar=gap_bar)
    assert closed.status == "PAPER_POSITION_CLOSED"
    assert closed.reason == "STOP_LOSS"
    assert closed.exit_price < position.stop_price
    assert closed.exit_price == Decimal("97.9510")


def test_short_stop_gap_uses_adverse_bar_open_not_stop_price(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    candidate = _candidate(side="SHORT", target="94", stop="101")
    opened = engine.open_from_candidate(
        candidate=candidate,
        next_bar=_bar(open_price="100", high="100.5", low="99.5", close="100"),
    )
    assert opened.status == "PAPER_POSITION_OPENED"
    position = ledger.replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "100"}
    ).open_positions[0]

    gap_bar = _bar(
        open_time=1700000900, open_price="102", high="103",
        low="101.5", close="102.5",
    )
    closed = engine.close_on_bar(position=position, bar=gap_bar)
    assert closed.status == "PAPER_POSITION_CLOSED"
    assert closed.reason == "STOP_LOSS"
    assert closed.exit_price > position.stop_price
    assert closed.exit_price == Decimal("102.0510")


def test_next_bar_with_wrong_symbol_or_timeframe_never_creates_a_fill(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    wrong_symbol = engine.open_from_candidate(
        candidate=_candidate(), next_bar={**_bar(), "symbol": "ETH_USDT"}
    )
    wrong_timeframe = engine.open_from_candidate(
        candidate=_candidate(candidate_id="candidate-wrong-tf"),
        next_bar={**_bar(), "timeframe": "1h"},
    )
    assert wrong_symbol.status == "BLOCKED"
    assert wrong_symbol.reason_codes == ("NEXT_BAR_IDENTITY_MISMATCH",)
    assert wrong_timeframe.status == "BLOCKED"
    assert wrong_timeframe.reason_codes == ("NEXT_BAR_IDENTITY_MISMATCH",)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0


def test_exit_bar_with_wrong_symbol_or_timeframe_cannot_close_position(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    opened = engine.open_from_candidate(candidate=_candidate(), next_bar=_bar())
    assert opened.status == "PAPER_POSITION_OPENED"
    position = ledger.replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "100.5"}
    ).open_positions[0]
    wrong_symbol = engine.close_on_bar(
        position=position,
        bar={
            **_bar(open_time=1700000900, high="106", close="105"),
            "symbol": "ETH_USDT",
        },
    )
    wrong_timeframe = engine.close_on_bar(
        position=position,
        bar={
            **_bar(open_time=1700000900, high="106", close="105"),
            "timeframe": "1h",
        },
    )
    assert wrong_symbol.status == "BLOCKED"
    assert wrong_symbol.reason == "EXIT_BAR_IDENTITY_MISMATCH"
    assert wrong_timeframe.status == "BLOCKED"
    assert wrong_timeframe.reason == "EXIT_BAR_IDENTITY_MISMATCH"
    replay = ledger.replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "100.5"}
    )
    assert replay.status == "VERIFIED"
    assert len(replay.open_positions) == 1


def test_fill_engine_requires_explicit_paper_family_route_and_non_live_authority(tmp_path):
    import pytest

    cases = []
    missing = _candidate(candidate_id="route-missing")
    missing["gate_evidence"].pop("strategy_family_route")
    cases.append((missing, "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"))

    paper_disabled = _candidate(candidate_id="paper-route-disabled")
    paper_disabled["gate_evidence"]["strategy_family_route"]["paper_candidate_generation_authorized"] = False
    cases.append((paper_disabled, "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"))

    live_route = _candidate(candidate_id="live-route")
    live_route["gate_evidence"]["strategy_family_route"]["candidate_generation_authorized"] = True
    cases.append((live_route, "PAPER_FAMILY_ROUTE_NOT_AUTHORIZED"))

    wrong_family = _candidate(candidate_id="wrong-family")
    wrong_family["gate_evidence"]["strategy_family_route"]["family_id"] = "range_mean_reversion"
    cases.append((wrong_family, "PAPER_FAMILY_ROUTE_IDENTITY_MISMATCH"))

    wrong_version = _candidate(candidate_id="wrong-version")
    wrong_version["gate_evidence"]["strategy_family_route"]["family_version"] = "wrong-version"
    cases.append((wrong_version, "PAPER_FAMILY_ROUTE_IDENTITY_MISMATCH"))

    decision_authority = _candidate(candidate_id="decision-authority")
    decision_authority["decision_authority"] = True
    cases.append((decision_authority, "PAPER_AUTHORITY_FLAGS_INVALID"))

    risk_bypass = _candidate(candidate_id="risk-bypass")
    risk_bypass["risk_gate_bypass"] = True
    cases.append((risk_bypass, "PAPER_AUTHORITY_FLAGS_INVALID"))

    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    engine = PaperNextBarFillEngineV1(ledger, CONFIG)
    for candidate, expected_reason in cases:
        result = engine.open_from_candidate(candidate=candidate, next_bar=_bar())
        assert result.status == "BLOCKED"
        assert result.reason_codes == (expected_reason,)
    assert ledger.replay(initial_equity="10000", mark_prices={}).event_count == 0