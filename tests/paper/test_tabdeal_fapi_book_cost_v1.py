import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.paper.tabdeal_fapi_book_cost_v1 import (
    BookCostError, estimate_book_cost, fetch_live_book_cost,
    apply_book_cost_floor_to_futures_config,
)

NOW = datetime(2026, 11, 4, 18, 0, tzinfo=timezone.utc)


def book():
    return {
        "lastUpdateId": 123456,
        "E": 0,
        "bids": [["99", "10"], ["98", "10"]],
        "asks": [["101", "10"], ["102", "10"]],
    }


def estimate(payload=None, **kwargs):
    return estimate_book_cost(payload or book(), quote_notional_usdt="100",
                              received_at=NOW, now=NOW, **kwargs)


def test_book_cost_uses_public_venue_depth_for_execution_cost_only():
    result = estimate()
    assert result.status == "ESTIMATED_READ_ONLY_SNAPSHOT"
    assert result.purpose == "EXECUTION_COST_ONLY_NOT_STRATEGY_DATA"
    assert result.symbol == "BTC_USDT"
    assert Decimal(result.spread_bps) > 0
    assert Decimal(result.buy.slippage_bps_from_mid) > 0
    assert Decimal(result.sell.slippage_bps_from_mid) > 0
    assert Decimal(result.buy.stress_slippage_bps_per_side) >= 5
    assert Decimal(result.fee_stress_bps_per_side) == 11
    assert result.opaque_last_update_id == "123456"
    assert result.execution_enabled is False
    assert result.orders_placed is False


def test_opaque_last_update_id_is_never_used_as_a_sequence_capability():
    payload = book()
    payload["lastUpdateId"] = 1
    a = estimate(payload)
    payload["lastUpdateId"] = 999999999999
    b = estimate(payload)
    assert a.status == b.status == "ESTIMATED_READ_ONLY_SNAPSHOT"


@pytest.mark.parametrize("age", [-1, 2001, 5000])
def test_stale_or_future_snapshot_fails_closed(age):
    with pytest.raises(BookCostError, match="BOOK_SNAPSHOT_STALE_OR_FUTURE"):
        estimate_book_cost(book(), quote_notional_usdt="100", received_at=NOW,
                           now=NOW + timedelta(milliseconds=age))


def test_wrong_symbol_scope_rejected():
    with pytest.raises(BookCostError, match="SYMBOL_SCOPE"):
        estimate(symbol="BTCUSDT")


def test_crossed_book_rejected():
    payload = book()
    payload["asks"][0][0] = "98"
    with pytest.raises(BookCostError, match="CROSSED_OR_LOCKED"):
        estimate(payload)


def test_unsorted_or_duplicate_levels_rejected():
    payload = book()
    payload["bids"] = [["98", "1"], ["99", "1"]]
    with pytest.raises(BookCostError, match="PRICE_ORDER_INVALID"):
        estimate(payload)
    payload = book()
    payload["asks"] = [["101", "1"], ["101", "2"]]
    with pytest.raises(BookCostError, match="DUPLICATE_PRICE_LEVEL"):
        estimate(payload)


def test_insufficient_depth_rejected():
    payload = {"lastUpdateId": 1, "bids": [["99", "0.0001"]], "asks": [["101", "0.0001"]]}
    with pytest.raises(BookCostError, match="INSUFFICIENT_VISIBLE_BOOK_DEPTH"):
        estimate(payload)


def test_nonfinite_or_boolean_level_rejected():
    payload = book()
    payload["bids"][0][1] = True
    with pytest.raises(BookCostError, match="QUANTITY_INVALID"):
        estimate(payload)


def test_missing_opaque_id_does_not_silently_default():
    payload = book()
    payload.pop("lastUpdateId")
    with pytest.raises(BookCostError, match="UPDATE_ID_MISSING"):
        estimate(payload)


def test_live_fetch_is_get_only_and_exact_symbol():
    calls = []
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return json.dumps(book()).encode()
    def opener(request, timeout):
        calls.append((request, timeout))
        return Response()
    result = fetch_live_book_cost(quote_notional_usdt="100", opener=opener,
                                  clock=lambda: NOW)
    request, timeout = calls[0]
    assert request.get_method() == "GET"
    assert "symbol=BTC_USDT" in request.full_url
    assert "limit=100" in request.full_url
    assert timeout == 5.0
    assert result.orders_placed is False


def test_book_cost_snapshot_raises_simulator_slippage_floor_without_enabling_execution():
    from core.paper.futures_simulator_v1 import FuturesSimulatorConfig
    payload = {
        "lastUpdateId": 2,
        "bids": [["99", "0.001"], ["90", "10"]],
        "asks": [["101", "0.001"], ["110", "10"]],
    }
    snapshot = estimate_book_cost(payload, quote_notional_usdt="100",
                                  received_at=NOW, now=NOW)
    cfg = apply_book_cost_floor_to_futures_config(FuturesSimulatorConfig(), snapshot, now=NOW)
    assert cfg.slippage_per_side > Decimal("0.0005")
    assert cfg.execution_enabled is False
    assert cfg.orders_placed is False


def test_book_cost_config_integration_rejects_stale_snapshot():
    from core.paper.futures_simulator_v1 import FuturesSimulatorConfig
    snapshot = estimate()
    with pytest.raises(BookCostError, match="BOOK_SNAPSHOT_STALE_OR_FUTURE"):
        apply_book_cost_floor_to_futures_config(
            FuturesSimulatorConfig(), snapshot, now=NOW + timedelta(milliseconds=2001))


def test_book_cost_does_not_clear_funding_or_liquidation_contract_gate():
    from core.paper.derivatives_contract_gate_v1 import ContractEvidence
    from core.paper.futures_simulator_v1 import FuturesSimulatorConfig, run_futures_simulation
    snapshot = estimate()
    cfg = apply_book_cost_floor_to_futures_config(FuturesSimulatorConfig(), snapshot, now=NOW)
    result = run_futures_simulation([], [], ContractEvidence("tabdeal", "BTC_USDT"), cfg)
    assert result.closed_trades == 0
    assert result.execution_enabled is False
    assert result.orders_placed is False
    assert any("FUNDING" in reason for reason in result.blocked_reasons)
    assert any("MARK_PRICE" in reason for reason in result.blocked_reasons)
