"""End-to-end contract check against frozen PR #741 Wave 02 artifacts.

The focused workflow hydrates these exact evidence files from PR #741 before
running this test. Any append is confined to pytest's temporary directory.
"""
from pathlib import Path

import pytest

from forward.blackbox_experience_memory_v1 import append_experience_events, read_jsonl_records
from forward.sde_blackbox_experience_bridge_v1 import (
    preview_sde_wave02_experiences,
    summarize_persisted_sde_research_memory,
)


def test_real_wave02_artifacts_bridge_and_blackbox_roundtrip_as_ineligible_research(tmp_path):
    root = Path.cwd()
    report = root / (
        "evidence/sde_wave02_v2_run_20261223/"
        "SDE_WAVE_02_RESULTS_2021_2024_V2.json"
    )
    if not report.is_file():
        pytest.skip("Frozen Wave 02 artifacts are hydrated only by the focused bridge workflow")

    events, summary = preview_sde_wave02_experiences(root)

    assert summary["ledger_count"] == 6
    assert {row["hypothesis_id"] for row in summary["ledger_summaries"]} == {
        "BULL-VOLATILITY-01",
        "BEAR-VOLATILITY-01",
        "RANGE-VOLUME-PROFILE-01",
    }
    assert {row["split"] for row in summary["ledger_summaries"]} == {
        "development_2021_2023",
        "exploratory_2024",
    }
    assert summary["market_event_count"] == sum(
        row["market_events"] for row in summary["ledger_summaries"]
    )
    assert summary["event_count"] == summary["market_event_count"]
    assert sum(row["events"] for row in summary["ledger_summaries"]) == (
        summary["event_count"] + summary["completion_count"]
    )
    assert summary["event_count"] == len(events) > 0
    assert summary["completion_count"] == 6
    assert summary["market_event_count"] == len(events)
    assert summary["append_performed"] is False
    assert summary["training_eligible_count"] == 0
    assert summary["research_eligible_count"] == 0
    assert summary["paper_activation"] is False
    assert summary["execution_enabled"] is False
    assert summary["orders_placed"] is False

    assert {event["experience_type"] for event in events} == {"FAMILY_RESEARCH"}
    assert {event["research_origin"] for event in events} == {"SDE_WAVE_02"}
    assert {event["research_split"] for event in events} == {
        "development_2021_2023",
        "exploratory_2024",
    }
    assert {event["research_hypothesis_id"] for event in events} == {
        "BULL-VOLATILITY-01",
        "BEAR-VOLATILITY-01",
        "RANGE-VOLUME-PROFILE-01",
    }
    assert all(event["training_eligible"] is False for event in events)
    assert all(event["research_eligible"] is False for event in events)
    assert all(event["provenance_complete"] is False for event in events)
    assert all(event["costs_verified"] is False for event in events)
    assert all(event["matured"] is False for event in events)
    assert all(event["net_r"] is None for event in events)

    # Exercise the canonical Blackbox writer/reader against real SDE-derived events,
    # but only in pytest's disposable temp directory, never in the repo or runtime.
    memory = tmp_path / "blackbox_experience_memory_v1.jsonl"
    first = append_experience_events(memory, events)
    replay = append_experience_events(memory, events)
    stored = read_jsonl_records(memory)

    assert first == {"appended": len(events), "exact_replays": 0}
    assert replay == {"appended": 0, "exact_replays": len(events)}
    assert len(stored) == len(events)
    assert all(row["schema"] == "hes_blackbox_experience_event_v1" for row in stored)
    assert all(row["experience_type"] == "FAMILY_RESEARCH" for row in stored)
    assert all(row["training_eligible"] is False for row in stored)
    assert all(row["provenance_complete"] is False for row in stored)
    assert all(row["costs_verified"] is False for row in stored)
    assert all(row["net_r"] is None for row in stored)

    # The strategy-brain observability path can see the persisted SDE slice,
    # while keeping it explicitly outside canonical training/tournament intake.
    data_root = tmp_path / "hes-data"
    target = data_root / "data" / "forward" / "blackbox_experience_memory_v1.jsonl"
    target.parent.mkdir(parents=True)
    append_experience_events(target, events)
    audit = summarize_persisted_sde_research_memory(data_root)
    assert audit["status"] == "VERIFIED_RESEARCH_ONLY"
    assert audit["events"] == len(events)
    assert audit["training_eligible"] == 0
    assert audit["research_eligible"] == 0
    assert audit["decision_authority"] is False
    assert audit["consumed_by_canonical_training_stream"] is False
