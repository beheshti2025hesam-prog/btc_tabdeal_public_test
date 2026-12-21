import json

import pytest

from scripts.run_shared_historical_hypothesis_replay_v1 import (
    DISCOVERY_CUTOFF, EXPECTED_FIRST_OPEN_TIME, EXPECTED_LAST_OPEN_TIME,
    ROW_CAPS, _copy_exact_prefix,
)


def test_authorized_prefix_copy_never_includes_rows_after_cap(tmp_path):
    source = tmp_path / "source.jsonl"
    target = tmp_path / "prefix.jsonl"
    rows = [
        {"year": 2021},
        {"year": 2022},
        {"year": 2023},
        {"year": 2024},
        {"year": 2025, "sealed": True},
    ]
    source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    assert _copy_exact_prefix(source, target, 3) == 3
    copied = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
    assert copied == rows[:3]
    assert all(row["year"] < 2024 for row in copied)


def test_historical_runner_uses_exact_2021_2023_row_caps_and_2023_cutoff():
    assert ROW_CAPS == {"15m": 105120, "1h": 26280, "4h": 6570}
    assert DISCOVERY_CUTOFF == 1_672_531_200
    assert EXPECTED_FIRST_OPEN_TIME == 1_609_459_200
    assert EXPECTED_LAST_OPEN_TIME == {
        "15m": 1_704_066_300, "1h": 1_704_063_600, "4h": 1_704_052_800,
    }


def test_authorized_prefix_copy_fails_closed_when_source_is_short(tmp_path):
    source = tmp_path / "short.jsonl"
    target = tmp_path / "prefix.jsonl"
    source.write_text('{"year":2021}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="AUTHORIZED_PREFIX_ROW_COUNT_MISMATCH"):
        _copy_exact_prefix(source, target, 2)
