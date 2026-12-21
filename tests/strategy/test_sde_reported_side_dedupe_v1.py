import gzip
import sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from dedupe_gateio_spot_deals_v1 import dedupe_month


def _gz(path: Path, rows):
    with gzip.open(path, 'wb') as f:
        for row in rows:
            f.write((','.join(map(str,row))+'\n').encode())


def _rows(path):
    with gzip.open(path,'rt') as f: return f.read().splitlines()


def test_exact_duplicate_ids_removed_and_side_volume_preserved(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.1','10','70000.0','0.1','2'],['1711929600.1','10','70000.0','0.1','2'],['1711929600.2','11','70001.0','0.2','1']])
    r=dedupe_month(src,dst,'202404')
    assert r['input_rows']==3 and r['unique_deal_ids']==2 and r['duplicate_rows_removed']==1
    assert r['exact_duplicate_rows_removed']==1 and r['ambiguous_side_deal_count']==0
    assert len(_rows(dst))==2 and r['reported_side_base_volume_unambiguous']=={'1':0.2,'2':0.1}


def test_opposite_side_same_trade_is_counted_once_and_marked_ambiguous(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.1','10','70000.0','0.1','2'],['1711929600.1','10','70000.0','0.1','1']])
    r=dedupe_month(src,dst,'202404')
    assert r['unique_deal_ids']==1 and r['duplicate_rows_removed']==1
    assert r['opposite_side_rows_removed']==1 and r['ambiguous_side_deal_count']==1
    assert r['ambiguous_side_base_volume']==0.1
    assert r['reported_side_base_volume_unambiguous']=={'1':0.0,'2':0.0}
    assert len(_rows(dst))==1


def test_dedupe_rejects_conflicting_price_or_amount_for_same_id(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.1','10','70000.0','0.1','2'],['1711929600.1','10','70001.0','0.1','2']])
    with pytest.raises(ValueError,match='CONFLICTING_FIELDS'):
        dedupe_month(src,dst,'202404')


def test_dedupe_rejects_non_monotonic_trade_ids(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.1','10','70000.0','0.1','2'],['1711929600.2','12','70001.0','0.1','1'],['1711929600.3','11','70002.0','0.1','2']])
    with pytest.raises(ValueError,match='ID_ORDER_NOT_MONOTONIC'):
        dedupe_month(src,dst,'202404')


def test_dedupe_rejects_unknown_side_code(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.1','10','70000.0','0.1','3']])
    with pytest.raises(ValueError,match='ROW_VALUE_INVALID'):
        dedupe_month(src,dst,'202404')


def test_dedupe_supports_descending_archive_id_order(tmp_path):
    src=tmp_path/'BTC_USDT-202404.csv.gz'; dst=tmp_path/'out.csv.gz'
    _gz(src,[['1711929600.3','12','70002.0','0.1','2'],['1711929600.2','11','70001.0','0.2','1'],['1711929600.2','11','70001.0','0.2','1'],['1711929600.1','10','70000.0','0.1','2']])
    r=dedupe_month(src,dst,'202404')
    assert r['id_order']=='DESCENDING'
    assert r['input_rows']==4 and r['unique_deal_ids']==3 and r['duplicate_rows_removed']==1
