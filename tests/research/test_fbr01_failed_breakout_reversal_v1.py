from scripts.run_fbr01_failed_breakout_reversal_v1 import build_failed_breakout_candidate, channel, summarize

def fixture_bars():
    bars=[]
    for i in range(20):
        bars.append({"open_time":i*900,"open":95.0,"high":110.0,"low":80.0,"close":95.0,"closed":True})
    bars += [
        {"open_time":20*900,"open":100.0,"high":120.0,"low":100.0,"close":115.0,"closed":True}, # breakout signal
        {"open_time":21*900,"open":115.0,"high":116.0,"low":104.0,"close":108.0,"closed":True}, # re-entry
        {"open_time":22*900,"open":108.0,"high":109.0,"low":95.0,"close":103.0,"closed":True}, # opposite structure break
        {"open_time":23*900,"open":102.0,"high":103.0,"low":94.0,"close":98.0,"closed":True}, # next-open entry
    ]
    for i in range(24,120):
        bars.append({"open_time":i*900,"open":98.0,"high":99.0,"low":97.0,"close":98.0,"closed":True})
    return bars

def source():
    return {"candidate_event_id":"MOM-1","candidate_time":21*900,"direction":"LONG",
            "strategy_variant_id":"momentum_breakout"}

def test_donchian_channel_uses_only_twenty_pre_signal_bars():
    bars=fixture_bars()
    assert channel(bars,20,20)==(110.0,80.0)

def test_failed_long_breakout_reverses_after_reentry_and_structure_confirmation():
    bars=fixture_bars()
    candidate,reason,source_id=build_failed_breakout_candidate(source(),bars,{x["open_time"]:i for i,x in enumerate(bars)})
    assert reason=="READY"
    assert source_id=="MOM-1"
    assert candidate["direction"]=="SHORT"
    assert candidate["entry_timestamp"]==23*900
    assert candidate["entry"]==102.0
    assert candidate["stop_loss"]==120.0
    assert candidate["take_profit"]==95.0

def test_missing_reentry_fails_closed_without_creating_candidate():
    bars=fixture_bars()
    for i in range(21,29):
        bars[i]["close"]=112.0
    candidate,reason,_=build_failed_breakout_candidate(source(),bars,{x["open_time"]:i for i,x in enumerate(bars)})
    assert candidate is None
    assert reason=="NO_REENTRY_WITHIN_8_BARS"

def test_no_opposite_confirmation_fails_closed():
    bars=fixture_bars()
    bars[22]["close"]=107.0
    bars[23]["close"]=106.0
    bars[24]["close"]=105.0
    bars[25]["close"]=104.0
    bars[26]["close"]=103.0
    candidate,reason,_=build_failed_breakout_candidate(source(),bars,{x["open_time"]:i for i,x in enumerate(bars)})
    assert candidate is None
    assert reason=="NO_OPPOSITE_STRUCTURE_CONFIRMATION_WITHIN_4_BARS"

def test_zero_sample_summary_does_not_invent_performance():
    result=summarize([],seed=1)
    assert result["n"]==0
    assert result["mean_net_r"] is None
    assert result["month_block_bootstrap"]["ci_95"] is None
