import json
from pathlib import Path

import pytest

from research.historical_hypothesis_replay_v1 import _event_chain, canonical_sha256, verify_event_chain
from forward.sde_blackbox_experience_bridge_v1 import (
    append_sde_replay_experiences,
    preview_sde_replay_experiences,
    summarize_persisted_sde_research_memory,
)


def _replay_fixture(root: Path):
    run_id = "HES-REPLAY-TEST-001"
    events = _event_chain([
        {"event_type": "NO_TRADE", "event_time": 1640995200,
         "reason_code": "REGIME_NOT_MATCHED", "market_regime": "RANGE"},
        {"event_type": "RESOLVED", "event_time": 1641009600,
         "direction": "LONG", "market_regime": "BULL", "gross_r": 1.2},
    ], run_id)
    count, chain_sha = verify_event_chain(events)
    report = {
        "schema": "hes_historical_replay_v1",
        "run_id": run_id,
        "hypothesis_id": "SDE-TEST-001",
        "hypothesis_sha256": "a" * 64,
        "dataset_manifest_sha256": "b" * 64,
        "adapter_id": "sde_wave02_v2",
        "event_count": count,
        "events_sha256": chain_sha,
        "costs_verified": False,
        "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
        "performance_eligible": False,
        "rows_2025_read": False,
        "execution_enabled": False,
        "orders_placed": False,
        "paper_activation": False,
        "risk_gate_bypass": False,
        "decision_authority": False,
        "mother_decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "training_eligible": False,
    }
    report["report_sha256"] = canonical_sha256(report)
    report_path = root / "evidence/replay/test.report.json"
    ledger_path = root / "evidence/replay/test.events.jsonl"
    report_path.parent.mkdir(parents=True)
    report_path.write_text(json.dumps(report), encoding="utf-8")
    ledger_path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in events), encoding="utf-8")
    return "evidence/replay/test.report.json", "evidence/replay/test.events.jsonl"


def test_replay_preview_maps_every_event_to_reference_only_memory(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    events, summary = preview_sde_replay_experiences(tmp_path, report, ledger)
    assert summary["event_count"] == 2
    assert summary["experience_count"] == 2
    assert summary["event_type_counts"] == {"NO_TRADE": 1, "RESOLVED": 1}
    assert [row["regime"] for row in events] == ["RANGE", "BULLISH"]
    assert all(row["experience_type"] == "FAMILY_RESEARCH" for row in events)
    assert all(row["training_eligible"] is False for row in events)
    assert all(row["provenance_complete"] is False for row in events)
    assert all(row["costs_verified"] is False and row["net_r"] is None for row in events)


def test_replay_append_is_explicit_idempotent_and_non_promoting(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    memory = "data/forward/blackbox_experience_memory_v1.jsonl"
    with pytest.raises(ValueError, match="EXPLICIT_RESEARCH_ONLY_CONFIRMATION_REQUIRED"):
        append_sde_replay_experiences(tmp_path, report, ledger, memory)
    first = append_sde_replay_experiences(
        tmp_path, report, ledger, memory, confirm_research_only=True
    )
    second = append_sde_replay_experiences(
        tmp_path, report, ledger, memory, confirm_research_only=True
    )
    assert first["append_result"] == {"appended": 2, "exact_replays": 0}
    assert second["append_result"] == {"appended": 0, "exact_replays": 2}
    rows = [json.loads(line) for line in (tmp_path / memory).read_text().splitlines()]
    assert len(rows) == 2
    assert all(row["training_eligible"] is False for row in rows)
    assert all(row["experience_type"] == "FAMILY_RESEARCH" for row in rows)
    assert all(row["research_origin"] == "SDE_SHARED_REPLAY" for row in rows)
    audit = summarize_persisted_sde_research_memory(tmp_path)
    assert audit["shared_replay_events"] == 2
    assert audit["shared_replay_runs"] == 1
    assert audit["training_eligible"] == 0


def test_replay_preview_rejects_hash_chain_tampering(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    path = tmp_path / ledger
    rows = path.read_text().splitlines()
    altered = json.loads(rows[0])
    altered["reason_code"] = "ALTERED"
    rows[0] = json.dumps(altered, sort_keys=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="REPLAY_LEDGER_EVENT_HASH_MISMATCH|REPLAY_LEDGER_CHAIN_BROKEN"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_2025_event(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    path = tmp_path / ledger
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    events = _event_chain([
        {"event_type": "NO_TRADE", "event_time": 1735689600,
         "reason_code": "OUT_OF_SCOPE", "market_regime": "BULL"}
    ], "HES-REPLAY-TEST-001")
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in events), encoding="utf-8")
    data = json.loads((tmp_path / report).read_text())
    data["event_count"], data["events_sha256"] = verify_event_chain(events)
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_EVENT_TIME_OUTSIDE_AUTHORIZED_2021_2024"):
        preview_sde_replay_experiences(tmp_path, report, ledger)
