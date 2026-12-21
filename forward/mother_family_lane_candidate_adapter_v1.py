"""Bind the existing fully-gated Paper Lane candidate into Mother's immutable roster.

This adapter grants no final decision authority. It only translates the lane's
explicit Paper-candidate-generation permission into a provenance-bound family
result after rechecking the lane, candidate, veto, precision and snapshot facts.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from .mother_family_evaluation_adapter_v1 import family_input_manifest_sha256
from .mother_family_result_contract_v1 import build_family_result, validate_family_result
from .strategy_family_paper_lane_v1 import LANE_VERSION

VERSION = "hes-mother-family-lane-candidate-adapter-v1.0.0"
WRAPPER_FAMILY_ID = "strategy_family_paper_lane"
WRAPPER_ENGINE_ID = "strategy_family_paper_lane_v1"


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _check_evidence(value: Any, label: str) -> dict[str, Any]:
    checks = value.get("checks") if isinstance(value, Mapping) else None
    if not isinstance(checks, list) or not checks:
        raise ValueError(label + "_CHECK_EVIDENCE_REQUIRED")
    reason_codes = value.get("reason_codes", []) if isinstance(value, Mapping) else []
    if not isinstance(reason_codes, list) or any(not isinstance(code, str) or not code for code in reason_codes):
        raise ValueError(label + "_REASON_CODES_INVALID")
    normalized = []
    for check in checks:
        if not isinstance(check, Mapping):
            raise ValueError(label + "_CHECK_EVIDENCE_INVALID")
        if not all(isinstance(check.get(key), str) and check.get(key).strip()
                   for key in ("name", "state", "evidence_ref")):
            raise ValueError(label + "_CHECK_EVIDENCE_INVALID")
        if check.get("state") != "PASS":
            raise ValueError(label + "_CHECK_NOT_PASSED")
        normalized.append(dict(check))
    return {"state": value.get("state"), "reason_codes": list(reason_codes),
            "checks": normalized}


def adapt_selected_lane_candidate(
    *,
    lane: Mapping[str, Any],
    batch: Mapping[str, Any],
    input_manifest: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Return one immutable family result, or None when the lane has no candidate."""
    if not isinstance(lane, Mapping) or lane.get("schema") != "hes_strategy_family_paper_lane_v1":
        raise ValueError("LANE_CANDIDATE_SCHEMA_REQUIRED")
    if not isinstance(batch, Mapping) or batch.get("schema") != "hes_mother_family_evaluation_batch_v1":
        raise ValueError("FAMILY_BATCH_SCHEMA_REQUIRED")
    if not isinstance(input_manifest, Mapping):
        raise ValueError("FAMILY_INPUT_MANIFEST_REQUIRED")

    selected = lane.get("selected_candidate")
    if selected is None:
        if lane.get("eligible_candidate_count", 0) not in (0, None):
            raise ValueError("LANE_ELIGIBLE_CANDIDATE_MISSING")
        return None
    if not isinstance(selected, Mapping):
        raise ValueError("LANE_SELECTED_CANDIDATE_INVALID")

    rows = lane.get("candidates")
    if not isinstance(rows, list) or not rows:
        raise ValueError("LANE_CANDIDATE_ROSTER_REQUIRED")
    eligible = [
        row for row in rows
        if isinstance(row, Mapping)
        and row.get("status") == "CONFIRMED_RISK_APPROVED_PAPER_ONLY"
        and row.get("paper_candidate_generation_authorized") is True
        and row.get("decision_authority") is False
        and row.get("execution_enabled") is False
        and row.get("orders_placed") is False
    ]
    if len(eligible) != 1 or dict(eligible[0]) != dict(selected):
        raise ValueError("LANE_CANDIDATE_NOT_UNIQUE_OR_NOT_FULLY_GATED")
    if lane.get("eligible_candidate_count") != 1 or lane.get("candidate_count") != len(rows):
        raise ValueError("LANE_CANDIDATE_COUNTS_MISMATCH")
    if lane.get("selected_candidate_id") != selected.get("event_id"):
        raise ValueError("LANE_SELECTED_CANDIDATE_ID_MISMATCH")
    if lane.get("lane_version") != LANE_VERSION:
        raise ValueError("LANE_VERSION_UNSUPPORTED")
    if lane.get("paper_lane_activation_state") != "PAPER_SHADOW_ACTIVE":
        raise ValueError("LANE_PAPER_SHADOW_NOT_ACTIVE")
    if lane.get("status") != "CONFIRMED_RISK_APPROVED_PAPER_ONLY":
        raise ValueError("LANE_STATUS_NOT_FULLY_GATED")
    if lane.get("paper_candidate_generation_authorized") is not True:
        raise ValueError("LANE_PAPER_CANDIDATE_PERMISSION_REQUIRED")
    if lane.get("decision_authority") is not False:
        raise ValueError("LANE_DECISION_AUTHORITY_FORBIDDEN")
    if lane.get("execution_enabled") is not False or lane.get("orders_placed") is not False:
        raise ValueError("LANE_EXECUTION_AUTHORITY_FORBIDDEN")

    source = batch.get("source")
    symbol = batch.get("symbol")
    timeframe = batch.get("timeframe")
    observed_at = batch.get("observed_at")
    manifest_sha = batch.get("input_manifest_sha256")
    if (source, symbol, timeframe) != ("gateio_public_spot", "BTC_USDT", "15m"):
        raise ValueError("LANE_CANONICAL_MARKET_IDENTITY_REQUIRED")
    if not isinstance(observed_at, str) or not isinstance(manifest_sha, str):
        raise ValueError("FAMILY_BATCH_PROVENANCE_REQUIRED")
    try:
        batch_observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("FAMILY_BATCH_OBSERVED_AT_INVALID") from exc
    if batch_observed.tzinfo is None or batch_observed.utcoffset() is None:
        raise ValueError("FAMILY_BATCH_OBSERVED_AT_MUST_BE_AWARE")
    if lane.get("input_manifest_sha256") != manifest_sha or selected.get("input_manifest_sha256") != manifest_sha:
        raise ValueError("LANE_FAMILY_INPUT_MANIFEST_MISMATCH")
    if family_input_manifest_sha256(input_manifest) != manifest_sha:
        raise ValueError("LANE_INPUT_MANIFEST_DIGEST_MISMATCH")
    if input_manifest.get("source") != source or input_manifest.get("symbol") != symbol:
        raise ValueError("LANE_INPUT_MANIFEST_IDENTITY_MISMATCH")
    if input_manifest.get("observed_at") != observed_at:
        raise ValueError("LANE_INPUT_MANIFEST_TIME_MISMATCH")
    manifest_rows = input_manifest.get("timeframes")
    rows_15m = manifest_rows.get("15m") if isinstance(manifest_rows, Mapping) else None
    if not isinstance(rows_15m, list) or not rows_15m or not isinstance(rows_15m[-1], Mapping):
        raise ValueError("LANE_INPUT_MANIFEST_15M_CANDLES_REQUIRED")
    candidate_observed_at = selected.get("candidate_observed_at")
    if (isinstance(candidate_observed_at, bool) or not isinstance(candidate_observed_at, int)
            or candidate_observed_at != rows_15m[-1].get("timestamp")):
        raise ValueError("LANE_CANDIDATE_CANDLE_SNAPSHOT_MISMATCH")

    if (selected.get("schema") != "hes_strategy_family_paper_candidate_v1"
            or selected.get("source") != source or selected.get("symbol") != symbol
            or selected.get("setup_timeframe") != timeframe
            or selected.get("precision_timeframe") != "1m"
            or selected.get("paper_lane_activation_state") != "PAPER_SHADOW_ACTIVE"):
        raise ValueError("LANE_CANDIDATE_MARKET_IDENTITY_MISMATCH")
    direction = selected.get("direction")
    if direction not in ("LONG", "SHORT"):
        raise ValueError("LANE_CANDIDATE_DIRECTION_INVALID")
    route = _mapping(selected.get("strategy_family_route"))
    parent_family_id = selected.get("parent_family_id")
    source_family_id = selected.get("family_id")
    if (parent_family_id != "trend_breakout"
            or source_family_id not in ("indicator_strategy", "trend_breakout")
            or route.get("family_id") != parent_family_id
            or route.get("paper_candidate_generation_authorized") is not True
            or route.get("candidate_generation_authorized") is not False
            or route.get("execution_enabled") is not False
            or route.get("orders_placed") is not False):
        raise ValueError("LANE_ROUTER_PAPER_PERMISSION_INVALID")

    if selected.get("market_regime") not in ("BULLISH", "BEARISH"):
        raise ValueError("LANE_CANDIDATE_REGIME_INVALID")
    consensus = _mapping(selected.get("regime_consensus"))
    if consensus.get("status") != "ALIGNED" or consensus.get("direction") != direction:
        raise ValueError("LANE_REGIME_CONSENSUS_NOT_ALIGNED")
    if selected.get("news_context_status") != "READY" or selected.get("news_veto_flags") not in ([], ()):
        raise ValueError("LANE_NEWS_VETO_OR_UNKNOWN")
    if selected.get("precision_entry_1m_ready") is not True:
        raise ValueError("LANE_1M_PRECISION_NOT_READY")
    if selected.get("decision_authority") is not False or selected.get("risk_gate_bypass") is not False:
        raise ValueError("LANE_AUTHORITY_BOUNDARY_VIOLATION")
    if selected.get("execution_enabled") is not False or selected.get("orders_placed") is not False:
        raise ValueError("LANE_EXECUTION_BOUNDARY_VIOLATION")

    confirmation = _check_evidence(selected.get("confirmation"), "LANE_CONFIRMATION")
    risk = _check_evidence(selected.get("risk"), "LANE_RISK")
    if confirmation["state"] != "CONFIRMED_" + direction:
        raise ValueError("LANE_CANDIDATE_CONFIRMATION_NOT_APPROVED")
    if risk["state"] != "RISK_APPROVED":
        raise ValueError("LANE_CANDIDATE_RISK_NOT_APPROVED")
    risk_data = _mapping(selected.get("risk"))
    if risk_data.get("simulation_only") is not True:
        raise ValueError("LANE_RISK_SIMULATION_EVIDENCE_REQUIRED")
    sizing = risk_data.get("sizing")
    if not isinstance(sizing, Mapping) or sizing.get("approved") is not True:
        raise ValueError("LANE_RISK_SIZING_NOT_APPROVED")

    geometry = {
        "entry": selected.get("reference_price"),
        "stop_loss": selected.get("stop_loss"),
        "take_profit": selected.get("take_profit"),
        "rr": selected.get("rr"),
    }
    reasons = selected.get("reason_codes")
    if not isinstance(reasons, list) or not reasons:
        raise ValueError("LANE_CANDIDATE_REASON_CODES_REQUIRED")

    lane_version = lane.get("lane_version")
    source_family_version = selected.get("family_version")
    source_variant_id = selected.get("variant_id")
    event_id = selected.get("event_id")
    if not all(isinstance(value, str) and value.strip() for value in (
        lane_version, source_family_id, source_family_version, source_variant_id, event_id,
    )):
        raise ValueError("LANE_CANDIDATE_FAMILY_IDENTITY_INCOMPLETE")
    if (not isinstance(selected.get("source_engine_research_only"), bool)
            or not isinstance(selected.get("source_engine_candidate_generation_authorized"), bool)):
        raise ValueError("LANE_SOURCE_ENGINE_AUTHORITY_EVIDENCE_REQUIRED")

    result = build_family_result(
        family_id=WRAPPER_FAMILY_ID,
        family_version=lane_version,
        engine_id=WRAPPER_ENGINE_ID,
        engine_version=lane_version,
        variant_id=source_variant_id,
        parent_family_id=parent_family_id,
        source=source,
        symbol=symbol,
        timeframe=timeframe,
        regime=str(selected.get("market_regime")),
        observed_at=datetime.fromisoformat(observed_at.replace("Z", "+00:00")),
        input_manifest_sha256=manifest_sha,
        state="CANDIDATE",
        direction=direction,
        first_failure_gate="NONE",
        reason_codes=reasons,
        evidence={
            "adapter_version": VERSION,
            "lane_event_id": event_id,
            "lane_version": lane_version,
            "candidate_generation_authorized": True,
            "paper_candidate_generation_authorized": True,
            "engine_candidate_generation_authorized": False,
            "research_only": False,
            "source_family_id": source_family_id,
            "source_family_version": source_family_version,
            "source_variant_id": source_variant_id,
            "source_engine_research_only": selected.get("source_engine_research_only"),
            "source_engine_candidate_generation_authorized": selected.get(
                "source_engine_candidate_generation_authorized"
            ),
            "paper_lane_scope_only": True,
            "live_signal_generation_authorized": False,
            "source_manifest_sha256": manifest_sha,
            "candidate_observed_at": candidate_observed_at,
            "regime_consensus": dict(consensus),
            "indicator_regimes": dict(selected.get("indicator_regimes", {})),
            "confirmation": confirmation,
            "risk": risk,
            "news_context_status": "READY",
            "news_veto_flags": [],
            "precision_entry_1m_ready": True,
            "authority": {
                "mother_decision_authority": False,
                "confirmation_approved": False,
                "risk_approved": False,
                "execution_enabled": False,
                "orders_placed": False,
            },
        },
        geometry=geometry,
    )
    valid, reason = validate_family_result(result)
    if not valid:
        raise ValueError("LANE_ADAPTED_FAMILY_RESULT_INVALID:" + str(reason))
    return result
