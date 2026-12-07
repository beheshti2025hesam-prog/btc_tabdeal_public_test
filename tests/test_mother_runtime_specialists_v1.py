from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from forward.global_market_data_reader_v1 import MarketDataRejected
from forward.strategy_policy_v2 import PolicyDecision, POLICY_VERSION
from web.mother_runtime_dashboard_view import read_mother_runtime_dashboard
import web.mother_runtime_dashboard_view as mother_view
import core.orchestration.mother_runtime_specialists_v1 as runtime


def _rows(timeframe: str, seconds: int, now: datetime, count: int = 240):
    last_close = (int(now.timestamp()) // seconds) * seconds
    rows = []
    for index in range(count):
        close_time = last_close - (count - index - 1) * seconds
        open_time = close_time - seconds
        price = 100.0 + (index % 9) / 10
        rows.append({
            "schema": "hes_global_candle_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": timeframe,
            "open_time": open_time,
            "close_time": close_time,
            "open": price,
            "high": price + 1,
            "low": price - 1,
            "close": price + 0.2,
            "volume": 10.0,
            "quote_volume": 1000.0,
            "closed": True,
            "observed_at": now.isoformat(),
        })
    return rows


class MotherRuntimeSpecialistsTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = datetime(2026, 11, 13, 15, 10, 50, tzinfo=timezone.utc)
        self.data = {
            "schema": "hes_global_market_input_v1",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "observed_at": self.now.isoformat(),
            "timeframes": {
                "15m": _rows("15m", 900, self.now),
                "1h": _rows("1h", 3600, self.now),
                "4h": _rows("4h", 14400, self.now),
            },
        }
        self.one_minute = _rows("1m", 60, self.now)

    def _run(self, *, confirmation_state="CONFIRMED_LONG", risk_state="RISK_APPROVED",
             one_minute_ready=True, journal_status="VERIFIED"):
        proposal = PolicyDecision(
            POLICY_VERSION, "LONG", "LONG", 95, 100.0, 98.0, 106.0, 3.0,
            ("TEST_DIRECTIONAL_PROPOSAL",), {"policy": "PASS"},
        )
        structure = {
            "observed_at": self.now.isoformat(),
            "status": "OBSERVED",
            "regime": "UPTREND",
            "labels": ["HH", "HL"],
            "swing_count": 4,
            "last_swing_high": "110",
            "last_swing_low": "98",
            "events": ["BOS_BULLISH"],
            "policy_note": "test fixture",
        }
        confirmation = SimpleNamespace(
            state=confirmation_state,
            reason_codes=() if confirmation_state == "CONFIRMED_LONG" else ("TEST_CONFIRMATION_VETO",),
            passed_count=3 if confirmation_state == "CONFIRMED_LONG" else 1,
            required_count=3,
            checks=[],
        )
        risk = SimpleNamespace(
            state=risk_state,
            reason_codes=() if risk_state == "RISK_APPROVED" else ("TEST_RISK_VETO",),
            checks=[],
        )
        final_gate = SimpleNamespace(as_dict=lambda: {
            "gate_version": "hes-strategy-policy-final-gate-v1.0.0",
            "proposal": proposal.as_dict(),
            "decision": "NO_TRADE",
            "direction": "NONE",
            "reasons": ["FINAL_POLICY_APPROVAL_REQUIRED"],
            "execution_enabled": False,
            "orders_placed": False,
        })
        journal = {
            "schema": "hes.trade_journal_view.v1",
            "status": journal_status,
            "count": 1,
            "decision_count": 1,
            "events": [{
                "event_id": "fixture-event-1",
                "decision": "NO_TRADE",
                "event_sha256": "a" * 64,
            }],
        }
        with ExitStack() as stack:
            stack.enter_context(patch.object(runtime, "load_market_input", return_value=self.data))
            if one_minute_ready:
                stack.enter_context(patch.object(runtime, "read_closed_candles", return_value=self.one_minute))
            else:
                stack.enter_context(patch.object(runtime, "read_closed_candles",
                                                 side_effect=MarketDataRejected("CANDLE_FEED_STALE")))
            stack.enter_context(patch.object(runtime, "inspect_structure", return_value=structure))
            stack.enter_context(patch.object(runtime, "snapshot", side_effect=lambda tf, rows: {
                "timeframe": tf, "bars": len(rows), "candle_closed": True,
                "close": 100.0, "ema50": 99.0, "ema200": 98.0, "atr14": 1.0,
                "rsi14": 60.0, "mfi14": 60.0, "vwap20": 99.0,
            }))
            stack.enter_context(patch.object(runtime, "evaluate_strategy", return_value=proposal))
            confirm_mock = stack.enter_context(patch.object(
                runtime, "evaluate_confirmation_evidence",
                return_value={"confirmation": confirmation, "candidate": None},
            ))
            risk_mock = stack.enter_context(patch.object(
                runtime, "evaluate_risk_evidence", return_value={"risk": risk},
            ))
            stack.enter_context(patch.object(runtime, "enforce_final_gates", return_value=final_gate))
            stack.enter_context(patch.object(runtime, "read_decision_journal", return_value=journal))
            stack.enter_context(patch.object(mother_view, "_load_news_context", return_value={
                "status": "READY", "coverage_status": "qualified_primary_scope",
                "context_sha256": "a" * 64, "snapshot_sha256": "b" * 64,
                "brief_sha256": "c" * 64, "veto_flags": [], "findings": [],
                "news_alone_can_authorize_trade": False,
            }))
            result = read_mother_runtime_dashboard(
                data_root=self.temp.name,
                now=self.now,
                journal_path=Path(self.temp.name) / "journal.jsonl",
            )
        return result, confirm_mock, risk_mock

    def test_family_paper_candidate_is_wired_through_mother_confirmation_and_risk(self):
        lane = {
            "schema": "hes_strategy_family_paper_lane_v1",
            "lane_version": "hes-strategy-family-paper-lane-v1.2.0",
            "status": "CONFIRMED_RISK_APPROVED_PAPER_ONLY",
            "paper_lane_activation_state": "PAPER_SHADOW_ACTIVE",
            "candidate_count": 1,
            "reason_codes": ["HTF_ALIGNMENT"],
            "selected_candidate": {
                "direction": "LONG", "variant_id": "trend_confirmation",
                "reference_price": 100.0, "stop_loss": 98.0,
                "take_profit": 106.0, "rr": 3.0,
                "reason_codes": ["HTF_ALIGNMENT"],
                "confirmation": {"state": "CONFIRMED_LONG",
                                  "reason_codes": ["ALL_REQUIRED_CONFIRMATIONS_PASSED"],
                                  "checks": []},
                "risk": {"state": "RISK_APPROVED",
                         "reason_codes": ["ALL_RISK_GATES_PASSED"], "checks": []},
                "execution_enabled": False, "orders_placed": False,
            },
        }
        with patch.object(runtime, "evaluate_strategy_family_paper_lane", return_value=lane):
            result, confirm_mock, risk_mock = self._run()
        self.assertEqual(result["strategy_family_paper_lane"]["status"],
                         "CONFIRMED_RISK_APPROVED_PAPER_ONLY")
        self.assertEqual(result["consensus"]["decision"], "LONG")
        confirmation = next(stage for stage in result["stages"] if stage["agent"] == "confirmation")
        risk = next(stage for stage in result["stages"] if stage["agent"] == "risk")
        self.assertEqual(confirmation["state"], "CONFIRMED")
        self.assertEqual(risk["state"], "APPROVED")
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertEqual(result["paper_execution_gate"]["status"], "BLOCKED")
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["orders_placed"])
        self.assertTrue(result["witness"]["verified"])
        confirm_mock.assert_called_once()
        risk_mock.assert_called_once()

    def test_evaluation_blocks_unverified_journal_without_agent_exception(self):
        market = SimpleNamespace(ensure_journal=lambda: {
            "status": "MISSING", "count": 0, "decision_count": 0, "events": [],
        })
        result = runtime.EvaluationSpecialistV1(market).evaluate({})
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.reason_codes, ("DECISION_JOURNAL_NOT_VERIFIED",))
        self.assertEqual(result.payload["journal_status"], "MISSING")
        self.assertTrue(result.evidence_refs[0].startswith("decision_journal_status_sha256:"))
        self.assertFalse(result.payload["outcomes_inferred"])

    def test_evaluation_blocks_journal_projection_error_without_agent_exception(self):
        def missing_journal():
            raise runtime.JournalProjectionError("journal_not_a_regular_file")
        result = runtime.EvaluationSpecialistV1(
            SimpleNamespace(ensure_journal=missing_journal)
        ).evaluate({})
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.reason_codes, ("DECISION_JOURNAL_NOT_VERIFIED",))
        self.assertEqual(result.payload["journal_status"], "UNVERIFIED")
        self.assertEqual(result.payload["journal_error_code"], "journal_not_a_regular_file")
        self.assertTrue(result.evidence_refs[0].startswith("decision_journal_status_sha256:"))
        self.assertFalse(result.payload["outcomes_inferred"])

    def test_evaluation_blocks_malformed_journal_events_without_agent_exception(self):
        market = SimpleNamespace(ensure_journal=lambda: {
            "status": "VERIFIED", "count": 1, "decision_count": 1, "events": "invalid",
        })
        result = runtime.EvaluationSpecialistV1(market).evaluate({})
        self.assertEqual(result.state, "BLOCKED")
        self.assertEqual(result.reason_codes, ("DECISION_JOURNAL_EVENTS_INVALID",))
        self.assertTrue(result.evidence_refs[0].startswith("decision_journal_status_sha256:"))
        self.assertFalse(result.payload["outcomes_inferred"])

    def test_all_seven_runtime_specialists_execute_independently(self):
        result, confirm_mock, risk_mock = self._run()
        self.assertEqual(result["runtime_mode"], "LIVE_DATA_RUNTIME_SPECIALISTS")
        self.assertEqual(result["status"], "OBSERVATION_ONLY")
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertEqual(result["registered_count"], 7)
        self.assertEqual(result["executed_count"], 7)
        self.assertEqual(result["consensus"]["decision"], "LONG")
        self.assertEqual(result["consensus"]["conflict_class"], "CONSENSUS")
        self.assertEqual(len(result["consensus"]["audit_sha256"]), 64)
        self.assertEqual(result["executed_specialists"], [
            "data_quality", "market_structure", "signal", "confirmation",
            "risk", "decision", "evaluation",
        ])
        self.assertEqual(confirm_mock.call_count, 1)
        self.assertEqual(risk_mock.call_count, 1)
        self.assertTrue(result["witness"]["verified"])
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["orders_placed"])
        self.assertFalse(result["journal_write"])
        self.assertFalse(result["outcomes_inferred"])
        self.assertTrue(result["precision_entry"]["direction_authority"] is False)
        self.assertEqual(result["sequence_validation"]["basis"], "CANDLE_OPEN_TIME_CONTINUITY")
        self.assertFalse(result["sequence_validation"]["trade_sequence_used"])
        self.assertEqual(result["sequence_validation"]["trade_sequence_semantics"], "UNKNOWN_NOT_USED")
        self.assertEqual(result["paper_execution_gate"]["status"], "BLOCKED")
        self.assertIn("POLICY_NOT_ACTIVE", result["paper_execution_gate"]["reason_codes"])
        self.assertIn("INTEGRATION_GATE_BLOCKED:RECOVERY_UNSAFE", result["paper_execution_gate"]["reason_codes"])

    def test_missing_journal_is_structured_gate_block_not_agent_exception(self):
        result, _, _ = self._run(journal_status="MISSING")
        self.assertEqual(result["status"], "BLOCKED_GATE")
        self.assertEqual(result["executed_count"], 7)
        evaluation = next(stage for stage in result["stages"] if stage["agent"] == "evaluation")
        self.assertEqual(evaluation["state"], "BLOCKED")
        self.assertIn("DECISION_JOURNAL_NOT_VERIFIED", evaluation["reason_codes"])
        self.assertTrue(result["witness"]["verified"])
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["orders_placed"])

    def test_confirmation_veto_does_not_suppress_risk_decision_or_evaluation(self):
        result, confirm_mock, risk_mock = self._run(confirmation_state="UNCONFIRMED")
        self.assertEqual(result["status"], "BLOCKED_GATE")
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertEqual(result["registered_count"], 7)
        self.assertEqual(result["executed_count"], 7)
        self.assertEqual(result["consensus"]["decision"], "NO_TRADE")
        self.assertEqual(result["consensus"]["conflict_class"], "MANDATORY_VETO")
        self.assertEqual(result["executed_specialists"], [
            "data_quality", "market_structure", "signal", "confirmation",
            "risk", "decision", "evaluation",
        ])
        self.assertEqual(confirm_mock.call_count, 1)
        risk_mock.assert_called_once()
        self.assertTrue(result["witness"]["verified"])
        self.assertFalse(result["execution_enabled"])

    def test_missing_one_minute_feed_never_authorizes_direction_or_bypasses_15m(self):
        result, _, _ = self._run(one_minute_ready=False)
        self.assertEqual(result["registered_count"], 7)
        self.assertEqual(result["precision_entry"]["status"], "BLOCKED")
        self.assertFalse(result["precision_entry"]["direction_authority"])
        self.assertEqual(result["decision"], "NO_TRADE")
        self.assertEqual(result["consensus"]["decision"], "LONG")
        self.assertEqual(result["consensus"]["conflict_class"], "CONSENSUS")
        decision_stage = next(stage for stage in result["stages"] if stage["agent"] == "decision")
        self.assertIn("PRECISION_ENTRY_1M_FEED_NOT_READY", decision_stage["reason_codes"])
        self.assertIn("PRECISION_ENTRY_1M_FEED_NOT_READY", result["paper_execution_gate"]["reason_codes"])
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["orders_placed"])


    def test_evaluation_deduplicates_range_observations_by_stable_id(self):
        def observation(observation_id):
            return {
                "schema": "hes_range_research_observation_v1",
                "observer_status": "VERIFIED",
                "observation_id": observation_id,
                "state": "NO_CANDIDATE",
                "direction": "NONE",
                "candidate_generation_authorized": False,
                "confirmation_approved": False,
                "risk_approved": False,
                "execution_enabled": False,
                "orders_placed": False,
            }

        journal = {
            "status": "VERIFIED",
            "count": 3,
            "decision_count": 3,
            "truncated": False,
            "events": [
                {"event_id": "e3", "event_sha256": "c" * 64,
                 "range_research_observation": observation("hes-range-observation-" + "b" * 64)},
                {"event_id": "e2", "event_sha256": "b" * 64,
                 "range_research_observation": observation("hes-range-observation-" + "a" * 64)},
                {"event_id": "e1", "event_sha256": "a" * 64,
                 "range_research_observation": observation("hes-range-observation-" + "a" * 64)},
            ],
        }
        result = runtime.EvaluationSpecialistV1(
            SimpleNamespace(ensure_journal=lambda: journal)
        ).evaluate({})

        self.assertEqual(result.state, "OBSERVED")
        self.assertEqual(result.payload["range_research_observation_count"], 2)
        self.assertEqual(result.payload["range_research_observation_duplicate_event_count"], 1)
        self.assertEqual(result.payload["range_research_observation_conflict_count"], 0)
        self.assertEqual(
            result.payload["range_research_latest_observation_id"],
            "hes-range-observation-" + "b" * 64,
        )
        self.assertTrue(result.payload["range_research_observation_count_complete"])
        self.assertFalse(result.payload["outcomes_inferred"])

    def test_evaluation_flags_conflicting_payloads_for_same_range_observation_id(self):
        observation_id = "hes-range-observation-" + "a" * 64
        first = {
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "observation_id": observation_id,
            "state": "NO_CANDIDATE",
            "direction": "NONE",
            "reason_codes": ["TREND_STRENGTH_TOO_HIGH"],
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
        conflicting = dict(first)
        conflicting["reason_codes"] = ["BOUNDARY_TOUCHES_NOT_PERSISTENT"]
        journal = {
            "status": "VERIFIED",
            "count": 2,
            "decision_count": 2,
            "truncated": False,
            "events": [
                {"event_id": "e2", "event_sha256": "b" * 64,
                 "range_research_observation": first},
                {"event_id": "e1", "event_sha256": "a" * 64,
                 "range_research_observation": conflicting},
            ],
        }
        result = runtime.EvaluationSpecialistV1(
            SimpleNamespace(ensure_journal=lambda: journal)
        ).evaluate({})

        self.assertEqual(result.payload["range_research_observation_count"], 1)
        self.assertEqual(result.payload["range_research_observation_duplicate_event_count"], 0)
        self.assertEqual(result.payload["range_research_observation_conflict_count"], 1)
        self.assertIn("RANGE_RESEARCH_OBSERVATION_ID_CONFLICT", result.reason_codes)
        self.assertFalse(result.payload["outcomes_inferred"])

if __name__ == "__main__":
    import unittest
    unittest.main()


    def test_range_observer_is_bound_to_same_closed_15m_window_and_passed_to_lane(self):
        observer = {
            "schema": "hes_range_research_observation_v1",
            "observer_status": "VERIFIED",
            "observation_id": "hes-range-observation-" + "a" * 64,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
        lane_result = {"schema": "hes_strategy_family_paper_lane_v1", "candidate_count": 0}
        with ExitStack() as stack:
            stack.enter_context(patch.object(runtime, "load_market_input", return_value=self.data))
            stack.enter_context(patch.object(runtime, "build_market_data_batch_provenance", return_value={
                "source": "gateio_public_spot", "symbol": "BTC_USDT", "timeframes": {},
            }))
            stack.enter_context(patch.object(runtime, "read_closed_candles", return_value=self.one_minute))
            stack.enter_context(patch.object(runtime, "canonical_market_batch_sha256", return_value="b" * 64))
            stack.enter_context(patch.object(runtime, "verify_gateio_1m_recovery_evidence", return_value={
                "status": "BLOCKED", "reason": "TEST",
            }))
            stack.enter_context(patch.object(runtime, "inspect_structure", return_value={
                "status": "OBSERVED", "regime": "UPTREND",
            }))
            observer_reader = stack.enter_context(patch.object(
                runtime, "read_range_research_observation", return_value=observer,
            ))
            lane_builder = stack.enter_context(patch.object(
                runtime, "evaluate_strategy_family_paper_lane", return_value=lane_result,
            ))
            market = runtime.LiveMarketContextV1(
                data_root=self.temp.name, observed_at=self.now,
            )
            result = market.ensure_family_paper_lane({"status": "READY", "veto_flags": []})

        expected_close = self.data["timeframes"]["15m"][-1]["close_time"]
        self.assertEqual(observer_reader.call_args.kwargs["expected_close_time"], expected_close)
        self.assertEqual(
            observer_reader.call_args.kwargs["expected_input_window_provenance"],
            runtime.build_range_input_window_provenance(self.data["timeframes"]),
        )
        self.assertEqual(lane_builder.call_args.kwargs["range_research_observation"], observer)
        self.assertEqual(result, lane_result)
        self.assertFalse(observer["candidate_generation_authorized"])



    def test_evaluation_audits_direct_range_engine_snapshot_without_observer_id(self):
        direct = {
            "schema": "hes_range_direct_engine_evaluation_v1",
            "observer_status": "DIRECT_ENGINE",
            "family_id": "range_mean_reversion",
            "family_version": "hes-range-mean-reversion-v2.0.0-research",
            "source": "gateio_public_spot",
            "symbol": "BTC_USDT",
            "timeframe": "15m",
            "snapshot_sha256": "d" * 64,
            "candidate_generation_authorized": False,
            "confirmation_approved": False,
            "risk_approved": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
        market = SimpleNamespace(ensure_journal=lambda: {
            "status": "VERIFIED",
            "count": 1,
            "decision_count": 1,
            "truncated": False,
            "events": [{
                "event_id": "fixture-range-event",
                "event_sha256": "e" * 64,
                "range_research_observation": direct,
            }],
        })
        result = runtime.EvaluationSpecialistV1(market).evaluate({})
        self.assertEqual(result.state, "OBSERVED")
        self.assertEqual(result.payload["range_research_observation_count"], 1)
        self.assertEqual(result.payload["range_research_observation_blocked_event_count"], 0)
        self.assertEqual(result.payload["range_research_latest_snapshot_sha256"], "d" * 64)
        self.assertTrue(result.payload["range_research_observation_count_complete"])
        self.assertFalse(result.payload["outcomes_inferred"])



    def test_mother_decision_carries_shared_snapshot_family_evaluation_matrix(self):
        matrix = {
            "schema": "hes_family_evaluation_matrix_v1",
            "shared_snapshot_sha256": "d" * 64,
            "families": {
                "trend_breakout": {"candidate_count": 1},
                "range_mean_reversion": {
                    "candidate_state": "RESEARCH_CANDIDATE",
                    "mother_selection_eligible": False,
                },
            },
            "decision_authority": False,
            "execution_enabled": False,
            "orders_placed": False,
        }
        lane = {"family_evaluation_matrix": matrix}
        market = SimpleNamespace(
            ensure_final_gate=lambda: {"decision": "NO_TRADE", "reasons": ["RANGE_RESEARCH_ONLY"]},
            paper_execution_gate=lambda: {"status": "BLOCKED"},
            ensure_family_paper_lane=lambda news: lane,
            batch_refs=lambda: ("market_batch:test",),
        )
        result = runtime.DecisionSpecialistV1(market).evaluate({"news_context": {"status": "READY"}})
        self.assertEqual(result.payload["decision"], "NO_TRADE")
        self.assertIs(result.payload["family_evaluation_matrix"], matrix)
        self.assertFalse(result.payload["family_evaluation_matrix"]["decision_authority"])
