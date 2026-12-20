"""
Adeet AI — Real-Time Live Web Browsing & Source Comparison Engine
Performs live backend web search, SSRF-safe page fetching and content reading,
publication-date extraction & outdated-source detection, multi-source comparison,
clickable source citations, progress tracking, and user-initiated stop controls.
"""

import ipaddress
import secrets
import socket
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.web_scraper import WebScraperEngine
from core.web_search import AdvancedSearchEngine


def is_public_browsable_url(url: str) -> bool:
    """Blocks private/loopback/link-local SSRF targets cleanly while allowing public HTTP(S)."""
    try:
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").strip().lower()
        if not host or host in ("localhost", "ip6-localhost") or host.endswith(".local"):
            return False
        try:
            ip = ipaddress.ip_address(host)
            return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved)
        except ValueError:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            for info in infos:
                addr = info[4][0]
                ip = ipaddress.ip_address(addr)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                    return False
            return True
    except Exception:
        return False


def analyze_publication_freshness(pub_str: str, stale_days: int = 365) -> Dict[str, Any]:
    """Parses publication date string and flags outdated sources honestly."""
    raw = (pub_str or "").strip()
    if not raw:
        return {"published_at": "", "age_days": None, "is_outdated": False, "freshness": "unknown"}
    parsed_dt: Optional[datetime] = None
    norm = raw.replace("Z", "+00:00")
    try:
        parsed_dt = datetime.fromisoformat(norm[:25])
    except Exception:
        for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%Y/%m/%d"):
            try:
                parsed_dt = datetime.strptime(raw[:24], fmt)
                break
            except Exception:
                pass
    if not parsed_dt:
        return {"published_at": raw, "age_days": None, "is_outdated": False, "freshness": "unparsed"}

    if parsed_dt.tzinfo is not None:
        parsed_dt = parsed_dt.astimezone(timezone.utc).replace(tzinfo=None)
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    age_days = max(0, (now_utc - parsed_dt).days)
    is_outdated = age_days > stale_days
    freshness = "outdated" if is_outdated else ("recent" if age_days <= 30 else "current")
    return {
        "published_at": parsed_dt.strftime("%Y-%m-%d"),
        "age_days": age_days,
        "is_outdated": is_outdated,
        "freshness": freshness,
    }


class LiveWebBrowserService:
    def __init__(self, search_engine: Optional[AdvancedSearchEngine] = None, scraper: Optional[WebScraperEngine] = None):
        self.search_engine = search_engine or AdvancedSearchEngine()
        self.scraper = scraper or WebScraperEngine()
        self._lock = threading.Lock()
        self._sessions: Dict[str, Dict[str, Any]] = {}

    def create_session(self, query: str = "", url: str = "") -> str:
        sid = f"brw_{secrets.token_hex(8)}"
        with self._lock:
            self._sessions[sid] = {
                "session_id": sid,
                "query": query,
                "url": url,
                "state": "starting",
                "stopped": False,
                "progress_pct": 0,
                "current_action": "Initializing live browser session",
                "sources": [],
                "errors": [],
                "started_at": time.time(),
            }
        return sid

    def stop_session(self, session_id: str) -> Dict[str, Any]:
        with self._lock:
            sess = self._sessions.get(session_id)
            if not sess:
                return {"status": "error", "message": "Browsing session not found."}
            sess["stopped"] = True
            sess["state"] = "stopped"
            sess["current_action"] = "Stopped by user."
        return {"status": "success", "session_id": session_id, "message": "Browsing stopped."}

    def get_session_status(self, session_id: str) -> Dict[str, Any]:
        with self._lock:
            sess = self._sessions.get(session_id)
            if not sess:
                return {"status": "error", "message": "Browsing session not found."}
            return {"status": "success", **dict(sess)}

    def _is_stopped(self, session_id: str) -> bool:
        with self._lock:
            return bool((self._sessions.get(session_id) or {}).get("stopped"))

    def _update(self, session_id: str, state: str, progress: int, action: str):
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess and not sess["stopped"]:
                sess["state"] = state
                sess["progress_pct"] = progress
                sess["current_action"] = action

    def browse(
        self,
        query: str = "",
        url: str = "",
        max_sources: int = 3,
        dynamic_js: bool = False,
        ai_engine: Any = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        sid = session_id or self.create_session(query=query, url=url)
        clean_q = (query or "").strip()
        clean_url = (url or "").strip()
        if not clean_q and not clean_url:
            return {"status": "error", "session_id": sid, "message": "Provide a search query or public URL."}

        sources_out: List[Dict[str, Any]] = []
        errors: List[str] = []

        if clean_url:
            if not clean_url.startswith(("http://", "https://")):
                clean_url = "https://" + clean_url
            if not is_public_browsable_url(clean_url):
                return {"status": "error", "session_id": sid, "message": "Blocked non-public or invalid URL."}
            candidate_hits = [{"title": clean_url, "url": clean_url, "source": urllib.parse.urlparse(clean_url).netloc, "source_type": "direct", "published_at": ""}]
        else:
            self._update(sid, "searching", 20, f"Searching web for: {clean_q[:70]}")
            candidate_hits = self.search_engine.search(clean_q, max_results=max(1, min(6, int(max_sources))), force_refresh=True)
            if not candidate_hits:
                err_notes = "; ".join(getattr(self.search_engine, "_provider_errors", []) or []) or "No search results returned."
                self._update(sid, "failed", 100, "Search failed.")
                return {
                    "status": "error",
                    "session_id": sid,
                    "message": f"Live search returned no accessible results ({err_notes}). Try again or specify a direct URL.",
                    "sources": [],
                }

        cap = min(len(candidate_hits), max(1, min(5, int(max_sources))))
        for idx, hit in enumerate(candidate_hits[:cap], 1):
            if self._is_stopped(sid):
                return {"status": "stopped", "session_id": sid, "sources": sources_out, "message": "Browsing stopped by user."}

            target_url = (hit.get("original_url") or hit.get("url") or "").strip()
            self._update(sid, "reading", 25 + int(idx * 55 / cap), f"Reading source {idx}/{cap}: {target_url[:65]}")
            if not is_public_browsable_url(target_url):
                errors.append(f"Skipped non-public URL: {target_url}")
                continue

            scraped = self.scraper.scrape_url(target_url, dynamic_js=dynamic_js, timeout=12)
            if scraped.get("status") != "success":
                err_msg = scraped.get("error") or scraped.get("message") or "Fetch failed"
                errors.append(f"{target_url}: {err_msg}")
                sources_out.append({
                    "title": hit.get("title") or target_url,
                    "url": target_url,
                    "source": hit.get("source") or urllib.parse.urlparse(target_url).netloc,
                    "source_type": hit.get("source_type", "unknown"),
                    "accessible": False,
                    "error": err_msg,
                    "excerpt": hit.get("snippet", ""),
                    **analyze_publication_freshness(hit.get("published_at", "")),
                })
                continue

            pub_raw = scraped.get("published_at") or hit.get("published_at") or ""
            fresh_info = analyze_publication_freshness(pub_raw)
            body_text = scraped.get("text") or ""
            sources_out.append({
                "title": scraped.get("title") or hit.get("title") or target_url,
                "url": target_url,
                "source": hit.get("source") or urllib.parse.urlparse(target_url).netloc,
                "source_type": hit.get("source_type", "unknown"),
                "accessible": True,
                "excerpt": body_text[:1200] or hit.get("snippet", ""),
                "headings": scraped.get("headings", [])[:8],
                "links": scraped.get("links", [])[:10],
                "render_mode": scraped.get("render_mode", "direct_http"),
                **fresh_info,
            })

        accessible_sources = [s for s in sources_out if s.get("accessible")]
        if not accessible_sources:
            self._update(sid, "failed", 100, "All candidate sources failed to load.")
            return {
                "status": "error",
                "session_id": sid,
                "message": "Could not read content from any web source. " + ("; ".join(errors[:3]) if errors else ""),
                "sources": sources_out,
                "errors": errors,
            }

        self._update(sid, "comparing", 90, "Comparing sources and synthesizing citations")
        summary = ""
        if ai_engine is not None and clean_q:
            ctx = "\n\n".join(
                f"[{i}] {s['title']} ({s['url']}, date={s.get('published_at') or 'unknown'}, freshness={s.get('freshness')}):\n{s['excerpt'][:700]}"
                for i, s in enumerate(accessible_sources, 1)
            )
            prompt = (
                f"Answer the query using ONLY the retrieved sources below. Cite [1], [2], etc. "
                f"Explicitly note if sources disagree or if a source is outdated.\n\nQUERY: {clean_q}\n\n{ctx}"
            )
            res = ai_engine.generate_response(prompt, mode="normal")
            summary = (res or {}).get("reply") or ""

        if not summary:
            summary = "\n\n".join(
                f"[{i}] {s['title']} ({s['freshness']}): {s['excerpt'][:300]}"
                for i, s in enumerate(accessible_sources, 1)
            )

        citations = [
            {
                "index": i,
                "title": s["title"],
                "url": s["url"],
                "published_at": s.get("published_at", ""),
                "is_outdated": s.get("is_outdated", False),
                "source_type": s.get("source_type", "unknown"),
            }
            for i, s in enumerate(accessible_sources, 1)
        ]
        comparison = {
            "total_checked": len(sources_out),
            "accessible_count": len(accessible_sources),
            "outdated_count": sum(1 for s in accessible_sources if s.get("is_outdated")),
            "domains": [s["source"] for s in accessible_sources],
        }

        with self._lock:
            sess = self._sessions.get(sid)
            if sess:
                sess["state"] = "completed"
                sess["progress_pct"] = 100
                sess["current_action"] = "Completed"
                sess["sources"] = sources_out
                sess["errors"] = errors

        return {
            "status": "success",
            "session_id": sid,
            "query": clean_q,
            "summary": summary,
            "sources": sources_out,
            "citations": citations,
            "comparison": comparison,
            "errors": errors,
        }
