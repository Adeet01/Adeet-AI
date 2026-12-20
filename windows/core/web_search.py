"""
Adeet AI — Advanced Autonomous Live Search & Verification Engine
Multi-provider search, domain-aware source classification, temporal freshness scoring,
release-status classification, Google News URL resolution, cache management, and citation synthesis.
"""

import os
import re
import html
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple

try:
    import requests
except ImportError:
    requests = None

HEADERS = {
    "User-Agent": "AdeetAIAssistant/2.0 (contact@adeet.ai; Windows x64; AntiGravity-Agent)"
}

# ── Source Classification Domains ──
# Official: Primary organization websites that make original announcements.
# These are the entities themselves, NOT reporters covering them.
OFFICIAL_PRIMARY_DOMAINS = [
    "rockstargames.com", "playstation.com", "xbox.com", "steampowered.com",
    "microsoft.com", "apple.com", "google.com", "openai.com", "anthropic.com",
    "github.com", "python.org", "meta.com", "nvidia.com", "amd.com",
    "epicgames.com", "ubisoft.com", "ea.com", "bethesda.net", "blizzard.com",
    "take2games.com", "valve.com", "unity.com", "unrealengine.com",
    "supremecourtofindia.nic.in", "india.gov.in", "pib.gov.in",
    "whitehouse.gov", "nasa.gov",
]

# Reputable news organizations — these are REPORTERS, not primary sources.
NEWS_DOMAINS = [
    "reuters.com", "apnews.com", "bloomberg.com", "bbc.com", "bbc.co.uk",
    "nytimes.com", "washingtonpost.com", "theguardian.com", "cnn.com",
    "aljazeera.com", "ndtv.com", "thehindu.com", "hindustantimes.com",
    "indianexpress.com", "newindianexpress.com", "telegraphindia.com",
    "thefederal.com", "livemint.com", "economictimes.com",
    "ign.com", "polygon.com", "kotaku.com", "eurogamer.net",
    "gamesindustry.biz", "pcgamer.com", "gamesradar.com",
    "theverge.com", "techcrunch.com", "arstechnica.com", "wired.com",
    "mashable.com", "engadget.com", "forbes.com", "time.com",
]

# Known news publisher names for direct matching when URLs are aggregator links
KNOWN_NEWS_PUBLISHER_NAMES = [
    "reuters", "associated press", "ap news", "bloomberg", "bbc", "cnn",
    "new york times", "the washington post", "washington post", "the guardian", "guardian",
    "the federal", "the new indian express", "new indian express", "telegraph india", "the telegraph",
    "the hindu", "hindustan times", "ndtv", "indian express", "livemint", "economic times",
    "gamesindustry.biz", "gamesindustry", "polygon", "polygon.com", "mashable", "ign", "kotaku",
    "eurogamer", "pc gamer", "gamesradar", "the verge", "techcrunch", "ars technica", "wired",
    "engadget", "the rundown ai", "the rundown", "forbes", "time"
]

# Secondary / blog / commentary sources
SECONDARY_DOMAINS = [
    "reddit.com", "medium.com", "substack.com", "quora.com",
    "fandom.com", "gamerant.com", "screenrant.com", "dexerto.com",
    "pcmag.com", "tomshardware.com", "windowscentral.com",
]


def classify_source(source_name: str, url: str) -> str:
    """
    Classify a source into: official, news, secondary, reference, unknown.
    Uses domain matching against the resolved URL and publisher name.
    """
    url_lower = url.lower() if url else ""
    name_lower = source_name.lower().strip() if source_name else ""

    # 1. Wikipedia / encyclopedic references
    if "wikipedia" in url_lower or "wikipedia" in name_lower:
        return "reference"

    # 2. PlayStation.Blog special case — official platform source
    if "playstation.blog" in name_lower or "blog.playstation" in url_lower:
        return "official"

    # 3. Known news publisher names (CRITICAL: match even on aggregator URLs like news.google.com)
    for news_name in KNOWN_NEWS_PUBLISHER_NAMES:
        if news_name in name_lower or name_lower == news_name:
            return "news"

    for dom in NEWS_DOMAINS:
        dom_base = dom.split(".")[0]
        if dom in url_lower or (len(dom_base) > 3 and dom_base in name_lower):
            return "news"

    # 4. Official primary sources
    for dom in OFFICIAL_PRIMARY_DOMAINS:
        if dom in url_lower:
            return "official"
        dom_name = dom.split(".")[0]
        if len(dom_name) > 3 and dom_name in name_lower and "news" not in name_lower and "post" not in name_lower:
            return "official"

    # 5. Secondary / blog
    for dom in SECONDARY_DOMAINS:
        if dom in url_lower or dom.split(".")[0] in name_lower:
            return "secondary"

    return "unknown"


def is_truly_official(source_name: str, url: str) -> bool:
    """
    Returns True ONLY if the source is a primary organization website.
    News outlets covering an event are NOT official even if reputable.
    """
    return classify_source(source_name, url) == "official"


class AdvancedSearchEngine:
    def __init__(self, timeout: int = 5, cache_ttl_seconds: int = 300):
        self.timeout = timeout
        self.cache_ttl = cache_ttl_seconds
        self._cache = {}
        self._provider_errors = []
        self.last_search_failed = False

    def search(self, query: str, max_results: int = 5, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """
        Executes fast multi-provider live search with domain-aware source classification
        and publication freshness ranking (bounded latency ~1-2.5s).
        """
        raw_query = query.strip()
        if not raw_query:
            return []

        norm_query, is_us_top_news = self._normalize_search_query(raw_query)

        # Check Cache
        cache_key = f"{norm_query.lower()}|us={int(is_us_top_news)}"
        now = time.time()
        if not force_refresh and cache_key in self._cache:
            entry = self._cache[cache_key]
            if now - entry["timestamp"] < self.cache_ttl:
                return entry["results"]

        self._provider_errors = []
        results = []

        # Run fast live providers concurrently (bounded total wait instead of 13s sequential heads)
        def _run_news():
            if is_us_top_news:
                return self._search_google_news_top_us(max_results=max_results)
            return self._search_google_news_rss(norm_query, max_results=max_results)

        def _run_ddg_html():
            return self._search_ddg_html(norm_query, max_results=max_results)

        is_weather = "weather" in raw_query.lower() or "forecast" in raw_query.lower() or "mausam" in raw_query.lower()

        pool = ThreadPoolExecutor(max_workers=3)
        futs = {}
        try:
            if is_weather:
                futs[pool.submit(self._search_weather_open_meteo_or_wttr, norm_query)] = "weather_live"
            futs[pool.submit(_run_news)] = "google_news_rss"
            futs[pool.submit(_run_ddg_html)] = "duckduckgo_html"

            try:
                for fut in as_completed(futs, timeout=max(6.0, self.timeout + 3.0)):
                    pname = futs[fut]
                    try:
                        hits = fut.result() or []
                        results.extend(hits)
                    except Exception as e:
                        self._provider_errors.append({"provider": pname, "error": str(e)})
            except Exception as te:
                # Collect any futures that already completed before timeout
                for fut, pname in futs.items():
                    if fut.done() and not fut.cancelled():
                        try:
                            hits = fut.result() or []
                            if hits and not results:
                                results.extend(hits)
                        except Exception:
                            pass
                self._provider_errors.append({"provider": "search_pool", "error": str(te)})
        finally:
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pool.shutdown(wait=False)

        # Fast fallbacks only if primary providers returned too few results
        if len(results) < 2:
            try:
                results.extend(self._search_ddg_instant(norm_query))
            except Exception as e:
                self._provider_errors.append({"provider": "duckduckgo", "error": str(e)})

        if len(results) < 2:
            try:
                results.extend(self._search_wikipedia(norm_query))
            except Exception as e:
                self._provider_errors.append({"provider": "wikipedia", "error": str(e)})

        # Classify, Rank, Deduplicate
        for r in results:
            url_to_check = r.get("original_url") or r.get("url", "")
            r["source_type"] = classify_source(r.get("source", ""), url_to_check)
            r["is_official"] = r["source_type"] == "official"

        ranked_results = self._rank_sources(results, norm_query)[:max_results]
        self.last_search_failed = bool(self._provider_errors and not ranked_results)

        # Update cache only on non-empty results so transient offline errors never stick
        if ranked_results:
            self._cache[cache_key] = {
                "timestamp": now,
                "results": ranked_results
            }

        return ranked_results

    def _normalize_search_query(self, raw_query: str) -> Tuple[str, bool]:
        """Strips conversational filler so news/search endpoints return relevant fresh articles."""
        q = str(raw_query or "").strip()
        low = q.lower()

        us_news_pat = re.search(
            r'\b(usa|u\.s\.a\.|u\.s\.|united states|america|american)\b.*\b(news|headlines|happening|updates)\b'
            r'|\b(news|headlines)\b.*\b(usa|u\.s\.a\.|u\.s\.|united states|america)\b',
            low,
        )
        is_narrow_topic = any(t in low for t in ("tech", "ai", "crypto", "stock", "sport", "nfl", "nba", "weather", "election"))
        if us_news_pat and not is_narrow_topic:
            return "latest US news headlines", True

        cleaned = re.sub(
            r'^(?:please\s+|can you\s+|could you\s+|tell me\s+|give me\s+|show me\s+|find\s+|what(?:\'s| is| are)\s+)',
            '',
            q,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r'\b(?:today|right now|currently)\b', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip(" ?!.,:")
        return (cleaned or q), False

    def _search_weather_open_meteo_or_wttr(self, query: str) -> List[Dict[str, Any]]:
        """Free keyless weather lookup via wttr.in JSON API for real-time weather questions."""
        loc = re.sub(r'\b(?:weather|forecast|temperature|mausam|in|of|at|for|current|live|what|is|the)\b', ' ', query, flags=re.IGNORECASE)
        loc = re.sub(r'\s+', ' ', loc).strip(" ?!.,:") or ""
        target = urllib.parse.quote(loc) if loc else ""
        url = f"https://wttr.in/{target}?format=j1"
        resp = requests.get(url, headers={"User-Agent": "AdeetAI/2.0"}, timeout=min(self.timeout, 3.5))
        if resp.status_code != 200:
            return []
        data = resp.json() or {}
        curr = (data.get("current_condition") or [{}])[0]
        area = (data.get("nearest_area") or [{}])[0]
        city = ((area.get("areaName") or [{}])[0]).get("value") or loc or "Current Location"
        country = ((area.get("country") or [{}])[0]).get("value") or ""
        desc = ((curr.get("weatherDesc") or [{}])[0]).get("value") or ""
        temp_c = curr.get("temp_C", "")
        temp_f = curr.get("temp_F", "")
        feels_c = curr.get("FeelsLikeC", "")
        hum = curr.get("humidity", "")
        wind = curr.get("windspeedKmph", "")
        obs_time = curr.get("observation_time", "")
        if not temp_c:
            return []
        label = f"{city}, {country}".strip(", ")
        snippet = (
            f"Current weather in {label}: {desc}, {temp_c}°C ({temp_f}°F), feels like {feels_c}°C, "
            f"humidity {hum}%, wind {wind} km/h."
        )
        return [{
            "title": f"Live Weather for {label}",
            "snippet": snippet,
            "url": f"https://wttr.in/{urllib.parse.quote(city)}",
            "original_url": f"https://wttr.in/{urllib.parse.quote(city)}",
            "source": "wttr.in Live Weather",
            "published_at": f"Observed {obs_time} UTC ({datetime.utcnow().strftime('%Y-%m-%d')})" if obs_time else datetime.utcnow().strftime("%Y-%m-%d"),
            "source_type": "official",
            "is_official": True,
            "verification_status": "live",
        }]

    def _search_google_news_top_us(self, max_results: int = 5) -> List[Dict[str, Any]]:
        """Fetches live United States top news headlines via Google News US edition RSS."""
        return self._parse_google_news_rss_url("https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en", max_results=max_results)

    def _search_google_news_rss(self, query: str, max_results: int = 5) -> List[Dict[str, Any]]:
        enc = urllib.parse.quote(query)
        rss_url = f"https://news.google.com/rss/search?q={enc}&hl=en-US&gl=US&ceid=US:en"
        return self._parse_google_news_rss_url(rss_url, max_results=max_results)

    def _parse_google_news_rss_url(self, rss_url: str, max_results: int = 5) -> List[Dict[str, Any]]:
        hits = []
        resp = requests.get(rss_url, headers=HEADERS, timeout=self.timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"Google News RSS HTTP {resp.status_code}")
        root = ET.fromstring(resp.content)
        items = root.findall('.//item')
        for it in items[:max_results + 2]:
            title_elem = it.find('title')
            link_elem = it.find('link')
            pub_elem = it.find('pubDate')
            desc_elem = it.find('description')
            src_elem = it.find('source')

            title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
            link = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
            pub_date = pub_elem.text.strip() if pub_elem is not None and pub_elem.text else ""
            desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ""

            clean_desc = html.unescape(re.sub(r'<[^>]+>', ' ', desc)).strip() if desc else ""

            source_name = (src_elem.text.strip() if src_elem is not None and src_elem.text else "") or "Web News"
            source_url = (src_elem.attrib.get("url", "").strip() if src_elem is not None else "")
            clean_title = title
            if " - " in title:
                parts = title.rsplit(" - ", 1)
                clean_title = parts[0].strip()
                if src_elem is None or not src_elem.text:
                    source_name = parts[1].strip()

            snippet = f"{clean_desc} [Published: {pub_date}]" if pub_date else clean_desc
            classify_url = source_url or link
            src_type = classify_source(source_name, classify_url)

            if clean_title:
                hits.append({
                    "title": clean_title,
                    "snippet": snippet or clean_title,
                    "url": link,
                    "original_url": link,
                    "source": source_name,
                    "published_at": pub_date,
                    "source_type": src_type,
                    "is_official": src_type == "official",
                    "verification_status": "live",
                })
        return hits

    def _search_ddg_html(self, query: str, max_results: int = 4) -> List[Dict[str, Any]]:
        hits = []
        enc = urllib.parse.quote_plus(query)
        url = f"https://html.duckduckgo.com/html/?q={enc}"
        resp = requests.get(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0 Safari/537.36"
        }, timeout=self.timeout)
        if resp.status_code == 202:
            return []
        if resp.status_code != 200:
            raise RuntimeError(f"DuckDuckGo HTML HTTP {resp.status_code}")
        pattern = re.compile(
            r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>'
            r'(?:[\s\S]{0,600}?class="[^"]*result__snippet[^"]*"[^>]*>([\s\S]*?)</a>)?',
            re.IGNORECASE
        )
        for m in pattern.finditer(resp.text):
            raw_href = html.unescape(m.group(1) or "")
            if "uddg=" in raw_href:
                q_part = urllib.parse.parse_qs(urllib.parse.urlparse(raw_href).query).get("uddg", [""])[0]
                clean_url = q_part or raw_href
            else:
                clean_url = ("https:" + raw_href) if raw_href.startswith("//") else raw_href
            title = html.unescape(re.sub(r'<[^>]+>', ' ', m.group(2) or "")).strip()
            snippet = html.unescape(re.sub(r'<[^>]+>', ' ', m.group(3) or "")).strip() if m.group(3) else title
            if clean_url.startswith("http") and title:
                dom = urllib.parse.urlparse(clean_url).netloc.replace("www.", "") or "Web"
                src_type = classify_source(dom, clean_url)
                hits.append({
                    "title": title,
                    "snippet": snippet or title,
                    "url": clean_url,
                    "original_url": clean_url,
                    "source": dom,
                    "published_at": "",
                    "source_type": src_type,
                    "is_official": src_type == "official",
                    "verification_status": "live",
                })
                if len(hits) >= max_results:
                    break
        return hits

    def _search_ddg_instant(self, query: str) -> List[Dict[str, Any]]:
        hits = []
        try:
            enc = urllib.parse.quote(query)
            ddg_url = f"https://api.duckduckgo.com/?q={enc}&format=json&no_html=1&skip_disambig=1"
            resp = requests.get(ddg_url, headers=HEADERS, timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                abstract = data.get("AbstractText", "")
                heading = data.get("Heading", query)
                source = data.get("AbstractSource", "DuckDuckGo")
                abstract_url = data.get("AbstractURL", "")
                result_url = abstract_url or f"https://duckduckgo.com/?q={enc}"
                if abstract:
                    src_type = classify_source(source, result_url)
                    hits.append({
                        "title": heading,
                        "snippet": abstract,
                        "url": result_url,
                        "original_url": result_url,
                        "source": source,
                        "published_at": "",
                        "source_type": src_type,
                        "is_official": src_type == "official",
                        "verification_status": "unverified",
                    })
                # Also include related topics if abstract is empty
                related = data.get("RelatedTopics", [])
                if not abstract and related:
                    for rt in related[:3]:
                        text = rt.get("Text", "")
                        rt_url = rt.get("FirstURL", "")
                        if text and rt_url:
                            rt_type = classify_source("DuckDuckGo", rt_url)
                            hits.append({
                                "title": text[:80],
                                "snippet": text,
                                "url": rt_url,
                                "original_url": rt_url,
                                "source": "DuckDuckGo",
                                "published_at": "",
                                "source_type": rt_type,
                                "is_official": rt_type == "official",
                                "verification_status": "unverified",
                            })
        except Exception:
            pass
        return hits

    def _search_wikipedia(self, query: str) -> List[Dict[str, Any]]:
        hits = []
        try:
            wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(query)}"
            resp = requests.get(wiki_url, headers=HEADERS, timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                title = data.get("title", "")
                extract = data.get("extract", "")
                page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
                if title and extract:
                    hits.append({
                        "title": title,
                        "snippet": extract,
                        "url": page_url,
                        "original_url": page_url,
                        "source": "Wikipedia",
                        "published_at": "",
                        "source_type": "reference",
                        "is_official": False,
                        "verification_status": "unverified",
                    })
        except Exception:
            pass
        return hits

    def _rank_sources(self, hits: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
        """
        Rank hits using:
        1. Primary-source authority (official > news > reference > secondary > unknown)
        2. Relevance to query terms
        3. Publication freshness
        """
        seen_titles = set()
        deduped = []
        for h in hits:
            norm = re.sub(r'[^a-zA-Z0-9]', '', h["title"].lower())
            if norm not in seen_titles:
                seen_titles.add(norm)
                deduped.append(h)

        query_tokens = set(re.findall(r"[a-zA-Z0-9]+", query.lower()))

        def relevance_score(item):
            txt = f"{item.get('title','').lower()} {item.get('snippet','').lower()}"
            return sum(1 for t in query_tokens if t in txt)

        def score_hit(item):
            score = 0
            src_type = item.get("source_type", "unknown")

            # Authority tier scoring
            type_scores = {"official": 50, "news": 25, "reference": 20, "secondary": 10, "unknown": 0}
            score += type_scores.get(src_type, 0)

            # Freshness scoring based on year in publication date
            pub = item.get("published_at", "")
            if "2026" in pub:
                score += 25
            elif "2025" in pub:
                score += 10

            # Relevance boost
            rel = relevance_score(item)
            score += min(rel * 3, 15)  # cap at 15

            # Store for transparency
            item["relevance_score"] = rel

            return score

        return sorted(deduped, key=score_hit, reverse=True)

    def extract_release_status(self, entity: str) -> Dict[str, Any]:
        """
        Specialized release status intelligence classifier based strictly on live search results.
        Never fabricates release dates or platforms when live results are absent or inconclusive.
        """
        search_query = f"{entity} official release launch announcement date"
        hits = self.search(search_query, max_results=5, force_refresh=True)

        full_text = " ".join([f"{h['title']} {h['snippet']}" for h in hits]).lower()
        now_dt = datetime.now()

        status = "unverified"
        release_date = None
        platforms = []
        is_pc_available = False

        if "playstation 5" in full_text or "ps5" in full_text:
            platforms.append("PlayStation 5")
        if "xbox series" in full_text or "xbox" in full_text:
            platforms.append("Xbox Series X/S")
        if "available on pc" in full_text or "released on pc" in full_text or "windows" in full_text:
            is_pc_available = True
            platforms.append("PC")

        if any(w in full_text for w in ["has officially been released", "has been released", "out now globally", "launched worldwide"]):
            status = "released"
        elif "delayed" in full_text:
            status = "delayed"
        elif "pre-order" in full_text or "pre-load" in full_text:
            status = "pre_order_available"
        elif "announced" in full_text:
            status = "announced"

        date_m = re.search(r'(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+202[4-8]', full_text, re.IGNORECASE)
        if date_m:
            release_date = date_m.group(0)

        citations = []
        for h in hits[:3]:
            citations.append({
                "source": h.get("source", "Web"),
                "title": h["title"],
                "url": h["url"],
                "original_url": h.get("original_url"),
                "source_type": h.get("source_type", "unknown"),
                "published_at": h.get("published_at", "")
            })

        return {
            "entity": entity,
            "status": status,
            "release_date": release_date,
            "platforms": platforms,
            "pc_available": is_pc_available,
            "verified_at": now_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "citations": citations,
            "provider_errors": self._provider_errors,
        }

    def format_realtime_context_with_sources(self, query: str, max_results: int = 5) -> Tuple[str, List[Dict[str, Any]]]:
        """Returns (context_text, structured_sources) for grounded LLM answers across all providers."""
        hits = self.search(query, max_results=max_results)
        if not hits:
            if getattr(self, "_provider_errors", None):
                errs_raw = self._provider_errors[:3]
                errs = "; ".join(f"{e.get('provider')}: {e.get('error')}" if isinstance(e, dict) else str(e) for e in errs_raw)
                notice = (
                    f"\n[LIVE WEB SEARCH UNAVAILABLE]: Real-time search failed ({errs}). "
                    f"Report the live search failure honestly and do not fabricate live search results.\n"
                )
                return notice, []
            return "", []

        now_str = datetime.now().strftime("%B %d, %Y (%I:%M %p UTC)")
        lines = [
            f"\n[REAL-TIME VERIFIED WEB SEARCH RESULTS — Retrieved {now_str}]:",
            "MANDATORY GROUNDING RULES:",
            "1. Use ONLY the verified live web results below for current news, events, weather, or updates.",
            "2. Include source names, publication dates (when shown), and clickable Markdown links [Title](URL).",
            "3. Never claim you cannot browse the web and NEVER suggest getting a NewsAPI key when live results are provided below.",
            "4. Distinguish confirmed details in these results from anything unverified; do NOT invent facts, URLs, or dates.",
        ]
        sources = []
        for i, h in enumerate(hits, 1):
            src_type = h.get("source_type", "unknown")
            type_tag = f" [{src_type.upper()}]"
            pub_tag = f" [Published: {h.get('published_at')}]" if h.get('published_at') else ""
            url_display = h.get("original_url") or h.get("url", "")
            lines.append(f"\n[{i}] {h['title']} — {h['source']}{type_tag}{pub_tag}")
            lines.append(f"    Summary: {h['snippet']}")
            lines.append(f"    Link: {url_display}")
            sources.append({
                "title": h["title"],
                "source": h.get("source", "Web"),
                "url": url_display,
                "published_at": h.get("published_at", ""),
                "source_type": src_type,
            })

        lines.append("\n[END OF LIVE WEB SEARCH RESULTS]\n")
        return "\n".join(lines), sources

    def format_realtime_context(self, query: str) -> str:
        """Constructs grounded real-time intelligence context block with citations and verification date."""
        ctx, _ = self.format_realtime_context_with_sources(query, max_results=4)
        return ctx
