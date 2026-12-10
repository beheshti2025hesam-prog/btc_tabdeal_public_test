import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from forward.sequence_semantics_guard_v1 import SequenceGuardError, SequenceSemanticsGuardV1
from forward.sequence_semantics_v1 import SequenceSemanticsRegistryV1

RECORD_ID = "tabdeal_fapi_broadcast_trade_sequence_v1"
SCOPE = {
    "venue": "tabdeal", "product": "fapi_margin",
    "endpoint": "wss://api1.tabdeal.org/special_margin/broadcast/",
    "channel": "raw_text_symbol_subscription", "symbol": "BTC_USDT",
    "connection_id": "conn-1", "session_id": "session-1",
}


def make_guard(registry=None, **kwargs):
    registry = registry or SequenceSemanticsRegistryV1.load_default()
    record_id = kwargs.pop("record_id", RECORD_ID)
    record = registry.inspect(record_id)
    return SequenceSemanticsGuardV1(
        registry,
        record_id=record_id,
        expected_key=kwargs.pop("expected_key", record["key"]),
        scope_context=kwargs.pop("scope_context", SCOPE),
        **kwargs,
    )


class SequenceSemanticsGuardTests(unittest.TestCase):
    def test_tabdeal_repeated_opaque_sequence_different_payloads_are_retained(self):
        guard = make_guard()
        first = json.dumps({"trade": {"sequence": 77, "price": "100", "amount": "1"}}).encode()
        second = json.dumps({"trade": {"sequence": 77, "price": "101", "amount": "2"}}).encode()
        a, b = guard.observe(first), guard.observe(second)
        self.assertEqual((a.status, b.status), ("OPAQUE_RETAINED", "OPAQUE_RETAINED"))
        self.assertFalse(a.sequence_value_used or b.sequence_value_used)
        self.assertEqual(a.action, "NO_TRADE_ONLY")
        self.assertFalse(a.execution_allowed)
        self.assertEqual(a.raw_payload, first)
        self.assertEqual(b.raw_payload, second)

    def test_numeric_gap_is_never_inferred_for_unknown_semantics(self):
        guard = make_guard()
        for seq in (10, 1000, 3, 10**30):
            result = guard.observe(json.dumps({"trade": {"sequence": seq}}).encode())
            self.assertEqual(result.status, "OPAQUE_RETAINED")
            self.assertFalse(result.sequence_value_used)

    def test_exact_repeated_payload_is_not_suppressed_without_registry_capability(self):
        registry = SequenceSemanticsRegistryV1.load_default()
        record = registry.inspect(RECORD_ID)
        self.assertEqual(record["status"], "UNKNOWN")
        self.assertFalse(record["capabilities"]["exact_payload_replay_only"])
        guard = make_guard(registry)
        payload = b'{"trade":{"sequence":1,"price":"1"}}'
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")

    def test_unknown_guard_does_not_decode_malformed_or_non_json_payload(self):
        guard = make_guard()
        raw = b"not-json-but-valid-raw-bytes"
        result = guard.observe(raw)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertEqual(result.raw_payload, raw)
        self.assertFalse(result.sequence_value_used)

    def test_empty_or_non_bytes_payload_fails_closed(self):
        guard = make_guard()
        self.assertEqual(guard.observe(b"").reason, "RAW_PAYLOAD_BYTES_REQUIRED")
        self.assertEqual(guard.observe("{}").reason, "RAW_PAYLOAD_BYTES_REQUIRED")

    def test_scope_context_requires_every_exact_scope_field(self):
        incomplete = dict(SCOPE)
        del incomplete["session_id"]
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_SCOPE_FIELD_REQUIRED:session_id"):
            make_guard(scope_context=incomplete)

    def test_contract_scope_context_must_match_registry_key(self):
        wrong_scope = dict(SCOPE, venue="other")
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_CONTRACT_SCOPE_CONTEXT_MISMATCH:venue"):
            make_guard(scope_context=wrong_scope)

    def test_wrong_contract_key_is_rejected_at_construction(self):
        registry = SequenceSemanticsRegistryV1.load_default()
        wrong_key = dict(registry.inspect(RECORD_ID)["key"], product="spot")
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_REGISTRY_SCOPE_MISMATCH"):
            make_guard(registry, expected_key=wrong_key)

    def test_self_hashed_but_unpinned_registry_cannot_grant_capabilities(self):
        default_path = Path(__file__).resolve().parents[1] / "forward" / "sequence_semantics_registry_v1.json"
        payload = json.loads(default_path.read_text(encoding="utf-8"))
        payload["untrusted_test_marker"] = "modified"
        altered = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "registry.json"
            path.write_bytes(altered)
            registry = SequenceSemanticsRegistryV1.load(
                path, expected_sha256=hashlib.sha256(altered).hexdigest()
            )
            with self.assertRaisesRegex(SequenceGuardError, "GUARD_REGISTRY_HASH_NOT_PINNED"):
                make_guard(registry)

    def test_noncanonical_registry_cannot_forge_capabilities(self):
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_CANONICAL_REGISTRY_REQUIRED"):
            SequenceSemanticsGuardV1(
                object(), record_id=RECORD_ID,
                expected_key={}, scope_context=SCOPE,
            )

    def test_reconnect_starts_new_epoch_without_cross_session_comparison(self):
        guard = make_guard()
        payload = b'{"trade":{"sequence":4}}'
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")
        new_scope = dict(SCOPE, connection_id="conn-2", session_id="session-2")
        guard.reset_for_reconnect(new_scope_context=new_scope)
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")

    def test_reconnect_cannot_change_symbol_or_product(self):
        guard = make_guard()
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_RECONNECT_SCOPE_NOT_NEW_EPOCH"):
            guard.reset_for_reconnect(
                new_scope_context=dict(SCOPE, symbol="ETH_USDT", session_id="session-2")
            )

    def test_payload_byte_bound_fails_closed(self):
        guard = make_guard(max_payload_bytes=4)
        result = guard.observe(b"12345")
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.reason, "GUARD_PAYLOAD_SIZE_EXCEEDED")
        self.assertEqual(result.raw_payload_sha256, hashlib.sha256(b"12345").hexdigest())

    def test_state_bound_fails_closed(self):
        guard = make_guard(max_records=1)
        self.assertEqual(guard.observe(b"one").status, "OPAQUE_RETAINED")
        result = guard.observe(b"two")
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.reason, "GUARD_STATE_BOUND_EXCEEDED")

    def test_unknown_contract_does_not_parse_or_promote_payload_scope(self):
        guard = make_guard()
        payload = json.dumps({"venue": "other", "trade": {"sequence": 10}}).encode()
        result = guard.observe(payload)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertFalse(result.sequence_value_used)

    def test_digest_is_sha256_of_exact_raw_bytes(self):
        payload = b'{"trade":{"sequence":9}}'
        result = make_guard().observe(payload)
        self.assertEqual(result.raw_payload_sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(result.raw_payload, payload)

    def test_real_tabdeal_registry_keeps_sequence_opaque(self):
        registry = SequenceSemanticsRegistryV1.load_default()
        record = registry.inspect(RECORD_ID)
        guard = SequenceSemanticsGuardV1(
            registry, record_id=RECORD_ID, expected_key=record["key"],
            scope_context=SCOPE,
        )
        payload = b'{"trade":{"sequence":42,"price":"100"}}'
        result = guard.observe(payload)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertFalse(result.sequence_value_used)
        self.assertEqual(result.action, "NO_TRADE_ONLY")


if __name__ == "__main__":
    unittest.main()
