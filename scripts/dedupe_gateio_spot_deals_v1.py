#!/usr/bin/env python3
"""Normalize repeated Gate deal IDs while preserving explicit side ambiguity."""
from __future__ import annotations
import argparse, calendar, gzip, hashlib, json, os, tempfile
from pathlib import Path


def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def month_bounds(month: str) -> tuple[float,float]:
    year=int(month[:4]); mon=int(month[4:6])
    start=calendar.timegm((year,mon,1,0,0,0))
    end=calendar.timegm((year+1,1,1,0,0,0)) if mon==12 else calendar.timegm((year,mon+1,1,0,0,0))
    return float(start),float(end)


def dedupe_month(source: Path, destination: Path, month: str) -> dict:
    start,end=month_bounds(month)
    destination.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp_name=tempfile.mkstemp(prefix=destination.name+'.',suffix='.partial',dir=destination.parent); os.close(fd); tmp=Path(tmp_name)
    group=[]; current_id=None; direction=None; previous_unique_id=None
    rows=unique=duplicates=exact_removed=opposite_removed=ambiguous_deals=0
    total_volume=ambiguous_volume=0.0
    side_rows={'1':0,'2':0}; side_volume={'1':0.0,'2':0.0}
    duplicate_journal=[]; ambiguous_journal=[]
    try:
        with gzip.open(source,'rb') as inp, tmp.open('wb') as raw_out:
            with gzip.GzipFile(fileobj=raw_out,mode='wb',mtime=0,compresslevel=6) as out:
                def flush_group(g):
                    nonlocal unique,duplicates,exact_removed,opposite_removed,ambiguous_deals,total_volume,ambiguous_volume
                    if not g:return
                    first=g[0]; first_fields=first['fields']; first_line=first['line']; first_row=first['row']
                    triples={(x['fields'][0],x['fields'][2],x['fields'][3]) for x in g}
                    sides={x['fields'][4] for x in g}
                    if len(triples)!=1:
                        raise ValueError(f'GATE_DEAL_DUPLICATE_ID_CONFLICTING_FIELDS:{month}:{first_fields[1]}:{[x["row"] for x in g]}')
                    if len(sides)>1:
                        ambiguous_deals+=1; ambiguous_volume+=float(first_fields[3])
                        ambiguous_journal.append({'month':month,'deal_id':int(first_fields[1]),'timestamp':float(first_fields[0]),'price':float(first_fields[2]),'amount':float(first_fields[3]),'side_codes':sorted(int(s) for s in sides),'kept_side_code':int(first_fields[4]),'kept_row':first_row,'row_numbers':[x['row'] for x in g],'bar_open_time':int(float(first_fields[0])//900)*900})
                    else:
                        side=str(first_fields[4]); side_rows[side]+=1; side_volume[side]+=float(first_fields[3])
                    out.write(first_line+b'\n'); unique+=1; total_volume+=float(first_fields[3])
                    for extra in g[1:]:
                        duplicates+=1
                        same=extra['fields']==first_fields
                        typ='EXACT_DUPLICATE' if same else 'OPPOSITE_SIDE_SAME_TRADE'
                        if same: exact_removed+=1
                        else: opposite_removed+=1
                        duplicate_journal.append({'month':month,'deal_id':int(first_fields[1]),'duplicate_type':typ,'kept_row':first_row,'duplicate_row':extra['row'],'row_sha256':hashlib.sha256(extra['line']).hexdigest()})
                for row_no,line in enumerate(inp,1):
                    line=line.rstrip(b'\r\n')
                    if not line: continue
                    fields=line.split(b',')
                    if len(fields)!=5: raise ValueError(f'GATE_DEAL_ROW_FIELD_COUNT_INVALID:{month}:{row_no}:{len(fields)}')
                    try:
                        ts=float(fields[0]); deal_id=int(fields[1]); price=float(fields[2]); amount=float(fields[3]); side=int(fields[4])
                    except Exception as exc: raise ValueError(f'GATE_DEAL_ROW_PARSE_INVALID:{month}:{row_no}') from exc
                    if not (start<=ts<end) or price<=0 or amount<=0 or side not in (1,2):
                        raise ValueError(f'GATE_DEAL_ROW_VALUE_INVALID:{month}:{row_no}')
                    rows+=1
                    if current_id is not None and deal_id!=current_id:
                        step=1 if deal_id>current_id else -1
                        if direction is None: direction=step
                        elif step!=direction: raise ValueError(f'GATE_DEAL_ID_ORDER_NOT_MONOTONIC:{month}:{row_no}:{current_id}->{deal_id}')
                        flush_group(group); group=[]
                    group.append({'row':row_no,'line':line,'fields':[x.decode('ascii') for x in fields]})
                    current_id=deal_id
                flush_group(group)
        os.replace(tmp,destination)
    except Exception:
        tmp.unlink(missing_ok=True); raise
    return {
      'month':month,'source_file':source.name,'source_sha256':sha256(source),
      'deduplicated_file':destination.name,'deduplicated_sha256':sha256(destination),
      'input_rows':rows,'unique_deal_ids':unique,'duplicate_rows_removed':duplicates,
      'exact_duplicate_rows_removed':exact_removed,'opposite_side_rows_removed':opposite_removed,
      'ambiguous_side_deal_count':ambiguous_deals,'ambiguous_side_base_volume':ambiguous_volume,
      'unique_total_base_volume':total_volume,'reported_side_unique_trade_rows':side_rows,
      'reported_side_base_volume_unambiguous':side_volume,
      'id_order':'ASCENDING' if direction==1 else 'DESCENDING' if direction==-1 else 'SINGLE_ROW',
      'role_semantics':'UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE',
      'duplicate_journal':duplicate_journal,'ambiguous_side_journal':ambiguous_journal,
    }


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--raw-dir',required=True,type=Path); ap.add_argument('--output-dir',required=True,type=Path); ap.add_argument('--months',required=True,nargs='+'); args=ap.parse_args()
    records=[]; duplicate_journal=[]; ambiguous_journal=[]
    for month in args.months:
        src=args.raw_dir/f'BTC_USDT-{month}.csv.gz'
        if not src.is_file(): raise SystemExit(f'RAW_ARCHIVE_MISSING:{month}')
        dst=args.output_dir/f'BTC_USDT-{month}.csv.gz'
        record=dedupe_month(src,dst,month)
        duplicate_journal.extend(record.pop('duplicate_journal')); ambiguous_journal.extend(record.pop('ambiguous_side_journal'))
        records.append(record); print(json.dumps(record,sort_keys=True),flush=True)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    manifest={'schema':'hes.gateio_reported_side_dedup_manifest.v2','source':'Gate.io official SPOT historical deals archive','role_semantics':'UNVERIFIED_PUBLIC_ENDPOINT_OMITS_ROLE','months':records}
    mp=args.output_dir/'dedupe_manifest.json'; mp.write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
    jp=args.output_dir/'duplicate_removal_journal.jsonl'; jp.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in duplicate_journal))
    apath=args.output_dir/'ambiguous_side_journal.jsonl'; apath.write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in ambiguous_journal))
    print(json.dumps({'manifest':str(mp),'manifest_sha256':sha256(mp),'duplicate_journal':str(jp),'ambiguous_side_journal':str(apath),'duplicate_rows_removed':len(duplicate_journal),'ambiguous_side_deals':len(ambiguous_journal)},sort_keys=True))

if __name__=='__main__': main()
