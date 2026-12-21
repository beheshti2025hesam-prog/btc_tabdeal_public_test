from scripts.run_shared_historical_hypothesis_exploratory_2024_v1 import (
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
