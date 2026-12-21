"""Predeclared family-wise correction for the SDE confirmatory hypothesis programme."""
from __future__ import annotations

import math
from typing import Any, Mapping

VERSION = "hes-sde-multiple-testing-control-v1.0.0"
PLANNED_FAMILY_SIZE = 30
FAMILYWISE_ALPHA = 0.05
BONFERRONI_THRESHOLD = FAMILYWISE_ALPHA / PLANNED_FAMILY_SIZE


def apply_sde_bonferroni(
    tests: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
) -> dict[str, Any]:
    """Apply fixed 30-test Bonferroni control to one p-value per preregistered hypothesis.

    The p-value must be a one-sided test of positive net expectancy (H0: mean
    net expectancy <= 0), derived from the preregistered block-bootstrap
    procedure. Win-rate confidence intervals are a separate acceptance gate.
    """
    if not isinstance(tests, (list, tuple)) or not tests:
        raise ValueError("SDE_MULTIPLE_TEST_INPUTS_REQUIRED")
    if len(tests) > PLANNED_FAMILY_SIZE:
        raise ValueError("SDE_MULTIPLE_TEST_FAMILY_SIZE_EXCEEDED")

    seen: set[str] = set()
    results = []
    for item in tests:
        if not isinstance(item, Mapping):
            raise ValueError("SDE_MULTIPLE_TEST_RECORD_INVALID")
        hypothesis_id = item.get("hypothesis_id")
        p_value = item.get("p_value")
        if not isinstance(hypothesis_id, str) or not hypothesis_id.strip():
            raise ValueError("SDE_HYPOTHESIS_ID_REQUIRED")
        if hypothesis_id in seen:
            raise ValueError("SDE_HYPOTHESIS_ID_DUPLICATE")
        seen.add(hypothesis_id)
        if (isinstance(p_value, bool) or not isinstance(p_value, (int, float))
                or not math.isfinite(float(p_value)) or not 0.0 <= float(p_value) <= 1.0):
            raise ValueError("SDE_P_VALUE_INVALID")
        raw = float(p_value)
        adjusted = min(1.0, raw * PLANNED_FAMILY_SIZE)
        results.append({
            "hypothesis_id": hypothesis_id,
            "raw_one_sided_p_value": raw,
            "bonferroni_adjusted_p_value": adjusted,
            "reject_null_positive_net_expectancy": adjusted <= FAMILYWISE_ALPHA,
        })

    return {
        "schema": "hes.sde_multiple_testing_result.v1",
        "control_version": VERSION,
        "method": "BONFERRONI",
        "planned_family_size": PLANNED_FAMILY_SIZE,
        "tests_submitted": len(results),
        "familywise_alpha": FAMILYWISE_ALPHA,
        "per_test_threshold": BONFERRONI_THRESHOLD,
        "results": results,
        "interpretation": (
            "Reject H0 only when the one-sided p-value for positive net expectancy, "
            "after fixed-family Bonferroni adjustment, is <= familywise alpha."
        ),
        "win_rate_gate_is_separate": True,
        "parameter_variants_must_be_separately_preregistered": True,
        "research_only": True,
        "production_authority": False,
        "mother_decision_authority": False,
        "paper_activation": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
