"""Combined lab test against the exact unmerged PR #247 supervisor source."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
import sys
from itertools import count
from pathlib import Path
import tempfile
import unittest
from types import ModuleType
from unittest.mock import patch

from forward.observation_supervisor_v1 import (
    ForwardObservationSupervisorV1, SupervisorError, MAX_JOURNAL_BYTES,
)
from forward.sequence_semantics_guard_v1 import SequenceSemanticsGuardV1
from forward.sequence_semantics_v1 import SequenceSemanticsRegistryV1

RECORD_ID = "tabdeal_fapi_broadcast_trade_sequence_v1"
SCOPE = {
    "venue": "tabdeal", "product": "fapi_margin",
    "endpoint": "wss://api1.tabdeal.org/special_margin/broadcast/",
    "channel": "raw_text_symbol_subscription", "symbol": "BTC_USDT",
    "connection_id": "lab-connection-1", "session_id": "lab-session-1",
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
        monotonic = count(0, 1_000_000_000)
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
        registry = SequenceSemanticsRegistryV1.load_default()
        self.assertEqual(result.registry_revision, registry.registry_version)
        self.assertEqual(result.registry_sha256, registry.registry_sha256)
        self.assertEqual(result.record_status, "UNKNOWN")
        self.assertIsNone(result.source_content_sha256)
        self.assertIsNone(result.independent_review_revision)
        self.assertEqual(dict(result.session_provenance), {
            "connection_id": "lab-connection-1", "session_id": "lab-session-1"
        })
        self.assertEqual(dict(result.normalized_scope), SCOPE)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            supervisor = self.make_supervisor(root)
            supervisor.start()
            supervisor.heartbeat(healthy=True, reason_code="GUARD_OPAQUE_RETAINED")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(required_seconds=1, max_heartbeat_gap_seconds=2)
            self.assertTrue(report["proven"], report)
            journal = (root / "supervisor_events.jsonl").read_text()
            self.assertNotIn(raw.decode(), journal)
            self.assertNotIn('"sequence"', journal)
            events = [json.loads(line) for line in journal.splitlines()]
            self.assertEqual([e["event_type"] for e in events],
                             ["SESSION_STARTED", "HEARTBEAT", "SESSION_STOPPED"])
            self.assertFalse(events[0]["details"]["execution_enabled"])

    def test_existing_collector_durable_wire_evidence_precedes_guard(self):
        raw = (
            '{ "trade": {"symbol":"BTC_USDT","price":"100.00",'
            '"amount":"0.0100","side":"buy",'
            '"updated":"2026-12-13T07:00:00Z","sequence":77} }'
        )
        received = "2026-12-13T07:00:01.123456+00:00"
        collector_path = (
            Path(__file__).resolve().parents[1]
            / "forward" / "forward_tabdeal_collector_v1.py"
        )
        spec = importlib.util.spec_from_file_location(
            "hes_lab_tabdeal_collector", collector_path,
        )
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        collector_module = importlib.util.module_from_spec(spec)
        # This test exercises normalization and disk persistence only; it
        # deliberately does not require or instantiate a WebSocket client.
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "observations.jsonl"
            with patch.dict(sys.modules, {"websocket": ModuleType("websocket")}):
                spec.loader.exec_module(collector_module)
                record = collector_module.normalize_trade(
                    json.loads(raw), raw_message=raw, received_at=received,
                )
                self.assertIsNotNone(record)
                record["connection_epoch"] = "lab-persisted-connection"
                record["receive_ordinal"] = 1
                collector = collector_module.ForwardTabdealCollectorV1(
                    output=str(output),
                )
                collector._append(record)

                # Verify append+flush+fsync before Guard sees the raw bytes.
                persisted_lines = output.read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(persisted_lines), 1)
                persisted = json.loads(persisted_lines[0])
                expected_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                self.assertEqual(persisted["raw_payload"], raw)
                self.assertEqual(persisted["raw_payload_encoding"], "utf-8")
                self.assertEqual(persisted["raw_payload_sha256"], expected_hash)
                self.assertEqual(persisted["received_at"], received)
                self.assertEqual(persisted["event_timestamp"], "2026-12-13T07:00:00Z")
                self.assertEqual(persisted["connection_epoch"], "lab-persisted-connection")
                self.assertEqual(persisted["receive_ordinal"], 1)

                result = self.make_guard().observe(raw.encode("utf-8"))
                self.assertEqual(result.status, "OPAQUE_RETAINED")
                self.assertEqual(result.raw_payload, raw.encode("utf-8"))
                self.assertEqual(result.raw_payload_sha256, persisted["raw_payload_sha256"])
                self.assertFalse(result.sequence_value_used)
                self.assertFalse(result.execution_allowed)

    def test_blocked_guard_result_marks_supervisor_interrupted(self):
        result = self.make_guard().observe(b"")
        self.assertEqual(result.status, "BLOCKED")
        self.assertFalse(result.execution_allowed)
        with tempfile.TemporaryDirectory() as temp:
            supervisor = self.make_supervisor(Path(temp) / "ledger")
            supervisor.start()
            supervisor.heartbeat(healthy=False, reason_code="GUARD_BLOCKED_RAW_PAYLOAD")
            supervisor.stop("LAB_TEST_COMPLETE")
            report = supervisor.continuity_report(required_seconds=1, max_heartbeat_gap_seconds=2)
            self.assertFalse(report["proven"])
            self.assertEqual(report["reason"], "INTERRUPTION_RECORDED")


    def test_supervisor_rejects_symlinked_ancestor_root(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            real = base / "real"
            real.mkdir()
            alias = base / "alias"
            alias.symlink_to(real, target_is_directory=True)
            supervisor = self.make_supervisor(alias / "nested")
            with self.assertRaisesRegex(SupervisorError, "STORAGE_ROOT_COMPONENT_INVALID"):
                supervisor.start()
            self.assertFalse((real / "nested").exists())
            supervisor.close()

    def test_supervisor_rejects_journal_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "ledger"
            root.mkdir(mode=0o700)
            target = base / "outside.jsonl"
            target.write_text("external-data\\n", encoding="utf-8")
            (root / "supervisor_events.jsonl").symlink_to(target)
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            before = target.read_bytes()
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_OPEN_FAILED"):
                supervisor._read_verified()
            self.assertEqual(target.read_bytes(), before)
            supervisor.close()

    def test_supervisor_rejects_hard_link_journal(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "ledger"
            root.mkdir(mode=0o700)
            target = base / "outside.jsonl"
            target.write_text("external-data\\n", encoding="utf-8")
            (root / "supervisor_events.jsonl").hardlink_to(target)
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            before = target.read_bytes()
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_FILE_INVALID"):
                supervisor._read_verified()
            self.assertEqual(target.read_bytes(), before)
            supervisor.close()

    def test_supervisor_rejects_fifo_journal_without_blocking(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            os.mkfifo(root / "supervisor_events.jsonl")
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_FILE_INVALID"):
                supervisor._read_verified()
            supervisor.close()

    def test_supervisor_rejects_oversized_journal_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            journal = root / "supervisor_events.jsonl"
            payload = b"x" * (MAX_JOURNAL_BYTES + 1)
            journal.write_bytes(payload)
            journal.chmod(0o600)
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_SIZE_LIMIT_EXCEEDED"):
                supervisor._read_verified()
            self.assertEqual(journal.read_bytes(), payload)
            supervisor.close()


    def test_supervisor_rejects_world_writable_storage_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            root.chmod(0o777)
            supervisor = self.make_supervisor(root)
            with self.assertRaisesRegex(SupervisorError, "STORAGE_ROOT_PERMISSIONS_INVALID"):
                supervisor.start()
            supervisor.close()

    def test_supervisor_rejects_world_writable_journal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            journal = root / "supervisor_events.jsonl"
            journal.write_text("", encoding="utf-8")
            journal.chmod(0o666)
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_FILE_INVALID"):
                supervisor._read_verified()
            supervisor.close()


    def test_supervisor_rejects_filesystem_root_as_storage_target(self):
        supervisor = self.make_supervisor(Path("/"))
        with self.assertRaisesRegex(SupervisorError, "STORAGE_ROOT_PATH_INVALID"):
            supervisor.start()
        supervisor.close()


    def test_supervisor_rejects_group_readable_storage_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            root.chmod(0o755)
            supervisor = self.make_supervisor(root)
            with self.assertRaisesRegex(SupervisorError, "STORAGE_ROOT_PERMISSIONS_INVALID"):
                supervisor.start()
            supervisor.close()

    def test_supervisor_rejects_group_readable_journal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            journal = root / "supervisor_events.jsonl"
            journal.write_text("", encoding="utf-8")
            journal.chmod(0o644)
            supervisor = self.make_supervisor(root)
            supervisor._root_fd = supervisor._open_root_fd(create=False)
            with self.assertRaisesRegex(SupervisorError, "JOURNAL_FILE_INVALID"):
                supervisor._read_verified()
            supervisor.close()

    def test_supervisor_rejects_group_readable_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            lock = root / "supervisor_writer.lock"
            lock.write_text("", encoding="utf-8")
            lock.chmod(0o644)
            supervisor = self.make_supervisor(root)
            with self.assertRaisesRegex(SupervisorError, "WRITER_LOCK_FILE_INVALID"):
                supervisor.start()
            supervisor.close()


    def test_supervisor_repeated_directory_name_checks_only_leaf_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp) / "ledger"
            parent.mkdir(mode=0o755)
            parent.chmod(0o755)
            root = parent / "ledger"
            root.mkdir(mode=0o700)
            supervisor = self.make_supervisor(root)
            supervisor.start()
            supervisor.stop("LAB_TEST_COMPLETE")


    def test_closed_supervisor_cannot_write_after_releasing_writer_lease(self):
        with tempfile.TemporaryDirectory() as temp:
            supervisor = self.make_supervisor(Path(temp) / "ledger")
            supervisor.start()
            supervisor.close()
            with self.assertRaisesRegex(SupervisorError, "SESSION_NOT_STARTED"):
                supervisor.heartbeat(healthy=True)


    def test_supervisor_rejects_fifo_lock_without_blocking(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "ledger"
            root.mkdir(mode=0o700)
            os.mkfifo(root / "supervisor_writer.lock")
            supervisor = self.make_supervisor(root)
            with self.assertRaisesRegex(SupervisorError, "WRITER_LOCK_FILE_INVALID"):
                supervisor.start()
            supervisor.close()


    def test_supervisor_serializes_concurrent_heartbeats(self):
        from concurrent.futures import ThreadPoolExecutor
        with tempfile.TemporaryDirectory() as temp:
            supervisor = self.make_supervisor(Path(temp) / "ledger")
            supervisor.start()
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(
                    lambda index: supervisor.heartbeat(healthy=True, reason_code=f"THREAD_{index}"),
                    range(12),
                ))
            supervisor.stop("LAB_TEST_COMPLETE")
            self.assertEqual(len(results), 12)
            events = [json.loads(line) for line in
                      (Path(temp) / "ledger" / "supervisor_events.jsonl").read_text().splitlines()]
            self.assertEqual([event["event_no"] for event in events], list(range(1, 15)))


    def test_supervisor_fails_closed_when_secure_open_is_unsupported(self):
        import forward.observation_supervisor_v1 as supervisor_module
        original = supervisor_module._NOFOLLOW
        try:
            supervisor_module._NOFOLLOW = 0
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / "ledger"
                supervisor = self.make_supervisor(root)
                with self.assertRaisesRegex(SupervisorError, "SECURE_NOFOLLOW_OPEN_UNSUPPORTED"):
                    supervisor.start()
                self.assertFalse(root.exists())
                supervisor.close()
        finally:
            supervisor_module._NOFOLLOW = original


if __name__ == "__main__":
    unittest.main()
