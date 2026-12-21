from types import SimpleNamespace

from research.blackbox_range_replay_adapter_v1 import (
    _motif_matches, _resolve_long, build_blackbox_range_v2_adapter,
)
from forward.universal_indicator_engine_v1 import OHLCVBar


def test_motif_predicate_is_bounded_and_fail_closed():
    assert _motif_matches({"choppiness_14": 61.0}, {
        "feature": "choppiness_14", "operator": "gte", "value": 58,
    })
    assert not _motif_matches({"choppiness_14": 57.0}, {
        "feature": "choppiness_14", "operator": "gte", "value": 58,
    })
    assert not _motif_matches({"choppiness_14": 61.0}, {
        "feature": "choppiness_14", "operator": "python", "value": 58,
    })


def test_motif_between_checks_both_bounds():
    definition = {"feature": "range_width_atr", "operator": "between", "value": [3.0, 14.0]}
    assert _motif_matches({"range_width_atr": 8.0}, definition)
    assert not _motif_matches({"range_width_atr": 15.0}, definition)


def test_long_resolution_is_stop_first_when_both_levels_touch():
    bars = [OHLCVBar(1_700_000_000, 100, 112, 88, 101, 1, 1, True)]
    result = _resolve_long(100, 90, 110, bars)
    assert result["status"] == "RESOLVED"
    assert result["exit_reason"] == "STOP"
    assert result["exit_price"] == 90


def test_range_adapter_requires_closed_canonical_multitimeframe_inputs():
    try:
        build_blackbox_range_v2_adapter(
            bars_1h_rows=[{"open_time": 1, "closed": False}],
            bars_4h_rows=[],
        )
    except ValueError as exc:
        assert "CLOSED_GATEIO_CANDLE_REQUIRED" in str(exc)
    else:
        raise AssertionError("unclosed input must fail closed")


def test_canonical_blackbox_quartile_motif_uses_frozen_cutoffs_and_regime():
    definition = {
        "regime": "RANGE", "feature": "choppiness_14", "bucket": "Q4",
        "quantile_cutoffs_frozen_on_discovery_window": [40.0, 50.0, 60.0],
    }
    assert _motif_matches({"choppiness_14": 61.0}, definition, "RANGE")
    assert not _motif_matches({"choppiness_14": 59.0}, definition, "RANGE")
    assert not _motif_matches({"choppiness_14": 61.0}, definition, "NO_TRADE")
