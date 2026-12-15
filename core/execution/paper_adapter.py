"""Local-only Paper adapter for the existing venue-neutral execution port."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import math
from threading import RLock

from .contract import (
    ExecutionAction,
    ExecutionMode,
    ExecutionRequest,
    ExecutionResult,
)
from .idempotency import IdempotencyKey, IdempotencyRegistry
from .order_state import OrderEvent, OrderState, OrderStateMachine


@dataclass(frozen=True)
class PaperExecutionReceipt:
    """In-memory receipt for a Paper intent; never an exchange order receipt."""

    request_id: str
    action: str
    symbol: str
    reference_price: float
    mode: str
    state: str
    request_sha256: str
    reason: str


class PaperExecutionAdapter:
    """Accept PAPER requests locally, without network or capital side effects.

    Actual simulated fills, sizing, fees, risk checks, and durable lifecycle
    events remain owned by PaperNextBarFillEngineV1 and PaperPositionLedgerV1.
    This adapter is only the existing execution-core admission boundary.
    """

    _ALLOWED_ACTIONS = frozenset(ExecutionAction)

    def __init__(self) -> None:
        self._idempotency = IdempotencyRegistry()
        self._fingerprints: dict[str, str] = {}
        self._receipts: dict[str, PaperExecutionReceipt] = {}
        self._states: dict[str, OrderStateMachine] = {}
        self._lock = RLock()

    @staticmethod
    def _reason(request: ExecutionRequest) -> str | None:
        if request.mode is not ExecutionMode.PAPER:
            return "PAPER_MODE_REQUIRED"
        if request.action not in PaperExecutionAdapter._ALLOWED_ACTIONS:
            return "PAPER_ACTION_UNSUPPORTED"
        if not isinstance(request.request_id, str) or not request.request_id.strip():
            return "PAPER_REQUEST_ID_REQUIRED"
        if not isinstance(request.symbol, str) or not request.symbol.strip():
            return "PAPER_SYMBOL_REQUIRED"
        if isinstance(request.price, bool) or not isinstance(request.price, (int, float)):
            return "PAPER_REFERENCE_PRICE_INVALID"
        try:
            price = float(request.price)
        except (OverflowError, TypeError, ValueError):
            return "PAPER_REFERENCE_PRICE_INVALID"
        if not math.isfinite(price) or price <= 0:
            return "PAPER_REFERENCE_PRICE_INVALID"
        return None

    @staticmethod
    def _fingerprint(request: ExecutionRequest) -> str:
        payload = {
            "request_id": request.request_id,
            "action": request.action.value,
            "symbol": request.symbol,
            "price": format(float(request.price), ".17g"),
            "mode": request.mode.value,
        }
        canonical = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")
        return sha256(canonical).hexdigest()

    def submit(self, request: ExecutionRequest) -> ExecutionResult:
        """Register a Paper intent; never contacts an exchange."""
        if not isinstance(request, ExecutionRequest):
            raise TypeError("paper_adapter_requires_execution_request")
        reason = self._reason(request)
        if reason:
            return ExecutionResult(request.request_id, False, reason)

        fingerprint = self._fingerprint(request)
        with self._lock:
            previous = self._fingerprints.get(request.request_id)
            if previous is not None:
                if previous != fingerprint:
                    return ExecutionResult(
                        request.request_id, False,
                        "IDEMPOTENCY_CONFLICT_DIFFERENT_REQUEST",
                    )
                return ExecutionResult(
                    request.request_id, True, "PAPER_DUPLICATE_REPLAY_NOOP"
                )

            machine = OrderStateMachine()
            machine = machine.transition(OrderEvent.SUBMIT)
            machine = machine.transition(OrderEvent.ACCEPT)
            reason = "PAPER_ACCEPTED_NO_VENUE_REQUEST"
            self._idempotency.register(
                IdempotencyKey(request.request_id), accepted=True, reason=reason
            )
            self._fingerprints[request.request_id] = fingerprint
            self._states[request.request_id] = machine
            self._receipts[request.request_id] = PaperExecutionReceipt(
                request_id=request.request_id,
                action=request.action.value,
                symbol=request.symbol,
                reference_price=float(request.price),
                mode=request.mode.value,
                state=machine.state.value,
                request_sha256=fingerprint,
                reason=reason,
            )
            return ExecutionResult(request.request_id, True, reason)

    def receipt_for(self, request_id: str) -> PaperExecutionReceipt | None:
        with self._lock:
            return self._receipts.get(request_id)

    def state_for(self, request_id: str) -> OrderState | None:
        with self._lock:
            machine = self._states.get(request_id)
            return machine.state if machine is not None else None

    @property
    def receipts(self) -> tuple[PaperExecutionReceipt, ...]:
        with self._lock:
            return tuple(self._receipts.values())
