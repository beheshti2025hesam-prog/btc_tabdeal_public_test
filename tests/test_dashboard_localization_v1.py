from __future__ import annotations

import unittest
from pathlib import Path

import web.dashboard as dashboard


class DashboardLocalizationTests(unittest.TestCase):
    def test_four_language_selector_defaults_to_english(self):
        page = dashboard.HTML
        self.assertIn('<html lang="en">', page)
        self.assertIn('id="languageSelect"', page)
        for option in (
            '<option value="en">English</option>',
            '<option value="fa">فارسی</option>',
            '<option value="de">Deutsch</option>',
            '<option value="fr">Français</option>',
        ):
            self.assertIn(option, page)
        self.assertNotIn('<option value="es">', page)

    def test_english_copyright_owner_is_present_and_separate_from_vendor_notice(self):
        self.assertIn('Copyright © HES Trade Agent. All rights reserved.', dashboard.HTML)
        self.assertIn('class=\"brand-footer-name\">HES Trade Agent</span>', dashboard.HTML)
        self.assertIn('class=\"copyright-notice\">Copyright © HES Trade Agent. All rights reserved.', dashboard.HTML)
        self.assertIn('class=\"owner-name\">SEYED HESAMEDDIN BEHESHTI SHIRAZI</span>', dashboard.HTML)
        self.assertIn('class=\"owner-role\">Designer &amp; Owner</span>', dashboard.HTML)
        self.assertIn('Copyright (c) 2025 TradingView, Inc.', dashboard.HTML)
        self.assertIn('lang="en" dir="ltr"', dashboard.HTML)

    def test_locale_persistence_direction_and_fallback_are_client_side(self):
        root = Path(dashboard.__file__).resolve().parents[1]
        script = (root / "web" / "static" / "dashboard.js").read_text(encoding="utf-8")
        css = (root / "web" / "static" / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn("hes-dashboard-locale-v1", script)
        self.assertIn("Chart overlays", script)
        self.assertIn("Chart-Overlays", script)
        self.assertIn("اندیکاتورهای روی نمودار", script)
        self.assertIn('id="showEma"', dashboard.HTML)
        self.assertIn('id="showVwap"', dashboard.HTML)
        self.assertIn('id="chartIndicatorStatus"', dashboard.HTML)
        self.assertIn("localStorage.getItem(KEY)", script)
        self.assertIn("localStorage.setItem(KEY,locale)", script)
        self.assertIn("return LOCALES.includes(value)?value:'en'", script)
        self.assertIn("locale==='fa'?'rtl':'ltr'", script)
        self.assertIn("const ORIGINAL_TEXT=new WeakMap(),LAST_TEXT=new WeakMap()", script)
        self.assertIn("if(locale==='en')return text", script)
        self.assertNotIn("const maps={}; const reverse={};", script)
        self.assertIn('[dir="rtl"] .journal-table', css)
        self.assertIn('[dir="rtl"] #chart{direction:ltr}', css)

    def test_mapped_symbol_scope_and_timeframe_roles_are_translated_in_all_locales(self):
        root = Path(dashboard.__file__).resolve().parents[1]
        script = (root / "web" / "static" / "dashboard.js").read_text(encoding="utf-8")
        for symbol in ('BTCUSDT', 'ETHUSDT', 'SOLUSDT'):
            self.assertIn(f'value="{symbol}"', dashboard.HTML)
        for translated in (
            'پژوهش فقط‌خواندنی', 'Nur lesende Forschung', 'Recherche en lecture seule',
            'نمودار بازار و اندیکاتورها', 'Marktchart und Indikatoren',
            'Le graphique de marché et les indicateurs',
            'صرفاً توصیفی', 'NUR BESCHREIBEND', 'DESCRIPTIF UNIQUEMENT',
        ):
            self.assertIn(translated, script)
        dashboard_source = (root / 'web' / 'dashboard.py').read_text(encoding='utf-8')
        self.assertIn('DESCRIPTIVE_ONLY_NOT_YET_VALIDATED_FOR_SYMBOL', dashboard_source)
        self.assertIn('Strategy/Mother decision panels remain BTC-canonical', dashboard.HTML)

    def test_localization_does_not_rewrite_api_payloads_or_machine_values(self):
        root = Path(dashboard.__file__).resolve().parents[1]
        script = (root / "web" / "static" / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("fetchWithTimeout('/api/candles?'+q", script)
        self.assertIn("fetchWithTimeout('/api/precision-entry'", script)
        self.assertIn("fetchWithTimeout('/api/strategy-v2'", script)
        self.assertIn("fetchWithTimeout('/api/mother'", script)
        self.assertIn("fetchWithTimeout('/api/news'", script)
        self.assertIn("fetchWithTimeout('/api/journal?limit=200'", script)
        for machine_value in ("NO_TRADE", "BLOCKED", "VERIFIED", "1m", "15m", "4h"):
            self.assertIn(machine_value, script)
        self.assertIn("BTCUSDT", dashboard.HTML)
        self.assertIn("API payloads, machine enums, symbols and evidence remain untouched", script)
        for api_id in ("price", "peReasons", "v2Decision", "motherStages", "newsSummary", "newsItems", "journalRows"):
            self.assertRegex(dashboard.HTML, rf'id="{api_id}" data-no-translate')
        self.assertIn('class="copyright" lang="en" dir="ltr" data-no-translate', dashboard.HTML)


    def test_original_hes_mark_is_integrated_as_header_brand_and_favicon(self):
        root = Path(dashboard.__file__).resolve().parents[1]
        asset = root / "web" / "static" / "hes-mark.svg"
        self.assertTrue(asset.is_file())
        svg = asset.read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 512 512"', svg)
        self.assertIn('HES official logo', svg)
        import base64, re, hashlib
        logo = (root / "apps" / "hes-client" / "src" / "hes-official-logo.png").read_bytes()
        embedded = re.search(r'href="data:image/png;base64,([A-Za-z0-9+/=]+)"', svg)
        self.assertIsNotNone(embedded)
        self.assertEqual(base64.b64decode(embedded.group(1)), logo)
        self.assertIn('href="/static/hes-mark.svg" type="image/svg+xml"', dashboard.HTML)
        self.assertIn('class="brand-mark" src="/static/hes-mark.svg"', dashboard.HTML)
        dashboard_source = (root / "web" / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn('"/static/hes-mark.svg": ("hes-mark.svg", "image/svg+xml; charset=utf-8")', dashboard_source)
        self.assertIn(".brand-lockup", (root / "web" / "static" / "dashboard.css").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
