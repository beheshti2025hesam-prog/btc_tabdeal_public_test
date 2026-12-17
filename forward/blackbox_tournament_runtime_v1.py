"""Continuous, fail-closed Blackbox evidence collection and hypothesis tournament runtime."""
from __future__ import annotations
import fcntl, hashlib, json, math
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping
from .sealed_jsonl_segments_v1 import read_jsonl_records, logical_sha256, has_sealed_segments
from .blackbox_experience_memory_v1 import (
    canonical_sha256, evaluate_hypothesis_tournament,
    build_hypothesis_transition_event, append_hypothesis_events,
)
from .strategy_family_oos_preregistration_v1 import (
    LEDGER_NAME as OOS_PREREGISTRATION_LEDGER,
    BASELINE_LEDGER_NAME as OOS_BASELINE_LEDGER,
    validate_family_oos_preregistration,
    load_matched_baseline_events,
    verify_family_oos_assignment,
)
from .strategy_v2_run_provenance_v1 import (
    validate_run_manifest,
    source_manifest_sha256,
    verify_run_manifest_sources,
)
from .global_market_data_reader_v1 import read_closed_candles

AUDIT_SCHEMA = "hes_blackbox_family_evidence_audit_v1"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists() and not has_sealed_segments(path):
        return []
    return read_jsonl_records(path)


def _sha(path: Path) -> str | None:
    return logical_sha256(path) if path.exists() or has_sealed_segments(path) else None


def _valid_sha(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value.lower())


def _mother_projection_source_error(
    candidate: Mapping[str, Any], mother_events: Mapping[str, Mapping[str, Any]],
) -> str | None:
    """Verify a Mother-family projection against its original witnessed journal event."""
    if candidate.get("attribution_source") != "MOTHER_FAMILY_PAPER_SHADOW":
        return None
    event_id = candidate.get("mother_event_id")
    event = mother_events.get(event_id) if isinstance(event_id, str) else None
    if not isinstance(event, Mapping):
        return "MOTHER_SOURCE_EVENT_MISSING"
    source_hashes = event.get("source_hashes")
    gate = event.get("gate_evidence")
    lane = gate.get("strategy_family_paper_lane") if isinstance(gate, Mapping) else None
    selected = lane.get("selected_candidate") if isinstance(lane, Mapping) else None
    route = selected.get("strategy_family_route") if isinstance(selected, Mapping) else None
    if (
        event.get("schema") != "hes_mother_decision_journal_event_v1"
        or event.get("event_id") != event_id
        or event.get("witness_verified") is not True
        or any(event.get(key) is not False for key in ("execution_enabled", "orders_placed", "outcomes_inferred"))
        or not isinstance(source_hashes, Mapping)
        or not source_hashes
        or not all(_valid_sha(value) for value in source_hashes.values())
        or candidate.get("mother_source_hashes") != source_hashes
        or not _valid_sha(candidate.get("mother_event_sha256"))
        or canonical_sha256(event) != candidate.get("mother_event_sha256")
        or not isinstance(selected, Mapping)
        or not isinstance(route, Mapping)
        or candidate.get("candidate_event_id") != selected.get("event_id")
        or candidate.get("strategy_variant_id") != selected.get("variant_id")
        or candidate.get("family_id") != selected.get("parent_family_id")
        or candidate.get("family_version") != route.get("family_version")
        or candidate.get("direction") != selected.get("direction")
        or candidate.get("entry_semantics") != selected.get("entry_semantics")
        or candidate.get("candidate_time") != selected.get("candidate_observed_at")
        or candidate.get("entry") != (selected.get("reference_price") or selected.get("entry"))
        or candidate.get("stop_loss") != selected.get("stop_loss")
        or candidate.get("take_profit") != selected.get("take_profit")
        or candidate.get("rr") != selected.get("rr")
    ):
        return "MOTHER_SOURCE_EVENT_PROVENANCE_INVALID"
    return None


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _append_immutable(path: Path, rows: list[dict[str, Any]]) -> dict[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"appended": 0, "exact_replays": 0}
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        stream.seek(0)
        existing = {}
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            old = json.loads(line)
            if old.get("schema") != AUDIT_SCHEMA or not old.get("event_id"):
                raise ValueError(f"FAMILY_AUDIT_LEDGER_CORRUPT:{line_no}")
            digest = canonical_sha256(old)
            if old["event_id"] in existing and existing[old["event_id"]] != digest:
                raise ValueError("FAMILY_AUDIT_EVENT_COLLISION")
            existing[old["event_id"]] = digest
        for row in rows:
            digest = canonical_sha256(row)
            prior = existing.get(row["event_id"])
            if prior is not None:
                if prior != digest:
                    raise ValueError("FAMILY_AUDIT_EVENT_CONTENT_CONFLICT")
                counts["exact_replays"] += 1
                continue
            stream.seek(0, 2)
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
            existing[row["event_id"]] = digest
            counts["appended"] += 1
        stream.flush()
    return counts



INDICATOR_FAMILY_ID = "indicator_strategy"
INDICATOR_FAMILY_VERSION = "hes-indicator-strategy-family-v1.0.0"
INDICATOR_VARIANTS = ("trend_confirmation", "momentum_breakout", "range_mean_reversion")
INDICATOR_SHADOW_OUTCOME_SEMANTICS = "INDICATOR_1M_BAR_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL"
INDICATOR_MAX_HOLD_MINUTES = 1440
INDICATOR_COST_ASSUMPTION_BPS = 20


def _indicator_json_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                     allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _indicator_record_sha256(row: Mapping[str, Any]) -> str:
    payload = {key: value for key, value in dict(row).items() if key != "source_record_sha256"}
    return _indicator_json_sha256(payload)


def _indicator_candle_sha256(row: Mapping[str, Any]) -> str:
    return _indicator_json_sha256(row)


def _indicator_path_sha256(rows: list[Mapping[str, Any]]) -> str:
    if not rows:
        raise ValueError("INDICATOR_1M_PATH_EMPTY")
    path_sha = _indicator_candle_sha256(rows[0])
    for row in rows[1:]:
        path_sha = _indicator_json_sha256({
            "previous_path_sha256": path_sha,
            "candle_sha256": _indicator_candle_sha256(row),
        })
    return path_sha


def _indicator_replay_exit(
    rows: list[Mapping[str, Any]], *, direction: str, stop_loss: float,
    take_profit: float, max_hold_minutes: int,
) -> tuple[str, float, int, int] | None:
    """Independently replay the observer's stop-first 1m OHLC exit semantics."""
    for index, row in enumerate(rows):
        open_price=float(row["open"]); high=float(row["high"])
        low=float(row["low"]); close=float(row["close"])
        if direction == "LONG":
            if low <= stop_loss:
                return ("STOP_GAP" if open_price <= stop_loss else "STOP_LOSS",
                        open_price if open_price <= stop_loss else stop_loss,
                        int(row["close_time"]), index)
            if high >= take_profit:
                return ("TAKE_PROFIT_GAP" if open_price >= take_profit else "TAKE_PROFIT",
                        open_price if open_price >= take_profit else take_profit,
                        int(row["close_time"]), index)
        elif direction == "SHORT":
            if high >= stop_loss:
                return ("STOP_GAP" if open_price >= stop_loss else "STOP_LOSS",
                        open_price if open_price >= stop_loss else stop_loss,
                        int(row["close_time"]), index)
            if low <= take_profit:
                return ("TAKE_PROFIT_GAP" if open_price <= take_profit else "TAKE_PROFIT",
                        open_price if open_price <= take_profit else take_profit,
                        int(row["close_time"]), index)
        else:
            return None
        if index >= max_hold_minutes:
            return ("MAX_HOLD_TIMEOUT", close, int(row["close_time"]), index)
    return None


def _collect_indicator_shadow_oos_snapshot(
    base: Path,
    *,
    preregistrations: Mapping[str, Mapping[str, Any]],
    baseline_events: Mapping[str, Mapping[str, Any]],
    run_manifests: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Audit the existing indicator observer as variant-scoped shadow OOS only.

    This lane never contributes performance-eligible outcomes to the tournament.
    It consumes the observer's existing decision/outcome ledgers; no parallel
    candidate journal or order path is created.
    """
    decisions_path = base / "indicator_strategy_forward_paper_journal_v1.jsonl"
    outcomes_path = base / "indicator_strategy_forward_paper_outcomes_v1.jsonl"
    decisions = _read_jsonl(decisions_path)
    outcomes = _read_jsonl(outcomes_path)
    decisions_sha = _sha(decisions_path)
    outcomes_sha = _sha(outcomes_path)
    one_minute_by_open: dict[int, dict[str, Any]] = {}
    one_minute_source_error = None
    one_minute_replay_evidence: list[dict[str, Any]] = []
    if outcomes:
        try:
            one_minute_rows = read_closed_candles(
                "1m", root=base.parent.parent, min_bars=1, limit=None
            )
            one_minute_by_open = {int(row["open_time"]): row for row in one_minute_rows}
        except Exception as exc:
            one_minute_source_error = type(exc).__name__
    candidates: dict[str, dict[str, Any]] = {}
    variant_data = {
        variant: {
            "candidate_count": 0, "outcome_count": 0,
            "legacy_unprovenanced_outcome_count": 0,
            "baseline_event_count": 0,
            "validated_shadow_train_observation_count": 0,
            "validated_shadow_oos_observation_count": 0,
            "economics_ready_oos_observation_count": 0,
            "direction_counts": {}, "outcome_counts": {},
            "validated_oos_direction_counts": {},
            "rejection_reason_counts": {}, "validated_shadow_oos_observation_ids": [],
        } for variant in INDICATOR_VARIANTS
    }
    for row in decisions:
        if row.get("status") != "OPENED":
            continue
        candidate_id = row.get("candidate_event_id") or row.get("event_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            continue
        prior = candidates.get(candidate_id)
        if prior is not None:
            if canonical_sha256(prior) != canonical_sha256(row):
                raise ValueError("INDICATOR_CANDIDATE_EVENT_COLLISION")
            raise ValueError("INDICATOR_DUPLICATE_CANDIDATE_EVENT_ID")
        candidates[candidate_id] = row
        variant = row.get("strategy_variant_id")
        if variant in variant_data:
            variant_data[variant]["candidate_count"] += 1

    train_ids: dict[str, list[str]] = {variant: [] for variant in INDICATOR_VARIANTS}
    oos_ids: dict[str, list[str]] = {variant: [] for variant in INDICATOR_VARIANTS}
    all_reason_counts: dict[str, int] = {}
    outcome_event_ids = set()
    outcome_candidate_ids = set()
    for outcome in outcomes:
        outcome_id = outcome.get("event_id")
        if not isinstance(outcome_id, str) or not outcome_id or outcome_id in outcome_event_ids:
            raise ValueError("INDICATOR_OUTCOME_EVENT_ID_INVALID")
        outcome_event_ids.add(outcome_id)
        linked_candidate_id = outcome.get("candidate_event_id")
        if isinstance(linked_candidate_id, str) and linked_candidate_id:
            if linked_candidate_id in outcome_candidate_ids:
                raise ValueError("INDICATOR_MULTIPLE_OUTCOMES_FOR_CANDIDATE")
            outcome_candidate_ids.add(linked_candidate_id)
        variant = outcome.get("strategy_variant_id")
        if variant not in variant_data:
            variant = "UNKNOWN"
        summary = variant_data.get(variant)
        if summary is not None:
            summary["outcome_count"] += 1
            if (
                not outcome.get("run_id")
                or not outcome.get("source_manifest_sha256")
                or outcome.get("candidate_time") is None
            ):
                summary["legacy_unprovenanced_outcome_count"] += 1
            direction = str(outcome.get("direction", "UNKNOWN"))
            summary["direction_counts"][direction] = summary["direction_counts"].get(direction, 0) + 1
            label = str(outcome.get("outcome", "UNKNOWN"))
            summary["outcome_counts"][label] = summary["outcome_counts"].get(label, 0) + 1
        reasons: list[str] = []
        candidate_id = outcome.get("candidate_event_id")
        candidate = candidates.get(str(candidate_id)) if candidate_id else None
        if candidate is None:
            reasons.append("INDICATOR_CANDIDATE_LINK_MISSING")
            one_minute_replay_evidence.append({
                "candidate_event_id": candidate_id, "status": "CANDIDATE_LINK_MISSING",
            })
        else:
            if candidate.get("event_id") != candidate_id or candidate.get("candidate_event_id") != candidate_id:
                reasons.append("INDICATOR_CANDIDATE_IDENTITY_MISMATCH")
            if candidate.get("status") != "OPENED":
                reasons.append("INDICATOR_CANDIDATE_NOT_OPENED")
            if candidate.get("strategy_family_id") != INDICATOR_FAMILY_ID or candidate.get("strategy_family_version") != INDICATOR_FAMILY_VERSION:
                reasons.append("INDICATOR_CANDIDATE_FAMILY_IDENTITY_MISMATCH")
            if candidate.get("strategy_variant_id") not in INDICATOR_VARIANTS or candidate.get("strategy_variant_id") != outcome.get("strategy_variant_id"):
                reasons.append("INDICATOR_VARIANT_IDENTITY_MISMATCH")
            if candidate.get("direction") not in ("LONG", "SHORT") or candidate.get("direction") != outcome.get("direction"):
                reasons.append("INDICATOR_DIRECTION_MISMATCH")
            if type(candidate.get("candidate_time")) is not int:
                reasons.append("INDICATOR_CANDIDATE_TIME_INVALID")
            if not _valid_sha(candidate.get("source_record_sha256")) or candidate.get("source_record_sha256") != _indicator_record_sha256(candidate):
                reasons.append("INDICATOR_CANDIDATE_SOURCE_RECORD_HASH_INVALID")
            if not _valid_sha(outcome.get("candidate_source_sha256")) or outcome.get("candidate_source_sha256") != candidate.get("source_record_sha256"):
                reasons.append("INDICATOR_CANDIDATE_OUTCOME_HASH_LINK_INVALID")
            candidate_inputs = candidate.get("input_sha256_by_timeframe")
            if not isinstance(candidate_inputs, dict) or set(candidate_inputs) != {"15m", "1h", "4h"} or not all(_valid_sha(v) for v in candidate_inputs.values()):
                reasons.append("INDICATOR_CANDIDATE_INPUT_HASHES_INVALID")
            if outcome.get("input_sha256_by_timeframe") != candidate_inputs:
                reasons.append("INDICATOR_OUTCOME_INPUT_HASHES_MISMATCH")
            entry_1m_sha=candidate.get("entry_1m_candle_sha256")
            if (
                candidate.get("path_provenance_status") != "VERIFIED_CHAIN_V1"
                or not _valid_sha(entry_1m_sha)
                or candidate.get("one_minute_path_sha256") != entry_1m_sha
                or candidate.get("one_minute_candle_count") != 1
                or candidate.get("entry_candle_open_time") != candidate.get("candidate_time")
            ):
                reasons.append("INDICATOR_ENTRY_1M_PATH_PROVENANCE_INVALID")
            if (
                outcome.get("path_provenance_status") != "VERIFIED_CHAIN_V1"
                or outcome.get("entry_1m_candle_sha256") != entry_1m_sha
                or not _valid_sha(outcome.get("exit_1m_candle_sha256"))
                or not _valid_sha(outcome.get("one_minute_path_sha256"))
                or type(outcome.get("one_minute_candle_count")) is not int
                or outcome.get("one_minute_candle_count", 0) < 1
                or (
                    outcome.get("one_minute_candle_count") == 1
                    and outcome.get("one_minute_path_sha256") != entry_1m_sha
                )
                or type(outcome.get("entry_candle_open_time")) is not int
                or outcome.get("entry_candle_open_time") != candidate.get("entry_candle_open_time")
                or type(outcome.get("hold_minutes")) is not int
                or outcome.get("one_minute_candle_count") != outcome.get("hold_minutes") + 1
            ):
                reasons.append("INDICATOR_OUTCOME_1M_PATH_PROVENANCE_INVALID")
            if (
                _finite_number(outcome.get("exit_candle_close_time"))
                and _finite_number(outcome.get("entry_candle_open_time"))
                and (
                    float(outcome.get("exit_candle_close_time")) - float(outcome.get("entry_candle_open_time"))
                ) / 60 != outcome.get("one_minute_candle_count")
            ):
                reasons.append("INDICATOR_OUTCOME_1M_PATH_COUNT_TIME_MISMATCH")
            max_hold = candidate.get("max_hold_minutes")
            if (
                type(max_hold) is not int or max_hold != INDICATOR_MAX_HOLD_MINUTES
                or outcome.get("max_hold_minutes") != max_hold
            ):
                reasons.append("INDICATOR_MAX_HOLD_POLICY_MISMATCH")
            if one_minute_source_error is not None:
                reasons.append("INDICATOR_1M_SOURCE_UNAVAILABLE:" + one_minute_source_error)
                one_minute_replay_evidence.append({
                    "candidate_event_id": candidate_id, "status": "SOURCE_UNAVAILABLE",
                    "error": one_minute_source_error,
                })
            elif (
                type(candidate.get("entry_candle_open_time")) is int
                and type(outcome.get("exit_candle_close_time")) is int
            ):
                entry_open = candidate["entry_candle_open_time"]
                exit_close = outcome["exit_candle_close_time"]
                if (
                    entry_open <= 0 or exit_close <= entry_open
                    or (exit_close-entry_open) % 60
                    or (exit_close-entry_open)//60 > INDICATOR_MAX_HOLD_MINUTES + 1
                ):
                    reasons.append("INDICATOR_1M_PATH_TIME_RANGE_INVALID")
                    one_minute_replay_evidence.append({
                        "candidate_event_id": candidate_id, "status": "INVALID_TIME_RANGE",
                    })
                else:
                    raw_bars = [
                        one_minute_by_open.get(open_time)
                        for open_time in range(entry_open, exit_close, 60)
                    ]
                    if not raw_bars or any(row is None for row in raw_bars):
                        reasons.append("INDICATOR_1M_RAW_CANDLES_MISSING")
                        one_minute_replay_evidence.append({
                            "candidate_event_id": candidate_id, "status": "RAW_CANDLES_MISSING",
                            "expected_count": (exit_close-entry_open)//60,
                        })
                    else:
                        entry_bar_sha = _indicator_candle_sha256(raw_bars[0])
                        exit_bar_sha = _indicator_candle_sha256(raw_bars[-1])
                        path_sha = _indicator_path_sha256(raw_bars)
                        replay_item = {
                            "candidate_event_id": candidate_id, "status": "REPLAYED",
                            "path_sha256": path_sha, "candle_count": len(raw_bars),
                        }
                        if (
                            entry_bar_sha != candidate.get("entry_1m_candle_sha256")
                            or entry_bar_sha != outcome.get("entry_1m_candle_sha256")
                            or exit_bar_sha != outcome.get("exit_1m_candle_sha256")
                            or path_sha != outcome.get("one_minute_path_sha256")
                            or len(raw_bars) != outcome.get("one_minute_candle_count")
                        ):
                            reasons.append("INDICATOR_1M_RAW_PATH_HASH_MISMATCH")
                            replay_item["status"] = "PATH_HASH_MISMATCH"
                        if not _finite_number(candidate.get("entry")) or not math.isclose(
                            float(candidate.get("entry")), float(raw_bars[0]["open"]),
                            rel_tol=1e-12, abs_tol=1e-10,
                        ):
                            reasons.append("INDICATOR_ENTRY_PRICE_DOES_NOT_MATCH_1M_SOURCE")
                        if (
                            not _finite_number(candidate.get("stop_loss"))
                            or not _finite_number(candidate.get("take_profit"))
                            or outcome.get("entry") != candidate.get("entry")
                            or outcome.get("stop_loss") != candidate.get("stop_loss")
                            or outcome.get("take_profit") != candidate.get("take_profit")
                        ):
                            reasons.append("INDICATOR_ENTRY_OR_RISK_GEOMETRY_MISMATCH")
                        expected_exit = None
                        if (
                            _finite_number(candidate.get("stop_loss"))
                            and _finite_number(candidate.get("take_profit"))
                            and type(max_hold) is int and max_hold >= 1
                        ):
                            expected_exit = _indicator_replay_exit(
                                raw_bars, direction=str(candidate.get("direction")),
                                stop_loss=float(candidate["stop_loss"]),
                                take_profit=float(candidate["take_profit"]),
                                max_hold_minutes=max_hold,
                            )
                        if expected_exit is None:
                            reasons.append("INDICATOR_1M_REPLAY_DID_NOT_RESOLVE")
                        else:
                            expected_label, expected_price, expected_close, expected_hold = expected_exit
                            replay_item["replayed_outcome"] = expected_label
                            replay_item["replayed_exit_close_time"] = expected_close
                            if (
                                outcome.get("outcome") != expected_label
                                or not _finite_number(outcome.get("exit_price"))
                                or not math.isclose(float(outcome["exit_price"]), expected_price, rel_tol=1e-12, abs_tol=1e-10)
                                or outcome.get("exit_candle_close_time") != expected_close
                                or outcome.get("hold_minutes") != expected_hold
                            ):
                                reasons.append("INDICATOR_1M_REPLAY_OUTCOME_MISMATCH")
                                replay_item["status"] = "OUTCOME_MISMATCH"
                        one_minute_replay_evidence.append(replay_item)
            else:
                reasons.append("INDICATOR_1M_PATH_TIME_RANGE_INVALID")
                one_minute_replay_evidence.append({
                    "candidate_event_id": candidate_id, "status": "CANDIDATE_OR_EXIT_TIME_MISSING",
                })
            if candidate.get("research_only") is not True or candidate.get("performance_eligible") is not False or candidate.get("training_label_eligible") is not False:
                reasons.append("INDICATOR_CANDIDATE_RESEARCH_BOUNDARY_INVALID")
            if any(candidate.get(key) is not False for key in (
                "candidate_generation_authorized", "decision_authority", "risk_gate_bypass",
                "execution_enabled", "orders_placed",
            )):
                reasons.append("INDICATOR_CANDIDATE_AUTHORITY_FLAGS_INVALID")

            run_id = candidate.get("run_id")
            manifest = run_manifests.get(str(run_id)) if run_id else None
            release_root = base.parent.parent / "releases" / str(candidate.get("code_release_id"))
            if (
                not isinstance(manifest, Mapping)
                or not validate_run_manifest(manifest)
                or not _valid_sha(candidate.get("run_manifest_sha256"))
                or manifest.get("run_manifest_sha256") != candidate.get("run_manifest_sha256")
                or manifest.get("run_id") != run_id
                or manifest.get("code_release_id") != candidate.get("code_release_id")
                or manifest.get("service_name") != candidate.get("service_name")
                or manifest.get("policy_version") != candidate.get("policy_version")
                or manifest.get("policy_version") != INDICATOR_FAMILY_VERSION
                or manifest.get("run_scope") != "INDICATOR_STRATEGY_FORWARD_PAPER"
                or source_manifest_sha256(manifest) != candidate.get("source_manifest_sha256")
                or manifest.get("source_hashes") != candidate.get("source_hashes")
                or not verify_run_manifest_sources(manifest, release_root)
            ):
                reasons.append("INDICATOR_RUN_MANIFEST_IDENTITY_INVALID")
            if outcome.get("run_id") != run_id or outcome.get("run_manifest_sha256") != candidate.get("run_manifest_sha256"):
                reasons.append("INDICATOR_OUTCOME_RUN_IDENTITY_MISMATCH")
            if outcome.get("source_manifest_sha256") != candidate.get("source_manifest_sha256") or outcome.get("source_hashes") != candidate.get("source_hashes"):
                reasons.append("INDICATOR_OUTCOME_SOURCE_MANIFEST_MISMATCH")
            if outcome.get("service_name") != candidate.get("service_name") or outcome.get("policy_version") != candidate.get("policy_version") or outcome.get("code_release_id") != candidate.get("code_release_id"):
                reasons.append("INDICATOR_OUTCOME_RELEASE_IDENTITY_MISMATCH")

            if outcome.get("family_id") != INDICATOR_FAMILY_ID or outcome.get("family_version") != INDICATOR_FAMILY_VERSION:
                reasons.append("INDICATOR_OUTCOME_FAMILY_IDENTITY_MISMATCH")
            if outcome.get("outcome_semantics") != INDICATOR_SHADOW_OUTCOME_SEMANTICS:
                reasons.append("INDICATOR_OUTCOME_SEMANTICS_INVALID")
            if outcome.get("research_only") is not True or outcome.get("performance_eligible") is not False or outcome.get("paper_fill_confirmed") is not False or outcome.get("training_label_eligible") is not False:
                reasons.append("INDICATOR_OUTCOME_MUST_REMAIN_SHADOW_ONLY")
            if any(outcome.get(key) is not False for key in (
                "decision_authority", "execution_enabled", "orders_placed",
            )):
                reasons.append("INDICATOR_OUTCOME_AUTHORITY_FLAGS_INVALID")
            if not isinstance(outcome.get("costs_verified"), bool) or not isinstance(outcome.get("short_economics_validated"), bool):
                reasons.append("INDICATOR_ECONOMICS_STATUS_MISSING")
            if not _valid_sha(outcome.get("source_record_sha256")) or outcome.get("source_record_sha256") != _indicator_record_sha256(outcome):
                reasons.append("INDICATOR_OUTCOME_SOURCE_RECORD_HASH_INVALID")
            if outcome.get("outcome") not in (
                "STOP_GAP", "TAKE_PROFIT_GAP", "STOP_LOSS", "TAKE_PROFIT",
                "STOP_AND_TARGET_SAME_CANDLE_STOP_FIRST", "MAX_HOLD_TIMEOUT",
            ):
                reasons.append("INDICATOR_OUTCOME_LABEL_INVALID")
            if outcome.get("event_id") != "outcome-" + str(candidate_id):
                reasons.append("INDICATOR_OUTCOME_EVENT_ID_MISMATCH")
            if type(outcome.get("candidate_time")) is not int:
                reasons.append("INDICATOR_OUTCOME_CANDIDATE_TIME_INVALID")
            if outcome.get("candidate_time") != candidate.get("candidate_time"):
                reasons.append("INDICATOR_OUTCOME_CANDIDATE_TIME_MISMATCH")
            if (
                not _finite_number(outcome.get("exit_candle_close_time"))
                or not _finite_number(candidate.get("candidate_time"))
                or float(outcome.get("exit_candle_close_time")) < float(candidate.get("candidate_time"))
            ):
                reasons.append("INDICATOR_OUTCOME_EXIT_TIME_INVALID")
            if (
                candidate.get("cost_assumption_round_trip_bps") != INDICATOR_COST_ASSUMPTION_BPS
                or outcome.get("cost_assumption_round_trip_bps") != candidate.get("cost_assumption_round_trip_bps")
            ):
                reasons.append("INDICATOR_COST_ASSUMPTION_INVALID")
            expected_economics = (
                "NOT_ECONOMICALLY_VALIDATED_FROM_SPOT"
                if outcome.get("direction") == "SHORT"
                else "ASSUMPTION_BASED_SPOT_REFERENCE"
            )
            if outcome.get("economics_status") != expected_economics:
                reasons.append("INDICATOR_ECONOMICS_STATUS_MISMATCH")
            if outcome.get("observed_candidate_at") != candidate.get("observed_at"):
                reasons.append("INDICATOR_OUTCOME_CANDIDATE_OBSERVATION_TIME_MISMATCH")

            verification = dict(outcome)
            baseline = baseline_events.get(str(candidate_id))
            if isinstance(baseline, Mapping):
                verification.update({
                    "baseline_match_id": baseline.get("baseline_match_id"),
                    "baseline_observed_at": baseline.get("baseline_observed_at"),
                    "baseline_net_R": baseline.get("baseline_net_R"),
                    "baseline_source_sha256": baseline.get("baseline_source_sha256"),
                    "baseline_evidence_sha256": baseline.get("baseline_evidence_sha256"),
                })
            assignment = verify_family_oos_assignment(
                verification, candidate, preregistrations, baseline_events
            )
            if not assignment.get("valid"):
                reasons.append(str(assignment.get("reason", "INDICATOR_OOS_ASSIGNMENT_INVALID")))
            if outcome.get("sample_role") not in ("TRAIN", "OOS"):
                reasons.append("INDICATOR_TRAIN_OOS_ROLE_MISSING")
            if outcome.get("sample_role") == "OOS" and outcome.get("independent_oos") is not True:
                reasons.append("INDICATOR_OOS_NOT_INDEPENDENT")
            if outcome.get("performance_eligible") is not False or outcome.get("paper_fill_confirmed") is not False:
                reasons.append("INDICATOR_SHADOW_MUST_NOT_BE_PERFORMANCE_ELIGIBLE")

        for reason in reasons:
            all_reason_counts[reason] = all_reason_counts.get(reason, 0) + 1
            if summary is not None:
                summary["rejection_reason_counts"][reason] = summary["rejection_reason_counts"].get(reason, 0) + 1
        if not reasons and candidate is not None:
            variant = str(candidate["strategy_variant_id"])
            summary = variant_data[variant]
            if outcome.get("sample_role") == "TRAIN":
                summary["validated_shadow_train_observation_count"] += 1
                train_ids[variant].append(outcome_id)
            elif outcome.get("sample_role") == "OOS":
                summary["validated_shadow_oos_observation_count"] += 1
                summary["validated_shadow_oos_observation_ids"].append(outcome_id)
                oos_direction = str(outcome.get("direction"))
                summary["validated_oos_direction_counts"][oos_direction] = (
                    summary["validated_oos_direction_counts"].get(oos_direction, 0) + 1
                )
                oos_ids[variant].append(outcome_id)
                # This lane is explicitly shadow-only. A self-reported boolean
                # cannot certify fees/slippage or make economics execution-ready.
                # Keep the counter at zero until an independent cost verifier
                # is wired to immutable venue/source artifacts.
                pass

    for variant, summary in variant_data.items():
        summary["validated_shadow_oos_observation_ids"].sort()
        summary["validated_shadow_train_observation_ids"] = sorted(train_ids[variant])

    indicator_protocols = [
        event for event in preregistrations.values()
        if event.get("family_id") == INDICATOR_FAMILY_ID
        and event.get("family_version") == INDICATOR_FAMILY_VERSION
    ]
    indicator_baselines = [
        event for event in baseline_events.values()
        if event.get("family_id") == INDICATOR_FAMILY_ID
        and event.get("family_version") == INDICATOR_FAMILY_VERSION
    ]
    for variant, summary in variant_data.items():
        summary["preregistration_count"] = sum(
            1 for event in indicator_protocols
            if event.get("strategy_variant_id") == variant
        )
        summary["baseline_event_count"] = sum(
            1 for event in indicator_baselines
            if event.get("strategy_variant_id") == variant
        )
        summary["both_directions_observed_in_oos"] = bool(
            summary["validated_oos_direction_counts"].get("LONG", 0)
            and summary["validated_oos_direction_counts"].get("SHORT", 0)
        )
    legacy_unprovenanced_outcomes = sum(
        1 for outcome in outcomes
        if not outcome.get("run_id")
        or not outcome.get("source_manifest_sha256")
        or outcome.get("candidate_time") is None
    )
    indicator_run_manifests = [
        event for event in run_manifests.values()
        if event.get("service_name") == "hes-indicator-strategy-forward-paper"
        and event.get("policy_version") == INDICATOR_FAMILY_VERSION
        and event.get("run_scope") == "INDICATOR_STRATEGY_FORWARD_PAPER"
    ]
    indicator_preregistration_sha = canonical_sha256(sorted(
        event.get("preregistration_sha256") for event in indicator_protocols
    ))
    indicator_baseline_sha = canonical_sha256(sorted(
        event.get("baseline_evidence_sha256") for event in indicator_baselines
    ))
    indicator_run_manifest_sha = canonical_sha256(sorted(
        event.get("run_manifest_sha256") for event in indicator_run_manifests
    ))
    indicator_blockers = (
        (["INDICATOR_OOS_PREREGISTRATION_MISSING"] if not indicator_protocols else [])
        + (["NO_VERIFIED_INDICATOR_SHADOW_OOS_OBSERVATIONS"] if not any(oos_ids.values()) else [])
        + [
            f"INDICATOR_VARIANT_OOS_SAMPLE_BELOW_100:{variant}"
            for variant, summary in variant_data.items()
            if summary["validated_shadow_oos_observation_count"] < 100
        ]
        + [
            f"INDICATOR_VARIANT_BOTH_DIRECTION_COVERAGE_MISSING:{variant}"
            for variant, summary in variant_data.items()
            if summary["validated_shadow_oos_observation_count"] > 0
            and not summary["both_directions_observed_in_oos"]
        ]
        + (["INDICATOR_1M_SOURCE_OR_PATH_REPLAY_NOT_VERIFIED"] if (
            one_minute_source_error is not None
            or any(key.startswith("INDICATOR_1M") or key.startswith("INDICATOR_ENTRY_PRICE")
                   for key in all_reason_counts)
        ) else [])
        + (["INDICATOR_COST_MODEL_OR_SHORT_ECONOMICS_NOT_VERIFIED"] if not sum(
            x["economics_ready_oos_observation_count"] for x in variant_data.values()
        ) else [])
        + ["INDICATOR_SHADOW_LANE_CANNOT_SATISFY_PAPER_PERFORMANCE_GATE"]
    )
    indicator_snapshot = {
        "schema": AUDIT_SCHEMA,
        "event_type": "INDICATOR_SHADOW_OOS_EVIDENCE_SNAPSHOT",
        "event_id": "HES-INDICATOR-SHADOW-AUDIT-" + canonical_sha256({
            "decision_ledger_sha256": decisions_sha,
            "outcome_ledger_sha256": outcomes_sha,
            "one_minute_replay_evidence_sha256": canonical_sha256(one_minute_replay_evidence),
            "indicator_preregistration_sha256": indicator_preregistration_sha,
            "indicator_baseline_sha256": indicator_baseline_sha,
            "indicator_run_manifest_sha256": indicator_run_manifest_sha,
            "family_version": INDICATOR_FAMILY_VERSION,
        })[:24],
        "family_id": INDICATOR_FAMILY_ID,
        "family_version": INDICATOR_FAMILY_VERSION,
        "activation_state": "RESEARCH_ONLY_NOT_ACTIVE",
        "decision_ledger_sha256": decisions_sha,
        "outcome_ledger_sha256": outcomes_sha,
        "one_minute_replay_evidence_sha256": canonical_sha256(one_minute_replay_evidence),
        "one_minute_source_status": (
            "NOT_REQUIRED" if not outcomes else
            ("UNAVAILABLE" if one_minute_source_error is not None else "VERIFIED")
        ),
        "one_minute_source_error": one_minute_source_error,
        "preregistration_count": len(indicator_protocols),
        "preregistration_ids": sorted(event["preregistration_id"] for event in indicator_protocols),
        "preregistration_evidence_sha256": indicator_preregistration_sha,
        "baseline_event_count": len(indicator_baselines),
        "baseline_evidence_sha256": indicator_baseline_sha,
        "run_manifest_count": len(indicator_run_manifests),
        "run_manifest_evidence_sha256": indicator_run_manifest_sha,
        "candidate_count": len(candidates),
        "outcome_count": len(outcomes),
        "legacy_unprovenanced_outcome_count": legacy_unprovenanced_outcomes,
        "unresolved_candidate_count": max(0, len(candidates) - len(outcomes)),
        "validated_shadow_train_observation_count": sum(x["validated_shadow_train_observation_count"] for x in variant_data.values()),
        "validated_shadow_oos_observation_count": sum(x["validated_shadow_oos_observation_count"] for x in variant_data.values()),
        "economics_ready_oos_observation_count": sum(x["economics_ready_oos_observation_count"] for x in variant_data.values()),
        "cost_verification_status": "NOT_AVAILABLE",
        "performance_eligible_outcome_count": 0,
        "shadow_oos_status": "OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE",
        "variants": variant_data,
        "rejection_reason_counts": all_reason_counts,
        "blockers": indicator_blockers,
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": False,
    }
    return indicator_snapshot

def collect_family_evidence_audit(data_root: str | Path) -> dict[str, Any]:
    """Continuously snapshot family journals; only fully verified independent outcomes qualify."""
    root = Path(data_root).resolve()
    base = root / "data" / "forward"
    report_path = base / "strategy_family_results_report_v1.json"
    if not report_path.exists():
        return {"status": "BLOCKED_MISSING_FAMILY_REPORT", "families": {}, "eligible_outcomes": 0,
                "blockers": ["CANONICAL_FAMILY_REPORT_MISSING"]}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("schema") != "hes_strategy_family_results_report_v1":
        raise ValueError("CANONICAL_FAMILY_REPORT_SCHEMA_MISMATCH")
    report_sha = _sha(report_path)
    preregistration_path = base / OOS_PREREGISTRATION_LEDGER
    preregistration_ledger_sha = _sha(preregistration_path)
    preregistrations: dict[str, dict[str, Any]] = {}
    baseline_ledger_path = base / OOS_BASELINE_LEDGER
    baseline_ledger_sha = _sha(baseline_ledger_path)
    baseline_events = load_matched_baseline_events(baseline_ledger_path)
    run_manifest_path = base / "strategy_policy_v2_run_manifests_v2.jsonl"
    run_manifest_rows = _read_jsonl(run_manifest_path)
    run_manifests: dict[str, dict[str, Any]] = {}
    for line_no, manifest in enumerate(run_manifest_rows, 1):
        if not validate_run_manifest(manifest):
            raise ValueError(f"STRATEGY_V2_RUN_MANIFEST_LEDGER_INVALID:{line_no}")
        run_id = manifest["run_id"]
        prior = run_manifests.get(run_id)
        if prior is not None and prior.get("run_manifest_sha256") != manifest.get("run_manifest_sha256"):
            raise ValueError("STRATEGY_V2_RUN_MANIFEST_RUN_ID_COLLISION")
        run_manifests[run_id] = manifest
    mother_events = {
        str(row["event_id"]): row
        for row in _read_jsonl(base / "trade_journal_v2.jsonl")
        if row.get("schema") == "hes_mother_decision_journal_event_v1"
        and isinstance(row.get("event_id"), str)
    }
    for line_no, event in enumerate(_read_jsonl(preregistration_path), 1):
        if not validate_family_oos_preregistration(event):
            raise ValueError(f"OOS_PREREGISTRATION_LEDGER_INVALID:{line_no}")
        preregistration_id = event["preregistration_id"]
        prior = preregistrations.get(preregistration_id)
        if prior is not None and prior.get("preregistration_sha256") != event.get("preregistration_sha256"):
            raise ValueError("OOS_PREREGISTRATION_ID_COLLISION")
        preregistrations[preregistration_id] = event
    attribution_manifest_ok = (
        report.get("attribution_schema_version") == "hes-family-attribution-manifest-v2"
    )
    snapshots = []
    families = {}
    all_blockers = []
    total_eligible = 0
    for family_id, family in sorted(report.get("families", {}).items()):
        filename = family.get("journal_file")
        if not filename or Path(filename).name != filename:
            raise ValueError("FAMILY_JOURNAL_PATH_INVALID")
        journal = base / filename
        journal_sha = _sha(journal)
        sha_ok = bool(journal_sha and journal_sha == family.get("journal_sha256"))
        blockers = []
        if not sha_ok:
            blockers.append("FAMILY_JOURNAL_HASH_MISMATCH")
        rows = _read_jsonl(journal) if sha_ok else []
        journal_candidate_rows = [r for r in rows if r.get("event_type") == "PAPER_CANDIDATE"]
        journal_shadow_candidate_rows = [r for r in rows if r.get("event_type") == "SHADOW_CANDIDATE"]
        journal_outcome_rows = [r for r in rows if r.get("event_type") == "PAPER_OUTCOME"]
        journal_shadow_outcome_rows = [r for r in rows if r.get("event_type") == "SHADOW_OUTCOME"]
        report_count_blockers = []
        if not attribution_manifest_ok:
            report_count_blockers.append("FAMILY_ATTRIBUTION_MANIFEST_MISSING")
        raw_candidate_ids = family.get("attributed_candidate_event_ids")
        raw_outcome_ids = family.get("attributed_outcome_event_ids")
        raw_shadow_candidate_ids = family.get("attributed_shadow_candidate_event_ids", [])
        raw_shadow_outcome_ids = family.get("attributed_shadow_outcome_event_ids", [])
        manifests = (raw_candidate_ids, raw_outcome_ids, raw_shadow_candidate_ids, raw_shadow_outcome_ids)
        if (
            any(not isinstance(items, list) for items in manifests)
            or any(
                not isinstance(item, str) or not item
                for items in manifests if isinstance(items, list) for item in items
            )
            or any(len(set(items)) != len(items) for items in manifests if isinstance(items, list))
        ):
            report_count_blockers.append("FAMILY_ATTRIBUTION_EVENT_ID_MANIFEST_INVALID")
            attributed_candidate_ids = set()
            attributed_outcome_ids = set()
            attributed_shadow_candidate_ids = set()
            attributed_shadow_outcome_ids = set()
        else:
            attributed_candidate_ids = set(raw_candidate_ids)
            attributed_outcome_ids = set(raw_outcome_ids)
            attributed_shadow_candidate_ids = set(raw_shadow_candidate_ids)
            attributed_shadow_outcome_ids = set(raw_shadow_outcome_ids)
        candidate_rows = [
            row for row in journal_candidate_rows
            if row.get("event_id") in attributed_candidate_ids
        ]
        outcomes = [
            row for row in journal_outcome_rows
            if row.get("event_id") in attributed_outcome_ids
        ]
        shadow_candidates = [
            row for row in journal_shadow_candidate_rows
            if row.get("event_id") in attributed_shadow_candidate_ids
        ]
        shadow_outcomes = [
            row for row in journal_shadow_outcome_rows
            if row.get("event_id") in attributed_shadow_outcome_ids
        ]
        candidates = {}
        for candidate_row in candidate_rows:
            for candidate_key in (candidate_row.get("event_id"), candidate_row.get("candidate_event_id"),
                                  candidate_row.get("source_event_id")):
                if candidate_key:
                    key = str(candidate_key)
                    if key in candidates and canonical_sha256(candidates[key]) != canonical_sha256(candidate_row):
                        raise ValueError("FAMILY_CANDIDATE_ID_COLLISION")
                    candidates[key] = candidate_row
        shadow_candidate_index = {}
        for candidate_row in shadow_candidates:
            for candidate_key in (candidate_row.get("event_id"), candidate_row.get("candidate_event_id"),
                                  candidate_row.get("source_event_id")):
                if candidate_key:
                    key = str(candidate_key)
                    if key in shadow_candidate_index and canonical_sha256(shadow_candidate_index[key]) != canonical_sha256(candidate_row):
                        raise ValueError("FAMILY_SHADOW_CANDIDATE_ID_COLLISION")
                    shadow_candidate_index[key] = candidate_row
        if len(rows) != int(family.get("journal_event_count", len(rows)) or 0):
            report_count_blockers.append("JOURNAL_EVENT_COUNT_MISMATCH")
        if len(journal_candidate_rows) != int(family.get("journal_candidate_event_count", -1)):
            report_count_blockers.append("JOURNAL_CANDIDATE_EVENT_COUNT_MISMATCH")
        if len(journal_outcome_rows) != int(family.get("journal_outcome_event_count", -1)):
            report_count_blockers.append("JOURNAL_OUTCOME_EVENT_COUNT_MISMATCH")
        if len(journal_shadow_candidate_rows) != int(family.get("journal_shadow_candidate_event_count", 0) or 0):
            report_count_blockers.append("JOURNAL_SHADOW_CANDIDATE_EVENT_COUNT_MISMATCH")
        if len(journal_shadow_outcome_rows) != int(family.get("journal_shadow_outcome_event_count", 0) or 0):
            report_count_blockers.append("JOURNAL_SHADOW_OUTCOME_EVENT_COUNT_MISMATCH")
        if len(candidate_rows) != int(family.get("candidate_count", -1)):
            report_count_blockers.append("ATTRIBUTED_CANDIDATE_COUNT_MISMATCH")
        if len(outcomes) != int(family.get("outcome_count", -1)):
            report_count_blockers.append("ATTRIBUTED_OUTCOME_COUNT_MISMATCH")
        if len(shadow_candidates) != int(family.get("shadow_candidate_count", 0) or 0):
            report_count_blockers.append("ATTRIBUTED_SHADOW_CANDIDATE_COUNT_MISMATCH")
        if len(shadow_outcomes) != int(family.get("shadow_outcome_count", 0) or 0):
            report_count_blockers.append("ATTRIBUTED_SHADOW_OUTCOME_COUNT_MISMATCH")
        if sum(r.get("performance_eligible") is True for r in outcomes) != int(family.get("performance_eligible_resolved", 0) or 0):
            report_count_blockers.append("PERFORMANCE_ELIGIBLE_COUNT_MISMATCH")
        eligible = []
        reason_counts: dict[str, int] = {}
        for outcome in outcomes:
            reasons = []
            if outcome.get("family_id") != family_id:
                reasons.append("FAMILY_ID_MISMATCH")
            candidate_id = str(outcome.get("candidate_event_id") or "")
            candidate = candidates.get(candidate_id)
            if candidate is None:
                reasons.append("CANDIDATE_LINK_MISSING")
            else:
                mother_source_error = _mother_projection_source_error(candidate, mother_events)
                if mother_source_error:
                    reasons.append(mother_source_error)
                if candidate.get("preapproval_paper_eligible") is not True:
                    reasons.append("CANDIDATE_NOT_PAPER_ELIGIBLE")
                elif candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                    reasons.append("CANDIDATE_PAPER_SAFETY_FLAGS_INVALID")
                elif not _valid_sha(candidate.get("source_record_sha256")) or outcome.get("candidate_source_sha256") != candidate.get("source_record_sha256"):
                    reasons.append("CANDIDATE_SOURCE_HASH_LINK_INVALID")
            if not _valid_sha(outcome.get("source_record_sha256")):
                reasons.append("OUTCOME_SOURCE_RECORD_HASH_INVALID")
            if outcome.get("family_version") != family.get("family_version"):
                reasons.append("FAMILY_VERSION_MISMATCH")
            if candidate is not None and outcome.get("run_id") != candidate.get("run_id"):
                reasons.append("CANDIDATE_OUTCOME_RUN_MISMATCH")
            if outcome.get("performance_eligible") is not True:
                reasons.append("PERFORMANCE_NOT_GATE_APPROVED")
            if outcome.get("paper_fill_confirmed") is not True:
                reasons.append("PAPER_FILL_NOT_CONFIRMED")
            if outcome.get("costs_verified") is not True:
                reasons.append("EXECUTION_COSTS_UNVERIFIED")
            if outcome.get("cost_model_status") != "VERIFIED":
                reasons.append("COST_MODEL_NOT_VERIFIED")
            if not _valid_sha(outcome.get("fee_schedule_sha256")):
                reasons.append("FEE_SCHEDULE_PROVENANCE_INVALID")
            if not _valid_sha(outcome.get("slippage_evidence_sha256")):
                reasons.append("SLIPPAGE_PROVENANCE_INVALID")
            if not _finite_number(outcome.get("net_R")):
                reasons.append("NET_R_MISSING_OR_INVALID")
            verification_outcome = dict(outcome)
            if candidate is not None and outcome.get("sample_role") == "OOS":
                baseline_event = baseline_events.get(str(outcome.get("candidate_event_id")))
                if isinstance(baseline_event, Mapping):
                    verification_outcome.update({
                        "baseline_match_id": baseline_event.get("baseline_match_id"),
                        "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                        "baseline_net_R": baseline_event.get("baseline_net_R"),
                        "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                        "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                    })
            assignment = (
                verify_family_oos_assignment(verification_outcome, candidate, preregistrations, baseline_events)
                if candidate is not None else
                {"valid": False, "reason": "OOS_CANDIDATE_LINK_MISSING"}
            )
            if not assignment.get("valid"):
                reasons.append(str(assignment.get("reason", "OOS_ASSIGNMENT_INVALID")))
            if outcome.get("sample_role") == "OOS" and not _finite_number(verification_outcome.get("baseline_net_R")):
                reasons.append("MATCHED_BASELINE_NET_R_MISSING")
            if outcome.get("sample_role") == "OOS" and not _valid_sha(verification_outcome.get("baseline_source_sha256")):
                reasons.append("BASELINE_SOURCE_PROVENANCE_INVALID")
            if outcome.get("sample_role") == "OOS" and outcome.get("independent_oos") is not True:
                reasons.append("OOS_NOT_INDEPENDENT")
            if not assignment.get("valid") or assignment.get("chronological_purged") is not True:
                reasons.append("PURGED_CHRONOLOGY_NOT_PROVEN")
            if outcome.get("provenance_complete") is not True:
                reasons.append("PROVENANCE_INCOMPLETE")
            if outcome.get("sample_role") not in ("TRAIN", "OOS"):
                reasons.append("TRAIN_OOS_ROLE_MISSING")
            if outcome.get("preregistered") is not True or outcome.get("hypothesis_status") not in ("PREREGISTERED", "TESTING"):
                reasons.append("HYPOTHESIS_NOT_PREREGISTERED_FOR_TESTING")
            if not _valid_sha(outcome.get("preregistration_sha256")):
                reasons.append("PREREGISTRATION_HASH_INVALID")
            if not _valid_sha(outcome.get("source_manifest_sha256")):
                reasons.append("SOURCE_MANIFEST_HASH_INVALID")
            hashes = outcome.get("source_hashes")
            if not isinstance(hashes, dict) or not hashes or not all(_valid_sha(v) for v in hashes.values()):
                reasons.append("SOURCE_HASH_SET_INVALID")
            if outcome.get("direction") == "SHORT" and outcome.get("short_economics_validated") is not True:
                reasons.append("SHORT_ECONOMICS_NOT_VALIDATED")
            for reason in reasons:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            if not reasons:
                eligible.append(verification_outcome)
        shadow_oos_eligible = []
        shadow_oos_reason_counts: dict[str, int] = {}
        if family_id == "range_mean_reversion":
            for outcome in shadow_outcomes:
                reasons = []
                candidate_id = str(outcome.get("candidate_event_id") or "")
                candidate = shadow_candidate_index.get(candidate_id)
                if candidate is None:
                    reasons.append("SHADOW_CANDIDATE_LINK_MISSING")
                elif candidate.get("preapproval_paper_eligible") is not False:
                    reasons.append("RANGE_SHADOW_CANDIDATE_NOT_RESEARCH_ONLY")
                elif candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                    reasons.append("RANGE_SHADOW_CANDIDATE_AUTHORITY_INVALID")
                elif not _valid_sha(candidate.get("source_record_sha256")) or outcome.get("candidate_source_sha256") != candidate.get("source_record_sha256"):
                    reasons.append("RANGE_SHADOW_CANDIDATE_SOURCE_HASH_INVALID")
                if not _valid_sha(outcome.get("source_record_sha256")):
                    reasons.append("RANGE_SHADOW_OUTCOME_SOURCE_HASH_INVALID")
                if outcome.get("family_id") != family_id or outcome.get("family_version") != family.get("family_version"):
                    reasons.append("RANGE_SHADOW_FAMILY_IDENTITY_MISMATCH")
                if outcome.get("paper_fill_confirmed") is not False or outcome.get("performance_eligible") is not False:
                    reasons.append("RANGE_SHADOW_OUTCOME_MUST_NOT_BE_PAPER_PERFORMANCE")
                if outcome.get("outcome_semantics") != "SHADOW_OHLC_RESEARCH_PROXY_NOT_PAPER_FILL":
                    reasons.append("RANGE_SHADOW_OUTCOME_SEMANTICS_INVALID")
                if outcome.get("execution_enabled") is not False or outcome.get("orders_placed") is not False:
                    reasons.append("RANGE_SHADOW_OUTCOME_AUTHORITY_INVALID")
                if candidate is not None and outcome.get("run_id") != candidate.get("run_id"):
                    reasons.append("RANGE_SHADOW_RUN_ID_MISMATCH")
                if candidate is not None:
                    manifest = run_manifests.get(str(candidate.get("run_id")))
                    release_root = base.parent.parent / "releases" / str(candidate.get("code_release_id"))
                    if (
                        not isinstance(manifest, Mapping)
                        or not validate_run_manifest(manifest)
                        or not _valid_sha(candidate.get("run_manifest_sha256"))
                        or manifest.get("run_manifest_sha256") != candidate.get("run_manifest_sha256")
                        or outcome.get("run_manifest_sha256") != candidate.get("run_manifest_sha256")
                        or manifest.get("code_release_id") != candidate.get("code_release_id")
                        or manifest.get("service_name") != candidate.get("service_name")
                        or manifest.get("policy_version") != candidate.get("policy_version")
                        or source_manifest_sha256(manifest) != candidate.get("source_manifest_sha256")
                        or manifest.get("source_hashes") != candidate.get("source_hashes")
                        or outcome.get("service_name") != candidate.get("service_name")
                        or outcome.get("policy_version") != candidate.get("policy_version")
                        or not verify_run_manifest_sources(manifest, release_root)
                    ):
                        reasons.append("RANGE_SHADOW_RUN_MANIFEST_IDENTITY_INVALID")
                candidate_hashes = candidate.get("source_hashes") if candidate is not None else None
                if not isinstance(candidate_hashes, dict) or not candidate_hashes or not all(_valid_sha(v) for v in candidate_hashes.values()):
                    reasons.append("RANGE_SHADOW_CANDIDATE_SOURCE_HASH_SET_INVALID")
                verification_outcome = dict(outcome)
                if candidate is not None:
                    baseline_event = baseline_events.get(str(outcome.get("candidate_event_id")))
                    if isinstance(baseline_event, Mapping):
                        verification_outcome.update({
                            "baseline_match_id": baseline_event.get("baseline_match_id"),
                            "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                            "baseline_net_R": baseline_event.get("baseline_net_R"),
                            "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                            "baseline_policy_id": baseline_event.get("baseline_policy_id"),
                            "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                        })
                assignment = (
                    verify_family_oos_assignment(verification_outcome, candidate, preregistrations, baseline_events, observation_only=True)
                    if candidate is not None else
                    {"valid": False, "reason": "OOS_CANDIDATE_LINK_MISSING"}
                )
                if not assignment.get("valid"):
                    reasons.append(str(assignment.get("reason", "RANGE_SHADOW_OOS_ASSIGNMENT_INVALID")))
                if outcome.get("sample_role") != "OOS" or outcome.get("independent_oos") is not True:
                    reasons.append("RANGE_SHADOW_NOT_INDEPENDENT_OOS")
                if outcome.get("preregistered") is not True or outcome.get("hypothesis_status") not in ("PREREGISTERED", "TESTING"):
                    reasons.append("RANGE_SHADOW_HYPOTHESIS_NOT_PREREGISTERED")
                hashes = outcome.get("source_hashes")
                if not isinstance(hashes, dict) or not hashes or not all(_valid_sha(v) for v in hashes.values()):
                    reasons.append("RANGE_SHADOW_SOURCE_HASH_SET_INVALID")
                for reason in reasons:
                    shadow_oos_reason_counts[reason] = shadow_oos_reason_counts.get(reason, 0) + 1
                if not reasons:
                    shadow_oos_eligible.append(outcome)
        total_eligible += len(eligible)
        family_blockers = list(report_count_blockers)
        family_protocols = [
            event for event in preregistrations.values()
            if event.get("family_id") == family_id
            and event.get("family_version") == family.get("family_version")
        ]
        if not family_protocols:
            family_blockers.append("FAMILY_OOS_PREREGISTRATION_MISSING")
        if not sha_ok:
            family_blockers.append("FAMILY_JOURNAL_HASH_MISMATCH")
        if len(eligible) < 200:
            family_blockers.append("INSUFFICIENT_VERIFIED_TRAIN_AND_OOS_OUTCOMES")
        if not any(r.get("sample_role") == "TRAIN" for r in eligible):
            family_blockers.append("NO_VERIFIED_TRAIN_OUTCOMES")
        verified_oos_count = sum(r.get("sample_role") == "OOS" for r in eligible)
        if verified_oos_count < 100:
            family_blockers.append("INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES")
        if not any(r.get("sample_role") == "OOS" for r in eligible):
            family_blockers.append("NO_VERIFIED_INDEPENDENT_OOS_OUTCOMES")
        # A family-level total must never let sibling variants pool their OOS samples.
        # Every explicitly preregistered variant earns its own independent OOS maturity.
        variant_snapshots = {}
        registered_variant_ids = sorted({
            event.get("strategy_variant_id")
            for event in family_protocols
            if isinstance(event.get("strategy_variant_id"), str)
            and event.get("strategy_variant_id").strip()
        })
        for variant_id in registered_variant_ids:
            variant_rows = [
                row for row in eligible
                if row.get("strategy_variant_id") == variant_id
            ]
            variant_train_count = sum(row.get("sample_role") == "TRAIN" for row in variant_rows)
            variant_oos_count = sum(row.get("sample_role") == "OOS" for row in variant_rows)
            variant_blockers = []
            if variant_train_count == 0:
                variant_blockers.append("NO_VERIFIED_TRAIN_OUTCOMES")
            if variant_oos_count < 100:
                variant_blockers.append("INSUFFICIENT_VERIFIED_INDEPENDENT_OOS_OUTCOMES")
            variant_snapshots[variant_id] = {
                "preregistration_count": sum(
                    event.get("strategy_variant_id") == variant_id
                    for event in family_protocols
                ),
                "preregistration_ids": sorted(
                    event["preregistration_id"] for event in family_protocols
                    if event.get("strategy_variant_id") == variant_id
                ),
                "verified_eligible_outcome_count": len(variant_rows),
                "verified_train_count": variant_train_count,
                "verified_oos_count": variant_oos_count,
                "verified_oos_outcome_ids": sorted(
                    str(row.get("event_id")) for row in variant_rows
                    if row.get("sample_role") == "OOS" and row.get("event_id")
                ),
                "blockers": variant_blockers,
            }
            family_blockers.extend(
                f"STRATEGY_VARIANT:{variant_id}:{reason}"
                for reason in variant_blockers
            )
        blockers.extend(family_blockers)
        snapshot = {
            "schema": AUDIT_SCHEMA,
            "event_type": "FAMILY_EVIDENCE_SNAPSHOT",
            "event_id": "HES-FAM-AUDIT-" + canonical_sha256({
                "family_id": family_id, "family_version": family.get("family_version"),
                "report_sha256": report_sha, "journal_sha256": journal_sha,
                "preregistration_ledger_sha256": preregistration_ledger_sha,
                "baseline_ledger_sha256": baseline_ledger_sha,
            })[:24],
            "family_id": family_id, "family_version": family.get("family_version"),
            "report_sha256": report_sha, "journal_sha256": journal_sha,
            "preregistration_ledger_sha256": preregistration_ledger_sha,
            "preregistration_count": len(family_protocols),
            "preregistration_ids": sorted(x["preregistration_id"] for x in family_protocols),
            "baseline_ledger_sha256": baseline_ledger_sha,
            "baseline_ledger_event_count": len(baseline_events),
            "shadow_oos_status": ("OBSERVATION_ONLY_NOT_PERFORMANCE_ELIGIBLE" if family_id == "range_mean_reversion" else "NOT_APPLICABLE"),
            "validated_shadow_oos_observation_count": len(shadow_oos_eligible),
            "validated_shadow_oos_observation_ids": sorted(str(r.get("event_id")) for r in shadow_oos_eligible if r.get("event_id")),
            "shadow_oos_rejection_reason_counts": shadow_oos_reason_counts,
            "journal_sha256_verified": sha_ok, "candidate_count": len(candidate_rows),
            "outcome_count": len(outcomes),
            "shadow_candidate_count": len(shadow_candidates),
            "shadow_outcome_count": len(shadow_outcomes),
            "excluded_legacy_candidate_event_count": len(journal_candidate_rows) - len(candidate_rows),
            "excluded_legacy_outcome_event_count": len(journal_outcome_rows) - len(outcomes),
            "excluded_legacy_shadow_candidate_event_count": len(journal_shadow_candidate_rows) - len(shadow_candidates),
            "excluded_legacy_shadow_outcome_event_count": len(journal_shadow_outcome_rows) - len(shadow_outcomes),
            "verified_eligible_outcome_count": len(eligible),
            "verified_train_count": sum(r.get("sample_role") == "TRAIN" for r in eligible),
            "verified_oos_count": sum(r.get("sample_role") == "OOS" for r in eligible),
            "variants": variant_snapshots,
            "verified_eligible_outcome_ids": sorted(str(r.get("event_id")) for r in eligible if r.get("event_id")),
            "rejection_reason_counts": reason_counts, "blockers": family_blockers,
            "execution_enabled": False, "orders_placed": False,
            "policy_mutation_enabled": False,
        }
        snapshots.append(snapshot)
        families[family_id] = snapshot
        all_blockers.extend(f"{family_id}:{x}" for x in family_blockers)
    indicator_snapshot = _collect_indicator_shadow_oos_snapshot(
        base, preregistrations=preregistrations,
        baseline_events=baseline_events, run_manifests=run_manifests,
    )
    snapshots.append(indicator_snapshot)
    families[INDICATOR_FAMILY_ID] = indicator_snapshot
    all_blockers.extend(
        f"{INDICATOR_FAMILY_ID}:{reason}" for reason in indicator_snapshot["blockers"]
    )
    append_result = _append_immutable(base / "blackbox_family_evidence_audit_v1.jsonl", snapshots)
    return {
        "status": "VERIFIED_FAMILY_EVIDENCE_COLLECTING" if total_eligible else "WAITING_FOR_VERIFIED_FAMILY_EVIDENCE",
        "families": families, "family_count": len(families), "eligible_outcomes": total_eligible,
        "append_result": append_result, "blockers": all_blockers,
        "source_report_sha256": report_sha,
        "execution_enabled": False, "orders_placed": False, "policy_mutation_enabled": False,
    }


def _aggregate_hypothesis_evidence(
    data_root: Path, *, verified_outcome_keys: set[tuple[str, str]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    base = data_root / "data" / "forward"
    baseline_events = load_matched_baseline_events(base / OOS_BASELINE_LEDGER)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    counts = {"outcomes_seen": 0, "outcomes_qualified": 0, "outcomes_rejected": 0}
    family_paths = set(base.glob("strategy_family_*_results_v1.jsonl"))
    family_paths.update(Path(str(item)[:-len(".segments")]) for item in base.glob("strategy_family_*_results_v1.jsonl.segments"))
    for path in sorted(family_paths):
        for source_row in _read_jsonl(path):
            if source_row.get("event_type") != "PAPER_OUTCOME":
                continue
            row = dict(source_row)
            if row.get("sample_role") == "OOS":
                baseline_event = baseline_events.get(str(row.get("candidate_event_id")))
                if isinstance(baseline_event, Mapping):
                    row.update({
                        "baseline_match_id": baseline_event.get("baseline_match_id"),
                        "baseline_observed_at": baseline_event.get("baseline_observed_at"),
                        "baseline_net_R": baseline_event.get("baseline_net_R"),
                        "baseline_source_sha256": baseline_event.get("baseline_source_sha256"),
                        "baseline_evidence_sha256": baseline_event.get("baseline_evidence_sha256"),
                    })
            counts["outcomes_seen"] += 1
            # The family audit is the single source of truth for candidate linkage,
            # journal hashes, fee/slippage evidence, run/version provenance and OOS gates.
            # Never let the tournament use a weaker parallel eligibility check.
            evidence_key = (str(row.get("family_id") or ""), str(row.get("event_id") or ""))
            if evidence_key not in verified_outcome_keys:
                counts["outcomes_rejected"] += 1
                continue
            required_true = ("performance_eligible", "costs_verified",
                             "chronological_purged", "provenance_complete", "preregistered")
            ok = all(row.get(k) is True for k in required_true)
            ok = ok and row.get("hypothesis_status") in ("PREREGISTERED", "TESTING")
            ok = ok and row.get("sample_role") in ("TRAIN", "OOS")
            if row.get("sample_role") == "OOS":
                ok = ok and row.get("independent_oos") is True
            ok = ok and _valid_sha(row.get("preregistration_sha256")) and _valid_sha(row.get("source_manifest_sha256"))
            ok = ok and _finite_number(row.get("net_R"))
            if row.get("sample_role") == "OOS":
                ok = ok and _finite_number(row.get("baseline_net_R"))
                ok = ok and _valid_sha(row.get("baseline_source_sha256"))
            ok = ok and isinstance(row.get("hypothesis_id"), str) and bool(row.get("hypothesis_id"))
            if row.get("direction") == "SHORT":
                ok = ok and row.get("short_economics_validated") is True
            if not ok:
                counts["outcomes_rejected"] += 1
                continue
            grouped[row["hypothesis_id"]].append(row)
            counts["outcomes_qualified"] += 1
    evidence_rows = []
    for hid, rows in sorted(grouped.items()):
        train = [r for r in rows if r["sample_role"] == "TRAIN"]
        oos = [r for r in rows if r["sample_role"] == "OOS"]
        if not train or not oos:
            continue
        directions = {r.get("direction") for r in rows}
        if any(r.get("regime") not in ("BULLISH", "BEARISH", "RANGE") for r in oos):
            continue
        if len({r.get("event_id") for r in rows}) != len(rows):
            continue
        families = {r.get("multiple_testing_family") for r in rows}
        prereg_hashes = {r.get("preregistration_sha256") for r in rows}
        manifest_hashes = {r.get("source_manifest_sha256") for r in rows}
        if len(directions) != 1 or len(families) != 1 or len(prereg_hashes) != 1 or len(manifest_hashes) != 1:
            continue
        train_values = [float(r["net_R"]) for r in train]
        oos_values = [float(r["net_R"]) for r in oos]
        baseline_values = [float(r["baseline_net_R"]) for r in oos]
        evidence_rows.append({
            "hypothesis_id": hid, "direction": next(iter(directions)),
            "train_n": len(train), "train_wins": sum(v > 0 for v in train_values),
            "oos_n": len(oos), "oos_wins": sum(v > 0 for v in oos_values),
            "train_mean_net_r": sum(train_values) / len(train_values),
            "oos_mean_net_r": sum(oos_values) / len(oos_values),
            "baseline_oos_mean_net_r": sum(baseline_values) / len(baseline_values),
            "train_net_r_values": train_values, "oos_net_r_values": oos_values,
            "baseline_oos_net_r_values": baseline_values,
            "oos_regime_count": len({str(r.get("regime")) for r in oos}),
            "costs_verified": all(r.get("costs_verified") is True for r in rows),
            "independent_oos": all(r.get("independent_oos") is True for r in oos),
            "chronological_purged": all(r.get("chronological_purged") is True for r in oos),
            "unmatched": sum(int(r.get("unmatched", 0) or 0) for r in rows),
            "unscorable": sum(int(r.get("unscorable", 0) or 0) for r in rows),
            "provenance_complete": all(r.get("provenance_complete") is True for r in rows),
            "preregistered": all(r.get("preregistered") is True for r in rows),
            "hypothesis_status": "TESTING",
            "preregistration_sha256": next(iter(prereg_hashes)),
            "source_manifest_sha256": next(iter(manifest_hashes)),
            "multiple_testing_family": next(iter(families)),
            "short_economics_validated": all(r.get("short_economics_validated") is True for r in rows),
            "source_event_hashes": sorted(canonical_sha256(r) for r in rows),
        })
    return evidence_rows, counts


def _latest_hypothesis_states(path: Path) -> dict[str, dict[str, Any]]:
    latest = {}
    for row in _read_jsonl(path):
        hid = row.get("hypothesis_id")
        if not hid:
            continue
        if row.get("event_type") == "DISCOVERY":
            latest[hid] = {
                "status": "DISCOVERED",
                "evidence_sha256": None,
                "preregistration_sha256": None,
                "source_manifest_sha256": None,
            }
        elif row.get("event_type") == "STATUS_TRANSITION":
            latest[hid] = {
                "status": row.get("status"),
                "evidence_sha256": row.get("evidence_sha256"),
                "preregistration_sha256": row.get("preregistration_sha256"),
                "source_manifest_sha256": row.get("source_manifest_sha256"),
            }
    return latest


def run_competition_cycle(data_root: str | Path) -> dict[str, Any]:
    """Run evidence audit and paired OOS tournament; never synthesizes or relaxes evidence."""
    root = Path(data_root).resolve()
    base = root / "data" / "forward"
    family_audit = collect_family_evidence_audit(root)
    verified_outcome_keys = {
        (family_id, event_id)
        for family_id, family in family_audit.get("families", {}).items()
        for event_id in family.get("verified_eligible_outcome_ids", [])
    }
    evidence_rows, evidence_counts = _aggregate_hypothesis_evidence(
        root, verified_outcome_keys=verified_outcome_keys
    )
    hypothesis_ledger = base / "blackbox_hypothesis_events_v1.jsonl"
    states = _latest_hypothesis_states(hypothesis_ledger)
    eligible_rows = []
    manifest_mismatch_rows = 0
    for row in evidence_rows:
        state = states.get(row["hypothesis_id"], {})
        if state.get("status") not in ("PREREGISTERED", "TESTING", "INCONCLUSIVE"):
            continue
        if (
            row.get("preregistration_sha256") != state.get("preregistration_sha256")
            or row.get("source_manifest_sha256") != state.get("source_manifest_sha256")
        ):
            manifest_mismatch_rows += 1
            continue
        eligible_rows.append(row)

    transitions = []
    for row in eligible_rows:
        state = states[row["hypothesis_id"]]
        if state["status"] == "PREREGISTERED":
            transitions.append(build_hypothesis_transition_event(
                hypothesis_id=row["hypothesis_id"],
                previous_status="PREREGISTERED",
                next_status="TESTING",
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="First verified TRAIN/OOS evidence rows match the pinned preregistration and source manifest.",
            ))
        elif state["status"] == "INCONCLUSIVE" and state.get("evidence_sha256") != canonical_sha256(row):
            transitions.append(build_hypothesis_transition_event(
                hypothesis_id=row["hypothesis_id"],
                previous_status="INCONCLUSIVE",
                next_status="TESTING",
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="New independently verified evidence snapshot under the unchanged preregistration; reopen testing.",
            ))
    if transitions:
        append_hypothesis_events(hypothesis_ledger, transitions)
        states = _latest_hypothesis_states(hypothesis_ledger)

    testing = [
        row for row in eligible_rows
        if states.get(row["hypothesis_id"], {}).get("status") == "TESTING"
        and row.get("preregistration_sha256") == states[row["hypothesis_id"]].get("preregistration_sha256")
        and row.get("source_manifest_sha256") == states[row["hypothesis_id"]].get("source_manifest_sha256")
    ]
    results = evaluate_hypothesis_tournament(testing) if testing else {
        "results": [],
        "safety": {"execution_enabled": False, "orders_placed": False, "policy_mutation_enabled": False},
    }
    final_events = []
    for result in results.get("results", []):
        if result["status"] in ("ACCEPTED", "REJECTED", "INCONCLUSIVE"):
            state = states[result["hypothesis_id"]]
            final_events.append(build_hypothesis_transition_event(
                hypothesis_id=result["hypothesis_id"],
                previous_status="TESTING",
                next_status=result["status"],
                evidence_sha256=result["evidence_sha256"],
                preregistration_sha256=state["preregistration_sha256"],
                source_manifest_sha256=state["source_manifest_sha256"],
                rationale="Automated paired exact OOS net-R sign test with Holm correction; see immutable tournament report.",
            ))
    if final_events:
        append_hypothesis_events(hypothesis_ledger, final_events)
    status = "TOURNAMENT_EVALUATED" if testing else "WAITING_FOR_PREREGISTERED_INDEPENDENT_OOS_EVIDENCE"
    report = {
        "schema": "hes_blackbox_continuous_tournament_v1",
        "status": status, "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "family_evidence_audit": family_audit, "evidence_collection": evidence_counts,
        "hypotheses_with_eligible_evidence": len(evidence_rows),
        "hypothesis_state_gate": {
            "registered_hash_matched_rows": len(eligible_rows),
            "manifest_mismatch_rows": manifest_mismatch_rows,
            "transitions_to_testing": sum(1 for event in transitions if event.get("previous_status") == "PREREGISTERED"),
        },
        "hypotheses_tested": len(results.get("results", [])),
        "tournament": results,
        "safety": {"execution_enabled": False, "orders_placed": False,
                   "policy_mutation_enabled": False, "production_approved": False,
                   "risk_gate_bypass": False},
    }
    out = base / "blackbox_continuous_tournament_v1_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report