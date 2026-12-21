"""End-to-end, read-only contract check against the frozen PR #729 Wave 02 artifacts.

The focused workflow hydrates these exact evidence files from PR #729 before
running this test. No Blackbox memory append is performed.
"""
from pathlib import Path

from forward.sde_blackbox_experience_bridge_v1 import preview_sde_wave02_experiences


def test_real_wave02_artifacts_bridge_to_blackbox_as_ineligible_research(tmp_path):
    # The CI workflow checks out the source artifacts into the repository tree.
    root = Path.cwd()
    report = root / (
        "evidence/sde_wave02_v2_final_20261221c/"
        "SDE_WAVE_02_RESULTS_2021_2024_V2.json"
    )
    assert report.is_file(), "FROZEN_WAVE02_REPORT_NOT_HYDRATED"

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
    assert summary["event_count"] == sum(
        row["events"] for row in summary["ledger_summaries"]
    )
    assert summary["event_count"] == len(events) > 0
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
