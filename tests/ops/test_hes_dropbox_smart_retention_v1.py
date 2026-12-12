import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "ops" / "hes_dropbox_smart_retention_v1.py"
spec = importlib.util.spec_from_file_location("hes_dropbox_smart_retention_v1", MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class DropboxSmartRetentionTests(unittest.TestCase):
    def test_core_and_sidecars_are_kept(self):
        self.assertEqual(mod.classify_remote_path(mod.CORE_NAME)[0], "KEEP")
        self.assertEqual(mod.classify_remote_path(mod.CORE_NAME + ".sha256")[0], "KEEP")
        self.assertEqual(mod.classify_remote_path("hes-offsite-decompress.py")[0], "KEEP")

    def test_known_superseded_objects_are_candidates_only(self):
        for path in (
            "restic-production-v1/data/aa/object",
            "hes-restic-critical-overlay-20261120.tar.zst.gpg",
            "hes-recovery-capsule-20261120.tar.zst.gpg",
            "hes-blackbox-strategy-brain-20261118.tar.zst.gpg",
            "hes-strategy-family-research-20261118.tar.zst.gpg",
        ):
            self.assertEqual(mod.classify_remote_path(path)[0], "PRUNE_AFTER_VERIFIED_CORE", path)

    def test_latest_strategy_bundle_is_prunable_only_after_core_attests_it(self):
        self.assertEqual(mod.classify_remote_path("hes-blackbox-four-state-20261118.tar.zst.gpg")[0], "PRUNE_AFTER_VERIFIED_CORE")

    def test_restore_marker_must_attest_latest_research_ref_and_commit(self):
        marker = {
            "schema": "hes_dropbox_core_restore_verification_v1",
            "archive_name": mod.CORE_NAME,
            "archive_sha256": "a" * 64,
            "archive_bytes": 359_000_000,
            "prune_approval": "HES_DROPBOX_CAP_CLEANUP_V1",
            "research_branch_offsite_verified": True,
            "research_branch_ref": "refs/heads/feat/strategy-opportunity-diagnostic-v1",
            "research_branch_commit": "57acbee273465de22d16711b848a438cf1037d32",
            "unsafe_paths": 0,
            "checks": {k: "PASS" for k in ("remote_download_sha256", "gpg_decrypt", "zstd_integrity", "full_isolated_extract", "path_safety", "critical_file_hashes")},
        }
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "marker.json"
            f.write_text(json.dumps(marker))
            self.assertEqual(mod.validate_restore_marker(f, "a" * 64)["archive_name"], mod.CORE_NAME)
            marker["research_branch_commit"] = "0" * 40
            f.write_text(json.dumps(marker))
            with self.assertRaises(ValueError):
                mod.validate_restore_marker(f, "a" * 64)

    def test_unknown_objects_are_never_pruned(self):
        self.assertEqual(mod.classify_remote_path("unexpected-user-file.zip")[0], "KEEP_UNKNOWN")

    def test_plan_respects_total_cap_and_keeps_unknown(self):
        rows = [
            {"Path": mod.CORE_NAME, "Size": 398_000_000},
            {"Path": "restic-production-v1/data/a", "Size": 900_000_000},
            {"Path": "unexpected-user-file.zip", "Size": 2_000},
        ]
        plan = mod.build_plan(rows)
        self.assertEqual(plan["current_total_bytes"], 1_298_002_000)
        self.assertEqual(plan["after_known_prune_bytes"], 398_002_000)
        self.assertTrue(plan["after_known_prune_within_cap"])
        self.assertEqual(plan["class_counts"]["KEEP_UNKNOWN"], 1)

    def test_apply_prune_is_blocked_when_retained_version_gate_is_not_pass(self):
        from unittest.mock import patch
        blocked = {"global_retained_cap_status": "BLOCKED_REVISION_INVENTORY_INCOMPLETE"}
        with patch.object(mod, "global_hes_scope_audit", return_value=blocked):
            result = mod.apply_prune(
                {"items": [], "current_total_bytes": 100},
                Path("/does/not/need/to/be/read"),
                "a" * 64,
                mod.CONFIRM_TOKEN,
            )
        self.assertEqual(result["status"], "BLOCKED_RETAINED_FOOTPRINT_GATE")
        self.assertEqual(result["deleted_count"], 0)

    def test_hard_cap_and_operating_target(self):
        self.assertEqual(mod.MAX_TOTAL_BYTES, 400_000_000)
        self.assertEqual(mod.MAX_ARCHIVE_BYTES, 360_000_000)
        self.assertEqual(mod.TARGET_CORE_BYTES, 360_000_000)


if __name__ == "__main__":
    unittest.main()
