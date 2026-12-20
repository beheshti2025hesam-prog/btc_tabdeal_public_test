import pytest
from scripts.run_indicator_exit_geometry_experiment_v1 import GEOMETRIES, summarize, wilson

def test_geometry_grid_contains_baseline_and_is_explicit():
    assert GEOMETRIES["RR_3_0"]==(1.5,3.0)
    assert GEOMETRIES["STOP_ATR_0_75_RR_3"]==(0.75,3.0)
    assert len(GEOMETRIES)==10

def test_geometry_summary_reports_win_rate_confidence_and_expectancy():
    rows=[{"net_r":2.0,"gross_r":2.5},{"net_r":-1.0,"gross_r":-1.0},{"net_r":-1.0,"gross_r":-1.0},{"net_r":-1.0,"gross_r":-1.0}]
    s=summarize(rows)
    assert s["n"]==4 and s["wins"]==1
    assert s["net_win_rate_wilson_95"][0] < 0.25 < s["net_win_rate_wilson_95"][1]
    assert s["positive_net_expectancy"] is False

def test_empty_sample_is_not_treated_as_zero_percent_win_rate():
    assert summarize([])=={"n":0,"net_win_rate_wilson_95":None}
