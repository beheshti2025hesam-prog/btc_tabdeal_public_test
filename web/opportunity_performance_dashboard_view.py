"""Read-only, provenance-checked opportunity-to-performance dashboard projection."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Any
import json
import os

EXPECTED_REPORT_SCHEMA = "hes_strategy_policy_v2_forward_evaluation"
EXPECTED_SOURCE = "gateio_public_spot"
EXPECTED_SYMBOL = "BTC_USDT"
LEGACY_FAMILY_ROUTE_VERSIONS = {
    "range_mean_reversion": {
        "hes-range-mean-reversion-research-v1.1": "hes-strategy-family-router-v1.0.0",
    },
}
CANDIDATE_SCHEMA = "hes_strategy_policy_v2_paper_candidate"
OUTCOME_SCHEMA = "hes_strategy_policy_v2_paper_outcome"
MOTHER_SCHEMA = "hes_mother_decision_journal_event_v1"
DEFAULT_REPORT = Path("/opt/hes-trade-agent/data/forward/strategy_policy_v2_eval_report.json")
DEFAULT_JOURNAL = Path("/opt/hes-trade-agent/data/forward/trade_journal_v2.jsonl")
MAX_REPORT_BYTES = 1_000_000
MAX_LEDGER_BYTES = 20_000_000
MAX_JOURNAL_BYTES = 100_000_000
MAX_LINE_BYTES = 512_000
_CACHE_LOCK = RLock()
_CACHE: dict[tuple[str, str], tuple[int, int, Any]] = {}


class OpportunityPerformanceDashboardError(ValueError):
    """Canonical opportunity or performance evidence is unavailable or invalid."""


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise OpportunityPerformanceDashboardError("report_timestamp_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OpportunityPerformanceDashboardError("report_timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OpportunityPerformanceDashboardError("report_timestamp_not_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _regular_file(path: Path, max_bytes: int, code: str):
    try:
        if path.is_symlink() or not path.is_file():
            raise OpportunityPerformanceDashboardError(code)
        stat = path.stat()
        if stat.st_size <= 0 or stat.st_size > max_bytes:
            raise OpportunityPerformanceDashboardError(code + "_size_invalid")
        return stat
    except OpportunityPerformanceDashboardError:
        raise
    except OSError as exc:
        raise OpportunityPerformanceDashboardError(code) from exc


def _read_json_report(path: Path):
    stat = _regular_file(path, MAX_REPORT_BYTES, "report_unavailable")
    try:
        raw = path.read_bytes()
        after = path.stat()
        if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
            raise OpportunityPerformanceDashboardError("report_changed_during_read")
        report = json.loads(raw.decode("utf-8", errors="strict"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OpportunityPerformanceDashboardError("report_invalid") from exc
    if not isinstance(report, dict) or report.get("schema") != EXPECTED_REPORT_SCHEMA:
        raise OpportunityPerformanceDashboardError("report_schema_mismatch")
    return report, raw, stat


def _read_jsonl(path: Path, expected_schema: str, cache_kind: str):
    stat = _regular_file(path, MAX_LEDGER_BYTES, cache_kind + "_unavailable")
    cache_key = (cache_kind, str(path))
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2], {"size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns, "cached": True}
    records = []
    seen = set()
    try:
        with path.open("rb") as handle:
            for line_no, line in enumerate(handle, 1):
                if len(line) > MAX_LINE_BYTES or not line.endswith(b"\n"):
                    raise OpportunityPerformanceDashboardError(cache_kind + "_line_invalid")
                try:
                    record = json.loads(line.decode("utf-8", errors="strict"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise OpportunityPerformanceDashboardError(cache_kind + "_json_invalid") from exc
                if not isinstance(record, dict) or record.get("schema") != expected_schema:
                    raise OpportunityPerformanceDashboardError(cache_kind + "_schema_mismatch")
                event_id = record.get("event_id")
                if not isinstance(event_id, str) or not event_id or event_id in seen:
                    raise OpportunityPerformanceDashboardError(cache_kind + "_event_identity_invalid")
                seen.add(event_id)
                records.append(record)
        after = path.stat()
        if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
            raise OpportunityPerformanceDashboardError(cache_kind + "_changed_during_read")
    except OpportunityPerformanceDashboardError:
        raise
    except OSError as exc:
        raise OpportunityPerformanceDashboardError(cache_kind + "_unavailable") from exc
    with _CACHE_LOCK:
        _CACHE[cache_key] = (stat.st_size, stat.st_mtime_ns, records)
    return records, {"size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns, "cached": False}


def _journal_summary(path: Path):
    stat = _regular_file(path, MAX_JOURNAL_BYTES, "decision_journal_unavailable")
    cache_key = ("mother_journal", str(path))
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2], {"size_bytes": stat.st_size, "cached": True}
    total = 0
    schema_counts = Counter()
    seen = set()
    mother_gates = Counter()
    mother_reasons = Counter()
    mother_regimes = Counter()
    mother_directions = Counter()
    mother_count = 0
    digest = sha256()
    try:
        with path.open("rb") as handle:
            for line in handle:
                total += 1
                if len(line) > MAX_LINE_BYTES or not line.endswith(b"\n"):
                    raise OpportunityPerformanceDashboardError("decision_journal_line_invalid")
                digest.update(line)
                try:
                    record = json.loads(line.decode("utf-8", errors="strict"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise OpportunityPerformanceDashboardError("decision_journal_json_invalid") from exc
                if not isinstance(record, dict):
                    raise OpportunityPerformanceDashboardError("decision_journal_record_invalid")
                event_id = record.get("event_id")
                if not isinstance(event_id, str) or not event_id or event_id in seen:
                    raise OpportunityPerformanceDashboardError("decision_journal_event_identity_invalid")
                seen.add(event_id)
                schema = record.get("schema", "NO_SCHEMA")
                schema_counts[str(schema)] += 1
                if schema != MOTHER_SCHEMA:
                    continue
                mother_count += 1
                if (
                    record.get("decision") != "NO_TRADE"
                    or record.get("execution_enabled") is not False
                    or record.get("orders_placed") is not False
                    or record.get("policy_mutation_enabled") is not False
                ):
                    raise OpportunityPerformanceDashboardError("mother_journal_safety_boundary_violation")
                gate = record.get("decision_gate") or record.get("rejected_at") or "UNKNOWN"
                mother_gates[str(gate)] += 1
                mother_regimes[str(record.get("market_regime") or "UNKNOWN")] += 1
                mother_directions[str(record.get("direction") or "UNKNOWN")] += 1
                reasons = _reason_values(record.get("reason_codes", record.get("gate_reasons", [])), "mother_journal")
                for reason in reasons:
                    mother_reasons[reason] += 1
        after = path.stat()
        if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
            raise OpportunityPerformanceDashboardError("decision_journal_changed_during_read")
    except OpportunityPerformanceDashboardError:
        raise
    except OSError as exc:
        raise OpportunityPerformanceDashboardError("decision_journal_unavailable") from exc
    payload = {
        "total_records": total,
        "schema_counts": dict(schema_counts),
        "mother_decision_records": mother_count,
        "mother_gate_counts": dict(mother_gates),
        "mother_reason_counts": dict(mother_reasons),
        "mother_regime_counts": dict(mother_regimes),
        "mother_direction_counts": dict(mother_directions),
        "sha256": digest.hexdigest(),
    }
    with _CACHE_LOCK:
        _CACHE[cache_key] = (stat.st_size, stat.st_mtime_ns, payload)
    return payload, {"size_bytes": stat.st_size, "cached": False}


def _cached_sha256(path: Path) -> str:
    stat = _regular_file(path, 100_000_000, "range_source_unavailable")
    cache_key = ("source_sha256", str(path))
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
    digest = sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        after = path.stat()
    except OSError as exc:
        raise OpportunityPerformanceDashboardError("range_source_unavailable") from exc
    if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
        raise OpportunityPerformanceDashboardError("range_source_changed_during_hash")
    value = digest.hexdigest()
    with _CACHE_LOCK:
        _CACHE[cache_key] = (stat.st_size, stat.st_mtime_ns, value)
    return value


def _read_range_shadow_report(data_root: Path, *, now: datetime, max_age_seconds: int):
    path = data_root / "range_strategy_v2_forward_shadow_latest.json"
    stat = _regular_file(path, MAX_REPORT_BYTES, "range_shadow_report_unavailable")
    age = now.timestamp() - stat.st_mtime
    if age < -5 or age > max_age_seconds:
        raise OpportunityPerformanceDashboardError("range_shadow_report_stale_or_future")
    try:
        raw = path.read_bytes()
        after = path.stat()
        if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
            raise OpportunityPerformanceDashboardError("range_shadow_report_changed_during_read")
        report = json.loads(raw.decode("utf-8", errors="strict"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OpportunityPerformanceDashboardError("range_shadow_report_invalid") from exc
    if (
        not isinstance(report, dict)
        or report.get("schema") != "hes_range_strategy_v2_forward_shadow_report"
        or report.get("status") != "RESEARCH_ONLY_NOT_ACTIVE"
        or report.get("execution_enabled") is not False
        or report.get("orders_placed") is not False
    ):
        raise OpportunityPerformanceDashboardError("range_shadow_report_identity_or_safety_invalid")
    expected_files = {
        "15m": "global_market_candles_v1.jsonl",
        "1m": "global_market_candles_1m_v1.jsonl",
        "1h": "global_market_candles_1h_v1.jsonl",
        "4h": "global_market_candles_4h_v1.jsonl",
    }
    source_files = report.get("source_files")
    if not isinstance(source_files, dict):
        raise OpportunityPerformanceDashboardError("range_shadow_source_manifest_missing")
    verified_sources = {}
    mismatched_sources = []
    for timeframe, filename in expected_files.items():
        item = source_files.get(timeframe)
        expected_path = data_root / filename
        if (
            not isinstance(item, dict)
            or item.get("path") != str(expected_path)
            or not isinstance(item.get("sha256"), str)
            or len(item["sha256"]) != 64
        ):
            raise OpportunityPerformanceDashboardError("range_shadow_source_manifest_invalid:" + timeframe)
        rows = _nonnegative_int(item.get("rows"), "range_source_rows_" + timeframe)
        actual_hash = _cached_sha256(expected_path)
        hash_verified = actual_hash == item["sha256"]
        if not hash_verified:
            mismatched_sources.append(timeframe)
        verified_sources[timeframe] = {
            "rows": rows,
            "last_close_utc": item.get("last_close_utc"),
            "sha256_verified": hash_verified,
        }
    candidate_count = _nonnegative_int(report.get("candidate_setup_count"), "range_candidate_setup_count")
    raw_reasons = report.get("rejection_reason_counts")
    if not isinstance(raw_reasons, dict):
        raise OpportunityPerformanceDashboardError("range_shadow_rejection_counts_invalid")
    reasons = {}
    for reason, count in raw_reasons.items():
        if not isinstance(reason, str) or not reason:
            raise OpportunityPerformanceDashboardError("range_shadow_rejection_reason_invalid")
        reasons[reason] = _nonnegative_int(count, "range_rejection_" + reason)
    evaluated = candidate_count + sum(reasons.values())
    costs = report.get("cost_scenarios")
    if not isinstance(costs, dict) or set(costs) != {"5", "10", "15", "30"}:
        raise OpportunityPerformanceDashboardError("range_shadow_cost_scenarios_invalid")
    cost_summary = {}
    for basis_points, item in costs.items():
        if not isinstance(item, dict):
            raise OpportunityPerformanceDashboardError("range_shadow_cost_scenario_invalid")
        raw_candidates = _nonnegative_int(item.get("raw_candidates"), "range_raw_candidates_" + basis_points)
        if raw_candidates != candidate_count:
            raise OpportunityPerformanceDashboardError("range_shadow_cost_candidate_mismatch")
        scenario = {
            key: _nonnegative_int(item.get(key), "range_cost_" + basis_points + "_" + key)
            for key in ("raw_candidates", "cost_pass", "cost_reject",
                        "one_minute_window_complete", "one_minute_window_missing")
        }
        if scenario["cost_pass"] + scenario["cost_reject"] != raw_candidates:
            raise OpportunityPerformanceDashboardError("range_shadow_cost_reconciliation_failed:" + basis_points)
        if scenario["one_minute_window_complete"] + scenario["one_minute_window_missing"] != scenario["cost_pass"]:
            raise OpportunityPerformanceDashboardError("range_shadow_precision_reconciliation_failed:" + basis_points)
        cost_summary[basis_points] = scenario
    top_reasons = [
        {"reason_code": key, "count": value,
         "share_pct": round(value * 100.0 / evaluated, 2) if evaluated else None}
        for key, value in sorted(reasons.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    setup_mismatches = [tf for tf in mismatched_sources if tf in {"15m", "1h", "4h"}]
    precision_mismatch = "1m" in mismatched_sources
    return {
        "status": "STALE_SETUP_SOURCE_MISMATCH" if setup_mismatches else "VERIFIED_RESEARCH_ONLY",
        "current_data_verified": not mismatched_sources,
        "setup_data_verified": not setup_mismatches,
        "precision_data_verified": not precision_mismatch,
        "cost_scenarios_current": not precision_mismatch,
        "setup_source_mismatch_timeframes": setup_mismatches,
        "source_hash_mismatch_timeframes": mismatched_sources,
        "activation_state": "RESEARCH_ONLY_NOT_ACTIVE",
        "generated_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "report_sha256": sha256(raw).hexdigest(),
        "report_age_seconds": round(max(0.0, age), 3),
        "evaluated_setup_windows": evaluated,
        "research_candidate_setups": candidate_count,
        "first_failure_reason_counts": top_reasons,
        "rejection_attribution": "FIRST_FAILURE_ONLY_NOT_INDEPENDENT_GATE_FAILURES",
        "cost_scenarios": cost_summary,
        "source_files": verified_sources,
        "limitations": report.get("limitations") if isinstance(report.get("limitations"), list) else [],
        "execution_enabled": False,
        "orders_placed": False,
        "decision_authority": False,
    }


def _read_indicator_forward_paper(data_root: Path, *, now: datetime, max_age_seconds: int):
    report_path = data_root / "indicator_strategy_forward_paper_report_v1.json"
    state_path = data_root / "indicator_strategy_forward_paper_state_v1.json"
    journal_path = data_root / "indicator_strategy_forward_paper_journal_v1.jsonl"
    outcomes_path = data_root / "indicator_strategy_forward_paper_outcomes_v1.jsonl"

    def read_small_json(path: Path, schema: str, code: str):
        stat = _regular_file(path, MAX_REPORT_BYTES, code + "_unavailable")
        try:
            raw = path.read_bytes()
            after = path.stat()
            if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
                raise OpportunityPerformanceDashboardError(code + "_changed_during_read")
            value = json.loads(raw.decode("utf-8", errors="strict"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OpportunityPerformanceDashboardError(code + "_invalid") from exc
        if not isinstance(value, dict) or value.get("schema") != schema:
            raise OpportunityPerformanceDashboardError(code + "_schema_mismatch")
        return value

    report = read_small_json(report_path, "hes_indicator_strategy_forward_paper_report_v1", "indicator_paper_report")
    updated = _timestamp(report.get("updated_at"))
    age = (now - updated).total_seconds()
    if age < -5 or age > max_age_seconds:
        raise OpportunityPerformanceDashboardError("indicator_paper_report_stale_or_future")
    if report.get("source") != EXPECTED_SOURCE or report.get("symbol") != EXPECTED_SYMBOL:
        raise OpportunityPerformanceDashboardError("indicator_paper_market_identity_mismatch")
    if report.get("status") != "DAEMON_LOOP_ACTIVE":
        raise OpportunityPerformanceDashboardError("indicator_paper_daemon_not_active")
    safety = report.get("safety")
    required_safety = {
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
        "performance_eligible": False,
        "research_only": True,
        "risk_gate_bypass": False,
        "training_label_eligible": False,
    }
    if not isinstance(safety, dict) or any(safety.get(key) is not value for key, value in required_safety.items()):
        raise OpportunityPerformanceDashboardError("indicator_paper_safety_contract_violation")

    state = read_small_json(state_path, "hes_indicator_strategy_forward_paper_state_v2", "indicator_paper_state")
    journal, journal_meta = _read_jsonl(journal_path, "hes_indicator_strategy_forward_decision_v1", "indicator_paper_journal")
    outcomes, outcomes_meta = _read_jsonl(outcomes_path, "hes_indicator_strategy_forward_outcome_v1", "indicator_paper_outcomes")
    if len(journal) != _nonnegative_int(report.get("decision_records"), "indicator_decision_records"):
        raise OpportunityPerformanceDashboardError("indicator_paper_journal_count_mismatch")
    if len(outcomes) != _nonnegative_int(report.get("outcome_records"), "indicator_outcome_records"):
        raise OpportunityPerformanceDashboardError("indicator_paper_outcome_count_mismatch")

    opened_event_ids = {row["event_id"] for row in journal if row.get("status") == "OPENED"}
    decision_counts = Counter()
    status_counts = Counter()
    direction_counts = Counter()
    opened_direction_counts = Counter()
    reason_counts = Counter()
    for row in journal:
        if (
            row.get("candidate_generation_authorized") is not False
            or row.get("decision_authority") is not False
            or row.get("execution_enabled") is not False
            or row.get("orders_placed") is not False
            or row.get("performance_eligible") is not False
            or row.get("research_only") is not True
            or row.get("risk_gate_bypass") is not False
            or row.get("training_label_eligible") is not False
        ):
            raise OpportunityPerformanceDashboardError("indicator_paper_journal_safety_violation")
        decision = row.get("decision")
        status = row.get("status")
        if not isinstance(decision, str) or not isinstance(status, str):
            raise OpportunityPerformanceDashboardError("indicator_paper_journal_state_invalid")
        decision_counts[decision] += 1
        status_counts[status] += 1
        direction = row.get("direction")
        direction_counts[direction if isinstance(direction, str) else "NONE"] += 1
        if status == "OPENED":
            if decision not in {"LONG", "SHORT"} or direction != decision:
                raise OpportunityPerformanceDashboardError("indicator_paper_open_direction_invalid")
            opened_direction_counts[decision] += 1
        for reason in _reason_values(row.get("reason_codes"), "indicator_paper_journal"):
            reason_counts[reason] += 1

    outcome_ids = set()
    outcome_counts = Counter()
    outcome_directions = Counter()
    economics_counts = Counter()
    performance_eligible = 0
    research_label_eligible = 0
    unmatched = 0
    for row in outcomes:
        event_id = row.get("event_id")
        candidate_id = row.get("candidate_event_id")
        if not isinstance(event_id, str) or not isinstance(candidate_id, str) or event_id in outcome_ids:
            raise OpportunityPerformanceDashboardError("indicator_paper_outcome_identity_invalid")
        outcome_ids.add(event_id)
        if candidate_id not in opened_event_ids:
            unmatched += 1
        if (
            row.get("candidate_generation_authorized", safety["candidate_generation_authorized"]) is not False
            or row.get("decision_authority") is not False
            or row.get("execution_enabled") is not False
            or row.get("orders_placed") is not False
            or row.get("performance_eligible") is not False
            or row.get("research_only") is not True
            or row.get("risk_gate_bypass", safety["risk_gate_bypass"]) is not False
            or row.get("training_label_eligible") is not False
        ):
            raise OpportunityPerformanceDashboardError("indicator_paper_outcome_safety_violation")
        outcome = row.get("outcome")
        direction = row.get("direction")
        economics = row.get("economics_status")
        if not isinstance(outcome, str) or not isinstance(direction, str) or not isinstance(economics, str):
            raise OpportunityPerformanceDashboardError("indicator_paper_outcome_fields_invalid")
        outcome_counts[outcome] += 1
        outcome_directions[direction] += 1
        economics_counts[economics] += 1
        performance_eligible += int(row["performance_eligible"])
        research_label_eligible += int(row.get("research_label_eligible") is True)
    if unmatched:
        raise OpportunityPerformanceDashboardError("indicator_paper_outcome_linkage_incomplete")

    active_report = report.get("active_positions_by_variant")
    active_state = state.get("active")
    if not isinstance(active_report, dict) or not isinstance(active_state, dict) or set(active_report) != set(active_state):
        raise OpportunityPerformanceDashboardError("indicator_paper_active_position_mismatch")
    active_count = len(active_report)
    opened_count = status_counts.get("OPENED", 0)
    if opened_count != len(outcomes) + active_count:
        raise OpportunityPerformanceDashboardError("indicator_paper_open_outcome_reconciliation_failed")

    decisive = outcome_counts.get("TAKE_PROFIT", 0) + outcome_counts.get("STOP_LOSS", 0)
    raw_win_rate = round(outcome_counts.get("TAKE_PROFIT", 0) * 100.0 / decisive, 2) if decisive else None
    method = report.get("method") if isinstance(report.get("method"), dict) else {}
    return {
        "status": "VERIFIED_RESEARCH_ONLY",
        "generated_at": updated.isoformat(),
        "report_age_seconds": round(max(0.0, age), 3),
        "daemon_status": report.get("status"),
        "decision_records": len(journal),
        "decision_counts": dict(decision_counts),
        "status_counts": dict(status_counts),
        "no_qualified_setup_records": status_counts.get("NO_QUALIFIED_SETUP", 0),
        "overlap_blocked_records": status_counts.get("BLOCKED_OVERLAPPING_POSITION", 0),
        "research_only_open_records": opened_count,
        "research_only_open_direction_counts": dict(opened_direction_counts),
        "active_research_positions": active_count,
        "outcome_records": len(outcomes),
        "outcome_counts": dict(outcome_counts),
        "outcome_direction_counts": dict(outcome_directions),
        "raw_research_win_rate_pct": raw_win_rate,
        "performance_eligible_outcomes": performance_eligible,
        "research_label_eligible_outcomes": research_label_eligible,
        "authorized_paper_trade_count": 0,
        "candidate_generation_authorized": False,
        "decision_authority": False,
        "execution_enabled": False,
        "orders_placed": False,
        "research_only": True,
        "training_label_eligible": False,
        "economics_status_counts": dict(economics_counts),
        "reason_counts": [
            {"reason_code": key, "count": value}
            for key, value in sorted(reason_counts.items(), key=lambda item: (-item[1], item[0]))[:12]
        ],
        "cost_assumption_round_trip_bps": method.get("round_trip_cost_bps_assumption"),
        "entry_method": method.get("entry"),
        "same_candle_stop_target": method.get("same_candle_stop_target"),
        "limitations": report.get("limitations") if isinstance(report.get("limitations"), list) else [],
        "unmatched_outcomes": unmatched,
        "journal_cached": journal_meta["cached"],
        "outcomes_cached": outcomes_meta["cached"],
    }


def _nonnegative_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise OpportunityPerformanceDashboardError("invalid_metric:" + name)
    return value


def _reason_values(value: Any, name: str) -> set[str]:
    if value is None:
        return set()
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise OpportunityPerformanceDashboardError("invalid_reason_codes:" + name)
    return set(value)


def _top(counter: Counter, limit: int = 12):
    rejected = ((key, value) for key, value in counter.items() if not key.startswith("ALL_") and not key.endswith("_PASSED"))
    return [{"reason_code": key, "count": value} for key, value in sorted(rejected, key=lambda item: (-item[1], item[0]))[:limit]]


def _state_counts(counter: Counter):
    return {"passed": counter.get("PASS", 0), "rejected": counter.get("FAIL", 0), "unknown": counter.get("UNKNOWN", 0)}


def read_opportunity_performance_dashboard(
    *, report_path=None, journal_path=None, now=None, max_age_seconds=1800
) -> dict[str, Any]:
    """Build a cached, read-only view from canonical evaluator ledgers and the Mother journal."""
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds < 1:
        raise OpportunityPerformanceDashboardError("freshness_policy_invalid")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise OpportunityPerformanceDashboardError("clock_not_timezone_aware")
    current = current.astimezone(timezone.utc)

    report_file = Path(report_path or os.environ.get("HES_STRATEGY_V2_REPORT_PATH", str(DEFAULT_REPORT)))
    journal_file = Path(journal_path or os.environ.get("HES_TRADE_JOURNAL_PATH", str(DEFAULT_JOURNAL)))
    report, raw_report, report_stat = _read_json_report(report_file)
    if report.get("source") != EXPECTED_SOURCE or report.get("symbol") != EXPECTED_SYMBOL:
        raise OpportunityPerformanceDashboardError("report_market_identity_mismatch")
    if report.get("execution_enabled") is not False or report.get("orders_placed") is not False:
        raise OpportunityPerformanceDashboardError("report_execution_boundary_violation")
    updated = _timestamp(report.get("updated_at"))
    age = (current - updated).total_seconds()
    if age < -5 or age > max_age_seconds:
        raise OpportunityPerformanceDashboardError("report_stale_or_future")
    provenance = report.get("market_data_provenance")
    if (
        not isinstance(provenance, dict)
        or provenance.get("schema") != "hes_market_data_batch_provenance_v1"
        or provenance.get("source") != EXPECTED_SOURCE
        or provenance.get("symbol") != EXPECTED_SYMBOL
    ):
        raise OpportunityPerformanceDashboardError("market_data_provenance_invalid")

    family_report = report.get("strategy_family_results")
    metrics = report.get("performance_metrics")
    if not isinstance(family_report, dict) or family_report.get("schema") != "hes_strategy_family_results_report_v1":
        raise OpportunityPerformanceDashboardError("family_results_report_invalid")
    if not isinstance(metrics, dict):
        raise OpportunityPerformanceDashboardError("performance_metrics_missing")
    if family_report.get("canonical_candidates_file") != "strategy_policy_v2_eval_candidates.jsonl":
        raise OpportunityPerformanceDashboardError("candidate_ledger_identity_invalid")
    if family_report.get("canonical_outcomes_file") != "strategy_policy_v2_eval_outcomes.jsonl":
        raise OpportunityPerformanceDashboardError("outcome_ledger_identity_invalid")
    candidates_path = report_file.parent / "strategy_policy_v2_eval_candidates.jsonl"
    outcomes_path = report_file.parent / "strategy_policy_v2_eval_outcomes.jsonl"
    candidates, candidate_meta = _read_jsonl(candidates_path, CANDIDATE_SCHEMA, "candidate_ledger")
    outcomes, outcome_meta = _read_jsonl(outcomes_path, OUTCOME_SCHEMA, "outcome_ledger")

    expected_candidates = _nonnegative_int(metrics.get("candidate_records"), "candidate_records")
    expected_outcomes = _nonnegative_int(metrics.get("outcome_records"), "outcome_records")
    if len(candidates) != expected_candidates or len(outcomes) != expected_outcomes:
        raise OpportunityPerformanceDashboardError("ledger_report_count_mismatch")
    candidate_ids = {row["candidate_event_id"] for row in candidates if isinstance(row.get("candidate_event_id"), str)}
    if len(candidate_ids) != len(candidates):
        raise OpportunityPerformanceDashboardError("candidate_link_identity_invalid")
    candidate_by_id = {row["candidate_event_id"]: row for row in candidates}

    direction_counts = Counter()
    final_gate_decisions = Counter()
    confirmation_states = Counter()
    risk_states = Counter()
    preapproval_states = Counter()
    check_counts: dict[str, Counter] = {}
    confirmation_reasons = Counter()
    risk_reasons = Counter()
    preapproval_reasons = Counter()
    final_reasons = Counter()
    for row in candidates:
        direction = row.get("direction")
        direction_counts[direction if isinstance(direction, str) and direction in {"LONG", "SHORT"} else "UNKNOWN"] += 1
        final_decision = row.get("final_gate_decision")
        if not isinstance(final_decision, str) or not final_decision:
            raise OpportunityPerformanceDashboardError("candidate_final_gate_decision_invalid")
        final_gate_decisions[final_decision] += 1
        if type(row.get("preapproval_paper_eligible")) is not bool:
            raise OpportunityPerformanceDashboardError("candidate_preapproval_flag_invalid")
        preapproval_states["ELIGIBLE" if row["preapproval_paper_eligible"] else "BLOCKED"] += 1
        for reason in _reason_values(row.get("preapproval_paper_reasons"), "preapproval_paper"):
            preapproval_reasons[reason] += 1
        for reason in _reason_values(row.get("final_gate_reasons"), "final_gate"):
            final_reasons[reason] += 1
        evidence = row.get("gate_evidence")
        if not isinstance(evidence, dict):
            raise OpportunityPerformanceDashboardError("candidate_gate_evidence_missing")
        for stage, states, reasons in (
            ("confirmation", confirmation_states, confirmation_reasons),
            ("risk", risk_states, risk_reasons),
        ):
            stage_evidence = evidence.get(stage)
            state = stage_evidence.get("state") if isinstance(stage_evidence, dict) else "UNKNOWN"
            states[str(state or "UNKNOWN")] += 1
            if isinstance(stage_evidence, dict):
                for reason in _reason_values(stage_evidence.get("reason_codes"), stage):
                    reasons[reason] += 1
                checks = stage_evidence.get("checks")
                if isinstance(checks, list):
                    for check in checks:
                        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
                            continue
                        check_counter = check_counts.setdefault(check["name"], Counter())
                        state_value = check.get("state")
                        check_counter[state_value if state_value in {"PASS", "FAIL"} else "UNKNOWN"] += 1

    candidate_preapproval_by_id = {
        row["candidate_event_id"]: row["preapproval_paper_eligible"] for row in candidates
    }
    outcome_ids = set()
    outcome_candidate_ids = set()
    outcome_counts = Counter()
    outcome_preapproval = Counter()
    cohort_outcome_counts = {
        "preapproval_paper": Counter(),
        "research_only": Counter(),
    }
    eligible_outcomes = 0
    unmatched_outcomes = 0
    for row in outcomes:
        event_id = row.get("event_id")
        candidate_id = row.get("candidate_event_id")
        if not isinstance(event_id, str) or not isinstance(candidate_id, str) or event_id in outcome_ids:
            raise OpportunityPerformanceDashboardError("outcome_event_identity_invalid")
        outcome_ids.add(event_id)
        candidate = candidate_by_id.get(candidate_id)
        if candidate is None:
            unmatched_outcomes += 1
        else:
            if candidate_id in outcome_candidate_ids:
                raise OpportunityPerformanceDashboardError("duplicate_candidate_outcome")
            outcome_candidate_ids.add(candidate_id)
            if row.get("direction") != candidate.get("direction"):
                raise OpportunityPerformanceDashboardError("outcome_candidate_direction_mismatch")
            if row.get("final_gate_decision") != candidate.get("final_gate_decision"):
                raise OpportunityPerformanceDashboardError("outcome_candidate_gate_decision_mismatch")
        outcome = row.get("outcome")
        if not isinstance(outcome, str):
            raise OpportunityPerformanceDashboardError("outcome_class_invalid")
        normalized_outcome = outcome.lower()
        outcome_counts[normalized_outcome] += 1
        if type(row.get("preapproval_paper_eligible")) is not bool or type(row.get("performance_eligible")) is not bool:
            raise OpportunityPerformanceDashboardError("outcome_eligibility_flag_invalid")
        if candidate_id in candidate_preapproval_by_id:
            candidate_preapproval = candidate_preapproval_by_id[candidate_id]
            if row["preapproval_paper_eligible"] is not candidate_preapproval:
                raise OpportunityPerformanceDashboardError("outcome_candidate_cohort_mismatch")
            if row["performance_eligible"] and not candidate_preapproval:
                raise OpportunityPerformanceDashboardError("research_outcome_marked_performance_eligible")
            if row["performance_eligible"] and candidate.get("final_gate_decision") not in {"LONG", "SHORT"}:
                raise OpportunityPerformanceDashboardError("outcome_performance_not_gate_approved")
            cohort = "preapproval_paper" if candidate_preapproval else "research_only"
            outcome_preapproval["ELIGIBLE" if candidate_preapproval else "RESEARCH_ONLY"] += 1
            if normalized_outcome in {"win", "wins"}:
                cohort_outcome_counts[cohort]["wins"] += 1
            elif normalized_outcome in {"loss", "losses"}:
                cohort_outcome_counts[cohort]["losses"] += 1
        eligible_outcomes += int(row["performance_eligible"])
    if unmatched_outcomes != _nonnegative_int(metrics.get("unmatched_outcome_records"), "unmatched_outcome_records"):
        raise OpportunityPerformanceDashboardError("outcome_linkage_report_mismatch")
    if unmatched_outcomes:
        raise OpportunityPerformanceDashboardError("outcome_linkage_incomplete")

    gate = report.get("latest_gate_evidence")
    if not isinstance(gate, dict) or gate.get("final_decision") != "NO_TRADE":
        raise OpportunityPerformanceDashboardError("latest_gate_evidence_invalid")
    route = gate.get("strategy_family_route") if isinstance(gate.get("strategy_family_route"), dict) else {}
    structure = gate.get("structure") if isinstance(gate.get("structure"), dict) else {}
    confirmation = gate.get("confirmation") if isinstance(gate.get("confirmation"), dict) else {}
    risk = gate.get("risk") if isinstance(gate.get("risk"), dict) else {}

    families_raw = family_report.get("families")
    if (
        not isinstance(families_raw, dict)
        or not families_raw
        or family_report.get("execution_enabled") is not False
        or family_report.get("orders_placed") is not False
    ):
        raise OpportunityPerformanceDashboardError("family_attribution_missing_or_unsafe")
    family_candidates = Counter()
    family_outcomes = Counter()
    family_raw_outcomes: dict[str, Counter] = {}
    family_performance_eligible = Counter()
    family_preapproval_outcomes = Counter()
    candidate_family_by_id: dict[str, str | None] = {}
    unattributed_family_candidates = 0
    unattributed_family_outcomes = 0
    for candidate in candidates:
        evidence = candidate.get("gate_evidence")
        candidate_route = evidence.get("strategy_family_route") if isinstance(evidence, dict) else None
        family_id = (
            candidate.get("strategy_family_id")
            or (candidate_route.get("family_id") if isinstance(candidate_route, dict) else None)
        )
        if not isinstance(candidate_route, dict) or not isinstance(family_id, str) or family_id not in families_raw:
            candidate_family_by_id[candidate["candidate_event_id"]] = None
            unattributed_family_candidates += 1
            continue
        family_item = families_raw[family_id]
        expected_version = family_item.get("family_version")
        expected_activation = family_item.get("activation_state", family_item.get("status"))
        route_version = candidate_route.get("family_version")
        candidate_version = candidate.get("strategy_family_version")
        candidate_activation = candidate.get("strategy_family_activation_state") or candidate_route.get("activation_state")
        legacy_router = LEGACY_FAMILY_ROUTE_VERSIONS.get(family_id, {}).get(route_version)
        route_version_is_current = route_version == expected_version
        route_version_is_known_legacy = (
            isinstance(legacy_router, str)
            and candidate_route.get("router_version") == legacy_router
        )
        if (
            candidate_route.get("family_id") != family_id
            or not (route_version_is_current or route_version_is_known_legacy)
            or candidate_version not in (None, route_version)
            or candidate_activation != expected_activation
            or candidate_route.get("activation_state") != expected_activation
            or candidate.get("source") != EXPECTED_SOURCE
            or candidate.get("symbol") != EXPECTED_SYMBOL
            or candidate_route.get("symbol") != EXPECTED_SYMBOL
            or candidate_route.get("timeframe") != "15m"
            or candidate_route.get("candidate_generation_authorized") is not False
            or candidate_route.get("execution_enabled") is not False
            or candidate_route.get("orders_placed") is not False
            or candidate.get("execution_enabled") is not False
            or candidate.get("orders_placed") is not False
        ):
            raise OpportunityPerformanceDashboardError("family_candidate_identity_or_safety_mismatch")
        candidate_family_by_id[candidate["candidate_event_id"]] = family_id
        family_candidates[family_id] += 1

    for outcome in outcomes:
        family_id = candidate_family_by_id.get(outcome["candidate_event_id"])
        if family_id is None:
            unattributed_family_outcomes += 1
            continue
        family_outcomes[family_id] += 1
        outcome_name = str(outcome.get("outcome", "UNKNOWN"))
        family_raw_outcomes.setdefault(family_id, Counter())[outcome_name] += 1
        if outcome.get("performance_eligible") is True and outcome_name in {"wins", "losses", "flats"}:
            family_performance_eligible[family_id] += 1
        if outcome.get("preapproval_paper_eligible") is True:
            family_preapproval_outcomes[family_id] += 1

    if (
        _nonnegative_int(family_report.get("unattributed_candidate_count"), "family_unattributed_candidates")
        != unattributed_family_candidates
        or _nonnegative_int(family_report.get("unattributed_outcome_count"), "family_unattributed_outcomes")
        != unattributed_family_outcomes
        or _nonnegative_int(family_report.get("unmatched_outcome_count"), "family_unmatched_outcomes")
        != unmatched_outcomes
    ):
        raise OpportunityPerformanceDashboardError("family_report_linkage_reconciliation_failed")

    families = []
    for family_id, item in sorted(families_raw.items()):
        if not isinstance(item, dict):
            raise OpportunityPerformanceDashboardError("family_attribution_invalid")
        candidate_count_for_family = _nonnegative_int(item.get("candidate_count"), "family_candidate_count")
        outcome_count_for_family = _nonnegative_int(item.get("outcome_count"), "family_outcome_count")
        raw_counts = item.get("raw_outcome_counts")
        if not isinstance(raw_counts, dict):
            raise OpportunityPerformanceDashboardError("family_raw_outcome_counts_invalid")
        normalized_raw_counts = {
            str(name): _nonnegative_int(count, "family_raw_outcome_count")
            for name, count in raw_counts.items()
        }
        eligible_count = _nonnegative_int(item.get("performance_eligible_resolved"), "family_eligible_resolved")
        preapproval_count = _nonnegative_int(item.get("preapproval_paper_eligible_outcomes"), "family_preapproval_outcomes")
        if (
            candidate_count_for_family != family_candidates.get(family_id, 0)
            or outcome_count_for_family != family_outcomes.get(family_id, 0)
            or normalized_raw_counts != dict(family_raw_outcomes.get(family_id, Counter()))
            or eligible_count != family_performance_eligible.get(family_id, 0)
            or preapproval_count != family_preapproval_outcomes.get(family_id, 0)
            or item.get("execution_enabled") is not False
            or item.get("orders_placed") is not False
        ):
            raise OpportunityPerformanceDashboardError("family_report_ledger_reconciliation_failed:" + str(family_id))
        journal_event_count = _nonnegative_int(item.get("journal_event_count"), "family_journal_event_count")
        if journal_event_count != candidate_count_for_family + outcome_count_for_family:
            raise OpportunityPerformanceDashboardError("family_journal_event_count_mismatch:" + str(family_id))
        families.append({
            "family_id": family_id,
            "family_version": item.get("family_version"),
            "activation_state": item.get("activation_state", item.get("status", "UNKNOWN")),
            "candidate_count": candidate_count_for_family,
            "outcome_count": outcome_count_for_family,
            "raw_outcome_counts": normalized_raw_counts,
            "performance_eligible_resolved": eligible_count,
            "preapproval_paper_eligible_outcomes": preapproval_count,
        })

    mother, journal_meta = _journal_summary(journal_file)
    try:
        range_research = _read_range_shadow_report(report_file.parent, now=current, max_age_seconds=max_age_seconds)
    except OpportunityPerformanceDashboardError as exc:
        range_research = {
            "status": "BLOCKED",
            "reason": str(exc),
            "execution_enabled": False,
            "orders_placed": False,
            "decision_authority": False,
        }
    try:
        indicator_research = _read_indicator_forward_paper(report_file.parent, now=current, max_age_seconds=max_age_seconds)
    except OpportunityPerformanceDashboardError as exc:
        indicator_research = {
            "status": "BLOCKED",
            "reason": str(exc),
            "candidate_generation_authorized": False,
            "decision_authority": False,
            "execution_enabled": False,
            "orders_placed": False,
            "research_only": True,
        }
    candidate_count = len(candidates)
    preapproval_candidate_count = preapproval_states.get("ELIGIBLE", 0)
    preapproval_outcome_count = outcome_preapproval.get("ELIGIBLE", 0)
    eligible_resolved = _nonnegative_int(metrics.get("eligible_resolved"), "eligible_resolved")
    if eligible_resolved != eligible_outcomes:
        raise OpportunityPerformanceDashboardError("eligible_outcome_report_mismatch")
    if _nonnegative_int(metrics.get("preapproval_paper_candidate_records"), "preapproval_candidates") != preapproval_candidate_count:
        raise OpportunityPerformanceDashboardError("preapproval_candidate_report_mismatch")
    if _nonnegative_int(metrics.get("preapproval_paper_outcomes"), "preapproval_outcomes") != preapproval_outcome_count:
        raise OpportunityPerformanceDashboardError("preapproval_outcome_report_mismatch")
    for cohort, metric_prefix in (
        ("preapproval_paper", "preapproval_paper"),
        ("research_only", "research_only"),
    ):
        for result in ("wins", "losses"):
            metric_value = _nonnegative_int(metrics.get(metric_prefix + "_" + result), metric_prefix + "_" + result)
            if metric_value != cohort_outcome_counts[cohort].get(result, 0):
                raise OpportunityPerformanceDashboardError("outcome_metric_ledger_mismatch:" + metric_prefix + "_" + result)

    funnel = {
        "strategy_candidate_records": candidate_count,
        "confirmation_passed": confirmation_states.get("CONFIRMED_LONG", 0) + confirmation_states.get("CONFIRMED_SHORT", 0),
        "confirmation_rejected": confirmation_states.get("UNCONFIRMED", 0),
        "risk_approved": risk_states.get("RISK_APPROVED", 0),
        "risk_rejected": risk_states.get("RISK_REJECTED", 0),
        "preapproval_paper_eligible": preapproval_candidate_count,
        "preapproval_paper_blocked": preapproval_states.get("BLOCKED", 0),
        "outcome_records": len(outcomes),
        "preapproval_paper_outcomes": preapproval_outcome_count,
        "performance_eligible_outcomes": eligible_outcomes,
        "active_candidates_latest_run": _nonnegative_int(report.get("active_candidates"), "active_candidates"),
        "final_policy_approved": final_gate_decisions.get("LONG", 0) + final_gate_decisions.get("SHORT", 0),
        "final_policy_no_trade": final_gate_decisions.get("NO_TRADE", 0),
    }
    top_reasons = []
    for stage, counter in (
        ("confirmation", confirmation_reasons),
        ("risk", risk_reasons),
        ("preapproval_paper", preapproval_reasons),
        ("final_gate", final_reasons),
    ):
        top_reasons.extend({"stage": stage, **item} for item in _top(counter, 8))
    top_reasons.sort(key=lambda item: (-item["count"], item["stage"], item["reason_code"]))

    return {
        "schema": "hes.opportunity_performance_dashboard.v1",
        "status": "VERIFIED",
        "generated_at": current.isoformat(),
        "report_updated_at": updated.isoformat(),
        "report_age_seconds": round(max(0.0, age), 3),
        "report_sha256": sha256(raw_report).hexdigest(),
        "run_id": report.get("run_id"),
        "code_release_id": report.get("code_release_id"),
        "source": EXPECTED_SOURCE,
        "symbol": EXPECTED_SYMBOL,
        "policy_version": report.get("policy_version"),
        "market_data_provenance": provenance,
        "funnel": funnel,
        "funnel_denominator": candidate_count,
        "direction_split": dict(direction_counts),
        "gates": {
            "candidate_checks": {name: _state_counts(counter) for name, counter in sorted(check_counts.items())},
            "confirmation": {"states": dict(confirmation_states), "reasons": _top(confirmation_reasons)},
            "risk": {"states": dict(risk_states), "reasons": _top(risk_reasons)},
            "preapproval_paper": {"states": dict(preapproval_states), "reasons": _top(preapproval_reasons)},
            "final_policy": {"states": dict(final_gate_decisions), "reasons": _top(final_reasons)},
        },
        "top_rejection_reasons": top_reasons[:20],
        "families": families,
        "outcomes": {
            "raw_counts": dict(outcome_counts),
            "preapproval_vs_research_only": dict(outcome_preapproval),
            "preapproval_paper_wins": _nonnegative_int(metrics.get("preapproval_paper_wins"), "preapproval_paper_wins"),
            "preapproval_paper_losses": _nonnegative_int(metrics.get("preapproval_paper_losses"), "preapproval_paper_losses"),
            "preapproval_paper_win_rate_pct": metrics.get("preapproval_paper_win_rate_pct"),
            "preapproval_paper_net_R_sum_assumption_based": metrics.get("preapproval_paper_net_R_sum_assumption_based"),
            "research_only_wins": _nonnegative_int(metrics.get("research_only_wins"), "research_only_wins"),
            "research_only_losses": _nonnegative_int(metrics.get("research_only_losses"), "research_only_losses"),
            "research_only_win_rate_pct": metrics.get("research_only_win_rate_pct"),
            "research_only_net_R_sum_assumption_based": metrics.get("research_only_net_R_sum_assumption_based"),
            "performance_eligible_resolved": eligible_resolved,
            "performance_eligible_win_rate_pct": metrics.get("eligible_win_rate_pct"),
            "cost_model": metrics.get("cost_model", {"status": "UNKNOWN"}),
            "cost_basis": "ASSUMPTION_BASED_NOT_VERIFIED_EXCHANGE_COSTS",
        },
        "range_research": range_research,
        "indicator_research": indicator_research,
        "paper_authority": {
            "strategy_v2_approved_paper_trade_count": None,
            "strategy_v2_approved_paper_trade_count_status": "NOT_PUBLISHED_BY_CANONICAL_EVALUATOR",
            "indicator_authorized_paper_trade_count": indicator_research.get("authorized_paper_trade_count") if indicator_research.get("status") == "VERIFIED_RESEARCH_ONLY" else None,
            "indicator_lane_authority_status": "RESEARCH_ONLY_NO_DECISION_AUTHORITY",
        },
        "latest_runtime": {
            "market_regime": structure.get("regime", "UNKNOWN"),
            "structure_status": structure.get("status", "UNKNOWN"),
            "family_id": route.get("family_id"),
            "family_version": route.get("family_version"),
            "family_activation_state": route.get("activation_state", "UNKNOWN"),
            "family_route_state": route.get("state", "UNKNOWN"),
            "candidate_generation_authorized": route.get("candidate_generation_authorized") is True,
            "paper_candidate_generation_authorized": route.get("paper_candidate_generation_authorized") is True,
            "route_reason_codes": route.get("reason_codes") if isinstance(route.get("reason_codes"), list) else [],
            "confirmation_state": confirmation.get("state", "UNKNOWN"),
            "confirmation_reason_codes": confirmation.get("reason_codes") if isinstance(confirmation.get("reason_codes"), list) else [],
            "risk_state": risk.get("state", "UNKNOWN"),
            "risk_reason_codes": risk.get("reason_codes") if isinstance(risk.get("reason_codes"), list) else [],
            "observed_at": structure.get("observed_at"),
        },
        "mother_journal": {
            "decision_records": mother["mother_decision_records"],
            "gate_counts": mother["mother_gate_counts"],
            "top_reason_codes": _top(Counter(mother["mother_reason_counts"]), 15),
            "regime_counts": mother["mother_regime_counts"],
            "direction_counts": mother["mother_direction_counts"],
        },
        "data_quality": {
            "candidate_records": len(candidates),
            "outcome_records": len(outcomes),
            "unmatched_outcome_records": unmatched_outcomes,
            "unattributed_candidate_records": _nonnegative_int(family_report.get("unattributed_candidate_count"), "unattributed_candidates"),
            "unattributed_outcome_records": _nonnegative_int(family_report.get("unattributed_outcome_count"), "unattributed_outcomes"),
            "family_unmatched_outcome_records": _nonnegative_int(family_report.get("unmatched_outcome_count"), "family_unmatched_outcomes"),
            "journal_records": mother["total_records"],
            "indicator_decision_records": indicator_research.get("decision_records") if indicator_research.get("status") == "VERIFIED_RESEARCH_ONLY" else None,
            "indicator_outcome_records": indicator_research.get("outcome_records") if indicator_research.get("status") == "VERIFIED_RESEARCH_ONLY" else None,
            "indicator_unmatched_outcomes": indicator_research.get("unmatched_outcomes") if indicator_research.get("status") == "VERIFIED_RESEARCH_ONLY" else None,
            "journal_sha256": mother["sha256"],
            "journal_cached": journal_meta["cached"],
            "candidate_ledger_bytes": candidate_meta["size_bytes"],
            "outcome_ledger_bytes": outcome_meta["size_bytes"],
            "report_bytes": report_stat.st_size,
        },
        "sample_size_policy": {
            "100_resolved_outcomes_is_later_statistical_evidence_gate": True,
            "is_operating_objective": False,
        },
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": False,
        "outcomes_inferred": False,
        "read_only": True,
    }
