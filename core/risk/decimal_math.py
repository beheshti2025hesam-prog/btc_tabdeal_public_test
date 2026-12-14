"""Shared finite-decimal arithmetic for price geometry and risk ratios.

This module is deliberately small and dependency-free. Callers retain their
own policy thresholds and reason codes; this module only standardizes numeric
parsing and high-precision ratio comparisons.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext
from math import inf, isfinite, nextafter
from typing import Any


def as_finite_decimal(value: Any, *, allow_string: bool = False) -> Decimal:
    """Convert a supported numeric value without accepting bool or non-finite data."""
    if isinstance(value, bool):
        raise ValueError("BOOLEAN_IS_NOT_NUMERIC")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, (int, float)):
        try:
            result = Decimal(str(value))
        except (InvalidOperation, ValueError, OverflowError) as exc:
            raise ValueError("INVALID_NUMERIC_VALUE") from exc
    elif allow_string and isinstance(value, str) and value.strip():
        try:
            result = Decimal(value.strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("INVALID_NUMERIC_VALUE") from exc
    else:
        raise ValueError("UNSUPPORTED_NUMERIC_TYPE")
    if not result.is_finite():
        raise ValueError("NON_FINITE_NUMERIC_VALUE")
    return result


def decimal_ratio(numerator: Any, denominator: Any) -> Decimal:
    """Return a high-precision ratio; denominator must be strictly positive."""
    n = as_finite_decimal(numerator, allow_string=True)
    d = as_finite_decimal(denominator, allow_string=True)
    if d <= 0:
        raise ValueError("NON_POSITIVE_DENOMINATOR")
    with localcontext() as ctx:
        ctx.prec = 80
        return n / d


def ratio_meets_minimum(numerator: Any, denominator: Any, minimum: Any) -> bool:
    """Compare a ratio with its policy floor without division-rounding at the boundary."""
    n = as_finite_decimal(numerator, allow_string=True)
    d = as_finite_decimal(denominator, allow_string=True)
    floor = as_finite_decimal(minimum, allow_string=True)
    if d <= 0:
        raise ValueError("NON_POSITIVE_DENOMINATOR")
    # Multiplication is exact when the context can hold the full coefficient
    # product. This avoids a repeating/rounded quotient turning a just-below
    # threshold value into an apparent equality.
    with localcontext() as ctx:
        ctx.prec = max(80, len(d.as_tuple().digits) + len(floor.as_tuple().digits) + 2)
        return n >= d * floor


def ratio_meets_minimum_with_tolerance(
    numerator: Any, denominator: Any, minimum: Any, tolerance: Any
) -> bool:
    """Compare a ratio floor with an explicit, caller-authorized representation tolerance.

    Tolerance is expressed in R units (not price units). Callers should use a
    non-zero value only when the source geometry crossed a binary-float boundary.
    """
    n = as_finite_decimal(numerator, allow_string=True)
    d = as_finite_decimal(denominator, allow_string=True)
    floor = as_finite_decimal(minimum, allow_string=True)
    tol = as_finite_decimal(tolerance, allow_string=True)
    if d <= 0:
        raise ValueError("NON_POSITIVE_DENOMINATOR")
    if tol < 0:
        raise ValueError("NEGATIVE_RATIO_TOLERANCE")
    with localcontext() as ctx:
        ctx.prec = max(
            80,
            len(n.as_tuple().digits) + 2,
            len(d.as_tuple().digits) + len(tol.as_tuple().digits) + 2,
            len(d.as_tuple().digits) + len(floor.as_tuple().digits) + 2,
        )
        return n + d * tol >= d * floor

def normalize_serialized_rr_geometry(
    direction: str,
    entry: Any,
    stop_loss: Any,
    take_profit: Any,
    minimum_rr: Any,
    *,
    max_target_steps: int = 8,
) -> tuple[float, float, float, float]:
    """Return float prices whose serialized Decimal geometry meets the exact RR floor.

    Candidate generators may calculate intended 3R prices with floats. This helper
    validates the exact decimal strings downstream consumers will read and moves
    only the target outward by at most ``max_target_steps`` ULPs. It never relaxes
    the requested ratio and fails closed for invalid or materially sub-floor geometry.
    """
    if type(max_target_steps) is not int or not 0 <= max_target_steps <= 64:
        raise ValueError("INVALID_TARGET_ADJUSTMENT_LIMIT")
    entry_d = as_finite_decimal(entry, allow_string=True)
    stop_d = as_finite_decimal(stop_loss, allow_string=True)
    target_d = as_finite_decimal(take_profit, allow_string=True)
    minimum_d = as_finite_decimal(minimum_rr, allow_string=True)
    if min(entry_d, stop_d, target_d) <= 0 or minimum_d <= 0:
        raise ValueError("NON_POSITIVE_RISK_GEOMETRY")
    if direction == "LONG":
        if not stop_d < entry_d < target_d:
            raise ValueError("INVALID_LONG_RISK_GEOMETRY")
        outward = inf
    elif direction == "SHORT":
        if not target_d < entry_d < stop_d:
            raise ValueError("INVALID_SHORT_RISK_GEOMETRY")
        outward = -inf
    else:
        raise ValueError("INVALID_RISK_GEOMETRY_DIRECTION")

    entry_f, stop_f, target_f = float(entry_d), float(stop_d), float(target_d)
    if not all(isfinite(value) and value > 0 for value in (entry_f, stop_f, target_f)):
        raise ValueError("NON_FINITE_SERIALIZED_RISK_GEOMETRY")
    entry_s = as_finite_decimal(entry_f, allow_string=True)
    stop_s = as_finite_decimal(stop_f, allow_string=True)
    target_s = as_finite_decimal(target_f, allow_string=True)
    if direction == "LONG" and not stop_s < entry_s < target_s:
        raise ValueError("INVALID_SERIALIZED_LONG_RISK_GEOMETRY")
    if direction == "SHORT" and not target_s < entry_s < stop_s:
        raise ValueError("INVALID_SERIALIZED_SHORT_RISK_GEOMETRY")
    risk = abs(entry_s - stop_s)
    if risk <= 0:
        raise ValueError("NON_POSITIVE_SERIALIZED_RISK")

    for step in range(max_target_steps + 1):
        reward = abs(target_s - entry_s)
        if ratio_meets_minimum(reward, risk, minimum_d):
            actual_rr = float(decimal_ratio(reward, risk))
            if not isfinite(actual_rr) or actual_rr < float(minimum_d):
                raise ValueError("INVALID_SERIALIZED_RR_RESULT")
            return entry_f, stop_f, target_f, actual_rr
        if step == max_target_steps:
            break
        target_f = nextafter(target_f, outward)
        if not isfinite(target_f) or target_f <= 0:
            break
        target_s = as_finite_decimal(target_f, allow_string=True)

    raise ValueError("SERIALIZED_RISK_REWARD_BELOW_MINIMUM")
