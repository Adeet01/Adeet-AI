"""
Web Scraper & Headless Browser DOM Extractor Engine
Supports fast async DOM/media extraction via httpx + BeautifulSoup,
and headless Chromium/Edge extraction for dynamic JavaScript execution.
"""

import os
import re
import sys
import json
import time
import asyncio
import subprocess
import tempfile
import urllib.parse
from typing import Dict, Any, List, Optional

try:
    import httpx
except ImportError:
    httpx = None

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache"
}


class WebScraperEngine:
    def __init__(self):
        self.browser_exe = self._resolve_browser_binary()

    def _resolve_browser_binary(self) -> Optional[str]:
        for p in CHROME_PATHS:
            if os.path.exists(p):
                return p
        return None

    def scrape_url(self, url: str, dynamic_js: bool = False, timeout: int = 15) -> Dict[str, Any]:
        """
        Scrapes a URL. Extracts title, clean text, links, media (images, videos), and meta headers.
        If dynamic_js=True, runs headless Chromium to evaluate client-side JavaScript.
        """
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        if dynamic_js and self.browser_exe:
            return self._scrape_with_headless_browser(url, timeout=timeout)
        else:
            return self._scrape_with_http(url, timeout=timeout)

    def _scrape_with_http(self, url: str, timeout: int = 15) -> Dict[str, Any]:
        start = time.time()
        try:
            with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=timeout, verify=True) as client:
                resp = client.get(url)
                status_code = resp.status_code
                html = resp.text
        except Exception as e:
            # Fallback to headless browser if direct HTTP request blocks or fails
            if self.browser_exe:
                return self._scrape_with_headless_browser(url, timeout=timeout)
            return {
                "status": "error",
                "url": url,
                "error": str(e),
                "elapsed_ms": int((time.time() - start) * 1000)
            }

        parsed = self._parse_html_content(html, url)
        parsed["status_code"] = status_code
        parsed["render_mode"] = "direct_http"
        parsed["elapsed_ms"] = int((time.time() - start) * 1000)
        return parsed

    def _scrape_with_headless_browser(self, url: str, timeout: int = 15) -> Dict[str, Any]:
        """
        Uses native headless Chrome/Edge DOM dump with --headless=new and --dump-dom.
        Zero third-party driver dependencies required.
        """
        start = time.time()
        if not self.browser_exe:
            return {"status": "error", "message": "Headless browser binary not found."}

        cmd = [
            self.browser_exe,
            "--headless=new",
            "--disable-gpu",
            "--disable-extensions",
            "--no-sandbox",
            "--disable-software-rasterizer",
            "--dump-dom",
            url
        ]

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
            html = res.stdout
            if not html or len(html) < 20:
                html = res.stderr
        except Exception as e:
            return {
                "status": "error",
                "url": url,
                "error": f"Headless browser error: {str(e)}",
                "elapsed_ms": int((time.time() - start) * 1000)
            }

        parsed = self._parse_html_content(html, url)
        parsed["status_code"] = 200
        parsed["render_mode"] = "headless_chromium"
        parsed["elapsed_ms"] = int((time.time() - start) * 1000)
        return parsed

    def _parse_html_content(self, html: str, base_url: str) -> Dict[str, Any]:
        if not html:
            return {"status": "error", "message": "Empty response body", "url": base_url}

        if BeautifulSoup:
            soup = BeautifulSoup(html, "html.parser")
            published_at = ""
            # Extract publication timestamp before stripping <meta> and <script> tags
            for meta in soup.find_all("meta"):
                key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
                if key in ("article:published_time", "og:published_time", "pubdate", "datepublished", "publishdate", "dc.date.issued"):
                    val = (meta.get("content") or "").strip()
                    if val:
                        published_at = val
                        break
            if not published_at:
                t_el = soup.find("time", datetime=True)
                if t_el:
                    published_at = str(t_el.get("datetime") or "").strip()
            # Remove scripts and style junk
            for tag in soup(["script", "style", "noscript", "svg", "meta"]):
                tag.decompose()

            title = soup.title.string.strip() if soup.title and soup.title.string else ""

            # Extract headings
            headings = []
            for h in soup.find_all(["h1", "h2", "h3"]):
                txt = h.get_text().strip()
                if txt and len(txt) > 2:
                    headings.append(f"{h.name.upper()}: {txt}")

            # Extract clean structured text
            raw_text = soup.get_text(separator="\n")
            lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
            clean_text = "\n".join(lines[:300]) # Cap text preview to avoid blowout

            # Extract links
            links = []
            for a in soup.find_all("a", href=True):
                href = urllib.parse.urljoin(base_url, a["href"])
                text = a.get_text().strip()
                if href.startswith("http") and href not in [x["url"] for x in links]:
                    links.append({"text": text or href, "url": href})
                if len(links) >= 30:
                    break

            # Extract media (images and video sources)
            media = []
            for img in soup.find_all("img", src=True):
                src = urllib.parse.urljoin(base_url, img["src"])
                alt = img.get("alt", "").strip()
                if src.startswith("http") and src not in [m["src"] for m in media]:
                    media.append({"type": "image", "src": src, "alt": alt})
                if len(media) >= 20:
                    break
        else:
            # Fallback regex extraction
            title_match = re.search(r'<title>(.*?)</title>', html, re.IGNORECASE)
            title = title_match.group(1).strip() if title_match else ""
            clean_text = re.sub(r'<[^>]+>', ' ', html)
            clean_text = "\n".join([line.strip() for line in clean_text.splitlines() if line.strip()][:200])
            links = []
            media = []

        return {
            "status": "success",
            "url": base_url,
            "title": title,
            "published_at": published_at if 'published_at' in locals() else "",
            "headings": headings[:15] if 'headings' in locals() else [],
            "text": clean_text,
            "text_length": len(clean_text),
            "links": links,
            "media": media,
            "total_links": len(links),
            "total_media": len(media)
        }
