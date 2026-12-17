"""Project confirmed Paper ledger closes into the canonical outcome journal.

This module never infers fills from OHLC candles or candidate records. Only a
validated OPENED+CLOSED ledger pair can produce a Paper outcome.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, localcontext
import hashlib
import json
from typing import Any

from .strategy_v2_run_provenance_v1 import (
    validate_run_manifest, source_manifest_sha256, verify_run_manifest_sources,
 )

LEDGER_SCHEMA = "hes_paper_position_event_v1"
OPENED = "PAPER_POSITION_OPENED"
CLOSED = "PAPER_POSITION_CLOSED"
MIN_FEE_BPS_PER_SIDE = Decimal("11")
MIN_SLIPPAGE_BPS_PER_SIDE = Decimal("5")


class PaperOutcomeProjectionError(ValueError):
    """Invalid or incomplete Paper ledger evidence; projection must fail closed."""


def _decimal(value: Any, field: str, *, allow_zero: bool = False) -> Decimal:
    if isinstance(value, bool):
        raise PaperOutcomeProjectionError(field + "_INVALID")
    try:
        result = Decimal(str(value))
    except Exception as exc:
        raise PaperOutcomeProjectionError(field + "_INVALID") from exc
    if not result.is_finite():
        raise PaperOutcomeProjectionError(field + "_INVALID")
    if result < 0 if allow_zero else result <= 0:
        raise PaperOutcomeProjectionError(field + "_OUT_OF_RANGE")
    return result


def _timestamp(value: Any, field: str) -> tuple[datetime, int]:
    if not isinstance(value, str):
        raise PaperOutcomeProjectionError(field + "_INVALID")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PaperOutcomeProjectionError(field + "_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperOutcomeProjectionError(field + "_TIMEZONE_REQUIRED")
    return parsed, int(parsed.timestamp())


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical_sha256(value: Mapping[str, Any]) -> str:
    try:
        raw = json.dumps(
            dict(value), sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise PaperOutcomeProjectionError("CANONICAL_SOURCE_HASH_INVALID") from exc
    return _sha256(raw)


def _valid_sha(value: Any) -> bool:
    return (
        isinstance(value, str) and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value.lower())
    )


def _verified_run_manifest(
    candidate: Mapping[str, Any],
    run_manifest_rows: Sequence[Mapping[str, Any]],
    run_manifest_roots: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    """Verify candidate identity against exactly one immutable, self-hashed run manifest."""
    run_id = candidate.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        return None
    matches = [
        row for row in run_manifest_rows
        if isinstance(row, Mapping) and row.get("run_id") == run_id
    ]
    if len(matches) != 1:
        return None
    manifest = matches[0]
    if not validate_run_manifest(manifest):
        return None
    release_id = manifest.get("code_release_id")
    root = run_manifest_roots.get(release_id) if isinstance(run_manifest_roots, Mapping) else None
    if root is None or not verify_run_manifest_sources(manifest, root):
        return None
    if (
        candidate.get("run_manifest_sha256") != manifest.get("run_manifest_sha256")
        or candidate.get("source_manifest_sha256") != source_manifest_sha256(manifest)
        or candidate.get("code_release_id") != manifest.get("code_release_id")
        or candidate.get("service_name") != manifest.get("service_name")
        or candidate.get("policy_version") != manifest.get("policy_version")
        or candidate.get("source_hashes") != manifest.get("source_hashes")
    ):
        return None
    if any(candidate.get(key) != value for key, value in manifest["source_hashes"].items()):
        return None
    return manifest


def _costs_verified(
    evidence: Any, *, expected_execution_venue: str | None,
    expected_market_type: str | None, expected_symbol: str,
    fee_bps: Decimal, slippage_bps: Decimal,
) -> bool:
    if not isinstance(evidence, Mapping):
        return False
    return bool(
        evidence.get("status") == "VERIFIED"
        and evidence.get("costs_verified") is True
        and isinstance(expected_execution_venue, str) and expected_execution_venue
        and evidence.get("execution_venue") == expected_execution_venue
        and isinstance(expected_market_type, str) and expected_market_type
        and evidence.get("market_type") == expected_market_type
        and evidence.get("symbol") == expected_symbol
        and _valid_sha(evidence.get("fee_schedule_sha256"))
        and _valid_sha(evidence.get("slippage_evidence_sha256"))
        and _decimal(evidence.get("fee_stress_bps_per_side"), "EVIDENCE_FEE_BPS") >= MIN_FEE_BPS_PER_SIDE
        and _decimal(evidence.get("slippage_stress_bps_per_side"), "EVIDENCE_SLIPPAGE_BPS") >= MIN_SLIPPAGE_BPS_PER_SIDE
        and fee_bps >= _decimal(evidence.get("fee_stress_bps_per_side"), "EVIDENCE_FEE_BPS")
        and slippage_bps >= _decimal(evidence.get("slippage_stress_bps_per_side"), "EVIDENCE_SLIPPAGE_BPS")
    )


def project_closed_paper_positions(
    *,
    ledger_entries: Sequence[tuple[Mapping[str, Any], bytes]],
    candidate_rows: Sequence[Mapping[str, Any]],
    activation_watermark_epoch: int,
    expected_source: str,
    expected_symbol: str,
    expected_timeframe: str,
    fee_fraction_per_side: Any,
    slippage_fraction_per_side: Any,
    cost_model_evidence: Mapping[str, Any] | None = None,
    run_manifest_rows: Sequence[Mapping[str, Any]] = (),
    run_manifest_roots: Mapping[str, Any] | None = None,
    expected_execution_venue: str | None = None,
    expected_market_type: str | None = None,
) -> list[dict[str, Any]]:
    """Return one deterministic outcome per post-watermark closed Paper position."""
    if type(activation_watermark_epoch) is not int or activation_watermark_epoch <= 0:
        raise PaperOutcomeProjectionError("ACTIVATION_WATERMARK_INVALID")
    if not all(isinstance(x, str) and x for x in (expected_source, expected_symbol, expected_timeframe)):
        raise PaperOutcomeProjectionError("EXPECTED_SCOPE_INVALID")

    fee = _decimal(fee_fraction_per_side, "FEE_FRACTION")
    slippage = _decimal(slippage_fraction_per_side, "SLIPPAGE_FRACTION")
    fee_bps = fee * Decimal("10000")
    slippage_bps = slippage * Decimal("10000")
    if fee_bps < MIN_FEE_BPS_PER_SIDE:
        raise PaperOutcomeProjectionError("PAPER_FEE_STRESS_FLOOR_NOT_MET")
    if slippage_bps < MIN_SLIPPAGE_BPS_PER_SIDE:
        raise PaperOutcomeProjectionError("PAPER_SLIPPAGE_STRESS_FLOOR_NOT_MET")

    candidates: dict[str, Mapping[str, Any]] = {}
    for candidate in candidate_rows:
        if not isinstance(candidate, Mapping):
            raise PaperOutcomeProjectionError("CANDIDATE_ROW_INVALID")
        candidate_id = candidate.get("candidate_event_id") or candidate.get("event_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise PaperOutcomeProjectionError("CANDIDATE_EVENT_ID_INVALID")
        if candidate_id in candidates:
            raise PaperOutcomeProjectionError("DUPLICATE_CANDIDATE_EVENT_ID")
        candidates[candidate_id] = candidate

    opened: dict[str, tuple[Mapping[str, Any], str]] = {}
    closed: dict[str, tuple[Mapping[str, Any], str]] = {}
    seen_event_ids: set[str] = set()
    for item in ledger_entries:
        if not isinstance(item, tuple) or len(item) != 2:
            raise PaperOutcomeProjectionError("LEDGER_ENTRY_INVALID")
        row, raw = item
        if not isinstance(row, Mapping):
            raise PaperOutcomeProjectionError("LEDGER_ROW_INVALID")
        if not isinstance(raw, bytes):
            raise PaperOutcomeProjectionError("LEDGER_RAW_BYTES_REQUIRED")
        if row.get("schema") != LEDGER_SCHEMA:
            raise PaperOutcomeProjectionError("LEDGER_SCHEMA_MISMATCH")
        event_id = row.get("event_id")
        position_id = row.get("position_id")
        if not isinstance(event_id, str) or not event_id:
            raise PaperOutcomeProjectionError("LEDGER_EVENT_ID_INVALID_OR_DUPLICATE")
        if not isinstance(position_id, str) or not position_id:
            raise PaperOutcomeProjectionError("LEDGER_POSITION_ID_INVALID")
        kind = row.get("event_type")
        # Prefer position lifecycle errors when the duplicate is the same OPEN/CLOSE
        # record; retain the event-ID guard for cross-position or cross-kind reuse.
        if kind == OPENED and position_id in opened:
            raise PaperOutcomeProjectionError("DUPLICATE_POSITION_OPEN")
        if kind == CLOSED and position_id in closed:
            raise PaperOutcomeProjectionError("DUPLICATE_POSITION_CLOSE")
        if event_id in seen_event_ids:
            raise PaperOutcomeProjectionError("LEDGER_EVENT_ID_INVALID_OR_DUPLICATE")
        seen_event_ids.add(event_id)
        event_hash = _sha256(raw)
        if kind == OPENED:
            opened[position_id] = (row, event_hash)
        elif kind == CLOSED:
            closed[position_id] = (row, event_hash)
        else:
            raise PaperOutcomeProjectionError("LEDGER_EVENT_TYPE_INVALID")

    for position_id in closed:
        if position_id not in opened:
            raise PaperOutcomeProjectionError("CLOSE_WITHOUT_OPEN")

    cost_evidence = dict(cost_model_evidence or {})
    costs_verified = _costs_verified(
        cost_evidence,
        expected_execution_venue=expected_execution_venue,
        expected_market_type=expected_market_type,
        expected_symbol=expected_symbol,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    cost_model_status = "VERIFIED" if costs_verified else "CONSERVATIVE_STRESS_NOT_VERIFIED"
    fee_schedule_sha256 = cost_evidence.get("fee_schedule_sha256") if costs_verified else None
    slippage_evidence_sha256 = cost_evidence.get("slippage_evidence_sha256") if costs_verified else None
    cost_assumption_sha = _canonical_sha256({
        "fee_fraction_per_side": str(fee),
        "slippage_fraction_per_side": str(slippage),
        "cost_model_evidence": cost_evidence,
        "expected_execution_venue": expected_execution_venue,
        "expected_market_type": expected_market_type,
        "symbol": expected_symbol,
    })

    projected: list[dict[str, Any]] = []
    for position_id, (close_row, close_hash) in sorted(closed.items()):
        open_row, open_hash = opened[position_id]
        _, opened_epoch = _timestamp(open_row.get("opened_at"), "OPENED_AT")
        _, closed_epoch = _timestamp(close_row.get("closed_at"), "CLOSED_AT")
        if closed_epoch < opened_epoch:
            raise PaperOutcomeProjectionError("CLOSE_BEFORE_OPEN")
        # Never backfill positions opened before the explicit activation watermark.
        if opened_epoch <= activation_watermark_epoch:
            continue

        candidate_id = open_row.get("source_event_id")
        candidate = candidates.get(candidate_id) if isinstance(candidate_id, str) else None
        if candidate is None:
            raise PaperOutcomeProjectionError("PAPER_CANDIDATE_NOT_FOUND")
        if not isinstance(run_manifest_rows, Sequence) or isinstance(run_manifest_rows, (str, bytes)):
            raise PaperOutcomeProjectionError("RUN_MANIFEST_ROWS_INVALID")
        verified_run_manifest = _verified_run_manifest(
            candidate, run_manifest_rows, run_manifest_roots
        )
        candidate_time = candidate.get("candidate_time")
        if type(candidate_time) is not int or candidate_time <= activation_watermark_epoch:
            raise PaperOutcomeProjectionError("PRE_ACTIVATION_CANDIDATE_REJECTED")
        if not (
            candidate.get("preapproval_paper_eligible") is True
            and candidate.get("execution_enabled") is False
            and candidate.get("orders_placed") is False
            and candidate.get("source") == expected_source
            and candidate.get("symbol") == expected_symbol
            and candidate.get("timeframe", expected_timeframe) == expected_timeframe
        ):
            raise PaperOutcomeProjectionError("PAPER_CANDIDATE_SCOPE_OR_AUTHORITY_INVALID")
        if not (candidate_time <= opened_epoch <= candidate_time + 1):
            raise PaperOutcomeProjectionError("PAPER_OPEN_NOT_NEXT_BAR")
        side = open_row.get("side")
        if side not in ("LONG", "SHORT") or candidate.get("direction") != side:
            raise PaperOutcomeProjectionError("PAPER_SIDE_CANDIDATE_MISMATCH")
        if (
            open_row.get("symbol") != expected_symbol
            or open_row.get("timeframe") != expected_timeframe
            or _decimal(open_row.get("stop_price"), "STOP_PRICE")
                != _decimal(candidate.get("stop_loss"), "CANDIDATE_STOP")
            or _decimal(open_row.get("take_profit"), "TAKE_PROFIT")
                != _decimal(candidate.get("take_profit"), "CANDIDATE_TAKE_PROFIT")
        ):
            raise PaperOutcomeProjectionError("PAPER_POSITION_CANDIDATE_MISMATCH")

        quantity = _decimal(open_row.get("quantity"), "QUANTITY")
        entry = _decimal(open_row.get("entry_price"), "ENTRY_PRICE")
        stop = _decimal(open_row.get("stop_price"), "STOP_PRICE")
        target = _decimal(open_row.get("take_profit"), "TAKE_PROFIT")
        entry_fee = _decimal(open_row.get("entry_fee"), "ENTRY_FEE", allow_zero=True)
        exit_price = _decimal(close_row.get("exit_price"), "EXIT_PRICE")
        exit_fee = _decimal(close_row.get("exit_fee"), "EXIT_FEE", allow_zero=True)
        if side == "LONG" and not stop < entry < target:
            raise PaperOutcomeProjectionError("LONG_FILL_GEOMETRY_INVALID")
        if side == "SHORT" and not target < entry < stop:
            raise PaperOutcomeProjectionError("SHORT_FILL_GEOMETRY_INVALID")

        with localcontext() as ctx:
            ctx.prec = 80
            gross_pnl = quantity * (
                exit_price - entry if side == "LONG" else entry - exit_price
            )
            net_pnl = gross_pnl - entry_fee - exit_fee
            risk_per_unit = abs(entry - stop) + entry * fee + stop * (fee + slippage)
            risk_amount = quantity * risk_per_unit
            if risk_amount <= 0:
                raise PaperOutcomeProjectionError("RISK_AMOUNT_INVALID")
            gross_r = gross_pnl / risk_amount
            net_r = net_pnl / risk_amount

        outcome = "wins" if net_pnl > 0 else "losses" if net_pnl < 0 else "flats"
        candidate_hash = _canonical_sha256(candidate)
        source_hashes = dict(candidate.get("source_hashes") or {})
        if any(not _valid_sha(value) for value in source_hashes.values()):
            raise PaperOutcomeProjectionError("CANDIDATE_SOURCE_HASH_INVALID")
        source_hashes.update({
            "candidate_record_sha256": candidate_hash,
            "paper_open_event_sha256": open_hash,
            "paper_close_event_sha256": close_hash,
            "paper_cost_assumption_sha256": cost_assumption_sha,
        })
        close_event_id = str(close_row["event_id"])
        outcome_id = "hes-v2-paper-ledger-outcome-" + hashlib.sha256(
            close_event_id.encode("utf-8")
        ).hexdigest()[:32]
        provenance_complete = bool(
            verified_run_manifest is not None
            and _valid_sha(candidate_hash)
            and _valid_sha(open_hash)
            and _valid_sha(close_hash)
            and _valid_sha(cost_assumption_sha)
        )
        performance_eligible = bool(provenance_complete and costs_verified)
        projected.append({
            "schema": "hes_strategy_policy_v2_paper_outcome",
            "event_id": outcome_id,
            "candidate_event_id": candidate_id,
            "preapproval_paper_eligible": True,
            "policy_version": candidate.get("policy_version"),
            "candidate_time": candidate_time,
            "direction": side,
            "final_gate_decision": candidate.get("final_gate_decision"),
            "performance_eligible": performance_eligible,
            "performance_eligibility_rejection_reason": (
                None if performance_eligible
                else "EXECUTION_COSTS_UNVERIFIED" if not costs_verified
                else "PROVENANCE_INCOMPLETE"
            ),
            "paper_fill_confirmed": True,
            "outcome_semantics": "PAPER_NEXT_BAR_LEDGER_FILL",
            "cost_model_status": cost_model_status,
            "costs_verified": costs_verified,
            "fee_schedule_sha256": fee_schedule_sha256,
            "slippage_evidence_sha256": slippage_evidence_sha256,
            "fee_stress_bps_per_side": float(fee_bps),
            "slippage_stress_bps_per_side": float(slippage_bps),
            "training_label_eligible": False,
            "strategy_family_id": candidate.get("strategy_family_id"),
            "strategy_family_version": candidate.get("strategy_family_version"),
            "strategy_family_activation_state": candidate.get("strategy_family_activation_state"),
            # Keep the exact preregistration binding names used by the OOS verifier.
            # Do not reconstruct or infer these fields from a family label.
            "family_id": candidate.get("family_id", candidate.get("strategy_family_id")),
            "family_version": candidate.get("family_version", candidate.get("strategy_family_version")),
            "strategy_variant_id": candidate.get("strategy_variant_id"),
            "source": expected_source,
            "symbol": expected_symbol,
            "timeframe": expected_timeframe,
            "entry": float(entry),
            "planned_entry": candidate.get("entry"),
            "stop_loss": float(stop),
            "take_profit": float(target),
            "quantity": float(quantity),
            "entry_fee": float(entry_fee),
            "exit_fee": float(exit_fee),
            "estimated_exit_cost": open_row.get("estimated_exit_cost"),
            "gross_pnl_usdt": float(gross_pnl),
            "net_pnl_usdt": float(net_pnl),
            "risk_amount_usdt": float(risk_amount),
            "gross_R": float(gross_r),
            "net_R": float(net_r),
            "outcome": outcome,
            "reason": close_row.get("reason"),
            "outcome_reason": close_row.get("reason"),
            "exit_close_time": close_row.get("closed_at"),
            "exit_close": float(exit_price),
            "exit_price": float(exit_price),
            "resolved_at": close_row.get("closed_at"),
            "paper_position_id": position_id,
            "paper_open_event_id": open_row.get("event_id"),
            "paper_close_event_id": close_event_id,
            "paper_open_event_sha256": open_hash,
            "paper_close_event_sha256": close_hash,
            "source_hashes": source_hashes,
            "run_id": candidate.get("run_id"),
            "code_release_id": candidate.get("code_release_id"),
            "run_manifest_sha256": candidate.get("run_manifest_sha256"),
            "preregistered": candidate.get("preregistered"),
            "preregistration_id": candidate.get("preregistration_id"),
            "preregistration_sha256": candidate.get("preregistration_sha256"),
            "hypothesis_id": candidate.get("hypothesis_id"),
            "source_manifest_sha256": candidate.get("source_manifest_sha256"),
            "hypothesis_status": candidate.get("hypothesis_status"),
            "sample_role": candidate.get("sample_role"),
            "independent_oos": candidate.get("independent_oos"),
            "chronological_purged": candidate.get("chronological_purged"),
            "baseline_match_id": candidate.get("baseline_match_id"),
            "baseline_policy_id": candidate.get("baseline_policy_id"),
            "baseline_evidence_status": candidate.get("baseline_evidence_status"),
            "baseline_observed_at": candidate.get("baseline_observed_at"),
            "baseline_net_R": candidate.get("baseline_net_R"),
            "baseline_source_sha256": candidate.get("baseline_source_sha256"),
            "baseline_evidence_sha256": candidate.get("baseline_evidence_sha256"),
            "oos_assignment_status": candidate.get("oos_assignment_status"),
            "oos_assignment_reason": candidate.get("oos_assignment_reason"),
            "multiple_testing_family": candidate.get("multiple_testing_family"),
            "short_economics_validated": candidate.get("short_economics_validated") is True,
            "run_manifest_verified": verified_run_manifest is not None,
            "run_manifest_sha256": (
                verified_run_manifest.get("run_manifest_sha256")
                if verified_run_manifest is not None else None
            ),
            "source_manifest_sha256": (
                source_manifest_sha256(verified_run_manifest)
                if verified_run_manifest is not None else None
            ),
            "provenance_complete": provenance_complete,
            "provenance_rejection_reason": (
                None if verified_run_manifest is not None else "RUN_MANIFEST_NOT_VERIFIED"
            ),
            "unmatched": 0,
            "unscorable": 0,
            "execution_enabled": False,
            "orders_placed": False,
        })
    return projected
