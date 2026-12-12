from __future__ import annotations

import json

from scripts import run_no_trade_decision_audit_v1 as audit


def test_no_trade_audit_reads_sealed_jsonl_segments(tmp_path, monkeypatch):
    journal = tmp_path / "trade_journal_v2.jsonl"
    journal.write_text("", encoding="utf-8")
    (tmp_path / "trade_journal_v2.jsonl.segments").mkdir()

    expected = [{
        "event_id": "hes-mother-segment-test",
        "observed_at": "2026-12-12T00:00:00+00:00",
        "decision": "NO_TRADE",
        "execution_enabled": False,
        "orders_placed": False,
    }]
    calls = []

    def read_verified(path, **kwargs):
        calls.append(("read", path))
        return expected

    def logical_hash(path):
        calls.append(("hash", path))
        return "a" * 64

    monkeypatch.setattr(audit, "read_jsonl_records", read_verified)
    monkeypatch.setattr(audit, "logical_sha256", logical_hash)

    assert audit.read_jsonl(journal) == expected
    assert audit.sha(journal) == "a" * 64
    assert [kind for kind, _ in calls] == ["read", "hash"]


def test_no_trade_audit_keeps_missing_optional_jsonl_empty(tmp_path, monkeypatch):
    missing = tmp_path / "optional.jsonl"
    assert audit.read_jsonl(missing) == []
    assert audit.sha(missing) is None
