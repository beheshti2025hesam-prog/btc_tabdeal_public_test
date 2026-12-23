import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "sde_wave02_filter_distribution",
    ROOT / "scripts" / "analyze_sde_wave02_filter_distribution_v1.py",
)
audit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = audit
SPEC.loader.exec_module(audit)


class FakeEvaluator:
    @staticmethod
    def nearest_rank(values, percentile):
        return sorted(values)[max(0, int(len(values) * percentile) - 1)]

    @staticmethod
    def value_area(rows, t):
        return {"val": 90.0, "vah": 110.0}


def test_quantiles_are_deterministic_and_interpolated():
    assert audit._quantiles([1, 2, 3, 4, 5]) == {
        "n": 5,
        "p10": 1.4,
        "p25": 2.0,
        "median": 3.0,
        "p75": 4.0,
        "p90": 4.6,
    }


def test_compression_features_require_complete_70_bar_warmup():
    rows = [{"high": 2.0, "low": 1.0, "quote_volume": 10.0} for _ in range(71)]
    try:
        audit._compression_features(rows, 69, FakeEvaluator)
    except ValueError as exc:
        assert str(exc) == "COMPRESSION_REFERENCE_WARMUP_INCOMPLETE"
    else:
        raise AssertionError("incomplete 55 x 8-bar reference window was accepted")

    ratio, volume_ratio = audit._compression_features(rows, 70, FakeEvaluator)
    assert ratio == 1.0
    assert volume_ratio == 1.0


def test_range_reentry_components_require_full_directional_reentry():
    closes = [100.0, 100.0, 115.0, 118.0, 120.0, 105.0]
    rows = [{"close": close} for close in closes]
    components = audit._range_reentry_components(rows, 5, FakeEvaluator)
    assert components == {
        "valid_value_area": True,
        "recent_cross_any": True,
        "previous_close_outside": True,
        "current_close_inside": True,
        "cross_and_previous_close_outside": True,
        "full_reentry_conditions": True,
    }


def test_range_reentry_components_report_missing_profile():
    class InvalidProfile:
        @staticmethod
        def value_area(rows, t):
            return None

    assert audit._range_reentry_components([], 5, InvalidProfile) is None
