import json
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from join_reported_side_to_canonical_15m_v1 import join_month


def _write(p,rows): p.write_text(''.join(json.dumps(x)+chr(10) for x in rows))


def _side(t,**overrides):
    x={'open_time':t,'close_time':t+900,'open':101.0,'high':103.0,'low':99.0,'close':102.0,'volume':10.0,
      'reported_buy_side_base_volume':6.0,'reported_sell_side_base_volume':4.0,'unclassified_side_base_volume':0.0,
      'ambiguous_side_deal_count':0,'raw_source_sha256':'b'*64}
    x.update(overrides); return x


def _canon(t,**overrides):
    x={'open_time':t,'close_time':t+900,'open':100.0,'high':104.0,'low':98.0,'close':103.0,'volume':10.0,
      'quote_volume':1000.0,'raw_source_sha256':'a'*64}
    x.update(overrides); return x


def test_join_uses_canonical_ohlc_and_preserves_reported_side(tmp_path):
    t=1711929600; s=tmp_path/'s.jsonl'; c=tmp_path/'c.jsonl'; o=tmp_path/'o.jsonl'
    _write(s,[_side(t)]); _write(c,[_canon(t)])
    r=join_month(s,c,o,'202404'); x=json.loads(o.read_text())
    assert r['bars']==1 and x['open']==100.0 and x['close']==103.0
    assert x['reported_buy_share']==0.6 and x['reported_side_quality']=='REPORTED_SIDE_ONLY'
    assert x['side_volume_reconciliation_delta']==0.0
    assert x['deal_archive_ohlc_mismatch'] is True


def test_join_marks_volume_mismatch_and_disables_directional_share(tmp_path):
    t=1711929600; s=tmp_path/'s.jsonl'; c=tmp_path/'c.jsonl'; o=tmp_path/'o.jsonl'
    _write(s,[_side(t)]); _write(c,[_canon(t,volume=10.5)])
    r=join_month(s,c,o,'202404'); x=json.loads(o.read_text())
    assert r['volume_reconciliation_failures']==1
    assert x['reported_side_quality']=='SIDE_VOLUME_RECONCILIATION_FAILED'
    assert x['reported_buy_share'] is None


def test_join_marks_ambiguous_side_bar(tmp_path):
    t=1711929600; s=tmp_path/'s.jsonl'; c=tmp_path/'c.jsonl'; o=tmp_path/'o.jsonl'
    _write(s,[_side(t,reported_buy_side_base_volume=5.0,unclassified_side_base_volume=1.0,ambiguous_side_deal_count=1)])
    _write(c,[_canon(t)])
    r=join_month(s,c,o,'202404'); x=json.loads(o.read_text())
    assert r['ambiguous_side_bars']==1
    assert x['reported_buy_share'] is None and x['reported_side_quality']=='AMBIGUOUS_SIDE_TRADE_PRESENT'


def test_join_rejects_missing_or_extra_canonical_bars(tmp_path):
    t=1711929600; s=tmp_path/'s.jsonl'; c=tmp_path/'c.jsonl'; o=tmp_path/'o.jsonl'
    _write(s,[_side(t)]); _write(c,[])
    with pytest.raises(ValueError,match='BAR_COUNT_MISMATCH'):
        join_month(s,c,o,'202404')


def test_join_rejects_duplicate_side_bar_times(tmp_path):
    t=1711929600; s=tmp_path/'s.jsonl'; c=tmp_path/'c.jsonl'; o=tmp_path/'o.jsonl'
    _write(s,[_side(t),_side(t)]); _write(c,[_canon(t)])
    with pytest.raises(ValueError,match='DUPLICATE_SIDE_BAR_OPEN_TIME'):
        join_month(s,c,o,'202404')
