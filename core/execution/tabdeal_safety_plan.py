"""Fail-closed Tabdeal execution safety planning; no network or order writes."""
from dataclasses import dataclass
from enum import Enum

class SubmissionOutcome(str, Enum):
    NOT_SENT = "NOT_SENT"
    ACCEPTED_WITH_ORDER_ID = "ACCEPTED_WITH_ORDER_ID"
    REJECTED = "REJECTED"
    AMBIGUOUS = "AMBIGUOUS"

class RecoveryAction(str, Enum):
    NONE = "NONE"
    QUERY_ORDER_ID = "QUERY_ORDER_ID"
    RECONCILE_ACCOUNT = "RECONCILE_ACCOUNT"
    HOLD_MANUAL_REVIEW = "HOLD_MANUAL_REVIEW"

@dataclass(frozen=True)
class SubmissionRecovery:
    action: RecoveryAction
    retry_permitted: bool
    reason: str

def plan_submission_recovery(outcome: SubmissionOutcome, *,
    exchange_order_id: str | None = None,
    complete_reconciliation: bool = False,
    matching_order_or_trade_found: bool = False) -> SubmissionRecovery:
    """Never auto-retry an ambiguous create; client-id recovery is unproven."""
    if outcome is SubmissionOutcome.NOT_SENT:
        return SubmissionRecovery(RecoveryAction.NONE, True, "request_proven_not_transmitted")
    if outcome is SubmissionOutcome.ACCEPTED_WITH_ORDER_ID:
        if not exchange_order_id:
            return SubmissionRecovery(RecoveryAction.HOLD_MANUAL_REVIEW, False,
                                      "accepted_response_without_exchange_order_id")
        return SubmissionRecovery(RecoveryAction.QUERY_ORDER_ID, False,
                                  "query_by_exchange_order_id_only")
    if outcome is SubmissionOutcome.REJECTED:
        return SubmissionRecovery(RecoveryAction.NONE, False, "explicit_exchange_rejection")
    if matching_order_or_trade_found:
        return SubmissionRecovery(RecoveryAction.RECONCILE_ACCOUNT, False,
                                  "matching_order_or_trade_found_adopt_existing_execution")
    if complete_reconciliation:
        return SubmissionRecovery(RecoveryAction.HOLD_MANUAL_REVIEW, False,
                                  "absence_is_not_a_proven_idempotency_guarantee")
    return SubmissionRecovery(RecoveryAction.RECONCILE_ACCOUNT, False,
                              "ambiguous_submission_requires_reconciliation_no_retry")

class CloseBlock(str, Enum):
    NONE = "NONE"
    LIVE_EXECUTION_DISABLED = "LIVE_EXECUTION_DISABLED"
    POSITION_MODE_UNVERIFIED = "POSITION_MODE_UNVERIFIED"
    STALE_POSITION_SNAPSHOT = "STALE_POSITION_SNAPSHOT"
    SYMBOL_LOCK_NOT_HELD = "SYMBOL_LOCK_NOT_HELD"
    OPEN_ORDERS_NOT_TERMINAL = "OPEN_ORDERS_NOT_TERMINAL"
    CONCURRENT_SUBMISSION_POSSIBLE = "CONCURRENT_SUBMISSION_POSSIBLE"
    PARTIAL_CLOSE_REQUESTED = "PARTIAL_CLOSE_REQUESTED"
    FULL_SYMBOL_FLATTEN_NOT_AUTHORIZED = "FULL_SYMBOL_FLATTEN_NOT_AUTHORIZED"
    POSITION_NOT_CONFIRMED = "POSITION_NOT_CONFIRMED"

@dataclass(frozen=True)
class FullSymbolCloseRequest:
    symbol: str
    live_execution_enabled: bool
    position_mode_verified: bool
    position_snapshot_fresh: bool
    symbol_lock_held: bool
    all_open_orders_terminal: bool
    no_concurrent_submission: bool
    full_symbol_flatten_authorized: bool
    position_confirmed: bool
    requested_quantity: str | None = None

@dataclass(frozen=True)
class ClosePlan:
    permitted: bool
    endpoint: str | None
    block: CloseBlock
    reason: str

def plan_full_symbol_close(request: FullSymbolCloseRequest) -> ClosePlan:
    """Gate the whole-symbol close endpoint; this function never submits it."""
    checks = (
        (request.live_execution_enabled, CloseBlock.LIVE_EXECUTION_DISABLED, "live_execution_is_disabled"),
        (request.position_mode_verified, CloseBlock.POSITION_MODE_UNVERIFIED, "position_mode_must_be_verified"),
        (request.position_snapshot_fresh, CloseBlock.STALE_POSITION_SNAPSHOT, "fresh_position_snapshot_required"),
        (request.symbol_lock_held, CloseBlock.SYMBOL_LOCK_NOT_HELD, "exclusive_symbol_lock_required"),
        (request.all_open_orders_terminal, CloseBlock.OPEN_ORDERS_NOT_TERMINAL, "all_symbol_orders_must_be_terminal"),
        (request.no_concurrent_submission, CloseBlock.CONCURRENT_SUBMISSION_POSSIBLE, "concurrent_symbol_submission_must_be_excluded"),
        (request.requested_quantity is None, CloseBlock.PARTIAL_CLOSE_REQUESTED, "endpoint_is_full_symbol_close_not_partial_reduce_only"),
        (request.full_symbol_flatten_authorized, CloseBlock.FULL_SYMBOL_FLATTEN_NOT_AUTHORIZED, "explicit_full_symbol_flatten_authorization_required"),
        (request.position_confirmed, CloseBlock.POSITION_NOT_CONFIRMED, "position_must_be_confirmed_by_fresh_account_state"),
    )
    for passed, block, reason in checks:
        if not passed:
            return ClosePlan(False, None, block, reason)
    if not request.symbol or request.symbol != "BTC_USDT":
        return ClosePlan(False, None, CloseBlock.POSITION_NOT_CONFIRMED,
                         "symbol_not_in_verified_tabdeal_preflight_scope")
    return ClosePlan(True, "DELETE /fapi/v1/position", CloseBlock.NONE,
                     "plan_only_all_preconditions_passed_no_request_sent")
