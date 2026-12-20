"""
Adeet AI — Live Search Source Classification & Verification Tests
Separated into:
  - Mocked unit tests (no network)
  - Live connectivity tests (require internet)
"""

import os
import sys
import json
import unittest
from unittest import mock

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.web_search import (
    AdvancedSearchEngine,
    classify_source,
    is_truly_official,
    OFFICIAL_PRIMARY_DOMAINS,
    NEWS_DOMAINS,
    SECONDARY_DOMAINS,
)


# ══════════════════════════════════════════════════════════════
# MOCKED UNIT TESTS — no network required
# ══════════════════════════════════════════════════════════════

class TestSourceClassification(unittest.TestCase):
    """Verify domain-aware source classification logic without network calls."""

    def test_official_rockstar(self):
        self.assertEqual(classify_source("Rockstar Games", "https://www.rockstargames.com/newswire"), "official")

    def test_official_playstation(self):
        self.assertEqual(classify_source("PlayStation.Blog", "https://blog.playstation.com/2026/gta"), "official")

    def test_official_take2(self):
        self.assertEqual(classify_source("Take-Two Interactive", "https://www.take2games.com/news"), "official")

    def test_official_openai(self):
        self.assertEqual(classify_source("OpenAI", "https://openai.com/blog/gpt-5"), "official")

    def test_news_reuters(self):
        self.assertEqual(classify_source("Reuters", "https://www.reuters.com/technology/gaming"), "news")

    def test_news_bbc(self):
        self.assertEqual(classify_source("BBC", "https://www.bbc.com/news/technology-123"), "news")

    def test_news_washington_post(self):
        self.assertEqual(classify_source("The Washington Post", "https://www.washingtonpost.com/gaming/gta6"), "news")

    def test_news_mashable(self):
        self.assertEqual(classify_source("Mashable", "https://mashable.com/article/gta-6-review"), "news")

    def test_news_polygon(self):
        self.assertEqual(classify_source("Polygon", "https://www.polygon.com/reviews/gta-vi"), "news")

    def test_news_gamesindustry(self):
        self.assertEqual(classify_source("GamesIndustry.biz", "https://www.gamesindustry.biz/gta6"), "news")

    def test_news_ign(self):
        self.assertEqual(classify_source("IGN", "https://www.ign.com/articles/gta-6"), "news")

    def test_news_the_federal(self):
        self.assertEqual(classify_source("The Federal", "https://thefederal.com/opinion/cjp"), "news")

    def test_news_ndtv(self):
        self.assertEqual(classify_source("NDTV", "https://www.ndtv.com/india-news/xyz"), "news")

    def test_reference_wikipedia(self):
        self.assertEqual(classify_source("Wikipedia", "https://en.wikipedia.org/wiki/CJP"), "reference")

    def test_secondary_reddit(self):
        self.assertEqual(classify_source("Reddit", "https://www.reddit.com/r/gaming/comments/xyz"), "secondary")

    def test_secondary_fandom(self):
        self.assertEqual(classify_source("Fandom", "https://gta.fandom.com/wiki/GTA_VI"), "secondary")

    def test_unknown_random(self):
        self.assertEqual(classify_source("Some Blog", "https://randomblog.example.com/gta6"), "unknown")


class TestIsTrulyOfficial(unittest.TestCase):
    """Verify is_truly_official never returns True for news outlets."""

    def test_rockstar_is_official(self):
        self.assertTrue(is_truly_official("Rockstar Games", "https://www.rockstargames.com/newswire"))

    def test_playstation_blog_is_official(self):
        self.assertTrue(is_truly_official("PlayStation.Blog", "https://blog.playstation.com/post"))

    def test_reuters_not_official(self):
        self.assertFalse(is_truly_official("Reuters", "https://www.reuters.com/tech"))

    def test_bbc_not_official(self):
        self.assertFalse(is_truly_official("BBC", "https://www.bbc.com/news"))

    def test_mashable_not_official(self):
        self.assertFalse(is_truly_official("Mashable", "https://mashable.com/article"))

    def test_polygon_not_official(self):
        self.assertFalse(is_truly_official("Polygon", "https://www.polygon.com/review"))

    def test_washington_post_not_official(self):
        self.assertFalse(is_truly_official("Washington Post", "https://www.washingtonpost.com/gaming"))

    def test_gamesindustry_not_official(self):
        self.assertFalse(is_truly_official("GamesIndustry.biz", "https://www.gamesindustry.biz/article"))


class TestSearchResultStructure(unittest.TestCase):
    """Verify search results contain all required fields."""

    REQUIRED_FIELDS = [
        "title", "url", "original_url", "source", "published_at",
        "source_type", "is_official", "verification_status",
    ]

    def _make_fake_rss(self):
        return """<?xml version="1.0"?>
        <rss><channel><item>
        <title>CJP warns against delimitation - The Federal</title>
        <link>https://news.google.com/rss/articles/fake123</link>
        <pubDate>Sat, 28 Nov 2026 09:31:59 GMT</pubDate>
        <description>CJP issued a warning about the delimitation bill.</description>
        </item></channel></rss>"""

    def _mock_get(self, url, headers=None, timeout=None):
        class Resp:
            def __init__(self, content, status_code=200):
                self.content = content.encode()
                self.status_code = status_code
                self.url = url
            def json(self):
                return {}
        if "news.google.com/rss" in url:
            return Resp(self._make_fake_rss())
        if "api.duckduckgo.com" in url:
            return Resp(json.dumps({"AbstractText": "", "RelatedTopics": []}))
        if "en.wikipedia.org" in url:
            return Resp(json.dumps({"title": "", "extract": ""}))
        # HEAD request for URL resolution
        return Resp("")

    @mock.patch("core.web_search.requests")
    def test_result_has_all_fields(self, mock_requests):
        mock_requests.get = self._mock_get
        mock_requests.head = lambda *a, **kw: type("R", (), {"url": "https://thefederal.com/article", "status_code": 200})()

        engine = AdvancedSearchEngine()
        results = engine.search("What is CJP?", force_refresh=True)
        self.assertTrue(len(results) > 0, "Expected at least one result")
        for field in self.REQUIRED_FIELDS:
            self.assertIn(field, results[0], f"Missing field: {field}")

    @mock.patch("core.web_search.requests")
    def test_news_source_not_marked_official(self, mock_requests):
        mock_requests.get = self._mock_get
        mock_requests.head = lambda *a, **kw: type("R", (), {"url": "https://thefederal.com/article", "status_code": 200})()

        engine = AdvancedSearchEngine()
        results = engine.search("What is CJP?", force_refresh=True)
        for r in results:
            if r["source"] == "The Federal":
                self.assertFalse(r["is_official"], "The Federal must NOT be classified as official")
                self.assertEqual(r["source_type"], "news")


class TestProviderFallback(unittest.TestCase):
    """Verify graceful degradation when providers fail."""

    @mock.patch("core.web_search.requests")
    def test_all_providers_fail_returns_empty(self, mock_requests):
        mock_requests.get = mock.Mock(side_effect=Exception("Network down"))
        mock_requests.head = mock.Mock(side_effect=Exception("Network down"))
        engine = AdvancedSearchEngine()
        results = engine.search("test query 12345", force_refresh=True)
        self.assertIsInstance(results, list)
        self.assertEqual(len(results), 0)
        self.assertTrue(len(engine._provider_errors) > 0, "Provider errors should be recorded")

    @mock.patch("core.web_search.requests")
    def test_partial_failure_still_returns_results(self, mock_requests):
        call_count = [0]
        def selective_fail(url, *a, **kw):
            call_count[0] += 1
            if "news.google.com" in url:
                raise Exception("Google blocked")
            if "api.duckduckgo.com" in url:
                raise Exception("DDG timeout")
            if "en.wikipedia.org" in url:
                class Resp:
                    status_code = 200
                    content = json.dumps({
                        "title": "CJP",
                        "extract": "CJP may refer to several organisations.",
                        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/CJP"}}
                    }).encode()
                    def json(self): return json.loads(self.content)
                return Resp()
            class EmptyResp:
                status_code = 404
                content = b""
                url = url
            return EmptyResp()

        mock_requests.get = selective_fail
        mock_requests.head = mock.Mock(side_effect=Exception("N/A"))

        engine = AdvancedSearchEngine()
        results = engine.search("What is CJP?", force_refresh=True)
        self.assertTrue(len(results) > 0, "Should get Wikipedia result even if others fail")
        self.assertEqual(results[0]["source"], "Wikipedia")
        self.assertEqual(results[0]["source_type"], "reference")


class TestDuplicateRemoval(unittest.TestCase):
    """Verify deduplication works correctly."""

    def test_duplicate_titles_removed(self):
        engine = AdvancedSearchEngine()
        fake_hits = [
            {"title": "GTA VI Launch", "snippet": "a", "url": "https://a.com", "original_url": None,
             "source": "A", "published_at": "", "source_type": "news", "is_official": False, "verification_status": "unverified"},
            {"title": "GTA VI Launch", "snippet": "b", "url": "https://b.com", "original_url": None,
             "source": "B", "published_at": "", "source_type": "news", "is_official": False, "verification_status": "unverified"},
        ]
        ranked = engine._rank_sources(fake_hits, "GTA VI")
        self.assertEqual(len(ranked), 1, "Duplicate titles should be removed")


class TestMissingPublicationDate(unittest.TestCase):
    """Verify results with missing dates are handled gracefully."""

    def test_empty_pub_date_accepted(self):
        engine = AdvancedSearchEngine()
        fake_hits = [
            {"title": "AI News", "snippet": "summary", "url": "https://test.com", "original_url": None,
             "source": "Test", "published_at": "", "source_type": "unknown", "is_official": False, "verification_status": "unverified"},
        ]
        ranked = engine._rank_sources(fake_hits, "AI news")
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["published_at"], "")


# ══════════════════════════════════════════════════════════════
# LIVE CONNECTIVITY TESTS — require internet
# ══════════════════════════════════════════════════════════════

class TestLiveSearchConnectivity(unittest.TestCase):
    """
    These tests make real HTTP requests. They verify:
    - Real results are returned
    - Source classification is correct on live data
    - No news publisher is incorrectly marked official
    """

    KNOWN_NEWS_PUBLISHERS = {
        "Reuters", "BBC", "The Guardian", "The Washington Post",
        "Mashable", "Polygon.com", "Polygon", "GamesIndustry.biz",
        "The Federal", "The New Indian Express", "Telegraph India",
        "The Rundown AI", "TechCrunch", "The Verge",
    }

    def setUp(self):
        self.engine = AdvancedSearchEngine()

    def test_live_cjp_query(self):
        results = self.engine.search("What is CJP?", max_results=5, force_refresh=True)
        self.assertTrue(len(results) > 0, "Live search must return results for CJP")
        for r in results:
            self.assertIn("source_type", r)
            self.assertIn("is_official", r)
            if r["source"] in self.KNOWN_NEWS_PUBLISHERS:
                self.assertFalse(r["is_official"], f"{r['source']} must not be official")

    def test_live_india_today_query(self):
        results = self.engine.search("What happened in India today?", max_results=5, force_refresh=True)
        self.assertTrue(len(results) > 0, "Live search must return results for India news")

    def test_live_ai_news_query(self):
        results = self.engine.search("Latest AI news", max_results=5, force_refresh=True)
        self.assertTrue(len(results) > 0, "Live search must return results for AI news")

    def test_live_gta_vi_query(self):
        results = self.engine.search("Has GTA VI been released?", max_results=5, force_refresh=True)
        self.assertTrue(len(results) > 0, "Live search must return GTA VI results")
        # Verify no news publisher is marked official
        for r in results:
            if r["source"] in self.KNOWN_NEWS_PUBLISHERS:
                self.assertFalse(r["is_official"],
                                 f"FAIL: {r['source']} incorrectly marked official for GTA VI query")

    def test_live_results_have_real_urls(self):
        results = self.engine.search("technology news 2026", max_results=3, force_refresh=True)
        for r in results:
            self.assertTrue(r["url"].startswith("http"), f"URL must be real: {r['url']}")

    def test_live_no_fabricated_dates(self):
        results = self.engine.search("India news", max_results=5, force_refresh=True)
        for r in results:
            pub = r.get("published_at", "")
            # If a date is present, it should look like an RFC 2822 date string
            if pub:
                self.assertTrue(len(pub) > 10, f"Publication date looks fabricated: {pub}")

    def test_live_provider_errors_recorded(self):
        """Even on success, provider_errors list should exist."""
        self.engine.search("test query", force_refresh=True)
        self.assertIsInstance(self.engine._provider_errors, list)


if __name__ == "__main__":
    unittest.main()
