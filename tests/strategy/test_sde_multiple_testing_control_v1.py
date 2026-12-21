import pytest

from forward.sde_multiple_testing_control_v1 import (
    BONFERRONI_THRESHOLD,
    PLANNED_FAMILY_SIZE,
    apply_sde_bonferroni,
)


def test_fixed_30_hypothesis_family_applies_bonferroni_adjustment():
    result = apply_sde_bonferroni([
        {"hypothesis_id": "HYP-A", "p_value": 0.001},
        {"hypothesis_id": "HYP-B", "p_value": 0.002},
    ])
    assert result["planned_family_size"] == 30
    assert result["tests_submitted"] == 2
    assert result["per_test_threshold"] == BONFERRONI_THRESHOLD
    assert result["results"][0]["bonferroni_adjusted_p_value"] == pytest.approx(0.03)
    assert result["results"][0]["reject_null_positive_net_expectancy"] is True
    assert result["results"][1]["bonferroni_adjusted_p_value"] == pytest.approx(0.06)
    assert result["results"][1]["reject_null_positive_net_expectancy"] is False
    assert result["research_only"] is True
    assert result["execution_enabled"] is False
    assert result["orders_placed"] is False


def test_p_value_one_is_clamped_and_cannot_pass():
    result = apply_sde_bonferroni([{"hypothesis_id": "HYP-A", "p_value": 1.0}])
    assert result["results"][0]["bonferroni_adjusted_p_value"] == 1.0
    assert result["results"][0]["reject_null_positive_net_expectancy"] is False


@pytest.mark.parametrize("p_value", [-0.01, 1.01, float("nan"), float("inf"), True, "0.001"])
def test_invalid_p_values_fail_closed(p_value):
    with pytest.raises(ValueError, match="P_VALUE_INVALID"):
        apply_sde_bonferroni([{"hypothesis_id": "HYP-A", "p_value": p_value}])


def test_duplicate_hypothesis_ids_fail_closed():
    with pytest.raises(ValueError, match="HYPOTHESIS_ID_DUPLICATE"):
        apply_sde_bonferroni([
            {"hypothesis_id": "HYP-A", "p_value": 0.001},
            {"hypothesis_id": "HYP-A", "p_value": 0.002},
        ])


def test_more_than_planned_family_size_fails_closed():
    tests = [{"hypothesis_id": f"HYP-{index}", "p_value": 0.5}
             for index in range(PLANNED_FAMILY_SIZE + 1)]
    with pytest.raises(ValueError, match="FAMILY_SIZE_EXCEEDED"):
        apply_sde_bonferroni(tests)
