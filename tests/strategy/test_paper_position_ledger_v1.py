from decimal import Decimal

import pytest

from forward.paper_position_ledger_v1 import (
    PaperPositionLedgerV1, PaperLedgerError, PortfolioRiskAggregatorV1,
)


T0 = "2026-12-11T10:00:00+00:00"
T1 = "2026-12-11T11:00:00+00:00"


def _open(ledger, *, position_id="p1", event_id="e-open", side="LONG",
          quantity="2", entry="100", stop="98", target="106", fee="0.1",
          estimated_exit_cost="0"):
    return ledger.record_open(
        event_id=event_id, position_id=position_id, opened_at=T0,
        symbol="BTC_USDT", timeframe="15m", side=side, quantity=quantity,
        entry_price=entry, stop_price=stop, take_profit=target,
        entry_fee=fee, estimated_exit_cost=estimated_exit_cost,
        source_event_id="candidate-1",
    )


def test_open_replay_mark_to_market_and_risk_are_deterministic(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    assert _open(ledger, estimated_exit_cost="0.2") is True
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "103"})
    assert snap.status == "VERIFIED"
    assert snap.realized_pnl == Decimal("0")
    assert snap.unrealized_pnl == Decimal("5.9")
    assert snap.equity == Decimal("10005.9")
    assert snap.gross_exposure == Decimal("206")
    assert snap.open_risk_to_stop == Decimal("4.3")
    assert len(snap.open_positions) == 1
    assert ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "103"}) == snap


def test_close_event_is_append_only_and_realizes_net_pnl(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger)
    assert ledger.record_close(
        event_id="e-close", position_id="p1", closed_at=T1,
        exit_price="105", exit_fee="0.1", reason="PAPER_TAKE_PROFIT",
    )
    snap = ledger.replay(initial_equity="10000", mark_prices={})
    assert snap.status == "VERIFIED"
    assert snap.open_positions == ()
    assert snap.realized_pnl == Decimal("9.8")
    assert snap.equity == Decimal("10009.8")
    assert snap.event_count == 2


def test_duplicate_event_id_is_idempotent(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    assert _open(ledger) is True
    assert _open(ledger) is False
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100"})
    assert snap.status == "VERIFIED"
    assert snap.event_count == 1


def test_invalid_geometry_and_non_finite_values_rejected(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    with pytest.raises(PaperLedgerError, match="LONG_GEOMETRY_INVALID"):
        _open(ledger, stop="101")
    with pytest.raises(PaperLedgerError, match="QUANTITY_INVALID"):
        _open(ledger, quantity="NaN")
    with pytest.raises(PaperLedgerError, match="OPENED_AT_MUST_BE_TIMEZONE_AWARE"):
        ledger.record_open(
            event_id="e", position_id="p", opened_at="2026-12-11T10:00:00",
            symbol="BTC_USDT", timeframe="15m", side="LONG", quantity="1",
            entry_price="100", stop_price="99", take_profit="103",
            source_event_id="candidate",
        )


def test_short_pnl_and_stop_risk_use_correct_direction(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger, side="SHORT", stop="102", target="94", fee="0")
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "97"})
    assert snap.status == "VERIFIED"
    assert snap.unrealized_pnl == Decimal("6")
    assert snap.open_risk_to_stop == Decimal("4")


def test_close_without_open_and_close_before_open_fail_closed(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    with pytest.raises(PaperLedgerError, match="POSITION_NOT_OPEN"):
        ledger.record_close(
            event_id="close", position_id="missing", closed_at=T1,
            exit_price="100", reason="MANUAL_PAPER_CLOSE",
        )
    _open(ledger)
    with pytest.raises(PaperLedgerError, match="CLOSE_BEFORE_OPEN"):
        ledger.record_close(
            event_id="close-early", position_id="p1",
            closed_at="2026-12-11T09:00:00+00:00",
            exit_price="100", reason="INVALID",
        )


def test_missing_mark_price_blocks_risk_snapshot(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger)
    snap = ledger.replay(initial_equity="10000", mark_prices={})
    assert snap.status == "BLOCKED"
    assert snap.reason_codes == ("MARK_PRICE_MISSING",)
    result = PortfolioRiskAggregatorV1(ledger).assess_new_position(
        initial_equity="10000", mark_prices={}, side="LONG",
        quantity="1", entry_price="100", stop_price="99",
    )
    assert result.approved is False
    assert result.reason_codes == ("PORTFOLIO_SNAPSHOT_NOT_VERIFIED",)


def test_portfolio_aggregator_enforces_position_count_and_total_risk(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger)
    agg = PortfolioRiskAggregatorV1(
        ledger, max_open_positions=1, max_total_risk_fraction="0.005",
        max_gross_exposure_fraction="1.0",
    )
    result = agg.assess_new_position(
        initial_equity="10000", mark_prices={"BTC_USDT": "100"},
        side="LONG", quantity="25", entry_price="100", stop_price="98",
    )
    assert result.approved is False
    assert "MAX_OPEN_POSITIONS_REACHED" in result.reason_codes
    assert "PORTFOLIO_RISK_LIMIT_EXCEEDED" in result.reason_codes


def test_portfolio_aggregator_approves_only_within_configured_capacity(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    agg = PortfolioRiskAggregatorV1(
        ledger, max_open_positions=1, max_total_risk_fraction="0.005",
        max_gross_exposure_fraction="1.0",
    )
    result = agg.assess_new_position(
        initial_equity="10000", mark_prices={}, side="LONG",
        quantity="2", entry_price="100", stop_price="98",
    )
    assert result.approved is True
    assert result.projected_open_risk == Decimal("4")
    assert result.projected_gross_exposure == Decimal("200")


def test_duplicate_position_id_corrupts_replay_and_blocks_portfolio(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger, event_id="e1")
    _open(ledger, event_id="e2")
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "100"})
    assert snap.status == "BLOCKED"
    assert snap.reason_codes == ("DUPLICATE_POSITION_ID",)


def test_unsupported_event_and_corrupt_schema_fail_closed(tmp_path):
    path = tmp_path / "paper_positions.jsonl"
    path.write_text('{"schema":"wrong","event_type":"PAPER_POSITION_OPENED","event_id":"e"}\n')
    snap = PaperPositionLedgerV1(path).replay(initial_equity="10000", mark_prices={})
    assert snap.status == "BLOCKED"
    assert snap.reason_codes == ("LEDGER_SCHEMA_MISMATCH",)


def test_aggregator_counts_estimated_exit_cost_in_portfolio_risk(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    agg = PortfolioRiskAggregatorV1(
        ledger, max_open_positions=1, max_total_risk_fraction="0.005",
    )
    result = agg.assess_new_position(
        initial_equity="10000", mark_prices={}, side="LONG",
        quantity="2", entry_price="100", stop_price="98",
        entry_fee="0.1", estimated_exit_cost="0.2",
    )
    assert result.approved is True
    assert result.proposed_risk == Decimal("4.3")


def test_portfolio_limit_fractions_above_one_are_rejected(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    with pytest.raises(ValueError, match="PORTFOLIO_LIMIT_FRACTION_OUT_OF_RANGE"):
        PortfolioRiskAggregatorV1(ledger, max_gross_exposure_fraction="1.01")


def test_ledger_refuses_symlink_path(tmp_path):
    real = tmp_path / "real.jsonl"
    link = tmp_path / "paper_positions.jsonl"
    link.symlink_to(real)
    ledger = PaperPositionLedgerV1(link)
    with pytest.raises(ValueError, match="SOURCE_PATH_SYMLINK"):
        _open(ledger)


def test_ledger_enforces_existing_jsonl_record_size_limit(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    with pytest.raises(ValueError, match="journal record size limit exceeded"):
        ledger.record_open(
            event_id="oversize", position_id="oversize", opened_at=T0,
            symbol="X" * (1024 * 1024), timeframe="15m", side="LONG",
            quantity="1", entry_price="100", stop_price="99", take_profit="103",
            source_event_id="candidate",
        )


def test_aggregate_risk_limit_exact_boundary_and_just_over_boundary(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    agg = PortfolioRiskAggregatorV1(
        ledger, max_total_risk_fraction="0.005",
        max_gross_exposure_fraction="1.0",
    )
    at_floor = agg.assess_new_position(
        initial_equity="10000", mark_prices={}, side="LONG",
        quantity="25", entry_price="100", stop_price="98",
    )
    above = agg.assess_new_position(
        initial_equity="10000", mark_prices={}, side="LONG",
        quantity="25.0001", entry_price="100", stop_price="98",
    )
    assert at_floor.approved is True
    assert at_floor.projected_open_risk == Decimal("50")
    assert above.approved is False
    assert "PORTFOLIO_RISK_LIMIT_EXCEEDED" in above.reason_codes


def test_mark_at_or_through_stop_blocks_portfolio_snapshot(tmp_path):
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger)
    snap = ledger.replay(initial_equity="10000", mark_prices={"BTC_USDT": "98"})
    assert snap.status == "BLOCKED"
    assert snap.reason_codes == ("OPEN_POSITION_STOP_BREACHED",)


def test_replay_recovers_sealed_prefix_and_hot_tail(tmp_path):
    import shutil
    if shutil.which("zstd") is None:
        pytest.skip("zstd CLI unavailable")
    ledger = PaperPositionLedgerV1(tmp_path / "paper_positions.jsonl")
    _open(ledger)
    sealed = ledger.writer.seal()
    assert sealed is not None
    assert ledger.record_close(
        event_id="e-close", position_id="p1", closed_at=T1,
        exit_price="105", exit_fee="0.1", reason="PAPER_TAKE_PROFIT",
    )
    snap = ledger.replay(initial_equity="10000", mark_prices={})
    assert snap.status == "VERIFIED"
    assert snap.event_count == 2
    assert snap.realized_pnl == Decimal("9.8")
