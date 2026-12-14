"""Non-authorizing strategy-family maturity evaluator.

This module reports whether a family has enough evidence to request a human
promotion review. It never changes router state, enables paper/live trading,
or treats research observations as qualified outcomes.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping


MINIMUM_VALID_INDEPENDENT_OOS_OUTCOMES = 100
MINIMUM_WIN_RATE_PCT = 90.0


def _is_immutable_evidence_ref(value: Any) -> bool:
    """Accept only content-addressed SHA-256 references from the verifier."""
    return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None

LIFECYCLE_STATES = (
    "RESEARCH_ONLY",
    "SHADOW",
    "PAPER_CANDIDATE",
    "QUALIFIED_PAPER",
    "LIVE_READINESS",
)

# Stage evidence is explicit. Qualification also enforces the project-wide
# minimum independent OOS sample, verified cost lineage, >90% win rate and
# positive net expectancy after costs before owner review can be requested.
_STAGE_REQUIREMENTS: dict[tuple[str, str], tuple[str, ...]] = {
    ("RESEARCH_ONLY", "SHADOW"): (
        "hypothesis_preregistered",
        "policy_version_pinned",
        "source_provenance_verified",
        "causal_replay_verified",
        "no_lookahead_tests_passed",
        "candidate_rejections_accounted",
    ),
    ("SHADOW", "PAPER_CANDIDATE"): (
        "untouched_oos_window_passed",
        "long_short_coverage_verified",
        "family_confirmation_contract_passed",
        "family_risk_contract_passed",
        "family_precision_contract_passed",
        "cost_model_verified",
        "fill_model_verified",
        "independent_review_passed",
        "news_and_data_vetoes_fail_closed",
    ),
    ("PAPER_CANDIDATE", "QUALIFIED_PAPER"): (
        "qualified_paper_outcome_sample_met",
        "outcome_lineage_immutable",
        "net_expectancy_acceptance_passed",
        "win_rate_target_met",
        "drawdown_and_tail_risk_passed",
        "walk_forward_stability_passed",
        "no_unresolved_critical_incidents",
    ),
    ("QUALIFIED_PAPER", "LIVE_READINESS"): (
        "execution_venue_contract_verified",
        "live_risk_limits_approved",
        "security_and_recovery_review_passed",
        "controlled_release_and_rollback_passed",
        "explicit_owner_live_approval",
    ),
}


@dataclass(frozen=True)
class PromotionAssessment:
    family_id: str
    family_version: str
    current_state: str
    requested_state: str
    status: str
    missing_evidence: tuple[str, ...]
    failed_evidence: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    authorization_changed: bool = False
    paper_candidate_generation_authorized: bool = False
    execution_enabled: bool = False
    orders_placed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "family_id": self.family_id,
            "family_version": self.family_version,
            "current_state": self.current_state,
            "requested_state": self.requested_state,
            "status": self.status,
            "missing_evidence": list(self.missing_evidence),
            "failed_evidence": list(self.failed_evidence),
            "evidence_ids": list(self.evidence_ids),
            "authorization_changed": self.authorization_changed,
            "paper_candidate_generation_authorized": self.paper_candidate_generation_authorized,
            "execution_enabled": self.execution_enabled,
            "orders_placed": self.orders_placed,
        }


def assess_family_promotion(
    *,
    family_id: str,
    family_version: str,
    current_state: str,
    requested_state: str,
    evidence: Mapping[str, Mapping[str, Any]],
) -> PromotionAssessment:
    """Assess one adjacent lifecycle transition; never promote or authorize.

    Each evidence item must bind the exact family/version and required evidence key,
    have status='PASS', and carry a content-addressed SHA-256 evidence_id. The caller
    must resolve and verify the referenced artifact before supplying the item. A
    missing, malformed, cross-family, unverified, or failed item blocks review.
    """
    if (
        not isinstance(family_id, str) or not family_id.strip()
        or not isinstance(family_version, str) or not family_version.strip()
    ):
        raise ValueError("family identity and version are required")
    if not isinstance(evidence, Mapping):
        raise ValueError("evidence must be a mapping")
    if current_state not in LIFECYCLE_STATES or requested_state not in LIFECYCLE_STATES:
        raise ValueError("unknown lifecycle state")

    current_index = LIFECYCLE_STATES.index(current_state)
    requested_index = LIFECYCLE_STATES.index(requested_state)
    if requested_index != current_index + 1:
        raise ValueError("only one adjacent forward transition may be assessed")

    required = _STAGE_REQUIREMENTS[(current_state, requested_state)]
    missing: list[str] = []
    failed: list[str] = []
    evidence_ids: list[str] = []

    for key in required:
        item = evidence.get(key)
        if not isinstance(item, Mapping):
            missing.append(key)
            continue
        if item.get("status") != "PASS":
            failed.append(key)
            continue
        evidence_id = item.get("evidence_id")
        if (
            item.get("family_id") != family_id
            or item.get("family_version") != family_version
            or item.get("evidence_key") != key
            or not _is_immutable_evidence_ref(evidence_id)
        ):
            failed.append(key)
            continue

        if key == "qualified_paper_outcome_sample_met":
            count = item.get("valid_independent_oos_outcomes")
            win_rate = item.get("win_rate_pct")
            net_expectancy = item.get("net_expectancy_after_costs")
            hashes = (
                item.get("oos_dataset_sha256"),
                item.get("fee_schedule_sha256"),
                item.get("slippage_model_sha256"),
            )
            valid_sample = (
                item.get("family_id") == family_id
                and item.get("family_version") == family_version
                and item.get("independent_oos_verified") is True
                and item.get("costs_verified") is True
                and isinstance(count, int)
                and not isinstance(count, bool)
                and count >= MINIMUM_VALID_INDEPENDENT_OOS_OUTCOMES
                and isinstance(win_rate, (int, float))
                and not isinstance(win_rate, bool)
                and math.isfinite(float(win_rate))
                and float(win_rate) > MINIMUM_WIN_RATE_PCT
                and isinstance(net_expectancy, (int, float))
                and not isinstance(net_expectancy, bool)
                and math.isfinite(float(net_expectancy))
                and float(net_expectancy) > 0
                and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes)
            )
            if not valid_sample:
                failed.append(key)
                continue

        evidence_ids.append(evidence_id.strip())

    status = "ELIGIBLE_FOR_OWNER_REVIEW" if not missing and not failed else "BLOCKED"
    return PromotionAssessment(
        family_id=family_id,
        family_version=family_version,
        current_state=current_state,
        requested_state=requested_state,
        status=status,
        missing_evidence=tuple(missing),
        failed_evidence=tuple(failed),
        evidence_ids=tuple(evidence_ids),
    )
