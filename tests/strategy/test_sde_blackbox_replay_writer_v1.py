import json
from pathlib import Path

import pytest

from research.historical_hypothesis_replay_v1 import (
    SDE_EVALUATION_SELECTION_POLICY_V1, _event_chain, canonical_sha256, verify_event_chain,
)
from forward.sde_blackbox_experience_bridge_v1 import (
    append_sde_replay_experiences,
    preview_sde_replay_experiences,
    summarize_persisted_sde_research_memory,
)


def _replay_fixture(root: Path, *, adapter_id="sde_wave02_v2", timeframe="4h", timeframe_seconds=14_400):
    identity = {
        "venue": "gateio_public_spot", "market": "SPOT", "symbol": "BTC_USDT",
        "timeframe": timeframe, "timeframe_seconds": timeframe_seconds,
    }
    splits = [{
        "split_id": "dev", "start_open_time": 1_609_459_200,
        "end_open_time_exclusive": 1_735_689_600,
        "role": "DEVELOPMENT", "purge_seconds": 0,
    }]
    evaluation_policy = (
        SDE_EVALUATION_SELECTION_POLICY_V1 if adapter_id == "sde_wave02_v2"
        else {"selection_mode": "ADAPTER_DEFINED_V1"}
    )
    run_material = {
        "schema": "hes_historical_replay_v1",
        "hypothesis_sha256": "a" * 64,
        "dataset_manifest_sha256": "b" * 64,
        "dataset_identity": identity,
        "splits": splits,
        "adapter_id": adapter_id,
        "split_exit_close_policy": "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1",
        "evaluation_selection_policy": evaluation_policy,
    }
    run_id = "HES-REPLAY-" + canonical_sha256(run_material)[:24]
    events = _event_chain([
        {"event_type": "NO_TRADE", "event_time": 1640995200,
         "reason_code": "REGIME_NOT_MATCHED", "market_regime": "RANGE", "split_id": "dev"},
        {"event_type": "RESOLVED", "event_time": 1641009600,
         "direction": "LONG", "market_regime": "BULL", "gross_r": 1.2, "split_id": "dev"},
    ], run_id)
    count, chain_sha = verify_event_chain(events)
    report = {
        **run_material,
        "run_id": run_id,
        "hypothesis_id": "SDE-TEST-001",
        "event_count": count,
        "events_sha256": chain_sha,
        "costs_verified": False,
        "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
        "performance_eligible": False,
        "rows_2025_read": False,
        "research_only": True,
        "candidate_generation_authorized": False,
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

    assert events[0]["gate_decision"] == "NO_TRADE"
    assert events[0]["research_event_type"] == "NO_TRADE"
    assert events[0]["research_adapter_id"] == "sde_wave02_v2"
    assert events[0]["research_split"] == "DEVELOPMENT"
    assert events[0]["research_split_id"] == "dev"
    assert events[0]["research_eligible"] is False
    assert events[0]["decision_authority"] is False
    assert events[0]["research_dataset_identity"]["timeframe_seconds"] == 14_400


@pytest.mark.parametrize(("timeframe", "seconds"), [("15m", 900), ("1h", 3600), ("4h", 14_400)])
def test_range_replay_preview_accepts_supported_timeframes_and_preserves_identity(tmp_path, timeframe, seconds):
    report, ledger = _replay_fixture(
        tmp_path, adapter_id="blackbox_range_v2",
        timeframe=timeframe, timeframe_seconds=seconds,
    )
    events, summary = preview_sde_replay_experiences(tmp_path, report, ledger)
    assert summary["adapter_id"] == "blackbox_range_v2"
    assert summary["dataset_identity"]["timeframe"] == timeframe
    assert all(row["research_dataset_identity"]["timeframe_seconds"] == seconds for row in events)
    assert all(row["research_origin"] == "SDE_SHARED_REPLAY" for row in events)


def test_replay_preview_rejects_tabdeal_broadcast_dataset_identity(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    data = json.loads((tmp_path / report).read_text())
    data["dataset_identity"]["venue"] = "tabdeal"
    run_material_keys = (
        "schema", "hypothesis_sha256", "dataset_manifest_sha256", "dataset_identity",
        "splits", "adapter_id", "split_exit_close_policy", "evaluation_selection_policy",
    )
    run_material = {key: data[key] for key in run_material_keys}
    data["run_id"] = "HES-REPLAY-" + canonical_sha256(run_material)[:24]
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_DATASET_IDENTITY_INVALID"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_timeframe_seconds_mismatch(tmp_path):
    report, ledger = _replay_fixture(
        tmp_path, adapter_id="blackbox_range_v2", timeframe="15m", timeframe_seconds=3600,
    )
    with pytest.raises(ValueError, match="SDE_REPLAY_DATASET_IDENTITY_INVALID"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_unknown_adapter(tmp_path):
    report, ledger = _replay_fixture(tmp_path, adapter_id="untrusted_adapter")
    with pytest.raises(ValueError, match="SDE_REPLAY_ADAPTER_NOT_ALLOWLISTED"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_dataset_identity_rebinding_without_new_run_id(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    data = json.loads((tmp_path / report).read_text())
    data["dataset_identity"]["venue"] = "gateio"
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_RUN_ID_DATASET_BINDING_MISMATCH"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_authority_escalation(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    data = json.loads((tmp_path / report).read_text())
    data["risk_gate_bypass"] = True
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_AUTHORITY_FLAGS_INVALID"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_validation_split_role(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    data = json.loads((tmp_path / report).read_text())
    data["splits"][0]["role"] = "VALIDATION"
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_SPLIT_OUTSIDE_AUTHORIZED_2021_2024"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_split_touching_2025(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    data = json.loads((tmp_path / report).read_text())
    data["splits"][0]["end_open_time_exclusive"] = 1_735_689_601
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_SPLIT_OUTSIDE_AUTHORIZED_2021_2024"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


def test_replay_preview_rejects_event_without_authorized_split(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    events = _event_chain([{
        "event_type": "NO_TRADE", "event_time": 1640995200,
        "reason_code": "REGIME_NOT_MATCHED", "market_regime": "RANGE",
        "split_id": "unknown",
    }], json.loads((tmp_path / report).read_text())["run_id"])
    (tmp_path / ledger).write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in events), encoding="utf-8"
    )
    data = json.loads((tmp_path / report).read_text())
    data["event_count"], data["events_sha256"] = verify_event_chain(events)
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_EVENT_SPLIT_NOT_AUTHORIZED"):
        preview_sde_replay_experiences(tmp_path, report, ledger)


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


def test_persisted_audit_rejects_authority_escalation(tmp_path):
    report, ledger = _replay_fixture(tmp_path)
    memory = "data/forward/blackbox_experience_memory_v1.jsonl"
    append_sde_replay_experiences(
        tmp_path, report, ledger, memory, confirm_research_only=True
    )
    path = tmp_path / memory
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["decision_authority"] = True
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_SHARED_MEMORY_AUTHORITY_OR_ELIGIBILITY_ESCALATION"):
        summarize_persisted_sde_research_memory(tmp_path)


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
         "reason_code": "OUT_OF_SCOPE", "market_regime": "BULL", "split_id": "dev"}
    ], json.loads((tmp_path / report).read_text())["run_id"])
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in events), encoding="utf-8")
    data = json.loads((tmp_path / report).read_text())
    data["event_count"], data["events_sha256"] = verify_event_chain(events)
    data.pop("report_sha256")
    data["report_sha256"] = canonical_sha256(data)
    (tmp_path / report).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="SDE_REPLAY_EVENT_TIME_OUTSIDE_AUTHORIZED_2021_2024"):
        preview_sde_replay_experiences(tmp_path, report, ledger)
