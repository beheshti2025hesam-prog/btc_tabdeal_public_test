import hashlib
import json
import unittest

from forward.sequence_semantics_guard_v1 import SequenceGuardError, SequenceSemanticsGuardV1


KEY = {
    "venue": "tabdeal",
    "product": "fapi_margin",
    "endpoint": "wss://api1.tabdeal.org/special_margin/broadcast/",
    "channel": "raw_text_symbol_subscription",
    "message_type": "trade_envelope",
    "field_path": "trade.sequence",
    "protocol_version": "unknown",
}
SCOPE = {
    "venue": "tabdeal", "product": "fapi_margin",
    "endpoint": "wss://api1.tabdeal.org/special_margin/broadcast/",
    "channel": "raw_text_symbol_subscription", "symbol": "BTC_USDT",
    "connection_id": "conn-1", "session_id": "session-1",
}


class FakeCapabilities:
    def __init__(self, *, exact_replay=False, semantic_class="OPAQUE_METADATA"):
        self.verified = True
        self.exact_payload_replay_only = exact_replay
        self.semantic_class = semantic_class
        self.supports_scalar_sequence_integrity = False


class FakeRegistry:
    def __init__(self, *, status="UNKNOWN", exact_replay=False, semantic_class="OPAQUE_METADATA"):
        self.record = {
            "record_id": "tabdeal_fapi_broadcast_trade_sequence_v1",
            "key": dict(KEY),
            "scope": ["venue", "product", "endpoint", "channel", "symbol", "connection_id", "session_id"],
            "semantic_class": semantic_class,
            "status": status,
            "capabilities": {"exact_payload_replay_only": exact_replay},
        }

    def inspect(self, record_id):
        if record_id != self.record["record_id"]:
            raise KeyError(record_id)
        return self.record

    def resolve(self, record_id, *, expected_key):
        if self.record["status"] != "VERIFIED" or self.record["key"] != expected_key:
            raise ValueError("test fixture has no verified capability")
        return FakeCapabilities(
            exact_replay=self.record["capabilities"]["exact_payload_replay_only"],
            semantic_class=self.record["semantic_class"],
        )


def make_guard(registry=None, **kwargs):
    return SequenceSemanticsGuardV1(
        registry or FakeRegistry(),
        record_id="tabdeal_fapi_broadcast_trade_sequence_v1",
        expected_key=KEY,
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

    def test_numeric_gap_is_never_inferred_for_unknown_semantics(self):
        guard = make_guard()
        for seq in (10, 1000, 3, 10**30):
            result = guard.observe(json.dumps({"trade": {"sequence": seq}}).encode())
            self.assertEqual(result.status, "OPAQUE_RETAINED")
            self.assertFalse(result.sequence_value_used)

    def test_unverified_registry_flag_cannot_enable_exact_payload_dedup(self):
        # Even a malformed/unreviewed record that sets the flag cannot grant
        # authority; the canonical resolver must issue a fresh capability.
        guard = make_guard(FakeRegistry(status="UNKNOWN", exact_replay=True))
        payload = b'{"trade":{"sequence":1,"price":"1"}}'
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")
        self.assertEqual(guard.observe(payload).status, "OPAQUE_RETAINED")

    def test_unknown_guard_does_not_decode_malformed_or_non_json_payload(self):
        guard = make_guard()
        raw = b'not-json-but-valid-raw-bytes'
        result = guard.observe(raw)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertEqual(result.raw_payload, raw)
        self.assertFalse(result.sequence_value_used)

    def test_empty_or_non_bytes_payload_fails_closed(self):
        guard = make_guard()
        self.assertEqual(guard.observe(b"").reason, "RAW_PAYLOAD_BYTES_REQUIRED")
        self.assertEqual(guard.observe("{}" ).reason, "RAW_PAYLOAD_BYTES_REQUIRED")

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
        registry = FakeRegistry()
        registry.record["key"]["product"] = "spot"
        with self.assertRaisesRegex(SequenceGuardError, "GUARD_REGISTRY_SCOPE_MISMATCH"):
            make_guard(registry)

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
            guard.reset_for_reconnect(new_scope_context=dict(SCOPE, symbol="ETH_USDT", session_id="session-2"))

    def test_payload_byte_bound_fails_closed(self):
        guard = make_guard(max_payload_bytes=4)
        result = guard.observe(b"12345")
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.reason, "GUARD_PAYLOAD_SIZE_EXCEEDED")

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
        # Unknown semantics stay opaque; message-envelope scope validation is
        # the adapter's responsibility and cannot be fabricated by this guard.
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertFalse(result.sequence_value_used)

    def test_digest_is_sha256_of_exact_raw_bytes(self):
        payload = b'{"trade":{"sequence":9}}'
        result = make_guard().observe(payload)
        self.assertEqual(result.raw_payload_sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(result.raw_payload, payload)

    def test_real_tabdeal_registry_keeps_sequence_opaque(self):
        from pathlib import Path
        from forward.sequence_semantics_v1 import SequenceSemanticsRegistryV1
        registry_path = Path(__file__).resolve().parents[1] / "forward" / "sequence_semantics_registry_v1.json"
        registry_bytes = registry_path.read_bytes()
        registry = SequenceSemanticsRegistryV1.load(
            registry_path, expected_sha256=hashlib.sha256(registry_bytes).hexdigest()
        )
        record_id = "tabdeal_fapi_broadcast_trade_sequence_v1"
        record = registry.inspect(record_id)
        guard = SequenceSemanticsGuardV1(
            registry, record_id=record_id, expected_key=record["key"],
            scope_context=SCOPE,
        )
        payload = b'{"trade":{"sequence":42,"price":"100"}}'
        result = guard.observe(payload)
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertFalse(result.sequence_value_used)
        self.assertEqual(result.action, "NO_TRADE_ONLY")

    def test_unsupported_verified_record_does_not_gain_scalar_sequence_authority(self):
        guard = make_guard(FakeRegistry(status="VERIFIED", semantic_class="BOOK_UPDATE_RANGE"))
        result = guard.observe(b'{"U":1,"u":2}')
        self.assertEqual(result.status, "OPAQUE_RETAINED")
        self.assertFalse(result.sequence_value_used)


if __name__ == "__main__":
    unittest.main()
