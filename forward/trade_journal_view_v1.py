"""Read-only projection of the canonical mixed HES trade journal.

Paper candidates/outcomes and Signal Agent decisions share one append-only file.
Only LONG/SHORT/NO_TRADE decision records are projected here; realized outcomes
are never inferred or written back into a decision.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import io
from pathlib import Path
from typing import Any

MAX_LINE_BYTES = 1024 * 1024
MAX_ROWS = 250
_ALLOWED_DECISIONS = {"LONG", "SHORT", "NO_TRADE"}


def _reason_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        return [item for item in value if item]
    raise JournalProjectionError("invalid_reason_codes")


def _market_batch_hashes(record: dict[str, Any]) -> dict[str, str]:
    provenance = record.get("market_data_provenance")
    if provenance is None:
        evidence = record.get("gate_evidence")
        provenance = evidence.get("market_data_provenance") if isinstance(evidence, dict) else None
    if provenance is None:
        return {}
    if not isinstance(provenance, dict):
        raise JournalProjectionError("invalid_market_data_provenance")
    timeframes = provenance.get("timeframes", {})
    if not isinstance(timeframes, dict):
        raise JournalProjectionError("invalid_market_data_timeframes")
    result: dict[str, str] = {}
    for timeframe, batch in timeframes.items():
        if not isinstance(timeframe, str) or not isinstance(batch, dict):
            raise JournalProjectionError("invalid_market_data_timeframe_record")
        digest = batch.get("input_batch_sha256")
        if digest is None:
            continue
        if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest.lower()):
            raise JournalProjectionError("invalid_market_data_batch_sha256")
        result[timeframe] = digest
    return result


def _rejection_stage(record: dict[str, Any]) -> str:
    """Return only a gate stage supported by the immutable decision evidence."""
    explicit = record.get("rejected_at")
    if explicit is not None and not isinstance(explicit, str):
        raise JournalProjectionError("invalid_rejected_at")
    if isinstance(explicit, str) and explicit.strip() and explicit not in {"—", "-", "UNKNOWN"}:
        return explicit
    if record.get("decision") != "NO_TRADE":
        return "—"

    if record.get("proposal_decision") == "NO_TRADE":
        return "STRATEGY_POLICY"

    evidence = record.get("gate_evidence")
    if evidence is not None and not isinstance(evidence, dict):
        raise JournalProjectionError("invalid_gate_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    confirmation = evidence.get("confirmation")
    confirmation = confirmation if isinstance(confirmation, dict) else {}
    risk = evidence.get("risk")
    risk = risk if isinstance(risk, dict) else {}
    confirmation_state = confirmation.get("state") or record.get("confirmation_state")
    risk_state = risk.get("state") or record.get("risk_state")

    proposal = record.get("proposal_decision")
    confirmed = confirmation_state in {"CONFIRMED_LONG", "CONFIRMED_SHORT"}
    if proposal in {"LONG", "SHORT"}:
        if confirmation_state is None:
            return "UNKNOWN"
        if not confirmed:
            return "CONFIRMATION"
        if risk_state is None:
            return "UNKNOWN"
        if risk_state != "RISK_APPROVED":
            return "RISK"
        return "FINAL_POLICY"
    if confirmation_state and not confirmed:
        return "CONFIRMATION"
    if confirmed and risk_state and risk_state != "RISK_APPROVED":
        return "RISK"
    return "UNKNOWN"


def _gate_summary(record: dict[str, Any]) -> dict[str, Any]:
    evidence = record.get("gate_evidence")
    if evidence is not None and not isinstance(evidence, dict):
        raise JournalProjectionError("invalid_gate_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    result: dict[str, Any] = {
        "strategy_state": record.get("proposal_decision") or record.get("signal_state") or "UNKNOWN",
        "strategy_reason_codes": _reason_list(record.get("proposal_reasons")),
    }
    for name in ("confirmation", "risk"):
        stage = evidence.get(name)
        stage = stage if isinstance(stage, dict) else {}
        checks = stage.get("checks")
        checks = checks if isinstance(checks, list) else []
        result[name] = {
            "state": stage.get("state") or record.get(name + "_state") or "UNKNOWN",
            "reason_codes": _reason_list(stage.get("reason_codes")),
            "failed_checks": [
                item.get("name") for item in checks
                if isinstance(item, dict) and item.get("state") == "FAIL" and isinstance(item.get("name"), str)
            ],
            "unknown_checks": [
                item.get("name") for item in checks
                if isinstance(item, dict) and item.get("state") == "UNKNOWN" and isinstance(item.get("name"), str)
            ],
        }
    return result


def _range_research_observation(record: dict[str, Any]) -> dict[str, Any] | None:
    """Project only a validated, non-authorizing Range observer from Mother evidence."""
    evidence = record.get("gate_evidence")
    lane = evidence.get("strategy_family_paper_lane") if isinstance(evidence, dict) else None
    families = lane.get("research_families") if isinstance(lane, dict) else None
    family = families.get("range_mean_reversion") if isinstance(families, dict) else None
    observation = family.get("observation") if isinstance(family, dict) else None
    if not isinstance(observation, dict):
        return None

    def blocked(reason: str) -> dict[str, Any]:
        return {
            "schema": "hes_range_research_observation_v1",
            "observer_status": "BLOCKED",
            "reason_codes": [reason],
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }

    if observation.get("schema") == "hes_range_direct_engine_evaluation_v1":
        candidate = family.get("candidate") if isinstance(family, dict) else None
        gates = family.get("shadow_gates") if isinstance(family, dict) else None
        if observation.get("observer_status") != "DIRECT_ENGINE":
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_STATUS_INVALID")
        if (
            observation.get("family_id") != "range_mean_reversion"
            or observation.get("family_version") != "hes-range-mean-reversion-v2.0.0-research"
            or observation.get("policy_version") != "2.0.0-research"
            or observation.get("source") != "gateio_public_spot"
            or observation.get("symbol") != "BTC_USDT"
            or observation.get("timeframe") != "15m"
        ):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_SCOPE_INVALID")
        stamp = observation.get("observed_at")
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00")) if isinstance(stamp, str) else None
        except ValueError:
            parsed = None
        if parsed is None or parsed.tzinfo is None or parsed.utcoffset() is None:
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_TIMESTAMP_INVALID")
        hashes = observation.get("input_window_sha256")
        if not isinstance(hashes, dict) or set(hashes) != {"15m", "1h", "4h"} or not all(
            isinstance(hashes.get(tf), str) and len(hashes[tf]) == 64
            and all(char in "0123456789abcdef" for char in hashes[tf])
            for tf in ("15m", "1h", "4h")
        ):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_INPUT_HASH_INVALID")
        snapshot_hash = observation.get("snapshot_sha256")
        if not isinstance(snapshot_hash, str) or len(snapshot_hash) != 64 or any(
            char not in "0123456789abcdef" for char in snapshot_hash
        ):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_SNAPSHOT_HASH_INVALID")
        if (
            observation.get("research_only") is not True
            or not isinstance(observation.get("cost_model_verified"), bool)
            or any(observation.get(key) is not False for key in (
                "candidate_generation_authorized", "confirmation_approved",
                "risk_approved", "execution_enabled", "orders_placed",
            ))
        ):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_AUTHORITY_VIOLATION")
        if not isinstance(candidate, dict) or candidate.get("state") != observation.get("state"):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_CANDIDATE_INVALID")
        if not isinstance(gates, dict) or any(gates.get(key) is not False for key in (
            "candidate_generation_authorized", "paper_candidate_generation_authorized",
            "decision_authority", "execution_enabled", "orders_placed",
            "capital_mutated", "venue_adapter_called",
        )):
            return blocked("JOURNAL_RANGE_DIRECT_ENGINE_GATES_INVALID")
        return {
            "schema": "hes_range_direct_engine_evaluation_v1",
            "observer_status": "DIRECT_ENGINE",
            "family_id": "range_mean_reversion",
            "family_version": "hes-range-mean-reversion-v2.0.0-research",
            "policy_version": "2.0.0-research",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "15m",
            "observed_at": parsed.astimezone(timezone.utc).isoformat(),
            "state": observation.get("state"),
            "direction": observation.get("direction"),
            "reason_codes": _reason_list(observation.get("reason_codes")),
            "input_window_sha256": dict(hashes),
            "snapshot_sha256": snapshot_hash,
            "input_window_candles": dict(observation.get("input_window_candles", {})),
            "feature_snapshot": dict(observation.get("feature_snapshot", {}))
            if isinstance(observation.get("feature_snapshot"), dict) else {},
            "candidate": dict(candidate),
            "shadow_gates": dict(gates),
            "research_only": True,
            "cost_model_verified": observation.get("cost_model_verified"),
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }

    if observation.get("schema") != "hes_range_research_observation_v1":
        return blocked("JOURNAL_RANGE_OBSERVATION_SCHEMA_INVALID")
    if observation.get("observer_status") != "VERIFIED":
        return blocked("JOURNAL_RANGE_OBSERVATION_NOT_VERIFIED")
    observation_id = observation.get("observation_id")
    if (
        not isinstance(observation_id, str)
        or not observation_id.startswith("hes-range-observation-")
        or len(observation_id) != len("hes-range-observation-") + 64
        or any(char not in "0123456789abcdef" for char in observation_id[-64:])
    ):
        return blocked("JOURNAL_RANGE_OBSERVATION_ID_INVALID")
    if (
        observation.get("family_id") != "range_mean_reversion"
        or observation.get("family_version") != "hes-range-mean-reversion-v2.0.0-research"
        or observation.get("policy_version") != "2.0.0-research"
        or observation.get("source") != "gateio_public_spot"
        or observation.get("symbol") != "BTC_USDT"
        or observation.get("timeframe") != "15m"
    ):
        return blocked("JOURNAL_RANGE_OBSERVATION_SCOPE_INVALID")
    stamp = observation.get("observed_at")
    if not isinstance(stamp, str):
        return blocked("JOURNAL_RANGE_OBSERVATION_TIMESTAMP_INVALID")
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return blocked("JOURNAL_RANGE_OBSERVATION_TIMESTAMP_INVALID")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return blocked("JOURNAL_RANGE_OBSERVATION_TIMESTAMP_INVALID")
    state = observation.get("state")
    direction = observation.get("direction")
    if state not in {"NO_CANDIDATE", "RESEARCH_CANDIDATE"}:
        return blocked("JOURNAL_RANGE_OBSERVATION_STATE_INVALID")
    if (state == "NO_CANDIDATE" and direction != "NONE") or (
        state == "RESEARCH_CANDIDATE" and direction not in {"LONG", "SHORT"}
    ):
        return blocked("JOURNAL_RANGE_OBSERVATION_DIRECTION_INVALID")
    reasons = observation.get("reason_codes")
    if not isinstance(reasons, list) or not reasons or not all(
        isinstance(value, str) and value for value in reasons
    ):
        return blocked("JOURNAL_RANGE_OBSERVATION_REASONS_INVALID")
    hashes = observation.get("input_window_sha256")
    if not isinstance(hashes, dict) or set(hashes) != {"15m", "1h", "4h"} or not all(
        isinstance(hashes.get(tf), str)
        and len(hashes[tf]) == 64
        and all(char in "0123456789abcdef" for char in hashes[tf])
        for tf in ("15m", "1h", "4h")
    ):
        return blocked("JOURNAL_RANGE_OBSERVATION_INPUT_HASH_INVALID")
    if observation.get("research_only") is not True or observation.get("cost_model_verified") is not False:
        return blocked("JOURNAL_RANGE_OBSERVATION_RESEARCH_FLAGS_INVALID")
    for key in (
        "candidate_generation_authorized", "confirmation_approved",
        "risk_approved", "execution_enabled", "orders_placed",
    ):
        if observation.get(key) is not False:
            return blocked("JOURNAL_RANGE_OBSERVATION_AUTHORITY_VIOLATION")
    return {
        "schema": "hes_range_research_observation_v1",
        "observer_status": "VERIFIED",
        "observation_id": observation_id,
        "family_id": "range_mean_reversion",
        "family_version": "hes-range-mean-reversion-v2.0.0-research",
        "policy_version": "2.0.0-research",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "timeframe": "15m",
        "observed_at": parsed.astimezone(timezone.utc).isoformat(),
        "state": state,
        "direction": direction,
        "reason_codes": list(reasons),
        "input_window_sha256": dict(hashes),
        "research_only": True,
        "cost_model_verified": False,
        "candidate_generation_authorized": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def _decision_verification(event_id: str, observed_at: datetime, records: dict[str, dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Classify NO_TRADE only when a matured, gate-qualified, instrument-verified counterfactual exists."""
    row = records.get(event_id)
    if row is None:
        age = max(0.0, (now - observed_at).total_seconds())
        state = "PENDING" if age < 24 * 3600 else "VALIDATION_PENDING"
        return {"state": state, "icon": "…", "label": state, "missed_profit": "UNKNOWN", "horizon": "24h", "reason": "MATURITY_RECORD_NOT_AVAILABLE"}
    if row.get("validation_status") != "VALIDATED_24H":
        return {"state": "PENDING", "icon": "…", "label": "PENDING · incomplete forward coverage", "missed_profit": "UNKNOWN", "horizon": "24h", "reason": "INCOMPLETE_FORWARD_COVERAGE"}
    qualification = row.get("gate_qualification") if isinstance(row.get("gate_qualification"), dict) else {}
    candidate = row.get("independent_candidate_attribution") if isinstance(row.get("independent_candidate_attribution"), dict) else {}
    shadow = row.get("structure_only_shadow") if isinstance(row.get("structure_only_shadow"), dict) else {}
    h24 = shadow.get("horizons", {}).get("24h", {}) if isinstance(shadow.get("horizons"), dict) else {}
    qualified = (
        qualification.get("status") == "QUALIFIED"
        and qualification.get("geometry_valid") is True
        and qualification.get("confirmation_state") in {"CONFIRMED_LONG", "CONFIRMED_SHORT"}
        and qualification.get("risk_state") == "RISK_APPROVED"
        and candidate.get("candidate_generation_authorized") is True
        and shadow.get("candidate_valid_pass") is True
        and shadow.get("economic_status") == "EXECUTION_INSTRUMENT_VERIFIED"
    )
    if not qualified:
        potential = h24.get("outcome_class") == "SHADOW_TARGET_HIT"
        return {
            "state": "POTENTIAL_ONLY" if potential else "NOT_CLASSIFIABLE",
            "icon": "~" if potential else "—",
            "label": "POTENTIAL ONLY · rejected/unqualified setup" if potential else "NOT CLASSIFIABLE · gate not qualified",
            "missed_profit": "POTENTIAL_NOT_COUNTED" if potential else "NOT_ESTABLISHED",
            "horizon": "24h",
            "reason": "GATE_OR_EXECUTION_INSTRUMENT_EVIDENCE_INCOMPLETE",
        }
    outcome = h24.get("outcome_class")
    complete = h24.get("observed_1m_candles") == h24.get("expected_1m_candles") and h24.get("ambiguous_same_candle") is False
    if not complete:
        return {"state": "PENDING", "icon": "…", "label": "PENDING · 24h evidence incomplete", "missed_profit": "UNKNOWN", "horizon": "24h", "reason": "INCOMPLETE_OR_AMBIGUOUS_HORIZON"}
    if outcome == "SHADOW_STOP_HIT":
        return {"state": "CORRECT", "icon": "✓", "label": "CORRECT · avoided-loss hypothesis", "missed_profit": "NO", "horizon": "24h", "reason": "QUALIFIED_SETUP_WOULD_HAVE_HIT_STOP"}
    if outcome == "SHADOW_TARGET_HIT":
        return {"state": "INCORRECT", "icon": "✕", "label": "INCORRECT · missed-profit hypothesis", "missed_profit": "YES_HYPOTHETICAL", "horizon": "24h", "reason": "QUALIFIED_SETUP_WOULD_HAVE_HIT_TARGET"}
    return {"state": "NOT_CLASSIFIABLE", "icon": "—", "label": "NOT CLASSIFIABLE · no decisive barrier", "missed_profit": "NOT_ESTABLISHED", "horizon": "24h", "reason": "NO_DECISIVE_24H_OUTCOME"}


def _load_matured_verifications(path: str | Path | None) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    file_path = Path(path)
    if not file_path.exists():
        return {}
    if file_path.is_symlink() or not file_path.is_file():
        raise JournalProjectionError("matured_verification_not_regular_file")
    result: dict[str, dict[str, Any]] = {}
    with file_path.open("rb") as handle:
        for line_no, raw in enumerate(handle, 1):
            if len(raw) > MAX_LINE_BYTES or not raw.endswith(b"\n"):
                raise JournalProjectionError(f"invalid_matured_record:{line_no}")
            try:
                row = json.loads(raw.decode("utf-8", errors="strict"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise JournalProjectionError(f"invalid_matured_json:{line_no}") from exc
            if not isinstance(row, dict) or row.get("schema") != "hes_matured_no_trade_validation_record_v1":
                raise JournalProjectionError(f"invalid_matured_schema:{line_no}")
            event_id = row.get("event_id")
            if not isinstance(event_id, str) or not event_id or event_id in result:
                raise JournalProjectionError(f"invalid_or_duplicate_matured_event:{line_no}")
            if row.get("execution_enabled") is not False or row.get("orders_placed") is not False or row.get("policy_mutation_enabled") is not False:
                raise JournalProjectionError(f"matured_safety_boundary_violation:{line_no}")
            result[event_id] = row
    return result


class JournalProjectionError(ValueError):
    """The canonical journal cannot safely be projected to the UI."""


def read_decision_journal(
    path: str | Path,
    *,
    limit: int = 50,
    now: datetime | None = None,
    expected_source: str | None = None,
    expected_symbol: str | None = None,
    expected_policy_version: str | None = None,
    require_execution_off: bool = False,
    matured_verification_path: str | Path | None = None,
    _raw_bytes: bytes | None = None,
) -> dict[str, Any]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_ROWS:
        raise JournalProjectionError("invalid_limit")
    file_path = Path(path)
    try:
        if file_path.is_symlink() or not file_path.is_file():
            raise JournalProjectionError("journal_not_a_regular_file")
        size = file_path.stat().st_size
        if _raw_bytes is not None:
            if not isinstance(_raw_bytes, bytes):
                raise JournalProjectionError("journal_bytes_invalid")
            if len(_raw_bytes) != size:
                raise JournalProjectionError("journal_bytes_size_mismatch")
        if size == 0:
            return {"schema": "hes.trade_journal_view.v1", "status": "EMPTY", "count": 0, "decision_count": 0, "events": []}
        if _raw_bytes is None:
            with file_path.open("rb") as handle:
                handle.seek(-1, 2)
                if handle.read(1) != b"\n":
                    raise JournalProjectionError("partial_trailing_record")
        elif not _raw_bytes.endswith(b"\n"):
            raise JournalProjectionError("partial_trailing_record")
    except JournalProjectionError:
        raise
    except OSError as exc:
        raise JournalProjectionError("journal_unavailable") from exc

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise JournalProjectionError("verifier_clock_not_timezone_aware")
    matured = _load_matured_verifications(matured_verification_path)
    events: list[dict[str, Any]] = []
    seen: set[str] = set()
    total_records = 0
    decision_total = 0
    try:
        journal_handle = file_path.open("rb") if _raw_bytes is None else io.BytesIO(_raw_bytes)
        with journal_handle as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                if len(raw_line) > MAX_LINE_BYTES:
                    raise JournalProjectionError(f"record_size_limit_exceeded:{line_no}")
                if not raw_line.endswith(b"\n"):
                    raise JournalProjectionError("partial_trailing_record")
                try:
                    record = json.loads(raw_line.decode("utf-8", errors="strict"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise JournalProjectionError(f"invalid_json:{line_no}") from exc
                if not isinstance(record, dict):
                    raise JournalProjectionError(f"invalid_record_shape:{line_no}")
                total_records += 1
                event_id = record.get("event_id")
                if not isinstance(event_id, str) or not event_id:
                    raise JournalProjectionError(f"missing_event_id:{line_no}")
                if event_id in seen:
                    raise JournalProjectionError(f"duplicate_event:{line_no}")
                seen.add(event_id)
                if record.get("decision") not in _ALLOWED_DECISIONS:
                    continue
                decision_total += 1
                source = record.get("source") or record.get("evidence_source")
                if expected_source is not None and source != expected_source:
                    raise JournalProjectionError(f"unexpected_source:{line_no}")
                if expected_symbol is not None and record.get("symbol") != expected_symbol:
                    raise JournalProjectionError(f"unexpected_symbol:{line_no}")
                if expected_policy_version is not None and record.get("policy_version") != expected_policy_version:
                    raise JournalProjectionError(f"unexpected_policy_version:{line_no}")
                if require_execution_off and (
                    record.get("execution_enabled") is not False or record.get("orders_placed") is not False
                ):
                    raise JournalProjectionError(f"execution_boundary_violation:{line_no}")
                if record.get("outcome") is not None or record.get("closed_at") is not None:
                    raise JournalProjectionError(f"outcome_leakage_in_decision_journal:{line_no}")
                observed_at = record.get("observed_at")
                if not isinstance(observed_at, str):
                    raise JournalProjectionError(f"invalid_timestamp:{line_no}")
                try:
                    parsed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise JournalProjectionError(f"invalid_timestamp:{line_no}") from exc
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    raise JournalProjectionError(f"naive_timestamp:{line_no}")
                if (parsed - current).total_seconds() > 5:
                    raise JournalProjectionError(f"future_timestamp:{line_no}")
                rejected_at = _rejection_stage(record)
                if record.get("decision_gate") is not None and not isinstance(record.get("decision_gate"), str):
                    raise JournalProjectionError(f"invalid_decision_gate:{line_no}")
                decision_gate = record.get("decision_gate")
                if not decision_gate or decision_gate in {"UNKNOWN", "—", "-"}:
                    decision_gate = rejected_at
                reasons = _reason_list(record.get("reason_codes"))
                if not reasons and rejected_at == "STRATEGY_POLICY":
                    reasons = _reason_list(record.get("proposal_reasons"))
                if not reasons:
                    reasons = _reason_list(record.get("gate_reasons"))
                if not reasons:
                    reasons = _reason_list(record.get("final_gate_reasons"))
                if not reasons and record.get("no_trade_reason"):
                    reasons = str(record["no_trade_reason"]).split("|")
                if not reasons:
                    gate_evidence = record.get("gate_evidence")
                    if isinstance(gate_evidence, dict):
                        stage = gate_evidence.get(rejected_at.lower()) if rejected_at in {"CONFIRMATION", "RISK"} else None
                        if isinstance(stage, dict):
                            reasons = _reason_list(stage.get("reason_codes"))
                if any(not isinstance(reason, str) for reason in reasons):
                    raise JournalProjectionError(f"invalid_reason_codes:{line_no}")
                evidence_source = record.get("evidence_source")
                if not isinstance(evidence_source, (str, list, tuple)):
                    raise JournalProjectionError(f"missing_evidence_source:{line_no}")
                events.append({
                    "event_id": event_id,
                    "observed_at": parsed.astimezone(timezone.utc).isoformat(),
                    "symbol": record.get("symbol", "UNKNOWN"),
                    "timeframe": record.get("timeframe", "UNKNOWN"),
                    "decision": record["decision"],
                    "decision_origin": (
                        "MOTHER" if record.get("service_name") == "mother_runtime_decision_journal_writer"
                        else "STRATEGY_V2" if record.get("service_name") == "strategy_policy_v2_forward_evaluator"
                        else None
                    ),
                    "service_name": record.get("service_name"),
                    "event_schema": record.get("schema"),
                    "direction": record.get("direction", "NONE"),
                    "status": record.get("status", "RECORDED"),
                    "market_regime": record.get("market_regime", "UNKNOWN"),
                    "decision_gate": decision_gate,
                    "rejected_at": rejected_at,
                    "signal_state": record.get("signal_state", "UNKNOWN"),
                    "confirmation_state": record.get("confirmation_state", "UNKNOWN"),
                    "risk_state": record.get("risk_state", "UNKNOWN"),
                    "reason_codes": reasons,
                    "source": source,
                    "product": record.get("product", "UNKNOWN"),
                    "policy_version": record.get("policy_version", "UNKNOWN"),
                    "response_sha256": record.get("response_sha256"),
                    "htf_response_sha256": record.get("htf_response_sha256"),
                    "strategy_family_id": record.get("strategy_family_id") or (
                        record.get("strategy_family_route", {}).get("family_id")
                        if isinstance(record.get("strategy_family_route"), dict) else None
                    ),
                    "strategy_family_version": record.get("strategy_family_version") or (
                        record.get("strategy_family_route", {}).get("family_version")
                        if isinstance(record.get("strategy_family_route"), dict) else None
                    ),
                    "strategy_family_activation_state": record.get("strategy_family_activation_state") or (
                        record.get("strategy_family_route", {}).get("activation_state")
                        if isinstance(record.get("strategy_family_route"), dict) else None
                    ),
                    "strategy_family_context_status": record.get("strategy_family_context_status"),
                    "gate_summary": _gate_summary(record),
                    "range_research_observation": _range_research_observation(record),
                    "market_data_batch_sha256_by_timeframe": _market_batch_hashes(record),
                    "code_release_id": record.get("code_release_id") or (
                        record.get("strategy_run_provenance", {}).get("code_release_id")
                        if isinstance(record.get("strategy_run_provenance"), dict) else None
                    ),
                    "run_id": record.get("run_id") or (
                        record.get("strategy_run_provenance", {}).get("run_id")
                        if isinstance(record.get("strategy_run_provenance"), dict) else None
                    ),
                    "run_manifest_sha256": record.get("run_manifest_sha256") or (
                        record.get("strategy_run_provenance", {}).get("run_manifest_sha256")
                        if isinstance(record.get("strategy_run_provenance"), dict) else None
                    ),
                    "event_sha256": sha256(raw_line.rstrip(b"\r\n")).hexdigest(),
                    "execution": "OFF" if record.get("execution_enabled") is False and record.get("orders_placed") is False else "UNKNOWN",
                    "realized_outcome": "NOT_LINKED",
                    "decision_verification": _decision_verification(event_id, parsed, matured, current) if record["decision"] == "NO_TRADE" else {"state": "PENDING", "icon": "…", "label": "PENDING · paper outcome linkage", "missed_profit": "UNKNOWN", "horizon": "24h", "reason": "DIRECTIONAL_PAPER_OUTCOME_LINK_REQUIRED"},
                })
                if len(events) > MAX_ROWS * 2:
                    events.sort(key=lambda item: (item["observed_at"], item["event_id"]), reverse=True)
                    del events[MAX_ROWS:]
    except JournalProjectionError:
        raise
    except OSError as exc:
        raise JournalProjectionError("journal_unavailable") from exc

    events.sort(key=lambda item: (item["observed_at"], item["event_id"]), reverse=True)
    return {
        "schema": "hes.trade_journal_view.v1",
        "status": "VERIFIED",
        "count": total_records,
        "decision_count": decision_total,
        "events": events[:limit],
        "truncated": total_records > limit,
        "execution_enabled": False,
        "outcomes_inferred": False,
    }


def configured_decision_journal(*, journal_path: str | Path | None = None, limit: int = 50) -> dict[str, Any]:
    configured = os.environ.get("HES_TRADE_JOURNAL_PATH", "").strip()
    path = Path(configured) if configured else Path(journal_path) if journal_path is not None else None
    if path is None or not path.is_file():
        return {
            "schema": "hes.trade_journal_view.v1",
            "status": "NOT_CONFIGURED",
            "count": 0,
            "decision_count": 0,
            "events": [],
            "execution_enabled": False,
            "outcomes_inferred": False,
        }
    matured_path = os.environ.get("HES_MATURED_NO_TRADE_VALIDATION_PATH", "").strip() or (path.parent / "matured_no_trade_validation_v1.jsonl")
    return read_decision_journal(path, limit=limit, matured_verification_path=matured_path)
