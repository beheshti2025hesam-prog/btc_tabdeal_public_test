import pytest
from scripts.analyze_indicator_winrate_root_cause_v1 import build_report, summarize

def row(group, ts, direction="LONG", entry=100, stop=99, target=103, gross=3, net=2.5):
    return {"independence_group_id":group,"candidate_time":ts,"direction":direction,"entry":entry,"stop_loss":stop,"take_profit":target,"status":"RESOLVED","entry_timestamp":ts,"entry_price":entry,"gross_r":gross,"net_r":net,"outcome":"TARGET","bars_held":4,"market_regime":"BULLISH"}

def test_cost_drag_and_break_even_are_reported():
    r=summarize([row("x",1700000000,gross=3,net=2),row("x",1700000900,gross=-1,net=-2)])
    assert r["mean_cost_drag_r"]==1.0
    assert r["empirical_net_break_even_win_rate"]==pytest.approx(0.5)

def test_duplicate_candidate_overlap_is_detected():
    a=row("indicator_strategy:trend_confirmation",1700000000)
    b=row("indicator_strategy:momentum_breakout",1700000000)
    report=build_report([a,b],[a,b],"a"*64)
    assert report["candidate_overlap"]["shared_candidate_timestamps"]==1
    assert report["candidate_overlap"]["shared_timestamps_with_identical_direction_entry_stop_target"]==1

def test_year_slices_use_utc_datetime_not_timestamp_prefix():
    r=summarize([row("x",1700000000)])
    assert "2023" in r["years"]
