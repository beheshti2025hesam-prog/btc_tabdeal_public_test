from __future__ import annotations

import pytest

from forward.strategy_family_lifecycle_v1 import assess_family_promotion


def _evidence(keys):
    return {key: {"status": "PASS", "evidence_id": f"sha256:{key}"} for key in keys}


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
        evidence=_evidence(keys),
    )
    assert result.status == "ELIGIBLE_FOR_OWNER_REVIEW"
    assert result.authorization_changed is False
    assert result.paper_candidate_generation_authorized is False
    assert result.execution_enabled is False
    assert result.orders_placed is False


def test_missing_or_failed_evidence_blocks_transition():
    result = assess_family_promotion(
        family_id="trend_breakout",
        family_version="v2",
        current_state="SHADOW",
        requested_state="PAPER_CANDIDATE",
        evidence={
            "untouched_oos_window_passed": {"status": "PASS", "evidence_id": "oos-1"},
            "long_short_coverage_verified": {"status": "FAIL", "evidence_id": "dir-1"},
        },
    )
    assert result.status == "BLOCKED"
    assert "family_confirmation_contract_passed" in result.missing_evidence
    assert "long_short_coverage_verified" in result.failed_evidence
    assert result.paper_candidate_generation_authorized is False


def test_pass_without_evidence_id_is_not_accepted():
    result = assess_family_promotion(
        family_id="range_mean_reversion",
        family_version="v3",
        current_state="RESEARCH_ONLY",
        requested_state="SHADOW",
        evidence={"hypothesis_preregistered": {"status": "PASS"}},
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
