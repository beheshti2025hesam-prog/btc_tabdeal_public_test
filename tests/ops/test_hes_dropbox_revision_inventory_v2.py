import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from scripts.ops import hes_dropbox_revision_inventory_v2 as mod

class RevisionInventoryTests(unittest.TestCase):
    def row(self):
        return {"path":"HES Trade Agent Backups/a.bin","file_id":"id:a","current_rev":"new","current_size_bytes":10,"path_lower":"hes trade agent backups/a.bin"}
    def test_paginates_and_binds_latest(self):
        a={"is_deleted":False,"entries":[{"rev":"new","size":10,"id":"id:a","path_lower":"hes trade agent backups/a.bin"}],"has_more":True}
        b={"is_deleted":False,"entries":[{"rev":"old","size":7,"id":"id:a","path_lower":"hes trade agent backups/a.bin"}],"has_more":False}
        with patch.object(mod,"rpc",side_effect=[a,b]) as rpc:
            rows=mod._revision_list("/"+self.row()["path"],"path",self.row(),"token")
        self.assertEqual([x["rev"] for x in rows],["new","old"])
        self.assertEqual(rpc.call_count,2)
        self.assertEqual(rpc.call_args_list[1].args[1]["before_rev"],"new")
    def test_latest_mismatch_fails_closed(self):
        bad={"is_deleted":False,"entries":[{"rev":"other","size":10,"id":"id:a","path_lower":"hes trade agent backups/a.bin"}],"has_more":False}
        with patch.object(mod,"rpc",return_value=bad):
            with self.assertRaisesRegex(mod.InventoryError,"changed_during"): mod.revisions_for(self.row(),"token")
    def test_duplicate_revision_fails_closed(self):
        e={"rev":"new","size":10,"id":"id:a","path_lower":"hes trade agent backups/a.bin"}
        with patch.object(mod,"rpc",return_value={"is_deleted":False,"entries":[e,e],"has_more":False}):
            with self.assertRaisesRegex(mod.InventoryError,"duplicate"): mod.revisions_for(self.row(),"token")
    def test_private_atomic_manifest(self):
        row=self.row()
        rev={"rev":"new","size_bytes":10,"server_modified":None,"content_hash":None,"file_id":"id:a","path_lower":row["path_lower"]}
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"manifest.json"
            with patch.object(mod,"access_token",return_value="token"), patch.object(mod,"current_files",return_value=[row]), patch.object(mod,"revisions_for",return_value=[rev]), patch.object(mod,"count_deleted_trash_entries",return_value=0):
                m=mod.build_inventory(out)
            self.assertEqual(json.loads(out.read_text()),m)
            self.assertEqual(out.stat().st_mode & 0o777,0o600)
            self.assertFalse(m["summary"]["payload_export_complete"])
    def test_empty_scope_fails_closed(self):
        with patch.object(mod,"access_token",return_value="token"),patch.object(mod,"current_files",return_value=[]):
            with self.assertRaisesRegex(mod.InventoryError,"empty_hes_backup_scope"): mod.build_inventory(None)

if __name__=="__main__": unittest.main()
