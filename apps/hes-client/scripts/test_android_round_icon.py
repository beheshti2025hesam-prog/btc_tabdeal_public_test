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

    def test_logo_artwork_stays_inside_android_adaptive_icon_safe_square(self):
        # Android's foreground safe zone is 66/108 of the canvas.
        import xml.etree.ElementTree as ET
        icon = Path(__file__).parents[1] / "assets" / "hes-app-icon.svg"
        root = ET.parse(icon).getroot()
        image = root.find("{http://www.w3.org/2000/svg}image")
        self.assertIsNotNone(image)
        x, y = float(image.get("x")), float(image.get("y"))
        width, height = float(image.get("width")), float(image.get("height"))
        safe_min, safe_max = 512 * (21 / 108), 512 * (87 / 108)
        self.assertGreaterEqual(x, safe_min)
        self.assertGreaterEqual(y, safe_min)
        self.assertLessEqual(x + width, safe_max)
        self.assertLessEqual(y + height, safe_max)
        self.assertLessEqual(width, safe_max - safe_min)
        self.assertLessEqual(height, safe_max - safe_min)

    def test_missing_application_is_rejected(self):
        self.manifest.write_text('<manifest/>', encoding="utf-8")
        with self.assertRaises(ValueError):
            configure_manifest(self.manifest)


if __name__ == "__main__":
    unittest.main()
