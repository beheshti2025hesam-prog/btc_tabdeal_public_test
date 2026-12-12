import unittest
from unittest.mock import patch
from scripts.ops import hes_dropbox_revision_inventory_v2 as mod

class RevisionScopeUnionTests(unittest.TestCase):
    def row(self):
        return {"path":"HES Trade Agent Backups/a.bin","file_id":"id:a","current_rev":"new","current_size_bytes":10,"path_lower":"hes trade agent backups/a.bin"}
    def test_unions_path_history_and_file_identity_history(self):
        latest={"rev":"new","size_bytes":10,"server_modified":"2026-12-03T00:00:00Z","content_hash":"h1","file_id":"id:a","path_lower":"hes trade agent backups/a.bin","path_display":"/HES Trade Agent Backups/a.bin"}
        old_path={"rev":"old-path","size_bytes":7,"server_modified":"2026-12-02T00:00:00Z","content_hash":"h2","file_id":"id:old","path_lower":"hes trade agent backups/a.bin","path_display":"/HES Trade Agent Backups/a.bin"}
        old_move={"rev":"old-move","size_bytes":5,"server_modified":"2026-12-01T00:00:00Z","content_hash":"h3","file_id":"id:a","path_lower":"hes trade agent backup staging/old/a.bin","path_display":"/HES Trade Agent Backup Staging/old/a.bin"}
        with patch.object(mod,"_revision_list",side_effect=[[latest,old_path],[latest,old_move]]):
            got=mod.revisions_for(self.row(),"token")
        self.assertEqual({x["rev"] for x in got},{"new","old-path","old-move"})
        self.assertEqual(got[0]["rev"],"new")
    def test_id_history_limit_fails_closed(self):
        row=self.row()
        with patch.object(mod,"rpc",return_value={"entries":[{"rev":"new","size":10,"id":"id:a","path_lower":row["path_lower"]}],"has_more":True,"is_deleted":False}):
            with self.assertRaisesRegex(mod.InventoryError,"cannot_be_paginated"):
                mod._revision_list("id:a","id",row,"token")
    def test_current_path_history_latest_must_match(self):
        row=self.row()
        bad=[{"rev":"wrong","size_bytes":10,"file_id":"id:a","path_lower":row["path_lower"]}]
        with patch.object(mod,"_revision_list",side_effect=[bad,bad]):
            with self.assertRaisesRegex(mod.InventoryError,"changed_during"):
                mod.revisions_for(row,"token")

if __name__=="__main__": unittest.main()
