"""Append-only, provenance-bound Trend and Range paper-result projections.

The canonical candidate/outcome ledgers remain the source of truth. This module
creates separate family-specific result journals without rewriting history or
inferring a family for legacy/unattributed records. It never authorizes signals
or execution.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import math
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping

from .forward_journal_v1 import ForwardJournalV1
from .sealed_jsonl_segments_v1 import read_jsonl_records, logical_sha256, has_sealed_segments
from .strategy_family_router_v1 import (
    CANONICAL_SOURCE,
    CANONICAL_SYMBOL,
    RANGE_MEAN_REVERSION_RESEARCH_V2,
    SETUP_TIMEFRAME,
    TREND_BREAKOUT_V2,
)
from .signal_quality_acceptance_v1 import _valid_setup_context
from .strategy_entry_context_v1 import verify_entry_context
from .strategy_family_context_v1 import verify_strategy_family_context
from .strategy_family_oos_preregistration_v1 import (
    NO_TRADE_BASELINE_POLICY_ID,
    NO_TRADE_BASELINE_SOURCE_SHA256,
    load_matched_baseline_events,
    validate_matched_baseline_event,
)

SCHEMA = "hes_strategy_family_result_event_v1"
REPORT_SCHEMA = "hes_strategy_family_results_report_v1"
PROJECTION_VERSION = "hes-strategy-family-journal-v1.0.0"

FAMILY_PROFILES = {
    TREND_BREAKOUT_V2.family_id: TREND_BREAKOUT_V2,
    RANGE_MEAN_REVERSION_RESEARCH_V2.family_id: RANGE_MEAN_REVERSION_RESEARCH_V2,
}
FAMILY_FILES = {
    "trend_breakout": "strategy_family_trend_breakout_results_v1.jsonl",
    "range_mean_reversion": "strategy_family_range_mean_reversion_results_v1.jsonl",
}
# Explicit, fail-closed aliases for route identities emitted by older deployed
# routers. These aliases preserve historical research attribution only.
LEGACY_FAMILY_ROUTE_VERSIONS = {
    "range_mean_reversion": {
        "hes-range-mean-reversion-research-v1.1": "hes-strategy-family-router-v1.0.0",
    },
}


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() and not has_sealed_segments(path):
        return []
    return read_jsonl_records(path)


def _sha256(value: Mapping[str, Any]) -> str:
    raw = json.dumps(
        dict(value), sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _candidate_id(candidate: Mapping[str, Any]) -> str:
    value = candidate.get("candidate_event_id") or candidate.get("event_id")
    return value.strip() if isinstance(value, str) else ""


def _family_candidate_attribution_source(
    candidate: Mapping[str, Any], route: Mapping[str, Any], family_id: str, route_version: str
) -> str | None:
    """Require a real family candidate, not merely a regime-to-family route."""
    candidate_id = _candidate_id(candidate)

    # Mother family-paper projections are explicit candidate-generation events.
    if (
        candidate.get("family_candidate_origin") == "MOTHER_STRATEGY_FAMILY_PAPER_LANE"
        and candidate_id.startswith("family-paper:")
        and route.get("paper_candidate_generation_authorized") is True
    ):
        return "MOTHER_FAMILY_PAPER_SHADOW"

    # Canonical Strategy V2 preapproval setups require a complete immutable 15m
    # context. Route-only NO_TRADE rows without this context are not candidates.
    context = candidate.get("entry_context")
    gate = candidate.get("gate_evidence")
    if (
        candidate.get("schema") == "hes_strategy_policy_v2_paper_candidate"
        and candidate.get("evaluation_mode") == "PREAPPROVAL_PAPER_ONLY"
        and candidate.get("preapproval_paper_eligible") is True
        and candidate_id.startswith("hes-v2-candidate-BTC_USDT-15m-")
        and isinstance(context, dict)
        and isinstance(gate, Mapping)
        and gate.get("entry_context") == context
    ):
        gate_valid, _ = verify_entry_context(
            context,
            gate_evidence=gate,
            now_s=context.get("observed_at"),
            expected_direction=candidate.get("direction"),
        )
        if gate_valid and _valid_setup_context(
            context,
            setup_id=context.get("setup_id"),
            digest=context.get("evidence_sha256"),
            direction=context.get("direction"),
            market_regime=context.get("market_regime"),
            timestamp=context.get("observed_at"),
            entry_price=candidate.get("entry"),
            stop_price=candidate.get("stop_loss"),
            target_price=candidate.get("take_profit"),
        ):
            return "CANONICAL_PREAPPROVAL_15M_SETUP"

    # Dedicated family engines may provide a separately versioned, digest-bound
    # family context. Validate it at its own observation time, not at replay time.
    family_context = candidate.get("strategy_family_context")
    observed_at = candidate.get("observed_at")
    if isinstance(family_context, dict) and isinstance(observed_at, str):
        try:
            observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if observed.tzinfo is not None and observed.utcoffset() is not None:
                valid, _ = verify_strategy_family_context(
                    family_context, now=observed, max_age_seconds=900
                )
                if (
                    valid
                    and family_context.get("family_id") == family_id
                    and family_context.get("family_version") == route_version
                    and family_context.get("direction") == candidate.get("direction")
                    and family_context.get("observed_at") == observed_at
                ):
                    return "VERIFIED_FAMILY_CONTEXT"
        except (TypeError, ValueError):
            pass
    return None


def _family_identity(candidate: Mapping[str, Any]) -> dict[str, str] | None:
    evidence = candidate.get("gate_evidence")
    route = evidence.get("strategy_family_route") if isinstance(evidence, Mapping) else None
    if not isinstance(route, Mapping):
        return None

    family_id = candidate.get("strategy_family_id") or route.get("family_id")
    if family_id not in FAMILY_PROFILES:
        return None
    profile = FAMILY_PROFILES[family_id]
    route_version = route.get("family_version")
    candidate_version = candidate.get("strategy_family_version")
    activation_state = (
        candidate.get("strategy_family_activation_state")
        or route.get("activation_state")
    )
    legacy_router = LEGACY_FAMILY_ROUTE_VERSIONS.get(family_id, {}).get(route_version)
    route_version_is_current = route_version == profile.version
    route_version_is_known_legacy = (
        isinstance(legacy_router, str)
        and route.get("router_version") == legacy_router
    )

    if candidate.get("source") != CANONICAL_SOURCE or candidate.get("symbol") != CANONICAL_SYMBOL:
        raise ValueError("FAMILY_JOURNAL_CANONICAL_SOURCE_OR_SYMBOL_MISMATCH")
    if (
        route.get("symbol") != CANONICAL_SYMBOL
        or route.get("timeframe") != SETUP_TIMEFRAME
        or route.get("regime") not in profile.regimes
    ):
        raise ValueError("FAMILY_JOURNAL_ROUTE_SCOPE_MISMATCH")
    if (
        route.get("family_id") != family_id
        or not (route_version_is_current or route_version_is_known_legacy)
        or route.get("activation_state") != profile.activation_state
    ):
        raise ValueError("FAMILY_JOURNAL_ROUTE_IDENTITY_MISMATCH")
    if (
        candidate_version not in (None, route_version)
        or activation_state != profile.activation_state
    ):
        raise ValueError("FAMILY_JOURNAL_PROFILE_VERSION_OR_ACTIVATION_MISMATCH")
    if (
        route.get("candidate_generation_authorized") is not False
        or route.get("execution_enabled") is not False
        or route.get("orders_placed") is not False
    ):
        raise ValueError("FAMILY_JOURNAL_ROUTE_AUTHORITY_BOUNDARY_VIOLATION")
    if (
        candidate.get("execution_enabled") is not False
        or candidate.get("orders_placed") is not False
    ):
        raise ValueError("FAMILY_JOURNAL_CANDIDATE_NOT_PAPER_ONLY")
    if candidate.get("strategy_family_id") not in (None, family_id):
        raise ValueError("FAMILY_JOURNAL_CANDIDATE_FAMILY_ID_MISMATCH")
    if candidate.get("strategy_family_version") not in (None, route_version):
        raise ValueError("FAMILY_JOURNAL_CANDIDATE_FAMILY_VERSION_MISMATCH")

    attribution_source = _family_candidate_attribution_source(
        candidate, route, family_id, str(route_version)
    )
    if attribution_source is None:
        return None

    return {
        "attribution_source": attribution_source,
        "family_id": family_id,
        "family_version": profile.version,
        "source_family_version": str(route_version),
        "source_router_version": str(route.get("router_version", "")),
        "activation_state": profile.activation_state,
        "regime": str(route["regime"]),
        "symbol": CANONICAL_SYMBOL,
        "timeframe": SETUP_TIMEFRAME,
    }


def _candidate_event(candidate: Mapping[str, Any], identity: Mapping[str, str]) -> dict[str, Any]:
    source_id = _candidate_id(candidate)
    if not source_id:
        raise ValueError("FAMILY_JOURNAL_CANDIDATE_EVENT_ID_MISSING")
    observed_at = candidate.get("observed_at")
    if not isinstance(observed_at, str) or not observed_at:
        raise ValueError("FAMILY_JOURNAL_CANDIDATE_TIMESTAMP_MISSING")
    family_id = identity["family_id"]
    return {
        "schema": SCHEMA,
        "projection_version": PROJECTION_VERSION,
        "event_id": f"hes-family-{family_id}-candidate-{source_id}",
        "source_event_id": source_id,
        "source_file": "strategy_policy_v2_eval_candidates.jsonl",
        "source_record_sha256": _sha256(candidate),
        "event_type": (
            "PAPER_CANDIDATE"
            if candidate.get("preapproval_paper_eligible") is True
            else "SHADOW_CANDIDATE"
        ),
        **dict(identity),
        "observed_at": observed_at,
        "candidate_time": candidate.get("candidate_time"),
        "candidate_event_id": source_id,
        "direction": candidate.get("direction"),
        "entry": candidate.get("entry"),
        "stop_loss": candidate.get("stop_loss"),
        "take_profit": candidate.get("take_profit"),
        "rr": candidate.get("rr"),
        "final_gate_decision": candidate.get("final_gate_decision"),
        "final_gate_reasons": candidate.get("final_gate_reasons", []),
        "preapproval_paper_eligible": candidate.get("preapproval_paper_eligible"),
        "preapproval_paper_status": candidate.get("preapproval_paper_status"),
        "code_release_id": candidate.get("code_release_id"),
        "run_id": candidate.get("run_id"),
        "run_manifest_sha256": candidate.get("run_manifest_sha256"),
        "service_name": candidate.get("service_name"),
        "policy_version": candidate.get("policy_version"),
        "source_hashes": candidate.get("source_hashes"),
        "strategy_variant_id": candidate.get("strategy_variant_id"),
        "mother_event_id": candidate.get("mother_event_id"),
        "mother_event_sha256": candidate.get("mother_event_sha256"),
        "mother_source_hashes": candidate.get("mother_source_hashes"),
        "preregistration_id": candidate.get("preregistration_id"),
        "preregistration_sha256": candidate.get("preregistration_sha256"),
        "source_manifest_sha256": candidate.get("source_manifest_sha256"),
        "hypothesis_id": candidate.get("hypothesis_id"),
        "multiple_testing_family": candidate.get("multiple_testing_family"),
        "sample_role": candidate.get("sample_role"),
        "independent_oos": candidate.get("independent_oos"),
        "chronological_purged": candidate.get("chronological_purged"),
        "preregistered": candidate.get("preregistered"),
        "hypothesis_status": candidate.get("hypothesis_status"),
        "oos_assignment_status": candidate.get("oos_assignment_status"),
        "oos_assignment_reason": candidate.get("oos_assignment_reason"),
        "baseline_match_id": candidate.get("baseline_match_id"),
        "baseline_observed_at": candidate.get("baseline_observed_at"),
        "baseline_net_R": candidate.get("baseline_net_R"),
        "baseline_source_sha256": candidate.get("baseline_source_sha256"),
        "baseline_evidence_sha256": candidate.get("baseline_evidence_sha256"),
        "baseline_policy_id": candidate.get("baseline_policy_id"),
        "baseline_evidence_status": candidate.get("baseline_evidence_status"),
        "attribution_source": identity.get("attribution_source"),
        "execution_enabled": False,
        "orders_placed": False,
    }


def _no_trade_counterfactual_result(
    outcome: Mapping[str, Any],
    candidate: Mapping[str, Any],
    baseline_event: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Classify a verified outcome only against its validated append-only baseline event."""
    if not isinstance(baseline_event, Mapping) or not validate_matched_baseline_event(baseline_event):
        return {"status": "BASELINE_NOT_MATCHED", "delta_R": None}
    route_evidence = candidate.get("gate_evidence")
    route = route_evidence.get("strategy_family_route") if isinstance(route_evidence, Mapping) else None
    family_id = candidate.get("strategy_family_id") or (
        route.get("family_id") if isinstance(route, Mapping) else None
    )
    family_version = candidate.get("strategy_family_version") or (
        route.get("family_version") if isinstance(route, Mapping) else None
    )
    candidate_id = _candidate_id(candidate)
    try:
        same_candidate_time = float(baseline_event.get("candidate_time")) == float(candidate.get("candidate_time"))
    except (TypeError, ValueError, OverflowError):
        same_candidate_time = False
    if (
        baseline_event.get("candidate_event_id") != candidate_id
        or baseline_event.get("family_id") != family_id
        or baseline_event.get("family_version") != family_version
        or baseline_event.get("strategy_variant_id") != candidate.get("strategy_variant_id")
        or not same_candidate_time
    ):
        return {"status": "BASELINE_NOT_MATCHED", "delta_R": None}
    baseline_fields = (
        "baseline_match_id", "baseline_observed_at", "baseline_net_R",
        "baseline_source_sha256", "baseline_evidence_sha256", "baseline_policy_id",
    )
    for source in (candidate, outcome):
        for key in baseline_fields:
            if source.get(key) is not None and source.get(key) != baseline_event.get(key):
                return {"status": "BASELINE_NOT_MATCHED", "delta_R": None}
    if (
        candidate.get("baseline_evidence_status") != "MATCHED"
        or outcome.get("baseline_evidence_status", candidate.get("baseline_evidence_status")) != "MATCHED"
    ):
        return {"status": "BASELINE_NOT_MATCHED", "delta_R": None}
    baseline_policy = baseline_event.get("baseline_policy_id")
    baseline_source = baseline_event.get("baseline_source_sha256")
    baseline_net_r = baseline_event.get("baseline_net_R")
    if (
        baseline_policy != NO_TRADE_BASELINE_POLICY_ID
        or baseline_source != NO_TRADE_BASELINE_SOURCE_SHA256
        or isinstance(baseline_net_r, bool)
        or not isinstance(baseline_net_r, (int, float))
        or not math.isfinite(float(baseline_net_r))
        or float(baseline_net_r) != 0.0
    ):
        return {"status": "BASELINE_POLICY_NOT_NO_TRADE", "delta_R": None}
    net_r = outcome.get("net_R")
    if (
        outcome.get("paper_fill_confirmed") is not True
        or outcome.get("performance_eligible") is not True
        or outcome.get("costs_verified") is not True
        or isinstance(net_r, bool)
        or not isinstance(net_r, (int, float))
        or not math.isfinite(float(net_r))
    ):
        return {"status": "NOT_ECONOMICALLY_VERIFIED", "delta_R": None}
    delta = float(net_r) - float(baseline_net_r)
    if delta < 0:
        status = "LOSS_AVOIDED_BY_NO_TRADE"
    elif delta > 0:
        status = "PROFIT_MISSED_BY_NO_TRADE"
    else:
        status = "NEUTRAL"
    return {"status": status, "delta_R": delta}

def _outcome_event(
    outcome: Mapping[str, Any],
    candidate: Mapping[str, Any],
    identity: Mapping[str, str],
    baseline_event: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source_id = outcome.get("event_id")
    candidate_id = _candidate_id(candidate)
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("FAMILY_JOURNAL_OUTCOME_EVENT_ID_MISSING")
    if outcome.get("candidate_event_id") != candidate_id:
        raise ValueError("FAMILY_JOURNAL_OUTCOME_CANDIDATE_LINK_MISMATCH")
    if (
        outcome.get("execution_enabled") is not False
        or outcome.get("orders_placed") is not False
    ):
        raise ValueError("FAMILY_JOURNAL_OUTCOME_NOT_PAPER_ONLY")
    if outcome.get("strategy_family_id") not in (None, identity["family_id"]):
        raise ValueError("FAMILY_JOURNAL_OUTCOME_FAMILY_ID_MISMATCH")
    if outcome.get("strategy_family_version") not in (
        None, identity["family_version"], identity.get("source_family_version")
    ):
        raise ValueError("FAMILY_JOURNAL_OUTCOME_FAMILY_VERSION_MISMATCH")
    if outcome.get("strategy_family_activation_state") not in (
        None, identity["activation_state"]
    ):
        raise ValueError("FAMILY_JOURNAL_OUTCOME_ACTIVATION_STATE_MISMATCH")
    resolved_at = outcome.get("resolved_at") or outcome.get("observed_at")
    if not isinstance(resolved_at, str) or not resolved_at:
        raise ValueError("FAMILY_JOURNAL_OUTCOME_TIMESTAMP_MISSING")
    no_trade = _no_trade_counterfactual_result(outcome, candidate, baseline_event)
    return {
        "schema": SCHEMA,
        "projection_version": PROJECTION_VERSION,
        "event_id": f"hes-family-{identity['family_id']}-outcome-{source_id}",
        "source_event_id": source_id,
        "source_file": "strategy_policy_v2_eval_outcomes.jsonl",
        "source_record_sha256": _sha256(outcome),
        "candidate_source_sha256": _sha256(candidate),
        "event_type": (
            "PAPER_OUTCOME"
            if outcome.get("paper_fill_confirmed") is True
            and candidate.get("preapproval_paper_eligible") is True
            else "SHADOW_OUTCOME"
        ),
        **dict(identity),
        "observed_at": resolved_at,
        "resolved_at": resolved_at,
        "candidate_time": outcome.get("candidate_time", candidate.get("candidate_time")),
        "candidate_event_id": candidate_id,
        "direction": outcome.get("direction", candidate.get("direction")),
        "entry": outcome.get("entry", candidate.get("entry")),
        "stop_loss": outcome.get("stop_loss", candidate.get("stop_loss")),
        "take_profit": outcome.get("take_profit", candidate.get("take_profit")),
        "outcome": outcome.get("outcome"),
        "outcome_reason": outcome.get("reason"),
        "exit_price": outcome.get("exit_price"),
        "exit_close": outcome.get("exit_close"),
        "final_gate_decision": outcome.get(
            "final_gate_decision", candidate.get("final_gate_decision")
        ),
        "performance_eligible": (
            outcome.get("performance_eligible")
            if outcome.get("paper_fill_confirmed") is True
            and candidate.get("preapproval_paper_eligible") is True
            else False
        ),
        "paper_fill_confirmed": outcome.get("paper_fill_confirmed") is True,
        "outcome_semantics": outcome.get(
            "outcome_semantics",
            "PAPER_FILL_CONFIRMED" if outcome.get("paper_fill_confirmed") is True
            else "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL",
        ),
        "cost_model_status": outcome.get("cost_model_status"),
        "training_label_eligible": outcome.get("training_label_eligible") is True,
        # Preserve only explicit evidence fields required by the Black Box TRAIN/OOS
        # gate. Missing source fields stay None/falsey; historical outcomes are not
        # upgraded or inferred during projection.
        "costs_verified": outcome.get("costs_verified"),
        "fee_schedule_sha256": outcome.get("fee_schedule_sha256"),
        "slippage_evidence_sha256": outcome.get("slippage_evidence_sha256"),
        "preregistered": outcome.get("preregistered"),
        "preregistration_id": outcome.get("preregistration_id"),
        "preregistration_sha256": outcome.get("preregistration_sha256"),
        "source_manifest_sha256": outcome.get("source_manifest_sha256"),
        "hypothesis_id": outcome.get("hypothesis_id"),
        "hypothesis_status": outcome.get("hypothesis_status"),
        "baseline_match_id": outcome.get("baseline_match_id"),
        "baseline_observed_at": outcome.get("baseline_observed_at"),
        "sample_role": outcome.get("sample_role"),
        "independent_oos": outcome.get("independent_oos"),
        "chronological_purged": outcome.get("chronological_purged"),
        "net_R": outcome.get("net_R"),
        "baseline_net_R": outcome.get("baseline_net_R"),
        "baseline_source_sha256": outcome.get("baseline_source_sha256"),
        "baseline_evidence_sha256": outcome.get("baseline_evidence_sha256"),
        "baseline_policy_id": outcome.get("baseline_policy_id", candidate.get("baseline_policy_id")),
        "baseline_evidence_status": outcome.get("baseline_evidence_status", candidate.get("baseline_evidence_status")),
        "no_trade_counterfactual_status": no_trade["status"],
        "no_trade_counterfactual_delta_R": no_trade["delta_R"],
        "no_trade_counterfactual_baseline_policy_id": outcome.get("baseline_policy_id", candidate.get("baseline_policy_id")),
        "multiple_testing_family": outcome.get("multiple_testing_family"),
        "short_economics_validated": outcome.get("short_economics_validated"),
        "provenance_complete": outcome.get("provenance_complete"),
        "unmatched": outcome.get("unmatched", 0),
        "unscorable": outcome.get("unscorable", 0),
        "preapproval_paper_eligible": outcome.get(
            "preapproval_paper_eligible", candidate.get("preapproval_paper_eligible")
        ),
        "code_release_id": outcome.get("code_release_id", candidate.get("code_release_id")),
        "run_id": outcome.get("run_id", candidate.get("run_id")),
        "run_manifest_sha256": outcome.get("run_manifest_sha256", candidate.get("run_manifest_sha256")),
        "service_name": outcome.get("service_name", candidate.get("service_name")),
        "policy_version": outcome.get("policy_version", candidate.get("policy_version")),
        "source_hashes": outcome.get("source_hashes", candidate.get("source_hashes")),
        "strategy_variant_id": outcome.get("strategy_variant_id", candidate.get("strategy_variant_id")),
        "mother_event_id": outcome.get("mother_event_id", candidate.get("mother_event_id")),
        "mother_event_sha256": outcome.get("mother_event_sha256", candidate.get("mother_event_sha256")),
        "mother_source_hashes": outcome.get("mother_source_hashes", candidate.get("mother_source_hashes")),
        "execution_enabled": False,
        "orders_placed": False,
    }


def _journal_summary(
    path: Path,
    family_id: str,
    profile: Any,
    *,
    attributed_candidate_event_ids: set[str],
    attributed_shadow_candidate_event_ids: set[str],
    attributed_outcome_event_ids: set[str],
    attributed_shadow_outcome_event_ids: set[str],
) -> dict[str, Any]:
    rows = _load_jsonl(path)
    seen: set[str] = set()
    for row in rows:
        event_id = row.get("event_id")
        if not isinstance(event_id, str) or not event_id or event_id in seen:
            raise ValueError(f"FAMILY_JOURNAL_EVENT_ID_INVALID:{family_id}")
        seen.add(event_id)
        if row.get("schema") != SCHEMA or row.get("projection_version") != PROJECTION_VERSION:
            raise ValueError(f"FAMILY_JOURNAL_SCHEMA_OR_PROJECTION_MISMATCH:{family_id}")
        if row.get("family_id") != family_id:
            raise ValueError(f"FAMILY_JOURNAL_CROSS_FAMILY_CONTAMINATION:{family_id}")
        row_version = row.get("family_version")
        known_legacy_versions = LEGACY_FAMILY_ROUTE_VERSIONS.get(family_id, {})
        source_version = row.get("source_family_version")
        source_router = row.get("source_router_version")
        if row.get("activation_state") != profile.activation_state:
            raise ValueError(f"FAMILY_JOURNAL_PROFILE_MISMATCH:{family_id}")
        if row_version != profile.version and row_version not in known_legacy_versions:
            raise ValueError(f"FAMILY_JOURNAL_PROFILE_MISMATCH:{family_id}")
        if source_version is not None:
            if source_version not in (profile.version, row_version) and source_version not in known_legacy_versions:
                raise ValueError(f"FAMILY_JOURNAL_SOURCE_PROFILE_MISMATCH:{family_id}")
            expected_router = known_legacy_versions.get(source_version)
            if expected_router is not None and source_router not in (None, expected_router):
                raise ValueError(f"FAMILY_JOURNAL_SOURCE_ROUTER_MISMATCH:{family_id}")
        elif row_version in known_legacy_versions and source_router is not None:
            if source_router != known_legacy_versions[row_version]:
                raise ValueError(f"FAMILY_JOURNAL_SOURCE_ROUTER_MISMATCH:{family_id}")
        if row.get("event_type") not in (
            "PAPER_CANDIDATE", "SHADOW_CANDIDATE", "PAPER_OUTCOME", "SHADOW_OUTCOME"
        ):
            raise ValueError(f"FAMILY_JOURNAL_EVENT_TYPE_INVALID:{family_id}")
        digest = row.get("source_record_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError(f"FAMILY_JOURNAL_SOURCE_HASH_INVALID:{family_id}")
        if row.get("event_type") in ("PAPER_OUTCOME", "SHADOW_OUTCOME"):
            candidate_digest = row.get("candidate_source_sha256")
            if not isinstance(candidate_digest, str) or len(candidate_digest) != 64:
                raise ValueError(f"FAMILY_JOURNAL_CANDIDATE_HASH_INVALID:{family_id}")
        if (
            row.get("execution_enabled") is not False
            or row.get("orders_placed") is not False
        ):
            raise ValueError(f"FAMILY_JOURNAL_UNSAFE_RECORD:{family_id}")

    journal_candidates = [row for row in rows if row.get("event_type") == "PAPER_CANDIDATE"]
    journal_shadow_candidates = [row for row in rows if row.get("event_type") == "SHADOW_CANDIDATE"]
    journal_outcomes = [row for row in rows if row.get("event_type") == "PAPER_OUTCOME"]
    journal_shadow_outcomes = [row for row in rows if row.get("event_type") == "SHADOW_OUTCOME"]
    journal_candidate_ids = {str(row.get("event_id")) for row in journal_candidates}
    journal_shadow_candidate_ids = {str(row.get("event_id")) for row in journal_shadow_candidates}
    journal_outcome_ids = {str(row.get("event_id")) for row in journal_outcomes}
    journal_shadow_outcome_ids = {str(row.get("event_id")) for row in journal_shadow_outcomes}
    if not attributed_candidate_event_ids.issubset(journal_candidate_ids):
        raise ValueError(f"FAMILY_JOURNAL_ATTRIBUTED_CANDIDATE_MISSING:{family_id}")
    if not attributed_shadow_candidate_event_ids.issubset(journal_shadow_candidate_ids):
        raise ValueError(f"FAMILY_JOURNAL_ATTRIBUTED_SHADOW_CANDIDATE_MISSING:{family_id}")
    if not attributed_outcome_event_ids.issubset(journal_outcome_ids):
        raise ValueError(f"FAMILY_JOURNAL_ATTRIBUTED_OUTCOME_MISSING:{family_id}")
    if not attributed_shadow_outcome_event_ids.issubset(journal_shadow_outcome_ids):
        raise ValueError(f"FAMILY_JOURNAL_ATTRIBUTED_SHADOW_OUTCOME_MISSING:{family_id}")
    candidates = [row for row in journal_candidates if row.get("event_id") in attributed_candidate_event_ids]
    shadow_candidates = [row for row in journal_shadow_candidates if row.get("event_id") in attributed_shadow_candidate_event_ids]
    outcomes = [row for row in journal_outcomes if row.get("event_id") in attributed_outcome_event_ids]
    shadow_outcomes = [row for row in journal_shadow_outcomes if row.get("event_id") in attributed_shadow_outcome_event_ids]
    raw = Counter(str(row.get("outcome", "UNKNOWN")) for row in outcomes)
    shadow_raw = Counter(str(row.get("outcome", "UNKNOWN")) for row in shadow_outcomes)
    no_trade_counterfactual = Counter(
        str(row.get("no_trade_counterfactual_status", "UNKNOWN")) for row in outcomes
    )
    shadow_no_trade_counterfactual = Counter(
        str(row.get("no_trade_counterfactual_status", "UNKNOWN")) for row in shadow_outcomes
    )
    verified_counterfactual_deltas = [
        float(row["no_trade_counterfactual_delta_R"])
        for row in outcomes
        if row.get("no_trade_counterfactual_status") in (
            "LOSS_AVOIDED_BY_NO_TRADE", "PROFIT_MISSED_BY_NO_TRADE", "NEUTRAL"
        )
        and isinstance(row.get("no_trade_counterfactual_delta_R"), (int, float))
        and not isinstance(row.get("no_trade_counterfactual_delta_R"), bool)
        and math.isfinite(float(row["no_trade_counterfactual_delta_R"]))
    ]
    excluded_raw = Counter(
        str(row.get("outcome", "UNKNOWN")) for row in journal_outcomes
        if row.get("event_id") not in attributed_outcome_event_ids
    )
    eligible = [
        row for row in outcomes
        if row.get("performance_eligible") is True
        and row.get("outcome") in ("wins", "losses", "flats")
    ]
    wins = sum(row.get("outcome") == "wins" for row in eligible)
    resolved = len(eligible)
    return {
        "family_id": family_id,
        "family_version": profile.version,
        "activation_state": profile.activation_state,
        "status": profile.activation_state,
        "candidate_count": len(candidates),
        "shadow_candidate_count": len(shadow_candidates),
        "outcome_count": len(outcomes),
        "shadow_outcome_count": len(shadow_outcomes),
        "raw_outcome_counts": dict(raw),
        "shadow_raw_outcome_counts": dict(shadow_raw),
        "no_trade_counterfactual_counts": dict(no_trade_counterfactual),
        "shadow_no_trade_counterfactual_counts": dict(shadow_no_trade_counterfactual),
        "losses_avoided_by_no_trade": no_trade_counterfactual.get("LOSS_AVOIDED_BY_NO_TRADE", 0),
        "profits_missed_by_no_trade": no_trade_counterfactual.get("PROFIT_MISSED_BY_NO_TRADE", 0),
        "verified_no_trade_counterfactual_count": len(verified_counterfactual_deltas),
        "verified_no_trade_counterfactual_delta_R_sum": round(sum(verified_counterfactual_deltas), 8),
        "performance_eligible_resolved": resolved,
        "performance_eligible_wins": wins,
        "performance_eligible_win_rate_pct": (
            round(100.0 * wins / resolved, 2) if resolved else None
        ),
        "preapproval_paper_eligible_outcomes": sum(
            row.get("preapproval_paper_eligible") is True for row in outcomes
        ),
        "attributed_candidate_event_ids": sorted(attributed_candidate_event_ids),
        "attributed_shadow_candidate_event_ids": sorted(attributed_shadow_candidate_event_ids),
        "attributed_outcome_event_ids": sorted(attributed_outcome_event_ids),
        "attributed_shadow_outcome_event_ids": sorted(attributed_shadow_outcome_event_ids),
        "journal_candidate_event_count": len(journal_candidates),
        "journal_shadow_candidate_event_count": len(journal_shadow_candidates),
        "journal_outcome_event_count": len(journal_outcomes),
        "journal_shadow_outcome_event_count": len(journal_shadow_outcomes),
        "excluded_legacy_candidate_event_count": len(journal_candidates) - len(candidates),
        "excluded_legacy_outcome_event_count": len(journal_outcomes) - len(outcomes),
        "excluded_legacy_raw_outcome_counts": dict(excluded_raw),
        "journal_event_count": len(rows),
        "journal_sha256": logical_sha256(path) if path.exists() or has_sealed_segments(path) else None,
        "journal_file": path.name,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _write_report(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(dict(payload), indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def sync_strategy_family_result_journals(
    *,
    candidates_path: str | Path,
    outcomes_path: str | Path,
    output_dir: str | Path,
    report_path: str | Path | None = None,
    baseline_events_path: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotently project explicitly attributed candidates/outcomes into two journals."""
    candidates_file = Path(candidates_path)
    outcomes_file = Path(outcomes_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    report_file = Path(report_path) if report_path is not None else destination / "strategy_family_results_report_v1.json"

    candidates = _load_jsonl(candidates_file)
    outcomes = _load_jsonl(outcomes_file)
    baseline_file = Path(baseline_events_path) if baseline_events_path is not None else None
    baseline_events = load_matched_baseline_events(baseline_file) if baseline_file is not None else {}
    candidate_index: dict[str, dict[str, Any]] = {}
    identities: dict[str, dict[str, str] | None] = {}
    unattributed_candidates = 0

    for candidate in candidates:
        candidate_id = _candidate_id(candidate)
        if not candidate_id:
            unattributed_candidates += 1
            continue
        if candidate_id in candidate_index:
            raise ValueError("FAMILY_JOURNAL_DUPLICATE_CANDIDATE_ID")
        candidate_index[candidate_id] = candidate
        identity = _family_identity(candidate)
        identities[candidate_id] = identity
        if identity is None:
            unattributed_candidates += 1

    unattributed_outcomes = 0
    unmatched_outcomes = 0
    projected: dict[str, list[dict[str, Any]]] = {
        family_id: [] for family_id in FAMILY_PROFILES
    }
    attributed_candidate_event_ids: dict[str, set[str]] = {
        family_id: set() for family_id in FAMILY_PROFILES
    }
    attributed_shadow_candidate_event_ids: dict[str, set[str]] = {
        family_id: set() for family_id in FAMILY_PROFILES
    }
    attributed_outcome_event_ids: dict[str, set[str]] = {
        family_id: set() for family_id in FAMILY_PROFILES
    }
    attributed_shadow_outcome_event_ids: dict[str, set[str]] = {
        family_id: set() for family_id in FAMILY_PROFILES
    }

    for candidate_id, candidate in candidate_index.items():
        identity = identities[candidate_id]
        if identity is None:
            continue
        event = _candidate_event(candidate, identity)
        projected[identity["family_id"]].append(event)

    for outcome in outcomes:
        candidate_id = outcome.get("candidate_event_id")
        candidate = candidate_index.get(candidate_id) if isinstance(candidate_id, str) else None
        if candidate is None:
            unmatched_outcomes += 1
            continue
        identity = identities.get(candidate_id)
        if identity is None:
            unattributed_outcomes += 1
            continue
        event = _outcome_event(outcome, candidate, identity, baseline_events.get(candidate_id))
        projected[identity["family_id"]].append(event)

    appended: dict[str, int] = {}
    for family_id, profile in FAMILY_PROFILES.items():
        path = destination / FAMILY_FILES[family_id]
        existing_rows = _load_jsonl(path)
        existing_by_id = {row.get("event_id"): row for row in existing_rows}
        if len(existing_by_id) != len(existing_rows):
            raise ValueError(f"FAMILY_JOURNAL_DUPLICATE_EXISTING_EVENT_ID:{family_id}")
        writer = ForwardJournalV1(path)
        appended[family_id] = 0
        for event in projected[family_id]:
            existing = existing_by_id.get(event["event_id"])
            if existing is not None:
                if (
                    existing.get("source_record_sha256") != event.get("source_record_sha256")
                    or existing.get("candidate_source_sha256") != event.get("candidate_source_sha256")
                ):
                    raise ValueError(f"FAMILY_JOURNAL_SOURCE_EVENT_MUTATED:{family_id}")
                effective_type = existing.get("event_type")
            else:
                if writer.append_event(event):
                    appended[family_id] += 1
                    existing_by_id[event["event_id"]] = event
                effective_type = event.get("event_type")
            if effective_type in ("PAPER_CANDIDATE", "SHADOW_CANDIDATE"):
                if effective_type == "PAPER_CANDIDATE":
                    attributed_candidate_event_ids[family_id].add(event["event_id"])
                else:
                    attributed_shadow_candidate_event_ids[family_id].add(event["event_id"])
            elif effective_type in ("PAPER_OUTCOME", "SHADOW_OUTCOME"):
                if effective_type == "PAPER_OUTCOME":
                    attributed_outcome_event_ids[family_id].add(event["event_id"])
                else:
                    attributed_shadow_outcome_event_ids[family_id].add(event["event_id"])
        # Validate the physical append-only journal and its current attribution manifest.
        _journal_summary(
            path, family_id, profile,
            attributed_candidate_event_ids=attributed_candidate_event_ids[family_id],
            attributed_shadow_candidate_event_ids=attributed_shadow_candidate_event_ids[family_id],
            attributed_outcome_event_ids=attributed_outcome_event_ids[family_id],
            attributed_shadow_outcome_event_ids=attributed_shadow_outcome_event_ids[family_id],
        )

    families = {
        family_id: _journal_summary(
            destination / FAMILY_FILES[family_id], family_id, profile,
            attributed_candidate_event_ids=attributed_candidate_event_ids[family_id],
            attributed_shadow_candidate_event_ids=attributed_shadow_candidate_event_ids[family_id],
            attributed_outcome_event_ids=attributed_outcome_event_ids[family_id],
            attributed_shadow_outcome_event_ids=attributed_shadow_outcome_event_ids[family_id],
        )
        for family_id, profile in FAMILY_PROFILES.items()
    }
    report = {
        "schema": REPORT_SCHEMA,
        "projection_version": PROJECTION_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "canonical_candidates_file": candidates_file.name,
        "canonical_outcomes_file": outcomes_file.name,
        "baseline_events_file": baseline_file.name if baseline_file is not None else None,
        "baseline_events_sha256": (
            logical_sha256(baseline_file) if baseline_file is not None
            and (baseline_file.exists() or has_sealed_segments(baseline_file)) else None
        ),
        "attribution_schema_version": "hes-family-attribution-manifest-v2",
        "attribution_policy": (
            "MOTHER_FAMILY_PAPER_PROJECTION_OR_VALID_IMMUTABLE_15M_PREAPPROVAL_SETUP"
            "_OR_VERIFIED_FAMILY_CONTEXT; ROUTE_ONLY_IS_NOT_A_CANDIDATE"
        ),
        "unattributed_candidate_count": unattributed_candidates,
        "unattributed_outcome_count": unattributed_outcomes,
        "unmatched_outcome_count": unmatched_outcomes,
        "new_records_appended": appended,
        "families": families,
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write_report(report_file, report)
    return report