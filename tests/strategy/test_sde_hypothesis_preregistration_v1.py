import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PREREG = ROOT / "reports/research/SDE_01_HYPOTHESIS_PREREGISTRATION_V1_2026-12-21.json"
SIDECAR = ROOT / "reports/research/SDE_01_HYPOTHESIS_PREREGISTRATION_V1_2026-12-21.sha256"


def _load():
    return json.loads(PREREG.read_text())


def test_preregistration_sha256_sidecar_matches_exact_rules():
    expected = hashlib.sha256(PREREG.read_bytes()).hexdigest()
    recorded = SIDECAR.read_text().split()[0]
    assert recorded == expected


def test_three_regimes_have_one_frozen_hypothesis_each():
    data = _load()
    hypotheses = data["hypotheses"]
    assert {item["hypothesis_id"] for item in hypotheses} == {
        "VCE_BULL_01", "SPL_BEAR_01", "RCL_RANGE_01"
    }
    assert {item["regime"] for item in hypotheses} == {"BULL", "BEAR", "RANGE"}
    assert len({item["hypothesis_id"] for item in hypotheses}) == 3
    assert data["status"] == "FROZEN_RESEARCH_ONLY_PRE_REGISTRATION"


def test_preregistration_pins_regime_data_evaluator_and_multiplicity():
    data = _load()
    common = data["common"]
    assert common["regime_labeler_version"] == "hes-sde-causal-regime-labeler-v1.2.0"
    assert common["regime_consensus_policy_sha256"]
    assert common["dataset_manifest_sha256"] == "62f9e8303f71f814913a32370be986692f0dc5cdadf8be24ea5b04c92f0ebfab"
    assert common["statistical_policy"]["planned_family_size"] == 30
    assert common["statistical_policy"]["bonferroni_per_test_threshold"] < 0.001667
    assert data["evaluator_dependency"]["commit"] == "1c7d5e009bb664edef55da9565789808a9f9311a"
    assert data["evaluator_dependency"]["no_duplicate_outcome_resolution_logic"] is True


def test_preregistration_keeps_historical_discovery_data_out_of_oos_claims():
    data = _load()
    policy = data["common"]["data_policy"]
    assert policy["discovery_only"] is True
    assert policy["2025_2026_historical_data_used"] is False
    assert policy["untouched_oos_claim"] is False


def test_cost_model_partial_blocks_final_promotion():
    cost = _load()["common"]["cost_model"]
    assert cost["status"] == "PARTIAL_UNVERIFIED"
    assert cost["verified_net_performance_eligible"] is False
    assert cost["promotion_blocked_until_fee_tier_and_slippage_are_verified"] is True
    assert cost["primary_screening_scenario"] == "TABDEAL_HIGH_SLIPPAGE_40BPS_RT"


def test_duplicate_features_are_explicitly_prohibited():
    hypotheses = {item["hypothesis_id"]: item for item in _load()["hypotheses"]}
    assert "Donchian or rolling channel breakout trigger" in hypotheses["VCE_BULL_01"]["rule"]["prohibited_features"]
    assert "EMA20/50/200 reclaim or pullback bands" in hypotheses["SPL_BEAR_01"]["rule"]["prohibited_features"]
    assert "Wick sweep or liquidity-sweep/reclaim" in hypotheses["RCL_RANGE_01"]["rule"]["prohibited_features"]


def test_no_production_or_execution_authority_is_granted():
    authority = _load()["common"]["authority"]
    assert authority["research_discovery_scoring_authorized"] is True
    assert authority["production_authority"] is False
    assert authority["mother_decision_authority"] is False
    assert authority["paper_activation"] is False
    assert authority["execution_enabled"] is False
    assert authority["orders_placed"] is False
