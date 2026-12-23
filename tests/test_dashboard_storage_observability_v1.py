from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from web.dashboard import build_storage_health_payload


class StorageHealthPayloadTests(unittest.TestCase):
    def test_unconfigured_paths_are_explicit_and_fail_closed(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HES_SDE_RESEARCH_QUEUE_PATH", None)
            os.environ.pop("HES_SDE_REPLAY_OUTPUT_ROOT", None)
            payload = build_storage_health_payload()
        self.assertEqual(payload["schema"], "hes_storage_health_v1")
        self.assertEqual(payload["queue"]["status"], "NOT_CONFIGURED")
        self.assertEqual(payload["replay_output"]["status"], "NOT_CONFIGURED")
        self.assertFalse(payload["execution_enabled"])
        self.assertFalse(payload["orders_placed"])

    def test_configured_queue_and_replay_usage_are_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            queue = root / "research.jsonl"
            queue.write_text(
                json.dumps({"event_type": "HYPOTHESIS_ENQUEUED"}) + "\\n" +
                json.dumps({"event_type": "REPLAY_COMPLETED"}) + "\\n",
                encoding="utf-8",
            )
            output = root / "replay-output"
            output.mkdir()
            (output / "run.json").write_text('{"status":"complete"}', encoding="utf-8")
            usage = __import__("shutil")._ntuple_diskusage(100 * 1024**3, 99 * 1024**3, 1024**3)
            with patch.dict(os.environ, {
                "HES_SDE_RESEARCH_QUEUE_PATH": str(queue),
                "HES_SDE_REPLAY_OUTPUT_ROOT": str(output),
            }), patch("web.dashboard.shutil.disk_usage", return_value=usage):
                payload = build_storage_health_payload()

        self.assertEqual(payload["queue"]["status"], "OK")
        self.assertEqual(payload["queue"]["events"], 2)
        self.assertEqual(payload["queue"]["bytes"], queue.stat().st_size if queue.exists() else 2 * len(json.dumps({"event_type": "REPLAY_COMPLETED"})) + 2)
        self.assertEqual(payload["replay_output"]["status"], "OK")
        self.assertEqual(payload["replay_output"]["files"], 1)
        self.assertGreater(payload["replay_output"]["bytes"], 0)
        self.assertIn("SDE_QUEUE_FREE_SPACE_LOW", payload["alerts"])
        self.assertIn("SDE_REPLAY_FREE_SPACE_LOW", payload["alerts"])

    def test_missing_configured_paths_are_unavailable_not_zero_usage(self):
        with tempfile.TemporaryDirectory() as temporary:
            missing_queue = Path(temporary) / "missing.jsonl"
            missing_output = Path(temporary) / "missing-output"
            with patch.dict(os.environ, {
                "HES_SDE_RESEARCH_QUEUE_PATH": str(missing_queue),
                "HES_SDE_REPLAY_OUTPUT_ROOT": str(missing_output),
            }):
                payload = build_storage_health_payload()
        self.assertEqual(payload["queue"]["status"], "UNAVAILABLE")
        self.assertEqual(payload["replay_output"]["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
