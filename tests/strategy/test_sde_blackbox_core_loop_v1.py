from __future__ import annotations

import hashlib
import json
from pathlib import Path

from forward.blackbox_experience_memory_v1 import read_jsonl_records
from research.sde_blackbox_feedback_v1 import (
    append_sde_research_reference,
    discover_sde_retest_hypotheses,
    ingest_blackbox_hypotheses,
)
from research.sde_strategy_research_cycle_v1 import (
    HashChainQueue,
    canonical_sha256,
    freeze_intake,
    run_queued_hypotheses,
)


def test_closed_blackbox_sde_journal_feedback_loop(tmp_path, monkeypatch):
    import research.sde_journal_replay_run_v1 as journal_runner
    from research.historical_hypothesis_replay_v1 import ChronologicalSplit, DatasetManifest

    root = tmp_path
    memory = root / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    ledger = root / "data" / "forward" / "blackbox_hypothesis_events_v1.jsonl"
    queue = HashChainQueue(root / "data" / "forward" / "sde_research_queue_v1.jsonl", minimum_free_bytes=0)

    # Seed Blackbox with a prior SDE research-only result. This is a pointer to a
    # validated Journal bundle, not a trade outcome or training example.
    parent_report_path = root / "parent-run" / "bundle.report.json"
    parent_report_path.parent.mkdir(parents=True)
    parent_body = {
        "schema": "hes_sde_journal_replay_bundle_v1",
        "bundle_run_id": "HES-SDE-BUNDLE-PARENT",
        "completed_at_utc": "2026-12-23T12:00:00+00:00",
        "evidence_class": "HISTORICAL_RESEARCH_SIMULATION",
        "dataset_manifest_sha256": "f" * 64,
        "dataset_scope": "AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
        "dataset_window": {
            "start": "2021-01-01T00:00:00+00:00",
            "end": "2021-01-01T16:00:00+00:00",
        },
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
        "split_reports": [{
            "split_id": "development-parent",
            "journal_sha256": "c" * 64,
            "validation": {"valid": True},
        }],
    }
    parent_report = {
        **parent_body,
        "report_sha256": canonical_sha256(parent_body),
    }
    parent_report_path.write_text(json.dumps(parent_report, sort_keys=True), encoding="utf-8")
    parent_hypothesis = freeze_intake({
        "hypothesis_id": "SDE-PARENT-RANGE-01",
        "intake_source": "MANUAL",
        "adapter_id": "sde_wave02_v2",
        "definition": {"sde_hypothesis_id": "RANGE-VOLUME-PROFILE-01"},
        "source_hashes": {"dataset": "1" * 64},
    })
    append_sde_research_reference(
        memory, parent_report_path, parent_report, parent_hypothesis,
        repository_root=root, confirm_research_only=True,
    )

    # Blackbox learns from that research reference and proposes a retest on a
    # different, explicitly authorized 2021–2024 dataset manifest.
    new_manifest_sha = "9" * 64
    window = {
        "start": "2021-01-01T00:00:00+00:00",
        "end": "2021-01-01T16:00:00+00:00",
    }
    discovered = discover_sde_retest_hypotheses(
        memory, ledger,
        new_dataset_manifest_sha256=new_manifest_sha,
        new_dataset_scope="AUTHORIZED_2021_2024_DEVELOPMENT_EXPLORATORY_ONLY",
        new_dataset_window=window,
        confirm_research_only=True,
    )
    assert discovered["appended"] == 1

    intake = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert intake["queued"] == 1
    queued_hypothesis = queue.read()[0]["payload"]["hypothesis"]
    assert queued_hypothesis["adapter_id"] == "sde_wave02_v2"
    assert queued_hypothesis["intake_source"] == "BLACKBOX_FEEDBACK"
    assert queued_hypothesis["parent_hypothesis_sha256"] == parent_hypothesis["hypothesis_sha256"]

    # Replace only the expensive adapter execution with a deterministic fixture;
    # the real queue, lifecycle, report, and Blackbox persistence code all run.
    def fake_journal_run(**kwargs):
        path = Path(kwargs["output_path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        data = b"validated-sde-journal-fixture"
        if path.exists():
            assert path.read_bytes() == data
            idempotent = True
        else:
            path.write_bytes(data)
            idempotent = False
        return {
            "run_id": kwargs["run_id"],
            "journal_path": str(path),
            "journal_sha256": hashlib.sha256(data).hexdigest(),
            "journal_bytes": len(data),
            "record_count": 4,
            "selection_manifest_sha256": "d" * 64,
            "adapter_event_count": 3,
            "summary": {
                "selected_decisions": 2, "no_trade": 1, "rejected": 0,
                "entered": 1, "resolved": 1, "censored": 0,
            },
            "validation": {"valid": True},
            "idempotent_replay": idempotent,
        }
    monkeypatch.setattr(journal_runner, "run_sde_wave02_journal_replay_v1", fake_journal_run)

    start = 1_609_459_200
    rows = [
        {"open_time": start + i * 14_400, "timestamp": start + i * 14_400, "closed": True}
        for i in range(4)
    ]
    manifest = DatasetManifest(
        schema="hes_historical_dataset_manifest_v1",
        dataset_id="new-authorized-research-snapshot",
        venue="gateio",
        market="SPOT",
        symbol="BTC_USDT",
        timeframe="4h",
        timeframe_seconds=14_400,
        access_class="DEVELOPMENT",
        first_open_time=start,
        last_open_time=start + 43_200,
        row_count=4,
        closed_rows=4,
        duplicate_count=0,
        gap_count=0,
        invalid_ohlcv_count=0,
        authorized_prefix_rows_only=True,
        source_prefix_sha256="8" * 64,
        manifest_sha256=new_manifest_sha,
    )
    split = ChronologicalSplit(
        "development-new-manifest", start, start + 57_600, "DEVELOPMENT", 0,
    )
    result = run_queued_hypotheses(
        queue,
        rows=rows,
        manifest=manifest,
        splits=[split],
        adapters={},
        output_dir=root / "data" / "forward" / "sde_strategy_research_runs",
        minimum_free_bytes=0,
        blackbox_memory_path=memory,
        blackbox_hypothesis_ledger_path=ledger,
        repository_root=root,
        confirm_research_only=True,
    )

    assert len(result) == 1
    assert result[0]["evidence_class"] == "HISTORICAL_RESEARCH_SIMULATION"
    assert result[0]["performance_eligible"] is False
    assert [row["event_type"] for row in queue.read()] == [
        "HYPOTHESIS_ENQUEUED", "JOURNAL_REPLAY_STARTED", "JOURNAL_REPLAY_COMPLETED",
    ]

    ledger_rows = read_jsonl_records(ledger)
    transitions = [row for row in ledger_rows if row["event_type"] == "STATUS_TRANSITION"]
    assert [row["status"] for row in transitions] == [
        "PREREGISTERED", "TESTING", "INCONCLUSIVE",
    ]
    assert transitions[-1]["evidence_sha256"] == result[0]["report_sha256"]

    memory_rows = read_jsonl_records(memory)
    sde_refs = [row for row in memory_rows if row.get("research_origin") == "SDE_STRATEGY_RESEARCH_EVOLUTION_V1"]
    assert len(sde_refs) == 2
    assert all(row["experience_type"] == "FAMILY_RESEARCH" for row in sde_refs)
    assert all(row["research_eligible"] is False for row in sde_refs)
    assert all(row["training_eligible"] is False for row in sde_refs)
    assert all(row["performance_eligible"] is False for row in sde_refs)
    assert all(row["net_r"] is None and row["outcome_class"] is None for row in sde_refs)
    assert sde_refs[-1]["research_parent_hypothesis_sha256"] == parent_hypothesis["hypothesis_sha256"]

    # Re-ingestion and replay after completion are exact no-ops.
    again = ingest_blackbox_hypotheses(queue, ledger, confirm_research_only=True)
    assert again["queued"] == 0
    assert again["exact_replays"] == 1
    replay_again = run_queued_hypotheses(
        queue, rows=rows, manifest=manifest, splits=[split], adapters={},
        output_dir=root / "data" / "forward" / "sde_strategy_research_runs",
        minimum_free_bytes=0, blackbox_memory_path=memory,
        blackbox_hypothesis_ledger_path=ledger, repository_root=root,
        confirm_research_only=True,
    )
    assert replay_again == []
    assert len(queue.read()) == 3
    assert len(read_jsonl_records(memory)) == 2
