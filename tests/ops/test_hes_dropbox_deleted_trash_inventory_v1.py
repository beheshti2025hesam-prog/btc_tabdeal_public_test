import unittest
from unittest.mock import patch
from scripts.ops import hes_dropbox_revision_inventory_v2 as mod

class DeletedTrashInventoryTests(unittest.TestCase):
    def test_counts_deleted_entries_without_mutation(self):
        pages=[
            {"entries":[{".tag":"deleted","name":"old.zip"},{".tag":"file","name":"live.bin"}],"has_more":True,"cursor":"c1"},
            {"entries":[{".tag":"deleted","name":"old-dir"}],"has_more":False},
            {"entries":[{".tag":"deleted","name":"old-stage"}],"has_more":False},
        ]
        with patch.object(mod,"rpc",side_effect=pages) as rpc:
            count=mod.count_deleted_trash_entries("token")
        self.assertEqual(count,3)
        self.assertEqual(rpc.call_count,3)

if __name__=="__main__": unittest.main()
