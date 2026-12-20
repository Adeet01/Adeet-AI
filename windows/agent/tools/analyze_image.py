"""
Tool: analyze_image
Analyzes a local image or on-screen capture with Vision OCR / AI.
"""

import os
from typing import Dict, Any

TOOL_NAME = "analyze_image"
TOOL_DESCRIPTION = "Analyzes a local image file with computer vision, extracting text, code, or UI elements."
TOOL_RISK = "safe"

TOOL_SCHEMA = {
    "name": TOOL_NAME,
    "description": TOOL_DESCRIPTION,
    "parameters": {
        "image_path": {"type": "string", "description": "Relative path to the image file to inspect"},
        "prompt": {"type": "string", "description": "What to look for or analyze in the image", "default": "Describe this image in detail and extract any text or errors."}
    },
    "required": ["image_path"]
}

def run(image_path: str, prompt: str = "Describe this image", workspace_root: str = ".", **kwargs) -> Dict[str, Any]:
    try:
        from agent.tools.base import resolve_safe_path
        abs_path = resolve_safe_path(image_path, workspace_root)
        if not os.path.exists(abs_path):
            return {"status": "error", "error": f"Image file not found: '{image_path}'"}

        from core.vision_engine import VisionEngine
        vision = VisionEngine()
        res = vision.analyze_local_image(abs_path, prompt=prompt)
        return {
            "status": "success",
            "image_path": image_path,
            "analysis": res.get("description", str(res))
        }
    except Exception as e:
        return {"status": "error", "error": f"Vision analysis failed: {str(e)}"}
