from __future__ import annotations

import hashlib

import pytest

from forward.strategy_family_lifecycle_v1 import assess_family_promotion


def _evidence(keys, family_id, family_version):
    return {
        key: {
            "family_id": family_id,
            "family_version": family_version,
            "evidence_key": key,
            "status": "PASS",
            "evidence_id": "sha256:" + hashlib.sha256(
                f"{family_id}:{family_version}:{key}".encode()
            ).hexdigest(),
        }
        for key in keys
    }


def test_research_to_shadow_reports_review_eligibility_without_authorizing():
    keys = (
        "hypothesis_preregistered", "policy_version_pinned",
        "source_provenance_verified", "causal_replay_verified",
        "no_lookahead_tests_passed", "candidate_rejections_accounted",
    )
    result = assess_family_promotion(
        family_id="range_mean_reversion",
        family_version="v3-preregistered",
        current_state="RESEARCH_ONLY",
        requested_state="SHADOW",
        evidence=_evidence(keys, "range_mean_reversion", "v3-preregistered"),
    )
    assert result.status == "ELIGIBLE_FOR_OWNER_REVIEW"
    assert result.authorization_changed is False
    assert result.paper_candidate_generation_authorized is False
    assert result.execution_enabled is False
    assert result.orders_placed is False


def test_missing_or_failed_evidence_blocks_transition():
    evidence = _evidence(
        ("untouched_oos_window_passed", "long_short_coverage_verified"),
        "trend_breakout", "v2",
    )
    evidence["long_short_coverage_verified"]["status"] = "FAIL"
    result = assess_family_promotion(
        family_id="trend_breakout",
        family_version="v2",
        current_state="SHADOW",
        requested_state="PAPER_CANDIDATE",
        evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "family_confirmation_contract_passed" in result.missing_evidence
    assert "long_short_coverage_verified" in result.failed_evidence
    assert result.paper_candidate_generation_authorized is False


def test_pass_without_evidence_id_is_not_accepted():
    evidence = _evidence(("hypothesis_preregistered",), "range_mean_reversion", "v3")
    evidence["hypothesis_preregistered"].pop("evidence_id")
    result = assess_family_promotion(
        family_id="range_mean_reversion",
        family_version="v3",
        current_state="RESEARCH_ONLY",
        requested_state="SHADOW",
        evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "hypothesis_preregistered" in result.failed_evidence


@pytest.mark.parametrize(
    ("current", "requested"),
    [
        ("RESEARCH_ONLY", "PAPER_CANDIDATE"),
        ("PAPER_CANDIDATE", "RESEARCH_ONLY"),
        ("LIVE_READINESS", "QUALIFIED_PAPER"),
    ],
)
def test_non_adjacent_or_backward_transitions_are_rejected(current, requested):
    with pytest.raises(ValueError):
        assess_family_promotion(
            family_id="range_mean_reversion",
            family_version="v3",
            current_state=current,
            requested_state=requested,
            evidence={},
        )


def test_evidence_from_another_family_or_version_is_rejected():
    keys = (
        "hypothesis_preregistered", "policy_version_pinned",
        "source_provenance_verified", "causal_replay_verified",
        "no_lookahead_tests_passed", "candidate_rejections_accounted",
    )
    evidence = _evidence(keys, "trend_breakout", "v2")
    result = assess_family_promotion(
        family_id="range_mean_reversion",
        family_version="v3-preregistered",
        current_state="RESEARCH_ONLY",
        requested_state="SHADOW",
        evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert set(result.failed_evidence) == set(keys)


def test_non_content_addressed_or_wrong_key_evidence_is_rejected():
    keys = (
        "hypothesis_preregistered", "policy_version_pinned",
        "source_provenance_verified", "causal_replay_verified",
        "no_lookahead_tests_passed", "candidate_rejections_accounted",
    )
    evidence = _evidence(keys, "range_mean_reversion", "v3-preregistered")
    evidence["hypothesis_preregistered"]["evidence_id"] = "sha256:not-a-digest"
    evidence["policy_version_pinned"]["evidence_key"] = "source_provenance_verified"
    result = assess_family_promotion(
        family_id="range_mean_reversion",
        family_version="v3-preregistered",
        current_state="RESEARCH_ONLY",
        requested_state="SHADOW",
        evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "hypothesis_preregistered" in result.failed_evidence
    assert "policy_version_pinned" in result.failed_evidence


def _qualified_promotion_evidence(family_id="trend_breakout", family_version="v2"):
    keys = (
        "qualified_paper_outcome_sample_met",
        "outcome_lineage_immutable",
        "net_expectancy_acceptance_passed",
        "win_rate_target_met",
        "drawdown_and_tail_risk_passed",
        "walk_forward_stability_passed",
        "no_unresolved_critical_incidents",
    )
    evidence = _evidence(keys, family_id, family_version)
    evidence["qualified_paper_outcome_sample_met"].update({
        "family_id": family_id,
        "family_version": family_version,
        "valid_independent_oos_outcomes": 100,
        "independent_oos_verified": True,
        "costs_verified": True,
        "win_rate_pct": 90.1,
        "net_expectancy_after_costs": 0.05,
        "oos_dataset_sha256": "a" * 64,
        "fee_schedule_sha256": "b" * 64,
        "slippage_model_sha256": "c" * 64,
    })
    return evidence


def test_qualified_paper_requires_100_valid_independent_oos_outcomes_and_verified_costs():
    evidence = _qualified_promotion_evidence()
    result = assess_family_promotion(
        family_id="trend_breakout",
        family_version="v2",
        current_state="PAPER_CANDIDATE",
        requested_state="QUALIFIED_PAPER",
        evidence=evidence,
    )
    assert result.status == "ELIGIBLE_FOR_OWNER_REVIEW"
    assert result.execution_enabled is False
    assert result.orders_placed is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("valid_independent_oos_outcomes", 99),
        ("valid_independent_oos_outcomes", True),
        ("win_rate_pct", float("nan")),
        ("net_expectancy_after_costs", float("nan")),
        ("independent_oos_verified", False),
        ("costs_verified", False),
        ("win_rate_pct", 90.0),
        ("net_expectancy_after_costs", 0.0),
        ("slippage_model_sha256", "not-a-sha256"),
        ("family_id", "range_mean_reversion"),
    ],
)
def test_invalid_or_insufficient_oos_sample_blocks_qualification(field, value):
    evidence = _qualified_promotion_evidence()
    evidence["qualified_paper_outcome_sample_met"][field] = value
    result = assess_family_promotion(
        family_id="trend_breakout",
        family_version="v2",
        current_state="PAPER_CANDIDATE",
        requested_state="QUALIFIED_PAPER",
        evidence=evidence,
    )
    assert result.status == "BLOCKED"
    assert "qualified_paper_outcome_sample_met" in result.failed_evidence
