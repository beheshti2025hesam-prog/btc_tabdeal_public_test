import json
import socket
import struct
import tempfile
import time
import unittest
from pathlib import Path
from datetime import datetime, timezone

from core.market_intelligence.news_brain import (MarketContext, NewsIntelligenceBrain, NewsItem, fetch_rss,
    fetch_gate_announcements, load_source_registry, _RejectRedirects, _parse_dns_a_response)
from urllib.error import HTTPError
from unittest.mock import patch

NOW = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)


class NewsBrainTests(unittest.TestCase):
    def setUp(self):
        self.brain = NewsIntelligenceBrain()

    def test_relevant_crypto_security_news_escalates_confirmation(self):
        item = NewsItem("Major crypto exchange reports security breach; withdrawals suspended",
                        "Bitcoin market watches venue risk", "ExampleWire",
                        "https://example.test/news/1", "2026-10-23T11:30:00Z")
        brief = self.brain.analyze([item], MarketContext("crypto", "BTCUSDT", "range", "1m"), now=NOW)
        self.assertEqual(brief.schema_version, "hes.news_brief.v1")
        self.assertEqual(len(brief.findings), 1)
        self.assertIn("security", brief.findings[0].categories)
        self.assertIn("exchange", brief.findings[0].categories)
        self.assertIn("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")
        self.assertFalse(brief.provenance["news_alone_can_authorize_trade"])

    def test_irrelevant_item_scores_lower_than_symbol_market_match(self):
        items = [NewsItem("Local football club announces coach", source="A", url="https://a.test/1"),
                 NewsItem("Bitcoin ETF sees large inflows", source="B", url="https://b.test/2")]
        brief = self.brain.analyze(items, MarketContext("crypto", "BTCUSDT", "uptrend"), now=NOW)
        self.assertEqual(len(brief.findings), 1)
        self.assertEqual(brief.findings[0].title, "Bitcoin ETF sees large inflows")
        self.assertEqual(brief.provenance["irrelevant_items_dropped"], 1)

    def test_asset_specific_exchange_delisting_is_high_impact_crypto_risk(self):
        item = NewsItem(
            "Gate announces Bitcoin (BTC) delisting and trading suspension",
            source="Gate.io Official Announcements",
            url="https://www.gate.io/announcements/article/123",
            published_at="2026-10-23T11:45:00Z",
        )
        brief = self.brain.analyze(
            [item], MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(len(brief.findings), 1)
        self.assertIn("exchange", brief.findings[0].categories)
        self.assertIn("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")

    def test_generic_fx_reference_rates_are_not_crypto_news(self):
        brief = self.brain.analyze(
            [NewsItem("Euro foreign exchange reference rates", source="ECB",
                      url="https://example.test/fx-rates")],
            MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(len(brief.findings), 0)
        self.assertEqual(brief.provenance["irrelevant_items_dropped"], 1)

    def test_crypto_context_does_not_match_another_asset_promotion(self):
        brief = self.brain.analyze(
            [NewsItem("Ethereum Rewards Week: Triple Rewards for New Users",
                      summary="A crypto promotion for ETH users.",
                      source="Gate.io Official Announcements",
                      url="https://www.gate.io/announcements/article/eth-rewards",
                      published_at="2026-10-23T11:45:00Z")],
            MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(brief.findings, ())
        self.assertEqual(brief.provenance["irrelevant_items_dropped"], 1)

    def test_crypto_context_matches_its_own_asset(self):
        brief = self.brain.analyze(
            [NewsItem("Bitcoin ETF sees large inflows", source="wire",
                      url="https://wire.test/btc-etf",
                      published_at="2026-10-23T11:45:00Z")],
            MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(len(brief.findings), 1)
        self.assertIn("symbol_keyword_match", brief.findings[0].reasons)

    def test_duplicate_url_deduplicates(self):
        items = [NewsItem("Bitcoin ETF inflows", source="A", url="https://a.test/story"),
                 NewsItem("Bitcoin ETF inflows with details", summary="more", source="B", url="https://a.test/story")]
        brief = self.brain.analyze(items, MarketContext("crypto", "BTC", "range"), now=NOW)
        self.assertEqual(len(brief.findings), 1)
        self.assertEqual(brief.provenance["sources_seen"], 1)

    def test_stale_news_is_dropped(self):
        item = NewsItem("Bitcoin hack", source="wire", url="https://wire.test/old",
                        published_at="2026-10-10T12:00:00Z")
        brief = self.brain.analyze([item], MarketContext("crypto", "BTC", "range"), now=NOW)
        self.assertEqual(len(brief.findings), 0)
        self.assertEqual(brief.provenance["stale_items_dropped"], 1)

    def test_missing_sources_degrade_and_request_confirmation(self):
        brief = self.brain.analyze([], MarketContext("crypto", "BTC", "uptrend"), now=NOW,
                                   source_failures=["primary_feed:timeout"])
        self.assertEqual(brief.status, "degraded")
        self.assertIn("NEWS_SOURCE_COVERAGE_INCOMPLETE", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")

    def test_unknown_regime_is_context_not_a_news_veto(self):
        brief = self.brain.analyze(
            [], MarketContext("crypto", "BTC", "unknown", venue="gateio"), now=NOW
        )
        self.assertEqual(brief.suggested_action, "CONTEXT_ONLY")
        self.assertFalse(brief.veto_flags)
        self.assertEqual(brief.context["regime"], "unknown")

    def test_naive_timestamp_is_rejected_and_vetoed(self):
        brief = self.brain.analyze(
            [NewsItem("Bitcoin ETF approved", source="wire", url="https://wire.test/naive",
                      published_at="2026-10-23T11:00:00")],
            MarketContext("crypto", "BTC", "range"), now=NOW)
        self.assertIn("NEWS_TIMESTAMP_INVALID", brief.veto_flags)
        self.assertIn("publication_time_unverified", brief.findings[0].caveats)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")

    def test_future_timestamp_is_flagged(self):
        brief = self.brain.analyze([NewsItem("Bitcoin ETF approved", source="wire",
            url="https://wire.test/future", published_at="2026-10-23T13:00:00Z")],
            MarketContext("crypto", "BTC", "range"), now=NOW)
        self.assertIn("NEWS_TIMESTAMP_SUSPECT", brief.veto_flags)
        self.assertIn("publication_time_in_future", brief.findings[0].caveats)

    def test_json_contract_is_machine_readable(self):
        brief = self.brain.analyze([], MarketContext("fx", "EURUSD", "range"), now=NOW)
        self.assertIn('"schema_version": "hes.news_brief.v1"', brief.to_json())
        self.assertIn('"news_alone_can_authorize_trade": false', brief.to_json())

    def test_mother_payload_is_compact_and_carries_veto(self):
        brief = self.brain.analyze(
            [NewsItem("Major crypto exchange hack; withdrawals suspended", source="wire",
                      url="https://wire.test/hack")],
            MarketContext("crypto", "BTC", "range"), now=NOW)
        payload = brief.to_mother_payload()
        self.assertEqual(payload["schema_version"], "hes.news_brief.v1")
        self.assertIn("suggested_action", payload)
        self.assertIn("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION", payload["veto_flags"])
        self.assertFalse(payload["news_alone_can_authorize_trade"])
        self.assertLessEqual(len(payload["top_findings"]), 3)

    def test_registry_is_disabled_until_source_qualification(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        registry = load_source_registry(registry_path)
        self.assertEqual(registry["schema_version"], "hes.news_sources.v1")
        self.assertTrue(registry["sources"])
        enabled = [source for source in registry["sources"] if source["enabled"]]
        self.assertEqual({source["id"] for source in enabled},
                         {"ecb_press_releases", "cftc_general_press_releases", "fed_press_all", "bis_media_releases", "boj_whats_new", "boc_news", "gateio_official_announcements", "investin_news_newsdesk", "decrypt_news"})
        self.assertTrue(all(source["qualification_status"] == "qualified" for source in enabled))
        self.assertFalse(next(source for source in registry["sources"]
                              if source["id"] == "coindesk_news")["enabled"])
        self.assertEqual(registry["market_profiles"]["iran_equities"]["status"],
                         "blocked_no_qualified_source")

    def test_market_profile_partitions_international_domestic_and_venue_sources(self):
        registry = load_source_registry(
            Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        )
        crypto = registry["market_profiles"]["crypto"]
        self.assertEqual(crypto["domestic_source_ids"], [])
        self.assertEqual(crypto["venue_source_ids"], ["gateio_official_announcements"])
        self.assertEqual(set(crypto["international_source_ids"]) | set(crypto["venue_source_ids"]),
                         set(crypto["source_ids"]))
        scopes = {source["id"]: source["source_scope"] for source in registry["sources"]}
        self.assertEqual(scopes["gateio_official_announcements"], "venue")
        self.assertEqual(scopes["fed_press_all"], "international")

    def test_unverified_source_vetoes_trade_context(self):
        brief = self.brain.analyze(
            [NewsItem("Bitcoin ETF approved", url="https://unknown.test/item")],
            MarketContext("crypto", "BTC", "range"), now=NOW)
        self.assertIn("NEWS_SOURCE_UNVERIFIED", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")

    def test_pipeline_fails_closed_when_no_source_is_enabled(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        brief = self.brain.run_from_registry(
            registry_path, MarketContext("iran_equities", "TSE", "unknown"), now=NOW)
        self.assertEqual(brief.status, "degraded")
        self.assertIn("NEWS_SOURCE_COVERAGE_INCOMPLETE", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "NO_TRADE_PENDING_CONFIRMATION")
        self.assertTrue(brief.provenance["source_failures"])
        self.assertEqual(brief.provenance["source_profile_status"], "blocked_no_qualified_source")
        self.assertEqual(len(brief.provenance["registry_sha256"]), 64)

    def test_registry_dispatches_gate_announcements_through_existing_news_brain(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        gate_item = NewsItem(
            title="Gate Announces Bitcoin Listing", source="Gate.io Official Announcements",
            url="https://www.gate.io/announcements/article/1",
            published_at=NOW.isoformat(), source_id="gateio_official_announcements",
            feed_payload_sha256="a" * 64, raw_item_sha256="b" * 64,
            retrieved_at=NOW.isoformat(),
        )
        with (
            patch("core.market_intelligence.news_brain.fetch_gate_announcements", return_value=[gate_item]) as gate_fetch,
            patch("core.market_intelligence.news_brain.fetch_rss", return_value=[]) as rss_fetch,
        ):
            brief = self.brain.run_from_registry(
                registry_path, MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        gate_fetch.assert_called_once()
        self.assertEqual(gate_fetch.call_args.kwargs["source_id"], "gateio_official_announcements")
        self.assertEqual(rss_fetch.call_count, 8)
        health = brief.provenance["source_health"]
        self.assertEqual(len(health), 9)
        self.assertEqual(sum(x["status"] == "ok" for x in health), 1)
        self.assertEqual(sum(x["status"] == "ok_empty" for x in health), 8)
        gate_health = next(x for x in health if x["source_id"] == "gateio_official_announcements")
        self.assertEqual(gate_health["status"], "ok")
        self.assertEqual(gate_health["source_scope"], "venue")
        self.assertIsNotNone(gate_health["feed_payload_sha256"])
        self.assertEqual(brief.provenance["source_evidence"][0]["raw_item_sha256"], "b" * 64)

    def test_registry_records_source_failures_without_hiding_successful_empty_feeds(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        def fetch_rss_side_effect(url, *, source, source_id="", **kwargs):
            if source_id == "ecb_press_releases":
                raise ValueError("news source unavailable: TimeoutError")
            return []
        with (
            patch("core.market_intelligence.news_brain.fetch_rss", side_effect=fetch_rss_side_effect),
            patch("core.market_intelligence.news_brain.fetch_gate_announcements", return_value=[]),
        ):
            brief = self.brain.run_from_registry(
                registry_path, MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        health = {x["source_id"]: x for x in brief.provenance["source_health"]}
        self.assertEqual(health["ecb_press_releases"]["status"], "failed")
        self.assertEqual(health["ecb_press_releases"]["error_code"], "news source unavailable")
        self.assertEqual(health["cftc_general_press_releases"]["status"], "ok_empty")
        self.assertIn("ecb_press_releases:news source unavailable", brief.provenance["source_failures"])
        self.assertIn("NEWS_SOURCE_COVERAGE_INCOMPLETE", brief.veto_flags)

    def test_registry_uses_bounded_source_specific_timeout(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        with (
            patch("core.market_intelligence.news_brain.fetch_rss", return_value=[]) as rss_fetch,
            patch("core.market_intelligence.news_brain.fetch_gate_announcements", return_value=[]),
        ):
            self.brain.run_from_registry(
                registry_path, MarketContext("crypto", "BTCUSDT", "range"), now=NOW
            )
        boc_call = next(call for call in rss_fetch.call_args_list
                        if call.kwargs["source_id"] == "boc_news")
        cftc_call = next(call for call in rss_fetch.call_args_list
                         if call.kwargs["source_id"] == "cftc_general_press_releases")
        self.assertEqual(boc_call.kwargs["timeout_seconds"], 15.0)
        self.assertEqual(boc_call.kwargs["dns_fallback_resolvers"], ["1.0.0.1", "1.1.1.1"])
        self.assertEqual(cftc_call.kwargs["timeout_seconds"], 10.0)
        self.assertEqual(cftc_call.kwargs["dns_fallback_resolvers"], ())

    def test_registry_rejects_unbounded_source_timeout(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        next(source for source in registry["sources"]
             if source["id"] == "boc_news")["timeout_seconds"] = 16.0
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "timeout_seconds must be between 0.1 and 15"):
                load_source_registry(path)

    def test_gate_announcements_are_qualified_only_for_crypto_venue_context(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        registry = load_source_registry(registry_path)
        source = next(x for x in registry["sources"] if x["id"] == "gateio_official_announcements")
        self.assertTrue(source["enabled"])
        self.assertEqual(source["type"], "gate_announcements")
        self.assertEqual(source["host"], "api.gateio.ws")
        self.assertEqual(source["markets"], ["crypto"])
        self.assertIn("gateio_official_announcements", registry["market_profiles"]["crypto"]["source_ids"])
        self.assertIn("partial", registry["market_profiles"]["crypto"]["status"])

    def test_registry_cannot_enable_unqualified_source(self):
        bad_registry = {
            "schema_version": "hes.news_sources.v1",
            "sources": [{
                "id": "bad", "url": "https://example.test/feed", "host": "example.test",
                "enabled": True, "qualification_status": "candidate", "markets": ["crypto"]
            }]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources.json"
            path.write_text(json.dumps(bad_registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "before qualification"):
                load_source_registry(path)


    def test_gate_official_announcements_are_parsed_with_item_and_feed_hashes(self):
        payload = json.dumps({
            "code": 0, "data": {"total": 1, "list": [{
                "id": 102529, "title": "Gate Announces Bitcoin (BTC) Listing",
                "brief": "Spot trading starts soon", "release_timestamp": "1793359666",
                "url": "/announcements/article/102529", "tags": "BTC",
            }]}
        }).encode("utf-8")
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return payload
        class Opener:
            def open(self, request, timeout):
                self.request = request
                self.timeout = timeout
                return Response()
        opener = Opener()
        with patch("core.market_intelligence.news_brain.build_opener", return_value=opener) as builder:
            items = fetch_gate_announcements(
                "https://api.gateio.ws/api/v4/ann/list_article",
                source="Gate.io Official Announcements",
                source_id="gateio_official_announcements",
            )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source_id, "gateio_official_announcements")
        self.assertEqual(items[0].url, "https://www.gate.io/announcements/article/102529")
        self.assertTrue(items[0].published_at.endswith("Z"))
        self.assertEqual(len(items[0].feed_payload_sha256), 64)
        self.assertEqual(len(items[0].raw_item_sha256), 64)
        brief = self.brain.analyze(
            items, MarketContext("crypto", "BTCUSDT", "range"),
            now=datetime.fromtimestamp(1793359666, timezone.utc),
        )
        self.assertEqual(brief.provenance["source_evidence"][0]["raw_item_sha256"], items[0].raw_item_sha256)
        self.assertEqual(opener.request.get_method(), "POST")
        self.assertEqual(json.loads(opener.request.data)["lang"], "en")
        self.assertTrue(any(isinstance(handler, _RejectRedirects) for handler in builder.call_args.args))

    def test_gate_announcement_bad_timestamp_is_unverified_not_guessed(self):
        payload = json.dumps({"code": 0, "data": {"list": [{
            "id": 1, "title": "Bitcoin exchange announcement", "brief": "BTC",
            "release_timestamp": "not-a-timestamp", "url": "/announcements/article/1",
        }]}}).encode("utf-8")
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return payload
        with patch("core.market_intelligence.news_brain.build_opener", return_value=type("Opener", (), {"open": lambda self, request, timeout: Response()})()):
            items = fetch_gate_announcements(
                "https://api.gateio.ws/api/v4/ann/list_article",
                source="Gate.io Official Announcements", source_id="gateio_official_announcements")
        self.assertEqual(items[0].published_at, "")
        brief = self.brain.analyze(items, MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertIn("NEWS_TIMESTAMP_UNVERIFIED", brief.veto_flags)

    def test_gate_announcement_nonzero_business_code_fails_closed(self):
        payload = json.dumps({"code": 1, "data": {"list": []}}).encode("utf-8")
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return payload
        with patch("core.market_intelligence.news_brain.build_opener", return_value=type("Opener", (), {"open": lambda self, request, timeout: Response()})()):
            with self.assertRaisesRegex(ValueError, "non-zero business code"):
                fetch_gate_announcements(
                    "https://api.gateio.ws/api/v4/ann/list_article",
                    source="Gate.io Official Announcements", source_id="gateio_official_announcements")

    def test_rss_preserves_original_publisher_and_ai_summary_label(self):
        payload = b'<rss><channel><item><title>Bitcoin ETF inflows rise</title><link>https://investin.news/newsdesk/story</link><pubDate>Tue, 03 Nov 2026 06:30:27 GMT</pubDate><description>Bitcoin ETF inflows increased.</description><category>AI summary</category><source url="https://publisher.example/story">Publisher News</source></item></channel></rss>'
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, limit): return payload
        opener = type("Opener", (), {"open": lambda self, request, timeout: Response()})()
        with patch("core.market_intelligence.news_brain.build_opener", return_value=opener):
            items = fetch_rss("https://investin.news/newsdesk/feed.xml", source="InvestIn.News NewsDesk", source_id="investin_news_newsdesk")
        self.assertEqual(items[0].publisher, "Publisher News")
        self.assertEqual(items[0].content_label, "AI summary")
        brief = self.brain.analyze(items, MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(brief.findings[0].source, "Publisher News · AI summary via InvestIn.News")
        self.assertIn("secondary_ai_summary", brief.findings[0].caveats)
        self.assertLessEqual(brief.findings[0].confidence, 0.70)
        self.assertLessEqual(brief.findings[0].impact, 0.60)

    def test_contextual_hack_mention_in_summary_does_not_make_mining_article_security_event(self):
        item = NewsItem(
            "Bitcoin miners' October revenue hits $1.22bn as hashprice falls 17.54%",
            "Bitcoin.com News reports miners earned the most in a month, even as daily revenue per petahash dropped after the Binance hack.",
            "Bitcoin.com News", "https://news.example/miners", NOW.isoformat())
        brief = self.brain.analyze([item], MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        finding = brief.findings[0]
        self.assertNotIn("security", finding.categories)
        self.assertNotIn("high_impact_language", finding.reasons)
        self.assertLess(finding.impact, 0.65)
        self.assertEqual(brief.provenance["high_impact_event_count"], 0)

    def test_repeated_reports_cluster_by_event_not_headline_count(self):
        items = [
            NewsItem("Bitcoin ETF investors head for exits after record Binance hack",
                     source="Decrypt", url="https://decrypt.example/1", published_at=NOW.isoformat()),
            NewsItem("Elliptic traces stolen funds from Binance hack",
                     source="Bitcoin.com News", url="https://news.example/2", published_at=NOW.isoformat()),
            NewsItem("Brazil's largest exchange Mercado Bitcoin halts withdrawals after $40m hack",
                     source="Decrypt", url="https://decrypt.example/3", published_at=NOW.isoformat()),
            NewsItem("Mystery $106m crypto theft hits EU entity days after Binance hack",
                     source="Decrypt", url="https://decrypt.example/4", published_at=NOW.isoformat()),
        ]
        brief = self.brain.analyze(items, MarketContext("crypto", "BTCUSDT", "range"), now=NOW)
        self.assertEqual(brief.provenance["high_impact_item_count"], 4)
        self.assertEqual(brief.provenance["high_impact_event_count"], 3)
        clusters = {x["event_id"]: x["item_count"] for x in brief.provenance["high_impact_event_clusters"]}
        self.assertEqual(clusters["binance_security_incident:2026-10"], 2)
        self.assertEqual(clusters["mercado_bitcoin_security_incident:2026-10"], 1)
        self.assertEqual(clusters["eu_entity_crypto_theft:2026-10"], 1)
        self.assertIn("3 high-impact event cluster(s)", brief.headline)


    def test_dns_a_response_parser_accepts_only_public_ipv4_answers(self):
        transaction_id = 0x4A21
        qname = b"\x03www\x07example\x03com\x00"
        question = qname + struct.pack("!HH", 1, 1)
        answers = b"".join(
            b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + socket.inet_aton(address)
            for address in ("10.0.0.8", "2.21.69.40")
        )
        packet = struct.pack("!HHHHHH", transaction_id, 0x8180, 1, 2, 0, 0) + question + answers
        self.assertEqual(_parse_dns_a_response(packet, transaction_id, "www.example.com"), ["2.21.69.40"])

    def test_system_dns_resolution_wait_is_bounded_and_limits_stuck_workers(self):
        from core.market_intelligence import news_brain
        with patch.object(news_brain.socket, "getaddrinfo", side_effect=lambda *args: (time.sleep(0.3), [])[1]) as resolver:
            started = time.monotonic()
            first = news_brain._system_ipv4_addresses("slow.example", timeout_seconds=0.03)
            first_elapsed = time.monotonic() - started
            started = time.monotonic()
            second = news_brain._system_ipv4_addresses("slow.example", timeout_seconds=0.03)
            second_elapsed = time.monotonic() - started
        self.assertEqual(first, [])
        self.assertEqual(second, [])
        self.assertLess(first_elapsed, 0.15)
        self.assertLess(second_elapsed, 0.05)
        resolver.assert_called_once()

    def test_dns_fallback_retries_next_cdn_address_after_timeout(self):
        from core.market_intelligence import news_brain
        payload = (b"<rss><channel><item><title>Bank of Canada test item</title>"
                   b"<pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>")
        with (
            patch.object(news_brain, "_query_dns_a", return_value=["203.0.113.10", "203.0.113.11"]),
            patch.object(news_brain, "_system_ipv4_addresses", return_value=["198.51.100.12"]),
            patch.object(news_brain, "_fetch_rss_payload_from_ip", side_effect=[TimeoutError(), payload]) as fetch,
        ):
            items = fetch_rss(
                "https://example.test/feed", source="Example", source_id="example",
                timeout_seconds=5.0, dns_fallback_resolvers=["1.0.0.1"],
            )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Bank of Canada test item")
        self.assertEqual([call.args[1] for call in fetch.call_args_list], ["198.51.100.12", "203.0.113.10"])


    def test_dns_fallback_rejects_redirect_without_trying_another_address(self):
        from core.market_intelligence import news_brain
        redirect = HTTPError("https://example.test/feed", 302, "redirect", {}, None)
        with (
            patch.object(news_brain, "_system_ipv4_addresses", return_value=["198.51.100.12"]),
            patch.object(news_brain, "_query_dns_a") as dns_query,
            patch.object(news_brain, "_fetch_rss_payload_from_ip", side_effect=redirect) as fetch,
        ):
            with self.assertRaisesRegex(ValueError, "news source unavailable: HTTPError"):
                fetch_rss(
                    "https://example.test/feed", source="Example", source_id="example",
                    timeout_seconds=5.0, dns_fallback_resolvers=["1.0.0.1"],
                )
        fetch.assert_called_once()
        dns_query.assert_not_called()

    def test_registry_rejects_private_dns_fallback_resolver(self):
        registry_path = Path(__file__).resolve().parents[1] / "config" / "news_sources_v1.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        next(source for source in registry["sources"] if source["id"] == "boc_news")["dns_fallback_resolvers"] = ["127.0.0.1"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "public IPv4"):
                load_source_registry(path)

    def test_feed_redirects_are_rejected(self):
        class RedirectingOpener:
            def open(self, request, timeout):
                raise HTTPError(request.full_url, 302, "redirect", {}, None)
        with patch("core.market_intelligence.news_brain.build_opener", return_value=RedirectingOpener()) as builder:
            with self.assertRaisesRegex(ValueError, "news source unavailable: HTTPError"):
                fetch_rss("https://example.test/feed", source="test")
            self.assertTrue(any(isinstance(handler, _RejectRedirects) for handler in builder.call_args.args))

    def test_non_https_feed_rejected_before_network(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            fetch_rss("http://example.test/feed", source="test")


    def test_high_impact_news_older_than_confirmation_window_is_context_not_hard_veto(self):
        item = NewsItem(
            "Unexpected Bitcoin exchange hack and withdrawals suspended",
            source="ExampleWire",
            url="https://example.test/news/aged-hack",
            published_at="2026-10-23T06:00:00Z",
        )
        brief = self.brain.analyze(
            [item], MarketContext("crypto", "BTCUSDT", "range", "15m"), now=NOW
        )
        self.assertEqual(len(brief.findings), 1)
        self.assertEqual(brief.findings[0].freshness, "recent")
        self.assertNotIn("HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION", brief.veto_flags)
        self.assertEqual(brief.suggested_action, "CONTEXT_ONLY")


if __name__ == "__main__":
    unittest.main()