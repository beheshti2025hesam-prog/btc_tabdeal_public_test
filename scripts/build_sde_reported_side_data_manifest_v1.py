#!/usr/bin/env python3
"""Build immutable, hash-pinned SDE-02 data manifest from joined canonical candles."""
from __future__ import annotations
import argparse,calendar,hashlib,json
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path


def sha256(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()


def expected_months():
 return [f'{y}{m:02d}' for y in range(2021,2025) for m in range(1,13)]


def build(legacy_manifest:Path,new_aggregate_manifest:Path,dedupe_manifest:Path,
          legacy_joined:Path,new_joined:Path,legacy_normalized:Path,new_normalized:Path,
          legacy_aggregated:Path,new_aggregated:Path,legacy_raw:Path,new_raw:Path,
          canonical_file:Path,output:Path)->dict:
 lm=json.loads(legacy_manifest.read_text()); nm=json.loads(new_aggregate_manifest.read_text()); dm=json.loads(dedupe_manifest.read_text())
 expected=expected_months(); dedupe={x['month']:x for x in dm['months']}
 canonical={}
 for line in canonical_file.open():
  if line.strip():
   x=json.loads(line); canonical[int(x['open_time'])]=x
 months=[]; total=Counter(); all_bars=0; scoring_bars=0
 for m in expected:
  legacy=m<'202304'
  agg_manifest=lm if legacy else nm
  joined_dir=legacy_joined if legacy else new_joined
  normalized_dir=legacy_normalized if legacy else new_normalized
  aggregated_dir=legacy_aggregated if legacy else new_aggregated
  raw_dir=legacy_raw if legacy else new_raw
  rec=agg_manifest['months'].get(m)
  if rec is None: raise ValueError(f'MONTH_MISSING_FROM_AGGREGATE_MANIFEST:{m}')
  joined=joined_dir/f'BTC_USDT-{m}-15m.jsonl'
  normalized=normalized_dir/f'BTC_USDT-{m}-15m.jsonl'
  aggregated=aggregated_dir/rec['candles_file']
  raw=raw_dir/f'BTC_USDT-{m}.csv.gz'
  for p in (joined,normalized,aggregated,raw):
   if not p.is_file(): raise ValueError(f'REQUIRED_MONTH_FILE_MISSING:{m}:{p}')
  if sha256(aggregated)!=rec['candles_sha256']: raise ValueError(f'AGGREGATED_CANDLE_HASH_MISMATCH:{m}')
  if sha256(raw)!=rec['raw_compressed_sha256']: raise ValueError(f'RAW_ARCHIVE_HASH_MISMATCH:{m}')
  expected_bars=calendar.monthrange(int(m[:4]),int(m[4:]))[1]*96
  local=Counter(); joined_hash=sha256(joined); normalized_hash=sha256(normalized)
  rows=[]; seen=set()
  for line in joined.open():
   if not line.strip(): continue
   x=json.loads(line); t=int(x['open_time'])
   if t in seen: raise ValueError(f'DUPLICATE_JOINED_BAR:{m}:{t}')
   seen.add(t); c=canonical.get(t)
   if c is None: raise ValueError(f'CANONICAL_BAR_MISSING:{m}:{t}')
   if any(float(x[k])!=float(c[k]) for k in ('open','high','low','close','volume')): raise ValueError(f'CANONICAL_PRICE_JOIN_MISMATCH:{m}:{t}')
   delta=float(x['side_volume_reconciliation_delta'])
   quality=x['reported_side_quality']
   if quality=='REPORTED_SIDE_ONLY':
    if abs(delta)>2e-5: raise ValueError(f'ELIGIBLE_SIDE_VOLUME_NOT_RECONCILED:{m}:{t}')
    local['eligible_bars']+=1
   if 'AMBIGUOUS_SIDE_TRADE_PRESENT' in quality: local['ambiguous_side_bars']+=1
   if 'SIDE_VOLUME_RECONCILIATION_FAILED' in quality: local['volume_reconciliation_failures']+=1
   if float(x['deal_archive_open'])!=float(c['open']) or float(x['deal_archive_close'])!=float(c['close']): local['deal_archive_open_close_mismatches']+=1
   if float(x['deal_archive_high'])!=float(c['high']) or float(x['deal_archive_low'])!=float(c['low']): local['deal_archive_high_low_mismatches']+=1
   if abs(delta)>2e-5: local['nonzero_side_volume_delta_bars']+=1
   rows.append(x)
  if len(rows)!=expected_bars or len(rows)!=rec['candle_count']: raise ValueError(f'JOINED_BAR_COUNT_MISMATCH:{m}:{len(rows)}:{expected_bars}')
  if m<'202103': local['warmup_only_bars']=len(rows)
  else: scoring_bars+=local['eligible_bars']
  all_bars+=len(rows); total.update(local)
  dedupe_rec=dedupe.get(m)
  original_raw_sha=dedupe_rec['source_sha256'] if dedupe_rec else (sha256(raw) if legacy else sha256(raw))
  months.append({'month':m,'bars':len(rows),'joined_sha256':joined_hash,'normalized_side_sha256':normalized_hash,
    'aggregated_candles_sha256':sha256(aggregated),'aggregator_raw_sha256':sha256(raw),
    'original_source_archive_sha256':original_raw_sha,
    'duplicate_rows_removed':dedupe_rec['duplicate_rows_removed'] if dedupe_rec else 0,
    'ambiguous_side_deal_count':dedupe_rec['ambiguous_side_deal_count'] if dedupe_rec else 0,
    'ambiguous_side_base_volume':dedupe_rec['ambiguous_side_base_volume'] if dedupe_rec else 0.0,
    'quality':dict(local)})
 result={'schema':'hes.sde_reported_side_data_manifest.v1','status':'READY_FOR_PREREGISTRATION_WITH_EXCLUDED_BARS',
  'symbol':'BTC_USDT','venue':'Gate.io Spot','bar_interval_seconds':900,
  'source_window_utc':['2021-01-01T00:00:00Z','2024-12-31T23:59:59Z'],
  'discovery_window_utc':['2021-03-01T00:00:00Z','2024-12-31T23:59:59Z'],
  'untouched_oos_claim':False,'2025_2026_historical_data_used':False,
  'price_source':'Canonical Gate.io public spot 15m candles; deal-derived OHLC is diagnostic only.',
  'side_source':'Gate.io historical SPOT deals archive; side=1:sell, side=2:buy.',
  'side_role_semantics':'UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE; do not describe as aggressor/taker flow or true OFI.',
  'canonical_15m_file_sha256':sha256(canonical_file),
  'legacy_source_manifest_sha256':sha256(legacy_manifest),'new_aggregate_manifest_sha256':sha256(new_aggregate_manifest),
  'dedupe_manifest_sha256':sha256(dedupe_manifest),
  'duplicate_removal_journal_sha256':sha256(dedupe_manifest.parent/'duplicate_removal_journal.jsonl'),
  'ambiguous_side_journal_sha256':sha256(dedupe_manifest.parent/'ambiguous_side_journal.jsonl'),
  'total_bars':all_bars,'scoring_window_eligible_bars':scoring_bars,
  'quality_totals':dict(total),'excluded_bars':total['ambiguous_side_bars']+total['volume_reconciliation_failures'],
  'monthly_files':months}
 output.parent.mkdir(parents=True,exist_ok=True); output.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
 return result


def main():
 ap=argparse.ArgumentParser()
 for name in ('legacy-manifest','new-aggregate-manifest','dedupe-manifest','legacy-joined','new-joined','legacy-normalized','new-normalized','legacy-aggregated','new-aggregated','legacy-raw','new-raw','canonical-file','output'):
  ap.add_argument('--'+name,required=True,type=Path)
 a=ap.parse_args()
 r=build(a.legacy_manifest,a.new_aggregate_manifest,a.dedupe_manifest,a.legacy_joined,a.new_joined,a.legacy_normalized,a.new_normalized,a.legacy_aggregated,a.new_aggregated,a.legacy_raw,a.new_raw,a.canonical_file,a.output)
 print(json.dumps({'status':r['status'],'total_bars':r['total_bars'],'scoring_window_eligible_bars':r['scoring_window_eligible_bars'],'quality_totals':r['quality_totals'],'output':str(a.output),'sha256':sha256(a.output)},sort_keys=True))

if __name__=='__main__': main()
