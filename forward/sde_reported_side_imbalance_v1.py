"""Frozen SDE-02 reported-side imbalance candidate generator; research-only."""
from __future__ import annotations
import hashlib, json, math
from collections import defaultdict
from typing import Iterable

HYPOTHESES={"RDSI_CONT_01","RDSI_INV_01"}
BUY_THRESHOLD=0.70
SELL_THRESHOLD=0.30
MAX_CANDIDATES_PER_UTC_DAY=3
STOP_ATR_MULTIPLE=3.0
TARGET_ATR_MULTIPLE=2.0
MAX_HOLD_BARS=8
BAR_SECONDS=900


def _atr14(rows: list[dict]) -> list[float|None]:
    tr=[]
    for i,x in enumerate(rows):
        high=float(x['high']); low=float(x['low'])
        prev_close=float(rows[i-1]['close']) if i else float(x['close'])
        tr.append(max(high-low,abs(high-prev_close),abs(low-prev_close)))
    out=[None]*len(rows)
    if len(rows)<14:return out
    value=sum(tr[:14])/14.0
    out[13]=value
    for i in range(14,len(rows)):
        value=(value*13.0+tr[i])/14.0
        out[i]=value
    return out


def _event_id(kind: str, hypothesis_id: str, ts: int, manifest_sha256: str) -> str:
    raw=f"{kind}|{hypothesis_id}|BTC_USDT|{ts}|{manifest_sha256}".encode()
    return hashlib.sha256(raw).hexdigest()


def generate(rows: Iterable[dict], hypothesis_id: str, data_manifest_sha256: str) -> tuple[list[dict],list[dict]]:
    if hypothesis_id not in HYPOTHESES: raise ValueError('SDE02_UNKNOWN_HYPOTHESIS')
    if len(data_manifest_sha256)!=64 or any(c not in '0123456789abcdef' for c in data_manifest_sha256):
        raise ValueError('SDE02_DATA_MANIFEST_SHA256_INVALID')
    data=sorted((dict(x) for x in rows),key=lambda x:int(x['open_time']))
    timestamps=[int(x['open_time']) for x in data]
    if len(set(timestamps))!=len(timestamps): raise ValueError('SDE02_DUPLICATE_BAR_OPEN_TIME')
    for x in data:
        share=x.get('reported_buy_share')
        if share is not None and (not math.isfinite(float(share)) or not 0.0<=float(share)<=1.0):
            raise ValueError('SDE02_REPORTED_BUY_SHARE_OUT_OF_RANGE')
    atrs=_atr14(data)
    daily=[]; no_trade=[]
    def reject(ts: int, reason: str, **extra):
        no_trade.append({'hypothesis_id':hypothesis_id,'signal_open_time':ts,'event_id':_event_id('NO_TRADE',hypothesis_id,ts,data_manifest_sha256),
          'data_manifest_sha256':data_manifest_sha256,'decision':'NO_TRADE','reason':reason,
          'role_semantics':'REPORTED_SIDE_ONLY_ROLE_UNVERIFIED',**extra})
    for i,x in enumerate(data):
        ts=int(x['open_time']); share=x.get('reported_buy_share')
        reason=None; side_event=None
        quality=str(x.get('reported_side_quality',''))
        if 'SIDE_VOLUME_RECONCILIATION_FAILED' in quality:
            reason='NO_TRADE_SIDE_VOLUME_RECONCILIATION_FAILED'
        elif 'AMBIGUOUS_SIDE_TRADE_PRESENT' in quality or int(x.get('ambiguous_side_deal_count',0))>0:
            reason='NO_TRADE_SIDE_AMBIGUOUS'
        elif quality!='REPORTED_SIDE_ONLY':
            reason='NO_TRADE_SIDE_QUALITY_BLOCKED'
        elif share is None or not math.isfinite(float(share)):
            reason='NO_TRADE_SIDE_SHARE_MISSING'
        elif float(share)>=BUY_THRESHOLD: side_event='BUY_SIDE'
        elif float(share)<=SELL_THRESHOLD: side_event='SELL_SIDE'
        else: reason='NO_TRADE_BELOW_IMBALANCE_THRESHOLD'
        if reason:
            reject(ts,reason,reported_buy_share=share,reported_side_quality=quality,ambiguous_side_deal_count=int(x.get('ambiguous_side_deal_count',0)))
            continue
        if i+1>=len(data) or int(data[i+1]['open_time'])-ts!=BAR_SECONDS:
            reject(ts,'NO_TRADE_NEXT_BAR_NOT_CONTIGUOUS',reported_buy_share=share)
            continue
        if atrs[i] is None or not math.isfinite(atrs[i]) or atrs[i]<=0:
            reject(ts,'NO_TRADE_ATR_WARMUP_OR_INVALID',reported_buy_share=share)
            continue
        if hypothesis_id=='RDSI_CONT_01':
            direction='LONG' if side_event=='BUY_SIDE' else 'SHORT'
        else:
            direction='SHORT' if side_event=='BUY_SIDE' else 'LONG'
        entry=float(data[i+1]['open']); risk=STOP_ATR_MULTIPLE*atrs[i]; reward=TARGET_ATR_MULTIPLE*atrs[i]
        if direction=='LONG': stop=entry-risk; target=entry+reward
        else: stop=entry+risk; target=entry-reward
        daily.append({'hypothesis_id':hypothesis_id,'signal_open_time':ts,'signal_close_time':int(x.get('close_time',ts+BAR_SECONDS-1)),'utc_day':ts//86400,
          'reported_buy_share':float(share),'absolute_imbalance':abs(2.0*float(share)-1.0),
          'reported_side_event':side_event,'direction':direction,'entry_time':int(data[i+1]['open_time']),
          'entry_price':entry,'stop_loss':stop,'take_profit':target,'atr14_at_signal':atrs[i],
          'stop_atr_multiple':STOP_ATR_MULTIPLE,'target_atr_multiple':TARGET_ATR_MULTIPLE,
          'max_hold_bars':MAX_HOLD_BARS,'candidate_id':_event_id('CANDIDATE',hypothesis_id,ts,data_manifest_sha256),
          'data_manifest_sha256':data_manifest_sha256,'role_semantics':'REPORTED_SIDE_ONLY_ROLE_UNVERIFIED'})
    by_day=defaultdict(list)
    for c in daily: by_day[c['utc_day']].append(c)
    selected=[]; capped=[]
    for day,items in by_day.items():
        ranked=sorted(items,key=lambda c:(-c['absolute_imbalance'],c['signal_open_time']))
        selected.extend(ranked[:MAX_CANDIDATES_PER_UTC_DAY])
        for rank,c in enumerate(ranked[MAX_CANDIDATES_PER_UTC_DAY:],MAX_CANDIDATES_PER_UTC_DAY+1):
            reject(c['signal_open_time'],'NO_TRADE_DAILY_CAP',daily_rank=rank,absolute_imbalance=c['absolute_imbalance'],reported_buy_share=c['reported_buy_share'])
    no_trade.extend(capped)
    selected.sort(key=lambda c:c['signal_open_time']); no_trade.sort(key=lambda c:c['signal_open_time'])
    return selected,no_trade


def journal_jsonl(candidates: list[dict], no_trade: list[dict]) -> str:
    rows=[{'event_type':'CANDIDATE',**x} for x in candidates]+[{'event_type':'NO_TRADE',**x} for x in no_trade]
    rows.sort(key=lambda x:(x['signal_open_time'],x['event_type']))
    return ''.join(json.dumps(x,sort_keys=True)+'\n' for x in rows)
