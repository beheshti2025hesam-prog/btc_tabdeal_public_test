from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from forward.gateio_regime_cost_context_v1 import (
    attribute_cost_observation_to_regime,
    summarize_regime_cost_context,
)


def _observation(at: datetime, spread: str = "0.25"):
    return {
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "raw_response_sha256": "a" * 64,
        "observation_status": "OBSERVED_PUBLIC_BOOK_SNAPSHOT",
        "authenticated": False,
        "execution_enabled": False,
        "orders_placed": False,
        "metrics": {
            "exchange_current_utc": at.isoformat(),
            "spread_bps": spread,
            "exchange_timestamp_status": "WITHIN_CLOCK_TOLERANCE",
            "best_bid": "100",
            "best_ask": "100.01",
            "mid": "100.005",
            "sweeps_quote_usdt": {},
        },
    }


def _regime(at: datetime, regime: str, digest: str = "b" * 64):
    return {
        "venue": "gateio",
        "product": "spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "closed": True,
        "regime": regime,
        "observed_at_utc": at.isoformat(),
        "evidence_sha256": digest,
    }


@pytest.mark.parametrize(
    ("regime", "label", "family"),
    [
        ("UPTREND", "BULL", "trend_breakout"),
        ("DOWNTREND", "BEAR", "trend_breakout"),
        ("RANGE", "RANGE", "range_mean_reversion"),
    ],
)
def test_cost_context_maps_regimes_without_changing_authority(regime, label, family):
    at = datetime(2026, 12, 23, 9, 15, tzinfo=timezone.utc)
    result = attribute_cost_observation_to_regime(
        _observation(at), _regime(at - timedelta(minutes=1), regime)
    )
    assert result["attribution_status"] == "ATTRIBUTED"
    assert result["regime_label"] == label
    assert result["family_id"] == family
    assert result["analysis_scope_match"] is True
    assert result["execution_scope_match"] is False
    assert result["execution_cost_eligible"] is False
    assert result["net_performance_eligible"] is False
    assert result["strategy_rules_modified"] is False
    assert result["candidate_effect"] == "NONE"
    assert result["confirmation_gate_bypassed"] is False
    assert result["risk_gate_bypassed"] is False


def test_cost_context_rejects_lookahead_and_stale_regimes():
    at = datetime(2026, 12, 23, 9, 15, tzinfo=timezone.utc)
    future = attribute_cost_observation_to_regime(
        _observation(at), _regime(at + timedelta(seconds=1), "UPTREND")
    )
    stale = attribute_cost_observation_to_regime(
        _observation(at), _regime(at - timedelta(minutes=16), "UPTREND")
    )
    assert future["reason_code"] == "LOOKAHEAD_REGIME_NOT_ALLOWED"
    assert stale["reason_code"] == "REGIME_SNAPSHOT_TOO_OLD"


def test_cost_context_rejects_wrong_scope_or_unhashed_regime():
    at = datetime(2026, 12, 23, 9, 15, tzinfo=timezone.utc)
    wrong = _observation(at)
    wrong["product"] = "perpetual_futures"
    scope_result = attribute_cost_observation_to_regime(
        wrong, _regime(at - timedelta(minutes=1), "RANGE")
    )
    hash_result = attribute_cost_observation_to_regime(
        _observation(at), _regime(at - timedelta(minutes=1), "RANGE", "bad")
    )
    assert scope_result["reason_code"] == "ANALYSIS_SCOPE_MISMATCH"
    assert hash_result["reason_code"] == "REGIME_EVIDENCE_HASH_INVALID"


def test_regime_summary_is_descriptive_and_never_net_eligible():
    at = datetime(2026, 12, 23, 9, 15, tzinfo=timezone.utc)
    rows = [
        attribute_cost_observation_to_regime(
            _observation(at, "0.2"), _regime(at - timedelta(minutes=1), "UPTREND")
        ),
        attribute_cost_observation_to_regime(
            _observation(at, "0.4"), _regime(at - timedelta(minutes=1), "UPTREND")
        ),
        attribute_cost_observation_to_regime(
            _observation(at, "0.3"), _regime(at - timedelta(minutes=1), "RANGE")
        ),
    ]
    summary = summarize_regime_cost_context(rows)
    assert summary["regime_summaries"]["BULL"]["sample_count"] == 2
    assert summary["regime_summaries"]["BULL"]["spread_p50_bps"] == 0.2
    assert summary["regime_summaries"]["RANGE"]["sample_count"] == 1
    assert summary["regime_summaries"]["BEAR"]["sample_count"] == 0
    assert summary["net_performance_eligible"] is False
    assert summary["strategy_rules_modified"] is False
    assert summary["candidate_effect"] == "NONE"
