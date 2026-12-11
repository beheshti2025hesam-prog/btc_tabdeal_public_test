"""Deterministic capital/risk boundary.

Signal-only safety layer. It can veto a strategy decision, but it never
executes orders, sizes positions, sets leverage, or mutates capital.
"""
from dataclasses import dataclass
from enum import Enum
from decimal import Decimal

from core.risk.decimal_math import as_finite_decimal
from core.strategy.baseline import BaselineDecision


class RiskDecision(str, Enum):
    ALLOW_SIGNAL = "ALLOW_SIGNAL"
    VETO = "VETO"


@dataclass(frozen=True)
class RiskInput:
    decision: BaselineDecision
    equity: float
    risk_fraction: float = 0.01
    max_drawdown_fraction: float = 0.20
    current_drawdown_fraction: float = 0.0
    leverage: float = 1.0


class RiskPolicy:
    """Conservative pre-execution veto policy."""

    def evaluate(self, data: RiskInput) -> RiskDecision:
        if not isinstance(data, RiskInput):
            return RiskDecision.VETO
        if not isinstance(data.decision, BaselineDecision):
            return RiskDecision.VETO
        if data.decision is BaselineDecision.NO_TRADE:
            return RiskDecision.VETO
        if data.decision not in (BaselineDecision.LONG, BaselineDecision.SHORT):
            return RiskDecision.VETO

        raw_values = (
            data.equity,
            data.risk_fraction,
            data.max_drawdown_fraction,
            data.current_drawdown_fraction,
            data.leverage,
        )
        # Shared parser rejects bool, unsupported types, NaN and infinities.
        try:
            equity, risk_fraction, max_drawdown, current_drawdown, leverage = (
                as_finite_decimal(value) for value in raw_values
            )
        except ValueError:
            return RiskDecision.VETO

        if equity <= 0:
            return RiskDecision.VETO
        if not Decimal("0") < risk_fraction <= Decimal("0.02"):
            return RiskDecision.VETO
        if not Decimal("0") < max_drawdown < Decimal("1"):
            return RiskDecision.VETO
        if not Decimal("0") <= current_drawdown < Decimal("1"):
            return RiskDecision.VETO
        if current_drawdown >= max_drawdown:
            return RiskDecision.VETO
        if leverage != Decimal("1"):
            return RiskDecision.VETO

        return RiskDecision.ALLOW_SIGNAL