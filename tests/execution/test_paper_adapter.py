import math

import pytest

from core.execution.contract import (
    ExecutionAction,
    ExecutionMode,
    ExecutionRequest,
)
from core.execution.order_state import OrderState
from core.execution.paper_adapter import PaperExecutionAdapter


def request(**changes):
    values = {
        "request_id": "paper-entry-1",
        "action": ExecutionAction.ENTER_LONG,
        "symbol": "BTC_USDT",
        "price": 100.25,
        "mode": ExecutionMode.PAPER,
    }
    values.update(changes)
    return ExecutionRequest(**values)


def test_paper_adapter_accepts_local_intent_without_venue_request():
    adapter = PaperExecutionAdapter()
    result = adapter.submit(request())
    assert result.accepted is True
    assert result.reason == "PAPER_ACCEPTED_NO_VENUE_REQUEST"
    receipt = adapter.receipt_for("paper-entry-1")
    assert receipt is not None
    assert receipt.action == "ENTER_LONG"
    assert receipt.symbol == "BTC_USDT"
    assert receipt.reference_price == 100.25
    assert receipt.mode == "PAPER"
    assert receipt.state == "ACCEPTED"
    assert len(receipt.request_sha256) == 64
    assert adapter.state_for("paper-entry-1") is OrderState.ACCEPTED


@pytest.mark.parametrize("mode", [ExecutionMode.DISABLED, ExecutionMode.SHADOW])
def test_paper_adapter_rejects_non_paper_modes(mode):
    result = PaperExecutionAdapter().submit(request(mode=mode))
    assert result.accepted is False
    assert result.reason == "PAPER_MODE_REQUIRED"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"request_id": ""}, "PAPER_REQUEST_ID_REQUIRED"),
        ({"symbol": ""}, "PAPER_SYMBOL_REQUIRED"),
        ({"price": 0}, "PAPER_REFERENCE_PRICE_INVALID"),
        ({"price": -1}, "PAPER_REFERENCE_PRICE_INVALID"),
        ({"price": float("nan")}, "PAPER_REFERENCE_PRICE_INVALID"),
        ({"price": float("inf")}, "PAPER_REFERENCE_PRICE_INVALID"),
        ({"price": True}, "PAPER_REFERENCE_PRICE_INVALID"),
        ({"price": 10 ** 10000}, "PAPER_REFERENCE_PRICE_INVALID"),
    ],
)
def test_paper_adapter_fails_closed_on_invalid_request_fields(changes, reason):
    result = PaperExecutionAdapter().submit(request(**changes))
    assert result.accepted is False
    assert result.reason == reason


@pytest.mark.parametrize(
    "action",
    [
        ExecutionAction.ENTER_LONG,
        ExecutionAction.ENTER_SHORT,
        ExecutionAction.CLOSE_LONG,
        ExecutionAction.CLOSE_SHORT,
    ],
)
def test_paper_adapter_supports_all_simulated_lifecycle_actions(action):
    result = PaperExecutionAdapter().submit(request(action=action))
    assert result.accepted is True


def test_exact_duplicate_is_an_idempotent_noop():
    adapter = PaperExecutionAdapter()
    value = request()
    first = adapter.submit(value)
    second = adapter.submit(value)
    assert first.accepted is True
    assert second.accepted is True
    assert second.reason == "PAPER_DUPLICATE_REPLAY_NOOP"
    assert len(adapter.receipts) == 1


def test_changed_payload_with_same_request_id_is_rejected():
    adapter = PaperExecutionAdapter()
    assert adapter.submit(request()).accepted is True
    result = adapter.submit(request(price=101.0))
    assert result.accepted is False
    assert result.reason == "IDEMPOTENCY_CONFLICT_DIFFERENT_REQUEST"


def test_adapter_has_no_network_or_exchange_write_surface():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(PaperExecutionAdapter))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert imported.isdisjoint({"requests", "httpx", "websocket", "aiohttp", "urllib"})
    source = inspect.getsource(PaperExecutionAdapter)
    for forbidden in ("place_order", "create_order", "set_leverage", "change_leverage"):
        assert forbidden not in source
