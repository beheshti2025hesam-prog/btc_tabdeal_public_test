"""Candidate-bound Mother Confirmation/Risk and final Paper eligibility evidence.

This adapter evaluates the exact immutable family result against the same
closed-candle snapshot. It never grants candidate authority or enables execution.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

from core.paper.strategy_v2_execution_gate import PaperExecutionGateV1
from .strategy_gate_pipeline_v1 import evaluate_confirmation_evidence, evaluate_risk_evidence


def _read_map(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return dict(value) if isinstance(value, Mapping) else {}


def evaluate_paper_gate_for_direction_v1(
    *,
    root: str | Path,
    data: Mapping[str, Any],
    structure: Mapping[str, Any],
    precision: Mapping[str, Any],
    recovery: Mapping[str, Any],
    observed_at: datetime,
    direction: str,
    confirmation_state: str,
    risk_state: str,
) -> dict[str, Any]:
    """Re-run the existing Paper gate with candidate-specific direction and gates."""
    if direction not in ("LONG", "SHORT"):
        raise ValueError("MOTHER_CANDIDATE_DIRECTION_INVALID")
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("MOTHER_CANDIDATE_OBSERVED_AT_MUST_BE_AWARE")
    timeframes = data.get("timeframes") if isinstance(data, Mapping) else None
    if not isinstance(timeframes, Mapping) or any(tf not in timeframes for tf in ("15m", "1h", "4h")):
        raise ValueError("MOTHER_CANDIDATE_TIMEFRAMES_REQUIRED")
    now_s = int(observed_at.timestamp())
    seconds = {"15m": 900, "1h": 3600, "4h": 14400}
    clock_safe = all(
        isinstance(timeframes[tf], (list, tuple)) and bool(timeframes[tf])
        and 0 <= now_s - int(timeframes[tf][-1]["close_time"]) <= seconds[tf] * 2
        for tf in seconds
    )
    data_live = data.get("source") == "gateio_public_spot" and data.get("symbol") == "BTC_USDT"
    structure_safe = bool(
        structure.get("status") == "OBSERVED" and structure.get("regime") != "UNKNOWN"
    )
    precision_ready = precision.get("status") == "READY"
    result = PaperExecutionGateV1().evaluate(
        policy=_read_map(Path(root) / "forward/strategy_policy_v2_activation.json"),
        ruleset=_read_map(Path(root) / "forward/strategy_policy_v2_ruleset.json"),
        data_live=data_live,
        structure_safe=structure_safe,
        sequence_safe=True,
        clock_safe=clock_safe,
        health_safe=precision_ready and clock_safe,
        recovery_safe=recovery.get("status") == "VERIFIED",
        proposal_decision=direction,
        confirmation_state=confirmation_state,
        risk_state=risk_state,
        precision_entry_ready=precision_ready,
        execution_enabled=False,
        historical_inputs_allowed=False,
        future_outcomes_allowed=False,
    )
    return result.as_dict()


def evaluate_family_candidate_gates_v1(
    *,
    candidate: Mapping[str, Any],
    batch: Mapping[str, Any],
    data: Mapping[str, Any],
    structure: Mapping[str, Any],
    precision: Mapping[str, Any],
    recovery: Mapping[str, Any],
    root: str | Path,
    news_context: Mapping[str, Any] | None,
    observed_at: datetime,
) -> dict[str, Any]:
    """Produce real Confirmation, Risk and Paper-gate evidence bound to one result."""
    if not isinstance(candidate, Mapping) or candidate.get("state") != "CANDIDATE":
        raise ValueError("MOTHER_FAMILY_CANDIDATE_REQUIRED")
    result_sha = candidate.get("result_sha256")
    manifest_sha = batch.get("input_manifest_sha256")
    if not isinstance(result_sha, str) or len(result_sha) != 64:
        raise ValueError("MOTHER_FAMILY_CANDIDATE_DIGEST_REQUIRED")
    if not isinstance(manifest_sha, str) or len(manifest_sha) != 64:
        raise ValueError("MOTHER_FAMILY_MANIFEST_DIGEST_REQUIRED")
    direction = candidate.get("direction")
    geometry = candidate.get("geometry")
    if direction not in ("LONG", "SHORT") or not isinstance(geometry, Mapping):
        raise ValueError("MOTHER_FAMILY_CANDIDATE_GEOMETRY_REQUIRED")
    try:
        proposal = SimpleNamespace(
            decision=direction, direction=direction,
            entry=geometry["entry"], stop_loss=geometry["stop_loss"],
            take_profit=geometry["take_profit"], rr=geometry.get("rr"),
        )
    except KeyError as exc:
        raise ValueError("MOTHER_FAMILY_CANDIDATE_GEOMETRY_INCOMPLETE") from exc

    confirmation_bundle = evaluate_confirmation_evidence(
        proposal=proposal, structure=structure,
        source=str(batch.get("source")), symbol=str(batch.get("symbol")),
        observed_at=observed_at,
    )
    confirmation = confirmation_bundle["confirmation"]
    news = news_context if isinstance(news_context, Mapping) else {}
    news_status = news.get("status")
    raw_vetoes = news.get("veto_flags", [])
    vetoes = sorted({item for item in raw_vetoes if isinstance(item, str) and item}) if isinstance(raw_vetoes, (list, tuple)) else ["NEWS_VETO_FLAGS_INVALID"]
    if news_status != "READY" and not vetoes:
        vetoes = ["NEWS_CONTEXT_NOT_READY"]
    confirmation_state = confirmation.state if news_status == "READY" and not vetoes else "UNCONFIRMED"
    confirmation_reasons = list(confirmation.reason_codes)
    if confirmation_state == "UNCONFIRMED" and (news_status != "READY" or vetoes):
        confirmation_reasons = list(dict.fromkeys((*confirmation_reasons, *(vetoes or ["NEWS_CONTEXT_NOT_READY"]))))
    risk_confirmation = SimpleNamespace(state=confirmation_state, reason_codes=tuple(confirmation_reasons))
    risk_bundle = evaluate_risk_evidence(
        proposal=proposal, confirmation=risk_confirmation, observed_at=observed_at,
    )
    risk = risk_bundle["risk"]
    confirmation_evidence = {
        "upstream_state": confirmation_state,
        "reason_codes": confirmation_reasons,
        "checks": [
            {"name": check.name, "state": check.state, "evidence_ref": check.evidence_ref}
            for check in confirmation.checks
        ],
        "candidate_result_sha256": result_sha,
        "input_manifest_sha256": manifest_sha,
    }
    risk_evidence = {
        "upstream_state": risk.state if confirmation_state.startswith("CONFIRMED_") else "RISK_REJECTED",
        "reason_codes": list(risk.reason_codes),
        "checks": [
            {"name": check.name, "state": check.state, "evidence_ref": check.evidence_ref}
            for check in risk.checks
        ],
        "candidate_result_sha256": result_sha,
        "input_manifest_sha256": manifest_sha,
    }
    paper_gate = evaluate_paper_gate_for_direction_v1(
        root=root, data=data, structure=structure, precision=precision,
        recovery=recovery, observed_at=observed_at, direction=direction,
        confirmation_state=confirmation_state, risk_state=risk_evidence["upstream_state"],
    )
    return {
        "confirmation": confirmation_evidence,
        "risk": risk_evidence,
        "paper_execution_gate": paper_gate,
        "candidate_result_sha256": result_sha,
        "input_manifest_sha256": manifest_sha,
        "execution_enabled": False,
        "orders_placed": False,
    }
