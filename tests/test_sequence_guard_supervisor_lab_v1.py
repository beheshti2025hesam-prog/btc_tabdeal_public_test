"""Combined lab test against the exact unmerged PR #247 supervisor source."""
from datetime import datetime, timezone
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
    def make_guard(self):
        registry = SequenceSemanticsRegistryV1.load_default()
        record = registry.inspect(RECORD_ID)
        return SequenceSemanticsGuardV1(
            registry, record_id=RECORD_ID,
            expected_key=record["key"], scope_context=SCOPE,
        )

    def make_supervisor(self, root):
        monotonic = iter((0, 1_000_000_000, 2_000_000_000))
        fixed_utc = datetime(2026, 12, 10, tzinfo=timezone.utc)
        return ForwardObservationSupervisorV1(
            root, run_id="guard-lab-run-001", boot_id="guard-lab-boot-001",
            utc_now=lambda: fixed_utc, monotonic_ns=lambda: next(monotonic),
        )

    def test_opaque_guard_result_and_supervisor_lifecycle_are_separate(self):
        raw = json.dumps(
            {"trade": {"sequence": 77, "price": "100", "amount": "1"}},
            separators=(",", ":"),
        ).encode()
        result = self.make_guard().observe(raw)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertEqual(result.raw_payload, raw)
        self.assertFalse(result.sequence_value_used)
        self.assertFalse(result.execution_allowed)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            supervisor = self.make_supervisor(root)
            supervisor.start()
            supervisor.heartbeat(healthy=True, reason_code="GUARD_OPAQUE_RETAINED")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(
                required_seconds=1, max_heartbeat_gap_seconds=2,
            )
            self.assertTrue(report["proven"], report)
            journal = (root / "supervisor_events.jsonl").read_text()
            self.assertNotIn(raw.decode(), journal)
            self.assertNotIn('"sequence"', journal)
            events = [json.loads(line) for line in journal.splitlines()]
            self.assertEqual(
                [e["event_type"] for e in events],
                ["SESSION_STARTED", "HEARTBEAT", "SESSION_STOPPED"],
            )
            self.assertFalse(events[0]["details"]["execution_enabled"])

    def test_blocked_guard_result_marks_supervisor_interrupted(self):
        result = self.make_guard().observe(b"")
        self.assertEqual(result.status, "BLOCKED")
        self.assertFalse(result.execution_allowed)
        with tempfile.TemporaryDirectory() as temp:
            supervisor = self.make_supervisor(Path(temp) / "ledger")
            supervisor.start()
            supervisor.heartbeat(healthy=False, reason_code="GUARD_BLOCKED_RAW_PAYLOAD")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(
                required_seconds=1, max_heartbeat_gap_seconds=2,
            )
            self.assertFalse(report["proven"])
            self.assertEqual(report["reason"], "INTERRUPTION_RECORDED")


if __name__ == "__main__":
    unittest.main()
