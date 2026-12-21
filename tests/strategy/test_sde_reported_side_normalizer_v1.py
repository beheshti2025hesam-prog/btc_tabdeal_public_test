import json
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from normalize_gateio_reported_side_15m_v1 import normalize_rows


def _write(p,rows):
    p.write_text(''.join(json.dumps(x)+chr(10) for x in rows))


def test_normalizer_renames_unverified_fields_and_conserves_volume(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':4.0}])
    a.write_text('')
    r=normalize_rows(c,a,o); x=json.loads(o.read_text())
    assert r['bars']==1 and x['reported_buy_side_base_volume']==6.0 and x['reported_sell_side_base_volume']==4.0
    assert x['reported_buy_share']==0.6 and x['unclassified_side_base_volume']==0.0
    assert 'taker_buy_base_volume' not in x
    assert x['reported_side_role_semantics']=='UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE'


def test_normalizer_removes_ambiguous_trade_from_side_share_and_marks_bar(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':4.0}])
    a.write_text(json.dumps({'bar_open_time':900,'amount':1.0,'kept_side_code':2})+chr(10))
    r=normalize_rows(c,a,o); x=json.loads(o.read_text())
    assert r['ambiguous_bars']==1 and r['ambiguous_base_volume']==1.0
    assert x['reported_buy_side_base_volume']==5.0 and x['reported_sell_side_base_volume']==4.0
    assert x['unclassified_side_base_volume']==1.0 and x['ambiguous_side_deal_count']==1
    assert x['reported_buy_share'] is None and x['reported_side_imbalance'] is None
    assert x['reported_side_quality']=='AMBIGUOUS_SIDE_TRADE_PRESENT'


def test_normalizer_fails_if_ambiguous_amount_exceeds_side_volume(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':0.5,'taker_sell_base_volume':9.5}])
    a.write_text(json.dumps({'bar_open_time':900,'amount':1.0,'kept_side_code':2})+chr(10))
    with pytest.raises(ValueError,match='EXCEEDS_ASSIGNED_SIDE'):
        normalize_rows(c,a,o)


def test_normalizer_fails_on_volume_conservation_error(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':3.0}])
    a.write_text('')
    with pytest.raises(ValueError,match='CONSERVATION_FAILED'):
        normalize_rows(c,a,o)


def test_normalizer_fails_if_ambiguous_journal_bar_is_missing(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':4.0}])
    a.write_text(json.dumps({'bar_open_time':1800,'amount':1.0,'kept_side_code':2})+chr(10))
    with pytest.raises(ValueError,match='BAR_MISSING_FROM_CANDLES'):
        normalize_rows(c,a,o)


def test_normalizer_aggregates_both_ambiguous_side_codes_in_same_bar(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':4.0}])
    rows=[
        {'bar_open_time':900,'amount':0.3,'kept_side_code':2},
        {'bar_open_time':900,'amount':0.2,'kept_side_code':1},
    ]
    a.write_text(''.join(json.dumps(x)+chr(10) for x in rows))
    r=normalize_rows(c,a,o); x=json.loads(o.read_text())
    assert r['ambiguous_bars']==1 and r['ambiguous_base_volume']==0.5
    assert x['reported_buy_side_base_volume']==5.7
    assert x['reported_sell_side_base_volume']==3.8
    assert x['unclassified_side_base_volume']==0.5
    assert x['reported_buy_share'] is None


def test_normalizer_month_filter_ignores_other_month_ambiguity_records(tmp_path):
    c=tmp_path/'c.jsonl'; a=tmp_path/'a.jsonl'; o=tmp_path/'o.jsonl'
    _write(c,[{'open_time':900,'volume':10.0,'taker_buy_base_volume':6.0,'taker_sell_base_volume':4.0}])
    a.write_text(json.dumps({'month':'202307','bar_open_time':1800,'amount':0.27,'kept_side_code':2})+chr(10))
    r=normalize_rows(c,a,o,month='202404')
    assert r['ambiguous_bars']==0 and json.loads(o.read_text())['reported_buy_share']==0.6
