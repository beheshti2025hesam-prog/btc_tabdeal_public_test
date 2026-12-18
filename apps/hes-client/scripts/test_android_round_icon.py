import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from configure_android_round_icon import ANDROID_NS, configure_manifest


class AndroidRoundIconTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manifest = Path(self.temp_dir.name) / "AndroidManifest.xml"
        self.manifest.write_text(
            '<?xml version="1.0" encoding="utf-8"?>'
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
            '<application android:label="HES" android:icon="@mipmap/ic_launcher">'
            '</application></manifest>',
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_sets_round_icon_and_preserves_standard_icon(self):
        self.assertTrue(configure_manifest(self.manifest))
        root = ET.parse(self.manifest).getroot()
        app = root.find("application")
        self.assertEqual(app.get(f"{{{ANDROID_NS}}}icon"), "@mipmap/ic_launcher")
        self.assertEqual(app.get(f"{{{ANDROID_NS}}}roundIcon"), "@mipmap/ic_launcher_round")

    def test_is_idempotent(self):
        self.assertTrue(configure_manifest(self.manifest))
        self.assertFalse(configure_manifest(self.manifest))

    def test_check_only_rejects_missing_round_icon(self):
        with self.assertRaises(ValueError):
            configure_manifest(self.manifest, check_only=True)

    def test_missing_application_is_rejected(self):
        self.manifest.write_text('<manifest/>', encoding="utf-8")
        with self.assertRaises(ValueError):
            configure_manifest(self.manifest)


if __name__ == "__main__":
    unittest.main()
