import json, random
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"research"))
import sde_wave02_evaluator_v2 as m

def sample_rows(n=100):
    rng=random.Random(44); rows=[]; price=100.0
    for i in range(n):
        op=price; move=rng.uniform(-2,2); cl=max(1,op+move); hi=max(op,cl)+rng.uniform(0,2); lo=max(.1,min(op,cl)-rng.uniform(0,2))
        rows.append({"open_time":1609459200+i*m.TF,"closed":True,"open":op,"high":hi,"low":lo,"close":cl,"quote_volume":rng.uniform(100,500)})
        price=cl
    return rows

def test_compression_hypothesis_is_regime_isolated():
    rows=sample_rows(); atr=m.wilder_atr(rows)
    signal,reason=m.compression_signal(rows,80,"BULL",atr,"BEAR")
    assert signal is None and reason=="REGIME_OR_WARMUP"

def test_compression_signal_does_not_read_future_bars():
    rows=sample_rows(); atr=m.wilder_atr(rows); changed=[dict(x) for x in rows]
    for x in changed[81:]: x.update(open=999,high=1001,low=998,close=1000,quote_volume=999999)
    a=m.compression_signal(rows,80,"BULL",atr,"BULL")
    b=m.compression_signal(changed,80,"BULL",atr,"BULL")
    assert a==b

def test_value_area_reference_excludes_last_three_and_signal_bars():
    rows=sample_rows(); changed=[dict(x) for x in rows]
    a=m.value_area(rows,80)
    for x in changed[77:81]: x.update(high=9999,low=1,close=5000,quote_volume=1e12)
    b=m.value_area(changed,80)
    assert a==b

def test_range_signal_does_not_read_future_bars():
    rows=sample_rows(); atr=m.wilder_atr(rows); changed=[dict(x) for x in rows]
    for x in changed[81:]: x.update(open=999,high=1001,low=998,close=1000,quote_volume=999999)
    assert m.range_signal(rows,80,"RANGE",atr)==m.range_signal(changed,80,"RANGE",atr)

def test_next_open_candidate_rejects_noncontiguous_entry():
    rows=sample_rows(); rows[81]["open_time"] += m.TF
    sig={"direction":"LONG","stop":90,"target_r":2}
    c,reason=m.candidate_for("BULL-VOLATILITY-01",sig,80,rows,100)
    assert c is None and reason=="NEXT_OPEN_NOT_CONTIGUOUS"

def test_bootstrap_uses_plus_one_correction():
    rows=[]
    for i in range(120): rows.append({"entry_timestamp":1609459200+(i//10)*30*86400,"net_r":0.25})
    b=m.bootstrap(rows,nboot=500)
    assert b["status"]=="COMPUTED" and 0 < b["p_one_sided"] <= 1

def test_event_chain_is_reconstructable_and_immutable(tmp_path):
    p=tmp_path/"events.jsonl"; events=[{"event_type":"SIGNAL","id":1},{"event_type":"RESOLVED","id":1}]
    meta=m.chain_write(p,events); assert m.verify_chain(p)==(2,meta["final_event_sha256"])
    try: m.chain_write(p,events)
    except FileExistsError: pass
    else: raise AssertionError("existing journal was overwritten")

def test_nearest_rank_percentile():
    assert m.nearest_rank(list(range(1,56)),.20)==11


def test_profit_factor_infinite_is_a_valid_pf_pass():
    assert m.summarize([{"net_r":0.5,"gross_r":0.5,"entry_timestamp":1609459200}])["pf_gate"] is True
