from scripts.run_shared_historical_hypothesis_exploratory_2024_v1 import (
    _deduplicated_range_metrics,
    EXPECTED_DISCOVERY_SIDECAR_SHA256,
    EXPECTED_FIRST_OPEN_TIME,
    EXPECTED_LAST_OPEN_TIME_2024,
    EXPLORATORY_END,
    EXPLORATORY_START,
    ROW_CAPS_2021_2024,
)


def test_2024_exploratory_runner_uses_exact_2021_2024_prefix_boundaries():
    assert ROW_CAPS_2021_2024 == {"15m": 140256, "1h": 35064, "4h": 8766}
    assert EXPECTED_FIRST_OPEN_TIME == 1_609_459_200
    assert EXPECTED_LAST_OPEN_TIME_2024 == {
        "15m": 1_735_688_700, "1h": 1_735_686_000, "4h": 1_735_675_200,
    }
    assert EXPLORATORY_START == 1_704_067_200
    assert EXPLORATORY_END == 1_735_689_600
    assert EXPECTED_DISCOVERY_SIDECAR_SHA256 == (
        "933b1fb951cc5ef3db9c2a36dffcd0d43ecc083325d6b68d3d78bf1015741072"
    )



def test_range_motif_outcomes_are_deduplicated_by_shared_market_window():
    input_hashes = {"15m": "same-15m", "1h": "same-1h", "4h": "same-4h"}
    duplicate_events = []
    for suffix in ("motif-a", "motif-b"):
        duplicate_events.extend([
            {
                "event_type": "CANDIDATE", "event_id": suffix + "-candidate",
                "event_time": 1_719_598_500, "input_window_sha256": input_hashes,
            },
            {
                "event_type": "ENTRY", "event_id": suffix + "-entry",
                "event_time": 1_719_598_500, "input_window_sha256": input_hashes,
            },
            {
                "event_type": "RESOLVED", "event_id": suffix + "-resolved",
                "event_time": 1_719_598_500, "input_window_sha256": input_hashes,
                "outcome_window_sha256": "same-outcome", "exit_reason": "STOP",
                "gross_r": -1.0,
                "cost_sensitivity": {
                    "20bps_assumed": {"net_r": -1.0},
                    "30bps_assumed": {"net_r": -1.0},
                    "40bps_assumed": {"net_r": -1.0},
                    "50bps_assumed": {"net_r": -1.0},
                },
            },
        ])

    metrics = _deduplicated_range_metrics(duplicate_events)

    assert metrics["raw_candidate_events"] == 2
    assert metrics["unique_candidate_opportunities"] == 1
    assert metrics["duplicate_candidate_events"] == 1
    assert metrics["raw_entry_events"] == 2
    assert metrics["unique_entry_opportunities"] == 1
    assert metrics["raw_resolved_events"] == 2
    assert metrics["unique_resolved_outcomes"] == 1
    assert metrics["duplicate_resolved_events"] == 1
    assert metrics["conflicting_duplicate_groups"] == 0
    assert metrics["cost_sensitivity"]["20bps_assumed"]["mean_net_r"] == -1.0
    assert metrics["resolved_details"][0]["motif_event_multiplicity"] == 2
