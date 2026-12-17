import json
from datetime import datetime, timezone

from forward.paper_lifecycle_runtime_v1 import run_paper_lifecycle_runtime
from forward.paper_position_ledger_v1 import PaperPositionLedgerV1
from core.execution.contract import ExecutionAction, ExecutionResult
from core.execution.paper_adapter import PaperExecutionAdapter


BASE_CONFIG = {
    "status": "SIMULATION_ONLY_NOT_LIVE_APPROVAL",
    "scope": {"source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframe": "15m"},
    "initial_simulated_equity_usdt": 10000,
    "risk_fraction_per_trade": 0.005,
    "max_notional_fraction": 1.0,
    "fee_fraction_per_side": 0.001,
    "slippage_fraction_per_side": 0.0005,
    "funding_cost_model": "NOT_APPLICABLE_TO_SPOT_PROXY",
    "leverage": 1,
    "rr_minimum": 3,
    "safety": {"live_execution_enabled": False, "orders_placed": False},
    "portfolio_exposure_model": "SINGLE_POSITION_PAPER_PROXY_NO_OPEN_POSITIONS_ASSUMED",
    "max_concurrent_paper_positions": 1,
    "portfolio_ledger": {
        "status": "ISOLATED_NOT_CONNECTED_TO_ACTIVE_DECISION_PATH",
        "max_open_positions": 1,
        "max_total_risk_fraction": 0.005,
        "max_gross_exposure_fraction": 1,
    },
    "paper_fill_model": {
        "status": "ISOLATED_CANDIDATE_NOT_CONNECTED_TO_ACTIVE_EVALUATOR"
    },
    "paper_lifecycle_bridge": {
        "enabled": True,
        "activation_watermark_epoch": 1699999999,
        "market_data_max_age_seconds": 900,
    },
}


def paper_route():
    return {
        "family_id": "trend_breakout",
        "family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
        "paper_candidate_generation_authorized": True,
        "candidate_generation_authorized": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def candidate(candidate_id="candidate-1", candidate_time=1700000000):
    return {
        "schema": "hes_strategy_policy_v2_paper_candidate",
        "candidate_event_id": candidate_id,
        "event_id": candidate_id,
        "candidate_time": candidate_time,
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "direction": "LONG",
        "entry": "100",
        "stop_loss": "99",
        "take_profit": "105",
        "rr": 5.0,
        "preapproval_paper_eligible": True,
        "execution_enabled": False,
        "orders_placed": False,
        "decision_authority": False,
        "risk_gate_bypass": False,
        "strategy_family_id": "trend_breakout",
        "strategy_family_version": "hes-btcusdt-mtf-confirmed-breakout-v2.0.0",
        "gate_evidence": {
            "structure": {"status": "OBSERVED", "regime": "UPTREND"},
            "confirmation": {"state": "CONFIRMED_LONG"},
            "risk": {"state": "RISK_APPROVED"},
            "strategy_family_route": paper_route(),
        },
    }


def bar(open_time=1700000000, *, high="103", low="99.5", close="102"):
    return {
        "schema": "hes_global_candle_v1",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "open_time": open_time,
        "close_time": open_time + 900,
        "open": "100",
        "high": high,
        "low": low,
        "close": close,
        "volume": "10",
        "quote_volume": "1000",
        "closed": True,
    }


def setup(tmp_path, *, enabled=True, watermark=1699999999):
    config = dict(BASE_CONFIG)
    config["paper_lifecycle_bridge"] = {
        **BASE_CONFIG["paper_lifecycle_bridge"],
        "enabled": enabled,
        "activation_watermark_epoch": watermark,
    }
    config_path = tmp_path / "paper-risk.json"
    config_path.write_text(json.dumps(config))
    candidate_path = tmp_path / "candidates.jsonl"
    ledger_path = tmp_path / "paper_positions.jsonl"
    ledger_path.write_text("")
    return config_path, candidate_path, ledger_path


def write_candidates(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def observed(close_time):
    return datetime.fromtimestamp(close_time, timezone.utc)


def test_disabled_runtime_is_a_noop_and_does_not_create_ledger(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path, enabled=False)
    ledger_path.unlink()
    write_candidates(candidate_path, [candidate()])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "DISABLED"
    assert result.portfolio_check is None
    assert not ledger_path.exists()


def test_enabled_runtime_fills_only_at_the_immediate_next_closed_bar(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "TRACKING"
    assert result.processed_candidate_ids == ("candidate-1",)
    assert result.snapshot.status == "VERIFIED"
    assert len(result.snapshot.open_positions) == 1
    assert result.portfolio_check.name == "portfolio_exposure"
    assert result.portfolio_check.state == "FAIL"  # max-one-open-position capacity is full
    report = result.as_dict()
    assert report["entries_today"] == 1
    assert report["max_entries_per_utc_day"] == 3
    assert report["snapshot"]["realized_pnl"] == "0"
    assert "unrealized_pnl" in report["snapshot"]
    assert report["snapshot"]["open_positions"][0]["side"] == "LONG"
    assert report["snapshot"]["open_positions"][0]["entry_price"] == "100.0500"


def test_delayed_candidate_is_not_backfilled(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path, watermark=1699999099)
    write_candidates(candidate_path, [candidate(candidate_time=1699999100)])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.processed_candidate_ids == ()
    assert result.snapshot.status == "VERIFIED"
    assert result.snapshot.event_count == 0
    assert result.portfolio_check.state == "PASS"


def test_pre_activation_candidate_is_never_processed(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path, watermark=1700000000)
    write_candidates(candidate_path, [candidate(candidate_time=1700000000)])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.processed_candidate_ids == ()
    assert result.snapshot.event_count == 0
    assert result.portfolio_check.state == "PASS"


def test_open_position_is_resumed_after_restart_and_closed_once(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [
        candidate(),
        candidate("candidate-2", candidate_time=1700000900),
    ])
    first_bar = bar()
    first = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[first_bar],
        observed_at=observed(1700000900),
    )
    assert first.status == "TRACKING"

    second_bar = bar(1700000900, high="106", low="99.5", close="105")
    resumed = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[first_bar, second_bar],
        observed_at=observed(1700001800),
    )

    assert resumed.status == "PAPER_POSITION_CLOSED"
    assert resumed.processed_candidate_ids == ("candidate-1",)
    assert resumed.snapshot.open_positions == ()
    assert resumed.snapshot.event_count == 2

    # A second evaluator tick for the same candle must not enter candidate-2
    # after candidate-1's position has closed later within that candle.
    repeated = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[first_bar, second_bar],
        observed_at=observed(1700001800),
    )
    assert repeated.status == "BAR_CAPACITY_CONSUMED"
    assert repeated.processed_candidate_ids == ()
    assert repeated.snapshot.open_positions == ()
    assert repeated.snapshot.event_count == 2


def test_multiple_eligible_candidates_for_one_bar_block_without_arbitrary_selection(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate("candidate-a"), candidate("candidate-b")])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path,
        ledger_path=ledger_path,
        config_path=config_path,
        bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_RUNTIME_MULTIPLE_CANDIDATES_FOR_BAR",)
    assert result.processed_candidate_ids == ()
    assert result.snapshot.event_count == 0
    assert result.portfolio_check.state == "UNKNOWN"


def test_missing_or_corrupt_ledger_forces_unknown_portfolio_check(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    ledger_path.unlink()
    missing = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()], observed_at=observed(1700000900),
    )
    assert missing.status == "BLOCKED"
    assert missing.portfolio_check.state == "UNKNOWN"

    ledger_path.write_text('{"schema":"wrong","event_type":"PAPER_POSITION_OPENED","event_id":"bad"}\n')
    corrupt = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()], observed_at=observed(1700000900),
    )
    assert corrupt.status == "BLOCKED"
    assert corrupt.portfolio_check.state == "UNKNOWN"


def test_symlinked_ledger_is_rejected_without_touching_target(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    ledger_path.unlink()
    target = tmp_path / "outside.jsonl"
    target.write_text("")
    ledger_path.symlink_to(target)

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()], observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.portfolio_check.state == "UNKNOWN"
    assert target.read_text() == ""


def test_symlinked_candidate_journal_is_rejected(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    candidate_path.write_text("")
    candidate_path.unlink()
    target = tmp_path / "outside-candidates.jsonl"
    write_candidates(target, [candidate()])
    candidate_path.symlink_to(target)

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.portfolio_check.state == "UNKNOWN"
    assert target.read_text().count("\n") == 1


def test_missing_candidate_identity_for_open_ledger_position_blocks_risk(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    first = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()], observed_at=observed(1700000900),
    )
    assert first.status == "TRACKING"
    candidate_path.write_text("")

    resumed = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar(), bar(1700000900)],
        observed_at=observed(1700001800),
    )

    assert resumed.status == "BLOCKED"
    assert resumed.portfolio_check.state == "UNKNOWN"


def test_candidate_authority_or_riskgate_bypass_flags_are_rejected(tmp_path):
    for field in ("decision_authority", "risk_gate_bypass"):
        case_dir = tmp_path / field
        case_dir.mkdir()
        config_path, candidate_path, ledger_path = setup(case_dir)
        row = candidate()
        row[field] = True
        write_candidates(candidate_path, [row])

        result = run_paper_lifecycle_runtime(
            candidates_path=candidate_path, ledger_path=ledger_path,
            config_path=config_path, bars=[bar()],
            observed_at=observed(1700000900),
        )

        assert result.processed_candidate_ids == ()
        assert result.snapshot.event_count == 0
        assert result.portfolio_check.state == "PASS"


def test_three_paper_entries_per_utc_day_blocks_a_fourth_candidate(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    ledger = PaperPositionLedgerV1(ledger_path)
    for index, opened_epoch in enumerate((1699997300, 1699998200, 1699999100), start=1):
        opened_at = datetime.fromtimestamp(opened_epoch, timezone.utc).isoformat()
        closed_at = datetime.fromtimestamp(opened_epoch + 900, timezone.utc).isoformat()
        ledger.record_open(
            event_id=f"daily-open-{index}", position_id=f"daily-position-{index}",
            opened_at=opened_at, symbol="BTC_USDT", timeframe="15m", side="LONG",
            quantity="1", entry_price="100", stop_price="99", take_profit="105",
            source_event_id=f"daily-candidate-{index}",
        )
        ledger.record_close(
            event_id=f"daily-close-{index}", position_id=f"daily-position-{index}",
            closed_at=closed_at, exit_price="101", reason="TEST_DAILY_CAP",
        )
    write_candidates(candidate_path, [candidate()])

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "DAILY_CAP_REACHED"
    assert result.processed_candidate_ids == ()
    assert result.snapshot.status == "VERIFIED"
    assert result.snapshot.event_count == 6
    assert result.portfolio_check.state == "FAIL"
    assert "MAX_DAILY_PAPER_ENTRIES_REACHED" in result.portfolio_check.evidence_ref
    assert "daily_entries_utc=3" in result.portfolio_check.evidence_ref
    assert "daily_cap_utc=3" in result.portfolio_check.evidence_ref


def test_open_candidate_outside_bounded_journal_window_blocks_fail_closed(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    config = json.loads(config_path.read_text())
    config["paper_lifecycle_bridge"]["candidate_journal_read_limit"] = 1
    config_path.write_text(json.dumps(config))
    first_candidate = candidate()
    write_candidates(candidate_path, [first_candidate])
    first = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )
    assert first.status == "TRACKING"

    write_candidates(candidate_path, [
        first_candidate,
        candidate("candidate-2", candidate_time=1700000900),
    ])
    resumed = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar(), bar(1700000900)],
        observed_at=observed(1700001800),
    )
    assert resumed.status == "BLOCKED"
    assert resumed.portfolio_check.state == "UNKNOWN"


def test_stale_or_future_market_data_never_passes_portfolio_check(tmp_path):
    for observed_time in (1700003000, 1700000000):
        config_path, candidate_path, ledger_path = setup(tmp_path)
        result = run_paper_lifecycle_runtime(
            candidates_path=candidate_path, ledger_path=ledger_path,
            config_path=config_path, bars=[bar()],
            observed_at=observed(observed_time),
        )
        assert result.portfolio_check.state == "UNKNOWN"


def test_wall_clock_freshness_is_checked_independently_of_candle_observed_at(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    stale = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
        freshness_reference_at=observed(1700001801),
    )
    future = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
        freshness_reference_at=observed(1700000899),
    )
    assert stale.portfolio_check.state == "UNKNOWN"
    assert future.portfolio_check.state == "UNKNOWN"


def test_market_data_freshness_window_cannot_be_relaxed_above_900_seconds(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    config = json.loads(config_path.read_text())
    config["paper_lifecycle_bridge"]["market_data_max_age_seconds"] = 901
    config_path.write_text(json.dumps(config))

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.portfolio_check.state == "UNKNOWN"


def test_open_position_cap_cannot_be_configured_above_one(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    config = json.loads(config_path.read_text())
    config["portfolio_ledger"]["max_open_positions"] = 2
    config_path.write_text(json.dumps(config))

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.reason_codes == ("PAPER_RUNTIME_OPEN_POSITION_CAPACITY_INVALID",)
    assert result.portfolio_check.state == "UNKNOWN"

def test_daily_entry_cap_cannot_be_configured_above_three(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    config = json.loads(config_path.read_text())
    config["paper_lifecycle_bridge"]["max_entries_per_utc_day"] = 4
    config_path.write_text(json.dumps(config))

    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
    )

    assert result.status == "BLOCKED"
    assert result.portfolio_check.state == "UNKNOWN"


def test_missing_activation_watermark_is_fail_closed(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path, watermark=None)
    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()], observed_at=observed(1700000900),
    )
    assert result.status == "BLOCKED"
    assert result.portfolio_check.state == "UNKNOWN"


def test_active_evaluator_uses_existing_paths_and_wall_clock_freshness(monkeypatch):
    import scripts.run_strategy_policy_v2_forward_eval as evaluator

    captured = {}
    sentinel = object()

    def fake_runtime(**kwargs):
        captured.update(kwargs)
        return sentinel

    monkeypatch.setattr(evaluator, "run_paper_lifecycle_runtime", fake_runtime)
    bars = [bar()]
    result = evaluator.run_active_paper_lifecycle_runtime(
        bars=bars, observed_at=1700000900
    )

    assert result is sentinel
    assert captured["candidates_path"] == evaluator.CAND
    assert captured["ledger_path"] == evaluator.BASE / "paper_positions.jsonl"
    assert captured["config_path"] == evaluator.CODE_ROOT / "forward/paper_risk_context_v1.json"
    assert captured["bars"] is bars
    assert captured["observed_at"] == 1700000900
    assert captured["freshness_reference_at"].tzinfo is not None
    assert captured["freshness_reference_at"].utcoffset().total_seconds() == 0



def test_runtime_routes_paper_entry_and_exit_through_execution_core(tmp_path):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    adapter = PaperExecutionAdapter()

    opened = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900), execution_adapter=adapter,
    )
    assert opened.status == "TRACKING"
    assert len(adapter.receipts) == 1
    assert adapter.receipts[0].action == ExecutionAction.ENTER_LONG.value
    assert adapter.receipts[0].mode == "PAPER"

    exit_bar = bar(1700000900, high="106", low="99.5", close="105")
    closed = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar(), exit_bar],
        observed_at=observed(1700001800), execution_adapter=adapter,
    )
    assert closed.status == "PAPER_POSITION_CLOSED"
    assert len(adapter.receipts) == 2
    assert {receipt.action for receipt in adapter.receipts} == {
        ExecutionAction.ENTER_LONG.value, ExecutionAction.CLOSE_LONG.value,
    }
    assert closed.snapshot.open_positions == ()
    assert closed.snapshot.event_count == 2


def test_execution_core_rejection_prevents_paper_ledger_mutation(tmp_path):
    class RejectEntryAdapter(PaperExecutionAdapter):
        def submit(self, request):
            return ExecutionResult(request.request_id, False, "TEST_PAPER_VETO")

    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900),
        execution_adapter=RejectEntryAdapter(),
    )
    snapshot = PaperPositionLedgerV1(ledger_path).replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "102"},
        require_marks=True,
    )
    assert result.status == "BLOCKED"
    assert result.lifecycle_results[0].reason_codes == (
        "EXECUTION_CORE_REJECTED:TEST_PAPER_VETO",
    )
    assert snapshot.status == "VERIFIED"
    assert snapshot.event_count == 0
    assert snapshot.open_positions == ()


def test_execution_core_close_rejection_keeps_paper_position_open(tmp_path):
    class RejectCloseAdapter(PaperExecutionAdapter):
        def submit(self, request):
            if request.action in (
                ExecutionAction.CLOSE_LONG, ExecutionAction.CLOSE_SHORT,
            ):
                return ExecutionResult(request.request_id, False, "TEST_CLOSE_VETO")
            return super().submit(request)

    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    adapter = RejectCloseAdapter()
    opened = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900), execution_adapter=adapter,
    )
    assert opened.status == "TRACKING"
    exit_bar = bar(1700000900, high="106", low="99.5", close="105")
    blocked = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar(), exit_bar],
        observed_at=observed(1700001800), execution_adapter=adapter,
    )
    assert blocked.status == "BLOCKED"
    assert blocked.snapshot.status == "VERIFIED"
    assert len(blocked.snapshot.open_positions) == 1
    assert blocked.snapshot.event_count == 1
    assert blocked.lifecycle_results[0].reason_codes == (
        "EXECUTION_CORE_REJECTED:TEST_CLOSE_VETO",
    )



def test_execution_core_exception_fails_closed_before_paper_open(tmp_path):
    class BrokenAdapter(PaperExecutionAdapter):
        def submit(self, request):
            raise RuntimeError("internal detail must not escape")

    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    result = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900), execution_adapter=BrokenAdapter(),
    )
    snapshot = PaperPositionLedgerV1(ledger_path).replay(
        initial_equity="10000", mark_prices={"BTC_USDT": "102"},
        require_marks=True,
    )
    assert result.status == "BLOCKED"
    assert result.lifecycle_results[0].reason_codes == (
        "EXECUTION_CORE_ERROR:RuntimeError",
    )
    assert snapshot.status == "VERIFIED"
    assert snapshot.event_count == 0


def test_execution_core_close_does_not_report_closed_when_ledger_append_is_rejected(tmp_path, monkeypatch):
    config_path, candidate_path, ledger_path = setup(tmp_path)
    write_candidates(candidate_path, [candidate()])
    adapter = PaperExecutionAdapter()
    opened = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar()],
        observed_at=observed(1700000900), execution_adapter=adapter,
    )
    assert opened.status == "TRACKING"

    def reject_close_append(self, **kwargs):
        return False

    monkeypatch.setattr(PaperPositionLedgerV1, "record_close", reject_close_append)
    exit_bar = bar(1700000900, high="106", low="99.5", close="105")
    blocked = run_paper_lifecycle_runtime(
        candidates_path=candidate_path, ledger_path=ledger_path,
        config_path=config_path, bars=[bar(), exit_bar],
        observed_at=observed(1700001800), execution_adapter=adapter,
    )

    assert blocked.status == "BLOCKED"
    assert blocked.lifecycle_results[0].reason_codes == (
        "PAPER_CLOSE_EVENT_ALREADY_EXISTS",
    )
    assert blocked.snapshot.status == "VERIFIED"
    assert len(blocked.snapshot.open_positions) == 1
    assert blocked.snapshot.event_count == 1


def test_runtime_filters_candidates_without_explicit_family_paper_route_authority(tmp_path):
    mutations = (
        "missing_route",
        "paper_route_disabled",
        "live_candidate_authority",
        "family_mismatch",
        "version_mismatch",
    )
    for mutation in mutations:
        case_dir = tmp_path / mutation
        case_dir.mkdir()
        config_path, candidate_path, ledger_path = setup(case_dir)
        row = candidate(candidate_id="candidate-" + mutation)
        route = row["gate_evidence"]["strategy_family_route"]
        if mutation == "missing_route":
            row["gate_evidence"].pop("strategy_family_route")
        elif mutation == "paper_route_disabled":
            route["paper_candidate_generation_authorized"] = False
        elif mutation == "live_candidate_authority":
            route["candidate_generation_authorized"] = True
        elif mutation == "family_mismatch":
            route["family_id"] = "range_mean_reversion"
        elif mutation == "version_mismatch":
            route["family_version"] = "wrong-version"
        write_candidates(candidate_path, [row])

        result = run_paper_lifecycle_runtime(
            candidates_path=candidate_path,
            ledger_path=ledger_path,
            config_path=config_path,
            bars=[bar()],
            observed_at=observed(1700000900),
        )

        assert result.status == "VERIFIED"
        assert result.processed_candidate_ids == ()
        assert result.snapshot.status == "VERIFIED"
        assert result.snapshot.event_count == 0
        assert ledger_path.read_text(encoding="utf-8") == ""