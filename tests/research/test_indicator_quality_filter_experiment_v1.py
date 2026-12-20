from scripts.run_indicator_quality_filter_experiment_v1 import FILTERS, summarize

def test_baseline_filter_keeps_every_candidate():
    assert FILTERS["BASELINE"]({}) is True

def test_quality_filters_reject_missing_evidence_fail_closed():
    for name in ("ADX_GE_25", "ADX_GE_30", "ER_GE_030", "RVOL_GE_12", "TREND_QUALITY"):
        assert FILTERS[name]({}) is False

def test_quality_filter_thresholds_are_explicit():
    assert FILTERS["ADX_GE_25"]({"adx_14":25}) is True
    assert FILTERS["ADX_GE_30"]({"adx_14":29.9}) is False
    assert FILTERS["ER_GE_030"]({"efficiency_ratio_20":0.3}) is True
    assert FILTERS["RVOL_GE_12"]({"relative_volume_20":1.19}) is False

def test_summary_reports_zero_sample_without_fabricating_metrics():
    assert summarize([])=={"n":0}
