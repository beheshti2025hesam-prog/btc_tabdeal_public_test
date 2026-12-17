"""Venue-neutral execution request contract.

The only concrete adapter is local-only PAPER admission. No venue transport,
live order submission, account mutation, or leverage mutation is implemented.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class ExecutionMode(str, Enum):
    DISABLED = "DISABLED"
    SHADOW = "SHADOW"
    PAPER = "PAPER"


class ExecutionAction(str, Enum):
    ENTER_LONG = "ENTER_LONG"
    ENTER_SHORT = "ENTER_SHORT"
    CLOSE_LONG = "CLOSE_LONG"
    CLOSE_SHORT = "CLOSE_SHORT"


@dataclass(frozen=True)
class ExecutionRequest:
    request_id: str
    action: ExecutionAction
    symbol: str
    price: float
    mode: ExecutionMode = ExecutionMode.DISABLED


@dataclass(frozen=True)
class ExecutionResult:
    request_id: str
    accepted: bool
    reason: str


class ExecutionAdapter(Protocol):
    """Execution boundary; only a local Paper adapter is implemented."""

    def submit(self, request: ExecutionRequest) -> ExecutionResult:
        """Accept or reject a request without defining venue mechanics."""
        ...
