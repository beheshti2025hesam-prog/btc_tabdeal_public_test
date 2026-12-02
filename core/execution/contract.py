"""Execution-free port contract for a future execution layer.

The contract is deliberately transport- and venue-agnostic. Implementations
must remain behind explicit safety controls and are not provided here.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Protocol


class ExecutionMode(str, Enum):
    DISABLED = "DISABLED"
    SHADOW = "SHADOW"
    PAPER = "PAPER"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_MARKET = "STOP_MARKET"
    STOP_LIMIT = "STOP_LIMIT"
    TAKE_PROFIT_MARKET = "TAKE_PROFIT_MARKET"
    TAKE_PROFIT_LIMIT = "TAKE_PROFIT_LIMIT"
    TRAILING_STOP_MARKET = "TRAILING_STOP_MARKET"


class TimeInForce(str, Enum):
    GTC = "GTC"
    IOC = "IOC"
    FOK = "FOK"
    POST_ONLY = "POST_ONLY"


class PositionMode(str, Enum):
    ONE_WAY = "ONE_WAY"
    HEDGE = "HEDGE"
    NETTING = "NETTING"


class MarginMode(str, Enum):
    CROSS = "CROSS"
    ISOLATED = "ISOLATED"
    PORTFOLIO = "PORTFOLIO"


class PositionEffect(str, Enum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"


class PositionSide(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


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
class OrderIntent:
    """Universal, immutable order intent; it is data, never an exchange call."""

    request_id: str
    client_order_id: str
    venue: str
    product: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    position_effect: PositionEffect
    position_side: PositionSide
    risk_decision_id: str
    account_snapshot_id: str
    time_in_force: TimeInForce = TimeInForce.GTC
    price: Decimal | None = None
    trigger_price: Decimal | None = None
    leverage: int | None = None
    position_mode: PositionMode | None = None
    margin_mode: MarginMode | None = None
    reduce_only: bool | None = None
    max_loss_budget: Decimal | None = None
    working_type: str | None = None
    strategy_id: str | None = None
    decision_id: str | None = None
    created_at_utc: str | None = None
    mode: ExecutionMode = ExecutionMode.DISABLED

    def __post_init__(self) -> None:
        for field in (
            "request_id", "client_order_id", "venue", "product", "symbol",
            "risk_decision_id", "account_snapshot_id",
        ):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"required_order_intent_field:{field}")
        enum_fields = (
            ("side", OrderSide), ("order_type", OrderType),
            ("position_effect", PositionEffect), ("position_side", PositionSide),
            ("time_in_force", TimeInForce), ("mode", ExecutionMode),
        )
        for field, expected_type in enum_fields:
            if not isinstance(getattr(self, field), expected_type):
                raise ValueError(f"invalid_order_intent_enum:{field}")
        for field, expected_type in (("position_mode", PositionMode), ("margin_mode", MarginMode)):
            value = getattr(self, field)
            if value is not None and not isinstance(value, expected_type):
                raise ValueError(f"invalid_order_intent_enum:{field}")
        if not isinstance(self.quantity, Decimal) or not self.quantity.is_finite() or self.quantity <= 0:
            raise ValueError("order_quantity_must_be_positive_decimal")
        if self.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT, OrderType.TAKE_PROFIT_LIMIT):
            if not isinstance(self.price, Decimal) or not self.price.is_finite() or self.price <= 0:
                raise ValueError("limit_order_requires_positive_decimal_price")
        elif self.price is not None and self.order_type in (OrderType.MARKET, OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET, OrderType.TRAILING_STOP_MARKET):
            raise ValueError("market_order_must_not_set_limit_price")
        conditional_types = (
            OrderType.STOP_MARKET, OrderType.STOP_LIMIT,
            OrderType.TAKE_PROFIT_MARKET, OrderType.TAKE_PROFIT_LIMIT,
            OrderType.TRAILING_STOP_MARKET,
        )
        if self.order_type in conditional_types:
            if not isinstance(self.trigger_price, Decimal) or not self.trigger_price.is_finite() or self.trigger_price <= 0:
                raise ValueError("conditional_order_requires_positive_decimal_trigger_price")
        elif self.trigger_price is not None:
            raise ValueError("non_conditional_order_must_not_set_trigger_price")
        if self.max_loss_budget is not None and (
            not isinstance(self.max_loss_budget, Decimal)
            or not self.max_loss_budget.is_finite()
            or self.max_loss_budget <= 0
        ):
            raise ValueError("max_loss_budget_must_be_positive_decimal")
        if self.working_type is not None and (not isinstance(self.working_type, str) or not self.working_type.strip()):
            raise ValueError("working_type_must_be_nonempty_string")
        if self.leverage is not None and (type(self.leverage) is not int or self.leverage < 1):
            raise ValueError("order_leverage_must_be_positive_integer")
        if self.reduce_only is not None and type(self.reduce_only) is not bool:
            raise ValueError("reduce_only_must_be_boolean_or_unknown")


@dataclass(frozen=True)
class ExecutionResult:
    request_id: str
    accepted: bool
    reason: str


class ExecutionAdapter(Protocol):
    """Legacy minimal port; no concrete venue implementation is included."""

    def submit(self, request: ExecutionRequest) -> ExecutionResult:
        """Accept or reject a request without defining venue mechanics."""
        ...


class OrderIntentAdapter(Protocol):
    """Future adapter boundary for the universal OrderIntent contract.

    Implementations must remain behind the venue contract, Risk Gate,
    idempotency, reconciliation, and explicit owner authorization. No live
    implementation is included in this repository surface.
    """

    def validate(self, intent: OrderIntent) -> ExecutionResult:
        """Validate/preflight only; this method must not send an order."""
        ...
