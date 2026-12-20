import base64
import hashlib
import json
import pytest
from forward.raw_trade_message_journal_v1 import RawTradeMessageJournalV1

def event(raw=b"same-message", sequence=10):
    return {"raw_payload_b64": base64.b64encode(raw).decode("ascii"),
            "raw_frame_sha256": hashlib.sha256(raw).hexdigest(),
            "sequence": sequence, "received_at_utc": "2026-12-20T12:00:00+00:00"}

def test_identical_payloads_are_appended_as_distinct_observations(tmp_path):
    journal = RawTradeMessageJournalV1(tmp_path / "raw.jsonl")
    first = journal.append(event())
    second = journal.append(event())
    assert first["record_sha256"] != second["record_sha256"]
    rows = [json.loads(line) for line in (tmp_path / "raw.jsonl").read_text().splitlines()]
    assert len(rows) == 2
    assert rows[0]["event"]["raw_frame_sha256"] == rows[1]["event"]["raw_frame_sha256"]

def test_sequence_values_do_not_deduplicate_or_order(tmp_path):
    journal = RawTradeMessageJournalV1(tmp_path / "raw.jsonl")
    journal.append(event(b"one", sequence=100))
    journal.append(event(b"two", sequence=10))
    rows = [json.loads(line) for line in (tmp_path / "raw.jsonl").read_text().splitlines()]
    assert [row["event"]["sequence"] for row in rows] == [100, 10]

def test_raw_payload_digest_mismatch_rejected(tmp_path):
    journal = RawTradeMessageJournalV1(tmp_path / "raw.jsonl")
    item = event()
    item["raw_frame_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        journal.append(item)

def test_hash_chain_corruption_blocks_future_append(tmp_path):
    path = tmp_path / "raw.jsonl"
    journal = RawTradeMessageJournalV1(path)
    journal.append(event())
    path.write_text(path.read_text() + "{broken}\\n")
    with pytest.raises(RuntimeError, match="invalid JSON"):
        journal.append(event(b"next"))

def test_connection_discontinuity_is_explicit_and_hash_chained(tmp_path):
    path = tmp_path / "raw.jsonl"
    journal = RawTradeMessageJournalV1(path)
    marker = journal.append({"event_type": "CONNECTION_DISCONTINUITY",
        "exact_replay_guaranteed": False, "rest_reconciliation": "APPROXIMATE_REQUIRED"})
    assert marker["event"]["event_type"] == "CONNECTION_DISCONTINUITY"
    assert marker["previous_record_sha256"] == "0" * 64

def test_payload_size_bound(tmp_path):
    journal = RawTradeMessageJournalV1(tmp_path / "raw.jsonl", max_payload_bytes=3)
    with pytest.raises(ValueError, match="size outside bounds"):
        journal.append(event(b"four"))
