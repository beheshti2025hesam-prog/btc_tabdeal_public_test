"""Laboratory integration: Guard observation through the existing supervisor ledger.

No socket, collector, daemon, Production path, or execution interface is used.
The supervisor records lifecycle health only; raw exchange payloads stay out of
its lifecycle journal.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from forward.observation_supervisor_v1 import ForwardObservationSupervisorV1
from forward.sequence_semantics_guard_v1 import SequenceSemanticsGuardV1
from forward.sequence_semantics_v1 import SequenceSemanticsRegistryV1


RECORD_ID = "tabdeal_fapi_broadcast_trade_sequence_v1"
SCOPE = {
    "venue": "tabdeal",
    "product": "fapi_margin",
    "endpoint": "wss://api1.tabdeal.org/special_margin/broadcast/",
    "channel": "raw_text_symbol_subscription",
    "symbol": "BTC_USDT",
    "connection_id": "lab-connection-1",
    "session_id": "lab-session-1",
}


class GuardSupervisorLabIntegrationTests(unittest.TestCase):
    def _guard(self):
        registry = SequenceSemanticsRegistryV1.load_default()
        record = registry.inspect(RECORD_ID)
        return SequenceSemanticsGuardV1(
            registry,
            record_id=RECORD_ID,
            expected_key=record["key"],
            scope_context=SCOPE,
        )

    def _supervisor(self, root):
        monotonic_values = iter((0, 1_000_000_000, 2_000_000_000))
        fixed_utc = datetime(2026, 12, 10, tzinfo=timezone.utc)
        return ForwardObservationSupervisorV1(
            root,
            run_id="guard-lab-run-001",
            boot_id="guard-lab-boot-001",
            utc_now=lambda: fixed_utc,
            monotonic_ns=lambda: next(monotonic_values),
        )

    def test_opaque_guard_observation_coexists_with_supervisor_lifecycle_only(self):
        raw = json.dumps({
            "trade": {"sequence": 77, "price": "100", "amount": "1"}
        }, separators=(",", ":")).encode()
        guard = self._guard()
        result = guard.observe(raw)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertEqual(result.action, "NO_TRADE_ONLY")
        self.assertFalse(result.execution_allowed)
        self.assertFalse(result.sequence_value_used)

        with tempfile.TemporaryDirectory() as temp:
            supervisor = self._supervisor(Path(temp) / "lab-ledger")
            supervisor.start()
            supervisor.heartbeat(healthy=True, reason_code="GUARD_OPAQUE_RETAINED")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(
                required_seconds=1,
                max_heartbeat_gap_seconds=2,
            )
            self.assertTrue(report["proven"], report)

            journal = (Path(temp) / "lab-ledger" / "supervisor_events.jsonl").read_text()
            self.assertNotIn(raw.decode(), journal)
            self.assertNotIn('"sequence"', journal)
            events = [json.loads(line) for line in journal.splitlines()]
            self.assertEqual(
                [event["event_type"] for event in events],
                ["SESSION_STARTED", "HEARTBEAT", "SESSION_STOPPED"],
            )
            self.assertEqual(events[1]["details"]["reason_code"], "GUARD_OPAQUE_RETAINED")
            self.assertFalse(events[0]["details"]["execution_enabled"])

    def test_blocked_guard_observation_interrupts_lab_session_and_cannot_prove_continuity(self):
        guard = self._guard()
        result = guard.observe(b"")
        self.assertEqual(result.status, "BLOCKED")
        self.assertFalse(result.execution_allowed)

        with tempfile.TemporaryDirectory() as temp:
            supervisor = self._supervisor(Path(temp) / "lab-ledger")
            supervisor.start()
            supervisor.heartbeat(healthy=False, reason_code="GUARD_BLOCKED_RAW_PAYLOAD")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(
                required_seconds=1,
                max_heartbeat_gap_seconds=2,
            )
            self.assertFalse(report["proven"])
            self.assertEqual(report["reason"], "INTERRUPTION_RECORDED")


if __name__ == "__main__":
    unittest.main()
