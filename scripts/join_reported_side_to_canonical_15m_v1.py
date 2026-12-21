#!/usr/bin/env python3
"""Join Gate reported-side volumes to canonical Gate 15m OHLC; fail closed on coverage gaps."""
from __future__ import annotations
import argparse,json
from datetime import datetime, timezone
from pathlib import Path


def join_month(side_path:Path,canonical_path:Path,output_path:Path,month:str)->dict:
    side={}
    for line in side_path.open():
        if line.strip():
            x=json.loads(line); t=int(x['open_time'])
            if t in side: raise ValueError(f'DUPLICATE_SIDE_BAR_OPEN_TIME:{month}:{t}')
            side[t]=x
    canonical=[]
    for line in canonical_path.open():
        if not line.strip(): continue
        x=json.loads(line); t=int(x['open_time'])
        if month and datetime.fromtimestamp(t,timezone.utc).strftime('%Y%m')!=month:
            continue
        canonical.append(x)
    if len(canonical)!=len(side):
        raise ValueError(f'CANONICAL_SIDE_BAR_COUNT_MISMATCH:{month}:{len(canonical)}:{len(side)}')
    canonical_by_time={}
    for x in canonical:
        t=int(x['open_time'])
        if t in canonical_by_time: raise ValueError(f'DUPLICATE_CANONICAL_BAR_OPEN_TIME:{month}:{t}')
        canonical_by_time[t]=x
    if set(canonical_by_time)!=set(side):
        raise ValueError(f'CANONICAL_SIDE_TIMESTAMP_SET_MISMATCH:{month}')
    output_path.parent.mkdir(parents=True,exist_ok=True)
    counts={'bars':0,'deal_open_close_mismatch':0,'volume_reconciliation_failures':0,'ambiguous_side_bars':0}
    with output_path.open('w') as out:
        for t in sorted(canonical_by_time):
            c=canonical_by_time[t]; s=side[t]
            buy=float(s['reported_buy_side_base_volume']); sell=float(s['reported_sell_side_base_volume']); unknown=float(s['unclassified_side_base_volume'])
            canonical_volume=float(c['volume']); side_total=buy+sell+unknown; delta=canonical_volume-side_total
            ambiguous=int(s.get('ambiguous_side_deal_count',0))>0
            volume_bad=abs(delta)>2e-5
            reasons=[]
            if ambiguous: reasons.append('AMBIGUOUS_SIDE_TRADE_PRESENT'); counts['ambiguous_side_bars']+=1
            if volume_bad: reasons.append('SIDE_VOLUME_RECONCILIATION_FAILED'); counts['volume_reconciliation_failures']+=1
            deal_ohlc_mismatch=any(float(s[k])!=float(c[k]) for k in ('open','high','low','close'))
            if float(s['open'])!=float(c['open']) or float(s['close'])!=float(c['close']): counts['deal_open_close_mismatch']+=1
            quality='REPORTED_SIDE_ONLY' if not reasons else '+'.join(reasons)
            row={
              'schema':'hes.gateio_reported_side_canonical_15m.v1','source':'gateio_public_spot',
              'symbol':'BTC_USDT','timeframe':'15m','open_time':t,'close_time':int(c['close_time']),
              'open':c['open'],'high':c['high'],'low':c['low'],'close':c['close'],'volume':c['volume'],
              'quote_volume':c.get('quote_volume'),'trade_count':c.get('trade_count'),
              'reported_buy_side_base_volume':buy,'reported_sell_side_base_volume':sell,
              'unclassified_side_base_volume':unknown,'ambiguous_side_deal_count':int(s.get('ambiguous_side_deal_count',0)),
              'reported_buy_share':buy/(buy+sell) if not reasons and buy+sell>0 else None,
              'reported_side_imbalance':(buy-sell)/(buy+sell) if not reasons and buy+sell>0 else None,
              'reported_side_quality':quality,'quality_reasons':reasons,
              'side_volume_reconciliation_delta':delta,'deal_archive_ohlc_mismatch':deal_ohlc_mismatch,
              'deal_archive_open':s['open'],'deal_archive_high':s['high'],'deal_archive_low':s['low'],'deal_archive_close':s['close'],
              'deal_archive_volume':s['volume'],'side_source_raw_sha256':s.get('raw_source_sha256'),
              'canonical_source_raw_sha256':c.get('raw_source_sha256'),
              'reported_side_role_semantics':'UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE'
            }
            out.write(json.dumps(row,sort_keys=True)+'\n'); counts['bars']+=1
    return counts


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--side-candles',required=True,type=Path); ap.add_argument('--canonical-candles',required=True,type=Path); ap.add_argument('--output',required=True,type=Path); ap.add_argument('--month',required=True); a=ap.parse_args()
    print(json.dumps(join_month(a.side_candles,a.canonical_candles,a.output,a.month),sort_keys=True))

if __name__=='__main__': main()
