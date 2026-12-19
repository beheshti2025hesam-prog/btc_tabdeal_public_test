"""Opt-in bridge from witnessed Mother V1 decisions to the independent V2 evidence stream.

This module is deliberately not called by the V1 runtime writer or a scheduler.
It only appends to an explicitly supplied V2 journal after a frozen
preregistration exists. V1 is read-only and remains the source of Mother decisions.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from .forward_journal_v1 import ForwardJournalV1
from .global_market_data_reader_v1 import (
    SPECS,
    SYMBOL,
    SOURCE,
    canonical_market_batch_sha256,
)
from .journal_evidence_contract_v2 import (
    canonical_record_sha256,
    validate_preregistration_record,
)
from .journal_evidence_writer_v2 import JournalEvidenceWriterV2
from .sealed_jsonl_segments_v1 import has_sealed_segments, read_jsonl_records

TIMEFRAMES = ("15m", "1h", "4h")
ARTIFACT_SCHEMA = "hes_journal_evidence_artifact_v2"
_SOURCE_MANIFEST = {
    "schema": "hes_market_source_manifest_v2",
    "venue": "gateio",
    "product": "spot",
    "source": SOURCE,
    "symbol": SYMBOL,
    "timeframes": list(TIMEFRAMES),
    "optional_timeframes": ["1m"],
    "candle_schema": "hes_global_candle_v1",
    "reader_contract": "global_market_data_reader_v1",
    "ledger_paths": {tf: SPECS[tf][1] for tf in TIMEFRAMES},
    "batch_semantics": "last_240_closed_candles_at_mother_observation",
}


def source_manifest() -> tuple[dict[str, Any], str]:
    """Return the immutable source identity and its canonical digest."""
    value = json.loads(json.dumps(_SOURCE_MANIFEST, sort_keys=True))
    reader_path = Path(__file__).with_name("global_market_data_reader_v1.py")
    if reader_path.is_symlink() or not reader_path.is_file():
        raise ValueError("SOURCE_READER_CONTRACT_UNAVAILABLE")
    value["reader_contract_sha256"] = hashlib.sha256(reader_path.read_bytes()).hexdigest()
    return value, canonical_record_sha256(value)


def _utc(value: Any, label: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(label + ":TIMESTAMP_REQUIRED")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(label + ":TIMESTAMP_INVALID") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(label + ":TIMEZONE_REQUIRED")
    return result.astimezone(timezone.utc)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=True, allow_nan=False,
    ).encode("utf-8")


def _safe_artifact_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    if not token:
        raise ValueError("ARTIFACT_ID_INVALID")
    return token[:180]


def _write_artifact(
    artifact_root: Path,
    *,
    artifact_id: str,
    captured_at: str,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Write immutable JSON evidence once; same bytes are idempotent, changes conflict."""
    artifact_root = artifact_root.expanduser()
    if artifact_root.exists() and artifact_root.is_symlink():
        raise ValueError("ARTIFACT_ROOT_SYMLINK_REJECTED")
    artifact_root.mkdir(parents=True, exist_ok=True)
    root = artifact_root.resolve()
    body = {
        "schema": ARTIFACT_SCHEMA,
        "artifact_id": artifact_id,
        "captured_at": captured_at,
        "payload": dict(payload),
    }
    raw = _canonical_bytes(body) + b"\n"
    digest = hashlib.sha256(raw).hexdigest()
    target = root / (_safe_artifact_token(artifact_id) + ".json")
    if target.exists():
        if target.is_symlink() or target.read_bytes() != raw:
            raise ValueError("ARTIFACT_ID_IMMUTABLE_CONFLICT")
    else:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(target, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        except Exception:
            try:
                target.unlink(missing_ok=True)
            finally:
                raise
    return {
        "artifact_id": artifact_id,
        "sha256": digest,
        "captured_at": captured_at,
        "media_type": "application/json",
        "locator": target.resolve().as_uri(),
    }


def _read_exact_market_batches(
    data_root: Path,
    mother_event: Mapping[str, Any],
    *,
    allow_missing: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    gate = mother_event.get("gate_evidence")
    provenance = gate.get("market_data_provenance") if isinstance(gate, Mapping) else None
    observed = _utc(mother_event.get("observed_at"), "MOTHER_OBSERVED_AT")
    if not isinstance(provenance, Mapping):
        if not allow_missing:
            raise ValueError("MOTHER_MARKET_PROVENANCE_MISSING")
        stages = gate.get("stages", []) if isinstance(gate, Mapping) else []
        data_quality = next(
            (dict(row) for row in stages if isinstance(row, Mapping) and row.get("agent") == "data_quality"),
            {"agent": "data_quality", "state": "UNAVAILABLE", "reason_codes": ["MARKET_PROVENANCE_MISSING"]},
        )
        return (
            {"status": "UNAVAILABLE", "reason": "MOTHER_MARKET_PROVENANCE_MISSING"},
            [{
                "timeframe": "unavailable",
                "captured_at": observed.isoformat(),
                "payload": {
                    "schema": "hes_mother_raw_market_input_unavailable_v2",
                    "status": "UNAVAILABLE",
                    "reason": "MOTHER_MARKET_PROVENANCE_MISSING",
                    "source": SOURCE,
                    "symbol": SYMBOL,
                    "observed_at": observed.isoformat(),
                    "data_quality_evidence": data_quality,
                    "raw_candles_included": False,
                },
            }],
        )
    if provenance.get("source") != SOURCE or provenance.get("symbol") != SYMBOL:
        raise ValueError("MOTHER_MARKET_PROVENANCE_IDENTITY_INVALID")
    timeframe_meta = provenance.get("timeframes")
    if not isinstance(timeframe_meta, Mapping):
        raise ValueError("MOTHER_MARKET_TIMEFRAMES_MISSING")

    observed_s = int(observed.timestamp())
    stage_rows = gate.get("stages", []) if isinstance(gate.get("stages"), list) else []
    one_minute_hashes = {
        ref.rsplit(":", 1)[1]
        for stage in stage_rows if isinstance(stage, Mapping)
        for ref in (stage.get("evidence_refs", []) if isinstance(stage.get("evidence_refs"), list) else [])
        if isinstance(ref, str) and ref.startswith("market_batch:1m:sha256:")
    }
    if len(one_minute_hashes) > 1:
        raise ValueError("MOTHER_1M_EVIDENCE_HASH_CONFLICT")
    optional_1m_hash = next(iter(one_minute_hashes), None)
    timeframes = (*TIMEFRAMES, *(("1m",) if optional_1m_hash else ()))
    raw_artifacts: list[dict[str, Any]] = []
    summaries: dict[str, Any] = {}
    for timeframe in timeframes:
        detail = timeframe_meta.get(timeframe) if timeframe != "1m" else None
        if timeframe != "1m" and not isinstance(detail, Mapping):
            raise ValueError("MOTHER_TIMEFRAME_PROVENANCE_MISSING:" + timeframe)
        expected_hash = optional_1m_hash if timeframe == "1m" else detail.get("input_batch_sha256")
        expected_close = None if timeframe == "1m" else detail.get("last_closed_candle_time", detail.get("latest_close_time"))
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError("MOTHER_TIMEFRAME_HASH_MISSING:" + timeframe)
        if timeframe != "1m" and (isinstance(expected_close, bool) or not isinstance(expected_close, int)):
            raise ValueError("MOTHER_TIMEFRAME_CLOSE_TIME_MISSING:" + timeframe)
        seconds, relative = SPECS[timeframe]
        path = data_root / relative
        try:
            path.resolve().relative_to(data_root.resolve())
        except ValueError as exc:
            raise ValueError("MARKET_LEDGER_PATH_ESCAPES_DATA_ROOT:" + timeframe) from exc
        if path.is_symlink() or not (path.is_file() or has_sealed_segments(path)):
            raise ValueError("MARKET_LEDGER_UNAVAILABLE:" + timeframe)
        rows = read_jsonl_records(path, limit=5000, allow_final_no_newline=True)
        eligible = [
            row for row in rows
            if isinstance(row, Mapping)
            and type(row.get("close_time")) is int
            and row["close_time"] <= (observed_s if timeframe == "1m" else expected_close)
        ]
        if not eligible:
            raise ValueError("EXACT_MOTHER_CANDLE_BATCH_NOT_FOUND:" + timeframe)
        if timeframe != "1m" and eligible[-1].get("close_time") != expected_close:
            raise ValueError("EXACT_MOTHER_CANDLE_BATCH_NOT_FOUND:" + timeframe)
        expected_close = eligible[-1]["close_time"] if timeframe == "1m" else expected_close
        batch = eligible[-240:]
        if len(batch) != 240:
            raise ValueError("EXACT_MOTHER_CANDLE_BATCH_INCOMPLETE:" + timeframe)
        if any(
            row.get("source") != SOURCE
            or row.get("symbol") != SYMBOL
            or row.get("timeframe") != timeframe
            or row.get("closed") is not True
            for row in batch
        ):
            raise ValueError("RAW_CANDLE_IDENTITY_INVALID:" + timeframe)
        actual_hash = canonical_market_batch_sha256(batch, limit=240)
        if actual_hash != expected_hash:
            raise ValueError("RAW_CANDLE_BATCH_HASH_MISMATCH:" + timeframe)
        if int(batch[-1]["close_time"]) > observed_s:
            raise ValueError("RAW_CANDLE_CLOSE_AFTER_MOTHER_OBSERVATION:" + timeframe)
        payload = {
            "schema": "hes_mother_raw_market_input_v2",
            "source": SOURCE,
            "symbol": SYMBOL,
            "timeframe": timeframe,
            "ledger_relative_path": relative,
            "batch_limit": 240,
            "batch_sha256": actual_hash,
            "first_open_time": batch[0]["open_time"],
            "last_close_time": batch[-1]["close_time"],
            "rows": batch,
        }
        summaries[timeframe] = {
            "batch_sha256": actual_hash,
            "candle_count": len(batch),
            "first_open_time": batch[0]["open_time"],
            "last_close_time": batch[-1]["close_time"],
        }
        raw_artifacts.append({
            "timeframe": timeframe,
            "captured_at": observed.isoformat(),
            "payload": payload,
        })
    return summaries, raw_artifacts


def _assignment(
    preregistration_event: Mapping[str, Any],
    observed_at: str,
) -> dict[str, Any]:
    payload = preregistration_event["preregistration"]
    observed = _utc(observed_at, "MOTHER_OBSERVED_AT")
    prereg_recorded = _utc(preregistration_event["recorded_at"], "PREREGISTRATION_RECORDED_AT")
    if observed < prereg_recorded:
        raise ValueError("MOTHER_EVENT_PRECEDES_PREREGISTRATION")
    train = payload["train_window"]
    oos = payload["oos_window"]
    train_start, train_end = _utc(train["start"], "TRAIN_START"), _utc(train["end"], "TRAIN_END")
    oos_start, oos_end = _utc(oos["start"], "OOS_START"), _utc(oos["end"], "OOS_END")
    if train_start <= observed <= train_end:
        role, window = "TRAIN", train
    elif oos_start <= observed <= oos_end:
        role, window = "OOS", oos
    else:
        raise ValueError("MOTHER_EVENT_OUTSIDE_PREREGISTERED_WINDOWS")
    result = {
        "role": role,
        "preregistration_id": preregistration_event["preregistration_id"],
        "preregistration_event_id": preregistration_event["event_id"],
        "preregistration_sha256": preregistration_event["preregistration_sha256"],
        "assigned_at": preregistration_event["recorded_at"],
        "window_start": window["start"],
        "window_end": window["end"],
        "purge_gap_seconds": payload["purge_gap_seconds"],
        "evaluation_mode": "LIVE_PROSPECTIVE",
        "evaluation_started_at": observed.isoformat(),
        "oos_window_start": oos["start"],
    }
    result["assignment_sha256"] = canonical_record_sha256(result)
    return result


def _gate_snapshots(
    mother_event: Mapping[str, Any],
    artifact_root: Path,
    *,
    event_token: str,
    captured_at: str,
) -> dict[str, Any]:
    evidence = mother_event.get("gate_evidence")
    if not isinstance(evidence, Mapping):
        raise ValueError("MOTHER_GATE_EVIDENCE_MISSING")
    stages = evidence.get("stages")
    stage_map = {
        row.get("agent"): row for row in stages if isinstance(row, Mapping)
    } if isinstance(stages, list) else {}
    news = evidence.get("news_context")
    news = news if isinstance(news, Mapping) else {}
    gate_payloads = {
        "news": {"news_context": dict(news), "reason_codes": list(news.get("veto_flags", []))},
        "confirmation": {"stage": dict(stage_map.get("confirmation", {})), "consensus": evidence.get("consensus")},
        "risk": {"stage": dict(stage_map.get("risk", {})), "consensus": evidence.get("consensus")},
    }
    result = {}
    for name, payload in gate_payloads.items():
        status = payload["stage"].get("state") if name != "news" else news.get("status", "UNAVAILABLE")
        if not isinstance(status, str) or not status:
            status = "UNAVAILABLE"
        snapshot = _write_artifact(
            artifact_root,
            artifact_id=f"{event_token}-{name}-evidence",
            captured_at=captured_at,
            payload=payload,
        )
        result[name] = {"status": status, "evidence_snapshot": snapshot}
    return result


def _family_evaluation_payload(mother_event: Mapping[str, Any]) -> dict[str, Any]:
    gate = mother_event.get("gate_evidence")
    if not isinstance(gate, Mapping):
        raise ValueError("MOTHER_GATE_EVIDENCE_MISSING")
    proposal = gate.get("strategy_proposal")
    lane = gate.get("strategy_family_paper_lane")
    stages = gate.get("stages")
    consensus = gate.get("consensus")
    decision_stage = next(
        (row for row in stages if isinstance(row, Mapping) and row.get("agent") == "decision"),
        {},
    ) if isinstance(stages, list) else {}
    family_arbitration = decision_stage.get("mother_family_arbitration")
    if isinstance(family_arbitration, Mapping):
        arbitration = dict(family_arbitration)
        arbitration_ref = "mother_family_arbitration_result_sha256:" + canonical_record_sha256(arbitration)
        refs = decision_stage.get("evidence_refs", [])
        if not isinstance(refs, list) or arbitration_ref not in refs:
            raise ValueError("MOTHER_FAMILY_ARBITRATION_EVIDENCE_DIGEST_MISMATCH")
        packet = arbitration.get("arbitration_input")
        decision = arbitration.get("decision")
        if not isinstance(packet, Mapping) or not isinstance(decision, Mapping):
            raise ValueError("MOTHER_FAMILY_ARBITRATION_PACKET_MISSING")
        packet_base = dict(packet)
        packet_digest = packet_base.pop("arbitration_input_sha256", None)
        if not isinstance(packet_digest, str) or canonical_record_sha256(packet_base) != packet_digest:
            raise ValueError("MOTHER_FAMILY_ARBITRATION_INPUT_DIGEST_MISMATCH")
        family_rows = packet.get("family_results")
        if not isinstance(family_rows, list) or not family_rows or packet.get("family_result_count") != len(family_rows):
            raise ValueError("MOTHER_FAMILY_RESULT_ROSTER_INVALID")
        expected_hashes = []
        candidate_hashes = []
        no_trade_hashes = []
        for family_row in family_rows:
            if not isinstance(family_row, Mapping):
                raise ValueError("MOTHER_FAMILY_RESULT_ROSTER_ROW_INVALID")
            result_payload = dict(family_row)
            result_digest = result_payload.pop("result_sha256", None)
            if not isinstance(result_digest, str) or canonical_record_sha256(result_payload) != result_digest:
                raise ValueError("MOTHER_FAMILY_RESULT_DIGEST_MISMATCH")
            expected_hashes.append(result_digest)
            if family_row.get("state") == "CANDIDATE":
                candidate_hashes.append(result_digest)
            elif family_row.get("state") == "NO_TRADE":
                no_trade_hashes.append(result_digest)
            else:
                raise ValueError("MOTHER_FAMILY_RESULT_STATE_INVALID")
        if packet.get("candidate_result_sha256s") != candidate_hashes:
            raise ValueError("MOTHER_FAMILY_CANDIDATE_ROSTER_MISMATCH")
        if packet.get("no_trade_result_sha256s") != no_trade_hashes:
            raise ValueError("MOTHER_FAMILY_NO_TRADE_ROSTER_MISMATCH")
        if any(packet.get(key) is not False for key in (
            "mother_decision_authority", "confirmation_approval", "risk_approval",
            "execution_enabled", "orders_placed",
        )):
            raise ValueError("MOTHER_FAMILY_INPUT_AUTHORITY_BOUNDARY_INVALID")
        if decision.get("consumed_family_result_sha256s") != expected_hashes:
            raise ValueError("MOTHER_FAMILY_RESULT_ROSTER_NOT_FULLY_CONSUMED")
        if mother_event.get("decision") == "NO_TRADE" and decision.get("decision_class") != "NO_TRADE":
            raise ValueError("MOTHER_FINAL_DECISION_ARBITRATION_MISMATCH")
        family_roster = [
            {
                key: row.get(key)
                for key in ("family_id", "family_version", "engine_id", "engine_version",
                            "variant_id", "state", "direction", "first_failure_gate",
                            "reason_codes", "result_sha256")
            }
            for row in family_rows if isinstance(row, Mapping)
        ]
    else:
        arbitration = {
            "status": "UNAVAILABLE",
            "reason_codes": ["FAMILY_ARBITRATION_NOT_PRESENT_IN_V1_EVENT"],
            "execution_enabled": False,
            "orders_placed": False,
        }
        family_roster = []
    return {
        "strategy_proposal": dict(proposal) if isinstance(proposal, Mapping) else {},
        "paper_lane": dict(lane) if isinstance(lane, Mapping) else {},
        "stage_attribution": [dict(row) for row in stages if isinstance(row, Mapping)] if isinstance(stages, list) else [],
        "consensus": dict(consensus) if isinstance(consensus, Mapping) else {},
        "mother_family_arbitration": arbitration,
        "family_result_roster": family_roster,
    }


def _validate_family_result_roster(
    family_evaluations: Mapping[str, Any],
    preregistration_payload: Mapping[str, Any],
) -> None:
    family_rows = family_evaluations.get("family_result_roster", [])
    if not isinstance(family_rows, list):
        raise ValueError("MOTHER_FAMILY_RESULT_ROSTER_INVALID")
    preregistered = preregistration_payload.get("families", [])
    if not isinstance(preregistered, list):
        raise ValueError("MOTHER_PREREGISTERED_FAMILY_ROSTER_INVALID")
    for row in family_rows:
        if not isinstance(row, Mapping):
            raise ValueError("MOTHER_FAMILY_RESULT_ROSTER_ROW_INVALID")
        family_id = row.get("family_id")
        family_version = row.get("family_version")
        variant_id = row.get("variant_id")
        if not any(
            isinstance(registered, Mapping)
            and registered.get("family_id") == family_id
            and registered.get("family_version") == family_version
            and isinstance(registered.get("variant_ids"), list)
            and variant_id in registered["variant_ids"]
            for registered in preregistered
        ):
            raise ValueError("MOTHER_FAMILY_VARIANT_NOT_IN_PREREGISTERED_ROSTER")


def build_mother_v2_records(
    mother_event: Mapping[str, Any],
    *,
    data_root: str | Path,
    artifact_root: str | Path,
    preregistration_event: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Build V2 records from one immutable V1 Mother event; never mutates V1."""
    if mother_event.get("schema") != "hes_mother_decision_journal_event_v1":
        raise ValueError("MOTHER_V1_EVENT_SCHEMA_INVALID")
    if mother_event.get("witness_verified") is not True:
        raise ValueError("MOTHER_WITNESS_NOT_VERIFIED")
    if any(mother_event.get(key) is not False for key in ("execution_enabled", "orders_placed", "outcomes_inferred", "policy_mutation_enabled")):
        raise ValueError("MOTHER_SAFETY_BOUNDARY_VIOLATION")
    source_hashes = mother_event.get("source_hashes")
    if not isinstance(source_hashes, Mapping) or any(
        not isinstance(source_hashes.get(key), str)
        or len(source_hashes[key]) != 64
        or any(ch not in "0123456789abcdef" for ch in source_hashes[key])
        for key in ("mother_snapshot_sha256", "mother_audit_sha256", "mother_trace_id")
    ):
        raise ValueError("MOTHER_SOURCE_HASHES_INVALID")
    if not isinstance(mother_event.get("event_id"), str) or not mother_event["event_id"]:
        raise ValueError("MOTHER_EVENT_ID_MISSING")
    if not isinstance(mother_event.get("gate_evidence"), Mapping):
        raise ValueError("MOTHER_GATE_EVIDENCE_MISSING")
    gate_evidence = mother_event["gate_evidence"]
    if (
        source_hashes["mother_snapshot_sha256"] != gate_evidence.get("snapshot_sha256")
        or source_hashes["mother_audit_sha256"] != gate_evidence.get("audit_sha256")
        or source_hashes["mother_trace_id"] != gate_evidence.get("trace_id")
    ):
        raise ValueError("MOTHER_SOURCE_HASH_BINDING_MISMATCH")
    if mother_event.get("source") != SOURCE or mother_event.get("symbol") != SYMBOL:
        raise ValueError("MOTHER_MARKET_SCOPE_INVALID")
    if mother_event.get("timeframe") != "15m":
        raise ValueError("MOTHER_TIMEFRAME_INVALID")
    decision = mother_event.get("decision")
    if decision not in {"LONG", "SHORT", "NO_TRADE"}:
        raise ValueError("MOTHER_DECISION_INVALID")
    observed_at = _utc(mother_event.get("observed_at"), "MOTHER_OBSERVED_AT").isoformat()
    manifest, manifest_sha = source_manifest()
    validate_preregistration_record(preregistration_event)
    prereg_payload = preregistration_event.get("preregistration")
    if not isinstance(prereg_payload, Mapping):
        raise ValueError("PREREGISTRATION_PAYLOAD_MISSING")
    data_source = prereg_payload.get("data_source")
    if not isinstance(data_source, Mapping) or data_source.get("source_manifest_sha256") != manifest_sha:
        raise ValueError("PREREGISTRATION_SOURCE_MANIFEST_MISMATCH")
    if (
        data_source.get("venue") != "gateio"
        or data_source.get("product") != "spot"
        or data_source.get("symbol") != SYMBOL
        or data_source.get("source") != SOURCE
    ):
        raise ValueError("PREREGISTRATION_SOURCE_IDENTITY_MISMATCH")
    if data_source.get("timeframes") != list(TIMEFRAMES):
        raise ValueError("PREREGISTRATION_TIMEFRAME_ROSTER_MISMATCH")
    assignment = _assignment(preregistration_event, observed_at)

    root = Path(data_root).expanduser().resolve()
    artifacts = Path(artifact_root).expanduser()
    event_token = _safe_artifact_token(str(mother_event.get("event_id") or "mother-event"))
    lane = mother_event.get("gate_evidence", {}).get("strategy_family_paper_lane", {})
    selected = lane.get("selected_candidate") if isinstance(lane, Mapping) else None
    allow_missing = decision == "NO_TRADE" and selected is None
    try:
        summaries, raw_payloads = _read_exact_market_batches(
            root, mother_event, allow_missing=allow_missing,
        )
    except (OSError, ValueError) as exc:
        if not allow_missing:
            raise
        data_quality = next(
            (
                dict(row) for row in mother_event.get("gate_evidence", {}).get("stages", [])
                if isinstance(row, Mapping) and row.get("agent") == "data_quality"
            ),
            {"agent": "data_quality", "state": "UNAVAILABLE", "reason_codes": [str(exc)[:160]]},
        )
        summaries = {"status": "UNAVAILABLE", "reason": str(exc)[:200]}
        raw_payloads = [{
            "timeframe": "unavailable",
            "captured_at": observed_at,
            "payload": {
                "schema": "hes_mother_raw_market_input_unavailable_v2",
                "status": "UNAVAILABLE",
                "reason": str(exc)[:200],
                "source": SOURCE,
                "symbol": SYMBOL,
                "observed_at": observed_at,
                "data_quality_evidence": data_quality,
                "raw_candles_included": False,
            },
        }]
    raw_refs = []
    for item in raw_payloads:
        raw_refs.append(_write_artifact(
            artifacts,
            artifact_id=f"{event_token}-raw-{item['timeframe']}",
            captured_at=item["captured_at"],
            payload=item["payload"],
        ))
    market_payload = {
        "schema": "hes_mother_market_snapshot_v2",
        "mother_event_id": mother_event["event_id"],
        "observed_at": observed_at,
        "mother_snapshot_sha256": source_hashes.get("mother_snapshot_sha256"),
        "source_manifest": manifest,
        "source_manifest_sha256": manifest_sha,
        "timeframe_batches": summaries,
        "raw_input_artifacts": raw_refs,
        "market_regime": mother_event.get("market_regime"),
    }
    market_snapshot = _write_artifact(
        artifacts,
        artifact_id=f"{event_token}-market-snapshot",
        captured_at=observed_at,
        payload=market_payload,
    )
    # The V1 Mother observation is the immutable capture instant. Reusing it
    # makes retries byte-identical instead of changing artifact IDs on replay.
    recorded_iso = observed_at
    gates = _gate_snapshots(
        mother_event, artifacts, event_token=event_token, captured_at=observed_at,
    )
    execution = prereg_payload.get("execution_instrument", {})
    cost_payload = {
        "status": "UNVERIFIED",
        "reason": "NO_VERIFIED_EXECUTION_FEE_OR_SLIPPAGE_EVIDENCE_IN_MOTHER_EVENT",
        "execution_venue_selected": execution.get("venue") not in {"unselected", "UNSELECTED", None},
        "paper_fill_confirmed": False,
        "performance_eligible": False,
        "training_label_eligible": False,
    }
    cost_snapshot = _write_artifact(
        artifacts,
        artifact_id=f"{event_token}-cost-evidence",
        captured_at=recorded_iso,
        payload=cost_payload,
    )
    cost_evidence = {
        "status": "UNVERIFIED",
        "venue": execution.get("venue"),
        "instrument": f"{execution.get('symbol')}_{execution.get('product')}",
        "method": "mother_capture_has_no_verified_execution_fee_or_slippage_artifact",
        "captured_at": recorded_iso,
        "evidence_snapshot": cost_snapshot,
        "fee_schedule_sha256": None,
        "slippage_model_sha256": None,
    }
    mother_event_snapshot = _write_artifact(
        artifacts,
        artifact_id=f"{event_token}-mother-decision",
        captured_at=observed_at,
        payload={
            "schema": "hes_mother_v1_source_event_v2",
            "source_schema": mother_event.get("schema"),
            "source_event_id": mother_event.get("event_id"),
            "source_event_sha256": canonical_record_sha256(dict(mother_event)),
            "source_event": dict(mother_event),
        },
    )
    decision_evidence = {
        "decision_id": str(mother_event["event_id"]),
        "decision_class": "APPROVED" if decision in {"LONG", "SHORT"} else "NO_TRADE",
        "decision_sha256": canonical_record_sha256(dict(mother_event)),
        "evidence_snapshot": mother_event_snapshot,
    }
    common = {
        "schema": "hes_journal_evidence_contract_v2",
        "contract_version": "2.0.0",
        "recorded_at": recorded_iso,
        "observed_at": observed_at,
        "symbol": SYMBOL,
        "timeframe": "15m",
        "source": SOURCE,
        "mother_decision": decision_evidence,
        "gate_evidence": gates,
        "market_snapshot": market_snapshot,
        "raw_inputs": raw_refs,
        "cost_evidence": cost_evidence,
        "dataset_assignment": assignment,
        "source_manifest_sha256": manifest_sha,
    }
    result: list[dict[str, Any]] = []
    if selected is not None:
        if not isinstance(selected, Mapping):
            raise ValueError("MOTHER_SELECTED_CANDIDATE_INVALID")
        family_id = mother_event.get("strategy_family_id")
        family_version = mother_event.get("strategy_family_version")
        variant_id = selected.get("variant_id")
        if not all(isinstance(v, str) and v for v in (family_id, family_version, variant_id)):
            raise ValueError("MOTHER_FAMILY_ID_VERSION_OR_VARIANT_ID_MISSING")
        route = selected.get("strategy_family_route")
        if (
            selected.get("paper_candidate_generation_authorized") is not True
            or selected.get("decision_authority") is not False
            or selected.get("risk_gate_bypass") is not False
            or selected.get("execution_enabled") is not False
            or selected.get("orders_placed") is not False
            or not isinstance(route, Mapping)
            or route.get("family_id") != family_id
            or route.get("family_version") != family_version
            or route.get("paper_candidate_generation_authorized") is not True
            or route.get("candidate_generation_authorized") is not False
            or route.get("execution_enabled") is not False
            or route.get("orders_placed") is not False
        ):
            raise ValueError("MOTHER_SELECTED_CANDIDATE_AUTHORITY_BOUNDARY_INVALID")
        roster = prereg_payload.get("families", [])
        if not any(
            row.get("family_id") == family_id
            and row.get("family_version") == family_version
            and variant_id in row.get("variant_ids", [])
            for row in roster if isinstance(row, Mapping)
        ):
            raise ValueError("MOTHER_FAMILY_VARIANT_NOT_IN_PREREGISTERED_ROSTER")
        candidate_id = f"candidate-v2:{event_token}"
        result.append({
            **common,
            "event_id": candidate_id,
            "event_type": "CANDIDATE",
            "family": {
                "family_id": family_id,
                "family_version": family_version,
                "variant_id": variant_id,
            },
            "candidate_evidence": dict(selected),
        })
    elif decision in {"LONG", "SHORT"}:
        raise ValueError("DIRECTIONAL_MOTHER_DECISION_WITHOUT_FAMILY_CANDIDATE")

    if decision == "NO_TRADE":
        family_evaluations = _family_evaluation_payload(mother_event)
        _validate_family_result_roster(family_evaluations, prereg_payload)
        family_evaluations["evidence_snapshot"] = _write_artifact(
            artifacts,
            artifact_id=f"{event_token}-family-evaluations",
            captured_at=observed_at,
            payload=family_evaluations,
        )
        no_trade = {
            **common,
            "event_id": f"no-trade-v2:{event_token}",
            "event_type": "NO_TRADE",
            "family_evaluations": family_evaluations,
        }
        result.append(no_trade)
    if not result:
        raise ValueError("MOTHER_EVENT_HAS_NO_V2_RESEARCH_RECORD")
    return result


def capture_mother_event_v2(
    mother_event: Mapping[str, Any],
    *,
    data_root: str | Path,
    v2_journal_path: str | Path,
    artifact_root: str | Path,
    preregistration_id: str,
) -> dict[str, Any]:
    """Append one V1 Mother event to the separate V2 stream after preregistration."""
    writer = JournalEvidenceWriterV2(v2_journal_path)
    persisted = writer._read_events()
    matches = [
        row for row in persisted
        if row.get("event_type") == "PREREGISTRATION"
        and row.get("preregistration_id") == preregistration_id
    ]
    if len(matches) != 1:
        raise ValueError("MOTHER_V2_PREREGISTRATION_NOT_PERSISTED")
    records = build_mother_v2_records(
        mother_event,
        data_root=data_root,
        artifact_root=artifact_root,
        preregistration_event=matches[0],
    )
    appended = []
    for record in records:
        if record["event_type"] == "CANDIDATE":
            appended.append(writer.append_candidate(record))
        else:
            appended.append(writer.append_no_trade(record))
    return {
        "schema": "hes_mother_journal_v2_adapter_result",
        "status": "RECORDED" if any(appended) else "ALREADY_RECORDED",
        "mother_event_id": mother_event["event_id"],
        "v2_event_ids": [row["event_id"] for row in records],
        "event_types": [row["event_type"] for row in records],
        "appended": appended,
        "v1_mutated": False,
        "execution_enabled": False,
        "orders_placed": False,
    }


def capture_mother_journal_tail_v2(
    v1_journal_path: str | Path,
    *,
    data_root: str | Path,
    v2_journal_path: str | Path,
    artifact_root: str | Path,
    preregistration_id: str,
    limit: int = 500,
) -> dict[str, Any]:
    """Manually bridge recent V1 Mother rows; never backfill pre-preregistration events."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000:
        raise ValueError("MOTHER_V1_TAIL_LIMIT_INVALID")
    v2_writer = JournalEvidenceWriterV2(v2_journal_path)
    prereg_rows = [
        row for row in v2_writer._read_events()
        if row.get("event_type") == "PREREGISTRATION"
        and row.get("preregistration_id") == preregistration_id
    ]
    if len(prereg_rows) != 1:
        raise ValueError("MOTHER_V2_PREREGISTRATION_NOT_PERSISTED")
    validate_preregistration_record(prereg_rows[0])
    prereg_recorded = _utc(prereg_rows[0]["recorded_at"], "PREREGISTRATION_RECORDED_AT")
    v1_path = Path(v1_journal_path).expanduser()
    if v1_path.is_symlink() or not (v1_path.is_file() or has_sealed_segments(v1_path)):
        raise ValueError("MOTHER_V1_JOURNAL_UNAVAILABLE")
    rows = read_jsonl_records(v1_path, limit=limit, allow_final_no_newline=True)
    mother_rows = [
        row for row in rows
        if isinstance(row, Mapping)
        and row.get("schema") == "hes_mother_decision_journal_event_v1"
    ]
    captured = []
    skipped_pre_preregistration = 0
    rejected = []
    for row in mother_rows:
        try:
            observed = _utc(row.get("observed_at"), "MOTHER_OBSERVED_AT")
            if observed < prereg_recorded:
                skipped_pre_preregistration += 1
                continue
            result = capture_mother_event_v2(
                row,
                data_root=data_root,
                v2_journal_path=v2_journal_path,
                artifact_root=artifact_root,
                preregistration_id=preregistration_id,
            )
            captured.append(result)
        except (OSError, ValueError) as exc:
            rejected.append({
                "mother_event_id": row.get("event_id"),
                "reason": str(exc)[:240],
            })
    return {
        "schema": "hes_mother_journal_v2_tail_capture_result",
        "scanned_rows": len(rows),
        "mother_rows": len(mother_rows),
        "captured_or_replayed": len(captured),
        "newly_recorded": sum(1 for item in captured if item["status"] == "RECORDED"),
        "already_recorded": sum(1 for item in captured if item["status"] == "ALREADY_RECORDED"),
        "skipped_pre_preregistration": skipped_pre_preregistration,
        "rejected": rejected,
        "v1_mutated": False,
        "execution_enabled": False,
        "orders_placed": False,
    }
