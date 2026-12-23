import json

import pytest

from research.historical_replay_journal_writer_v1 import (
    JournalWriterError,
    ReplayJournalWriterV1,
)
from research.historical_replay_journal_validator_v1 import validate_journal_v1


GATES = [
    {"gate_id": "DATA_READY", "gate_version": "1", "ordinal": 0},
    {"gate_id": "NEWS_VETO", "gate_version": "1", "ordinal": 1},
    {"gate_id": "RISK_GATE", "gate_version": "1", "ordinal": 2},
]


def _gate_rows(*, stop_at="DATA_READY"):
    rows = []
    stopped = False
    for gate in GATES:
        if stopped:
            rows.append({
                "gate_id": gate["gate_id"], "status": "NOT_EVALUATED",
                "reason_codes": ["UPSTREAM_STOP"], "evidence_refs": [],
                "not_evaluated_reason": "UPSTREAM_STOP",
            })
        elif gate["gate_id"] == stop_at:
            rows.append({
                "gate_id": gate["gate_id"], "status": "FAIL",
                "reason_codes": ["DATA_UNAVAILABLE"], "evidence_refs": ["sha256:fixture"],
            })
            stopped = True
        else:
            rows.append({
                "gate_id": gate["gate_id"], "status": "PASS",
                "reason_codes": [], "evidence_refs": ["sha256:fixture"],
            })
    return rows


def test_no_trade_to_closed_no_entry_is_written_and_independently_validated(tmp_path):
    path = tmp_path / "run.jsonl"
    with ReplayJournalWriterV1(
        path=path, run_id="run-no-trade-001", gate_manifest=GATES,
        clock_ms=lambda: 1_800_000_000_000,
    ) as writer:
        writer.record_candidate(
            candidate_event_id="occ:v1:abc", event_time_ms=1_800_000_000_100,
            observed_facts={"decision_candle_id": "BTC_USDT:4h:1800000000"},
            disposition="NO_TRADE", gates=_gate_rows(),
            terminal_type="CLOSED_NO_ENTRY",
            terminal_payload={"reason_codes": ["NO_SIGNAL"]},
            source_ref={"adapter_id": "sde_wave02_v2", "adapter_version": "sde_wave02_v2"},
            provenance={"source_timestamp_unit": "epoch_seconds"},
        )
        result = writer.complete(event_time_ms=1_800_000_000_200)

    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[0]["record_type"] == "RUN_STARTED"
    assert rows[-1]["record_type"] == "RUN_COMPLETED"
    assert result["valid"] is True
    assert result["candidate_count"] == 1
    assert result["entered_count"] == 0
    assert result["terminal_counts"]["CLOSED_NO_ENTRY"] == 1
    assert result["gate_record_count"] == 3
    assert validate_journal_v1(rows, run_manifest=writer.run_manifest)["valid"] is True


def test_not_evaluated_gates_are_explicit_and_reasoned(tmp_path):
    path = tmp_path / "not-evaluated.jsonl"
    writer = ReplayJournalWriterV1(
        path=path, run_id="run-gate-stop-001", gate_manifest=GATES,
        clock_ms=lambda: 1_800_000_000_000,
    )
    writer.record_candidate(
        candidate_event_id="occ:v1:gate-stop", event_time_ms=1_800_000_000_100,
        observed_facts={"direction": "LONG"}, disposition="REJECTED",
        gates=_gate_rows(stop_at="DATA_READY"), terminal_type="CLOSED_NO_ENTRY",
        terminal_payload={"reason_codes": ["DATA_UNAVAILABLE"]},
    )
    gate_rows = [r["payload"] for r in writer.records if r["record_type"] == "GATE_EVALUATED"]
    assert [r["status"] for r in gate_rows] == ["FAIL", "NOT_EVALUATED", "NOT_EVALUATED"]
    assert all(r.get("not_evaluated_reason") == "UPSTREAM_STOP" for r in gate_rows[1:])
    writer.complete(event_time_ms=1_800_000_000_200)
    writer.close()


def test_entry_lifecycle_resolves_and_counts_only_recorded_entry(tmp_path):
    path = tmp_path / "entry.jsonl"
    writer = ReplayJournalWriterV1(
        path=path, run_id="run-entry-001", gate_manifest=GATES,
        clock_ms=lambda: 1_800_000_000_000,
    )
    writer.record_candidate(
        candidate_event_id="occ:v1:entry", event_time_ms=1_800_000_000_100,
        observed_facts={"direction": "LONG"}, disposition="ENTRY_AUTHORIZED",
        gates=[
            {"gate_id": g["gate_id"], "status": "PASS",
             "reason_codes": [], "evidence_refs": ["sha256:fixture"]}
            for g in GATES
        ],
        terminal_type="EXIT_RESOLVED",
        terminal_payload={"exit_price": "102.00", "exit_reason": "TARGET"},
        entry={"entry_time_ms": 1_800_000_000_150, "record": {"entry_price": "100.00"}},
    )
    result = writer.complete(event_time_ms=1_800_000_000_300)
    assert result["entered_count"] == 1
    assert result["terminal_counts"]["EXIT_RESOLVED"] == 1
    writer.close()


def test_existing_path_is_never_overwritten(tmp_path):
    path = tmp_path / "existing.jsonl"
    path.write_text("keep-me\n")
    with pytest.raises(FileExistsError):
        ReplayJournalWriterV1(path=path, run_id="run-1", gate_manifest=GATES)
    assert path.read_text() == "keep-me\n"


def test_incomplete_candidate_prevents_run_completion(tmp_path):
    path = tmp_path / "incomplete.jsonl"
    writer = ReplayJournalWriterV1(
        path=path, run_id="run-incomplete", gate_manifest=GATES,
        clock_ms=lambda: 1_800_000_000_000,
    )
    writer._append_record(
        "CANDIDATE_OBSERVED", event_time_ms=1_800_000_000_100,
        candidate_event_id="occ:v1:unfinished",
        payload={"observed_facts": {"direction": "LONG"}},
        identity_refs={
            "identity_status": "UNRESOLVED",
            "market_structure_id": None, "structural_opportunity_id": None,
        },
    )
    with pytest.raises(Exception):
        writer.complete(event_time_ms=1_800_000_000_200)
    assert not any(r["record_type"] == "RUN_COMPLETED" for r in writer.records)
    writer.close()


def test_partial_structural_identity_is_rejected_before_candidate_write(tmp_path):
    writer = ReplayJournalWriterV1(
        path=tmp_path / "partial-id.jsonl", run_id="run-partial", gate_manifest=GATES,
    )
    with pytest.raises(JournalWriterError, match="PARTIAL_ID_FORBIDDEN"):
        writer.record_candidate(
            candidate_event_id="occ:v1:partial", event_time_ms=1_800_000_000_100,
            observed_facts={"direction": "LONG"}, disposition="NO_TRADE",
            gates=_gate_rows(), terminal_type="CLOSED_NO_ENTRY",
            terminal_payload={"reason_codes": ["NO_SIGNAL"]},
            identity_refs={
                "identity_status": "UNRESOLVED",
                "market_structure_id": "partial-market-id",
                "structural_opportunity_id": None,
            },
        )
    writer.close()
