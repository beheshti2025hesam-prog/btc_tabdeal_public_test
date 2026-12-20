import hashlib
import json
import pytest
from forward.sequence_integrity_v1 import SequenceIntegrityV1
from forward.sequence_integrity_diagnostic_journal_v1 import SequenceIntegrityDiagnosticJournalV1

def test_equal_sequence_different_payloads_are_both_accepted():
    guard = SequenceIntegrityV1()
    assert guard.observe({"sequence": 41627925358, "symbol": "BTC_USDT", "price": "100"}).status == "ACCEPTED"
    assert guard.observe({"sequence": 41627925358, "symbol": "BTC_USDT", "price": "101"}).status == "ACCEPTED"

def test_sequence_regression_is_not_a_stream_anomaly():
    guard = SequenceIntegrityV1()
    assert guard.observe({"sequence": 200}).status == "ACCEPTED"
    assert guard.observe({"sequence": 100}).status == "ACCEPTED"

def test_diagnostic_journal_hash_chain_and_fail_closed_corruption(tmp_path):
    path = tmp_path / "diagnostics.jsonl"
    journal = SequenceIntegrityDiagnosticJournalV1(path)
    event = {"status": "OBSERVATION", "reason": "OPAQUE_SEQUENCE_METADATA"}
    first = journal.append_blocked_run(run_id="OBS-1", observed_at_utc="2026-10-09T17:00:00+00:00", reason="TEST", diagnostics=[event])
    second = journal.append_blocked_run(run_id="OBS-2", observed_at_utc="2026-10-09T17:01:00+00:00", reason="TEST", diagnostics=[event])
    assert first is not None and second is not None
    assert second["previous_record_sha256"] == first["record_sha256"]
    payload = json.loads(path.read_text(encoding="utf-8").splitlines()[1])
    digest = payload.pop("record_sha256")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == digest
    path.write_text(path.read_text(encoding="utf-8") + "{broken}\\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="invalid JSON"):
        journal.append_blocked_run(run_id="OBS-3", observed_at_utc="2026-10-09T17:02:00+00:00", reason="TEST", diagnostics=[event])

def test_state_bound_is_independent_of_sequence_value():
    guard = SequenceIntegrityV1(max_records=1)
    assert guard.observe({"sequence": 999}).status == "ACCEPTED"
    event = guard.observe({"sequence": 1})
    assert event.status == "REJECT_STREAM"
    assert event.reason == "OBSERVATION_STATE_BOUND_EXCEEDED"
