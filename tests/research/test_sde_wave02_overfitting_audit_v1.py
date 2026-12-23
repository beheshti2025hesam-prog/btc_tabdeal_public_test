from __future__ import annotations

import ast
import math

from scripts.audit_sde_wave02_overfitting_v1 import (
    _aggregate,
    _metric_matches,
    _profit_factor,
    _source_assignment,
    _wilson_interval,
)


def _resolved(candidate_id: str, exit_time: int, gross_r: float, net_r: float):
    return {
        "event_type": "RESOLVED",
        "outcome": {
            "candidate_event_id": candidate_id,
            "exit_timestamp": exit_time,
            "gross_r": gross_r,
        },
        "cost_sensitivity": {
            "32bps_primary_unverified": {
                "gross_r": gross_r,
                "net_r": net_r,
            }
        },
    }


def test_aggregate_recomputes_frozen_metrics_without_evaluator_import():
    outcomes = [
        _resolved("a", 100, 2.0, 1.8),
        _resolved("b", 200, -1.0, -1.2),
        _resolved("c", 300, 1.0, 0.8),
    ]
    metrics = _aggregate(outcomes, "32bps_primary_unverified")
    assert metrics["resolved_n"] == 3
    assert math.isclose(metrics["mean_gross_r"], 2.0 / 3.0, abs_tol=1e-12)
    assert math.isclose(metrics["mean_net_r"], 1.4 / 3.0, abs_tol=1e-12)
    assert metrics["median_net_r"] == 0.8
    assert metrics["net_wins"] == 2
    assert metrics["net_losses"] == 1
    assert metrics["net_win_rate"] == 2.0 / 3.0
    assert math.isclose(metrics["profit_factor_net"], 2.6 / 1.2, abs_tol=1e-12)
    assert metrics["worst_net_r"] == -1.2
    assert math.isclose(metrics["max_drawdown_r_diagnostic"], 1.2, abs_tol=1e-12)


def test_profit_factor_handles_no_losses_as_infinite_not_finite():
    assert _profit_factor([0.2, 0.4, 0.8]) == "INF"
    assert _profit_factor([-0.2, -0.4]) == 0.0


def test_wilson_interval_keeps_three_of_three_wins_underpowered():
    interval = _wilson_interval(3, 3)
    assert interval is not None
    assert 0.43 < interval[0] < 0.45
    assert interval[1] == 1.0


def test_metric_comparison_is_tolerant_but_not_permissive():
    assert _metric_matches(0.123456789, 0.12345678901)
    assert not _metric_matches(0.123456789, 0.1235)
    assert _metric_matches("INF", "INF")
    assert not _metric_matches("INF", 999.0)


def test_source_assignment_reads_only_literal_preregistration_constants():
    tree = ast.parse(
        "TF = 14400\n"
        "HYP = {'BULL-VOLATILITY-01': ('BULL', 'LONG', 24, 'pre.md')}\n"
        "DYNAMIC = build_registry()\n"
    )
    assert _source_assignment(tree, "TF") == 14400
    assert _source_assignment(tree, "HYP") == {
        "BULL-VOLATILITY-01": ("BULL", "LONG", 24, "pre.md")
    }
    assert _source_assignment(tree, "DYNAMIC") is None
