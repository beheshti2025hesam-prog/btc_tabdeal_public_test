import pytest
from core.execution.tabdeal_safety_plan import (
    CloseBlock, FullSymbolCloseRequest, RecoveryAction, SubmissionOutcome,
    plan_full_symbol_close, plan_submission_recovery,
)

@pytest.mark.parametrize(("outcome", "kwargs", "action", "retry"), [
    (SubmissionOutcome.NOT_SENT, {}, RecoveryAction.NONE, True),
    (SubmissionOutcome.ACCEPTED_WITH_ORDER_ID, {"exchange_order_id": "42"}, RecoveryAction.QUERY_ORDER_ID, False),
    (SubmissionOutcome.ACCEPTED_WITH_ORDER_ID, {}, RecoveryAction.HOLD_MANUAL_REVIEW, False),
    (SubmissionOutcome.REJECTED, {}, RecoveryAction.NONE, False),
    (SubmissionOutcome.AMBIGUOUS, {}, RecoveryAction.RECONCILE_ACCOUNT, False),
    (SubmissionOutcome.AMBIGUOUS, {"matching_order_or_trade_found": True}, RecoveryAction.RECONCILE_ACCOUNT, False),
    (SubmissionOutcome.AMBIGUOUS, {"complete_reconciliation": True}, RecoveryAction.HOLD_MANUAL_REVIEW, False),
])
def test_submission_recovery_is_fail_closed(outcome, kwargs, action, retry):
    result = plan_submission_recovery(outcome, **kwargs)
    assert result.action is action
    assert result.retry_permitted is retry

def valid_close_request(**overrides):
    values = dict(symbol="BTC_USDT", live_execution_enabled=True,
        position_mode_verified=True, position_snapshot_fresh=True,
        symbol_lock_held=True, all_open_orders_terminal=True,
        no_concurrent_submission=True, full_symbol_flatten_authorized=True,
        position_confirmed=True, requested_quantity=None)
    values.update(overrides)
    return FullSymbolCloseRequest(**values)

def test_full_symbol_close_returns_plan_only_not_execution():
    plan = plan_full_symbol_close(valid_close_request())
    assert plan.permitted is True
    assert plan.endpoint == "DELETE /fapi/v1/position"
    assert "no_request_sent" in plan.reason

@pytest.mark.parametrize(("override", "expected"), [
    ({"live_execution_enabled": False}, CloseBlock.LIVE_EXECUTION_DISABLED),
    ({"position_mode_verified": False}, CloseBlock.POSITION_MODE_UNVERIFIED),
    ({"position_snapshot_fresh": False}, CloseBlock.STALE_POSITION_SNAPSHOT),
    ({"symbol_lock_held": False}, CloseBlock.SYMBOL_LOCK_NOT_HELD),
    ({"all_open_orders_terminal": False}, CloseBlock.OPEN_ORDERS_NOT_TERMINAL),
    ({"no_concurrent_submission": False}, CloseBlock.CONCURRENT_SUBMISSION_POSSIBLE),
    ({"requested_quantity": "0.001"}, CloseBlock.PARTIAL_CLOSE_REQUESTED),
    ({"full_symbol_flatten_authorized": False}, CloseBlock.FULL_SYMBOL_FLATTEN_NOT_AUTHORIZED),
    ({"position_confirmed": False}, CloseBlock.POSITION_NOT_CONFIRMED),
    ({"symbol": "BTCUSDT"}, CloseBlock.POSITION_NOT_CONFIRMED),
])
def test_full_symbol_close_fails_closed(override, expected):
    plan = plan_full_symbol_close(valid_close_request(**override))
    assert plan.permitted is False
    assert plan.endpoint is None
    assert plan.block is expected

def test_negative_reconciliation_does_not_authorize_ambiguous_retry():
    result = plan_submission_recovery(SubmissionOutcome.AMBIGUOUS,
        complete_reconciliation=True, matching_order_or_trade_found=False)
    assert result.retry_permitted is False
    assert result.action is RecoveryAction.HOLD_MANUAL_REVIEW
