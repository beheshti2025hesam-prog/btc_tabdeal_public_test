#!/usr/bin/env python3
"""Read-only Dropbox revision inventory. Writes only a private local metadata manifest."""
from __future__ import annotations
import argparse, configparser, json, os, shutil, subprocess, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://api.dropboxapi.com/2"
ROOTS = ("HES Trade Agent Backups", "HES Trade Agent Backup Staging")
CONFIG = Path("/root/.config/rclone/rclone.conf")
OUTPUT = Path("/srv/hes-evidence/operations/storage-lifecycle/dropbox/dropbox-revision-inventory.v2.json")

class InventoryError(RuntimeError): pass

def access_token(config_path: Path = CONFIG, remote: str = "hesdropbox") -> str:
    if not config_path.is_file(): raise InventoryError("rclone_config_missing")
    runtime = Path("/run/hes-dropbox-audit")
    parent = runtime if runtime.is_dir() and os.access(runtime, os.W_OK) else None
    with tempfile.TemporaryDirectory(prefix="hes-dropbox-oauth-", dir=parent) as td:
        cfg = Path(td) / "rclone.conf"
        shutil.copyfile(config_path, cfg); os.chmod(cfg, 0o600)
        env = os.environ.copy(); env["RCLONE_CONFIG"] = str(cfg)
        try:
            p = subprocess.run(["rclone","about",f"{remote}:","--json"],env=env,capture_output=True,text=True,timeout=90)
        except Exception as e: raise InventoryError("rclone_oauth_refresh_unavailable:"+type(e).__name__) from None
        if p.returncode: raise InventoryError("rclone_oauth_refresh_failed")
        c = configparser.ConfigParser(interpolation=None); c.read(cfg)
        if remote not in c: raise InventoryError("rclone_remote_missing")
        try: t = json.loads(c[remote].get("token","{}"))
        except Exception: raise InventoryError("rclone_token_invalid") from None
        token, expiry = t.get("access_token"), t.get("expiry")
        if not isinstance(token,str) or not token or not isinstance(expiry,str): raise InventoryError("dropbox_token_fields_missing")
        try: exp = datetime.fromisoformat(expiry.replace("Z","+00:00"))
        except ValueError: raise InventoryError("dropbox_token_expiry_invalid") from None
        if exp.tzinfo is None or (exp-datetime.now(timezone.utc)).total_seconds()<60: raise InventoryError("dropbox_token_expired")
        return token

def rpc(endpoint: str, data: dict[str,Any], token: str) -> dict[str,Any]:
    req=Request(f"{API}/{endpoint}",data=json.dumps(data).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","User-Agent":"HES-Trade-Agent-Revision-Inventory/2"},method="POST")
    for attempt in range(4):
        try:
            with urlopen(req,timeout=45) as r: out=json.loads(r.read().decode())
            if not isinstance(out,dict): raise InventoryError("dropbox_response_invalid")
            return out
        except HTTPError as e:
            if (e.code==429 or 500<=e.code<600) and attempt<3:
                try: delay=min(8.0,max(.5,float(e.headers.get("Retry-After",""))))
                except Exception: delay=.5*(2**attempt)
                time.sleep(delay); continue
            raise InventoryError(f"dropbox_http_{e.code}") from None
        except (URLError,TimeoutError,json.JSONDecodeError) as e:
            if attempt<3: time.sleep(.5*(2**attempt)); continue
            raise InventoryError("dropbox_transport_error:"+type(e).__name__) from None
    raise InventoryError("dropbox_retry_exhausted")

def current_files(token: str) -> list[dict[str,Any]]:
    rows=[]; seen=set()
    for root in ROOTS:
        out=rpc("files/list_folder",{"path":"/"+root,"recursive":True,"include_deleted":False,"include_non_downloadable_files":True,"limit":2000},token)
        while True:
            for x in out.get("entries",[]):
                if x.get(".tag") == "deleted":
                    raise InventoryError("deleted_hes_scope_entry_requires_manual_review")
                if x.get(".tag")!="file": continue
                path=str(x.get("path_display") or "").strip("/")
                try: size=int(x["size"])
                except Exception: raise InventoryError("current_file_size_missing") from None
                if not path.startswith(root+"/") or not x.get("id") or not x.get("rev") or size<0: raise InventoryError("current_file_metadata_invalid")
                if path in seen: raise InventoryError("duplicate_current_file_path")
                seen.add(path); rows.append({"path":path,"file_id":x["id"],"current_rev":x["rev"],"current_size_bytes":size,"path_lower":str(x.get("path_lower") or "").strip("/")})
            if out.get("has_more") is not True: break
            cursor=out.get("cursor")
            if not isinstance(cursor,str) or not cursor: raise InventoryError("list_folder_cursor_missing")
            out=rpc("files/list_folder/continue",{"cursor":cursor},token)
    return sorted(rows,key=lambda x:x["path"])


def count_deleted_trash_entries(token: str) -> int:
    """Observe Dropbox trash entries under both HES roots without restoring or purging."""
    count = 0
    for root in ROOTS:
        out = rpc("files/list_folder", {
            "path": "/" + root, "recursive": True, "include_deleted": True,
            "include_non_downloadable_files": True, "limit": 2000,
        }, token)
        while True:
            count += sum(1 for entry in out.get("entries", []) if entry.get(".tag") == "deleted")
            if out.get("has_more") is not True:
                break
            cursor = out.get("cursor")
            if not isinstance(cursor, str) or not cursor:
                raise InventoryError("trash_list_folder_cursor_missing")
            out = rpc("files/list_folder/continue", {"cursor": cursor}, token)
    return count


def _revision_list(path_or_id: str, mode: str, row: dict[str, Any], token: str) -> list[dict[str, Any]]:
    req = {"path": path_or_id, "mode": {".tag": mode}, "limit": 100}
    out = rpc("files/list_revisions", req, token)
    rows = []
    seen = set()
    while True:
        if out.get("is_deleted") is True:
            raise InventoryError("file_deleted_or_moved_during_inventory")
        entries = out.get("entries")
        if not isinstance(entries, list):
            raise InventoryError("revision_entries_invalid")
        for entry in entries:
            rev = entry.get("rev")
            if not isinstance(rev, str) or not rev or rev in seen:
                raise InventoryError("revision_id_missing_or_duplicate")
            seen.add(rev)
            try:
                size = int(entry["size"])
            except Exception:
                raise InventoryError("revision_size_missing") from None
            if size < 0:
                raise InventoryError("revision_size_invalid")
            rows.append({
                "rev": rev, "size_bytes": size,
                "server_modified": entry.get("server_modified"),
                "content_hash": entry.get("content_hash"),
                "file_id": entry.get("id"),
                "path_lower": str(entry.get("path_lower") or "").strip("/"),
                "path_display": entry.get("path_display"),
            })
        if out.get("has_more") is not True:
            break
        if mode == "id":
            raise InventoryError("file_id_history_exceeds_100_and_cannot_be_paginated")
        if not entries or not entries[-1].get("rev"):
            raise InventoryError("revision_cursor_invalid")
        req["before_rev"] = entries[-1]["rev"]
        out = rpc("files/list_revisions", req, token)
    if not rows:
        raise InventoryError("current_file_has_no_revisions")
    return rows


def revisions_for(row: dict[str, Any], token: str) -> list[dict[str, Any]]:
    # Path mode captures every revision ever stored at this path. ID mode
    # captures revisions for the current file across moves/renames. Union both
    # scopes so neither path history nor file-identity history is omitted.
    by_path = _revision_list("/" + row["path"], "path", row, token)
    by_id = _revision_list(row["file_id"], "id", row, token)
    for history in (by_path, by_id):
        latest = history[0]
        if (
            latest["file_id"] != row["file_id"]
            or latest["rev"] != row["current_rev"]
            or latest["size_bytes"] != row["current_size_bytes"]
        ):
            raise InventoryError("current_file_changed_during_revision_inventory")
    if by_path[0]["path_lower"] != row["path_lower"]:
        raise InventoryError("current_file_path_changed_during_revision_inventory")
    merged = {}
    for revision in by_path + by_id:
        previous = merged.get(revision["rev"])
        if previous is not None and (
            previous["size_bytes"] != revision["size_bytes"]
            or previous["file_id"] != revision["file_id"]
        ):
            raise InventoryError("revision_identity_conflict_across_scopes")
        merged[revision["rev"]] = revision
    result = list(merged.values())
    result.sort(key=lambda x: (x.get("server_modified") or "", x["rev"]), reverse=True)
    if result[0]["rev"] != row["current_rev"]:
        raise InventoryError("current_revision_not_first_after_scope_union")
    return result


def build_inventory(output_path: Path|None=OUTPUT, config_path: Path=CONFIG, remote: str="hesdropbox") -> dict[str,Any]:
    token=access_token(config_path,remote); current=current_files(token)
    if not current: raise InventoryError("empty_hes_backup_scope")
    deleted_trash_count=count_deleted_trash_entries(token)
    files=[]
    for row in current:
        files.append({"path":row["path"],"file_id":row["file_id"],"current_size_bytes":row["current_size_bytes"],"revisions":revisions_for(row,token)})
    count=sum(len(x["revisions"]) for x in files)
    logical=sum(r["size_bytes"] for x in files for r in x["revisions"])
    current_bytes=sum(x["current_size_bytes"] for x in files)
    historical_count=sum(max(0,len(x["revisions"])-1) for x in files)
    historical_bytes=sum(sum(r["size_bytes"] for r in x["revisions"][1:]) for x in files)
    manifest={"schema":"hes_dropbox_revision_inventory_v2","generated_at_utc":datetime.now(timezone.utc).isoformat(),"source":"Dropbox files/list_folder + files/list_revisions; metadata only","coverage":{"complete":True,"roots":list(ROOTS),"current_file_count":len(files),"current_file_paths":[x["path"] for x in files],"revision_record_count":count},"files":files,"summary":{"current_file_bytes":current_bytes,"revision_record_count":count,"logical_revision_bytes":logical,"historical_revision_count":historical_count,"historical_revision_bytes":historical_bytes,"payload_export_complete":False},"deleted_trash":{"entries_observed":deleted_trash_count,"included_in_active_cap":False,"preservation":"leave untouched; never purge automatically"}}
    if output_path is not None:
        out=Path(output_path); out.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(prefix=out.name+".",suffix=".tmp",dir=out.parent)
        try:
            os.fchmod(fd,0o600)
            with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(manifest,f,indent=2,sort_keys=True); f.write("\n"); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,out); os.chmod(out,0o600)
            dfd=os.open(out.parent,os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        except Exception:
            try: os.unlink(tmp)
            except OSError: pass
            raise
    return manifest

def main() -> int:
    import argparse
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--config",type=Path,default=CONFIG); p.add_argument("--remote",default="hesdropbox"); p.add_argument("--output",type=Path,default=OUTPUT); a=p.parse_args()
    try: m=build_inventory(a.output,a.config,a.remote)
    except Exception as e: print(json.dumps({"status":"BLOCKED","error":type(e).__name__,"detail":str(e)},sort_keys=True)); return 2
    print(json.dumps({"status":"PASS_METADATA_INVENTORY_COMPLETE","manifest_path":str(a.output),"current_file_count":m["coverage"]["current_file_count"],"revision_record_count":m["coverage"]["revision_record_count"],"current_file_bytes":m["summary"]["current_file_bytes"],"logical_revision_bytes":m["summary"]["logical_revision_bytes"],"historical_revision_count":m["summary"]["historical_revision_count"],"historical_revision_bytes":m["summary"]["historical_revision_bytes"]},sort_keys=True)); return 0

if __name__=="__main__": raise SystemExit(main())
