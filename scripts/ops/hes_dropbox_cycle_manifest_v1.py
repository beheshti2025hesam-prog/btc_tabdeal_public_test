#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, os, sys
from pathlib import Path

def build_manifest(report_path: str, candidate_path: str, output_path: str) -> None:
    report=json.loads(Path(report_path).read_text())
    h=hashlib.sha256()
    with open(candidate_path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    manifest={
      'schema':'hes_recovery_core_manifest_v2','status':'RESTORE_TESTED',
      'archive_sha256':report['archive_sha256'],'archive_bytes':report['archive_bytes'],
      'created_at_utc':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
      'checks':report['checks'],'release_results':report['release_results'],
      'release_files_verified':report['release_files_verified'],
      'research_branch_ref':report['research_branch_ref'],'research_branch_commit':report['research_branch_commit'],
      'unsafe_paths':report['unsafe_paths'],'evidence_sample':report['evidence_sample'],
      'evidence_sha256':report['evidence_sha256'],
      'candidate_sidecar':{'name':os.path.basename(candidate_path),'sha256':h.hexdigest(),
        'bytes':os.path.getsize(candidate_path),'manifest':os.path.basename(candidate_path)+'.manifest.json',
        'checksum':os.path.basename(candidate_path)+'.sha256'}
    }
    Path(output_path).write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')

def capacity(remote_list: str, core_name: str, candidate_name: str, archive: str, candidate: str, core_json: str, cap: int) -> dict:
    items=json.loads(Path(remote_list).read_text())
    new={core_name:os.path.getsize(archive),core_name+'.sha256':os.path.getsize(archive+'.sha256'),
         core_name+'.manifest.txt':os.path.getsize(archive+'.manifest.txt'),core_name+'.manifest.json':os.path.getsize(core_json),
         candidate_name:os.path.getsize(candidate),candidate_name+'.sha256':os.path.getsize(candidate+'.sha256'),
         candidate_name+'.manifest.json':os.path.getsize(candidate+'.manifest.json')}
    old={x.get('Path'):int(x.get('Size',0)) for x in items if not x.get('IsDir')}
    current=sum(old.values())
    projected=current-sum(old.get(k,0) for k in new)+sum(new.values())
    result={'current_bytes':current,'projected_bytes':projected,'cap_bytes':cap,'new_objects':new,
            'existing_replaced_bytes':sum(old.get(k,0) for k in new)}
    print(json.dumps(result,sort_keys=True))
    if projected>cap: raise SystemExit(30)
    return result

def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build-manifest'); b.add_argument('--report',required=True); b.add_argument('--candidate',required=True); b.add_argument('--output',required=True)
    c=sub.add_parser('capacity'); c.add_argument('--remote-list',required=True); c.add_argument('--core-name',required=True); c.add_argument('--candidate-name',required=True); c.add_argument('--archive',required=True); c.add_argument('--candidate',required=True); c.add_argument('--core-json',required=True); c.add_argument('--cap',type=int,default=400_000_000)
    a=ap.parse_args()
    if a.cmd=='build-manifest': build_manifest(a.report,a.candidate,a.output)
    else: capacity(a.remote_list,a.core_name,a.candidate_name,a.archive,a.candidate,a.core_json,a.cap)
if __name__=='__main__': main()
