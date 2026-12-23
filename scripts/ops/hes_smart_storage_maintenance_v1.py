#!/usr/bin/env python3
"""HES IDLM -> dependency-aware cleanup audit -> 5 GB storage plan + safe cache maintenance.
Only stale /tmp pip build artifacts are eligible for automatic removal. Unknown/project data stays KEEP.
"""
from __future__ import annotations
import datetime as dt, json, os, pathlib, shutil, subprocess, sys, time
LIB=pathlib.Path('/usr/local/lib/hes-storage-v1')
EVID=pathlib.Path('/srv/hes-evidence/operations/storage-lifecycle')
TMP=pathlib.Path('/tmp')

def run(cmd, *, check=True, timeout=900):
    p=subprocess.run(cmd,text=True,capture_output=True,timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f"command failed rc={p.returncode}: {cmd[0]}: {p.stderr[-1200:]}")
    return p

def pip_temp_cleanup(out: pathlib.Path):
    now=time.time(); cutoff=now-86400; removed=[]; kept=[]
    # Refuse the cache cleanup if a package build/install process is active.
    proc=run(['pgrep','-af',r'(^|/)(pip|pip3)( |$)|pip\._internal|build_wheel|setup\.py'],check=False)
    active=[x for x in proc.stdout.splitlines() if 'hes-smart-storage-maintenance' not in x]
    if active:
        return {'status':'SKIPPED_ACTIVE_BUILD','active_processes':active[:20],'removed':[],'freed_bytes':0}
    for p in sorted(TMP.iterdir()):
        try:
            if not p.name.startswith('pip-') or not p.is_dir() or p.is_symlink(): continue
            st=p.lstat()
            if st.st_mtime>=cutoff: continue
            if st.st_dev != TMP.stat().st_dev: continue
            opened=run(['lsof','+D',str(p)],check=False,timeout=30)
            if opened.stdout.strip():
                kept.append({'path':str(p),'reason':'open_file_handle'}); continue
            du=run(['du','-sxB1',str(p)],timeout=60)
            size=int(du.stdout.split()[0])
            # Revalidate exact direct-child path, type, age, and open handles immediately before removal.
            st2=p.lstat()
            if p.parent!=TMP or p.is_symlink() or not p.is_dir() or st2.st_mtime>=cutoff:
                kept.append({'path':str(p),'reason':'changed_during_audit'}); continue
            opened=run(['lsof','+D',str(p)],check=False,timeout=30)
            if opened.stdout.strip():
                kept.append({'path':str(p),'reason':'open_file_handle_on_recheck'}); continue
            shutil.rmtree(p)
            removed.append({'path':str(p),'bytes':size})
        except Exception as e:
            kept.append({'path':str(p),'reason':type(e).__name__})
    return {'status':'PASS','removed':removed,'kept':kept,'freed_bytes':sum(x['bytes'] for x in removed),'policy':'Only /tmp direct-child pip-* directories older than 24h; no active pip/build process and no open handles.'}

def filesystem_resize_preflight(*, stats=None, target_gb: int = 40, reserve_gb: int = 10):
    """Capacity-only preflight; never authorizes an online or offline resize."""
    stats = stats or os.statvfs("/")
    total = int(stats.f_blocks * stats.f_frsize)
    used = int((stats.f_blocks - stats.f_bfree) * stats.f_frsize)
    available = int(stats.f_bavail * stats.f_frsize)
    target = int(target_gb * 1_000_000_000)
    reserve = int(reserve_gb * 1_000_000_000)
    max_used = max(0, target - reserve)
    return {
        "filesystem": "/",
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "target_bytes": target,
        "minimum_free_after_resize_bytes": reserve,
        "maximum_used_bytes_for_reserve": max_used,
        "status": "CAPACITY_THRESHOLD_MET_REVIEW_REQUIRED" if used <= max_used else "BLOCKED_CAPACITY",
        "resize_authorized": False,
        "note": "Capacity threshold alone is insufficient; backup, restore, filesystem geometry, provider-volume and offline-maintenance gates must separately PASS."
    }


def temp_review_summary(idlm_report: dict, limit: int = 20) -> dict:
    """Surface large HES temporary paths for dependency review; never mutates them."""
    rows = []
    for item in idlm_report.get("items", []):
        path = pathlib.Path(str(item.get("path", "")))
        if path.parent not in (pathlib.Path("/tmp"), pathlib.Path("/var/tmp")):
            continue
        scope = item.get("ownership_scope")
        if scope not in ("HES_TEMP", "UNCLASSIFIED_TEMP"):
            continue
        rows.append({
            "path": str(path),
            "bytes": int(item.get("unique_allocated_bytes", item.get("allocated_bytes", 0)) or 0),
            "classification": item.get("classification", "KEEP_UNKNOWN"),
            "age_days": item.get("age_days"),
            "reason": item.get("reason", "No reason supplied"),
            "automatic_action": "NONE"
        })
    rows.sort(key=lambda x: x["bytes"], reverse=True)
    return {
        "status": "REVIEW_ONLY",
        "candidate_count": len(rows),
        "candidate_bytes": sum(x["bytes"] for x in rows),
        "top_paths": rows[:limit],
        "deletion_authorized": False
    }


def storage_guard_summary(result) -> dict:
    return {
        "status": "PASS" if result.returncode == 0 else "BLOCKED",
        "returncode": int(result.returncode),
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
    }


def persist_maintenance_report(out: pathlib.Path, stamp: str, result: dict) -> pathlib.Path:
    """Atomically persist the maintenance result before returning a blocked exit code."""
    report_path = out / f"hes-storage-maintenance-{stamp}.json"
    temporary_path = report_path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(result, indent=2) + "\n")
    os.chmod(temporary_path, 0o640)
    temporary_path.replace(report_path)
    return report_path


def main():
    now=dt.datetime.now(dt.timezone.utc)
    stamp=now.strftime('%Y-%m-%dT%H%M%SZ')
    out=EVID/(now.strftime('%Y-%m-%d')+'T'+now.strftime('%H%MZ'))
    out.mkdir(parents=True,exist_ok=True,mode=0o750)
    idlm=out/f'hes-idlm-audit-{stamp}.json'; cleanup=out/f'hes-smart-cleanup-{stamp}.json'; storage=out/f'hes-smart-storage-{stamp}.json'
    run([sys.executable,str(LIB/'hes_data_lifecycle_audit_v1.py'),'--stale-after-days','3','--output',str(idlm)])
    run([sys.executable,str(LIB/'hes_smart_cleanup_manager_v1.py'),'--audit-manifest',str(idlm),'--output',str(cleanup)])
    storage_cmd=[sys.executable,str(LIB/'hes_smart_storage_manager_v1.py'),'--idlm-report',str(idlm),'--cleanup-report',str(cleanup),'--output',str(storage),'--target-gb','5']
    restore_candidates=sorted(EVID.glob('*/full-restore-drill.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    if restore_candidates:
        storage_cmd.extend(['--restore-evidence',str(restore_candidates[0])])
    remote_candidates=sorted(EVID.glob('*/dropbox-core-remote-restore.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    if remote_candidates:
        storage_cmd.extend(['--remote-restore-evidence',str(remote_candidates[0])])
    run(storage_cmd)
    # Cache cleanup is deliberately separate from project/release/backup cleanup.
    cache=pip_temp_cleanup(out)
    # Package download cache is always reproducible; no package database or installed package is removed.
    apt=run(['apt-get','clean'],check=False,timeout=300)
    # Journal retention is capped by the separately configured journald policy.
    journal=run(['journalctl','--vacuum-time=30d','--vacuum-size=256M'],check=False,timeout=120)
    # The 40 GB check is a capacity-only preflight. A 10 GB free-space reserve
    # is required before even considering an offline filesystem resize.
    resize_preflight=filesystem_resize_preflight()
    storage_guard=run([sys.executable,str(LIB/'hes_40gb_storage_guard_v1.py')],check=False,timeout=180)
    result={'schema':'hes_storage_maintenance_result_v2','generated_at':now.isoformat(),
            'reports':{'idlm':str(idlm),'smart_cleanup':str(cleanup),'storage':str(storage)},
            'pip_temp_cleanup':cache,'apt_cache_clean_returncode':apt.returncode,
            'journal_vacuum_returncode':journal.returncode,
            'filesystem_resize_preflight':resize_preflight,
            'temp_review':temp_review_summary(json.loads(idlm.read_text())),
            'storage_guard':storage_guard_summary(storage_guard),
            'policy':{'target_gb':5,'filesystem_target_gb':40,'minimum_free_after_resize_gb':10,
                      'unknown_paths':'KEEP','release_worktree_data_evidence_backup_model_cleanup':'NOT_AUTOMATED',
                      'restic_prune':'NOT_AUTOMATED','full_restore_gate_required_for_backup_retention':True,
                      'filesystem_resize_authorized':False,'automatic_project_data_cleanup_authorized':False}}
    rp=persist_maintenance_report(out,stamp,result)
    d=json.loads(storage.read_text()); b=d['storage_budget']
    print(f"HES_STORAGE_MAINTENANCE_REPORT_WRITTEN report={rp} target_gb=5 complete_footprint_gb={b.get('total_local_hes_gb')} over_target_bytes={b.get('over_target_bytes')} resize={resize_preflight['status']} guard={'PASS' if storage_guard.returncode==0 else 'BLOCKED'} cleanup_authorized=0")
    return 0 if storage_guard.returncode==0 else 2
if __name__=='__main__':
    try: raise SystemExit(main())
    except Exception as e:
        print(f'HES_STORAGE_MAINTENANCE_FAIL_CLOSED {type(e).__name__}: {e}',file=sys.stderr); raise SystemExit(2)