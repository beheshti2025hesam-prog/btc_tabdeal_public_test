"""One-sided, month-block bootstrap test for positive net expectancy."""
from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

VERSION = "hes-sde-month-block-bootstrap-v1.0.0"
DEFAULT_ITERATIONS = 10_000
DEFAULT_SEED = 20261221


def month_block_bootstrap_net_expectancy(
    rows: Sequence[Mapping[str, Any]],
    *,
    iterations: int = DEFAULT_ITERATIONS,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Return month-equal-weighted bootstrap CI and one-sided H0: expectancy<=0 p-value.

    Each calendar month is one resampling block. The test uses monthly mean net_R,
    centers those block means under H0, and compares the null bootstrap distribution
    with the observed mean. It is intentionally separate from per-trade win-rate CI.
    """
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("SDE_BOOTSTRAP_RESOLVED_ROWS_REQUIRED")
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations != DEFAULT_ITERATIONS:
        raise ValueError("SDE_BOOTSTRAP_ITERATIONS_MUST_MATCH_PREREGISTERED_VALUE")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed != DEFAULT_SEED:
        raise ValueError("SDE_BOOTSTRAP_SEED_MUST_MATCH_PREREGISTERED_VALUE")

    by_month: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, Mapping) or row.get("status", "RESOLVED") != "RESOLVED":
            continue
        try:
            timestamp = int(row["entry_timestamp"])
            net_r = float(row["net_r"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("SDE_BOOTSTRAP_ROW_INVALID") from exc
        if not math.isfinite(net_r):
            raise ValueError("SDE_BOOTSTRAP_NET_R_NONFINITE")
        month = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m")
        by_month[month].append(net_r)

    months = sorted(by_month)
    if len(months) < 3:
        raise ValueError("SDE_BOOTSTRAP_REQUIRES_THREE_MONTH_BLOCKS")
    monthly_means = [statistics.mean(by_month[month]) for month in months]
    observed_mean = statistics.mean(monthly_means)
    centered_blocks = [value - observed_mean for value in monthly_means]
    rng = random.Random(seed)
    bootstrap_means: list[float] = []
    null_means: list[float] = []
    for _ in range(iterations):
        sampled_indices = [rng.randrange(len(months)) for _ in months]
        bootstrap_means.append(statistics.mean(monthly_means[index] for index in sampled_indices))
        null_means.append(statistics.mean(centered_blocks[index] for index in sampled_indices))

    ordered = sorted(bootstrap_means)
    lower_index = max(0, min(len(ordered) - 1, math.floor(0.025 * (len(ordered) - 1))))
    upper_index = max(0, min(len(ordered) - 1, math.ceil(0.975 * (len(ordered) - 1))))
    exceedances = sum(value >= observed_mean for value in null_means)
    p_value = (exceedances + 1) / (iterations + 1)
    return {
        "schema": "hes.sde_month_block_bootstrap_result.v1",
        "bootstrap_version": VERSION,
        "statistic": "equal_weighted_mean_of_calendar_month_mean_net_R",
        "null_hypothesis": "mean_net_expectancy <= 0",
        "alternative_hypothesis": "mean_net_expectancy > 0",
        "observed_month_equal_weighted_mean_net_r": observed_mean,
        "one_sided_p_value": p_value,
        "ci_95_percentile": [ordered[lower_index], ordered[upper_index]],
        "month_blocks": len(months),
        "resolved_positions": sum(len(values) for values in by_month.values()),
        "iterations": iterations,
        "seed": seed,
        "p_value_resolution": 1.0 / (iterations + 1),
        "null_centering_method": "subtract_observed_equal_weighted_month_mean_from_each_month_block",
        "research_only": True,
        "production_authority": False,
        "mother_decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
