from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'forward'))
from sde_reported_side_imbalance_v1 import generate, journal_jsonl


def _bars(shares, ambiguous=None):
    rows=[]; ambiguous=ambiguous or set()
    for i,share in enumerate(shares):
        t=1700000100+i*900
        rows.append({'open_time':t,'close_time':t+899,'open':100+i,'high':102+i,'low':99+i,'close':101+i,
          'volume':100.0,'reported_buy_side_base_volume':share*100,'reported_sell_side_base_volume':(1-share)*100,
          'unclassified_side_base_volume':0.0,'reported_buy_share':share,
          'reported_side_quality':'AMBIGUOUS_SIDE_TRADE_PRESENT' if i in ambiguous else 'REPORTED_SIDE_ONLY',
          'ambiguous_side_deal_count':1 if i in ambiguous else 0})
    return rows


def test_continuation_and_inverse_hypotheses_have_opposite_frozen_directions():
    rows=_bars([0.75]*16)
    cont,_=generate(rows,'RDSI_CONT_01','a'*64)
    inv,_=generate(rows,'RDSI_INV_01','a'*64)
    assert cont[0]['direction']=='LONG' and inv[0]['direction']=='SHORT'
    assert cont[0]['entry_time']==rows[14]['open_time']
    assert cont[0]['stop_loss']<cont[0]['entry_price']<cont[0]['take_profit']
    assert inv[0]['take_profit']<inv[0]['entry_price']<inv[0]['stop_loss']


def test_sell_side_event_maps_to_opposite_direction_for_both_hypotheses():
    rows=_bars([0.25]*16)
    cont,_=generate(rows,'RDSI_CONT_01','b'*64)
    inv,_=generate(rows,'RDSI_INV_01','b'*64)
    assert cont[0]['direction']=='SHORT' and inv[0]['direction']=='LONG'


def test_ambiguous_side_bar_never_becomes_candidate():
    rows=_bars([0.75]*16,ambiguous={14})
    candidates,no_trade=generate(rows,'RDSI_CONT_01','c'*64)
    assert all(x['signal_open_time']!=rows[14]['open_time'] for x in candidates)
    assert any(x['signal_open_time']==rows[14]['open_time'] and x['reason']=='NO_TRADE_SIDE_AMBIGUOUS' for x in no_trade)


def test_below_threshold_is_no_trade():
    rows=_bars([0.55]*16)
    candidates,no_trade=generate(rows,'RDSI_CONT_01','d'*64)
    assert not candidates
    assert all(x['reason']=='NO_TRADE_BELOW_IMBALANCE_THRESHOLD' for x in no_trade)


def test_daily_cap_selects_three_strongest_and_journals_omissions():
    shares=[0.71,0.72,0.73,0.74,0.75,0.76,0.77,0.78,0.79,0.80,0.81,0.82,0.83,0.84,0.85,0.86,0.87,0.88,0.89,0.90]
    rows=_bars(shares)
    candidates,no_trade=generate(rows,'RDSI_CONT_01','e'*64)
    assert len(candidates)==3
    assert [round(x['reported_buy_share'],2) for x in candidates]==[0.87,0.88,0.89] or sorted(x['reported_buy_share'] for x in candidates)==[0.87,0.88,0.89]
    assert sum(x['reason']=='NO_TRADE_DAILY_CAP' for x in no_trade)==3


def test_next_bar_gap_is_rejected():
    rows=_bars([0.75]*16); rows[15]['open_time']+=900
    candidates,no_trade=generate(rows,'RDSI_CONT_01','f'*64)
    assert any(x['reason']=='NO_TRADE_NEXT_BAR_NOT_CONTIGUOUS' for x in no_trade)


def test_future_bars_do_not_change_prior_atr_or_candidate():
    rows=_bars([0.75]*18)
    a,_=generate(rows[:16],'RDSI_CONT_01','1'*64)
    b,_=generate(rows,'RDSI_CONT_01','1'*64)
    ca=next(x for x in a if x['signal_open_time']==rows[14]['open_time'])
    cb=next(x for x in b if x['signal_open_time']==rows[14]['open_time'])
    assert ca['atr14_at_signal']==cb['atr14_at_signal']
    assert ca['stop_loss']==cb['stop_loss'] and ca['take_profit']==cb['take_profit']


def test_journal_contains_candidates_and_no_trade_events():
    rows=_bars([0.75]*16)
    c,n=generate(rows,'RDSI_CONT_01','2'*64)
    s=journal_jsonl(c,n)
    assert '"event_type": "CANDIDATE"' in s and '"event_type": "NO_TRADE"' in s


def test_invalid_manifest_hash_and_hypothesis_fail_closed():
    with pytest.raises(ValueError,match='MANIFEST_SHA256_INVALID'):
        generate(_bars([0.75]*16),'RDSI_CONT_01','bad')
    with pytest.raises(ValueError,match='UNKNOWN_HYPOTHESIS'):
        generate(_bars([0.75]*16),'RDSI_OTHER','a'*64)


def test_every_no_trade_has_manifest_bound_event_id():
    rows=_bars([0.55]*16)
    _,no_trade=generate(rows,'RDSI_CONT_01','3'*64)
    assert no_trade
    assert all(len(x['event_id'])==64 and x['data_manifest_sha256']=='3'*64 for x in no_trade)


def test_duplicate_bar_times_and_invalid_share_fail_closed():
    rows=_bars([0.75]*16)
    rows[1]['open_time']=rows[0]['open_time']
    with pytest.raises(ValueError,match='DUPLICATE_BAR_OPEN_TIME'):
        generate(rows,'RDSI_CONT_01','4'*64)
    rows=_bars([0.75]*16); rows[14]['reported_buy_share']=1.2
    with pytest.raises(ValueError,match='BUY_SHARE_OUT_OF_RANGE'):
        generate(rows,'RDSI_CONT_01','4'*64)


def test_volume_reconciliation_failed_bar_never_becomes_candidate():
    rows=_bars([0.75]*16)
    rows[14]['reported_side_quality']='SIDE_VOLUME_RECONCILIATION_FAILED'
    candidates,no_trade=generate(rows,'RDSI_CONT_01','5'*64)
    assert all(x['signal_open_time']!=rows[14]['open_time'] for x in candidates)
    assert any(x['signal_open_time']==rows[14]['open_time'] and x['reason']=='NO_TRADE_SIDE_VOLUME_RECONCILIATION_FAILED' for x in no_trade)
