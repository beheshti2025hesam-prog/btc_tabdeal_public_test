import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports/research/SDE_01_DISCOVERY_SCORING_RESULTS_V1_2026-12-21.json"
AUDIT = ROOT / "reports/research/SDE_01_DISCOVERY_SCORING_AUDIT_V1_2026-12-21.json"


def _read(path):
    return json.loads(path.read_text())


def test_scoring_report_and_audit_sha256_sidecars_match():
    for path in (REPORT, AUDIT):
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        assert path.with_suffix(".sha256").read_text().split()[0] == expected


def test_all_5844_raw_trigger_events_are_journaled_as_candidate_or_no_trade():
    data = _read(REPORT)
    assert sum(data["candidate_counts"].values()) == 5844
    assert len(data["candidate_and_no_trade_journal"]) == 5844
    assert sum(data["candidate_validated_counts"].values()) == 1848
    assert sum(data["no_trade_counts"].values()) == 3996
    assert all(row["status"] in {"CANDIDATE", "NO_TRADE"} for row in data["candidate_and_no_trade_journal"])


def test_next_open_and_shared_evaluator_reproduction_are_exact():
    data = _read(REPORT)
    prep = data["next_open_preparation_validation"]
    assert prep["candidate_count"] == prep["ready_count"] == 1848
    assert prep["failed_count"] == 0
    assert prep["entry_prices_exact_match"] is True
    reproduced = data["evaluation_reproduction_validation"]
    assert reproduced["all_evaluated_event_ids_match"] is True
    assert reproduced["all_net_r_values_match"] is True
    assert sum(x.get("OVERLAPPING_POSITION_WITHIN_FAMILY", 0) for x in data["evaluation_exclusion_counts"].values()) == 1145


def test_all_frozen_hypotheses_fail_primary_cost_stress_and_no_promotion():
    data = _read(REPORT)
    assert data["primary_scenario"] == "TABDEAL_HIGH_SLIPPAGE_40BPS_RT"
    assert set(data["acceptance_decisions"]) == {"VCE_BULL_01", "SPL_BEAR_01", "RCL_RANGE_01"}
    for decision in data["acceptance_decisions"].values():
        assert decision["final_promotion_eligible"] is False
        assert decision["checks"]["positive_net_expectancy"] is False
        assert decision["checks"]["net_profit_factor_above_1"] is False
        assert decision["checks"]["net_win_rate_above_90_percent"] is False
        assert decision["checks"]["wilson_95_lower_bound_above_90_percent"] is False
    assert data["research_conclusion"]["decision"] == "NO_HYPOTHESIS_PROMOTED"
    assert data["research_conclusion"]["post_result_parameter_changes_performed"] is False
    assert data["research_conclusion"]["post_result_filter_sweeps_performed"] is False


def test_range_hypothesis_is_marked_underpowered_and_directionally_thin():
    data = _read(REPORT)
    decision = data["acceptance_decisions"]["RCL_RANGE_01"]
    assert decision["decision"] == "UNDERPOWERED_AND_REJECT_CURRENT_RULE"
    assert decision["primary_sample"] == 27
    assert decision["checks"]["range_minimum_20_each_direction"] is False


def test_research_results_grant_no_execution_or_production_authority():
    authority = _read(REPORT)["authority"]
    assert authority["research_only"] is True
    assert authority["production_authority"] is False
    assert authority["mother_decision_authority"] is False
    assert authority["paper_activation"] is False
    assert authority["execution_enabled"] is False
    assert authority["orders_placed"] is False


def test_append_only_registry_records_all_failed_scoring_outcomes():
    registry = ROOT / "reports/research/SDE_01_EXISTING_HYPOTHESIS_REGISTRY_V1_2026-12-20.json"
    data = _read(registry)
    runs = [x for x in data["completed_scoring_runs"] if x["run_id"] == "SDE_DISCOVERY_2026-12-21_01"]
    assert len(runs) == 1
    run = runs[0]
    assert run["raw_trigger_events"] == 5844
    assert run["regime_qualified_candidates"] == 1848
    assert run["no_trade_events"] == 3996
    assert run["overlap_exclusions"] == 1145
    assert run["resolved_evaluations"] == 703
    assert {x["id"] for x in run["results"]} == {"VCE_BULL_01", "SPL_BEAR_01", "RCL_RANGE_01"}
    assert all(x["mean_net_r"] < 0 and x["net_profit_factor"] < 1 for x in run["results"])
    assert run["post_result_parameter_changes"] is False
    assert run["post_result_filter_sweeps"] is False
