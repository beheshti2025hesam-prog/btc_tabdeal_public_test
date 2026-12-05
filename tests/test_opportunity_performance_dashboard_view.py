from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
from threading import Thread

import web.dashboard as dashboard
from web.dashboard import Handler
from web.opportunity_performance_dashboard_view import (
    OpportunityPerformanceDashboardError,
    read_opportunity_performance_dashboard,
)


def write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")


def fixture_files(root: Path, *, now=None, unmatched=False, unsafe_mother=False):
    current = now or datetime.now(timezone.utc)
    candidates = [
        {
            "schema": "hes_strategy_policy_v2_paper_candidate",
            "event_id": "candidate-1",
            "candidate_event_id": "candidate-1",
            "direction": "LONG",
            "final_gate_decision": "NO_TRADE",
            "preapproval_paper_eligible": True,
            "preapproval_paper_reasons": [],
            "final_gate_reasons": [],
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "execution_enabled": False,
            "orders_placed": False,
            "gate_evidence": {
                "strategy_family_route": {
                    "family_id": "trend_breakout", "family_version": "trend-v1",
                    "activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
                    "candidate_generation_authorized": False,
                    "execution_enabled": False, "orders_placed": False,
                    "symbol": "BTC_USDT", "timeframe": "15m",
                },
                "confirmation": {"state": "CONFIRMED_LONG", "reason_codes": ["ALL_REQUIRED_CONFIRMATIONS_PASSED"],
                                 "checks": [{"name": "candidate_valid", "state": "PASS"}]},
                "risk": {"state": "RISK_APPROVED", "reason_codes": ["ALL_RISK_GATES_PASSED"],
                         "checks": [{"name": "risk_reward_gate_passed", "state": "PASS"}]},
            },
        },
        {
            "schema": "hes_strategy_policy_v2_paper_candidate",
            "event_id": "candidate-2",
            "candidate_event_id": "candidate-2",
            "direction": "SHORT",
            "final_gate_decision": "NO_TRADE",
            "preapproval_paper_eligible": False,
            "preapproval_paper_reasons": ["RISK_NOT_APPROVED"],
            "final_gate_reasons": ["NO_VALID_CANDIDATE"],
            "gate_evidence": {
                "confirmation": {"state": "UNCONFIRMED", "reason_codes": ["NO_VALID_CANDIDATE"],
                                 "checks": [{"name": "candidate_valid", "state": "FAIL"}]},
                "risk": {"state": "RISK_REJECTED", "reason_codes": ["CONFIRMATION_NOT_VALID"],
                         "checks": [{"name": "risk_reward_gate_passed", "state": "FAIL"}]},
            },
        },
    ]
    outcome_candidate = "not-a-candidate" if unmatched else "candidate-1"
    outcomes = [{
        "schema": "hes_strategy_policy_v2_paper_outcome",
        "event_id": "outcome-1",
        "candidate_event_id": outcome_candidate,
        "direction": "LONG",
        "final_gate_decision": "NO_TRADE",
        "outcome": "wins",
        "preapproval_paper_eligible": True,
        "performance_eligible": False,
    }]
    mother = {
        "schema": "hes_mother_decision_journal_event_v1",
        "event_id": "mother-1",
        "decision": "NO_TRADE",
        "decision_gate": "CONFIRMATION",
        "reason_codes": ["NO_VALID_CANDIDATE"],
        "market_regime": "RANGE",
        "direction": "NONE",
        "execution_enabled": False,
        "orders_placed": False,
        "policy_mutation_enabled": unsafe_mother,
    }
    write_jsonl(root / "strategy_policy_v2_eval_candidates.jsonl", candidates)
    write_jsonl(root / "strategy_policy_v2_eval_outcomes.jsonl", outcomes)
    write_jsonl(root / "trade_journal_v2.jsonl", [mother])
    range_sources = {}
    for timeframe, filename in {
        "15m": "global_market_candles_v1.jsonl",
        "1m": "global_market_candles_1m_v1.jsonl",
        "1h": "global_market_candles_1h_v1.jsonl",
        "4h": "global_market_candles_4h_v1.jsonl",
    }.items():
        source_path = root / filename
        source_bytes = ("source-" + timeframe).encode("utf-8")
        source_path.write_bytes(source_bytes)
        range_sources[timeframe] = {
            "path": str(source_path),
            "sha256": hashlib.sha256(source_bytes).hexdigest(),
            "rows": 10,
            "last_close_utc": current.isoformat(),
        }
    range_costs = {
        str(bps): {"raw_candidates": 0, "cost_pass": 0, "cost_reject": 0,
                   "one_minute_window_complete": 0, "one_minute_window_missing": 0}
        for bps in (5, 10, 15, 30)
    }
    (root / "range_strategy_v2_forward_shadow_latest.json").write_text(json.dumps({
        "schema": "hes_range_strategy_v2_forward_shadow_report",
        "status": "RESEARCH_ONLY_NOT_ACTIVE",
        "execution_enabled": False,
        "orders_placed": False,
        "candidate_setup_count": 0,
        "rejection_reason_counts": {
            "RANGE_CLASSIFIER_NOT_CONFIRMED": 3,
            "BOUNDARY_TOUCHES_NOT_PERSISTENT": 2,
        },
        "cost_scenarios": range_costs,
        "source_files": range_sources,
        "limitations": ["Read-only research replay."],
    }), encoding="utf-8")
    indicator_safety = {
        "candidate_generation_authorized": False, "decision_authority": False,
        "execution_enabled": False, "orders_placed": False,
        "performance_eligible": False, "research_only": True,
        "risk_gate_bypass": False, "training_label_eligible": False,
    }
    indicator_journal = []
    for event_id, decision, status, direction, reasons in [
        ("indicator-1", "NO_TRADE", "NO_QUALIFIED_SETUP", None, ["NO_QUALIFIED_SETUP"]),
        ("indicator-2", "NO_TRADE", "BLOCKED_OVERLAPPING_POSITION", "SHORT", ["BLOCKED_OVERLAPPING_POSITION"]),
        ("indicator-3", "SHORT", "OPENED", "SHORT", ["HTF_ALIGNMENT"]),
    ]:
        indicator_journal.append({
            "schema": "hes_indicator_strategy_forward_decision_v1",
            "event_id": event_id, "decision": decision, "status": status,
            "direction": direction, "reason_codes": reasons, **indicator_safety,
        })
    indicator_outcomes = [{
        "schema": "hes_indicator_strategy_forward_outcome_v1",
        "event_id": "indicator-outcome-1", "candidate_event_id": "indicator-3",
        "outcome": "STOP_LOSS", "direction": "SHORT",
        "economics_status": "NOT_ECONOMICALLY_VALIDATED_FROM_SPOT",
        "research_label_eligible": True, **indicator_safety,
    }]
    write_jsonl(root / "indicator_strategy_forward_paper_journal_v1.jsonl", indicator_journal)
    write_jsonl(root / "indicator_strategy_forward_paper_outcomes_v1.jsonl", indicator_outcomes)
    (root / "indicator_strategy_forward_paper_report_v1.json").write_text(json.dumps({
        "schema": "hes_indicator_strategy_forward_paper_report_v1",
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "status": "DAEMON_LOOP_ACTIVE", "updated_at": (current - timedelta(seconds=1)).isoformat(),
        "decision_records": 3, "outcome_records": 1,
        "active_positions_by_variant": {},
        "safety": indicator_safety,
        "method": {"round_trip_cost_bps_assumption": 20,
                   "entry": "first 1m candle open at the 15m signal close",
                   "same_candle_stop_target": "STOP_FIRST"},
        "limitations": ["Research-only; no decision authority."],
    }), encoding="utf-8")
    (root / "indicator_strategy_forward_paper_state_v1.json").write_text(json.dumps({
        "schema": "hes_indicator_strategy_forward_paper_state_v2", "active": {},
    }), encoding="utf-8")
    report = {
        "schema": "hes_strategy_policy_v2_forward_evaluation",
        "source": "gateio_public_spot",
        "symbol": "BTC_USDT",
        "policy_version": "test-policy-v1",
        "updated_at": (current - timedelta(seconds=1)).isoformat(),
        "run_id": "test-run-1",
        "code_release_id": "test-release",
        "active_candidates": 1,
        "execution_enabled": False,
        "orders_placed": False,
        "market_data_provenance": {
            "schema": "hes_market_data_batch_provenance_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
        },
        "performance_metrics": {
            "candidate_records": 2,
            "outcome_records": 1,
            "preapproval_paper_candidate_records": 1,
            "preapproval_paper_outcomes": 1,
            "preapproval_paper_wins": 1,
            "preapproval_paper_losses": 0,
            "preapproval_paper_win_rate_pct": 100.0,
            "preapproval_paper_net_R_sum_assumption_based": 1.2,
            "research_only_wins": 0,
            "research_only_losses": 0,
            "research_only_win_rate_pct": None,
            "research_only_net_R_sum_assumption_based": None,
            "eligible_resolved": 0,
            "eligible_win_rate_pct": None,
            "unmatched_outcome_records": 0,
            "cost_model": {"status": "ASSUMPTION_BASED"},
        },
        "strategy_family_results": {
            "schema": "hes_strategy_family_results_report_v1",
            "canonical_candidates_file": "strategy_policy_v2_eval_candidates.jsonl",
            "canonical_outcomes_file": "strategy_policy_v2_eval_outcomes.jsonl",
            "unattributed_candidate_count": 1,
            "unattributed_outcome_count": 0,
            "unmatched_outcome_count": 0,
            "execution_enabled": False,
            "orders_placed": False,
            "families": {
                "trend_breakout": {
                    "family_version": "trend-v1",
                    "activation_state": "CANDIDATE_LOCKED_NOT_ACTIVE",
                    "candidate_count": 1,
                    "outcome_count": 1,
                    "raw_outcome_counts": {"wins": 1},
                    "performance_eligible_resolved": 0,
                    "preapproval_paper_eligible_outcomes": 1,
                    "execution_enabled": False,
                    "orders_placed": False,
                    "journal_event_count": 2,
                }
            },
        },
        "latest_gate_evidence": {
            "final_decision": "NO_TRADE",
            "structure": {"status": "OBSERVED", "regime": "RANGE", "observed_at": current.isoformat()},
            "strategy_family_route": {
                "state": "FAMILY_IDENTIFIED_NOT_AUTHORIZED",
                "family_id": "range_mean_reversion",
                "family_version": "range-v2",
                "activation_state": "RESEARCH_ONLY_NOT_ACTIVE",
                "candidate_generation_authorized": False,
                "paper_candidate_generation_authorized": False,
                "reason_codes": ["RESEARCH_ONLY_NOT_ACTIVE"],
            },
            "confirmation": {"state": "UNCONFIRMED", "reason_codes": ["NO_VALID_CANDIDATE"]},
            "risk": {"state": "RISK_REJECTED", "reason_codes": ["CONFIRMATION_NOT_VALID"]},
        },
    }
    report_path = root / "strategy_policy_v2_eval_report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    return report_path, root / "trade_journal_v2.jsonl", current


class OpportunityPerformanceViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_cohort_safe_funnel_and_separates_mother_gate_counts(self):
        report, journal, now = fixture_files(self.root)
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["status"], "VERIFIED")
        self.assertEqual(view["funnel"]["strategy_candidate_records"], 2)
        self.assertEqual(view["funnel"]["confirmation_passed"], 1)
        self.assertEqual(view["funnel"]["confirmation_rejected"], 1)
        self.assertEqual(view["funnel"]["risk_approved"], 1)
        self.assertEqual(view["funnel"]["risk_rejected"], 1)
        self.assertEqual(view["funnel"]["preapproval_paper_eligible"], 1)
        self.assertEqual(view["funnel"]["performance_eligible_outcomes"], 0)
        self.assertEqual(view["funnel"]["active_candidates_latest_run"], 1)
        self.assertEqual(view["funnel"]["final_policy_no_trade"], 2)
        self.assertEqual(view["direction_split"], {"LONG": 1, "SHORT": 1})
        self.assertEqual(view["latest_runtime"]["family_activation_state"], "RESEARCH_ONLY_NOT_ACTIVE")
        self.assertFalse(view["latest_runtime"]["candidate_generation_authorized"])
        self.assertEqual(view["mother_journal"]["decision_records"], 1)
        self.assertEqual(view["mother_journal"]["gate_counts"], {"CONFIRMATION": 1})
        self.assertEqual(view["range_research"]["status"], "VERIFIED_RESEARCH_ONLY")
        self.assertEqual(view["range_research"]["evaluated_setup_windows"], 5)
        self.assertEqual(view["range_research"]["research_candidate_setups"], 0)
        self.assertFalse(view["range_research"]["decision_authority"])
        indicator = view["indicator_research"]
        self.assertEqual(indicator["status"], "VERIFIED_RESEARCH_ONLY")
        self.assertEqual(indicator["decision_records"], 3)
        self.assertEqual(indicator["research_only_open_records"], 1)
        self.assertEqual(indicator["outcome_records"], 1)
        self.assertEqual(indicator["performance_eligible_outcomes"], 0)
        self.assertEqual(indicator["authorized_paper_trade_count"], 0)
        self.assertFalse(indicator["decision_authority"])
        self.assertIsNone(view["paper_authority"]["strategy_v2_approved_paper_trade_count"])
        self.assertFalse(view["execution_enabled"])
        self.assertFalse(view["policy_mutation_enabled"])
        self.assertFalse(view["sample_size_policy"]["is_operating_objective"])
        self.assertNotIn("ALL_REQUIRED_CONFIRMATIONS_PASSED", [x["reason_code"] for x in view["top_rejection_reasons"]])

    def test_outcome_cohort_must_match_its_candidate(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_outcomes.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["preapproval_paper_eligible"] = False
        write_jsonl(outcomes_path, rows)
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_candidate_cohort_mismatch"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_performance_eligible_outcome_requires_gate_approved_candidate(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_outcomes.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["performance_eligible"] = True
        outcomes_path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_performance_not_gate_approved"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_outcome_direction_must_match_its_candidate(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_outcomes.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["direction"] = "SHORT"
        outcomes_path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_candidate_direction_mismatch"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_outcome_final_gate_decision_must_match_its_candidate(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_outcomes.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["final_gate_decision"] = "LONG"
        outcomes_path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_candidate_gate_decision_mismatch"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_outcome_cohort_metrics_must_reconcile_with_canonical_ledger(self):
        report, journal, now = fixture_files(self.root)
        payload = json.loads(report.read_text(encoding="utf-8"))
        payload["performance_metrics"]["preapproval_paper_wins"] = 0
        report.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_metric_ledger_mismatch"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_family_report_counts_must_reconcile_with_canonical_family_routes(self):
        report, journal, now = fixture_files(self.root)
        payload = json.loads(report.read_text(encoding="utf-8"))
        payload["strategy_family_results"]["families"]["trend_breakout"]["candidate_count"] = 2
        report.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "family_report_ledger_reconciliation_failed"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_family_report_unattributed_counts_must_reconcile(self):
        report, journal, now = fixture_files(self.root)
        payload = json.loads(report.read_text(encoding="utf-8"))
        payload["strategy_family_results"]["unattributed_candidate_count"] = 0
        report.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "family_report_linkage_reconciliation_failed"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_family_candidate_version_mismatch_fails_closed(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_candidates.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["gate_evidence"]["strategy_family_route"]["family_version"] = "other-version"
        write_jsonl(outcomes_path, rows)
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "family_candidate_identity_or_safety_mismatch"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_known_legacy_family_route_version_is_accepted_only_with_legacy_router_identity(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "strategy_policy_v2_eval_candidates.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        route = rows[0]["gate_evidence"]["strategy_family_route"]
        route["family_version"] = "hes-range-mean-reversion-research-v1.1"
        route["router_version"] = "hes-strategy-family-router-v1.0.0"
        route["family_id"] = "range_mean_reversion"
        route["activation_state"] = "RESEARCH_ONLY_NOT_ACTIVE"
        payload = json.loads(report.read_text(encoding="utf-8"))
        payload["strategy_family_results"]["families"]["range_mean_reversion"] = {
            "family_version": "hes-range-mean-reversion-v2.0.0-research",
            "activation_state": "RESEARCH_ONLY_NOT_ACTIVE",
            "candidate_count": 1, "outcome_count": 1,
            "raw_outcome_counts": {"wins": 1},
            "performance_eligible_resolved": 0,
            "preapproval_paper_eligible_outcomes": 1,
            "execution_enabled": False, "orders_placed": False,
            "journal_event_count": 2,
        }
        del payload["strategy_family_results"]["families"]["trend_breakout"]
        payload["strategy_family_results"]["unattributed_candidate_count"] = 1
        payload["strategy_family_results"]["unattributed_outcome_count"] = 0
        write_jsonl(outcomes_path, rows)
        report.write_text(json.dumps(payload), encoding="utf-8")
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["status"], "VERIFIED")
        self.assertEqual(view["families"][0]["family_id"], "range_mean_reversion")

    def test_indicator_outcome_risk_bypass_flag_blocks_indicator_lane(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "indicator_strategy_forward_paper_outcomes_v1.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["risk_gate_bypass"] = True
        write_jsonl(outcomes_path, rows)
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["status"], "VERIFIED")
        self.assertEqual(view["indicator_research"]["status"], "BLOCKED")
        self.assertEqual(view["indicator_research"]["reason"], "indicator_paper_outcome_safety_violation")

    def test_indicator_outcome_legacy_missing_flags_use_verified_report_safety_contract(self):
        report, journal, now = fixture_files(self.root)
        outcomes_path = self.root / "indicator_strategy_forward_paper_outcomes_v1.jsonl"
        rows = [json.loads(line) for line in outcomes_path.read_text(encoding="utf-8").splitlines()]
        rows[0].pop("candidate_generation_authorized")
        rows[0].pop("risk_gate_bypass")
        write_jsonl(outcomes_path, rows)
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["indicator_research"]["status"], "VERIFIED_RESEARCH_ONLY")
        self.assertFalse(view["indicator_research"]["candidate_generation_authorized"])
        self.assertFalse(view["indicator_research"]["decision_authority"])

    def test_range_cost_scenario_counts_must_reconcile(self):
        report, journal, now = fixture_files(self.root)
        range_path = self.root / "range_strategy_v2_forward_shadow_latest.json"
        payload = json.loads(range_path.read_text(encoding="utf-8"))
        payload["cost_scenarios"]["5"]["cost_pass"] = 1
        range_path.write_text(json.dumps(payload), encoding="utf-8")
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["range_research"]["status"], "BLOCKED")
        self.assertIn("range_shadow_cost_reconciliation_failed:5", view["range_research"]["reason"])

    def test_stale_report_fails_closed(self):
        report, journal, now = fixture_files(self.root)
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "report_stale_or_future"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal,
                                                   now=now + timedelta(hours=2), max_age_seconds=60)

    def test_range_source_hash_mismatch_is_visible_as_stale_not_current(self):
        report, journal, now = fixture_files(self.root)
        (self.root / "global_market_candles_1m_v1.jsonl").write_text("changed-source", encoding="utf-8")
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        range_view = view["range_research"]
        self.assertEqual(range_view["status"], "VERIFIED_RESEARCH_ONLY")
        self.assertFalse(range_view["current_data_verified"])
        self.assertTrue(range_view["setup_data_verified"])
        self.assertFalse(range_view["precision_data_verified"])
        self.assertFalse(range_view["cost_scenarios_current"])
        self.assertEqual(range_view["source_hash_mismatch_timeframes"], ["1m"])
        self.assertEqual(range_view["evaluated_setup_windows"], 5)

    def test_range_precision_window_counts_reconcile_only_after_cost_pass(self):
        report, journal, now = fixture_files(self.root)
        range_path = self.root / "range_strategy_v2_forward_shadow_latest.json"
        payload = json.loads(range_path.read_text(encoding="utf-8"))
        payload["candidate_setup_count"] = 1
        scenario = payload["cost_scenarios"]["5"]
        scenario.update({"raw_candidates": 1, "cost_pass": 1, "cost_reject": 0,
                         "one_minute_window_complete": 0, "one_minute_window_missing": 0})
        range_path.write_text(json.dumps(payload), encoding="utf-8")
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["range_research"]["status"], "BLOCKED")
        self.assertIn("range_shadow_precision_reconciliation_failed:5", view["range_research"]["reason"])

    def test_range_setup_source_mismatch_marks_replay_stale(self):
        report, journal, now = fixture_files(self.root)
        (self.root / "global_market_candles_v1.jsonl").write_text("changed-15m-source", encoding="utf-8")
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        range_view = view["range_research"]
        self.assertEqual(range_view["status"], "STALE_SETUP_SOURCE_MISMATCH")
        self.assertFalse(range_view["setup_data_verified"])
        self.assertEqual(range_view["setup_source_mismatch_timeframes"], ["15m"])

    def test_indicator_lane_authority_violation_blocks_only_that_lane(self):
        report, journal, now = fixture_files(self.root)
        indicator_path = self.root / "indicator_strategy_forward_paper_journal_v1.jsonl"
        rows = [json.loads(line) for line in indicator_path.read_text(encoding="utf-8").splitlines()]
        rows[0]["candidate_generation_authorized"] = True
        write_jsonl(indicator_path, rows)
        view = read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)
        self.assertEqual(view["status"], "VERIFIED")
        self.assertEqual(view["indicator_research"]["status"], "BLOCKED")
        self.assertEqual(view["indicator_research"]["reason"], "indicator_paper_journal_safety_violation")

    def test_unmatched_outcome_fails_closed(self):
        report, journal, now = fixture_files(self.root, unmatched=True)
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "outcome_linkage"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)

    def test_mother_journal_safety_violation_fails_closed(self):
        report, journal, now = fixture_files(self.root, unsafe_mother=True)
        with self.assertRaisesRegex(OpportunityPerformanceDashboardError, "safety_boundary"):
            read_opportunity_performance_dashboard(report_path=report, journal_path=journal, now=now)


class OpportunityPerformanceRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_opportunity_panel_and_read_only_api_route_are_wired(self):
        with urlopen(self.base + "/") as response:
            page = response.read().decode("utf-8")
        self.assertIn('id="opportunityPerformancePanel"', page)
        self.assertIn('id="oppActiveCandidates"', page)
        self.assertIn('id="rangeResearchStatus"', page)
        self.assertIn('id="indicatorResearchStatus"', page)
        self.assertIn('id="oppPaperAuthority"', page)
        self.assertIn('href="#opportunityPerformancePanel"', page)
        with urlopen(self.base + "/static/dashboard.js") as response:
            script = response.read().decode("utf-8")
        self.assertIn("fetchWithTimeout('/api/opportunity-performance'", script)
        payload = {
            "schema": "hes.opportunity_performance_dashboard.v1",
            "status": "VERIFIED",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "execution_enabled": False,
            "orders_placed": False,
            "policy_mutation_enabled": False,
            "outcomes_inferred": False,
            "read_only": True,
        }
        with patch.object(dashboard, "read_opportunity_performance_dashboard", return_value=payload):
            with urlopen(self.base + "/api/opportunity-performance") as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["status"], "VERIFIED")

    def test_opportunity_route_fails_closed_when_projection_is_invalid(self):
        with patch.object(dashboard, "read_opportunity_performance_dashboard",
                          side_effect=OpportunityPerformanceDashboardError("report_stale_or_future")):
            with self.assertRaises(Exception) as caught:
                urlopen(self.base + "/api/opportunity-performance")
            self.assertEqual(getattr(caught.exception, "code", None), 503)


if __name__ == "__main__":
    unittest.main()
