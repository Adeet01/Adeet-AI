"""
Adeet AI — Structured Research & Citation Report Engine
Stages: plan -> investigate -> review -> write -> verify
Supports general, news, technical, and product_comparison research modes using
Adeet AI's existing search engine, Obscura browser (when helpful), and existing AI engine.
"""

import json
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir


class ResearchEngine:
    def __init__(self, reports_dir: Optional[str] = None):
        self.reports_dir = reports_dir or os.path.join(get_user_data_dir(), "research_reports")
        os.makedirs(self.reports_dir, exist_ok=True)

    def run_research(
        self,
        topic: str,
        mode: str = "general",
        ai_engine: Any = None,
        max_sources: int = 5,
    ) -> Dict[str, Any]:
        clean_topic = str(topic or "").strip()
        if not clean_topic:
            return {"status": "error", "message": "Research topic cannot be empty."}
        rmode = str(mode or "general").lower().strip()
        if rmode not in ("general", "news", "technical", "product_comparison"):
            rmode = "general"

        stages = [
            {"stage": "plan", "status": "done", "note": f"Planned {rmode} research strategy for '{clean_topic}'"},
        ]

        # 2. Investigate via Adeet AI AdvancedSearchEngine
        query_suffix = {
            "news": "latest news official update",
            "technical": "official documentation specification benchmark",
            "product_comparison": "specs comparison pros cons review",
            "general": "",
        }[rmode]
        full_q = f"{clean_topic} {query_suffix}".strip()

        hits: List[Dict[str, Any]] = []
        provider_errors: List[Any] = []
        try:
            from core.web_search import AdvancedSearchEngine
            eng = AdvancedSearchEngine(timeout=6)
            hits = eng.search(full_q, max_results=max_sources, force_refresh=True)
            provider_errors = list(getattr(eng, "_provider_errors", []) or [])
        except Exception as e:
            provider_errors.append(str(e))

        stages.append({
            "stage": "investigate",
            "status": "done" if hits else "warning",
            "sources_found": len(hits),
            "provider_errors": provider_errors,
        })

        # 3. Review citations
        citations: List[Dict[str, Any]] = []
        for idx, h in enumerate(hits, 1):
            citations.append({
                "index": idx,
                "title": h.get("title", ""),
                "source": h.get("source", "Web"),
                "source_type": h.get("source_type", "unknown"),
                "published_at": h.get("published_at", ""),
                "url": h.get("original_url") or h.get("url", ""),
                "snippet": h.get("snippet", "")[:320],
            })
        stages.append({"stage": "review", "status": "done", "citation_count": len(citations)})

        # 4. Write structured Markdown report (using existing ai_engine when available, deterministic fallback otherwise)
        report_md = ""
        if ai_engine is not None and citations:
            cite_block = "\n".join(
                f"[{c['index']}] {c['title']} ({c['source']}, {c['published_at'] or 'n.d.'}) - {c['url']}\nExcerpt: {c['snippet']}"
                for c in citations
            )
            prompt = (
                f"Write a concise, factual {rmode} research report on: {clean_topic}\n"
                f"Use inline numeric citations like [1], [2] strictly from the verified sources below.\n"
                f"Include sections: ## Executive Summary, ## Key Findings, ## Sources.\n\n"
                f"SOURCES:\n{cite_block}"
            )
            try:
                resp = ai_engine.generate_response(prompt, mode="normal")
                report_md = (resp or {}).get("reply", "").strip()
            except Exception:
                report_md = ""

        if not report_md:
            lines = [f"# Research Report: {clean_topic}", f"**Mode:** {rmode}", "## Key Findings"]
            if citations:
                for c in citations:
                    lines.append(f"- **[{c['index']}] {c['title']}**: {c['snippet']} ([Source]({c['url']}))")
            else:
                lines.append(
                    "Live web search returned 0 verified sources"
                    + (f" (errors: {provider_errors})" if provider_errors else ".")
                )
            report_md = "\n\n".join(lines)

        stages.append({"stage": "write", "status": "done", "chars": len(report_md)})

        # 5. Verify citations & save report
        verified_urls = all(c.get("url", "").startswith(("http://", "https://")) for c in citations)
        stages.append({"stage": "verify", "status": "done", "verified_citations": verified_urls})

        report_id = f"rep_{uuid.uuid4().hex[:8]}"
        report_obj = {
            "id": report_id,
            "topic": clean_topic,
            "mode": rmode,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "stages": stages,
            "citations": citations,
            "report_markdown": report_md,
            "provider_errors": provider_errors,
            "status": "success" if citations else "partial_no_sources",
        }
        out_path = os.path.join(self.reports_dir, f"{report_id}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report_obj, f, indent=2, ensure_ascii=False)
        report_obj["file_path"] = out_path
        return report_obj

    def list_reports(self, limit: int = 20) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not os.path.isdir(self.reports_dir):
            return []
        for fn in sorted(os.listdir(self.reports_dir), reverse=True):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.reports_dir, fn), "r", encoding="utf-8") as f:
                    d = json.load(f)
                items.append({
                    "id": d.get("id"),
                    "topic": d.get("topic"),
                    "mode": d.get("mode"),
                    "created_at": d.get("created_at"),
                    "citation_count": len(d.get("citations") or []),
                    "status": d.get("status"),
                })
            except Exception:
                continue
            if len(items) >= limit:
                break
        return items

    def get_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(report_id or ""))
        fp = os.path.join(self.reports_dir, f"{safe_id}.json")
        if not os.path.isfile(fp):
            return None
        with open(fp, "r", encoding="utf-8") as f:
            return json.load(f)


research_engine = ResearchEngine()
