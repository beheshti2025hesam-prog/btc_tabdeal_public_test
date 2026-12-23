#!/usr/bin/env python3
"""Independent, read-only anti-overfitting audit for frozen SDE Wave02 evidence.

This tool does not run the evaluator, read candle data, open the source data
manifest, or access the sealed 2025 holdout. It audits only the frozen evidence
artifacts, preregistration/policy source files, and evaluator source at the
recorded run commit.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA = "hes.sde_wave02_anti_overfitting_audit.v1"
EVIDENCE_MANIFEST = "SDE_WAVE_02_EVIDENCE_MANIFEST_V1.json"
INDEPENDENT_AUDIT = "SDE_WAVE_02_INDEPENDENT_AUDIT_V1.json"
RESULTS_FILE = "SDE_WAVE_02_RESULTS_2021_2024_V2.json"
TIMEFRAME_SECONDS = 14_400
DEV_START = 1_609_459_200
DEV_END = 1_704_067_200
EXPLORATORY_START = 1_704_067_200
EXPLORATORY_END = 1_735_689_600
HOLDOUT_2025_START = 1_735_689_600
SPLITS = {
    "development_2021_2023": (DEV_START, DEV_END),
    "exploratory_2024": (EXPLORATORY_START, EXPLORATORY_END),
}
HYPOTHESES = {
    "BULL-VOLATILITY-01": ("BULL", "LONG", 24),
    "BEAR-VOLATILITY-01": ("BEAR", "SHORT", 24),
    "RANGE-VOLUME-PROFILE-01": ("RANGE", "BOTH", 12),
}
COST_SCENARIOS = (
    "20bps",
    "30bps",
    "32bps_primary_unverified",
    "40bps",
    "50bps",
)
EXPECTED_COSTS = {
    "20bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 0.0},
    "30bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 5.0},
    "32bps_primary_unverified": {
        "fee_bps_per_side": 11.0,
        "slippage_bps_per_side": 5.0,
    },
    "40bps": {"fee_bps_per_side": 10.0, "slippage_bps_per_side": 10.0},
    "50bps": {"fee_bps_per_side": 15.0, "slippage_bps_per_side": 10.0},
}
EXPECTED_AUTHORITY = {
    "research_only": True,
    "decision_authority": False,
    "candidate_generation_authorized": False,
    "risk_gate_bypass": False,
    "paper_activation": False,
    "execution_enabled": False,
    "orders_placed": False,
}
REGISTRY_PATH = "reports/research/SDE_WAVE_02_HYPOTHESIS_REGISTRY_V1_2026-12-20.json"
POLICY_PATH = "research/sde_causal_regime_labeler_v2.py"
RUN_SCRIPT_PATH = "research/sde_wave02_evaluator_v2.py"
EXPECTED_JOURNAL_NAMES = {
    f"{split}__{hypothesis}__journal_v2.jsonl"
    for split in SPLITS
    for hypothesis in HYPOTHESES
}
EXPECTED_EVIDENCE_FILES = EXPECTED_JOURNAL_NAMES | {
    INDEPENDENT_AUDIT,
    RESULTS_FILE,
}


class AuditError(RuntimeError):
    pass


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _close(left: Any, right: Any, tolerance: float = 1e-10) -> bool:
    try:
        return math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def _record_check(
    checks: dict[str, dict[str, Any]],
    errors: list[str],
    name: str,
    passed: bool,
    detail: Any = None,
) -> None:
    checks[name] = {"passed": bool(passed), "detail": detail}
    if not passed:
        errors.append(name)


def _profit_factor(values: list[float]) -> float | str:
    positive = sum(value for value in values if value > 0)
    negative = abs(sum(value for value in values if value < 0))
    if negative == 0:
        return "INF" if positive > 0 else 0.0
    return positive / negative


def _wilson_interval(wins: int, total: int) -> list[float] | None:
    if total <= 0:
        return None
    z = 1.959963984540054
    p = wins / total
    denominator = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denominator
    half = z * math.sqrt(
        p * (1.0 - p) / total + z * z / (4.0 * total * total)
    ) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def _max_drawdown(outcomes: list[dict[str, Any]], values: list[float]) -> float:
    ordered = sorted(
        zip(outcomes, values),
        key=lambda item: int(item[0]["outcome"]["exit_timestamp"]),
    )
    cumulative = 0.0
    peak = 0.0
    drawdown = 0.0
    for _event, value in ordered:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    return drawdown


def _aggregate(outcomes: list[dict[str, Any]], scenario: str) -> dict[str, Any]:
    net_values = [
        float(event["cost_sensitivity"][scenario]["net_r"]) for event in outcomes
    ]
    gross_values = [float(event["outcome"]["gross_r"]) for event in outcomes]
    wins = sum(value > 0 for value in net_values)
    losses = sum(value < 0 for value in net_values)
    return {
        "resolved_n": len(outcomes),
        "mean_gross_r": statistics.mean(gross_values) if gross_values else None,
        "mean_net_r": statistics.mean(net_values) if net_values else None,
        "median_net_r": statistics.median(net_values) if net_values else None,
        "net_wins": wins,
        "net_losses": losses,
        "net_win_rate": wins / len(net_values) if net_values else None,
        "profit_factor_net": _profit_factor(net_values),
        "worst_net_r": min(net_values) if net_values else None,
        "max_drawdown_r_diagnostic": _max_drawdown(outcomes, net_values)
        if net_values
        else None,
        "win_rate_wilson_95": _wilson_interval(wins, len(net_values)),
    }


def _metric_matches(expected: Any, actual: Any) -> bool:
    if isinstance(actual, str) or isinstance(expected, str):
        return actual == expected
    if actual is None or expected is None:
        return actual is expected
    return _close(actual, expected)


def _source_assignment(tree: ast.AST, name: str) -> Any:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, TypeError):
                return None
    return None


def _verify_source_commit(
    repo_root: Path,
    run_head_sha: str,
    results: dict[str, Any],
    evidence_manifest: dict[str, Any],
) -> dict[str, Any]:
    if len(run_head_sha) != 40 or any(ch not in "0123456789abcdef" for ch in run_head_sha):
        raise AuditError("RUN_HEAD_SHA_INVALID")
    command = [
        "git",
        "-C",
        str(repo_root),
        "show",
        f"{run_head_sha}:{RUN_SCRIPT_PATH}",
    ]
    completed = subprocess.run(command, capture_output=True, check=False)
    if completed.returncode != 0:
        raise AuditError("RUN_HEAD_SOURCE_NOT_AVAILABLE")
    source_bytes = completed.stdout
    source = source_bytes.decode("utf-8")
    tree = ast.parse(source)
    constants = {
        name: _source_assignment(tree, name)
        for name in ("TF", "AUTH", "HYP", "COSTS", "POLICY_SHA", "MANIFEST_SHA", "EVALUATOR_SHA")
    }
    split_literal = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "splits"
            for target in node.targets
        ):
            try:
                split_literal = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                pass
            break

    load_rows = next(
        (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "load_rows"),
        None,
    )
    candidate_for = next(
        (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "candidate_for"),
        None,
    )
    if load_rows is None or candidate_for is None:
        raise AuditError("RUN_SOURCE_REQUIRED_FUNCTION_MISSING")

    load_source = ast.get_source_segment(source, load_rows) or ""
    candidate_source = ast.get_source_segment(source, candidate_for) or ""
    range_8766 = False
    readline_calls = 0
    full_read_calls = 0
    for node in ast.walk(load_rows):
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Call):
            if isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range":
                if len(node.iter.args) == 1 and isinstance(node.iter.args[0], ast.Constant):
                    range_8766 = range_8766 or node.iter.args[0].value == 8766
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "readline":
                readline_calls += 1
            if node.func.attr in ("read", "readlines"):
                full_read_calls += 1

    source_checks = {
        "run_head_source_available": True,
        "run_source_sha256": _sha256_bytes(source_bytes),
        "timeframe_seconds_is_14400": constants["TF"] == TIMEFRAME_SECONDS,
        "source_authority_fences_match": constants["AUTH"] == EXPECTED_AUTHORITY,
        "hypothesis_preregistration_map_matches": constants["HYP"] == {
            "BULL-VOLATILITY-01": (
                "BULL",
                "LONG",
                24,
                "docs/research/BULL_VOLATILITY_01_PREREG_V1_2026-12-20.md",
            ),
            "BEAR-VOLATILITY-01": (
                "BEAR",
                "SHORT",
                24,
                "docs/research/BEAR_VOLATILITY_01_PREREG_V1_2026-12-20.md",
            ),
            "RANGE-VOLUME-PROFILE-01": (
                "RANGE",
                "BOTH",
                12,
                "docs/research/RANGE_VOLUME_PROFILE_01_PREREG_V1_2026-12-20.md",
            ),
        },
        "frozen_cost_scenarios_match": constants["COSTS"] == EXPECTED_COSTS,
        "split_boundaries_match": split_literal == SPLITS,
        "manifest_sha_constant_matches": constants["MANIFEST_SHA"]
        == results["data_manifest_sha256"]
        == evidence_manifest["source_data_manifest_sha256"],
        "external_evaluator_sha_constant_matches": constants["EVALUATOR_SHA"]
        == results["historical_evaluator_sha256"],
        "policy_sha_constant_matches": constants["POLICY_SHA"] == results["policy_sha256"],
        "fixed_8766_row_read_loop": range_8766 and readline_calls == 1 and full_read_calls == 0,
        "pre_2025_timestamp_guard_in_source": (
            "t < 1609459200" in load_source
            and "t >= 1735689600" in load_source
            and "len(rows)!=8766" in load_source
        ),
        "next_bar_entry_is_split_bounded": (
            "entry_i=t+1" in candidate_source
            and "if entry_i>=split_end" in candidate_source
            and "ts(rows[entry_i])!=ts(rows[t])+TF" in candidate_source
        ),
        "decision_slice_uses_no_future_rows": "rows[max(0,t-63):t+1]" in source,
        "outcome_slice_is_split_bounded": "rows[ix:min(ei,ix+horizon)]" in source,
        "policy_and_registry_paths_are_pinned": (
            "sde_causal_regime_labeler_v2.py" in source
            and "SDE_WAVE_02_HYPOTHESIS_REGISTRY_V1_2026-12-20.json" in source
        ),
    }
    return source_checks


def audit_wave02_overfitting(evidence_dir: Path, repo_root: Path) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, dict[str, Any]] = {}
    evidence_dir = evidence_dir.resolve()
    repo_root = repo_root.resolve()

    manifest_path = evidence_dir / EVIDENCE_MANIFEST
    audit_path = evidence_dir / INDEPENDENT_AUDIT
    results_path = evidence_dir / RESULTS_FILE
    manifest = _load_json(manifest_path)
    independent_audit = _load_json(audit_path)
    results = _load_json(results_path)

    manifest_items = manifest.get("files", [])
    manifest_by_name = {item.get("path"): item for item in manifest_items}
    actual_names = {path.name for path in evidence_dir.iterdir() if path.is_file()}
    expected_actual_names = EXPECTED_EVIDENCE_FILES | {EVIDENCE_MANIFEST}
    _record_check(
        checks,
        errors,
        "evidence_directory_file_set_exact",
        actual_names == expected_actual_names,
        {"actual": sorted(actual_names), "expected": sorted(expected_actual_names)},
    )
    _record_check(
        checks,
        errors,
        "evidence_manifest_file_set_exact",
        set(manifest_by_name) == EXPECTED_EVIDENCE_FILES,
        {"actual": sorted(manifest_by_name), "expected": sorted(EXPECTED_EVIDENCE_FILES)},
    )

    file_hashes: dict[str, dict[str, Any]] = {}
    files_match = True
    for name in sorted(EXPECTED_EVIDENCE_FILES):
        path = evidence_dir / name
        item = manifest_by_name.get(name)
        if not path.is_file() or item is None:
            files_match = False
            continue
        digest = _sha256_file(path)
        size = path.stat().st_size
        file_hashes[name] = {"sha256": digest, "size_bytes": size}
        if digest != item.get("sha256") or size != item.get("size_bytes"):
            files_match = False
    _record_check(
        checks,
        errors,
        "frozen_evidence_file_hashes_and_sizes_match",
        files_match and len(file_hashes) == len(EXPECTED_EVIDENCE_FILES),
        file_hashes,
    )

    manifest_contract = (
        manifest.get("schema") == "hes.sde_wave02_evidence_manifest.v1"
        and manifest.get("rows_2021_2024") == 8766
        and manifest.get("rows_2025_read") is False
        and manifest.get("independent_audit_passed") is True
        and manifest.get("split_execution_order") == list(SPLITS)
        and manifest.get("regime_execution_order") == list(HYPOTHESES)
    )
    _record_check(checks, errors, "evidence_manifest_contract", manifest_contract)

    audit_contract = (
        independent_audit.get("all_passed") is True
        and independent_audit.get("journals_audited") == 6
        and independent_audit.get("missing_journals") == []
        and independent_audit.get("unexpected_journals") == []
        and independent_audit.get("failed_journals") == {}
        and set(independent_audit.get("journals", {})) == EXPECTED_JOURNAL_NAMES
    )
    for name, entry in independent_audit.get("journals", {}).items():
        audit_contract = audit_contract and entry.get("passed") is True
        audit_contract = audit_contract and entry.get("errors") == []
        audit_contract = audit_contract and all(entry.get("checks", {}).values())
    _record_check(checks, errors, "independent_journal_audit_passed", audit_contract)

    run_config = results.get("run_config", {})
    run_config_contract = (
        run_config.get("2025_read_prohibited") is True
        and run_config.get("alpha") == 0.05
        and run_config.get("bootstrap_replicates") == 5000
        and run_config.get("bootstrap_seed") == 20261220
        and run_config.get("bootstrap_unit") == "UTC calendar month"
        and run_config.get("cost_scenarios") == list(COST_SCENARIOS)
        and run_config.get("costs_verified") is False
        and run_config.get("max_bars") == {"BEAR": 24, "BULL": 24, "RANGE": 12}
        and run_config.get("multiple_testing") == "Holm-Bonferroni"
        and run_config.get("primary_cost") == "32bps_primary_unverified"
        and run_config.get("split_flat") is True
        and run_config.get("timeframe_seconds") == TIMEFRAME_SECONDS
    )
    _record_check(checks, errors, "preregistered_run_configuration_frozen", run_config_contract)

    result_contract = (
        results.get("schema") == "hes.sde_wave02_evaluation.v2"
        and results.get("rows_2021_2024") == 8766
        and results.get("rows_2025_read") is False
        and results.get("final_2025_authorized") is False
        and results.get("costs_unverified") is True
        and results.get("data_manifest_sha256") == manifest.get("source_data_manifest_sha256")
        and set(results.get("splits", {})) == set(SPLITS)
        and set(results.get("strategy_acceptance", {})) == set(HYPOTHESES)
        and all(value == "NOT_ACCEPTED" for value in results.get("strategy_acceptance", {}).values())
    )
    _record_check(checks, errors, "result_report_frozen_and_non_accepting", result_contract)

    authority = results.get("authority", {})
    authority_contract = authority == EXPECTED_AUTHORITY
    _record_check(checks, errors, "result_authority_fences", authority_contract, authority)

    run_head_sha = manifest.get("run_head_sha", "")
    source_checks = _verify_source_commit(repo_root, run_head_sha, results, manifest)
    for name, passed in source_checks.items():
        if name == "run_source_sha256":
            continue
        _record_check(checks, errors, f"source_{name}", bool(passed), passed)
    source_script_sha256 = source_checks["run_source_sha256"]

    registry_path = repo_root / REGISTRY_PATH
    policy_path = repo_root / POLICY_PATH
    registry_sha256 = _sha256_file(registry_path) if registry_path.is_file() else None
    policy_module_sha256 = _sha256_file(policy_path) if policy_path.is_file() else None
    _record_check(
        checks,
        errors,
        "registry_source_hash_matches",
        registry_sha256 == results.get("registry_sha256"),
        registry_sha256,
    )
    _record_check(
        checks,
        errors,
        "policy_module_source_hash_matches",
        policy_module_sha256 == results.get("policy_module_sha256"),
        policy_module_sha256,
    )

    registry = _load_json(registry_path)
    registry_policy_hash = (
        registry.get("regime_policy", {}).get("sha256")
        if isinstance(registry.get("regime_policy"), dict)
        else None
    )
    if registry_policy_hash is None:
        registry_policy_hash = registry.get("regime_policy_sha256")
    _record_check(
        checks,
        errors,
        "registry_policy_hash_matches",
        registry_policy_hash == results.get("policy_sha256"),
        registry_policy_hash,
    )

    prereg_hashes: dict[str, str] = {}
    source_tree = ast.parse(
        subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{run_head_sha}:{RUN_SCRIPT_PATH}"],
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8")
    )
    source_hypotheses = _source_assignment(source_tree, "HYP")
    prereg_hashes_ok = isinstance(source_hypotheses, dict)
    for hypothesis, (_regime, _direction, _horizon, prereg_path) in source_hypotheses.items():
        path = repo_root / prereg_path
        digest = _sha256_file(path) if path.is_file() else None
        prereg_hashes[hypothesis] = digest or ""
        if digest is None:
            prereg_hashes_ok = False
            continue
        for split in SPLITS:
            cohort = results["splits"].get(split, {}).get(hypothesis, {})
            prereg_hashes_ok = prereg_hashes_ok and cohort.get("preregistration_sha256") == digest
    _record_check(
        checks,
        errors,
        "preregistration_documents_hash_bound_to_each_cohort",
        prereg_hashes_ok and set(prereg_hashes) == set(HYPOTHESES),
        prereg_hashes,
    )

    cohorts: dict[str, Any] = {}
    aggregate_counts = collections = {
        "signals": 0,
        "entries": 0,
        "resolved": 0,
        "overlap_excluded": 0,
        "censored": 0,
        "rejected": 0,
        "no_trade": 0,
    }
    lifecycle_ok = True
    timestamps_ok = True
    provenance_ok = True
    authority_events_ok = True
    cost_scope_ok = True
    scenario_monotonicity_ok = True
    aggregate_metrics_ok = True
    statistical_gates_ok = True
    all_resolved_outcomes: list[dict[str, Any]] = []

    for split, (split_start, split_end) in SPLITS.items():
        for hypothesis, (regime, allowed_direction, _horizon) in HYPOTHESES.items():
            name = f"{split}__{hypothesis}__journal_v2.jsonl"
            journal_path = evidence_dir / name
            events = [
                json.loads(line)
                for line in journal_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            event_counts: dict[str, int] = {}
            for event in events:
                event_type = event.get("event_type", "")
                event_counts[event_type] = event_counts.get(event_type, 0) + 1
            audit_entry = independent_audit["journals"][name]
            cohort = results["splits"][split][hypothesis]
            terminal = events[-1]
            market_events = events[:-1]
            resolved = [event for event in market_events if event.get("event_type") == "RESOLVED"]
            signals = [event for event in market_events if event.get("event_type") == "SIGNAL"]
            entries = [event for event in market_events if event.get("event_type") == "ENTRY"]
            overlaps = [event for event in market_events if event.get("event_type") == "OVERLAP_EXCLUDED"]
            censored = [event for event in market_events if event.get("event_type") == "CENSORED"]
            rejected = [event for event in market_events if event.get("event_type") == "REJECTED"]
            no_trade = [event for event in market_events if event.get("event_type") == "NO_TRADE"]
            all_resolved_outcomes.extend(resolved)

            journal_checks = (
                terminal.get("event_type") == "RUN_COMPLETED"
                and event_counts.get("RUN_COMPLETED") == 1
                and audit_entry.get("events") == len(events)
                and audit_entry.get("market_events") == len(market_events)
                and audit_entry.get("final_event_sha256") == terminal.get("event_sha256")
                and cohort.get("ledger", {}).get("events") == len(events)
                and cohort.get("ledger", {}).get("final_event_sha256") == terminal.get("event_sha256")
                and cohort.get("ledger", {}).get("ledger_file_sha256") == _sha256_file(journal_path)
                and cohort.get("candidate_count") == len(signals)
                and cohort.get("results", {}).get("32bps_primary_unverified", {}).get("resolved_n") == len(resolved)
                and cohort.get("funnel", {}).get("CANDIDATES") == len(signals)
                and cohort.get("funnel", {}).get("SIGNAL") == len(signals)
                and cohort.get("funnel", {}).get("RESOLVED") == len(resolved)
                and cohort.get("funnel", {}).get("OVERLAP_EXCLUDED", 0) == len(overlaps)
                and cohort.get("run_completed") is True
                and cohort.get("event_order_verified") is True
                and cohort.get("ledger_verified") is True
            )
            _record_check(
                checks,
                errors,
                f"{split}_{hypothesis}_journal_summary_matches",
                journal_checks,
                {"event_counts": event_counts, "resolved": len(resolved), "signals": len(signals)},
            )

            signal_map: dict[str, tuple[int, dict[str, Any]]] = {}
            entry_map: dict[str, tuple[int, dict[str, Any]]] = {}
            overlap_map: dict[str, tuple[int, dict[str, Any]]] = {}
            outcome_map: dict[str, tuple[int, dict[str, Any]]] = {}
            for index, event in enumerate(market_events):
                event_type = event.get("event_type")
                if event.get("hypothesis_id") != hypothesis or event.get("split") != split:
                    provenance_ok = False
                for field, expected in (
                    ("data_manifest_sha256", results.get("data_manifest_sha256")),
                    ("evaluator_sha256", results.get("historical_evaluator_sha256")),
                    ("regime_policy_sha256", results.get("policy_sha256")),
                ):
                    if event.get(field) != expected:
                        provenance_ok = False
                if event.get("preregistration_sha256") != cohort.get("preregistration_sha256"):
                    provenance_ok = False
                if event.get("rows_2025_read") is True:
                    timestamps_ok = False
                if event.get("research_only") is not True:
                    authority_events_ok = False
                for flag in (
                    "decision_authority",
                    "candidate_generation_authorized",
                    "risk_gate_bypass",
                    "paper_activation",
                    "execution_enabled",
                    "orders_placed",
                ):
                    if event.get(flag) is not False:
                        authority_events_ok = False

                signal_time = event.get("signal_time")
                if signal_time is not None:
                    signal_time = int(signal_time)
                    boundary_close_no_trade = (
                        event_type == "NO_TRADE"
                        and signal_time == split_end
                        and event.get("signal_candle_open_time") == split_end - TIMEFRAME_SECONDS
                        and event.get("candidate_event_id") is None
                        and event.get("candidate_record") is None
                    )
                    if not (split_start <= signal_time < split_end) and not boundary_close_no_trade:
                        timestamps_ok = False
                    if signal_time >= HOLDOUT_2025_START and not boundary_close_no_trade:
                        timestamps_ok = False
                if event_type == "SIGNAL":
                    candidate_id = event.get("candidate_event_id")
                    if not candidate_id or candidate_id in signal_map:
                        lifecycle_ok = False
                    else:
                        signal_map[candidate_id] = (index, event)
                elif event_type == "ENTRY":
                    candidate_id = event.get("candidate_event_id")
                    if not candidate_id or candidate_id in entry_map:
                        lifecycle_ok = False
                    else:
                        entry_map[candidate_id] = (index, event)
                elif event_type == "OVERLAP_EXCLUDED":
                    candidate_id = event.get("candidate_event_id")
                    if not candidate_id or candidate_id in overlap_map:
                        lifecycle_ok = False
                    else:
                        overlap_map[candidate_id] = (index, event)
                elif event_type in ("RESOLVED", "CENSORED"):
                    candidate_id = event.get("candidate_event_id")
                    if not candidate_id or candidate_id in outcome_map:
                        lifecycle_ok = False
                    else:
                        outcome_map[candidate_id] = (index, event)

                candidate_record = event.get("candidate_record")
                if isinstance(candidate_record, dict):
                    candidate_id = event.get("candidate_event_id")
                    entry_time = candidate_record.get("entry_timestamp")
                    if candidate_record.get("candidate_event_id") != candidate_id:
                        lifecycle_ok = False
                    if candidate_record.get("split") != split:
                        lifecycle_ok = False
                    if candidate_record.get("strategy_family_id") != hypothesis:
                        lifecycle_ok = False
                    if candidate_record.get("independence_group_id") != hypothesis:
                        lifecycle_ok = False
                    if candidate_record.get("strategy_variant_id") != hypothesis:
                        lifecycle_ok = False
                    if candidate_record.get("strategy_family_version") != "V1":
                        lifecycle_ok = False
                    if candidate_record.get("symbol") != "BTC_USDT" or candidate_record.get("timeframe") != "4h":
                        lifecycle_ok = False
                    if not _close(candidate_record.get("quantity"), 1.0):
                        lifecycle_ok = False
                    direction = candidate_record.get("direction")
                    if allowed_direction != "BOTH" and direction != allowed_direction:
                        lifecycle_ok = False
                    if allowed_direction == "BOTH" and direction not in ("LONG", "SHORT"):
                        lifecycle_ok = False
                    if entry_time is None or not (split_start <= int(entry_time) < split_end):
                        timestamps_ok = False

                if event_type in ("SIGNAL", "ENTRY", "OVERLAP_EXCLUDED", "RESOLVED", "CENSORED"):
                    candidate_record = event.get("candidate_record", {})
                    if not isinstance(candidate_record, dict):
                        lifecycle_ok = False
                    else:
                        for hash_field in ("decision_candle_slice_sha256", "outcome_candle_slice_sha256"):
                            value = candidate_record.get(hash_field)
                            if not isinstance(value, str) or len(value) != 64:
                                provenance_ok = False

                if event_type == "SIGNAL":
                    record = event.get("candidate_record", {})
                    try:
                        signal_open = int(event["signal_candle_open_time"])
                        signal_close = int(event["signal_time"])
                        entry_time = int(record["entry_timestamp"])
                        regime_time = int(event["regime_decision_time"])
                        if signal_open + TIMEFRAME_SECONDS != signal_close:
                            timestamps_ok = False
                        if entry_time != signal_close or record.get("candidate_time") != entry_time:
                            timestamps_ok = False
                        if regime_time > signal_close:
                            timestamps_ok = False
                    except (KeyError, TypeError, ValueError):
                        timestamps_ok = False

                if event_type == "RESOLVED":
                    record = event.get("candidate_record", {})
                    outcome = event.get("outcome", {})
                    try:
                        entry_time = int(outcome["entry_timestamp"])
                        exit_time = int(outcome["exit_timestamp"])
                        exit_open = int(outcome["exit_candle_open_time"])
                        if entry_time != int(record["entry_timestamp"]):
                            timestamps_ok = False
                        if exit_time <= entry_time or exit_open + TIMEFRAME_SECONDS != exit_time:
                            timestamps_ok = False
                        if not (split_start <= exit_open < split_end):
                            timestamps_ok = False
                        if split == "development_2021_2023":
                            if exit_time > split_end:
                                timestamps_ok = False
                            if exit_time == split_end and exit_open != split_end - TIMEFRAME_SECONDS:
                                timestamps_ok = False
                        elif not (split_start <= exit_time < split_end):
                            timestamps_ok = False
                        if exit_time >= HOLDOUT_2025_START:
                            timestamps_ok = False
                        if outcome.get("same_candle_collision_policy") != "STOP_FIRST":
                            lifecycle_ok = False
                        if outcome.get("same_candle_tp_sl_collision") and outcome.get("outcome") != "STOP":
                            lifecycle_ok = False
                    except (KeyError, TypeError, ValueError):
                        timestamps_ok = False

            for candidate_id, (signal_index, _signal_event) in signal_map.items():
                has_entry = candidate_id in entry_map
                has_overlap = candidate_id in overlap_map
                if has_entry == has_overlap:
                    lifecycle_ok = False
                if has_entry:
                    entry_index, _entry_event = entry_map[candidate_id]
                    if entry_index <= signal_index or candidate_id not in outcome_map:
                        lifecycle_ok = False
                    else:
                        outcome_index, outcome_event = outcome_map[candidate_id]
                        if outcome_index <= entry_index or outcome_event.get("event_type") != "RESOLVED":
                            lifecycle_ok = False
                elif candidate_id in outcome_map:
                    lifecycle_ok = False
                if has_overlap and candidate_id in outcome_map:
                    lifecycle_ok = False
            if set(entry_map) != set(outcome_map) or set(signal_map) != set(entry_map) | set(overlap_map):
                lifecycle_ok = False

            # Validate the cost evidence is explicitly unverified and not execution-eligible.
            for event in resolved:
                outcome = event.get("outcome", {})
                scenario_map = event.get("cost_sensitivity", {})
                if set(scenario_map) != set(COST_SCENARIOS):
                    scenario_monotonicity_ok = False
                    continue
                scenario_values = []
                for scenario in COST_SCENARIOS:
                    value = scenario_map[scenario]
                    if value.get("status") != "RESOLVED":
                        scenario_monotonicity_ok = False
                    if not _close(value.get("gross_r"), outcome.get("gross_r")):
                        scenario_monotonicity_ok = False
                    scenario_values.append(
                        (float(value["net_r"]), float(value["total_cost_quote"]))
                    )
                for left, right in zip(scenario_values, scenario_values[1:]):
                    if right[0] > left[0] + 1e-10 or right[1] < left[1] - 1e-10:
                        scenario_monotonicity_ok = False
                primary = scenario_map["32bps_primary_unverified"]
                if not _close(outcome.get("net_r"), primary.get("net_r")):
                    cost_scope_ok = False
                if not _close(outcome.get("round_trip_cost_bps_ex_funding"), 32.0):
                    cost_scope_ok = False
                if outcome.get("cost_model_status") != "UNVERIFIED_ASSUMPTION":
                    cost_scope_ok = False
                if outcome.get("fee_rate_status") != "UNVERIFIED":
                    cost_scope_ok = False
                if outcome.get("slippage_status") != "UNVERIFIED":
                    cost_scope_ok = False
                if outcome.get("funding_model") != "UNVERIFIED":
                    cost_scope_ok = False
                if outcome.get("net_performance_eligible") is not False:
                    cost_scope_ok = False
                if outcome.get("execution_venue") != "GATE_IO_SPOT_REFERENCE":
                    cost_scope_ok = False
                if outcome.get("execution_market") != "BTC_USDT" or outcome.get("instrument_type") != "SPOT":
                    cost_scope_ok = False
                if outcome.get("candidate_generation_authority") is not False:
                    authority_events_ok = False
                if outcome.get("mother_decision_authority") is not False:
                    authority_events_ok = False
                if outcome.get("execution_enabled") is not False or outcome.get("orders_placed") is not False:
                    authority_events_ok = False

            cohort_summary: dict[str, Any] = {
                "event_counts": event_counts,
                "signals": len(signals),
                "entries": len(entries),
                "resolved": len(resolved),
                "overlap_excluded": len(overlaps),
                "censored": len(censored),
                "rejected": len(rejected),
                "no_trade": len(no_trade),
                "resolved_n_below_100": len(resolved) < 100,
                "execution_scope": "GATE_IO_SPOT_REFERENCE_BTC_USDT",
                "net_performance_eligible": False,
                "scenarios": {},
            }
            if len(signals) != len(entries) + len(overlaps):
                lifecycle_ok = False
            if len(entries) != len(resolved) + len(censored):
                lifecycle_ok = False

            for scenario in COST_SCENARIOS:
                aggregate = _aggregate(resolved, scenario)
                target = cohort.get("results", {}).get(scenario, {})
                metrics_ok = True
                for field in (
                    "resolved_n",
                    "mean_gross_r",
                    "mean_net_r",
                    "median_net_r",
                    "net_wins",
                    "net_losses",
                    "net_win_rate",
                    "profit_factor_net",
                    "worst_net_r",
                    "max_drawdown_r_diagnostic",
                    "win_rate_wilson_95",
                ):
                    expected = target.get(field)
                    actual = aggregate.get(field)
                    if field == "win_rate_wilson_95":
                        if expected is None or actual is None:
                            metrics_ok = metrics_ok and expected is actual
                        else:
                            metrics_ok = metrics_ok and len(expected) == len(actual) and all(
                                _close(a, b) for a, b in zip(expected, actual)
                            )
                    elif field in ("resolved_n", "net_wins", "net_losses"):
                        metrics_ok = metrics_ok and expected == actual
                    else:
                        metrics_ok = metrics_ok and _metric_matches(expected, actual)
                aggregate_metrics_ok = aggregate_metrics_ok and metrics_ok

                bootstrap = target.get("month_block_bootstrap", {})
                holm = target.get("holm", {})
                acceptance_gate = target.get("acceptance_gate", {})
                gates_ok = (
                    target.get("sample_gate") is False
                    and target.get("ci_gate") is False
                    and target.get("accepted_in_split") is not True
                    and bootstrap.get("status") == "INSUFFICIENT_EVIDENCE"
                    and bootstrap.get("ci_95") is None
                    and bootstrap.get("p_one_sided") is None
                    and bootstrap.get("replicates") == 5000
                    and target.get("expectancy_gate") is (aggregate["mean_net_r"] > 0)
                    and target.get("pf_gate") is (
                        aggregate["profit_factor_net"] == "INF"
                        or float(aggregate["profit_factor_net"]) > 1.0
                    )
                )
                if scenario == "32bps_primary_unverified":
                    gates_ok = (
                        gates_ok
                        and target.get("accepted_in_split") is False
                        and holm.get("raw_p") is None
                        and holm.get("holm_adjusted_p") == 1.0
                        and holm.get("significant") is False
                        and acceptance_gate.get("n_ge_100") is False
                        and acceptance_gate.get("positive_bootstrap_lower_ci") is False
                        and acceptance_gate.get("holm_significant") is False
                    )
                statistical_gates_ok = statistical_gates_ok and gates_ok
                cohort_summary["scenarios"][scenario] = {
                    **aggregate,
                    "matches_frozen_result": metrics_ok,
                    "sample_gate": target.get("sample_gate"),
                    "bootstrap_status": bootstrap.get("status"),
                    "holm_adjusted_p": holm.get("holm_adjusted_p"),
                    "accepted_in_split": target.get("accepted_in_split"),
                }

            cohorts[f"{split}/{hypothesis}"] = cohort_summary
            aggregate_counts["signals"] += len(signals)
            aggregate_counts["entries"] += len(entries)
            aggregate_counts["resolved"] += len(resolved)
            aggregate_counts["overlap_excluded"] += len(overlaps)
            aggregate_counts["censored"] += len(censored)
            aggregate_counts["rejected"] += len(rejected)
            aggregate_counts["no_trade"] += len(no_trade)

    _record_check(checks, errors, "candidate_lifecycle_and_event_order", lifecycle_ok)
    _record_check(checks, errors, "split_and_2025_timestamp_boundaries", timestamps_ok)
    _record_check(checks, errors, "event_provenance_hashes_match_frozen_run", provenance_ok)
    _record_check(checks, errors, "all_event_authority_fences_remain_false", authority_events_ok)
    _record_check(checks, errors, "costs_explicitly_unverified_and_execution_scope_mismatch_acknowledged", cost_scope_ok)
    _record_check(checks, errors, "cost_scenarios_monotonic_and_gross_r_unchanged", scenario_monotonicity_ok)
    _record_check(checks, errors, "result_aggregates_independently_recomputed", aggregate_metrics_ok)
    _record_check(checks, errors, "statistical_acceptance_gates_fail_closed", statistical_gates_ok)

    primary_means = {
        hypothesis: {
            split: results["splits"][split][hypothesis]["results"]["32bps_primary_unverified"]["mean_net_r"]
            for split in SPLITS
        }
        for hypothesis in HYPOTHESES
    }
    interpretations = {
        "BULL-VOLATILITY-01": (
            "DEVELOPMENT_POSITIVE_EXPLORATORY_NEGATIVE_NOT_REPLICATED"
            if primary_means["BULL-VOLATILITY-01"]["development_2021_2023"] > 0
            and primary_means["BULL-VOLATILITY-01"]["exploratory_2024"] < 0
            else "REVIEW_REQUIRED"
        ),
        "BEAR-VOLATILITY-01": (
            "DEVELOPMENT_NEGATIVE_EXPLORATORY_POSITIVE_N3_UNSTABLE"
            if primary_means["BEAR-VOLATILITY-01"]["development_2021_2023"] < 0
            and primary_means["BEAR-VOLATILITY-01"]["exploratory_2024"] > 0
            and cohorts["exploratory_2024/BEAR-VOLATILITY-01"]["resolved"] == 3
            else "REVIEW_REQUIRED"
        ),
        "RANGE-VOLUME-PROFILE-01": (
            "NEGATIVE_IN_BOTH_SPLITS"
            if primary_means["RANGE-VOLUME-PROFILE-01"]["development_2021_2023"] < 0
            and primary_means["RANGE-VOLUME-PROFILE-01"]["exploratory_2024"] < 0
            else "REVIEW_REQUIRED"
        ),
    }
    _record_check(
        checks,
        errors,
        "no_hypothesis_accepted_in_any_split",
        all(
            results["splits"][split][hypothesis]["results"][scenario].get("accepted_in_split") is not True
            for split in SPLITS
            for hypothesis in HYPOTHESES
            for scenario in COST_SCENARIOS
        ),
    )

    all_passed = all(value["passed"] for value in checks.values())
    return {
        "schema": SCHEMA,
        "all_passed": all_passed,
        "audit_conclusion": "PASS_FOR_INTEGRITY_ONLY_NO_HYPOTHESIS_ACCEPTED"
        if all_passed
        else "FAILED_REQUIRES_REVIEW",
        "strategy_acceptance": "NO_HYPOTHESIS_ACCEPTED",
        "source": {
            "evidence_manifest_sha256": _sha256_file(manifest_path),
            "run_head_sha": run_head_sha,
            "run_evaluator_script_sha256": source_script_sha256,
            "source_data_manifest_sha256_recorded": results.get("data_manifest_sha256"),
            "external_historical_evaluator_sha256_recorded": results.get("historical_evaluator_sha256"),
            "registry_sha256": registry_sha256,
            "policy_module_sha256": policy_module_sha256,
            "policy_sha256": results.get("policy_sha256"),
            "preregistration_sha256_by_hypothesis": prereg_hashes,
            "journal_sha256_by_file": file_hashes,
        },
        "scope": {
            "rows_2021_2024": results.get("rows_2021_2024"),
            "rows_2025_read": False,
            "holdout_2025_accessed": False,
            "raw_market_data_opened": False,
            "source_data_manifest_opened": False,
            "external_evaluator_dependency_opened": False,
            "development_split": [DEV_START, DEV_END],
            "exploratory_split": [EXPLORATORY_START, EXPLORATORY_END],
            "2024_is_exploratory_not_final_oos": True,
            "expected_execution_scope": "TABDEAL_PERPETUAL_FUTURES_BTC_USDT",
            "observed_reference_scope": "GATE_IO_SPOT_REFERENCE_BTC_USDT",
            "execution_scope_match": False,
            "net_performance_eligible": False,
        },
        "aggregate_counts": aggregate_counts,
        "cohort_primary_net_mean_r": primary_means,
        "cohort_interpretations": interpretations,
        "cohorts": cohorts,
        "checks": checks,
        "errors": errors,
        "limitations": [
            "An integrity audit pass is not strategy acceptance or evidence of future profitability.",
            "All six cohorts have fewer than 100 resolved outcomes; month-block bootstrap confidence intervals and p-values are unavailable.",
            "2024 is exploratory, not an untouched final out-of-sample holdout.",
            "The 2025 final holdout remains sealed and was not opened or hashed by this audit.",
            "The 32 bps primary cost and all sensitivity cases are unverified assumptions; Gate.io Spot reference costs do not match Tabdeal Perpetual Futures execution.",
            "The external historical evaluator and source data manifest hashes are recorded and cross-bound to the run, but their source files were not reopened by this audit.",
        ],
        "source_files_opened": [
            f"evidence/{evidence_dir.name}/{EVIDENCE_MANIFEST}",
            f"evidence/{evidence_dir.name}/{INDEPENDENT_AUDIT}",
            f"evidence/{evidence_dir.name}/{RESULTS_FILE}",
            *[f"evidence/{evidence_dir.name}/{name}" for name in sorted(EXPECTED_JOURNAL_NAMES)],
            f"{RUN_SCRIPT_PATH}@{run_head_sha}",
            REGISTRY_PATH,
            POLICY_PATH,
            *sorted(
                _source_assignment(
                    ast.parse(
                        subprocess.run(
                            ["git", "-C", str(repo_root), "show", f"{run_head_sha}:{RUN_SCRIPT_PATH}"],
                            capture_output=True,
                            check=True,
                        ).stdout.decode("utf-8")
                    ),
                    "HYP",
                )[hypothesis][3]
                for hypothesis in HYPOTHESES
            ),
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = audit_wave02_overfitting(args.evidence_dir, args.repo_root)
    except Exception as exc:  # Fail closed; do not emit a partial PASS.
        print(json.dumps({"schema": SCHEMA, "all_passed": False, "error": str(exc)}, sort_keys=True))
        return 2
    rendered = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        if args.output.exists():
            print("OUTPUT_ALREADY_EXISTS", file=sys.stderr)
            return 2
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
