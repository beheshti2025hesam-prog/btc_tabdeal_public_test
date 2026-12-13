import math
from decimal import Decimal
import pytest

from core.risk.decimal_math import (
    as_finite_decimal, decimal_ratio, ratio_meets_minimum,
    ratio_meets_minimum_with_tolerance,
)


@pytest.mark.parametrize("numerator,denominator", [
    ("0.03", "0.01"),
    (0.03, 0.01),
    (3, 1),
])
def test_exact_three_to_one_is_accepted(numerator, denominator):
    assert ratio_meets_minimum(numerator, denominator, "3.0")


def test_ratio_just_below_three_is_rejected():
    assert not ratio_meets_minimum("0.02999999", "0.01", "3.0")


def test_ratio_just_above_three_is_accepted():
    assert ratio_meets_minimum("0.03000001", "0.01", "3.0")


@pytest.mark.parametrize("value", [True, False, math.nan, math.inf, -math.inf, "NaN", ""])
def test_invalid_values_are_rejected(value):
    with pytest.raises(ValueError):
        as_finite_decimal(value, allow_string=True)


def test_ratio_rejects_non_positive_denominator():
    with pytest.raises(ValueError):
        decimal_ratio("1", "0")


def test_ratio_boundary_does_not_round_a_very_small_shortfall_up_to_three():
    just_below = Decimal("2." + "9" * 100)
    assert not ratio_meets_minimum(just_below, Decimal("1"), Decimal("3"))


def test_ratio_boundary_accepts_exact_three_with_long_decimal_coefficients():
    base = 12345678901234567890123456789012345678901234567890
    numerator = Decimal(str(base * 3))
    denominator = Decimal(str(base))
    assert ratio_meets_minimum(numerator, denominator, Decimal("3"))

def test_float_representation_tolerance_is_explicit_and_bounded():
    assert ratio_meets_minimum_with_tolerance(
        "2.9999999999999957", "1", "3.0", "1e-12"
    )
    assert not ratio_meets_minimum_with_tolerance(
        "2.9999999978908876", "1", "3.0", "1e-12"
    )
    assert not ratio_meets_minimum_with_tolerance(
        "2.9999999999995", "1", "3.0", "0"
    )


def test_float_representation_tolerance_rejects_negative_tolerance():
    with pytest.raises(ValueError, match="NEGATIVE_RATIO_TOLERANCE"):
        ratio_meets_minimum_with_tolerance("3", "1", "3", "-1e-12")
