"""Idempotent append-only journal for IMR-02."""
from __future__ import annotations
import fcntl,json,os
from hashlib import sha256
from pathlib import Path
from typing import Iterable,Mapping

def _canonical(row): return json.dumps(row,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
def append_imr02_events(path:str|Path,events:Iterable[Mapping])->dict:
    target=Path(path); target.parent.mkdir(parents=True,exist_ok=True); lock_path=target.with_suffix(target.suffix+'.lock')
    appended=duplicates=0
    with lock_path.open('a+b') as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX); existing={}
        if target.exists():
            for line in target.read_text(encoding='utf-8').splitlines():
                if not line.strip(): continue
                row=json.loads(line); eid=row.get('event_id')
                if not isinstance(eid,str): raise ValueError('IMR02_EXISTING_EVENT_ID_INVALID')
                digest=sha256(_canonical(row)).hexdigest()
                if eid in existing and existing[eid]!=digest: raise ValueError('IMR02_EXISTING_ID_CONFLICT')
                existing[eid]=digest
        with target.open('a',encoding='utf-8') as out:
            for event in events:
                row=dict(event); eid=row.get('event_id')
                if not isinstance(eid,str) or not eid: raise ValueError('IMR02_EVENT_ID_REQUIRED')
                digest=sha256(_canonical(row)).hexdigest()
                if eid in existing:
                    if existing[eid]!=digest: raise ValueError('IMR02_IDEMPOTENCY_CONFLICT')
                    duplicates+=1; continue
                out.write(_canonical(row).decode()+'\n'); existing[eid]=digest; appended+=1
            out.flush(); os.fsync(out.fileno())
        fcntl.flock(lock.fileno(),fcntl.LOCK_UN)
    return {'appended':appended,'duplicates':duplicates,'total_unique_events':len(existing)}
