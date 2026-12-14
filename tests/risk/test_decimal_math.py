import math
from decimal import Decimal
import pytest

from core.risk.decimal_math import (
    as_finite_decimal, decimal_ratio, ratio_meets_minimum,
    ratio_meets_minimum_with_tolerance, normalize_serialized_rr_geometry,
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


@pytest.mark.parametrize("direction", ["LONG", "SHORT"])
def test_serialized_rr_geometry_moves_only_target_outward_for_both_directions(direction):
    entry = 52272.8
    stop_distance = 1155.9061336851883
    target_distance = 3467.7184010555575
    if direction == "LONG":
        stop, target = entry - stop_distance, entry + target_distance
    else:
        stop, target = entry + stop_distance, entry - target_distance

    fixed_entry, fixed_stop, fixed_target, actual_rr = normalize_serialized_rr_geometry(
        direction, entry, stop, target, "3.0", max_target_steps=8
    )
    e, sl, tp = Decimal(str(fixed_entry)), Decimal(str(fixed_stop)), Decimal(str(fixed_target))
    assert abs(tp - e) >= Decimal("3.0") * abs(e - sl)
    assert fixed_entry == entry and fixed_stop == stop
    assert actual_rr >= 3.0
    assert fixed_target <= target if direction == "SHORT" else fixed_target >= target


def test_serialized_rr_geometry_fails_closed_for_material_sub_three_r():
    with pytest.raises(ValueError, match="SERIALIZED_RISK_REWARD_BELOW_MINIMUM"):
        normalize_serialized_rr_geometry("SHORT", 100.0, 110.0, 70.000001, "3.0")
