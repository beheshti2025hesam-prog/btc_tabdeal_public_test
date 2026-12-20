from scripts.run_dst01_donchian_swing_trend_v1 import tr, wilson, summarize

def test_true_range_includes_previous_close_gap():
    prev={"close":100.0}
    bar={"high":105.0,"low":103.0}
    assert tr(bar,prev)==5.0

def test_wilson_interval_is_bounded():
    lo,hi=wilson(25,100)
    assert 0 <= lo < 0.25 < hi <= 1

def test_empty_summary_does_not_invent_performance():
    result=summarize([],32,1)
    assert result["n"]==0
    assert result["mean_net_r"] is None
    assert result["month_block_bootstrap"]["ci_95"] is None
