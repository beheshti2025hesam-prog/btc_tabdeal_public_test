"""Report-only regime attribution for Gate.io cost-context observations.

This module joins a public market snapshot to the latest already-closed 15m
regime evidence. It never changes candidate generation, strategy rules, gates,
or execution authority.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

ANALYSIS_SCOPE = ("gateio", "spot", "BTC_USDT")
EXPECTED_EXECUTION_SCOPE = ("tabdeal", "perpetual_futures", "BTC_USDT")
REGIME_LABELS = {
    "UPTREND": ("BULL", "trend_breakout"),
    "DOWNTREND": ("BEAR", "trend_breakout"),
    "RANGE": ("RANGE", "range_mean_reversion"),
}
MAX_REGIME_AGE_SECONDS = 900


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.lower())
    )


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def attribute_cost_observation_to_regime(
    observation: Mapping[str, Any],
    regime_snapshot: Mapping[str, Any],
    *,
    analysis_scope: tuple[str, str, str] = ANALYSIS_SCOPE,
    execution_scope: tuple[str, str, str] = EXPECTED_EXECUTION_SCOPE,
    max_regime_age_seconds: int = MAX_REGIME_AGE_SECONDS,
) -> dict[str, Any]:
    """Attribute one book snapshot to a prior, closed 15m regime without lookahead."""
    cost_scope = (
        observation.get("venue"),
        observation.get("product"),
        observation.get("symbol"),
    )
    regime_scope = (
        regime_snapshot.get("venue"),
        regime_snapshot.get("product"),
        regime_snapshot.get("symbol"),
    )
    reason: str | None = None
    if cost_scope != analysis_scope or regime_scope != analysis_scope:
        reason = "ANALYSIS_SCOPE_MISMATCH"
    elif observation.get("observation_status") != "OBSERVED_PUBLIC_BOOK_SNAPSHOT":
        reason = "COST_OBSERVATION_NOT_VALID"
    elif observation.get("authenticated") is not False:
        reason = "COST_SOURCE_NOT_PUBLIC"
    elif observation.get("execution_enabled") is not False or observation.get("orders_placed") is not False:
        reason = "EXECUTION_FLAGS_NOT_FALSE"
    elif not _is_sha256(observation.get("raw_response_sha256")):
        reason = "COST_RAW_HASH_INVALID"
    elif regime_snapshot.get("timeframe") != "15m" or regime_snapshot.get("closed") is not True:
        reason = "REGIME_NOT_CLOSED_15M"
    elif not _is_sha256(regime_snapshot.get("evidence_sha256")):
        reason = "REGIME_EVIDENCE_HASH_INVALID"
    elif regime_snapshot.get("regime") not in REGIME_LABELS:
        reason = "REGIME_UNSUPPORTED"

    metrics = observation.get("metrics")
    metrics = metrics if isinstance(metrics, Mapping) else {}
    if reason is None and metrics.get("exchange_timestamp_status") != "WITHIN_CLOCK_TOLERANCE":
        reason = "COST_EXCHANGE_TIMESTAMP_NOT_TRUSTED"
    if reason is None:
        try:
            spread_value = float(metrics.get("spread_bps"))
            if not math.isfinite(spread_value) or spread_value < 0:
                reason = "COST_SPREAD_INVALID"
        except (TypeError, ValueError):
            reason = "COST_SPREAD_INVALID"
    cost_at = _parse_utc(metrics.get("exchange_current_utc"))
    regime_at = _parse_utc(regime_snapshot.get("observed_at_utc"))
    if reason is None and cost_at is None:
        reason = "COST_EXCHANGE_TIMESTAMP_INVALID"
    if reason is None and regime_at is None:
        reason = "REGIME_TIMESTAMP_INVALID"

    lag_seconds: float | None = None
    if reason is None and cost_at is not None and regime_at is not None:
        lag_seconds = (cost_at - regime_at).total_seconds()
        if lag_seconds < 0:
            reason = "LOOKAHEAD_REGIME_NOT_ALLOWED"
        elif lag_seconds > max_regime_age_seconds:
            reason = "REGIME_SNAPSHOT_TOO_OLD"

    label = family = None
    if reason is None:
        label, family = REGIME_LABELS[regime_snapshot["regime"]]

    snapshot = {
        "spread_bps": metrics.get("spread_bps"),
        "best_bid": metrics.get("best_bid"),
        "best_ask": metrics.get("best_ask"),
        "mid": metrics.get("mid"),
        "spot_sweeps_quote_usdt": metrics.get("sweeps_quote_usdt"),
        "raw_response_sha256": observation.get("raw_response_sha256"),
    }
    return {
        "schema": "hes_gateio_regime_cost_context_v1",
        "attribution_status": "ATTRIBUTED" if reason is None else "UNATTRIBUTED",
        "reason_code": reason,
        "regime": regime_snapshot.get("regime"),
        "regime_label": label,
        "family_id": family,
        "regime_observed_at_utc": regime_snapshot.get("observed_at_utc"),
        "cost_observed_at_utc": metrics.get("exchange_current_utc"),
        "regime_to_cost_lag_seconds": lag_seconds,
        "analysis_scope": list(analysis_scope),
        "cost_source_scope": list(cost_scope),
        "expected_execution_scope": list(execution_scope),
        "analysis_scope_match": cost_scope == analysis_scope,
        "execution_scope_match": cost_scope == execution_scope,
        "execution_cost_eligible": False,
        "net_performance_eligible": False,
        "cost_context_status": "SNAPSHOT_DESCRIPTIVE_ONLY",
        "snapshot": snapshot,
        "strategy_rules_modified": False,
        "candidate_effect": "NONE",
        "confirmation_gate_bypassed": False,
        "risk_gate_bypassed": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _nearest_rank(values: Sequence[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(quantile * len(ordered)) - 1)
    return ordered[index]


def summarize_regime_cost_context(
    attributed_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Summarize descriptive spread context; never claim net execution costs."""
    result: dict[str, Any] = {}
    for label in ("BULL", "BEAR", "RANGE"):
        rows = [
            row for row in attributed_rows
            if row.get("attribution_status") == "ATTRIBUTED"
            and row.get("regime_label") == label
        ]
        spreads: list[float] = []
        for row in rows:
            raw = row.get("snapshot", {}).get("spread_bps")
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value) and value >= 0:
                spreads.append(value)
        result[label] = {
            "sample_count": len(rows),
            "valid_spread_sample_count": len(spreads),
            "spread_p50_bps": _nearest_rank(spreads, 0.50),
            "spread_p95_bps": _nearest_rank(spreads, 0.95),
            "status": "SNAPSHOT_DESCRIPTIVE_ONLY" if spreads else "NO_ATTRIBUTED_SAMPLES",
            "net_performance_eligible": False,
            "strategy_rules_modified": False,
            "candidate_effect": "NONE",
        }
    return {
        "schema": "hes_gateio_regime_cost_context_summary_v1",
        "regime_summaries": result,
        "source": list(ANALYSIS_SCOPE),
        "expected_execution_scope": list(EXPECTED_EXECUTION_SCOPE),
        "execution_scope_match": False,
        "net_performance_eligible": False,
        "strategy_rules_modified": False,
        "candidate_effect": "NONE",
        "summary_sha256": _canonical_sha256(result),
    }
