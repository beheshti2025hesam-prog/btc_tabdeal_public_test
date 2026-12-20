from scripts.run_bmr01_bollinger_reentry_mean_reversion_v1 import bands, wilson, summarize

def test_bollinger_middle_and_zero_width():
    bars=[{"close":100.0} for _ in range(20)]
    mid,lower,upper=bands(bars,19)
    assert mid==100.0
    assert lower==100.0
    assert upper==100.0

def test_bollinger_uses_only_last_twenty_closes():
    bars=[{"close":1.0}]+[{"close":float(i)} for i in range(2,22)]
    mid,lower,upper=bands(bars,20)
    assert mid==11.5
    assert lower < mid < upper

def test_wilson_interval_is_bounded():
    lo,hi=wilson(30,100)
    assert 0 <= lo < 0.30 < hi <= 1

def test_empty_summary_has_no_invented_edge():
    result=summarize([],32,1)
    assert result["n"]==0
    assert result["mean_net_r"] is None
    assert result["month_block_bootstrap"]["ci_95"] is None
