from __future__ import annotations
import json
from datetime import datetime, timezone
import pytest
from forward.imr_01_engine import IMRBar, run_imr01, validate_bars, _replay
from forward.imr_01_journal import append_imr01_events

BASE = 1777593600

def _bars_with_long_reentry():
    rows=[]
    for i in range(60):
        rows.append(IMRBar(BASE+i*3600,100.0,100.5,99.5,100.0,10.0))
    rows.append(IMRBar(BASE+60*3600,100.0,100.2,94.5,95.0,20.0))
    rows.append(IMRBar(BASE+61*3600,95.1,100.1,94.9,99.7,18.0))
    rows.append(IMRBar(BASE+62*3600,99.8,100.2,99.6,100.1,12.0))
    for i in range(63,90):
        rows.append(IMRBar(BASE+i*3600,100.0,100.4,99.6,100.0,10.0))
    return rows

def test_real_causal_long_reentry_emits_next_open_candidate_and_outcome():
    events, report = run_imr01(_bars_with_long_reentry())
    candidates=[x for x in events if x['decision']=='CANDIDATE_LONG']
    assert len(candidates)==1
    event=candidates[0]
    assert event['candidate']['entry_method']=='NEXT_CONTIGUOUS_1H_OPEN'
    assert event['candidate']['take_profit'] == 100.0
    assert event['outcome']['entry'] == 99.8
    assert event['outcome']['status']=='TARGET'
    assert event['quote_volume_used'] is False
    assert event['vwap_used'] is False
    assert event['execution_enabled'] is False
    assert report['candidate_events']==1
    assert report['no_trade_events'] == len(events)-1

def test_every_candle_after_warmup_is_journaled_as_candidate_or_no_trade():
    events, report = run_imr01(_bars_with_long_reentry())
    assert len(events)==90
    assert len({x['event_id'] for x in events})==len(events)
    assert report['candidate_events'] + report['no_trade_events'] == 90
    assert all(x['research_only'] and not x['orders_placed'] for x in events)

def test_gap_and_duplicate_timestamps_fail_closed():
    rows=_bars_with_long_reentry()
    bad=rows.copy()
    bad[10]=IMRBar(bad[10].timestamp+60,bad[10].open,bad[10].high,bad[10].low,bad[10].close,bad[10].volume)
    with pytest.raises(ValueError,match='IMR_CANDLE_ORDER_OR_DUPLICATE|IMR_CANDLE_INTERVAL_GAP'):
        validate_bars(bad)
    with pytest.raises(ValueError,match='IMR_CANDLE_ORDER_OR_DUPLICATE'):
        validate_bars(rows+[rows[-1]])

def test_noncanonical_source_is_rejected():
    row={'source':'other_exchange','symbol':'BTC_USDT','timeframe':'1h','closed':True,
         'open_time':BASE,'open':100,'high':101,'low':99,'close':100,'volume':1}
    with pytest.raises(ValueError,match='IMR_SOURCE_IDENTITY_MISMATCH'):
        validate_bars([row]*51)

def test_stop_first_when_stop_and_target_touch_same_bar():
    bars=_bars_with_long_reentry()
    # entry at 100; both target 101 and stop 99 touched in the entry bar.
    bars[62]=IMRBar(bars[62].timestamp,100.0,102.0,98.0,100.0,10.0)
    result=_replay(bars,61,'LONG',99.0,101.0)
    assert result['status']=='STOP'
    assert result['exit']==99.0

def test_journal_is_idempotent_and_rejects_same_id_different_content(tmp_path):
    path=tmp_path/'journal.jsonl'
    event={'event_id':'IMR01-test','decision':'NO_TRADE','reason_codes':['TEST']}
    first=append_imr01_events(path,[event])
    second=append_imr01_events(path,[event])
    assert first['appended']==1 and first['duplicates']==0
    assert second['appended']==0 and second['duplicates']==1
    with pytest.raises(ValueError,match='IMR_JOURNAL_IDEMPOTENCY_CONFLICT'):
        append_imr01_events(path,[{**event,'reason_codes':['CHANGED']}])
    assert len(path.read_text().splitlines())==1


def test_close_time_must_match_one_hour_bar_boundary():
    row={'source':'gateio_public_spot_archive','symbol':'BTC_USDT','timeframe':'1h','closed':True,
         'open_time':BASE,'close_time':BASE+3601,'open':100,'high':101,'low':99,'close':100,'volume':1}
    with pytest.raises(ValueError,match='IMR_CANDLE_CLOSE_TIME_INVALID'):
        IMRBar.from_mapping(row)
