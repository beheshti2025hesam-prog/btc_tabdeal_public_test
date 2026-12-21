from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

import pytest

from forward.blackbox_experience_memory_v1 import discover_canonical_shadow_hypotheses


def _range_row(index: int, regime: str) -> dict:
    observed = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=15 * index)
    return {
        "schema": "hes_blackbox_range_feature_snapshot_v1",
        "event_id": f"range-observation-{index:04d}",
        "observed_at": observed.isoformat(),
        "market_regime": regime,
        "feature_snapshot": {
            "choppiness_14": float(index % 17) + 30.0,
            "range_width_atr": float(index % 13) / 10.0 + 1.0,
            "range_persistence": float(index % 11) / 20.0 + 0.5,
        },
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_version": "2.0.0-research",
        "input_window_sha256": {"15m": "a" * 64, "1h": "b" * 64, "4h": "c" * 64},
        "research_only": True,
        "outcomes_used_for_discovery": False,
        "training_eligible": False,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "decision_authority": False,
        "cost_model_verified": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _write_rows(root, rows):
    path = root / "data" / "forward" / "blackbox_range_feature_snapshots_v1.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\\n" for row in rows), encoding="utf-8")
    return path


def test_range_snapshots_join_blackbox_discovery_as_independent_research_source(tmp_path):
    rows = [_range_row(i, "RANGE" if i < 40 else "NO_TRADE") for i in range(80)]
    _write_rows(tmp_path, rows)

    hypotheses = discover_canonical_shadow_hypotheses(tmp_path, minimum_support=5)

    assert hypotheses
    assert all(item["source_hashes"].get("range_feature_snapshots") for item in hypotheses)
    assert {item["feature_definition"]["regime"] for item in hypotheses} == {"RANGE", "NO_TRADE"}
    assert all(item["discovery_metadata"]["research_only"] is True for item in hypotheses)
    assert all(item["discovery_metadata"]["outcomes_used_for_discovery"] is False for item in hypotheses)
    assert all(item["discovery_metadata"]["training_eligible"] is False for item in hypotheses)
    assert all(item["status"] == "DISCOVERED" for item in hypotheses)


@pytest.mark.parametrize("mutation", ["execution_enabled", "training_eligible", "research_only", "cost_model_verified"])
def test_range_discovery_rejects_authority_or_eligibility_escalation(tmp_path, mutation):
    row = _range_row(1, "RANGE")
    row[mutation] = True if mutation != "research_only" else False
    _write_rows(tmp_path, [row])

    with pytest.raises(ValueError, match="RANGE_DISCOVERY_AUTHORITY_OR_ELIGIBILITY_INVALID"):
        discover_canonical_shadow_hypotheses(tmp_path, minimum_support=2)


def test_range_discovery_rejects_outcome_label_leakage(tmp_path):
    row = _range_row(1, "RANGE")
    row["net_r"] = 1.5
    _write_rows(tmp_path, [row])

    with pytest.raises(ValueError, match="RANGE_DISCOVERY_OUTCOME_LEAKAGE"):
        discover_canonical_shadow_hypotheses(tmp_path, minimum_support=2)


def test_missing_range_discovery_journal_does_not_create_hypotheses(tmp_path):
    assert discover_canonical_shadow_hypotheses(tmp_path) == []

