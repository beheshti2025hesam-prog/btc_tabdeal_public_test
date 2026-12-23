from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[3]


class AndroidBrandingAndDashboardAssetRegressionTests(unittest.TestCase):
    def test_launcher_artwork_keeps_the_approved_circular_safe_inset(self):
        path = ROOT / "apps/hes-client/assets/hes-app-icon.svg"
        root = ET.parse(path).getroot()
        image = next(node for node in root.iter() if node.tag.endswith("image"))
        self.assertEqual(image.get("x"), "106")
        self.assertEqual(image.get("y"), "106")
        self.assertEqual(image.get("width"), "300")
        self.assertEqual(image.get("height"), "300")
        self.assertEqual(image.get("clip-path"), "url(#icon-circle)")

    def test_local_bootstrap_logo_is_packaged(self):
        html = (ROOT / "apps/hes-client/src/index.html").read_text(encoding="utf-8")
        logo = ROOT / "apps/hes-client/assets/hes-app-icon.svg"
        self.assertIn('./assets/hes-app-icon.svg', html)
        self.assertTrue(logo.is_file())
        ET.parse(logo)

    def test_dashboard_brand_mark_is_the_approved_512px_svg(self):
        logo = ROOT / "web/static/hes-mark.svg"
        self.assertTrue(logo.is_file())
        root = ET.parse(logo).getroot()
        self.assertEqual(root.get("viewBox"), "0 0 512 512")

    def test_dashboard_chart_library_is_self_hosted_and_wired(self):
        dashboard = (ROOT / "web/dashboard.py").read_text(encoding="utf-8")
        chart_js = (ROOT / "web/static/dashboard.js").read_text(encoding="utf-8")
        chart_library = ROOT / "web/static/third_party/lightweight-charts/5.0.8/lightweight-charts.standalone.production.js"
        self.assertIn("CHART_ASSET_PATH", dashboard)
        self.assertIn("LightweightCharts.createChart", chart_js)
        self.assertIn("CandlestickSeries", chart_js)
        self.assertTrue(chart_library.is_file())
        self.assertGreater(chart_library.stat().st_size, 100_000)


if __name__ == "__main__":
    unittest.main()
