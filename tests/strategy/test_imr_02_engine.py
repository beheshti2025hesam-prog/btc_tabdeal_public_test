from __future__ import annotations
import json
import pytest
from forward.imr_02_engine import (Bar, _corr, _prior_return_windows, _replay,
    run_imr02, validate, AUTOCORR_WINDOW, ER_WINDOW, IMPULSE_BARS)
from forward.imr_02_journal import append_imr02_events

BASE=1767225600

def _dataset():
    p='/opt/hes-trade-agent/evidence/research/imr_02/gateio_btcusdt_1h_dev_20260101_20260501.jsonl'
    with open(p,encoding='utf-8') as f: return [json.loads(x) for x in f if x.strip()]

def test_prior_features_end_before_impulse():
    rs=list(range(100))
    i=80
    ac,er=_prior_return_windows(rs,i)
    assert len(ac)==AUTOCORR_WINDOW and len(er)==ER_WINDOW
    assert ac[-1]==i-IMPULSE_BARS-1
    assert er[-1]==i-IMPULSE_BARS-1
    assert max(ac)<i-IMPULSE_BARS
    assert max(er)<i-IMPULSE_BARS

def test_lag_one_autocorrelation_detects_alternating_series():
    assert _corr([1,-1,1,-1,1,-1],[ -1,1,-1,1,-1,1]) == pytest.approx(-1.0)

def test_development_dataset_is_gap_free_and_engine_journals_every_bar():
    events,report=run_imr02(_dataset())
    assert len(events)==2880
    assert report['candidate_events']==43
    assert report['no_trade_events']==2837
    assert len({x['event_id'] for x in events})==2880
    assert all(x['research_only'] and not x['execution_enabled'] and not x['orders_placed'] for x in events)
    assert all(not x['base_volume_used'] and not x['quote_volume_used'] and not x['vwap_used'] for x in events)

def test_development_gate_does_not_pass_on_small_negative_sample():
    _,report=run_imr02(_dataset())
    assert report['resolved_events_15bp']==43
    assert report['cost_sensitivity']['15']['mean_net_r'] < 0
    assert report['development_gate']=='INSUFFICIENT_DEVELOPMENT_EVENTS'

def test_gap_and_duplicate_timestamps_fail_closed():
    rows=_dataset()[:60]
    bad=[dict(x) for x in rows]
    bad[10]['open_time']+=3600
    bad[10]['close_time']+=3600
    with pytest.raises(ValueError,match='IMR02_INTERVAL_GAP|IMR02_ORDER_OR_DUPLICATE'):
        validate(bad)
    with pytest.raises(ValueError,match='IMR02_ORDER_OR_DUPLICATE'):
        validate(rows+[rows[-1]])

def test_wrong_source_is_rejected():
    row=dict(_dataset()[0]); row['source']='other_exchange'
    with pytest.raises(ValueError,match='IMR02_SOURCE_IDENTITY_MISMATCH'):
        Bar.from_mapping(row)

def test_replay_stop_first_when_both_levels_touch():
    bars=[]
    for i in range(60): bars.append(Bar(BASE+i*3600,100,100.2,99.8,100,1))
    bars[51]=Bar(BASE+51*3600,100,102,98,100,1)
    out=_replay(bars,50,'LONG',1.0)
    assert out['status']=='STOP'
    assert out['stop_first_ambiguity'] is True

def test_journal_idempotency_and_conflict(tmp_path):
    path=tmp_path/'journal.jsonl'
    event={'event_id':'IMR02-test','decision':'NO_TRADE','reason_codes':['TEST']}
    a=append_imr02_events(path,[event]); b=append_imr02_events(path,[event])
    assert a['appended']==1 and b['appended']==0 and b['duplicates']==1
    with pytest.raises(ValueError,match='IMR02_IDEMPOTENCY_CONFLICT'):
        append_imr02_events(path,[{**event,'reason_codes':['CHANGED']}])
    assert len(path.read_text().splitlines())==1
