"""Append-only, provenance-bound Trend and Range paper-result projections.

The canonical candidate/outcome ledgers remain the source of truth. This module
creates separate family-specific result journals without rewriting history or
inferring a family for legacy/unattributed records. It never authorizes signals
or execution.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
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

    return {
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
        "event_type": "PAPER_CANDIDATE",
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
        "source_hashes": candidate.get("source_hashes"),
        "execution_enabled": False,
        "orders_placed": False,
    }


def _outcome_event(
    outcome: Mapping[str, Any],
    candidate: Mapping[str, Any],
    identity: Mapping[str, str],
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
    return {
        "schema": SCHEMA,
        "projection_version": PROJECTION_VERSION,
        "event_id": f"hes-family-{identity['family_id']}-outcome-{source_id}",
        "source_event_id": source_id,
        "source_file": "strategy_policy_v2_eval_outcomes.jsonl",
        "source_record_sha256": _sha256(outcome),
        "candidate_source_sha256": _sha256(candidate),
        "event_type": "PAPER_OUTCOME",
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
        "performance_eligible": outcome.get("performance_eligible"),
        "preapproval_paper_eligible": outcome.get(
            "preapproval_paper_eligible", candidate.get("preapproval_paper_eligible")
        ),
        "code_release_id": outcome.get("code_release_id", candidate.get("code_release_id")),
        "run_id": outcome.get("run_id", candidate.get("run_id")),
        "source_hashes": outcome.get("source_hashes", candidate.get("source_hashes")),
        "execution_enabled": False,
        "orders_placed": False,
    }


def _journal_summary(path: Path, family_id: str, profile: Any) -> dict[str, Any]:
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
        if row.get("event_type") not in ("PAPER_CANDIDATE", "PAPER_OUTCOME"):
            raise ValueError(f"FAMILY_JOURNAL_EVENT_TYPE_INVALID:{family_id}")
        digest = row.get("source_record_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError(f"FAMILY_JOURNAL_SOURCE_HASH_INVALID:{family_id}")
        if row.get("event_type") == "PAPER_OUTCOME":
            candidate_digest = row.get("candidate_source_sha256")
            if not isinstance(candidate_digest, str) or len(candidate_digest) != 64:
                raise ValueError(f"FAMILY_JOURNAL_CANDIDATE_HASH_INVALID:{family_id}")
        if (
            row.get("execution_enabled") is not False
            or row.get("orders_placed") is not False
        ):
            raise ValueError(f"FAMILY_JOURNAL_UNSAFE_RECORD:{family_id}")

    candidates = [row for row in rows if row.get("event_type") == "PAPER_CANDIDATE"]
    outcomes = [row for row in rows if row.get("event_type") == "PAPER_OUTCOME"]
    raw = Counter(str(row.get("outcome", "UNKNOWN")) for row in outcomes)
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
        "outcome_count": len(outcomes),
        "raw_outcome_counts": dict(raw),
        "performance_eligible_resolved": resolved,
        "performance_eligible_wins": wins,
        "performance_eligible_win_rate_pct": (
            round(100.0 * wins / resolved, 2) if resolved else None
        ),
        "preapproval_paper_eligible_outcomes": sum(
            row.get("preapproval_paper_eligible") is True for row in outcomes
        ),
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



def _confirmation_priority_counterfactual_summary(
    candidates: Mapping[str, Mapping[str, Any]],
    outcomes: list[Mapping[str, Any]],
    identities: Mapping[str, Mapping[str, str] | None],
) -> dict[str, Any]:
    """Summarize trend candidates blocked only by the lower-timeframe regime veto.

    This is a research-only counterfactual. It never changes confirmation, risk,
    paper eligibility, family activation, or execution authority.
    """
    outcome_by_candidate: dict[str, Mapping[str, Any]] = {}
    duplicate_outcome_ids: set[str] = set()
    for outcome in outcomes:
        candidate_id = outcome.get("candidate_event_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            continue
        if candidate_id in outcome_by_candidate:
            duplicate_outcome_ids.add(candidate_id)
        else:
            outcome_by_candidate[candidate_id] = outcome

    cohort: list[tuple[str, Mapping[str, Any], Mapping[str, Any] | None, bool]] = []
    for candidate_id, candidate in candidates.items():
        identity = identities.get(candidate_id)
        if not isinstance(identity, Mapping) or identity.get("family_id") != TREND_BREAKOUT_V2.family_id:
            continue
        if candidate.get("final_gate_decision") != "NO_TRADE":
            continue
        if candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
            continue

        evidence = candidate.get("gate_evidence")
        if not isinstance(evidence, Mapping):
            continue
        route = evidence.get("strategy_family_route")
        if not isinstance(route, Mapping):
            continue
        if (
            route.get("activation_state") != "CANDIDATE_LOCKED_NOT_ACTIVE"
            or route.get("candidate_generation_authorized") is not False
            or route.get("execution_enabled") is not False
            or route.get("orders_placed") is not False
        ):
            continue

        confirmation = evidence.get("confirmation")
        risk = evidence.get("risk")
        if not isinstance(confirmation, Mapping) or not isinstance(risk, Mapping):
            continue

        def named_states(section: Mapping[str, Any]) -> dict[str, str] | None:
            rows = section.get("checks")
            if not isinstance(rows, list):
                return None
            states: dict[str, str] = {}
            for row in rows:
                if not isinstance(row, Mapping):
                    return None
                name, state = row.get("name"), row.get("state")
                if not isinstance(name, str) or not name or not isinstance(state, str):
                    return None
                if name in states:
                    return None
                states[name] = state
            return states

        confirmation_states = named_states(confirmation)
        risk_states = named_states(risk)
        if confirmation_states is None or risk_states is None:
            continue
        if (
            confirmation_states.get("candidate_valid") != "PASS"
            or confirmation_states.get("structural_event_present") != "PASS"
            or confirmation_states.get("direction_regime_alignment") != "FAIL"
            or any(
                state != "PASS"
                for name, state in confirmation_states.items()
                if name != "direction_regime_alignment"
            )
        ):
            continue
        if (
            risk_states.get("confirmation_valid") != "FAIL"
            or risk_states.get("risk_reward_gate_passed") not in ("PASS", "FAIL")
            or any(
                state != "PASS"
                for name, state in risk_states.items()
                if name not in ("confirmation_valid", "risk_reward_gate_passed")
            )
        ):
            continue

        outcome = None if candidate_id in duplicate_outcome_ids else outcome_by_candidate.get(candidate_id)
        cohort.append((
            candidate_id,
            candidate,
            outcome,
            risk_states.get("risk_reward_gate_passed") == "PASS",
        ))

    def summarize(rows: list[tuple[str, Mapping[str, Any], Mapping[str, Any] | None, bool]]) -> dict[str, Any]:
        outcome_counts: Counter[str] = Counter()
        direction_counts: Counter[str] = Counter()
        regime_counts: Counter[str] = Counter()
        entry_semantics_counts: Counter[str] = Counter()
        gross_r_values: list[Decimal] = []
        net_r_values: dict[int, list[Decimal]] = {bps: [] for bps in (5, 10, 20, 30)}
        matched_outcomes = 0
        performance_eligible = 0
        preapproval_eligible = 0

        for _, candidate, outcome, _ in rows:
            direction = str(candidate.get("direction") or "UNKNOWN").upper()
            direction_counts[direction] += 1
            evidence = candidate.get("gate_evidence")
            route = evidence.get("strategy_family_route") if isinstance(evidence, Mapping) else {}
            regime_counts[str(route.get("regime") or "UNKNOWN")] += 1
            if outcome is None:
                continue
            matched_outcomes += 1
            outcome_counts[str(outcome.get("outcome") or "UNKNOWN")] += 1
            performance_eligible += outcome.get("performance_eligible") is True
            preapproval_eligible += outcome.get("preapproval_paper_eligible") is True
            entry_semantics_counts[str(outcome.get("entry_semantics") or "UNKNOWN")] += 1
            try:
                entry = Decimal(str(candidate.get("entry")))
                stop = Decimal(str(candidate.get("stop_loss")))
                exit_price = Decimal(str(outcome.get("exit_price")))
            except Exception:
                continue
            risk_distance = abs(entry - stop)
            if risk_distance <= 0 or not entry.is_finite() or not stop.is_finite() or not exit_price.is_finite():
                continue
            if direction == "LONG":
                gross_r = (exit_price - entry) / risk_distance
            elif direction == "SHORT":
                gross_r = (entry - exit_price) / risk_distance
            else:
                continue
            gross_r_values.append(gross_r)
            for bps in net_r_values:
                cost_r = entry * Decimal(bps) / Decimal("10000") / risk_distance
                net_r_values[bps].append(gross_r - cost_r)

        return {
            "candidate_count": len(rows),
            "matched_outcome_count": matched_outcomes,
            "raw_outcome_counts": dict(outcome_counts),
            "gross_r_sample_count": len(gross_r_values),
            "gross_r_sum": round(float(sum(gross_r_values, Decimal("0"))), 4) if gross_r_values else None,
            "gross_r_mean": round(float(sum(gross_r_values, Decimal("0")) / len(gross_r_values)), 4) if gross_r_values else None,
            "illustrative_net_r_mean_by_round_trip_bps": {
                str(bps): round(float(sum(values, Decimal("0")) / len(values)), 4)
                for bps, values in net_r_values.items() if values
            },
            "performance_eligible_outcome_count": performance_eligible,
            "preapproval_paper_eligible_outcome_count": preapproval_eligible,
            "direction_counts": dict(direction_counts),
            "structure_regime_counts": dict(regime_counts),
            "entry_semantics_counts": dict(entry_semantics_counts),
            "candidate_event_ids": [candidate_id for candidate_id, _, _, _ in rows],
            "execution_enabled": False,
            "orders_placed": False,
        }

    three_r_rows = [row for row in cohort if row[3]]
    return {
        "schema": "hes_confirmation_priority_counterfactual_v1",
        "status": "RESEARCH_ONLY_NOT_AUTHORIZED",
        "cohort_rule": (
            "TREND_BREAKOUT only; candidate_valid and structural_event_present PASS; "
            "direction_regime_alignment is the sole confirmation failure; all other "
            "risk checks PASS; report 3R-passing and 3R-failing subsets separately"
        ),
        "candidate_count": len(cohort),
        "risk_3r_pass_count": len(three_r_rows),
        "risk_3r_fail_count": len(cohort) - len(three_r_rows),
        "duplicate_outcome_candidate_count": len(duplicate_outcome_ids),
        "all_candidates": summarize(cohort),
        "risk_3r_pass_candidates": summarize(three_r_rows),
        "risk_3r_fail_candidates": summarize([row for row in cohort if not row[3]]),
        "cost_sensitivity_assumption": (
            "Illustrative round-trip notional bps only; not verified fees, funding, "
            "spread, slippage, borrow, or derivatives contract economics."
        ),
        "performance_acceptance_eligible": False,
        "live_decision_changed": False,
        "risk_floor_3r_preserved": True,
        "execution_enabled": False,
        "orders_placed": False,
    }

def sync_strategy_family_result_journals(
    *,
    candidates_path: str | Path,
    outcomes_path: str | Path,
    output_dir: str | Path,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotently project explicitly attributed candidates/outcomes into two journals."""
    candidates_file = Path(candidates_path)
    outcomes_file = Path(outcomes_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    report_file = Path(report_path) if report_path is not None else destination / "strategy_family_results_report_v1.json"

    candidates = _load_jsonl(candidates_file)
    outcomes = _load_jsonl(outcomes_file)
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

    for candidate_id, candidate in candidate_index.items():
        identity = identities[candidate_id]
        if identity is None:
            continue
        projected[identity["family_id"]].append(_candidate_event(candidate, identity))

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
        projected[identity["family_id"]].append(_outcome_event(outcome, candidate, identity))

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
                continue
            if writer.append_event(event):
                appended[family_id] += 1
                existing_by_id[event["event_id"]] = event
        # Validate the entire family journal after append/replay.
        _journal_summary(path, family_id, profile)

    families = {
        family_id: _journal_summary(destination / FAMILY_FILES[family_id], family_id, profile)
        for family_id, profile in FAMILY_PROFILES.items()
    }
    confirmation_priority = _confirmation_priority_counterfactual_summary(
        candidates=candidate_index,
        outcomes=outcomes,
        identities=identities,
    )
    confirmation_priority["source_ledger_sha256"] = {
        "candidates": logical_sha256(candidates_file) if candidates_file.exists() or has_sealed_segments(candidates_file) else None,
        "outcomes": logical_sha256(outcomes_file) if outcomes_file.exists() or has_sealed_segments(outcomes_file) else None,
    }
    report = {
        "schema": REPORT_SCHEMA,
        "projection_version": PROJECTION_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "canonical_candidates_file": candidates_file.name,
        "canonical_outcomes_file": outcomes_file.name,
        "attribution_policy": "EXPLICIT_VERSIONED_FAMILY_ROUTE_AND_EXACT_CANDIDATE_EVENT_ID_ONLY",
        "unattributed_candidate_count": unattributed_candidates,
        "unattributed_outcome_count": unattributed_outcomes,
        "unmatched_outcome_count": unmatched_outcomes,
        "new_records_appended": appended,
        "families": families,
        "confirmation_priority_counterfactual": confirmation_priority,
        "execution_enabled": False,
        "orders_placed": False,
    }
    _write_report(report_file, report)
    return report
