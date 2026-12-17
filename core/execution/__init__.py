"""Execution safety contracts and local-only Paper admission.

No venue connection, live order submission, capital mutation, or leverage
mutation is implemented by this package.
"""

from .idempotency import IdempotencyKey, IdempotencyRecord, IdempotencyRegistry

__all__ = [
    "IdempotencyKey",
    "IdempotencyRecord",
    "IdempotencyRegistry",
]

from .order_state import OrderEvent, OrderState, OrderStateMachine

__all__ += ["OrderEvent", "OrderState", "OrderStateMachine"]


from .contract import (
    ExecutionAction, ExecutionAdapter, ExecutionMode, ExecutionRequest,
    ExecutionResult,
)
from .paper_adapter import PaperExecutionAdapter, PaperExecutionReceipt

__all__ += [
    "ExecutionAction", "ExecutionAdapter", "ExecutionMode", "ExecutionRequest",
    "ExecutionResult", "PaperExecutionAdapter", "PaperExecutionReceipt",
]
