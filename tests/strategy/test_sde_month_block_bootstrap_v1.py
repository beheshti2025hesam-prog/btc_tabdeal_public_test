from datetime import datetime, timezone

import pytest

from forward.sde_month_block_bootstrap_v1 import month_block_bootstrap_net_expectancy


def _rows(month_values):
    rows = []
    for month_index, values in enumerate(month_values):
        year = 2021 + (month_index // 12)
        month = (month_index % 12) + 1
        timestamp = int(datetime(year, month, 15, tzinfo=timezone.utc).timestamp())
        for value in values:
            rows.append({"status": "RESOLVED", "entry_timestamp": timestamp, "net_r": value})
    return rows


def test_positive_month_block_expectancy_produces_small_one_sided_p_value():
    result = month_block_bootstrap_net_expectancy(
        _rows([[0.20, 0.25], [0.18, 0.22], [0.30, 0.35], [0.15, 0.24]]),
        iterations=10_000,
    )
    assert result["one_sided_p_value"] < 0.05
    assert result["ci_95_percentile"][0] > 0
    assert result["month_blocks"] == 4
    assert result["research_only"] is True
    assert result["execution_enabled"] is False


def test_negative_month_block_expectancy_does_not_pass_positive_edge_test():
    result = month_block_bootstrap_net_expectancy(
        _rows([[-0.20, -0.25], [-0.18, -0.22], [-0.30, -0.35], [-0.15, -0.24]]),
        iterations=10_000,
    )
    assert result["one_sided_p_value"] > 0.5
    assert result["ci_95_percentile"][1] < 0


def test_unresolved_rows_are_not_included_in_bootstrap():
    rows = _rows([[0.2, 0.3], [0.1, 0.2], [0.3, 0.4]])
    rows.append({"status": "CENSORED", "entry_timestamp": rows[0]["entry_timestamp"], "net_r": 99})
    result = month_block_bootstrap_net_expectancy(rows, iterations=10_000)
    assert result["resolved_positions"] == 6


def test_fewer_than_three_month_blocks_fails_closed():
    rows = _rows([[0.2, 0.3], [0.1, 0.2]])
    with pytest.raises(ValueError, match="THREE_MONTH_BLOCKS"):
        month_block_bootstrap_net_expectancy(rows, iterations=10_000)


def test_bootstrap_iteration_count_must_match_preregistered_value():
    rows = _rows([[0.2], [0.1], [0.3]])
    with pytest.raises(ValueError, match="ITERATIONS_MUST_MATCH"):
        month_block_bootstrap_net_expectancy(rows, iterations=9999)
    with pytest.raises(ValueError, match="ITERATIONS_MUST_MATCH"):
        month_block_bootstrap_net_expectancy(rows, iterations=10_001)


def test_bootstrap_seed_must_match_preregistered_value():
    rows = _rows([[0.2], [0.1], [0.3]])
    with pytest.raises(ValueError, match="SEED_MUST_MATCH"):
        month_block_bootstrap_net_expectancy(rows, seed=20261222)
