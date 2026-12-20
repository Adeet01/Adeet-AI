"""
Tool: fetch_url
Fetches live web content and extracts clean readable text.
"""

import re
import html
from typing import Dict, Any
import urllib.request
import urllib.error

TOOL_NAME = "fetch_url"
TOOL_DESCRIPTION = "Fetches a URL and returns clean readable web page text."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "url": {"type": "string", "description": "HTTP or HTTPS URL"}
    },
    "required": ["url"]
}

HEADERS = {
    "User-Agent": "AdeetAI-Agent/2.0 (Windows x64; Autonomous Agent)"
}

def run(url: str, timeout: int = 15, max_length: int = 8000, **kwargs) -> Dict[str, Any]:
    if not url or not url.strip().startswith(("http://", "https://")):
        return {"status": "error", "error": "Invalid URL. Must begin with http:// or https://"}

    try:
        req = urllib.request.Request(url.strip(), headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("content-type", "").lower()
            raw = resp.read()
            charset = "utf-8"
            if "charset=" in content_type:
                charset = content_type.split("charset=")[-1].split(";")[0].strip()
            text = raw.decode(charset, errors="replace")

        text = re.sub(r'<script[\s\S]*?</script>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'<style[\s\S]*?</style>', '', text, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = html.unescape(text)
        text = re.sub(r'\s+', ' ', text).strip()

        truncated = len(text) > max_length
        return {
            "status": "success",
            "url": url,
            "content": text[:max_length],
            "truncated": truncated,
            "total_chars": len(text)
        }
    except Exception as e:
        return {"status": "error", "error": f"Failed to fetch URL: {str(e)}"}
