"""Shared finite-decimal arithmetic for price geometry and risk ratios.

This module is deliberately small and dependency-free. Callers retain their
own policy thresholds and reason codes; this module only standardizes numeric
parsing and high-precision ratio comparisons.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext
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
