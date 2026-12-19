"""Immutable, provenance-bound result envelope for independent HES strategy families.

Transport contract only: a family result is not a Mother decision, confirmation,
risk approval, Paper fill, execution instruction, or order authorization.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from typing import Any, Mapping

SCHEMA = "hes_mother_family_result_v1"
CONTRACT_VERSION = "hes-mother-family-result-v1.0.0"
ALLOWED_STATES = frozenset({"CANDIDATE", "NO_TRADE"})
ALLOWED_DIRECTIONS = frozenset({"LONG", "SHORT"})
ALLOWED_FIRST_FAILURE_GATES = frozenset({
    "DATA_QUALITY", "REGIME", "SETUP", "CONFIRMATION", "NEWS", "RISK",
    "PRECISION", "COST", "POLICY", "NONE",
})
_AUTHORITY_FALSE_FIELDS = (
    "mother_decision_authority", "confirmation_approved", "risk_approved",
    "execution_enabled", "orders_placed",
)


def canonical_sha256(value: Mapping[str, Any]) -> str:
    if not isinstance(value, Mapping):
        raise ValueError("FAMILY_RESULT_MAPPING_REQUIRED")
    try:
        raw = json.dumps(
            dict(value), sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("FAMILY_RESULT_NOT_CANONICAL_JSON") from exc
    return sha256(raw).hexdigest()


def _aware_utc(value: Any, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(field + "_MUST_BE_TIMEZONE_AWARE")
    return value.astimezone(timezone.utc)


def _nonempty(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(field + "_REQUIRED")
    return value


def _finite_positive(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(field + "_MUST_BE_FINITE_POSITIVE")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError(field + "_MUST_BE_FINITE_POSITIVE")
    return result


def build_family_result(
    *,
    family_id: str,
    family_version: str,
    engine_id: str,
    engine_version: str,
    variant_id: str,
    parent_family_id: str | None,
    source: str,
    symbol: str,
    timeframe: str,
    regime: str,
    observed_at: datetime,
    input_manifest_sha256: str,
    state: str,
    direction: str,
    first_failure_gate: str,
    reason_codes: list[str] | tuple[str, ...],
    evidence: Mapping[str, Any],
    geometry: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic family result without granting decision authority."""
    identity = {
        "family_id": _nonempty(family_id, "FAMILY_ID"),
        "family_version": _nonempty(family_version, "FAMILY_VERSION"),
        "engine_id": _nonempty(engine_id, "ENGINE_ID"),
        "engine_version": _nonempty(engine_version, "ENGINE_VERSION"),
        "variant_id": _nonempty(variant_id, "VARIANT_ID"),
        "parent_family_id": (
            _nonempty(parent_family_id, "PARENT_FAMILY_ID")
            if parent_family_id is not None else None
        ),
    }
    source = _nonempty(source, "SOURCE")
    symbol = _nonempty(symbol, "SYMBOL")
    timeframe = _nonempty(timeframe, "TIMEFRAME")
    regime = _nonempty(regime, "REGIME")
    observed = _aware_utc(observed_at, "OBSERVED_AT")
    if (not isinstance(input_manifest_sha256, str) or len(input_manifest_sha256) != 64
            or any(c not in "0123456789abcdef" for c in input_manifest_sha256)):
        raise ValueError("INPUT_MANIFEST_SHA256_INVALID")
    if state not in ALLOWED_STATES:
        raise ValueError("FAMILY_RESULT_STATE_INVALID")
    if direction not in (ALLOWED_DIRECTIONS if state == "CANDIDATE" else {"NONE"}):
        raise ValueError("FAMILY_RESULT_DIRECTION_INVALID")
    if first_failure_gate not in ALLOWED_FIRST_FAILURE_GATES:
        raise ValueError("FIRST_FAILURE_GATE_INVALID")
    if not isinstance(reason_codes, (list, tuple)) or not reason_codes:
        raise ValueError("REASON_CODES_REQUIRED")
    reasons = [_nonempty(code, "REASON_CODE") for code in reason_codes]
    if len(set(reasons)) != len(reasons):
        raise ValueError("REASON_CODES_MUST_BE_UNIQUE")
    if not isinstance(evidence, Mapping) or not evidence:
        raise ValueError("FAMILY_EVIDENCE_REQUIRED")

    normalized_geometry = None
    if state == "CANDIDATE":
        if first_failure_gate != "NONE":
            raise ValueError("CANDIDATE_CANNOT_HAVE_FIRST_FAILURE")
        if not isinstance(geometry, Mapping):
            raise ValueError("CANDIDATE_GEOMETRY_REQUIRED")
        entry = _finite_positive(geometry.get("entry"), "ENTRY")
        stop = _finite_positive(geometry.get("stop_loss"), "STOP_LOSS")
        target = _finite_positive(geometry.get("take_profit"), "TAKE_PROFIT")
        rr = _finite_positive(geometry.get("rr"), "RR")
        if direction == "LONG" and not stop < entry < target:
            raise ValueError("LONG_GEOMETRY_INVALID")
        if direction == "SHORT" and not target < entry < stop:
            raise ValueError("SHORT_GEOMETRY_INVALID")
        risk = abs(entry - stop)
        reward = abs(target - entry)
        computed_rr = reward / risk
        if not math.isclose(rr, computed_rr, rel_tol=1e-6, abs_tol=1e-8):
            raise ValueError("RR_GEOMETRY_MISMATCH")
        normalized_geometry = {
            "entry": entry, "stop_loss": stop, "take_profit": target, "rr": rr,
        }
    else:
        if first_failure_gate == "NONE":
            raise ValueError("NO_TRADE_REQUIRES_FIRST_FAILURE_GATE")
        if geometry is not None:
            raise ValueError("NO_TRADE_MUST_NOT_HAVE_CANDIDATE_GEOMETRY")

    base = {
        "schema": SCHEMA,
        "contract_version": CONTRACT_VERSION,
        **identity,
        "source": source, "symbol": symbol, "timeframe": timeframe,
        "regime": regime, "observed_at": observed.isoformat(),
        "input_manifest_sha256": input_manifest_sha256,
        "state": state, "direction": direction,
        "first_failure_gate": first_failure_gate,
        "reason_codes": reasons,
        "evidence": dict(evidence),
        "geometry": normalized_geometry,
        "mother_decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
    digest = canonical_sha256(base)
    return {**base, "result_sha256": digest}


def validate_family_result(result: Any) -> tuple[bool, str | None]:
    if not isinstance(result, dict):
        return False, "FAMILY_RESULT_MAPPING_REQUIRED"
    if result.get("schema") != SCHEMA or result.get("contract_version") != CONTRACT_VERSION:
        return False, "FAMILY_RESULT_SCHEMA_INVALID"
    digest = result.get("result_sha256")
    base = {key: value for key, value in result.items() if key != "result_sha256"}
    try:
        if canonical_sha256(base) != digest:
            return False, "FAMILY_RESULT_DIGEST_MISMATCH"
    except ValueError:
        return False, "FAMILY_RESULT_NOT_CANONICAL"
    if any(result.get(key) is not False for key in _AUTHORITY_FALSE_FIELDS):
        return False, "FAMILY_RESULT_AUTHORITY_BOUNDARY_VIOLATION"
    try:
        observed = datetime.fromisoformat(str(result["observed_at"]).replace("Z", "+00:00"))
        rebuilt = build_family_result(
            family_id=result["family_id"],
            family_version=result["family_version"],
            engine_id=result["engine_id"],
            engine_version=result["engine_version"],
            variant_id=result["variant_id"],
            parent_family_id=result.get("parent_family_id"),
            source=result["source"],
            symbol=result["symbol"],
            timeframe=result["timeframe"],
            regime=result["regime"],
            observed_at=observed,
            input_manifest_sha256=result["input_manifest_sha256"],
            state=result["state"],
            direction=result["direction"],
            first_failure_gate=result["first_failure_gate"],
            reason_codes=result["reason_codes"],
            evidence=result["evidence"],
            geometry=result.get("geometry"),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, "FAMILY_RESULT_SEMANTIC_VALIDATION_FAILED"
    if rebuilt != result:
        return False, "FAMILY_RESULT_SEMANTIC_VALIDATION_FAILED"
    return True, None
