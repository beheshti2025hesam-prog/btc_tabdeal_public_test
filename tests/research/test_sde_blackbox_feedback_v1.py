from __future__ import annotations

import json
from pathlib import Path

import pytest

from forward.blackbox_experience_memory_v1 import (
    append_hypothesis_events,
    build_hypothesis_event,
    read_jsonl_records,
)
from research.sde_strategy_research_cycle_v1 import HashChainQueue, freeze_intake
from research.sde_blackbox_feedback_v1 import (
    append_sde_research_reference,
    discover_sde_retest_hypotheses,
    ingest_blackbox_hypotheses,
    canonical_sha256,
)


def _discovery(source_hashes=None):
    return build_hypothesis_event(
        hypothesis_id="HES-BBX-MOTIF-TEST-01",
        family_id="blackbox_feature_motif",
        statement="Test a descriptive range motif on independent chronological data.",
        discovery_window={"start": "2021-01-01T00:00:00+00:00", "end": "2023-12-31T00:00:00+00:00"},
        source_hashes=source_hashes or {"range_feature_snapshots": "a" * 64},
        feature_definition={
            "regime": "RANGE",
            "feature": "choppiness_14",
            "bucket": "Q1",
            "quantile_cutoffs_frozen_on_discovery_window": [30.0, 45.0, 60.0],
            "discovery_only": True,
        },
        null_hypothesis="No improvement over the frozen baseline.",
        alternative_hypothesis="Improvement on independent chronological OOS.",
        primary_metric="oos_mean_net_r_minus_baseline",
        falsification_rule="Reject only on statistically significant underperformance.",
        multiple_testing_family="blackbox-feature-motif-v1",
    )


def test_blackbox_discovery_is_frozen_enqueued_and_preregistered(tmp_path):
    ledger = tmp_path / "blackbox_hypothesis_events_v1.jsonl"
    queue = HashChainQueue(tmp_path / "sde_queue.jsonl", minimum_free_bytes=0)
    discovery = _discovery()
    append_hypothesis_events(ledger, [discovery])

    result = ingest_blackbox_hypotheses(
        queue, ledger, confirm_research_only=True,
    )

    assert result["queued"] == 1
    assert result["blocked"] == 0
    rows = queue.read()
    assert [row["event_type"] for row in rows] == ["HYPOTHESIS_ENQUEUED"]
    hypothesis = rows[0]["payload"]["hypothesis"]
    assert hypothesis["intake_source"] == "BLACKBOX_FEEDBACK"
    assert hypothesis["adapter_id"] == "blackbox_range_v2"
    assert hypothesis["source_hashes"]["blackbox_discovery_event"] == canonical_sha256(
        {k: v for k, v in discovery.items() if k != "created_at"}
    )
    ledger_rows = read_jsonl_records(ledger)
    transitions = [row for row in ledger_rows if row["event_type"] == "STATUS_TRANSITION"]
    assert len(transitions) == 1
    assert transitions[0]["previous_status"] == "DISCOVERED"
    assert transitions[0]["status"] == "PREREGISTERED"
    assert transitions[0]["preregistration_sha256"] == hypothesis["preregistration_sha256"]

    retry = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert retry["queued"] == 0
    assert retry["exact_replays"] == 1
    assert len(queue.read()) == 1
    assert len(read_jsonl_records(ledger)) == 2


def test_blackbox_discovery_queue_write_recovers_before_status_transition(tmp_path, monkeypatch):
    import research.sde_blackbox_feedback_v1 as bridge

    ledger = tmp_path / "blackbox_hypothesis_events_v1.jsonl"
    queue = HashChainQueue(tmp_path / "sde_queue.jsonl", minimum_free_bytes=0)
    append_hypothesis_events(ledger, [_discovery()])

    real_append = bridge.append_hypothesis_events

    def fail_transition(*args, **kwargs):
        raise OSError("simulated status ledger interruption")

    monkeypatch.setattr(bridge, "append_hypothesis_events", fail_transition)
    with pytest.raises(OSError, match="interruption"):
        ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert [row["event_type"] for row in queue.read()] == ["HYPOTHESIS_ENQUEUED"]

    monkeypatch.setattr(bridge, "append_hypothesis_events", real_append)
    retry = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert retry["queued"] == 0
    assert retry["exact_replays"] == 1
    assert len(queue.read()) == 1
    assert [row["status"] for row in read_jsonl_records(ledger) if row["event_type"] == "STATUS_TRANSITION"] == ["PREREGISTERED"]


def test_unknown_blackbox_source_is_visible_and_idempotently_blocked(tmp_path):
    ledger = tmp_path / "blackbox_hypothesis_events_v1.jsonl"
    queue = HashChainQueue(tmp_path / "sde_queue.jsonl", minimum_free_bytes=0)
    append_hypothesis_events(ledger, [_discovery({"unknown_source": "b" * 64})])

    first = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    second = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)

    assert first["blocked"] == 1
    assert second["blocked"] == 0
    rows = queue.read()
    assert len(rows) == 1
    assert rows[0]["event_type"] == "HYPOTHESIS_BLOCKED"
    assert rows[0]["payload"]["reason_code"] == "BLACKBOX_SOURCE_ADAPTER_UNMAPPED"
    assert not [row for row in read_jsonl_records(ledger) if row["event_type"] == "STATUS_TRANSITION"]


def test_blackbox_intake_requires_explicit_research_confirmation(tmp_path):
    ledger = tmp_path / "blackbox_hypothesis_events_v1.jsonl"
    queue = HashChainQueue(tmp_path / "sde_queue.jsonl", minimum_free_bytes=0)
    append_hypothesis_events(ledger, [_discovery()])
    with pytest.raises(ValueError, match="CONFIRMATION_REQUIRED"):
        ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=False)
    assert queue.read() == []


def _report():
    body = {
        "schema": "hes_sde_journal_replay_bundle_v1",
        "bundle_run_id": "HES-SDE-BUNDLE-TEST-01",
        "completed_at_utc": "2026-12-23T12:00:00+00:00",
        "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
        "dataset_manifest_sha256": "f" * 64,
        "dataset_scope": "AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
        "dataset_window": {"start": "2021-01-01T00:00:00+00:00", "end": "2024-12-31T23:59:59+00:00"},
        "sealed_2025_accessed": False,
        "performance_eligible": False,
        "training_eligible": False,
        "costs_verified": False,
        "execution_enabled": False,
        "orders_placed": False,
        "decision_authority": False,
        "confirmation_approved": False,
        "risk_approved": False,
        "risk_gate_bypass": False,
        "paper_activation": False,
        "promotion_authorized": False,
        "split_reports": [
            {
                "split_id": "development_2021_2023",
                "journal_sha256": "c" * 64,
                "validation": {"valid": True},
            }
        ],
    }
    return {**body, "report_sha256": canonical_sha256(body)}


def test_sde_research_reference_appends_once_and_never_becomes_training_data(tmp_path):
    root = tmp_path
    report_path = root / "runs" / "bundle.report.json"
    report_path.parent.mkdir()
    report = _report()
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    hypothesis = freeze_intake({
        "hypothesis_id": "SDE-RESEARCH-TEST-01",
        "intake_source": "MANUAL",
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
        "source_hashes": {"dataset": "d" * 64},
    })
    memory = root / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"

    first = append_sde_research_reference(
        memory, report_path, report, hypothesis,
        repository_root=root, confirm_research_only=True,
    )
    second = append_sde_research_reference(
        memory, report_path, report, hypothesis,
        repository_root=root, confirm_research_only=True,
    )

    assert first["append"]["appended"] == 1
    assert second["append"]["exact_replays"] == 1
    rows = read_jsonl_records(memory)
    assert len(rows) == 1
    event = rows[0]
    assert event["experience_type"] == "FAMILY_RESEARCH"
    assert event["research_origin"] == "SDE_STRATEGY_RESEARCH_EVOLUTION_V1"
    assert event["research_eligible"] is False
    assert event["training_eligible"] is False
    assert event["performance_eligible"] is False
    assert event["matured"] is False
    assert event["provenance_complete"] is False
    assert event["costs_verified"] is False
    assert event["net_r"] is None
    assert event["outcome_class"] is None
    assert event["source_ref"] == "runs/bundle.report.json"


def test_sde_research_reference_rejects_eligibility_escalation_and_missing_confirmation(tmp_path):
    root = tmp_path
    report_path = root / "bundle.report.json"
    report = _report()
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    hypothesis = freeze_intake({
        "hypothesis_id": "SDE-RESEARCH-TEST-02",
        "intake_source": "MANUAL",
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "BEAR-VOLATILITY-01"},
        "source_hashes": {"dataset": "e" * 64},
    })
    memory = root / "memory.jsonl"
    with pytest.raises(ValueError, match="CONFIRMATION_REQUIRED"):
        append_sde_research_reference(
            memory, report_path, report, hypothesis,
            repository_root=root, confirm_research_only=False,
        )
    escalated = {**report, "performance_eligible": True}
    body = {k: v for k, v in escalated.items() if k != "report_sha256"}
    escalated["report_sha256"] = canonical_sha256(body)
    report_path.write_text(json.dumps(escalated, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match="AUTHORITY"):
        append_sde_research_reference(
            memory, report_path, escalated, hypothesis,
            repository_root=root, confirm_research_only=True,
        )
    assert not memory.exists()


def test_blackbox_research_memory_generates_idempotent_sde_retest_feedback(tmp_path):
    root = tmp_path
    report_path = root / "runs" / "bundle.report.json"
    report_path.parent.mkdir()
    report = _report()
    report_path.write_text(json.dumps(report, sort_keys=True), encoding="utf-8")
    parent = freeze_intake({
        "hypothesis_id": "SDE-PARENT-RANGE-01",
        "intake_source": "MANUAL",
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
        "source_hashes": {"dataset": "1" * 64},
    })
    memory = root / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    ledger = root / "data" / "forward" / "blackbox_hypothesis_events_v1.jsonl"
    append_sde_research_reference(
        memory, report_path, report, parent,
        repository_root=root, confirm_research_only=True,
    )

    new_manifest_sha = "9" * 64
    first = discover_sde_retest_hypotheses(
        memory, ledger,
        new_dataset_manifest_sha256=new_manifest_sha,
        new_dataset_scope="AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
        new_dataset_window={"start": "2021-01-01T00:00:00+00:00", "end": "2024-12-31T23:59:59+00:00"},
        confirm_research_only=True,
    )
    second = discover_sde_retest_hypotheses(
        memory, ledger,
        new_dataset_manifest_sha256=new_manifest_sha,
        new_dataset_scope="AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
        new_dataset_window={"start": "2021-01-01T00:00:00+00:00", "end": "2024-12-31T23:59:59+00:00"},
        confirm_research_only=True,
    )

    assert first["appended"] == 1
    assert second["exact_replays"] == 1
    discovery = [row for row in read_jsonl_records(ledger) if row["event_type"] == "DISCOVERY"]
    assert len(discovery) == 1
    assert discovery[0]["feature_definition"]["sde_hypothesis_id"] == "RANGE-VOLUME-PROFILE-01"
    assert discovery[0]["feature_definition"]["parameter_changes"] == []
    assert discovery[0]["source_hashes"]["new_dataset_manifest"] == new_manifest_sha

    queue = HashChainQueue(root / "sde_queue.jsonl", minimum_free_bytes=0)
    intake = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert intake["queued"] == 1
    queued = queue.read()[0]["payload"]["hypothesis"]
    assert queued["intake_source"] == "BLACKBOX_FEEDBACK"
    assert queued["adapter_id"] == "sde_wave02_v2"
    assert queued["parent_hypothesis_sha256"] == parent["hypothesis_sha256"]
    assert queued["source_hashes"]["new_dataset_manifest"] == new_manifest_sha


def test_blackbox_retest_requires_new_authorized_dataset(tmp_path):
    memory = tmp_path / "memory.jsonl"
    ledger = tmp_path / "hypotheses.jsonl"
    with pytest.raises(ValueError, match="SCOPE_NOT_AUTHORIZED"):
        discover_sde_retest_hypotheses(
            memory, ledger, new_dataset_manifest_sha256="9" * 64,
            new_dataset_scope="2025_SEALED",
            new_dataset_window={"start": "2025-01-01T00:00:00+00:00", "end": "2025-12-31T23:59:59+00:00"},
            confirm_research_only=True,
        )


def test_blackbox_retest_rejects_2025_window_even_with_allowed_scope(tmp_path):
    with pytest.raises(ValueError, match="OUTSIDE_2021_2024"):
        discover_sde_retest_hypotheses(
            tmp_path / "memory.jsonl", tmp_path / "hypotheses.jsonl",
            new_dataset_manifest_sha256="9" * 64,
            new_dataset_scope="AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
            new_dataset_window={"start": "2025-01-01T00:00:00+00:00", "end": "2025-12-31T23:59:59+00:00"},
            confirm_research_only=True,
        )
