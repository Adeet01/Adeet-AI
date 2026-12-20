"""
Tool: open_url
Opens a web URL in the default browser.
"""

from typing import Dict, Any
import webbrowser

TOOL_NAME = "open_url"
TOOL_DESCRIPTION = "Opens an HTTP or HTTPS link in the user's default web browser."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "url": {"type": "string", "description": "HTTP or HTTPS URL to open"}
    },
    "required": ["url"]
}

def run(url: str, **kwargs) -> Dict[str, Any]:
    if not url or not url.startswith(("http://", "https://")):
        return {"status": "error", "error": "Invalid URL: Must start with http:// or https://"}
    try:
        webbrowser.open(url)
        return {"status": "success", "url": url}
    except Exception as e:
        return {"status": "error", "error": f"Failed to open URL: {str(e)}"}
