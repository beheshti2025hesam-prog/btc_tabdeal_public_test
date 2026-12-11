"""Shared numerical contract for the minimum risk/reward boundary.

The 1e-12 allowance handles only binary-float representation noise already
accepted by the candidate geometry builder; it is not a policy reduction.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

MINIMUM_RISK_REWARD = Decimal("3.0")
RR_BOUNDARY_TOLERANCE = Decimal("1e-12")


def risk_reward_meets_minimum(value: Any) -> bool:
    """Apply the shared 3R floor with a narrow float-representation tolerance."""
    if isinstance(value, bool):
        return False
    try:
        ratio = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return False
    if not ratio.is_finite() or ratio < 0:
        return False
    return ratio + RR_BOUNDARY_TOLERANCE >= MINIMUM_RISK_REWARD
