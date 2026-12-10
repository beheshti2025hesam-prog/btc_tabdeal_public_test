from decimal import Decimal

import pytest

from forward.risk_reward_contract_v1 import (
    MINIMUM_RISK_REWARD,
    RR_BOUNDARY_TOLERANCE,
    risk_reward_meets_minimum,
)


def test_shared_contract_accepts_exact_3r_and_float_representation_noise():
    assert risk_reward_meets_minimum(3.0)
    assert risk_reward_meets_minimum(Decimal("3.0"))
    assert risk_reward_meets_minimum(2.9999999999999845)
    assert risk_reward_meets_minimum(2.9999999999999957)


@pytest.mark.parametrize("value", [
    2.999999999,
    2.99999999,
    2.5,
    0.0,
    -1.0,
    float("inf"),
    float("-inf"),
    float("nan"),
    True,
    None,
    "not-a-number",
])
def test_shared_contract_rejects_real_sub_3r_and_invalid_values(value):
    assert not risk_reward_meets_minimum(value)


def test_tolerance_is_strictly_narrower_than_meaningful_sub_3r():
    assert RR_BOUNDARY_TOLERANCE == Decimal("1e-12")
    assert MINIMUM_RISK_REWARD == Decimal("3.0")
    assert not risk_reward_meets_minimum(MINIMUM_RISK_REWARD - Decimal("1e-9"))
