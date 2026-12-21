#!/usr/bin/env python3
"""Rename unverified Gate deal-side aggregates and isolate ambiguous-side volume."""
from __future__ import annotations
import argparse, json
from collections import defaultdict
from pathlib import Path


def normalize_rows(candle_path: Path, ambiguity_path: Path, output_path: Path, month: str | None = None) -> dict:
    ambiguous_buy=defaultdict(float); ambiguous_sell=defaultdict(float); ambiguous_ids=defaultdict(int)
    if ambiguity_path.exists():
        for line in ambiguity_path.open():
            if not line.strip(): continue
            x=json.loads(line)
            if month is not None and x.get('month') != month: continue
            t=int(x['bar_open_time']); amount=float(x['amount']); side=int(x['kept_side_code'])
            if side==2: ambiguous_buy[t]+=amount
            elif side==1: ambiguous_sell[t]+=amount
            else: raise ValueError(f'AMBIGUOUS_SIDE_CODE_INVALID:{side}')
            ambiguous_ids[t]+=1
    output_path.parent.mkdir(parents=True,exist_ok=True)
    bars=ambiguous_bars=0; total_ambiguous=0.0; seen_ambiguous=set()
    with output_path.open('w') as out:
        for line in candle_path.open():
            if not line.strip(): continue
            x=json.loads(line); t=int(x['open_time'])
            buy=float(x.pop('taker_buy_base_volume')); sell=float(x.pop('taker_sell_base_volume'))
            amb_buy=ambiguous_buy.get(t,0.0); amb_sell=ambiguous_sell.get(t,0.0)
            if amb_buy+amb_sell>0: seen_ambiguous.add(t)
            if buy+1e-12<amb_buy or sell+1e-12<amb_sell:
                raise ValueError(f'AMBIGUOUS_SIDE_VOLUME_EXCEEDS_ASSIGNED_SIDE:{t}')
            buy-=amb_buy; sell-=amb_sell; unclassified=amb_buy+amb_sell
            if abs((buy+sell+unclassified)-float(x['volume']))>2e-5:
                raise ValueError(f'REPORTED_SIDE_VOLUME_CONSERVATION_FAILED:{t}')
            quality='AMBIGUOUS_SIDE_TRADE_PRESENT' if unclassified>0 else 'REPORTED_SIDE_ONLY'
            x['reported_buy_side_base_volume']=buy
            x['reported_sell_side_base_volume']=sell
            x['unclassified_side_base_volume']=unclassified
            x['ambiguous_side_deal_count']=ambiguous_ids.get(t,0)
            x['reported_side_quality']=quality
            # Never compute a directional share on a bar whose side assignment is ambiguous.
            x['reported_buy_share']=buy/(buy+sell) if buy+sell>0 and unclassified==0 else None
            x['reported_side_imbalance']=((buy-sell)/(buy+sell)) if buy+sell>0 and unclassified==0 else None
            x['reported_side_role_semantics']='UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE'
            out.write(json.dumps(x,sort_keys=True)+'\n'); bars+=1
            if unclassified>0: ambiguous_bars+=1; total_ambiguous+=unclassified
    if set(ambiguous_buy)|set(ambiguous_sell) != seen_ambiguous:
        missing=sorted((set(ambiguous_buy)|set(ambiguous_sell))-seen_ambiguous)
        raise ValueError(f'AMBIGUOUS_SIDE_BAR_MISSING_FROM_CANDLES:{missing[:5]}')
    return {'bars':bars,'ambiguous_bars':ambiguous_bars,'ambiguous_base_volume':total_ambiguous}


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--candles',required=True,type=Path); ap.add_argument('--ambiguity-journal',required=True,type=Path); ap.add_argument('--output',required=True,type=Path); ap.add_argument('--month'); args=ap.parse_args()
    print(json.dumps(normalize_rows(args.candles,args.ambiguity_journal,args.output,args.month),sort_keys=True))

if __name__=='__main__': main()
